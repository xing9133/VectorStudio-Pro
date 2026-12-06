"""Image-model SVG generation, with strict local vector acceptance.

OpenAI Images API returns SVG XML in data[0].b64_json on supported projects.
No automatic fallback to PNG, and no claim of semantic editability or fidelity
to an unseen reference image. No credentials or prompts are stored.
"""
import base64,json,os,urllib.request,urllib.error,tempfile,re
from pathlib import Path
from collections import Counter
from .ai_provider import NoRedirect
from .asset_svg import normalize,MAX_ASSET
from .svg_document import SVGDocument,tag,xml
from .asset_library import Library

MODELS=("gpt-image-2.6-sunburst","gpt-image-2.6-flare","gpt-image-2.5-sunburst","gpt-image-2.5-flare")
ENDPOINT="https://api.openai.com/v1/images/generations"
MAX_RESPONSE=4*1024*1024
SIZES=("1024x1024","1536x1024","1024x1536","auto")

def art_prompt(description,*,purpose="figure"):
    if not isinstance(description,str) or not description.strip() or len(description)>12000:
        raise ValueError("Provide a bounded scientific illustration description")
    if purpose not in ("figure","asset"):raise ValueError("Unknown purpose")
    common=("Professional publication-oriented biomedical vector illustration. "
            "Use accurate biological topology, coherent restrained colors, smooth organic contours, "
            "layered shading using editable SVG gradients, consistent line widths and generous whitespace. "
            "Avoid unnecessary decoration, fake microscopy, fake quantitative data, and invented biological relations. "
            "Use closed editable paths and logical named groups. Do not embed raster images or external content. ")
    if purpose=="asset":
        common+="Draw only ONE isolated requested biological object, complete silhouette, centered, no text, no arrows, no background scenery, transparent surrounding area. "
    else:
        common+="Design a complete figure, with separate groups for compartments and each biological object. Preserve only specified relations. Use actual SVG text for labels where feasible, not glyph outlines. "
    return common+"\nUser-approved drawing brief:\n"+description.strip()

def accept_svg(data,*,purpose="figure"):
    # Reuse the existing strict static asset allowlist / local reference
    # materialization. Unsupported SVG is refused, not silently rasterized.
    normalized,_=normalize(data)
    from xml.etree import ElementTree as ET
    root=ET.fromstring(normalized)
    # The asset normalizer uses 512px for caching; use a larger bounded
    # viewport for complete figure editing without altering geometry.
    if purpose=="figure":
        _,_,w,h=map(float,root.get("viewBox").split())
        scale=1600/max(w,h)
        root.set("width",format(w*scale,".12g"));root.set("height",format(h*scale,".12g"))
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"accepted.svg";path.write_bytes(xml(root));doc=SVGDocument(path)
    tags=Counter(tag(n) for n in doc.root.iter())
    counts=Counter(tag(n) for n in doc.nodes.values())
    if not sum(counts[k] for k in ("path","rect","ellipse","circle","line","polygon","polyline")):
        raise ValueError("No editable drawing primitives")
    labels=["".join(n.itertext()) for n in doc.nodes.values() if tag(n)=="text"]
    if purpose=="asset" and labels:raise ValueError("Asset contains live text; request text-free artwork")
    report={"purpose":purpose,"editable_objects":len(doc.nodes),"editable_paths":counts["path"],
            "groups":counts["g"],"live_text_count":len(labels),"live_text":labels,
            "gradients":tags["linearGradient"]+tags["radialGradient"],"raster_nodes":0,
            "semantic_grouping_verified":False,"reference_similarity_verified":False,
            "scientific_review_required":True,"publication_ready":False}
    return doc,report

def generate(description,*,model="gpt-image-2.6-sunburst",purpose="figure",size="1536x1024",quality="high",consent=False,timeout=240):
    if consent is not True:raise ValueError("Explicit consent required for sending drawing brief to OpenAI")
    if model not in MODELS or size not in SIZES or quality not in {"medium","high","xhigh","max"}:
        raise ValueError("Unsupported image generation settings")
    key=os.environ.get("OPENAI_API_KEY")
    if not key or any(c in key for c in "\r\n"):raise ValueError("Set OPENAI_API_KEY in the environment")
    body={"model":model,"prompt":art_prompt(description,purpose=purpose),"size":size,"quality":quality,
          "complexity":"high","output_format":"svg","n":1}
    req=urllib.request.Request(ENDPOINT,data=json.dumps(body).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},method="POST")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=timeout) as response:
            raw=response.read(MAX_RESPONSE+1)
    except urllib.error.HTTPError as exc:raise RuntimeError("Image SVG request rejected (HTTP "+str(exc.code)+"); verify model and project SVG access. No raster fallback was requested.") from None
    except (urllib.error.URLError,TimeoutError):raise RuntimeError("Image request failed; verify connectivity") from None
    if len(raw)>MAX_RESPONSE:raise ValueError("Image API response exceeds size limit")
    payload=json.loads(raw)
    if payload.get("output_format","svg")!="svg":raise ValueError("Unexpected non-SVG API output")
    try:
        encoded=payload["data"][0]["b64_json"]
        data=base64.b64decode(encoded,validate=True)
    except (KeyError,IndexError,TypeError,ValueError):raise ValueError("Missing or invalid SVG output") from None
    if len(data)>MAX_ASSET:raise ValueError("Generated SVG exceeds strict local import size limit")
    doc,report=accept_svg(data,purpose=purpose)
    report.update({"model":model,"format":"svg","provider":"OpenAI","provider_response_received":True})
    return doc,report,data

def store_asset(library,data,name,model):
    if model not in MODELS:raise ValueError("Unknown image model")
    accept_svg(data,purpose="asset")
    return library.add(data,name,category="AI generated / review required",
        provenance="OpenAI image model "+model+"; user-approved generated illustration",
        license="Review required: AI-generated artwork; verify rights and target journal policy")
