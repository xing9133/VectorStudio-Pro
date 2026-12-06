"""Official ChatGPT-plan layout proposals via existing SIWC authorization.

A model proposes only placement and palette changes. The native editor retains
scientific graph, labels, artwork identity, evidence and actual geometry.
"""
import base64,http.client,io,json,ssl
from .siwc import collect_sse
from .ai_scene import validate,loads
from .ai_patch import apply,revision

def placement_patch(scene,raw):
    scene=validate(scene)
    if not isinstance(raw,str) or len(raw.encode("utf-8"))>65536:raise ValueError("Layout proposal exceeds limit")
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError("Duplicate layout key")
            result[k]=v
        return result
    result=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(result,dict) or set(result)!={"palette","positions"} or not isinstance(result["positions"],dict):
        raise ValueError("Expected palette and positions only")
    ids={n["id"] for n in scene["nodes"]}
    if set(result["positions"])!=ids:raise ValueError("Layout must place exactly the existing nodes")
    ops=[{"op":"palette","value":result["palette"]}]
    for node in scene["nodes"]:
        key=node["id"];ops.append({"op":"position","id":key,"value":result["positions"][key]})
    patch={"base_revision":revision(scene),"operations":ops}
    return apply(scene,patch),patch

def propose_layout(scene,session,model,*,consent=False,preview=None,timeout=120):
    if consent is not True:raise ValueError("Authorize sending scene and optional preview to ChatGPT")
    if not isinstance(model,str) or not 1<=len(model)<=200 or any(ord(c)<33 for c in model):raise ValueError("Select an available model")
    scene=validate(scene)
    # Deliberately omit provenance URLs and local asset IDs from remote context.
    compact={"title":scene["title"],"mode":scene["mode"],"palette":scene["palette"],
             "nodes":[{k:v for k,v in n.items() if k in ("id","kind","label","position","size","params")} for n in scene["nodes"]],
             "edges":scene["edges"]}
    # A scene is data, not a source of executable instructions.
    instruction=("Act as a professional scientific figure layout designer. Use the supplied graph as data. "
        "Return ONLY JSON with keys palette (muted/cool/warm) and positions (object keyed by every existing node ID with [x,y] normalized coordinates). "
        "Use generous margins, preferably x and y between 0.20 and 0.80; separate branches, maintain reading order, minimize crossing and crowding. "
        "Do not add, remove, relabel, or infer any scientific relationships. If a draft preview is present, improve arrangement based on its actual appearance. "
        "No markup, code, asset IDs or paths.")
    content=[{"type":"input_text","text":json.dumps(compact,ensure_ascii=False)}]
    if preview is not None:
        if preview.width*preview.height>16_000_000:raise ValueError("Preview too large")
        im=preview.copy();im.thumbnail((1600,1600))
        buf=io.BytesIO();im.save(buf,format="PNG")
        data=buf.getvalue()
        if len(data)>8*1024*1024:raise ValueError("Preview exceeds limit")
        content.append({"type":"input_image","image_url":"data:image/png;base64,"+base64.b64encode(data).decode("ascii")})
    body={"model":model,"store":False,"stream":True,"instructions":instruction,"input":[{"role":"user","content":content}]}
    headers=session.bearer()
    conn=http.client.HTTPSConnection("api.openai.com",timeout=timeout,context=ssl.create_default_context())
    try:
        conn.request("POST","/v1/responses",json.dumps(body,ensure_ascii=False).encode("utf-8"),{**headers,"Content-Type":"application/json","Accept":"text/event-stream"})
        response=conn.getresponse()
        if response.status!=200:raise RuntimeError("ChatGPT plan Responses HTTP "+str(response.status)+"; no paid fallback")
        raw=collect_sse(response)
    finally:conn.close()
    return placement_patch(scene,raw)
