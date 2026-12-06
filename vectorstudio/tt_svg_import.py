"""Local import of user-downloaded third-party SVGs, no provider requests.

Do not assume that a model name or a .svg suffix proves vector editability.
Full figures are separate from reusable single-object artwork.
"""
import argparse,hashlib,json
from pathlib import Path
from .asset_library import Library
from .generated_vault import Vault,atomic,read
from .image_svg import accept_svg,MAX_ASSET

def import_svg(path,library,*,purpose="figure",query=None,prompt=None,style="scientific",job_id=None):
    if purpose not in ("figure","asset"):raise ValueError("Invalid import purpose")
    if Path(path).suffix.lower()!=".svg":raise ValueError("Select the original SVG file")
    data=read(path,MAX_ASSET)
    doc,report=accept_svg(data,purpose=purpose)
    digest=hashlib.sha256(data).hexdigest()
    report.update({"source_sha256":digest,"source_provider":"tt_image_2.6","source_identity_verified":False,
                   "network_requests":0,"paid_requests":0,"publication_ready":False})
    if purpose=="asset":
        if not query or not prompt:raise ValueError("Provide concept and original prompt (or explicitly recorded unknown prompt)")
        v=Vault(library)
        if job_id is None:
            job=v.reserve(query,prompt,"tt_image_2.6",style)
            if not job["created"] and not any(r["id"]==job["id"] and r["provider"]=="tt_image_2.6" for r in v.lookup(query,style)):
                raise ValueError("Existing cross-provider job; explicitly select its ID in the vault instead of creating a duplicate")
            job_id=job["id"]
        if type(job_id) is not int or not any(r["id"]==job_id and r["provider"]=="tt_image_2.6" for r in v.lookup(query,style)):
            raise ValueError("Selected job does not match concept/style/source")
        candidate=v.add_file(job_id,path)
        if candidate["hash"]!=digest:raise ValueError("Source changed during import")
        return doc,{**report,"job_id":job_id,"candidate":candidate,"asset_approval_required":True}
    # A complete figure may contain text. Never auto-register it as a cell.
    root=library.root/"generated_assets"/"figures"/digest
    root.mkdir(parents=True,exist_ok=True)
    original=root/"original.svg"
    if original.exists():
        if hashlib.sha256(read(original,MAX_ASSET)).hexdigest()!=digest:raise ValueError("Cached source changed")
    else:atomic(original,data)
    from .svg_document import xml
    import io
    atomic(root/"editable.svg",xml(doc.root))
    buf=io.BytesIO();doc.preview().save(buf,format="PNG");atomic(root/"preview.png",buf.getvalue())
    report["cache_directory"]=str(root)
    report["asset_approval_required"]=False
    atomic(root/"report.json",json.dumps(report,ensure_ascii=False,indent=2).encode())
    return doc,report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path);p.add_argument("--library",type=Path);p.add_argument("--purpose",choices=("figure","asset"),default="figure")
    p.add_argument("--query");p.add_argument("--prompt",type=Path);p.add_argument("--style",default="scientific");p.add_argument("--job-id",type=int)
    a=p.parse_args(argv)
    _,report=import_svg(a.source,Library(a.library),purpose=a.purpose,query=a.query,prompt=read(a.prompt,64000).decode("utf-8") if a.prompt else None,style=a.style,job_id=a.job_id)
    print(json.dumps(report,ensure_ascii=False));return 0
if __name__=="__main__":raise SystemExit(main())
