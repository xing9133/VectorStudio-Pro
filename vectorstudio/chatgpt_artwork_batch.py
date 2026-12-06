"""Manual ChatGPT image collaboration, not a browser/API automation client.

Only missing-index items are queued by default. No network access, cookies,
tokens, paid API requests, scraping, or automatic generation. User supplies
downloaded artwork. Raster files remain raster references until reconstructed.
"""
import argparse,hashlib,io,json
from pathlib import Path
from PIL import Image
from .ai_scene import validate,loads,dumps
from .ai_asset_first import plan
from .ai_patch import revision
from .asset_library import Library
from .image_svg import accept_svg,MAX_ASSET
from .image_scene_bridge import bind
from .tt_image_provider import raster_prompt

MAX_RASTER=24*1024*1024

def batch(scene,library,*,limit=10):
    if type(limit) is not int or not 1<=limit<=10:raise ValueError("Batch size must be 1–10")
    original=validate(scene)
    prepared,report=plan(original,library,download=False)
    missing=[r for r in report["records"] if r.get("generation_needed") is True and r["decision"]=="no_match_in_index"]
    nodes={n["id"]:n for n in original["nodes"]}
    from .generated_vault import Vault
    vault=Vault(library)
    jobs=[];cached=0
    for r in missing:
        if len(jobs)>=limit:break
        node=nodes[r["node"]]
        brief="Draw a scientifically recognizable isolated "+r["query"]+". Requested illustration label: "+node["label"]+". Do not include the label in the artwork."
        prompt=raster_prompt(brief,"asset")
        reserved=vault.reserve(r["query"],prompt)
        if not reserved["created"]:
            cached+=1;continue
        jobs.append({"node":node["id"],"label":node["label"],"query":r["query"],
                     "prompt":prompt,"vault_job_id":reserved["id"],"status":"awaiting_manual_image"})
    return prepared,{"version":1,"mode":"manual_chatgpt","base_revision":revision(prepared),"jobs":jobs,
                    "remaining_missing":max(0,len(missing)-len(jobs)-cached),
                    "cached_or_duplicate_jobs":cached+sum(r["decision"]=="cached_generation_review" for r in report["records"]),
                    "excluded_pending_review":sum(r["decision"] in {"catalog_download_pending","candidate_review_required","catalog_import_failed","catalog_not_available"} for r in report["records"]),
                    "network_requests":0,"generation_is_manual":True}

def resume_pending(library,*,limit=10):
    """Recover already reserved manual prompts after restart. No new jobs.
    Pending means reserved, not proof the user has not generated the image.
    """
    if type(limit) is not int or not 1<=limit<=10:raise ValueError("Batch limit 1–10")
    from .generated_vault import Vault
    v=Vault(library)
    with v.connect() as c:
        rows=c.execute("SELECT id,query,prompt FROM jobs WHERE provider='chatgpt_web' AND state='pending' ORDER BY id LIMIT ?",(limit,)).fetchall()
    return {"version":1,"mode":"manual_chatgpt_recovery","jobs":[{"node":"vault-"+str(r["id"]),"vault_job_id":r["id"],"label":r["query"],"query":r["query"],"prompt":r["prompt"],"status":"awaiting_manual_image"} for r in rows],
            "network_requests":0,"generation_is_manual":True,"warning":"Recover existing prompts only; check downloads and ChatGPT history before regenerating."}

def instructions(manifest):
    lines=["Generate the following independent biomedical illustrations as separate images (not a contact sheet).",
           "Keep a consistent professional scientific illustration style. Use a pure white background, no labels, no arrows, no decorative shadows, and generous margins.",
           "If the current image interface cannot generate all requested images in one turn, split the tasks into smaller batches. Do not invent scientific structures or relationships.",""]
    if manifest.get("mode")=="manual_chatgpt_recovery":lines.extend(["RECOVERED EXISTING TASKS: check existing ChatGPT results/downloads before generating again.",""])
    pending=[j for j in manifest["jobs"] if j.get("status")=="awaiting_manual_image"]
    for i,job in enumerate(pending,1):
        lines.extend([f"{i}. Task {job['node']}: {job['label']}",job["prompt"],""])
    if not pending:lines.append("No confirmed missing-index artwork in this batch. Review catalog candidates first.")
    return "\n".join(lines)

def import_reference(path,output):
    """Validate decoded raster locally and write a new PNG reference only."""
    with Path(path).open("rb") as f:data=f.read(MAX_RASTER+1)
    if len(data)>MAX_RASTER:raise ValueError("Reference too large")
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in {"PNG","JPEG","WEBP"} or getattr(im,"n_frames",1)!=1 or im.width*im.height>16_000_000:
            raise ValueError("Expected bounded static PNG/JPEG/WebP")
        size=im.size;im.load();clean=im.convert("RGBA")
    output=Path(output)
    if output.suffix.lower()!=".png":raise ValueError("Use a new PNG reference path")
    with output.open("xb") as f:clean.save(f,format="PNG")
    return {"source_sha256":hashlib.sha256(data).hexdigest(),"width":size[0],"height":size[1],
            "output":str(output),"status":"raster_reference_needs_vectorization","editable_vector":False}

def bind_reviewed(scene,manifest,node_id,library,svg,*,reviewed=False):
    if reviewed is not True:raise ValueError("Review scientific identity, artwork provenance and rights before importing")
    if manifest.get("version")!=1 or manifest.get("mode")!="manual_chatgpt" or revision(scene)!=manifest.get("base_revision"):
        raise ValueError("Batch revision changed; use the original prepared scene")
    jobs=manifest.get("jobs",[])
    if not isinstance(jobs,list) or len(jobs)>10 or any(not isinstance(j,dict) for j in jobs) or sum(j.get("node")==node_id and j.get("status")=="awaiting_manual_image" for j in jobs)!=1:
        raise ValueError("Node not uniquely present in batch")
    node=next(n for n in validate(scene)["nodes"] if n["id"]==node_id)
    with Path(svg).open("rb") as f:data=f.read(MAX_ASSET+1)
    accept_svg(data,purpose="asset")
    from .generated_vault import Vault
    vault=Vault(library)
    job=next(j for j in jobs if j["node"]==node_id)
    jid=job.get("vault_job_id")
    if type(jid) is not int:raise ValueError("Batch has no persistent vault job; import through vault")
    if not any(r["id"]==jid for r in vault.lookup(job["query"])):raise ValueError("Vault job does not match query")
    candidate=vault.add_file(jid,svg)
    if candidate["state"]=="approved":
        rows=vault.rows(job["query"],limit=500)
        aid=next(r["asset_id"] for r in rows if r["candidate_id"]==candidate["id"])
    else:aid=vault.review(candidate["id"],"approve",confirmed=True)["asset_id"]
    result=bind(scene,node_id,library,aid,base_revision=manifest["base_revision"])
    # Return updated manifest so subsequent imports can bind against the new scene.
    updated={**manifest,"base_revision":revision(result),"jobs":[{**j,"status":"bound_svg","asset_id":aid} if j["node"]==node_id else j for j in jobs]}
    return result,updated

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("batch");a.add_argument("scene",type=Path);a.add_argument("--library",type=Path);a.add_argument("--output",type=Path,required=True);a.add_argument("--limit",type=int,default=10)
    a=sub.add_parser("reference");a.add_argument("source",type=Path);a.add_argument("--output",type=Path,required=True)
    a=sub.add_parser("bind");a.add_argument("scene",type=Path);a.add_argument("manifest",type=Path);a.add_argument("svg",type=Path);a.add_argument("--node",required=True);a.add_argument("--library",type=Path);a.add_argument("--output",type=Path,required=True);a.add_argument("--reviewed",action="store_true",required=True)
    a=p.parse_args(argv)
    if a.command=="reference":print(json.dumps(import_reference(a.source,a.output)));return 0
    from .ai_draw import read
    scene=loads(read(a.scene));lib=Library(a.library)
    if a.command=="batch":scene,manifest=batch(scene,lib,limit=a.limit)
    else:scene,manifest=bind_reviewed(scene,json.loads(read(a.manifest)),a.node,lib,a.svg,reviewed=a.reviewed)
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/"scene.json").write_text(dumps(scene),encoding="utf-8")
    (a.output/"batch.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    (a.output/"prompts.txt").write_text(instructions(manifest),encoding="utf-8")
    print(json.dumps(manifest,ensure_ascii=True));return 0
if __name__=="__main__":raise SystemExit(main())
