"""Final source-validated removal of subpixel facets in exceptionally dense near-opaque textures."""

from functools import wraps
import io
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import cv2
import numpy as np
from PIL import Image
import resvg_py

from . import edit_groups as layout
from .paint_metrics import face_ownership, paint_score, to_hex
from .svg_metadata import EDIT_FACE_COUNT


def _eligible_input(png):
    with Image.open(png) as image:
        if image.format != "PNG" or (
            "A" not in image.getbands() and "transparency" not in image.info
        ):
            return False
        low, high = image.convert("RGBA").getchannel("A").getextrema()
        return 236 <= low < high


def render_rgba(root, size):
    # Preserve the original aspect and compare both candidates at exactly the
    # same viewport. This also measures holes exposed by removing a patch.
    import copy

    doc = copy.copy(root)
    doc.attrib = root.attrib.copy()
    doc.set("width", str(size[0]))
    doc.set("height", str(size[1]))
    raw = resvg_py.svg_to_bytes(svg_string=ET.tostring(doc, encoding="unicode"))
    return np.asarray(Image.open(io.BytesIO(raw)).convert("RGBA"))


def _matte(rgba, bg):
    a = rgba[:, :, 3:].astype("f") / 255
    return (
        np.rint(bg + (rgba[:, :, :3].astype("f") - bg) * a).clip(0, 255).astype("uint8")
    )


def _metrics(source, actual):
    w0, w1 = _matte(source, 255), _matte(actual, 255)
    err, ss = paint_score(w0, w1)
    black = float(abs(_matte(source, 0).astype("i2") - _matte(actual, 0)).mean())
    alpha = float(abs(source[:, :, 3].astype("i2") - actual[:, :, 3]).mean())
    return dict(mae=err, ssim=ss, black_mae=black, alpha_mae=alpha)


def _seam_support(missing, limit):
    """Pack the raster footprint of sparse alpha deficits into local user-space strips."""
    mask = missing.astype("uint8")
    if not mask.any() or mask.mean() > .45:
        return None
    expanded = cv2.dilate(mask, np.ones((3, 3), "uint8"))
    if expanded.mean() <= .45:
        mask = expanded
    # Adjacent equal runs form one rectangle. Refuse a complex stencil in a
    # dense field: leave more of the real texture paints in place instead.
    active = {}
    pieces = []
    for y, row in enumerate(np.vstack((mask, np.zeros_like(mask[:1])))):
        ends = np.flatnonzero(np.diff(row, prepend=0, append=0)).reshape(-1, 2)
        spans = {tuple(pair) for pair in ends}
        for x, X in active.keys() - spans:
            top = active.pop((x, X))
            pieces.append(f"M{x} {top}H{X}V{y}H{x}Z")
        for span in spans - active.keys():
            active[span] = y
        if len(active) + len(pieces) > limit:
            return None
    return "".join(pieces)


def _select(root, source, info):
    import copy

    h, w = source.shape[:2]
    size = (w, h)
    entries = [
        (i, e)
        for i, e in enumerate(root)
        if e.get("fill", "").startswith("#")
        and e.tag in ("path", "rect", "circle", "ellipse", "polygon")
    ]
    if (
        len(entries) < max(512, h * w // 64)
        or len(entries) > 150000
        or h * w > 3_200_000
        or any(e.get(EDIT_FACE_COUNT) and e.tag == "g" for e in root)
    ):
        return set()
    ids = face_ownership(root, np.ones(len(entries) + 1), w, h, 2)
    if ids is None or ids.shape != (h * 2, w * 2):
        return set()
    n = len(entries) + 1
    area = np.bincount(ids.ravel(), minlength=n) / 4
    if np.mean(area[1:] <= 3.5) < 0.30:
        return set()
    eligible = area <= 3.5
    eligible[0] = False
    centers = np.zeros((n, 2), int)
    by_paint = {}
    for i, (_, el) in enumerate(entries, 1):
        ink = el.get("fill")
        if ink not in by_paint or area[i] > area[by_paint[ink]]:
            by_paint[ink] = i
        if not eligible[i]:
            continue
        d = el.get("d", "")
        if (
            el.tag != "path"
            or not d
            or len(d) > 850
            or d.count("M") != 1
            or set(el.attrib) - {"d", "fill", "fill-opacity", "fill-rule"}
        ):
            eligible[i] = False
            continue
        shape = layout.parse_outline(d)
        x, y, X, Y = shape.bounds
        # Keep thin, extended edges and small constructed symbols. The test
        # concerns subpixel chips rather than complete narrow signals.
        bw, bh = X - x, Y - y
        if (
            not len(shape)
            or max(bw, bh) > 9
            or shape.area > 13
            or (max(bw, bh) > 3.8 and min(bw, bh) < 0.22 * max(bw, bh))
            or layout.is_constructed_symbol(d, shape)
        ):
            eligible[i] = False
            continue
        centers[i] = np.clip(
            [int((x + X) / 2), int((y + Y) / 2)], [0, 0], [w - 1, h - 1]
        )
    eligible[list(by_paint.values())] = (
        False  # keep a representative of every original ink
    )
    if eligible.sum() < max(8, 0.05 * n):
        return set()
    original = render_rgba(root, size)
    src = _matte(source, 255)
    old = _matte(original, 255)
    old_err = abs(src.astype("i2") - old).mean(2)
    alpha_base = abs(source[:, :, 3].astype("i2") - original[:, :, 3])
    seam = None
    def without(mask):
        drop = {entries[k - 1][1] for k in np.flatnonzero(mask)}
        doc = copy.copy(root)
        doc[:] = [e for e in root if e not in drop]
        if seam is not None:
            doc.insert(0, seam)
        return doc

    if alpha_base.mean() > 0.4 and not root.get("mask") and not root.get("opacity"):
        # Estimate the uncovered paper directly from the visible fraction of
        # adjoining antialiased tiles, then include it in both matte checks.
        aa = original[:, :, 3].astype("f") / 255
        missing = aa < 0.975
        if missing.any():
            weight = 1 - aa[missing]
            sample = (
                source[:, :, :3][missing].astype("f")
                - aa[missing, None] * original[:, :, :3][missing]
            ) / weight[:, None]
            estimate = np.clip(np.average(sample, axis=0, weights=weight), 0, 255)
            palette = [
                (int(hexcolor[1:3], 16), int(hexcolor[3:5], 16), int(hexcolor[5:], 16))
                for hexcolor in by_paint
            ]
            col = min(palette, key=lambda c: np.linalg.norm(estimate - c))
            remaining = render_rgba(without(eligible), size)[:, :, 3]
            gaps = remaining.astype("i2") < source[:, :, 3].astype("i2") - 1
            support = _seam_support(gaps, min(2048, max(64, len(entries)//12)))
            if support:
                seam = ET.Element("path", d=support, fill=to_hex(col),
                                  attrib={"fill-opacity": f"{float(np.median(source[:,:,3]))/255:.6f}"})

    all_trial = render_rgba(without(eligible), size)
    tested = _matte(all_trial, 255)
    delta = abs(src.astype("i2") - tested).mean(2) - old_err
    delta += 0.6 * (abs(all_trial[:, :, 3].astype("i2") - source[:, :, 3]) - alpha_base)
    local = cv2.blur(delta.astype("f"), (3, 3))
    owner = np.zeros((h, w), "int32")
    for y, x in ((0, 0), (0, 1), (1, 0), (1, 1)):
        who = ids[y::2, x::2]
        use = (who > 0) & ((owner == 0) | (area[who] < area[owner]))
        owner[use] = who[use]
    sample = np.bincount(owner.ravel(), minlength=n)
    weighted = np.bincount(owner.ravel(), weights=local.ravel(), minlength=n)
    cost = weighted / np.maximum(sample, 1)
    missing = np.flatnonzero(eligible & (sample == 0))
    cost[missing] = local[centers[missing, 1], centers[missing, 0]]
    half = (max(1, (w + 1) // 2), max(1, (h + 1) // 2))
    small_source = np.asarray(
        Image.fromarray(source).resize(half, Image.Resampling.LANCZOS)
    )
    base_full = _metrics(source, original)
    base_half = _metrics(small_source, render_rgba(root, half))
    info.update(
        eligible=int(eligible.sum()), base=base_full, base_half=base_half, trials=[]
    )
    for limit, stride in ((.65, 1), (.25, 1), (0., 1), (0., 2), (0., 4)):
        remove = eligible & (cost <= limit)
        if stride > 1:
            # Whole batches of subpixel marks can carry tone when zoomed out.
            # Back off evenly within local tiles, then repeat both scale checks.
            ids = np.flatnonzero(remove)
            order = np.lexsort((ids, cost[ids], centers[ids, 0]//16, centers[ids, 1]//16))
            remove[:] = False
            remove[ids[order[::stride]]] = True
        if remove.sum() < 8:
            continue
        doc = without(remove)
        pixels = render_rgba(doc, size)
        values = _metrics(source, pixels)
        coarse = _metrics(small_source, render_rgba(doc, half))
        worse = abs(src.astype("i2") - _matte(pixels, 255)).mean(2) - old_err
        tiles = cv2.blur(worse.astype("f"), (16, 16))[::5, ::5]
        alpha_new = abs(pixels[:, :, 3].astype("i2") - source[:, :, 3])
        tail = float(np.mean((alpha_new > 18) & (alpha_base <= 18)))
        # In light artwork a slight white-matte discrepancy may coincide with
        # a large improvement in alpha, dark-matte fidelity and half-scale
        # structure. Pay only a bounded additional local allowance in that case.
        benefit = min(
            1.0,
            max(0.0, base_full["alpha_mae"] - values["alpha_mae"]),
            max(0.0, (coarse["ssim"] - base_half["ssim"]) * 70),
        )
        accept = (
            values["mae"] <= base_full["mae"] + 0.045
            and values["black_mae"] <= base_full["black_mae"] + 0.055
            and values["ssim"] >= base_full["ssim"] - 0.0009
            and values["alpha_mae"] <= base_full["alpha_mae"] + 0.06
            and tail <= 0.00055
            and float(tiles.max()) <= 1.6
            and float(np.quantile(tiles, 0.995)) <= 0.42 + 0.40 * benefit
            and coarse["mae"] <= base_half["mae"] + 0.065
            and coarse["ssim"] >= base_half["ssim"] - 0.00115
            and coarse["black_mae"] <= base_half["black_mae"] + 0.08
        )
        info["trials"].append(
            dict(
                threshold=limit,
                stride=stride,
                removed=int(remove.sum()),
                full=values,
                half=coarse,
                worst_tile=float(tiles.max()),
                tile_p995=float(np.quantile(tiles, 0.995)),
                new_alpha_outliers=tail,
                accepted=bool(accept),
            )
        )
        if accept:
            if seam is not None:
                info["seam_support"] = dict(seam.attrib)
            return {entries[k - 1][0] for k in np.flatnonzero(remove)}
    return set()


def finish_microtexture(source, fitted_svg, output, baseline_fills, enabled=True):
    info = dict(removed=0)
    data = Path(fitted_svg).read_bytes()
    if enabled and baseline_fills >= 512 and _eligible_input(source):
        r = ET.fromstring(data)
        for el in r.iter():
            el.tag = el.tag.rsplit("}", 1)[-1]
        r.set("xmlns", "http://www.w3.org/2000/svg")
        w, h = tuple(int(float(k)) for k in r.attrib["viewBox"].split()[-2:])
        if (
            baseline_fills >= max(512, w * h // 64)
            and min(w, h) >= 8
            and not r.get("opacity")
            and tuple(map(float, r.get("viewBox").split()[:2])) == (0, 0)
            and all(
                el.tag not in ("image", "text", "use", "filter", "script") for el in r
            )
        ):
            with Image.open(source) as im:
                truth = np.asarray(
                    im.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)
                )
            try:
                remove = _select(r, truth, info)
            except BaseException as error:
                if type(error).__name__ != "PanicException":
                    raise
                info["renderer_rejected"] = True
                remove = set()
            if remove:
                spans = layout.child_byte_spans(data)
                end = 0
                pieces = []
                if "seam_support" in info:
                    end = spans[0][0]
                    pieces = [
                        data[:end],
                        ET.tostring(ET.Element("path", info["seam_support"])),
                        b"\n  ",
                    ]
                for i in sorted(remove):
                    a, b = spans[i]
                    pieces.append(data[end:a])
                    end = b
                pieces.append(data[end:])
                data = b"".join(pieces)
                info["dropped"] = len(remove)
                info["removed"] = len(remove) - int("seam_support" in info)
                if "seam_support" in info:
                    info["seam_strips"] = info.pop("seam_support")["d"].count("M")
    layout.write_bytes(output, data)
    return info


def with_microtexture_review(default_options):
    def decorate(trace):
        @wraps(trace)
        def complete(source, output, **options):
            automatic = (
                default_options()
                and options.get("quality", "style") == "style"
                and options.get("colors") is None
                and options.get("faces") is None
                and not options.get("native_gradients")
                and options.get("canvas", "auto") == "auto"
                and options.get("work_pixels") is None
                and options.get("edit_groups", True)
            )
            if not automatic or not _eligible_input(source):
                return trace(source, output, **options)
            with tempfile.TemporaryDirectory() as tmp:
                stage = Path(tmp) / "fitted.svg"
                faces, inks = trace(source, stage, **options)
                info = finish_microtexture(source, stage, output, faces)
            if options.get("diagnostics") is not None:
                options["diagnostics"]["microtexture"] = info
            return faces - info["removed"], inks

        return complete

    return decorate
