"""Engine-neutral editable SVG document. No raster conversion or AI calls."""
from __future__ import annotations
from copy import deepcopy
import io
import math
import os
from pathlib import Path
import re
import tempfile
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops
from .cell_engine import safe_svg, MAX_SVG_BYTES
from ._free_svg.validate_vector_svg import audit_svg

NS="http://www.w3.org/2000/svg"
ET.register_namespace("",NS)
ET.register_namespace("xlink","http://www.w3.org/1999/xlink")
OBJECTS={"g","path","rect","circle","ellipse","line","polyline","polygon","text","use"}
DEFS={"defs","clipPath","mask","linearGradient","radialGradient","pattern","marker","symbol","filter"}
IDENT=(1.,0.,0.,1.,0.,0.)
# Combined retained pixel buffers and exact XML cache keys, per document.
RENDER_CACHE_BUDGET=80*1024*1024
NUM=r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"

def tag(node):
    return node.tag.rsplit("}",1)[-1]

def multiply(a,b):
    x,y,z,w,e,f=a
    X,Y,Z,W,E,F=b
    return (x*X+z*Y,y*X+w*Y,x*Z+z*W,y*Z+w*W,x*E+z*F+e,y*E+w*F+f)

def matrix(raw):
    result=IDENT
    tail=raw or ""
    while tail.strip(" ,\t\r\n"):
        match=re.match(r"\s*,?\s*([A-Za-z]+)\s*\(([^()]*)\)",tail)
        if not match:
            raise ValueError("Unsupported transform syntax")
        name,body=match.groups()
        nums=[float(v) for v in re.findall(NUM,body)]
        if re.sub(NUM,"",body).strip(" ,\t\r\n") or not all(math.isfinite(x) for x in nums):
            raise ValueError("Invalid transform")
        if name=="matrix" and len(nums)==6:
            m=tuple(nums)
        elif name=="translate" and len(nums) in (1,2):
            m=(1,0,0,1,nums[0],nums[1] if len(nums)==2 else 0)
        elif name=="scale" and len(nums) in (1,2):
            m=(nums[0],0,0,nums[-1],0,0)
        elif name=="rotate" and len(nums) in (1,3):
            a=math.radians(nums[0]);c,s=math.cos(a),math.sin(a)
            x,y=nums[1:] if len(nums)==3 else (0,0)
            m=(c,s,-s,c,x-c*x+s*y,y-s*x-c*y)
        elif name in ("skewX","skewY") and len(nums)==1:
            v=math.tan(math.radians(nums[0]));m=(1,0,v,1,0,0) if name=="skewX" else (1,v,0,1,0,0)
        else:
            raise ValueError("Unsupported transform: "+name)
        result=multiply(result,m)
        tail=tail[match.end():]
    return result

def inverse(m):
    a,b,c,d,e,f=m
    det=a*d-b*c
    if not math.isfinite(det) or abs(det)<1e-12:
        raise ValueError("Singular parent transform")
    return (d/det,-b/det,-c/det,a/det,(c*f-d*e)/det,(b*e-a*f)/det)

def xml(root):
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)

def render(root):
    import resvg_py
    with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_string=xml(root).decode("utf-8")))) as im:
        return im.convert("RGBA")

def white(im):
    bg=Image.new("RGBA",im.size,"white")
    bg.alpha_composite(im)
    return bg.convert("RGB")

class SVGDocument:
    """Keep original SVG elements, attributes, defs and painter order intact."""
    def __init__(self,path):
        path=Path(path)
        safe_svg(path)
        # Imported projects may come from outside the application. Restrict
        # syntax to a self-contained static SVG before rendering it.
        data=path.read_bytes().decode("utf-8-sig")
        if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet",data,re.I):
            raise ValueError("Unsupported XML declaration")
        self.root=ET.fromstring(data)
        allowed=OBJECTS|DEFS|{"svg","stop","tspan","title","desc","metadata"}
        for node in self.root.iter():
            if not node.tag.startswith("{"+NS+"}") or tag(node) not in allowed:
                raise ValueError("Unsupported SVG element: "+tag(node))
            for k,v in node.attrib.items():
                name=k.rsplit("}",1)[-1]
                if name in {"style","fill","stroke","clip-path","mask","filter","marker-start","marker-mid","marker-end"} and any(c in v for c in ("\\","@","/*")):
                    raise ValueError("Unsupported CSS syntax")
                if name in {"href","src"} and not v.startswith("#"):
                    raise ValueError("External SVG reference")
        for dim in ("width","height"):
            val=self.root.get(dim)
            if val is not None and not re.fullmatch(NUM+r"(?:px)?",val.strip()):
                raise ValueError("Editor requires numeric pixel canvas dimensions")
        raw=self.root.get("viewBox","").replace(","," ").split()
        if len(raw)!=4:
            raise ValueError("Editor requires an explicit viewBox")
        self.viewbox=tuple(float(x) for x in raw)
        if not all(math.isfinite(x) for x in self.viewbox) or min(self.viewbox[2:])<=0:
            raise ValueError("Invalid viewBox")
        used=set()
        for node in self.root.iter():
            k=node.get("id")
            if k:
                if k in used:
                    raise ValueError("Duplicate SVG ID")
                used.add(k)
        serial=0
        for node in self.root.iter():
            if tag(node) not in OBJECTS or node.get("id"):
                continue
            while True:
                serial+=1;k=f"vs-edit-{serial}"
                if k not in used: break
            node.set("id",k);used.add(k)
        width=float(self.root.get("width",str(self.viewbox[2])).removesuffix("px"))
        height=float(self.root.get("height",str(self.viewbox[3])).removesuffix("px"))
        if not all(math.isfinite(v) and 0<v<=16000 for v in (width,height)) or width*height>16_000_000:
            raise ValueError("Editor canvas exceeds pixel limit")
        self.history=[]
        self.future=[]
        self._history_bytes=0
        self._revision=0
        self._pick_bounds_cache=None
        self._render_cache=None
        self._render_previous=None
        self._index()
        from .bio_links import sync
        sync(self,verify=True)
        self._validate_render()

    def _index(self):
        self.parents={child:parent for parent in self.root.iter() for child in parent}
        self.nodes={}
        def visit(parent):
            for child in parent:
                if tag(child) in DEFS: continue
                if tag(child) in OBJECTS:
                    self.nodes[child.get("id")]=child
                if tag(child)=="g":
                    visit(child)
        visit(self.root)

    def _validate_render(self):
        # Reject oversized dimensions before invoking the native renderer.
        # Transactions and programmatic callers may mutate root attributes.
        dims=[]
        for key,default in zip(("width","height"),self.viewbox[2:]):
            raw=self.root.get(key,str(default)).strip()
            if not re.fullmatch(NUM+r"(?:px)?",raw):raise ValueError("Editor requires numeric pixel canvas dimensions")
            dims.append(float(raw.removesuffix("px")))
        if not all(math.isfinite(v) and 0<v<=16000 for v in dims) or math.ceil(dims[0])*math.ceil(dims[1])>16_000_000:
            raise ValueError("Editor canvas exceeds pixel limit")
        # Key by exact XML, not revision: callers also edit root attributes
        # directly before validating a candidate. Never return a mutable cache.
        data=xml(self.root)
        cached=self._render_cache
        if cached is None:
            self._render_previous=None
        elif cached[0]==data:
            return cached[1].copy()
        elif self._render_previous is not None and self._render_previous[0]==data:
            self._render_cache,self._render_previous=self._render_previous,cached
            return self._render_cache[1].copy()
        result=render(self.root)
        # Limit the supported canvas mapping to the full source viewBox.
        if result.width*result.height>16_000_000:
            raise ValueError("Editor canvas exceeds pixel limit")
        if abs(result.width/result.height-self.viewbox[2]/self.viewbox[3])>0.005:
            raise ValueError("Editor requires matching canvas and viewBox aspect ratios")
        # Full-resolution frames only. Keep the preceding state when both
        # frames plus their exact XML keys fit the per-document budget.
        # Discard the older frame before allocating the new cached copy.
        self._render_previous=None
        cost=len(data)+result.width*result.height*4
        if cost<=RENDER_CACHE_BUDGET:
            if cached is not None and cost+len(cached[0])+cached[1].width*cached[1].height*4<=RENDER_CACHE_BUDGET:
                self._render_previous=cached
            self._render_cache=(data,result.copy())
        else:self._render_cache=None
        return result

    def render_cache_bytes(self):
        return sum(len(k)+im.width*im.height*4 for k,im in (entry for entry in (self._render_cache,self._render_previous) if entry is not None))

    def clear_render_cache(self):
        self._render_cache=self._render_previous=None

    def _record(self,before):
        self.history.append(before)
        self._history_bytes+=len(before)
        while len(self.history)>30 or self._history_bytes>96*1024*1024:
            self._history_bytes-=len(self.history.pop(0))
        self.future.clear()

    def _restore(self,data):
        self.root=ET.fromstring(data);self._index()
        self._revision+=1;self._pick_bounds_cache=None

    def change(self,fn):
        before=xml(self.root)
        try:
            fn()
            self._index()
            from .bio_links import sync
            sync(self)
            after=xml(self.root)
            if len(after)>MAX_SVG_BYTES:
                raise ValueError("SVG exceeds size limit")
            self._validate_render()
        except Exception:
            self._restore(before);raise
        if before!=after:
            self._record(before)
            self._revision+=1;self._pick_bounds_cache=None

    def undo(self):
        if not self.history:return False
        self.future.append(xml(self.root))
        before=self.history.pop();self._history_bytes-=len(before)
        self._restore(before);return True

    def redo(self):
        if not self.future:return False
        before=xml(self.root)
        self.history.append(before);self._history_bytes+=len(before)
        self._restore(self.future.pop());return True

    def parent_matrix(self,key):
        node=self.nodes[key];chain=[]
        while node in self.parents:
            node=self.parents[node]
            if tag(node) not in {"g","svg"}:
                raise ValueError("Unsupported parent geometry")
            if node is not self.root and tag(node)=="svg":
                raise ValueError("Nested SVG coordinate system is unsupported")
            chain.append(matrix(node.get("transform")))
        result=IDENT
        for m in reversed(chain):result=multiply(result,m)
        return result

    def is_locked(self,key):
        node=self.nodes[key]
        while node is not None:
            if node.get("data-vs-locked")=="1":return True
            node=self.parents.get(node)
        return False

    def require_editable(self,key):
        node=self.nodes[key]
        if self.is_locked(key) or any(n.get("data-vs-locked")=="1" for n in node.iter()):
            raise ValueError("Object, ancestor or descendant is locked")

    def lock(self,key,locked=True):
        node=self.nodes[key]
        parent=self.parents.get(node)
        while parent is not None:
            if parent.get("data-vs-locked")=="1":
                raise ValueError("Unlock the ancestor first")
            parent=self.parents.get(parent)
        def action():
            if locked:node.set("data-vs-locked","1")
            else:node.attrib.pop("data-vs-locked",None)
        self.change(action)

    @classmethod
    def blank(cls,width=1200,height=800):
        if type(width) is not int or type(height) is not int or not 64<=width<=8000 or not 64<=height<=8000 or width*height>16_000_000:
            raise ValueError("Canvas must be 64–8000 pixels and at most 16 MP")
        root=ET.Element("{"+NS+"}svg",{"width":str(width),"height":str(height),"viewBox":f"0 0 {width} {height}"})
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"blank.svg";path.write_bytes(xml(root));return cls(path)

    def add_asset(self,data,box,*,sources=None,visible_fit=False):
        from .asset_svg import build_group
        vx,vy,w,h=self.viewbox
        x,y,X,Y=box
        if not(vx<=x<X<=vx+w and vy<=y<Y<=vy+h):
            raise ValueError("Asset placement must be inside canvas")
        if self.root.get("data-vs-locked")=="1" or any(self.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
            raise ValueError("Unsupported or locked canvas root")
        group=build_group(data,self.root,box,visible_fit=visible_fit)
        from .asset_attribution import attach
        attach(group,sources)
        key=group.get("id")
        self.change(lambda:self.root.append(group))
        return key

    def preview_asset_replacement(self,key,data,*,sources=None):
        from .asset_replace import plan
        return plan(self,key,data,sources=sources)

    def apply_asset_replacement(self,proposal):
        if xml(self.root)!=proposal["source_state"]:raise ValueError("Document changed; preview replacement again")
        # The proposal is constructed internally from validated SVG and a copy.
        def action():
            self.root=deepcopy(proposal["root"])
            self._index()
            from .bio_links import sync
            sync(self)
            if render(self.root).tobytes()!=proposal["after"].tobytes():
                raise ValueError("Replacement no longer matches reviewed preview")
        self.change(action)
        return proposal["key"]

    def add_text(self,text,x,y,*,size=24.,color="#333333"):
        if not isinstance(text,str) or not text.strip() or len(text)>512 or any(ord(c)<32 for c in text):
            raise ValueError("Enter one nonempty text line")
        vx,vy,w,h=self.viewbox
        if not all(math.isfinite(v) for v in (x,y,size)) or not(vx<=x<=vx+w and vy<=y<=vy+h and 4<=size<=512) or not re.fullmatch(r"#[0-9a-fA-F]{6}",color):
            raise ValueError("Invalid text position or style")
        if self.root.get("data-vs-locked")=="1" or any(self.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
            raise ValueError("Unsupported or locked canvas root")
        occupied={n.get("id") for n in self.root.iter()}
        i=1
        while f"vs-label-{i}" in occupied:i+=1
        key=f"vs-label-{i}"
        def action():
            node=ET.SubElement(self.root,"{"+NS+"}text",{"id":key,"x":str(x),"y":str(y),"font-size":str(size),"font-family":"sans-serif","fill":color})
            node.text=text
        self.change(action)
        return key

    def add_connector(self,start,end,*,kind="arrow",color="#333333",width=2.,head=10.):
        from .manual_connector import attributes
        if self.root.get("data-vs-locked")=="1" or any(self.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):
            raise ValueError("Unsupported or locked root")
        vx,vy,w,h=self.viewbox
        if any(not(vx<=x<=vx+w and vy<=y<=vy+h) for x,y in (start,end)):
            raise ValueError("Connector endpoints must be within the canvas")
        attrs=attributes(start,end,kind,color,width,head)
        occupied={n.get("id") for n in self.root.iter()}
        i=1
        while f"vs-connector-{i}" in occupied:i+=1
        key=f"vs-connector-{i}"
        def action():
            ET.SubElement(self.root,"{"+NS+"}path",{"id":key,**attrs})
        self.change(action)
        return key

    def connector_info(self,key):
        from .manual_connector import describe
        return describe(self.nodes[key])

    def edit_connector(self,key,**changes):
        from .manual_connector import attributes,describe
        self.require_editable(key)
        node=self.nodes[key]
        from .bio_links import is_link
        if is_link(node) and set(changes).intersection({"start","end"}):raise ValueError("Detach dynamic link before editing endpoints")
        info=describe(node)
        if set(changes)-set(info):raise ValueError("Unknown connector properties")
        info.update(changes)
        attrs=attributes(**info)
        def action():node.attrib.update(attrs)
        self.change(action)

    def cut_polygon(self,keys,points):
        from .polygon_cut import partition
        keys=list(dict.fromkeys(keys))
        for key in keys:self.require_editable(key)
        nodes=[self.nodes[k] for k in keys]
        if any(self.parents[n] is not self.root for n in nodes):raise ValueError("Select root-level flat objects")
        before=self.preview()
        if self.viewbox!=(0.,0.,float(before.width),float(before.height)):
            raise ValueError("Polygon cutting requires matching source pixels")
        result={}
        def action():
            result.update(partition(self.root,nodes,points,before.size))
            after=render(self.root)
            if after.size!=before.size or before.tobytes()!=after.tobytes():
                raise ValueError("Combined cut changed full-document pixels; original retained")
            result["document_pixels_exact"]=True
        self.change(action)
        return result

    def gradient_stops(self,key):
        """Read only self-contained native fills; reject CSS and linked gradients."""
        node=self.nodes[key]
        if tag(node) not in {"path","rect","circle","ellipse","polygon"} or node.get("style"):
            raise ValueError("Select a shape with a direct native gradient fill")
        match=re.fullmatch(r"url\(#([\w.-]+)\)",node.get("fill",""))
        if not match:raise ValueError("Selected object has no supported native gradient")
        found=[n for n in self.root.iter() if n.get("id")==match[1]]
        if len(found)!=1 or tag(found[0]) not in {"linearGradient","radialGradient"}:
            raise ValueError("Gradient reference is invalid")
        gradient=found[0]
        if self.parents.get(gradient) is None or tag(self.parents[gradient])!="defs":
            raise ValueError("Unsupported gradient location")
        allowed={"id","gradientUnits","gradientTransform","spreadMethod","x1","x2","y1","y2","cx","cy","r","fx","fy","fr"}
        if set(gradient.attrib)-allowed or not 2<=len(gradient)<=64:
            raise ValueError("Linked or complex gradient is unsupported")
        rows=[]
        for stop in gradient:
            if tag(stop)!="stop" or len(stop) or set(stop.attrib)-{"offset","stop-color","stop-opacity"}:
                raise ValueError("Only explicit color stops are supported")
            color=stop.get("stop-color","#000000")
            if not re.fullmatch(r"#[0-9a-fA-F]{6}",color):raise ValueError("Unsupported stop color format")
            raw=stop.get("offset","0")
            offset=float(raw[:-1])/100 if raw.endswith("%") else float(raw)
            opacity=float(stop.get("stop-opacity","1"))
            if not all(math.isfinite(v) and 0<=v<=1 for v in (offset,opacity)) or (rows and offset<rows[-1]["offset"]):
                raise ValueError("Invalid gradient stop")
            rows.append({"offset":offset,"color":color,"opacity":opacity})
        return gradient,rows

    def edit_gradient_stop(self,key,index,*,color=None,opacity=None,offset=None):
        self.require_editable(key)
        gradient,rows=self.gradient_stops(key)
        if type(index) is not int or not 0<=index<len(rows):raise ValueError("Invalid stop index")
        row=rows[index]
        color=row["color"] if color is None else color
        opacity=row["opacity"] if opacity is None else opacity
        offset=row["offset"] if offset is None else offset
        if not isinstance(color,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",color):
            raise ValueError("Color must be #RRGGBB")
        if not all(math.isfinite(v) and 0<=v<=1 for v in (offset,opacity)):
            raise ValueError("Opacity/offset must be in 0–1")
        lo=rows[index-1]["offset"] if index else 0
        hi=rows[index+1]["offset"] if index+1<len(rows) else 1
        if not lo<=offset<=hi:raise ValueError("Stop must remain in order")
        if (color,opacity,offset)==(row["color"],row["opacity"],row["offset"]):return
        # Never modify another object's shared paint server. Clone only when
        # referenced by more than one attribute, including CSS/internal links.
        gid=gradient.get("id")
        used={n.get("id") for n in self.root.iter()}
        refs=sum(len(re.findall(r"#"+re.escape(gid)+r"(?![\w.-])",v)) for n in self.root.iter() for k,v in n.attrib.items() if k!="id")
        def action():
            target=gradient
            if refs!=1:
                target=deepcopy(gradient);i=1
                while f"vs-paint-{i}" in used:i+=1
                new=f"vs-paint-{i}";target.set("id",new)
                self.parents[gradient].append(target)
                self.nodes[key].set("fill","url(#"+new+")")
            target[index].set("stop-color",color)
            target[index].set("stop-opacity",format(opacity,".9g"))
            target[index].set("offset",format(offset,".9g"))
        self.change(action)

    def reconstruct_gradient(self,keys,reference):
        import numpy as np
        from .gradient_rebuild import replace
        keys=list(dict.fromkeys(keys))
        for key in keys:self.require_editable(key)
        nodes=[self.nodes[k] for k in keys]
        if any(self.parents[n] is not self.root for n in nodes):raise ValueError("Select root-level color bands")
        before=self.preview()
        reference=reference.convert("RGBA")
        if reference.size!=before.size or self.viewbox!=(0.,0.,float(before.width),float(before.height)):
            raise ValueError("Gradient fitting requires matching source pixel coordinates")
        report={}
        def action():
            report.update(replace(self.root,nodes,reference))
            after=render(self.root)
            if before.size!=after.size:raise ValueError("Canvas changed")
            x,y,X,Y=report["box"]
            for box in [(0,0,before.width,y),(0,Y,before.width,before.height),(0,y,x,Y),(X,y,before.width,Y)]:
                if before.crop(box).tobytes()!=after.crop(box).tobytes():raise ValueError("Gradient changed outside selected bounds")
            a=np.asarray(white(reference.crop((x,y,X,Y))),dtype=np.int16)
            b=np.asarray(white(before.crop((x,y,X,Y))),dtype=np.int16)
            c=np.asarray(white(after.crop((x,y,X,Y))),dtype=np.int16)
            old=np.abs(a-b);new=np.abs(a-c)
            report["source_mae_before"]=float(old.mean());report["source_mae_after"]=float(new.mean())
            report["source_p95_after"]=float(np.percentile(new.max(axis=2),95))
            if new.mean()>min(5.,old.mean()+.1) or report["source_p95_after"]>20:
                raise ValueError("Gradient fails local source error budget; original retained")
            report["outside_pixels_equal"]=True;report["human_review_required"]=True
        self.change(action)
        return report

    def fit_curves(self,keys=None,tolerance=.6):
        import numpy as np
        from .curve_fit import fit
        if keys is not None:
            keys=list(keys)
            for key in keys:self.require_editable(key)
        before=self.preview()
        if self.viewbox!=(0.,0.,float(before.width),float(before.height)):
            raise ValueError("Curve fitting requires one SVG unit per rendered pixel")
        report={}
        def action():
            report.update(fit(self.root,tolerance=tolerance,keys=keys))
            after=render(self.root)
            if before.size!=after.size:raise ValueError("Curve fitting changed canvas")
            delta=np.abs(np.asarray(before,dtype=np.int16)-np.asarray(after,dtype=np.int16))
            report["rgba_mae"]=float(delta.mean())
            report["fraction_pixels_delta_gt16"]=float((delta.max(axis=2)>16).mean())
            report["max_channel_delta"]=int(delta.max())
            if report["rgba_mae"]>.15 or report["fraction_pixels_delta_gt16"]>.005 or report["max_channel_delta"]>96:
                raise ValueError("Curve fitting exceeds visual error budget; original retained")
            report["human_review_required"]=True
        self.change(action)
        return report

    def simplify_polygons(self,keys=None,tolerance=.5):
        import numpy as np
        from .guarded_simplify import simplify
        if keys is not None:
            keys=list(keys)
            for key in keys:self.require_editable(key)
        before=self.preview()
        if self.viewbox!=(0.,0.,float(before.width),float(before.height)):
            raise ValueError("Simplification requires one SVG unit per rendered pixel")
        report={}
        def action():
            report.update(simplify(self.root,tolerance=tolerance,keys=keys))
            after=render(self.root)
            if before.size!=after.size:raise ValueError("Simplification changed canvas")
            delta=np.abs(np.asarray(before,dtype=np.int16)-np.asarray(after,dtype=np.int16))
            report["rgba_mae"]=float(delta.mean())
            report["fraction_pixels_delta_gt16"]=float((delta.max(axis=2)>16).mean())
            report["max_channel_delta"]=int(delta.max())
            if report["rgba_mae"]>.15 or report["fraction_pixels_delta_gt16"]>.005:
                raise ValueError("Simplification exceeds visual error budget; original retained")
            report["human_review_required"]=True
        self.change(action)
        return report

    def split_spatial(self,region=None,tile=48):
        from .spatial_paths import split
        before=self.preview()
        report={}
        def action():
            report.update(split(self.root,tile=tile,region=region))
            after=render(self.root)
            if before.size!=after.size or before.tobytes()!=after.tobytes():
                raise ValueError("Spatial split changed rendered pixels; original SVG retained")
        self.change(action)
        return report

    def object_sets(self):
        """Logical groups keep the original XML painter order; not SVG <g>."""
        sets={}
        for key,node in self.nodes.items():
            name=node.get("data-vs-object-set")
            if name:sets.setdefault(name,[]).append(key)
        return sets

    def name_object_set(self,keys,name):
        keys=list(dict.fromkeys(keys))
        name=name.strip()
        if not 1<=len(name)<=80 or any(ord(c)<32 for c in name):
            raise ValueError("Enter a nonempty object name of at most 80 characters")
        if len(keys)<2:raise ValueError("Select at least two objects")
        if name in self.object_sets():raise ValueError("Object name already exists")
        selected={self.nodes[k] for k in keys}
        for key in keys:
            self.require_editable(key)
            node=self.nodes[key]
            if node.get("data-vs-object-set") or any(n.get("data-vs-object-set") for n in node.iter()):
                raise ValueError("Remove existing object-set membership first")
            parent=self.parents.get(node)
            while parent is not None:
                if parent in selected or parent.get("data-vs-object-set"):
                    raise ValueError("Do not combine an ancestor and its children")
                parent=self.parents.get(parent)
        before=self.preview()
        def action():
            for node in selected:node.set("data-vs-object-set",name)
            if render(self.root).tobytes()!=before.tobytes():
                raise ValueError("Object set changed rendering")
        self.change(action)

    def remove_object_set(self,name):
        keys=self.object_sets().get(name)
        if not keys:raise ValueError("Unknown object set")
        for key in keys:self.require_editable(key)
        def action():
            for key in keys:self.nodes[key].attrib.pop("data-vs-object-set",None)
        self.change(action)

    def layout_objects(self,keys,mode):
        from .object_layout import apply
        return apply(self,keys,mode)

    def _root_selection(self,keys):
        keys=list(dict.fromkeys(keys))
        if not keys or len(keys)>500:raise ValueError("Select 1–500 root objects")
        for key in keys:self.require_editable(key)
        selected={self.nodes[key] for key in keys}
        if any(self.parents[n] is not self.root for n in selected):
            raise ValueError("Select complete root-level objects or groups")
        return [n for n in self.root if n in selected]

    def _scientific_siblings(self,keys):
        keys=list(dict.fromkeys(keys))
        if not keys or len(keys)>500:raise ValueError("Select 1–500 sibling objects")
        for key in keys:self.require_editable(key)
        selected={self.nodes[key] for key in keys}
        parent=self.parents[self.nodes[keys[0]]]
        if any(self.parents[n] is not parent for n in selected):
            raise ValueError("Select siblings at a single object level")
        if parent is not self.root:
            if not parent.get("data-vs-scientific-object"):
                raise ValueError("Enter a reviewed scientific group first")
            # Only neutral scientific containers (plus affine transforms) are
            # supported for nested clipboard operations in this increment.
            p=parent
            while p is not self.root:
                if tag(p)!="g" or set(p.attrib)-{"id","data-name","data-vs-scientific-object","transform","data-structure-kind"}:
                    raise ValueError("Nested parent has unsupported presentation")
                p=self.parents[p]
        return parent,[n for n in parent if n in selected]

    def _nested_clipboard_context(self,parent):
        chain=[]
        p=parent
        while p is not self.root:
            self.require_editable(p.get("id"))
            chain.append((tuple(sorted(p.attrib.items())),tuple(xml(n) for n in p if tag(n) in DEFS)))
            p=self.parents[p]
        return (self._clipboard_context(),tuple(chain))

    def _clipboard_context(self):
        # Do not silently paste against a changed shared paint definition or
        # transformed/inherited root. The editor clipboard is document-local.
        return (tuple(sorted(self.root.attrib.items())),tuple(xml(d) for d in self.root if tag(d) in DEFS))

    def copy_objects(self,keys):
        parent,originals=self._scientific_siblings(keys)
        data=tuple(xml(n) for n in originals)
        if parent is not self.root:
            context=self._nested_clipboard_context(parent)
            if sum(map(len,data))+len(repr(context).encode("utf-8"))>MAX_SVG_BYTES:
                raise ValueError("Clipboard exceeds size limit")
            return (context,data,parent.get("id"))
        context=self._clipboard_context()
        if sum(map(len,data))+sum(map(len,context[1]))>MAX_SVG_BYTES:
            raise ValueError("Clipboard exceeds size limit")
        return (context,data)

    def paste_objects(self,snapshot,dx=12.,dy=12.):
        if len(snapshot)==3:
            context,data,parent_key=snapshot
            parent=self.nodes.get(parent_key)
            if parent is None or not parent.get("data-vs-scientific-object") or context!=self._nested_clipboard_context(parent):
                raise ValueError("Scientific parent changed; copy again")
            return self._paste_objects([ET.fromstring(n) for n in data],dx,dy,parent=parent)
        context,data=snapshot
        if context!=self._clipboard_context():
            raise ValueError("Root properties or shared definitions changed; copy again")
        return self._paste_objects([ET.fromstring(n) for n in data],dx,dy)

    def duplicate_objects(self,keys,dx=12.,dy=12.):
        return self.paste_objects(self.copy_objects(keys),dx,dy)

    def delete_objects(self,keys):
        parent,originals=self._scientific_siblings(keys)
        descendants={n for root in originals for n in root.iter()}
        ids={n.get("id") for n in descendants if n.get("id")}
        url=re.compile(r"url\(\s*(['\"]?)#([^\s'\"()]+)\1\s*\)",re.I)
        for other in self.root.iter():
            if other in descendants:continue
            for k,v in other.attrib.items():
                name=k.rsplit("}",1)[-1]
                if (name in {"href","src"} and v.startswith("#") and v[1:] in ids) or ids.intersection(m[1] for m in url.findall(v)):
                    raise ValueError("Remaining object references selected geometry or paint")
        for name,members in self.object_sets().items():
            if ids.intersection(members) and not set(members)<=ids:
                raise ValueError("Select the whole named object set or remove its membership first")
        def action():
            for n in originals:parent.remove(n)
        self.change(action)

    def _paste_objects(self,originals,dx,dy,*,parent=None):
        if parent is None:parent=self.root
        if not originals or len(originals)>500:raise ValueError("Invalid clipboard selection")
        if not all(math.isfinite(v) for v in (dx,dy)) or max(abs(dx),abs(dy))>max(self.viewbox[2:])*4:
            raise ValueError("Invalid duplicate offset")
        clones=[deepcopy(n) for n in originals]
        nodes=[n for clone in clones for n in clone.iter()]
        from .bio_links import is_link
        if any(is_link(n) for n in nodes):raise ValueError("Detach dynamic connectors before copying them; recreate links after paste")
        if len(nodes)>20000:raise ValueError("Duplicate exceeds element limit")
        occupied={n.get("id") for n in self.root.iter() if n.get("id")}
        global_defs={n.get("id") for d in self.root if tag(d)=="defs" for n in d.iter() if n.get("id")}
        if parent is not self.root:
            p=parent
            while p is not self.root:
                global_defs.update(n.get("id") for d in p if tag(d)=="defs" for n in d.iter() if n.get("id"))
                p=self.parents[p]
        ids={};serial=0
        for n in nodes:
            old=n.get("id")
            if old:
                while True:
                    serial+=1;new=f"vs-copy-{serial}"
                    if new not in occupied:break
                ids[old]=new;occupied.add(new);n.set("id",new)
            # A duplicate must not silently join an existing logical selection.
            n.attrib.pop("data-vs-object-set",None)
        url=re.compile(r"url\(\s*(['\"]?)#([^\s'\"()]+)\1\s*\)",re.I)
        def target(old):
            if old in ids:return ids[old]
            if old in global_defs:return old
            raise ValueError("Duplicate contains an unsupported external object reference: "+old)
        for n in nodes:
            for k,v in list(n.attrib.items()):
                name=k.rsplit("}",1)[-1]
                if name in {"href","src"}:
                    if not v.startswith("#"):raise ValueError("External reference")
                    n.set(k,"#"+target(v[1:]))
                elif name in {"style","fill","stroke","clip-path","mask","filter","marker","marker-start","marker-mid","marker-end"}:
                    if re.search(r"(?i)url\s*\(",url.sub("",v)):
                        raise ValueError("Unsupported reference syntax")
                    n.set(k,url.sub(lambda m:"url(#"+target(m[2])+")",v))
        for original,clone in zip(originals,clones):
            p=matrix(self.root.get("transform")) if parent is self.root else multiply(self.parent_matrix(parent.get("id")),matrix(parent.get("transform")))
            moved=multiply(multiply(inverse(p),(1,0,0,1,dx,dy)),p)
            merged=multiply(moved,matrix(clone.get("transform")))
            if not all(math.isfinite(v) and abs(v)<1e9 for v in merged):raise ValueError("Invalid duplicate transform")
            clone.set("transform","matrix("+" ".join(f"{v:.10g}" for v in merged)+")")
        def action():
            for clone in clones:parent.append(clone)
        self.change(action)
        return [n.get("id") for n in clones]

    def move_many(self,keys,dx,dy):
        self.transform_many(keys,dx=dx,dy=dy)

    def transform_many(self,keys,dx=0,dy=0,sx=1,sy=1,angle=0,pivot=None):
        keys=list(dict.fromkeys(keys))
        if not keys:raise ValueError("Select at least one object")
        x,y=pivot or (0,0)
        if not all(math.isfinite(v) for v in (dx,dy,sx,sy,angle,x,y)) or not .01<=sx<=100 or not .01<=sy<=100 or max(abs(dx),abs(dy))>max(self.viewbox[2:])*4:
            raise ValueError("Invalid transformation")
        a=math.radians(angle);c,s=math.cos(a),math.sin(a)
        world=(c*sx,s*sx,-s*sy,c*sy,x-c*sx*x+s*sy*y+dx,y-s*sx*x-c*sy*y+dy)
        selected={self.nodes[key] for key in keys}
        edits=[]
        for key in keys:
            self.require_editable(key)
            node=self.nodes[key]
            parent=self.parents.get(node)
            while parent is not None:
                if parent in selected:raise ValueError("Do not select both an object and its ancestor")
                parent=self.parents.get(parent)
            parent=self.parent_matrix(key)
            local=multiply(multiply(inverse(parent),world),parent)
            merged=multiply(local,matrix(node.get("transform")))
            if not all(math.isfinite(v) and abs(v)<1e9 for v in merged):raise ValueError("Invalid translation")
            edits.append((node,"matrix("+" ".join(f"{v:.10g}" for v in merged)+")"))
        def action():
            for node,value in edits:node.set("transform",value)
        self.change(action)

    def transform(self,key,dx=0,dy=0,sx=1,sy=1,angle=0,pivot=None):
        self.transform_many([key],dx=dx,dy=dy,sx=sx,sy=sy,angle=angle,pivot=pivot)

    def style(self,key,**kwargs):
        self.style_many([key],**kwargs)

    def style_many(self,keys,*,fill=None,stroke=None,stroke_width=None,opacity=None,text=None,font_size=None,font_family=None,font_weight=None,font_style=None):
        keys=list(dict.fromkeys(keys))
        if not keys:raise ValueError("Select at least one object")
        for key in keys:self.require_editable(key)
        nodes=[self.nodes[key] for key in keys]
        selected=set(nodes)
        for node in nodes:
            parent=self.parents.get(node)
            while parent is not None:
                if parent in selected:raise ValueError("Select a group or its children, not both")
                parent=self.parents.get(parent)
        if text is not None and len(nodes)!=1:raise ValueError("Edit text content one label at a time")
        changes={}
        for name,value in (("fill",fill),("stroke",stroke)):
            if value is not None:
                if not re.fullmatch(r"#[0-9a-fA-F]{6}|none",value):
                    raise ValueError("Color must be #RRGGBB or none")
                changes[name]=value
        for name,value,lo,hi in (("stroke-width",stroke_width,0,1000),("opacity",opacity,0,1),("font-size",font_size,1,1000)):
            if value is not None:
                if not math.isfinite(value) or not lo<=value<=hi:raise ValueError("Invalid "+name)
                changes[name]=str(value)
        if font_family is not None:
            if not isinstance(font_family,str) or not re.fullmatch(r"[\w ,'-]{1,100}",font_family):
                raise ValueError("Invalid font family")
            changes["font-family"]=font_family
        for name,value,allowed in (("font-weight",font_weight,{"normal","bold"}),("font-style",font_style,{"normal","italic"})):
            if value is not None:
                if value not in allowed:raise ValueError("Invalid "+name)
                changes[name]=value
        if any(v is not None for v in (text,font_size,font_family,font_weight,font_style)):
            if any(tag(node)!="text" or len(node) for node in nodes):
                raise ValueError("Only plain text objects support direct text/font edits; styled spans are preserved")
        if text is not None and (len(text)>2000 or any(ord(c)<32 for c in text)):
            raise ValueError("Invalid text")
        def edit_node(node):
            # Inline style has precedence over presentation attributes. Preserve other declarations.
            styles={}
            for item in node.get("style","").split(";"):
                if ":" in item:
                    k,v=item.split(":",1);styles[k.strip()]=v.strip()
            for k,v in changes.items():
                if k in styles:styles[k]=v
                node.set(k,v)
            if node.get("style") is not None:node.set("style",";".join(k+":"+v for k,v in styles.items()))
            if text is not None:node.text=text
        def action():
            for node in nodes:edit_node(node)
        self.change(action)

    def visibility(self,key,hidden):
        self.require_editable(key)
        node=self.nodes[key]
        def action():
            if hidden:node.set("display","none")
            else:node.attrib.pop("display",None)
            # Also handle inherited inline display on the selected object itself.
            if "style" in node.attrib:
                node.set("style",";".join(s for s in node.get("style","").split(";") if s.split(":",1)[0].strip()!="display"))
        self.change(action)

    def reorder(self,key,delta):
        self.require_editable(key)
        node=self.nodes[key];parent=self.parents[node]
        siblings=list(parent);i=siblings.index(node)
        target=i+delta
        if delta not in (-1,1) or not 0<=target<len(siblings) or tag(siblings[target]) not in OBJECTS:
            return False
        self.require_editable(siblings[target].get("id"))
        def action():
            parent.remove(node);parent.insert(target,node)
        self.change(action);return True

    def preview(self):
        return self._validate_render()

    def visible_box(self,key,base=None):
        """Actual visible contribution, not a guessed path bounding box."""
        return self.visible_box_many([key],base)

    def visible_box_many(self,keys,base=None):
        keys=set(keys)
        if not keys:return None
        base=base or self.preview()
        copy=deepcopy(self.root)
        # Remove the selected object only from the temporary render copy.
        # Some SVG renderers ignore CSS !important on presentation properties.
        for parent in copy.iter():
            for target in list(parent):
                if target.get("id") in keys:parent.remove(target)
        hidden=render(copy)
        box=ImageChops.difference(white(base),white(hidden)).getbbox()
        if box is None:return None
        x,y,w,h=self.viewbox
        return (x+box[0]*w/base.width,y+box[1]*h/base.height,x+box[2]*w/base.width,y+box[3]*h/base.height)

    def path_points(self,key):
        from .path_nodes import parse_path,coordinates
        node=self.nodes[key]
        if tag(node)!="path":raise ValueError("Select an SVG path")
        world=multiply(self.parent_matrix(key),matrix(node.get("transform")))
        a,b,c,d,e,f=world
        points=[]
        for index,offset,x,y,kind in coordinates(parse_path(node.get("d",""))):
            points.append((index,offset,a*x+c*y+e,b*x+d*y+f,kind))
        return points

    def move_path_point(self,key,index,offset,x,y):
        self.require_editable(key)
        from .path_nodes import parse_path,update
        node=self.nodes[key]
        if tag(node)!="path":raise ValueError("Select an SVG path")
        world=multiply(self.parent_matrix(key),matrix(node.get("transform")))
        a,b,c,d,e,f=inverse(world)
        new=update(parse_path(node.get("d","")),index,offset,a*x+c*y+e,b*x+d*y+f)
        self.change(lambda:node.set("d",new))

    def group(self,keys):
        keys=list(dict.fromkeys(keys))
        if len(keys)<2:raise ValueError("Select at least two sibling objects")
        for key in keys:self.require_editable(key)
        nodes=[self.nodes[k] for k in keys]
        parent=self.parents[nodes[0]]
        if any(self.parents[node] is not parent for node in nodes):
            raise ValueError("Only siblings can be grouped")
        siblings=list(parent);positions=sorted(siblings.index(node) for node in nodes)
        if positions!=list(range(positions[0],positions[-1]+1)):
            raise ValueError("Only contiguous siblings can be grouped without changing paint order")
        used={node.get("id") for node in self.root.iter()}
        i=1
        while f"vs-group-{i}" in used:i+=1
        key=f"vs-group-{i}"
        def action():
            group=ET.Element("{"+NS+"}g",{"id":key})
            for idx in positions:
                child=siblings[idx];parent.remove(child);group.append(child)
            parent.insert(positions[0],group)
        self.change(action)
        return key

    def ungroup(self,key):
        self.require_editable(key)
        group=self.nodes[key]
        if tag(group)!="g" or set(group.attrib)!={"id"}:
            raise ValueError("Only plain groups without shared transforms or styles can be ungrouped safely")
        # A reference to a group must remain valid.
        if any("#"+key in v for n in self.root.iter() if n is not group for v in n.attrib.values()):
            raise ValueError("Referenced group cannot be removed")
        parent=self.parents[group];pos=list(parent).index(group)
        def action():
            parent.remove(group)
            for i,child in enumerate(list(group)):parent.insert(pos+i,child)
        self.change(action)

    def export(self,destination):
        p=Path(destination).absolute()
        if p.suffix.lower()!=".svg" or p.exists() or p.is_symlink():
            raise ValueError("Choose a new SVG path (no overwrite)")
        with tempfile.TemporaryDirectory(prefix=".vs-edit-",dir=p.parent) as tmp:
            staged=Path(tmp)/"edited.svg"
            staged.write_bytes(xml(self.root))
            safe_svg(staged)
            report=audit_svg(staged,strict_ids=True,allow_raster=False)
            if report["status"]!="PASS":raise ValueError("Edited SVG failed validation: "+str(report["errors"]))
            os.link(staged,p)
        return p
