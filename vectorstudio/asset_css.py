"""Bounded static CSS subset for vector assets; no network or browser.

Only local simple selectors (tag, #id, .class, combinations, comma lists).
Unsupported syntax is rejected instead of silently dropping visual styles.
Caller compares actual renders after flattening.
"""
import re
from xml.etree import ElementTree as ET
from copy import deepcopy

SVG="{http://www.w3.org/2000/svg}"
NAME=r"[A-Za-z_][A-Za-z0-9_-]{0,127}"
SELECTOR=re.compile(r"(?P<tag>[A-Za-z][A-Za-z0-9]*|\*)?(?P<qual>(?:[.#]"+NAME+r")*)\Z")
QUAL=re.compile(r"([.#])("+NAME+r")")
LOCAL=re.compile(r"url\(\s*#[A-Za-z_][A-Za-z0-9_.:-]{0,127}\s*\)\Z")


def declarations(raw,paint):
    if len(raw)>100_000 or any(c in raw for c in ("\\","@","{","}","/*","!")):
        raise ValueError("Unsupported CSS declaration syntax")
    result={}
    for field in raw.split(";"):
        if not field.strip():continue
        k,sep,v=field.partition(":");k=k.strip();v=v.strip()
        if not sep or not v:raise ValueError("Invalid CSS declaration")
        if k=="enable-background" and re.fullmatch(r"(?:new|accumulate)(?:\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+[-+0-9.eE]+\s+[-+0-9.eE]+)?",v):
            continue # no filter/effect permitted; render gate checks
        if k=="vector-effect" and v=="none":continue
        if k=="isolation" and v in {"auto","isolate"}:continue # no blend modes or filters permitted
        # These editor hints/defaults are not needed by native geometry.
        # Non-default blending remains unsupported; the caller's exact
        # pre/post render gate must pass for every removed declaration.
        if k=="mix-blend-mode" and v=="normal":continue
        if k=="-inkscape-font-specification" and len(v)<=256 and re.fullmatch(r"[\w .,'\"+\-]+",v):continue
        if k=="-inkscape-stroke" and v=="none":continue
        if k=="text-align" and v in {"start","end","left","right","center","justify"}:continue
        if k=="font-variation-settings" and v=="normal":continue
        if k=="font-variant-ligatures" and v=="normal":continue
        if k=="white-space" and v=="normal":continue
        if k=="color-interpolation-filters" and v in {"auto","sRGB","linearRGB"}:continue
        if k not in paint:raise ValueError("Unsupported inline CSS property: "+k[:60])
        if re.search(r"(?i)(?:url\s*\(|https?:|data:|javascript:)",v):
            quoted=re.fullmatch(r"""url\(\s*(['"])#([A-Za-z_][A-Za-z0-9_.:-]{0,127})\1\s*\)""",v)
            if quoted:v="url(#"+quoted[2]+")"
            if k not in {"fill","stroke","clip-path"} or not LOCAL.fullmatch(v):
                raise ValueError("External or unsupported CSS reference")
        result[k]=v
    return result

def selector(raw):
    m=SELECTOR.fullmatch(raw.strip())
    if not m or not (m["tag"] or m["qual"]):raise ValueError("Unsupported CSS selector")
    quals=QUAL.findall(m["qual"])
    return m["tag"],quals,(sum(q=="#" for q,_ in quals),sum(q=="." for q,_ in quals),int(m["tag"] not in {None,"*"}))

def match(node,rule):
    name,quals,_=rule
    if name not in {None,"*"} and node.tag!=SVG+name:return False
    classes=set(node.get("class","").split())
    return all(node.get("id")==v if k=="#" else v in classes for k,v in quals)

def flatten(root,paint):
    """Return a validated reference copy if author CSS was present."""
    nodes=list(root.iter())
    if len(nodes)>5000:raise ValueError("SVG asset exceeds element limit")
    parents={child:parent for parent in nodes for child in parent}
    sheets=[n for n in nodes if n.tag==SVG+"style"]
    rules=[]
    for sheet in sheets:
        if parents.get(sheet) is not root and parents.get(sheet,root).tag!=SVG+"defs":
            raise ValueError("Unsupported nested stylesheet")
        if len(sheet) or set(sheet.attrib)-{"type","id"} or sheet.get("type","text/css")!="text/css":
            raise ValueError("Unsupported stylesheet metadata")
        raw=sheet.text or ""
        if len(raw)>100_000:raise ValueError("Stylesheet exceeds limit")
        raw=re.sub(r"/\*[\s\S]*?\*/","",raw)
        if any(c in raw for c in ("\\","@","/*","!")):raise ValueError("Unsupported CSS stylesheet")
        while raw.strip():
            m=re.match(r"\s*([^{}]+)\{([^{}]*)\}",raw)
            if not m:raise ValueError("Unsupported CSS rule")
            values=declarations(m[2],paint)
            for item in m[1].split(","):
                rules.append((selector(item),values))
                if len(rules)>512:raise ValueError("Too many CSS selectors")
            raw=raw[m.end():]
    inline={}
    for node in nodes:
        if node in sheets:continue
        inline[node]=declarations(node.get("style",""),paint)
    reference=deepcopy(root) if sheets or any(node.get("style") for node in nodes) else None
    # Presentation attributes rank below stylesheet declarations, inline above.
    for node in nodes:
        if node in sheets:continue
        winners={}
        for i,(rule,values) in enumerate(rules):
            if not match(node,rule):continue
            priority=(*rule[2],i)
            for k,v in values.items():
                if k not in winners or priority>=winners[k][0]:winners[k]=(priority,v)
        for k,(_,v) in winners.items():node.set(k,v)
        for k,v in inline[node].items():node.set(k,v)
        node.attrib.pop("class",None);node.attrib.pop("style",None)
    for sheet in sheets:parents[sheet].remove(sheet)
    return reference
