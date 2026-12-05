"""A command entry point that does not require a Codex Skill host."""
import argparse
import json
import sys
from pathlib import Path

from .engine import PRESETS, trace_diagram


def source_box(argument):
    try:
        box = tuple(int(part) for part in argument.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Use x,y,width,height in source pixels.") from exc
    if len(box) != 4:
        raise argparse.ArgumentTypeError("Use x,y,width,height in source pixels.")
    return box


def main() -> int:
    parser = argparse.ArgumentParser(prog="vectorstudio", description=__doc__)
    subs = parser.add_subparsers(dest="operation", required=True)
    trace = subs.add_parser("trace", help="trace a PNG or JPEG diagram to editable SVG")
    trace.add_argument("input", type=Path)
    trace.add_argument("output", type=Path)
    trace.add_argument("--quality", choices=PRESETS, default="style")
    trace.add_argument("--overwrite", action="store_true")
    from .cell_engine import ENGINES
    from .fusion import ENGINE as FUSION_ENGINE
    trace.add_argument("--engine", choices=(*ENGINES,FUSION_ENGINE), default="free-svg")
    trace.add_argument("--cell-checkout", type=Path)
    trace.add_argument("--cell-python", type=Path)
    from .labels import LANGUAGES, export_label_layer, recognize_labels
    ocr = subs.add_parser("ocr", help="recognize diagram labels with local Tesseract")
    ocr.add_argument("input", type=Path)
    ocr.add_argument("output", type=Path)
    ocr.add_argument("--lang", choices=LANGUAGES, default="eng")
    ocr.add_argument("--tessdata", type=Path)
    ocr.add_argument("--region", action="append", type=source_box, default=[],
                     help="recognize only the selected x,y,width,height block (repeatable)")
    layer = subs.add_parser("text-layer", help="export reviewed labels as native SVG text")
    layer.add_argument("input", type=Path)
    layer.add_argument("manifest", type=Path)
    layer.add_argument("output", type=Path)
    shapes = subs.add_parser("shapes", help="export isolated diagram shape candidates to a separate SVG")
    shapes.add_argument("input", type=Path)
    shapes.add_argument("output", type=Path)
    compose = subs.add_parser("compose", help="combine native graphic candidates and reviewed text")
    compose.add_argument("input", type=Path)
    compose.add_argument("manifest", type=Path)
    compose.add_argument("output", type=Path)
    for command in (trace, ocr, layer, shapes, compose):
        command.add_argument("--input-kind", required=True, choices=["diagram"],
                             help="must affirm the input is a diagram, not raw experimental data")
    args = parser.parse_args()
    try:
        if args.operation == "ocr":
            result = recognize_labels(args.input, args.output, language=args.lang, tessdata=args.tessdata,
                                      regions=args.region)
        elif args.operation == "text-layer":
            result = export_label_layer(args.input, args.manifest, args.output)
        elif args.operation == "compose":
            from .compose import compose_diagram
            result = compose_diagram(args.input, args.manifest, args.output)
        elif args.operation == "shapes":
            from .shapes import export_candidate_shapes
            result = export_candidate_shapes(args.input, args.output)
        elif args.engine == FUSION_ENGINE:
            from .fusion import reconstruct
            from .cell_engine import LocalCellRuntime
            if bool(args.cell_checkout)!=bool(args.cell_python):
                raise ValueError("Supply both optional cell runtime paths, or neither")
            runtime=LocalCellRuntime(args.cell_checkout,args.cell_python) if args.cell_checkout else None
            result=reconstruct(args.input,args.output,cell_runtime=runtime,overwrite=args.overwrite)
        elif args.engine != "free-svg":
            from .cell_engine import LocalCellRuntime, trace_cell
            if args.quality != "style":
                raise ValueError("Free-Svg quality presets do not apply to cell-su7free")
            if args.cell_checkout is None or args.cell_python is None:
                raise ValueError("Cell engine requires --cell-checkout and --cell-python")
            runtime = LocalCellRuntime(args.cell_checkout, args.cell_python)
            result = trace_cell(args.input, args.output, runtime=runtime, engine=args.engine,
                                overwrite=args.overwrite)
        else:
            result = trace_diagram(args.input, args.output, quality=args.quality, overwrite=args.overwrite)
            result["engine"] = "free-svg"
    except (OSError, ValueError, RuntimeError) as error:
        print(f"vectorstudio: {error}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0
