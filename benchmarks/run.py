"""Re-render SVGs and measure pixel fidelity on fixed-size source canvases."""
import argparse
import io
import json
from pathlib import Path
import platform
from time import perf_counter

import numpy as np
from PIL import Image
import resvg_py

from benchmarks.fixtures import fixtures
from vectorstudio.engine import trace_diagram


def rgb_on_white(image):
    rgba = image.convert("RGBA")
    base = Image.new("RGBA", rgba.size, "white")
    base.alpha_composite(rgba)
    return np.asarray(base.convert("RGB"), dtype=np.float64)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--quality", nargs="+", default=["style", "fidelity"])
    args = parser.parse_args()
    results = []
    for src in fixtures(args.out / "fixtures"):
        for quality in args.quality:
            dst = args.out / f"{src.stem}-{quality}.svg"
            started = perf_counter()
            report = trace_diagram(src, dst, quality=quality, overwrite=True)["audit"]
            elapsed = perf_counter() - started
            with Image.open(src) as source, Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(dst)))) as out:
                if source.size != out.size:
                    raise RuntimeError(f"canvas mismatch: {source.size} vs {out.size}")
                diff = np.abs(rgb_on_white(source) - rgb_on_white(out))
            results.append({"case": src.name, "quality": quality, "seconds": round(elapsed, 3),
                            "mae_rgb_0_255": round(float(diff.mean()), 3),
                            "pixel_pct_with_max_channel_error_gt_32": round(float(np.mean(diff.max(axis=2) > 32) * 100), 3),
                            "editable_nodes": report["vector_element_count"],
                            "raster_nodes": report["raster_node_count"], "bytes": dst.stat().st_size})
    payload = {"platform": platform.platform(), "python": platform.python_version(), "cases": results}
    serialized = json.dumps(payload, indent=2)
    (args.out / "metrics.json").write_text(serialized + "\n")
    print(serialized)


if __name__ == "__main__":
    main()
