"""Shared text-table metadata and atomic editing of plain native SVG labels."""
import math,re
from .svg_document import tag

FIELDS={"font_family":"font-family","font_size":"font-size","fill":"fill","font_weight":"font-weight","font_style":"font-style"}
def validate_format(raw):
    if not isinstance(raw,dict) or set(raw)-FIELDS.keys():raise ValueError("Unsupported text format")
    out={}
    for k,v in raw.items():
        if k=="font_family":
            if not isinstance(v,str) or not re.fullmatch(r"[\w ,'-]{1,100}",v):raise ValueError("Invalid font family")
        elif k=="font_size":
            if type(v) not in (int,float) or not math.isfinite(v) or not 1<=v<=1000:raise ValueError("Font size must be 1–1000 SVG units")
        elif k=="fill":
            if not isinstance(v,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",v):raise ValueError("Color must be #RRGGBB")
        elif k=="font_weight" and v not in ("normal","bold"):raise ValueError("Invalid weight")
        elif k=="font_style" and v not in ("normal","italic"):raise ValueError("Invalid style")
        out[k]=v
    return out

def confidence(row):
    if row.get("manual") is True:return None
    v=row.get("ocr_confidence")
    return float(v)*100 if type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 else None

def ocr_values(row):
    fmt=validate_format(row.get("vs_text_style",{}))
    pts=row.get("ocr_polygon",[])
    try:estimate=round(max(y for x,y in pts)-min(y for x,y in pts))
    except (ValueError,TypeError):estimate=None
    score=confidence(row)
    return (row["content"],"是" if row["approved"] else "否",
            fmt.get("font_family","自动"),fmt.get("font_size",f"约 {estimate}" if estimate else "自动"),
            fmt.get("fill","自动"),"—" if score is None else f"{score:.1f}%")

def inline(node):
    return {k.strip():v.strip() for k,v in (s.split(":",1) for s in node.get("style","").split(";") if ":" in s)}

def inherited(doc,node,name,default):
    while node is not None:
        value=inline(node).get(name,node.get(name))
        if value is not None and value!="inherit":return value
        node=doc.parents.get(node)
    return default

def native_rows(doc):
    out=[]
    for key,node in doc.nodes.items():
        if tag(node)!="text":continue
        conf=node.get("data-vs-ocr-confidence")
        try:
            conf=float(conf)
            if not math.isfinite(conf) or not 0<=conf<=100:conf=None
        except (TypeError,ValueError):conf=None
        hidden=False;n=node
        while n is not None:
            hidden|=inline(n).get("display",n.get("display"))=="none" or inline(n).get("visibility",n.get("visibility"))=="hidden"
            n=doc.parents.get(n)
        out.append({"id":key,"text":"".join(node.itertext()),"font":inherited(doc,node,"font-family","sans-serif"),
                    "size":inherited(doc,node,"font-size","16"),"fill":inherited(doc,node,"fill","#000000"),
                    "weight":inherited(doc,node,"font-weight","normal"),"confidence":conf,"hidden":hidden,
                    "editable":not len(node) and not doc.is_locked(key)})
    return out

def replace_text(doc,keys,old,new):
    if not isinstance(old,str) or not old:raise ValueError("Search text must not be empty")
    if not isinstance(new,str):raise ValueError("Replacement must be text")
    edits={}
    for key in dict.fromkeys(keys):
        node=doc.nodes[key]
        if tag(node)!="text" or len(node):raise ValueError("Only plain text is editable")
        content=node.text or ""
        if old not in content:continue
        doc.require_editable(key)
        value=content.replace(old,new)
        if not value.strip() or len(value)>2000 or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff or ord(c) in (0xfffe,0xffff) for c in value):raise ValueError("Invalid replacement result")
        edits[node]=value
    def action():
        for n,v in edits.items():n.text=v
    if edits:doc.change(action)
    return len(edits)

def set_hidden(doc,keys,hidden):
    nodes=[]
    for key in dict.fromkeys(keys):
        doc.require_editable(key);n=doc.nodes[key]
        if tag(n)!="text" or len(n):raise ValueError("Only plain text is supported")
        nodes.append(n)
    def action():
        for node in nodes:
            styles=inline(node)
            if hidden:
                node.set("display","none")
                if "display" in styles:styles["display"]="none"
            else:
                node.attrib.pop("display",None);styles.pop("display",None)
            if "style" in node.attrib:node.set("style",";".join(k+":"+v for k,v in styles.items()))
    if nodes:doc.change(action)

def apply_ocr_formats(path,rows):
    """Apply explicit reviewed formatting after optional original font fitting."""
    from pathlib import Path
    from .svg_document import SVGDocument,xml
    doc=SVGDocument(path);updates=[]
    for row in rows:
        fmt=validate_format(row.get("vs_text_style",{}));key=row["id"];score=confidence(row)
        if key not in doc.nodes or tag(doc.nodes[key])!="text":raise ValueError("Missing restored label")
        node=doc.nodes[key]
        if fmt:
            doc.require_editable(key)
            if len(node):raise ValueError("Explicit typography requires plain native text")
        updates.append((node,fmt,score))
    def action():
        for node,fmt,score in updates:
            styles=inline(node)
            for k,v in fmt.items():
                name=FIELDS[k];value=str(v)
                node.set(name,value)
                if name in styles:styles[name]=value
            if fmt and "style" in node.attrib:
                node.set("style",";".join(k+":"+v for k,v in styles.items()))
            if score is not None:node.set("data-vs-ocr-confidence",f"{score:.4f}")
    if updates:doc.change(action)
    Path(path).write_bytes(xml(doc.root))


def recovery_audit(doc,review_rows):
    """Audit native editable labels against reviewed/detected rows, not unknown ground truth."""
    if len(review_rows)>5000:raise ValueError("Too many review rows")
    native={r["id"]:r for r in native_rows(doc)}
    ids=set();details=[]
    for row in review_rows:
        key=row["id"]
        if key in ids:raise ValueError("Duplicate reviewed text ID")
        ids.add(key)
        actual=native.get(key)
        approved=row.get("approved") is True
        if not approved:status="not_approved"
        elif actual is None:status="missing_native_text"
        elif actual["text"]!=row["content"]:status="content_mismatch"
        elif not actual["editable"] or actual["hidden"]:status="not_visible_editable"
        else:status="editable_exact"
        details.append({"id":key,"expected":row["content"],"actual":actual["text"] if actual else None,"status":status,"approved":approved})
    approved=sum(r["approved"] for r in details)
    exact=sum(r["status"]=="editable_exact" for r in details)
    return {"review_rows":len(details),"approved_rows":approved,"editable_exact_rows":exact,
            "approved_not_recovered":approved-exact,"not_approved_rows":len(details)-approved,
            "approved_recovery_fraction":exact/approved if approved else None,
            "native_text_total":len(native),"visible_editable_native_total":sum(r["editable"] and not r["hidden"] for r in native.values()),
            "unmatched_native_ids":sorted(set(native)-ids),"source_label_total_known":False,
            "source_text_accuracy_verified":False,"rows":details}
