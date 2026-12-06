"""Resumable, bounded public catalog intake into one local AssetHub.

One writer per library is recommended. Outcomes are scoped to catalog snapshot
and explicit importer revision. Failed records can be retried deliberately;
successful records are skipped only while their local SVG still verifies.
"""
import argparse,json,sqlite3,time
from collections import Counter
from contextlib import closing
from pathlib import Path
from .asset_library import Library
from .asset_store import filehash,write_atomic
from . import asset_biocartoon as catalog

REVISION="v3.3.7-r1"
MAX_LIMIT=2000
DEFAULT_SOURCES=("healthicons","user","bioart","reactome","scidraw","togotv","phylopic","bioicons","noto","openmoji","servier")

def inventory(library):
    with library.connect() as c:
        total=c.execute("SELECT count(*) FROM assets").fetchone()[0]
        sources=c.execute("SELECT count(*) FROM sources").fetchone()[0]
        categories=[dict(r) for r in c.execute("SELECT category,count(*) AS n FROM assets GROUP BY category ORDER BY n DESC,category")]
    return {"unique_vectors":total,"source_records":sources,"categories":categories}

def run(path,library,source,*,limit=200,consent=False,retry_failed=False,revision=REVISION,pause=.15):
    if not consent:raise ValueError("Explicit download consent required")
    if not isinstance(source,str) or not source or len(source)>100 or not 1<=limit<=MAX_LIMIT or not 0<=pause<=10:
        raise ValueError("Invalid bulk intake options")
    if not isinstance(revision,str) or not 1<=len(revision)<=80:raise ValueError("Invalid revision")
    path=Path(path);snapshot=filehash(path)
    folder=library.root/"catalogs";folder.mkdir(exist_ok=True)
    with closing(catalog.open_catalog(path)) as c:
        # No query text or user images leave the local machine.
        rows=[r[0] for r in c.execute("SELECT DISTINCT id FROM assets WHERE source=? AND svg_key IS NOT NULL AND svg_key<>'' ORDER BY id LIMIT 100001",(source,))]
    if len(rows)>100000:raise ValueError("Too many source rows")
    report={"source":source,"snapshot":snapshot,"revision":revision,"candidates":len(rows),"attempted":0,"added":0,"duplicates":0,"rejected":0,"skipped":0,"remaining":0,"errors":[]}
    with closing(sqlite3.connect(folder/"bulk-intake.sqlite3",timeout=10)) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS outcomes (
            snapshot TEXT NOT NULL, revision TEXT NOT NULL, source TEXT NOT NULL,
            catalog_id TEXT NOT NULL, status TEXT NOT NULL, local_id TEXT, reason TEXT,
            PRIMARY KEY(snapshot,revision,source,catalog_id))""")
        c.commit()
        prior={r[0]:r[1:] for r in c.execute("SELECT catalog_id,status,local_id FROM outcomes WHERE snapshot=? AND revision=? AND source=?",(snapshot,revision,source))}
        for key in rows:
            state=prior.get(key)
            if state:
                status,local_id=state
                if status in ("added","duplicates"):
                    try:library.get(local_id)
                    except (OSError,ValueError,TypeError):pass
                    else:report["skipped"]+=1;continue
                elif not retry_failed:report["skipped"]+=1;continue
            if report["attempted"]>=limit:
                report["remaining"]+=1;continue
            report["attempted"]+=1;asset=None;reason=None
            try:
                asset,new=catalog.import_asset(path,library,key,consent=True)
                status="added" if new else "duplicates"
            except Exception as exc:
                status="rejected";reason=str(exc)[:160]
                if len(report["errors"])<40:report["errors"].append({"id":key,"reason":reason})
            # Commit every outcome; a crash between library add and checkpoint
            # is harmless because the next import deduplicates by content hash.
            with c:c.execute("INSERT OR REPLACE INTO outcomes VALUES(?,?,?,?,?,?,?)",(snapshot,revision,source,key,status,asset,reason))
            report[status]+=1
            if pause:time.sleep(pause)
        totals=dict(c.execute("SELECT status,count(*) FROM outcomes WHERE snapshot=? AND revision=? AND source=? GROUP BY status",(snapshot,revision,source)))
        report["checkpoint_totals"]=totals
    if filehash(path)!=snapshot:raise ValueError("Catalog changed during intake; rerun against new snapshot")
    report["inventory"]=inventory(library)
    write_atomic(folder/"bulk-last-report.json",json.dumps(report,ensure_ascii=False,indent=2).encode())
    return report

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--library",type=Path,required=True)
    p.add_argument("--source",action="append",default=[])
    p.add_argument("--limit",type=int,default=200)
    p.add_argument("--refresh",action="store_true")
    p.add_argument("--retry-failed",action="store_true")
    p.add_argument("--revision",default=REVISION)
    p.add_argument("--consent",action="store_true",required=True)
    a=p.parse_args(argv);lib=Library(a.library);path=lib.root/"catalogs"/"biocartoon.sqlite"
    if a.refresh:catalog.refresh(lib,consent=True)
    results=[]
    for source in dict.fromkeys(a.source or DEFAULT_SOURCES):
        report=run(path,lib,source,limit=a.limit,consent=True,retry_failed=a.retry_failed,revision=a.revision)
        results.append(report)
        print(json.dumps(report,ensure_ascii=True),flush=True)
    summary={"schema":1,"sources":results,"inventory":inventory(lib)}
    write_atomic(lib.root/"catalogs"/"bulk-summary.json",json.dumps(summary,ensure_ascii=False,indent=2).encode())
    print(json.dumps({"final_inventory":summary["inventory"]},ensure_ascii=True))
    return 0
if __name__=="__main__":raise SystemExit(main())
