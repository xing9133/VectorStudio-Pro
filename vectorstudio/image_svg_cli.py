"""Generate or import image-model SVG figures and isolated illustrations."""
import argparse,json
from pathlib import Path
from .image_svg import generate,accept_svg,store_asset,MODELS,MAX_ASSET
from .asset_library import Library

def read(path,limit):
    with Path(path).open("rb") as f:data=f.read(limit+1)
    if len(data)>limit:raise ValueError("Input exceeds limit")
    return data

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for command in ("generate","import"):
        a=sub.add_parser(command)
        a.add_argument("source",type=Path,help="Text brief for generate; static SVG for import")
        a.add_argument("--output",required=True,type=Path)
        a.add_argument("--purpose",choices=["figure","asset"],default="figure")
        a.add_argument("--model",choices=MODELS,default=MODELS[0])
        a.add_argument("--library",type=Path)
        a.add_argument("--name")
        if command=="generate":
            a.add_argument("--consent",action="store_true",required=True)
            a.add_argument("--quality",choices=["medium","high","xhigh","max"],default="high")
    a=p.parse_args(argv)
    if bool(a.library)!=bool(a.name) or (a.library and a.purpose!="asset"):p.error("Library storage requires --purpose asset, --library and --name")
    if a.output.exists():raise FileExistsError(a.output)
    if a.command=="generate":
        doc,report,data=generate(read(a.source,48000).decode("utf-8"),model=a.model,purpose=a.purpose,quality=a.quality,consent=a.consent)
    else:
        data=read(a.source,MAX_ASSET);doc,report=accept_svg(data,purpose=a.purpose)
        report["provider_response_received"]=False
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"source.svg").write_bytes(data)
    doc.export(a.output/"editable.svg");doc.preview().save(a.output/"preview.png")
    if a.library:
        if a.command=="generate":
            key,new=store_asset(Library(a.library),data,a.name,a.model)
        else:
            key,new=Library(a.library).add(data,a.name,category="Imported artwork / review required")
        report["library_asset"]={"id":key,"added":new}
    (a.output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
