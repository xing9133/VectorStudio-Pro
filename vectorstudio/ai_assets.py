"""V3.5.2 local asset resolution: no automatic downloading or invented IDs."""
from .asset_query import search_assets
from .asset_synonyms import norm,groups

def candidates(library,query,limit=12):
    rows=search_assets(library,query,scope="local",limit=100)["local"]
    q=norm(query)
    terms={term for group in groups(query) for term in group}
    def score(r):
        name=norm(r["name"])
        return (0 if name==q else 1 if name in terms else 2,name,r["asset_id"])
    return sorted(rows,key=score)[:limit]

def resolve(library,node):
    if library is None:raise ValueError("Asset library is required")
    key=node.get("asset_id")
    if key:
        sources=library.sources(key)
        if not sources:raise ValueError("Unknown local asset ID")
    else:
        rows=candidates(library,node["asset_query"],limit=100)
        concepts=groups(node["asset_query"])
        aliases=set(concepts[0]) if len(concepts)==1 else set()
        exact=[r for r in rows if norm(r["name"])==norm(node["asset_query"]) or norm(r["name"]) in aliases]
        if len(exact)!=1:raise ValueError("Asset match is not unique; select a local asset ID for "+node["id"])
        key=exact[0]["asset_id"];sources=exact[0]["sources"]
    return key,library.get(key),sources
