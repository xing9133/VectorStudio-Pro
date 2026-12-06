"""Asset-first scene planning. Never invent artwork or infer biological identity.

Only explicit concept aliases qualify for automatic matching; other results
are candidates for review. Catalog records are not yet editable assets.
"""
from copy import deepcopy
import re
from .ai_scene import validate
from .asset_synonyms import groups,norm
from .ai_assets import candidates
from .asset_biocartoon import search,import_asset,exact_candidates
from .bio_components import DEFAULTS

# Native labels, modification symbols, and geometry with explicit parameters
# must remain native. Map only generic biological illustration kinds.
QUERIES={
 "microglia":"microglia","microglia_pro":"microglia",
 "astrocyte":"astrocyte","astrocyte_pro":"astrocyte",
 "macrophage":"macrophage","macrophage_pro":"macrophage",
 "neuron":"neuron","mitochondrion":"mitochondrion","mitochondrion_pro":"mitochondrion",
 "lysosome":"lysosome","nucleus":"cell nucleus","er":"endoplasmic reticulum",
 "antibody":"antibody","dna":"dna","rna":"rna",
}
def exact(name,query):
    concepts=groups(query)
    aliases=set(concepts[0]) if len(concepts)==1 else set()
    return norm(name)==norm(query) or norm(name) in aliases

def plan(scene,library,*,download=False):
    """Return reviewed-draft scene and per-node retrieval decisions.

    download=True authorizes bounded catalog imports, not image generation.
    No paid API is called. Never replace explicit asset IDs or hand-specified
    component geometry. Ambiguous candidates are retained for human selection.
    """
    original=validate(scene);result=deepcopy(original)
    path=library.root/"catalogs"/"biocartoon.sqlite"
    catalog_ready=path.is_file()
    records=[];memo={}
    for i,node in enumerate(original["nodes"]):
        key=node["id"];kind=node["kind"]
        if kind=="asset" and node.get("asset_id"):
            records.append({"node":key,"decision":"explicit_asset"});continue
        query=node.get("asset_query") if kind=="asset" else QUERIES.get(kind)
        if not query:
            records.append({"node":key,"decision":"native_required"});continue
        # Do not discard explicitly supplied geometry or colors.
        if kind!="asset" and node.get("params"):
            records.append({"node":key,"decision":"native_explicit_parameters"});continue
        if query not in memo:
            local=candidates(library,query,limit=100)
            catalog=search(path,query,limit=200,svg_only=True) if catalog_ready else []
            local_exact=[r for r in local if exact(r["name"],query)]
            catalog_exact=exact_candidates(path,query) if catalog_ready else []
            memo[query]=(local,local_exact,catalog,catalog_exact)
        local,local_exact,catalog,catalog_exact=memo[query]
        record={"node":key,"query":query,"local_candidates":len(local),"catalog_candidates":len(catalog),
          "local_shortlist":[{"id":r["asset_id"],"name":r["name"]} for r in local[:8]],
          "catalog_shortlist":[{"id":r["id"],"name":r["title"],"source":r["source_name"],"license":r["license"]} for r in (catalog_exact or catalog)[:8]],
          "catalog_available":catalog_ready}
        asset_id=None
        approved=[]
        if (library.root/"generated_assets"/"vault.sqlite3").is_file():
            from .generated_vault import Vault
            approved=Vault(library).approved(query)
        if approved:
            asset_id=approved[0]
            record["decision"]="reviewed_generated_svg";record["alternative_exact_count"]=len(approved)
        elif local_exact:
            # Stable draft selection among exact title/alias matches, not a
            # quality ranking or verification of a specific molecular form.
            asset_id=local_exact[0]["asset_id"];library.get(asset_id)
            record["decision"]="local_svg";record["alternative_exact_count"]=len(local_exact)
        elif catalog_exact:
            if not download:record["decision"]="catalog_download_pending"
            else:
                record["decision"]="catalog_import_failed"
                # Bound attempts; never retry failed candidates indefinitely.
                for candidate in catalog_exact[:16]:
                    try:
                        asset_id,_=import_asset(path,library,candidate["id"],consent=True)
                    except (ValueError,OSError,RuntimeError):continue
                    record["decision"]="catalog_svg";record["catalog_id"]=candidate["id"];break
        elif local or catalog:
            record["decision"]="candidate_review_required"
        elif not catalog_ready:
            record["decision"]="catalog_not_available"
        else:
            record["decision"]="no_match_in_index"
        if asset_id:
            new={"id":key,"kind":"asset","label":node["label"],"asset_id":asset_id,
                 "size":node.get("size",[140,120])}
            if "position" in node:new["position"]=node["position"]
            result["nodes"][i]=new;record["asset_id"]=asset_id
            record["publication_license_review_required"]=True
            record["visual_identity_review_required"]=True
        else:
            record["native_fallback"]=kind!="asset"
            record["generation_needed"]=record["decision"]=="no_match_in_index"
            if record["generation_needed"] and (library.root/"generated_assets"/"vault.sqlite3").is_file():
                from .generated_vault import Vault
                history=Vault(library).lookup(query)
                if history:
                    record["generation_needed"]=False
                    record["decision"]="cached_generation_review"
                    record["cached_jobs"]=history[:8]
        records.append(record)
    return validate(result),{"strategy":"asset_first","catalog_available":catalog_ready,
           "records":records,"automatic_paid_generation":False,"scientific_review_required":True}
