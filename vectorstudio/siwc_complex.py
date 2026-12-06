"""Official subscription inference proposes composition geometry, not biology."""
import json,http.client,ssl
from .ai_scene import validate as scene_validate
from .complex_scene import loads,validate
from .siwc import collect_sse
def parse(scene,raw):
    scene=scene_validate(scene)
    if not isinstance(raw,str) or len(raw)>128*1024:raise ValueError("Layout response too large")
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("Duplicate layout key")
            d[k]=v
        return d
    obj=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(obj,dict) or set(obj)!={"canvas","regions","placements"}:raise ValueError("Expected geometry only")
    return validate({"version":1,"scene":scene,**obj})
def propose(scene,session,model,*,consent=False,timeout=120):
    if consent is not True:raise ValueError("Authorize sending scene description to ChatGPT")
    if not isinstance(model,str) or not 1<=len(model)<=200:raise ValueError("Select a permitted model")
    scene=scene_validate(scene)
    compact={"mode":scene["mode"],"title":scene["title"],"nodes":[{k:v for k,v in n.items() if k in ("id","kind","label","asset_query","params","size")} for n in scene["nodes"]],"edges":scene["edges"]}
    instructions=("You are a scientific composition designer. Use the existing nodes and edges as data. Return JSON only, with canvas [width,height] integers (640 to 4000, max 8 million pixels), regions array and placements array. "
        "Region: id, parent (canvas or an earlier region id), kind (panel/compartment/inset), label, box [left,top,width,height] normalized to parent, optional fill/stroke hex colors. Max16, depth3, sibling regions must not overlap. "
        "Placement: node (exact existing id), region (canvas or region id), box normalized to region interior, layer integer -10 to 10. Every existing node exactly once, nonoverlapping, provide room for label and arrows. "
        "Use compartments only when user information supports them, no invented biological localization; when unclear use neutral panels. No new nodes or relationships, no SVG/code. Return only canvas, regions, placements.")
    body={"model":model,"store":False,"stream":True,"instructions":instructions,"input":[{"role":"user","content":[{"type":"input_text","text":json.dumps(compact,ensure_ascii=False)}]}]}
    conn=http.client.HTTPSConnection("api.openai.com",timeout=timeout,context=ssl.create_default_context())
    try:
        conn.request("POST","/v1/responses",json.dumps(body).encode(),{**session.bearer(),"Content-Type":"application/json","Accept":"text/event-stream"})
        response=conn.getresponse()
        if response.status!=200:raise RuntimeError("Official composition inference HTTP "+str(response.status)+"; no paid fallback")
        return parse(scene,collect_sse(response))
    finally:conn.close()
