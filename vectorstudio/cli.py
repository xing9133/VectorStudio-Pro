"""A command entry point that does not require a Codex Skill host."""
import argparse
import json
import sys
from pathlib import Path

from .engine import PRESETS, trace_diagram


def main() -> int:
    parser = argparse.ArgumentParser(prog="vectorstudio", description=__doc__)
    subs = parser.add_subparsers(dest="operation", required=True)
    trace = subs.add_parser("trace", help="trace a PNG or JPEG diagram to editable SVG")
    trace.add_argument("input", type=Path)
    trace.add_argument("output", type=Path)
    trace.add_argument("--quality", choices=PRESETS, default="style")
    trace.add_argument("--overwrite", action="store_true")
    trace.add_argument("--input-kind", required=True, choices=["diagram"],
                       help="must affirm the input is a diagram, not raw experimental data")
    args = parser.parse_args()
    try:
        result = trace_diagram(args.input, args.output, quality=args.quality, overwrite=args.overwrite)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"vectorstudio: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0
