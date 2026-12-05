"""Recover closed workflow silhouettes by colored interior, not connected dark ink."""

import cv2
import numpy as np


def _iou(a, b):
    return np.count_nonzero(a & b) / np.count_nonzero(a | b)


def _fit(mask):
    h, w = mask.shape
    xx = np.abs(np.arange(w) + 0.5 - w / 2)
    yy = np.abs(np.arange(h) + 0.5 - h / 2)
    if _iou(mask, (yy[:, None] * (2 / h) + xx[None, :] * (2 / w)) <= 1) >= 0.956:
        return "diamond", 0
    missing = w * h - np.count_nonzero(mask)
    if missing <= 0.006 * w * h and missing <= 13:
        return "rect", 0
    r = round(np.sqrt(missing / (4 - np.pi)))
    fits = []
    for radius in range(max(4, r-3), min(round(min(w, h)*0.32), r+3)+1):
        dx = np.maximum(xx - (w/2-radius), 0)
        dy = np.maximum(yy - (h/2-radius), 0)
        rounded = dx[None, :]**2 + dy[:, None]**2 <= radius**2
        fits.append((_iou(mask, rounded), radius))
    if fits:
        fit, radius = max(fits)
        # Overall overlap alone overestimates accuracy for corner-only differences.
        if fit >= 0.985:
            corner = min(w//2, h//2, radius+3)
            reference = rounded_reference(w, h, radius)
            for xs in (slice(0, corner), slice(-corner, None)):
                for ys in (slice(0, corner), slice(-corner, None)):
                    m = mask[ys, xs]
                    expected = reference[ys, xs]
                    if _iou(m, expected) < 0.91:
                        return None
            return "rounded_rect", radius
    return None


def rounded_reference(w, h, r):
    dx = np.maximum(np.abs(np.arange(w)+0.5-w/2) - (w/2-r), 0)
    dy = np.maximum(np.abs(np.arange(h)+0.5-h/2) - (h/2-r), 0)
    return dx[None, :]**2 + dy[:, None]**2 <= r**2


def _stroke(image, interior, fill, background):
    dist = cv2.distanceTransform(1-interior, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    dark = ((np.mean(image, axis=2) <= np.mean(fill)-23)
            & (np.max(np.abs(image-fill), axis=2) >= 35)
            & (np.max(np.abs(image-background), axis=2) >= 37))
    thickness = 0
    for step in range(1, 8):
        ring = (dist > step-1+0.06) & (dist <= step+0.06)
        if not np.any(ring) or np.mean(dark[ring]) < 0.67:
            break
        thickness = step
    if thickness == 0:
        return None
    samples = image[(dist > 0) & (dist <= thickness + 0.06) & dark]
    if not len(samples):
        return None
    brightness = np.mean(samples, axis=1)
    core = samples[brightness <= np.quantile(brightness, 0.50)]
    color = np.median(core, axis=0).astype(int)
    if np.mean(np.max(np.abs(core-color), axis=1) <= 28) < 0.85:
        return None
    return thickness, color


def color_nodes(rgb, background, occupied):
    """Yield candidates only for closed, uniformly filled/stroked, non-cropped nodes."""
    chromatic = ((np.max(rgb, axis=2)-np.min(rgb, axis=2) >= 24)
                 & (np.mean(rgb, axis=2) >= 70)
                 & (np.max(np.abs(rgb-background), axis=2) >= 42))
    integers = rgb >> 4
    codes = (integers[:, :, 0] << 8) | (integers[:, :, 1] << 4) | integers[:, :, 2]
    histogram = np.bincount(codes[chromatic], minlength=4096)
    seen = []
    height, width = rgb.shape[:2]
    for code in np.argsort(histogram, kind="stable")[-12:][::-1]:
        if histogram[code] < 650:
            break
        fill = np.median(rgb[codes == code], axis=0).astype(int)
        if any(np.max(np.abs(fill-old)) <= 22 for old in seen):
            continue
        seen.append(fill)
        selected = (np.max(np.abs(rgb-fill), axis=2) <= 20).astype(np.uint8)
        count, groups, stats, _ = cv2.connectedComponentsWithStats(selected, connectivity=8)
        for i in range(1, count):
            x, y, w, h, area = (int(value) for value in stats[i])
            if min(w, h) < 26 or area < 650 or area < 0.36*w*h or w/h < 0.24 or h/w < 0.24:
                continue
            pad = 8
            if min(x,y) < pad or x+w+pad > width or y+h+pad > height:
                continue
            roi = np.s_[y-pad:y+h+pad, x-pad:x+w+pad]
            mask = (groups[roi] == i).astype(np.uint8)
            contour, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            interior = np.zeros_like(mask)
            cv2.drawContours(interior, contour, -1, 1, thickness=cv2.FILLED)
            if area < 0.84*np.count_nonzero(interior):
                continue
            fit = _fit(interior[pad:pad+h, pad:pad+w].astype(bool))
            line = _stroke(rgb[roi], interior, fill, background) if fit else None
            if line is None:
                continue
            kind, radius = fit
            stroke, outline = line
            bounds = (y-stroke, x-stroke, w+2*stroke, h+2*stroke)
            if any(_box_iou(bounds, old) > 0.78 for old in occupied):
                continue
            occupied.append(bounds)
            yield (*bounds, kind, _hex(fill), stroke,
                   {"radius": radius + stroke/2, "stroke": _hex(outline)})


def _box_iou(a, b):
    ya, xa, wa, ha = a
    yb, xb, wb, hb = b
    shared = max(0, min(xa+wa, xb+wb)-max(xa, xb))*max(0, min(ya+ha, yb+hb)-max(ya, yb))
    return shared/(wa*ha+wb*hb-shared)


def _hex(color):
    return "#" + "".join(f"{value:02x}" for value in color)
