"""Local style descriptors for validated SVGs, without mutating artwork.

Color statistics are heuristic visual cues, not biological semantics, style
identity, or permission to recolor. Use original art unless a human approves
an explicit change.
"""
import colorsys
from collections import Counter
from PIL import Image
from .asset_svg import normalize

def describe(data):
    _,im=normalize(data)
    im=im.convert("RGBA")
    im.thumbnail((128,128))
    pixels=[(r,g,b) for r,g,b,a in im.getdata() if a>=160 and min(r,g,b)<244]
    if not pixels:return {"style":"low_contrast","palette":[],"colored_fraction":0.0,"foreground_samples":0}
    chroma=[colorsys.rgb_to_hsv(r/255,g/255,b/255)[1] for r,g,b in pixels]
    colored=sum(s>.18 for s in chroma)/len(pixels)
    sample=Image.new("RGB",(len(pixels),1));sample.putdata(pixels)
    quant=sample.quantize(colors=8)
    pal=quant.getpalette()
    counts=Counter(quant.getdata())
    colors=[]
    for idx,n in counts.most_common():
        rgb=pal[idx*3:idx*3+3]
        if n/len(pixels)>=.05:
            colors.append({"hex":"#"+"".join(f"{v:02X}" for v in rgb),"fraction":round(n/len(pixels),3)})
    style="monochrome" if colored<.10 else "limited_color" if len(colors)<=3 else "multicolor_or_shaded"
    return {"style":style,"palette":colors,"colored_fraction":round(colored,3),"foreground_samples":len(pixels)}

def audit(library,asset_records):
    records=[];memo={}
    for row in asset_records:
        key=row["asset_id"]
        if key not in memo:memo[key]=describe(library.get(key))
        records.append({"node":row["node"],"asset_id":key,**memo[key]})
    styles=Counter(r["style"] for r in records)
    return {"records":records,"styles":dict(styles),"mixed_style_hint":len(styles)>1,
        "scope":"Approximate visible color statistics only; no automatic recoloring or biological identity inference.",
        "artwork_changed":False,"visual_review_required":True}
