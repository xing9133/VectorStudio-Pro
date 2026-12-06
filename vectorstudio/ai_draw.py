"""Unified local scene proposal/render/revision CLI for Codex and desktop workflows."""
import argparse,json
from pathlib import Path
from .ai_scene import loads,dumps
from .ai_layout import build
from .ai_templates import mechanism,workflow,graphical_abstract
from .ai_patch import apply,revision,proposal_from_instruction
from .ai_provider import propose
from .ai_assets import candidates
from .asset_library import Library

def read(path):
    with Path(path).open("rb") as f:
        data=f.read(128*1024+1)
    if len(data)>128*1024:raise ValueError("Input exceeds limit")
    return data
def write(path,text):
    with Path(path).open("x",encoding="utf-8") as f:f.write(text)
def provider_args(p):
    p.add_argument("--provider",required=True,choices=["openai","deepseek","compatible"])
    p.add_argument("--model",required=True);p.add_argument("--endpoint");p.add_argument("--key-env")
    p.add_argument("--consent",action="store_true",required=True)
def cfg(a):
    return {k:getattr(a,k) for k in ("provider","model","endpoint","key_env","consent")}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("render");a.add_argument("scene",type=Path);a.add_argument("--output",required=True,type=Path);a.add_argument("--library",type=Path);a.add_argument("--native-only",action="store_true");a.add_argument("--catalog-download",action="store_true",help="Explicit consent for bounded catalog SVG downloads")
    a=sub.add_parser("asset-plan");a.add_argument("scene",type=Path);a.add_argument("--library",type=Path);a.add_argument("--output",required=True,type=Path);a.add_argument("--catalog-download",action="store_true")
    a=sub.add_parser("mechanism");a.add_argument("relations",type=Path);a.add_argument("--title",required=True);a.add_argument("--output",required=True,type=Path)
    a=sub.add_parser("workflow");a.add_argument("steps",type=Path);a.add_argument("--title",required=True);a.add_argument("--output",required=True,type=Path)
    a=sub.add_parser("abstract");a.add_argument("sections",type=Path);a.add_argument("--title",required=True);a.add_argument("--output",required=True,type=Path)
    a=sub.add_parser("propose");a.add_argument("description",type=Path);a.add_argument("--mode",choices=["mechanism","workflow","graphical_abstract"],default="mechanism");a.add_argument("--output",required=True,type=Path);provider_args(a)
    a=sub.add_parser("revision");a.add_argument("scene",type=Path)
    a=sub.add_parser("patch");a.add_argument("scene",type=Path);a.add_argument("patch",type=Path);a.add_argument("--output",required=True,type=Path)
    a=sub.add_parser("propose-edit");a.add_argument("scene",type=Path);a.add_argument("instruction",type=Path);a.add_argument("--output",required=True,type=Path);provider_args(a)
    a=sub.add_parser("assets");a.add_argument("query");a.add_argument("--library",required=True,type=Path)
    a=sub.add_parser("bind-artwork");a.add_argument("scene",type=Path);a.add_argument("--node",required=True);a.add_argument("--asset-id",required=True);a.add_argument("--library",required=True,type=Path);a.add_argument("--base-revision",required=True);a.add_argument("--output",required=True,type=Path)
    args=p.parse_args(argv)
    if args.command=="render":
        scene=loads(read(args.scene));lib=Library(args.library)
        retrieval=None
        if not args.native_only:
            from .ai_asset_first import plan
            scene,retrieval=plan(scene,lib,download=args.catalog_download)
        doc,report=build(scene,lib)
        if retrieval is not None:report["asset_retrieval"]=retrieval
        # Create a new directory only, never overwrite a manual project.
        folder=args.output;folder.mkdir(parents=True,exist_ok=False)
        doc.export(folder/"drawing.svg");doc.preview().save(folder/"preview.png")
        write(folder/"scene.json",dumps(scene));write(folder/"report.json",json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=True));return 0
    if args.command=="asset-plan":
        from .ai_asset_first import plan
        scene,report=plan(loads(read(args.scene)),Library(args.library),download=args.catalog_download)
        args.output.mkdir(parents=True,exist_ok=False)
        write(args.output/"scene.json",dumps(scene));write(args.output/"retrieval.json",json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(report,ensure_ascii=True));return 0
    if args.command=="bind-artwork":
        from .image_scene_bridge import bind
        result=bind(loads(read(args.scene)),args.node,Library(args.library),args.asset_id,base_revision=args.base_revision)
        write(args.output,dumps(result));return 0
    if args.command=="revision":print(revision(loads(read(args.scene))));return 0
    if args.command=="assets":print(json.dumps(candidates(Library(args.library),args.query),ensure_ascii=True));return 0
    if args.command=="propose-edit":
        patch=proposal_from_instruction(loads(read(args.scene)),read(args.instruction).decode("utf-8"),**cfg(args))
        write(args.output,json.dumps(patch,ensure_ascii=False,indent=2));return 0
    if args.command=="patch":scene=apply(loads(read(args.scene)),json.loads(read(args.patch)))
    elif args.command=="mechanism":scene=mechanism(args.title,read(args.relations).decode("utf-8"))
    elif args.command=="workflow":scene=workflow(args.title,json.loads(read(args.steps)))
    elif args.command=="abstract":
        items=json.loads(read(args.sections));scene=graphical_abstract(args.title,*items)
    else:scene=propose(read(args.description).decode("utf-8"),mode=args.mode,**cfg(args))
    write(args.output,dumps(scene));return 0
if __name__=="__main__":raise SystemExit(main())
