"""Report installed Windows distributions and license-file metadata.
This is an inventory of the build environment, not a frozen-file license
clearance. No copying or uploading third-party binaries or license contents.
"""
import argparse,hashlib,json
from importlib import metadata
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    rows=[]
    for dist in metadata.distributions():
        m=dist.metadata
        notices=[]
        for f in dist.files or ():
            name=f.name.lower()
            if not ("license" in name or "licence" in name or "notice" in name or name.startswith("copying")):
                continue
            file=Path(dist.locate_file(f))
            if file.is_file() and file.stat().st_size<=8*1024*1024:
                notices.append({"path":str(f),"bytes":file.stat().st_size,"sha256":hashlib.sha256(file.read_bytes()).hexdigest()})
        rows.append({"name":m.get("Name"),"version":dist.version,"license_expression":m.get("License-Expression"),
                     "license_classifiers":[v for v in m.get_all("Classifier",[]) if v.startswith("License ::")],
                     "declared_license_files":m.get_all("License-File",[]),"observed_notice_files":notices})
    rows.sort(key=lambda r:(r["name"] or "").lower())
    report={"scope":"installed build environment; not exact frozen dependency membership or redistribution approval",
            "distributions":rows,"count":len(rows)}
    a.output.write_text(json.dumps(report,ensure_ascii=True,indent=2),encoding="utf-8")
    print("PACKAGE_INVENTORY_RESULT",json.dumps({"count":len(rows),"with_notice_files":sum(bool(r["observed_notice_files"]) for r in rows)}),flush=True)
if __name__=="__main__":main()
