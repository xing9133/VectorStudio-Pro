"""Local JSON interface for human/AI asset discovery; network requires explicit command."""
import argparse,json
from pathlib import Path
from .asset_library import Library
from . import asset_biocartoon as catalog

def search_assets(library,query,*,scope="both",source="",limit=20):
    if scope not in {"local","catalog","both"} or not 1<=limit<=100:raise ValueError("Invalid scope or limit")
    result={"schema":1,"query":query,"local":[],"catalog":[],"catalog_available":False}
    if scope in {"local","both"}:
        for row in library.search(query,limit=limit):
            result["local"].append({"asset_id":row["id"],"name":row["name"],"category":row["category"],"editable_vector":True,"sources":library.sources(row["id"])})
    path=library.root/"catalogs"/"biocartoon.sqlite"
    result["catalog_available"]=path.is_file()
    if scope in {"catalog","both"} and path.is_file():
        for row in catalog.search(path,query,source,limit=limit):
            result["catalog"].append({"catalog_id":row["id"],"name":row["title"],"source":row["source_name"],"category":row["category"],"license":row["license"],"author":row["author"],"source_url":row["source_url"],"svg_candidate":bool(row["svg_key"]),"editable_vector":False})
    return result

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=Path,required=True)
    sub=p.add_subparsers(dest="command",required=True)
    search=sub.add_parser("search");search.add_argument("query");search.add_argument("--scope",choices=["local","catalog","both"],default="both");search.add_argument("--source",default="");search.add_argument("--limit",type=int,default=20)
    fetch=sub.add_parser("import");fetch.add_argument("ids",nargs="+");fetch.add_argument("--consent",action="store_true",required=True)
    a=p.parse_args(argv);lib=Library(a.library)
    if a.command=="search":result=search_assets(lib,a.query,scope=a.scope,source=a.source,limit=a.limit)
    else:result=catalog.import_batch(lib.root/"catalogs"/"biocartoon.sqlite",lib,a.ids,consent=a.consent)
    print(json.dumps(result,ensure_ascii=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
