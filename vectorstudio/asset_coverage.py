"""Audit discovery coverage on the actual synchronized SVG catalog.

Candidate coverage is not scientific identity, visual quality, or native
import acceptance. No artwork downloads, paid generation or user data.
"""
import argparse,json
from pathlib import Path
from .asset_biocartoon import refresh,search,counts
from .asset_library import Library
from .ai_asset_first import exact

QUERIES={
 "cell":["microglia","astrocyte","neuron","macrophage","neutrophil","monocyte","t cell","b cell","endothelial cell","fibroblast"],
 "organelle":["mitochondrion","lysosome","cell nucleus","endoplasmic reticulum","golgi apparatus","lipid droplet","ribosome","cell membrane","autophagosome","exosome"],
 "anatomy":["brain","hippocampus","lung","kidney","heart","liver","blood vessel","blood brain barrier"],
 "animal":["mouse","rat","zebrafish"],
 "apparatus":["syringe","microscope","pipette","centrifuge","test tube","culture dish","flow cytometer","western blot","pcr"],
 "molecular":["antibody","dna","rna","cholesterol","ion channel","membrane receptor","phospholipid bilayer","glycolysis"],
}
def audit(lib):
    path=lib.root/"catalogs"/"biocartoon.sqlite";inventory=counts(path)
    records=[]
    for category,queries in QUERIES.items():
        for query in queries:
            rows=search(path,query,limit=200,svg_only=True)
            matches=[r for r in rows if exact(r["title"],query)]
            records.append({"category":category,"query":query,"candidate_count_capped_200":len(rows),
                "exact_title_count_in_page":len(matches),"shortlist":[{"id":r["id"],"title":r["title"],"source":r["source_name"],"license":r["license"]} for r in (matches or rows)[:5]]})
    return {"inventory":inventory,"queries":len(records),"with_candidate":sum(r["candidate_count_capped_200"]>0 for r in records),
        "with_exact_title_in_page":sum(r["exact_title_count_in_page"]>0 for r in records),"records":records,
        "scope":"Catalog keyword discovery only; downloads, biological identity, suitability, permissions and SVG importability not certified."}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--library",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--refresh",action="store_true")
    a=p.parse_args(argv);lib=Library(a.library)
    if a.refresh:refresh(lib,consent=True)
    report=audit(lib);a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k!="records"},ensure_ascii=True));return 0
if __name__=="__main__":raise SystemExit(main())
