"""Five asset-first scientific figure benchmarks using real public SVG downloads.

These are illustration briefs, not experimental evidence. Exact catalog
titles/aliases are retrieval candidates, not reviewed biological identity.
Every missing asset and failed import is recorded; no raster or fake substitute.
"""
import argparse,json,base64,io
from pathlib import Path
from PIL import Image,ImageDraw
from .asset_library import Library
from .asset_biocartoon import refresh,search,import_asset
from .ai_asset_first import exact
from .complex_scene import validate
from .complex_draw import render

QUERIES=("mouse","brain","microglia","astrocyte","neuron","mitochondrion","lysosome","cell nucleus","dna","antibody","syringe","microscope","pipette","culture dish","test tube","centrifuge")
# Prefer a consistent source when available; preserve the original credit.
SOURCE_ORDER={"bioicons":0,"bioart":1,"reactome":2,"togotv":3}
def diversified(matches,limit=24):
    """Try different sources before spending all attempts on one SVG dialect."""
    by={}
    for row in matches:by.setdefault(row["source"],[]).append(row)
    sources=sorted(by,key=lambda s:(SOURCE_ORDER.get(s,9),s))
    out=[]
    while len(out)<limit and any(by.values()):
        for source in sources:
            if by[source] and len(out)<limit:out.append(by[source].pop(0))
    return out
def acquire(lib):
    summary=refresh(lib,consent=True);path=lib.root/"catalogs"/"biocartoon.sqlite"
    imported={};records=[]
    for q in QUERIES:
        rows=search(path,q,limit=200,svg_only=True)
        matches=sorted((r for r in rows if exact(r["title"],q)),key=lambda r:(SOURCE_ORDER.get(r["source"],9),r["id"]))
        row={"query":q,"candidates":len(rows),"exact":len(matches),"attempts":[]}
        for item in diversified(matches):
            try:
                key,_=import_asset(path,lib,item["id"],consent=True);lib.get(key)
                imported[q]=key
                row.update({"asset_id":key,"catalog_id":item["id"],"title":item["title"],"source":item["source"],"license":item["license"],"status":"imported"})
                break
            except (ValueError,OSError,RuntimeError) as exc:
                row["attempts"].append({"catalog_id":item["id"],"error":str(exc)[:160]})
        if q not in imported:row["status"]="unresolved"
        records.append(row)
        print("ASSET "+json.dumps(row,ensure_ascii=True),flush=True)
    return imported,{"catalog":summary,"records":records,"unique_vectors":len(set(imported.values())),"visual_identity_verified":False}

class Figure:
    def __init__(self,title,mode="mechanism",canvas=(1600,1100)):
        self.title=title;self.mode=mode;self.canvas=list(canvas);self.regions=[];self.nodes=[];self.places=[];self.edges=[];self.required=set()
    def region(self,id,label,box,*,parent="canvas",kind="panel",fill="#F6F9FB",stroke="#A6BAC7"):
        self.regions.append({"id":id,"label":label,"parent":parent,"kind":kind,"box":box,"fill":fill,"stroke":stroke})
    def node(self,id,label,region,box,query=None,kind="concept"):
        n={"id":id,"kind":kind,"label":label}
        if query:
            n.update({"kind":"asset","asset_query":query});self.required.add(query)
        self.nodes.append(n);self.places.append({"node":id,"region":region,"box":box})
    def chain(self,*ids,evidence="illustrative",relation="arrow"):
        for a,b in zip(ids,ids[1:]):
            self.edges.append({"id":"e"+str(len(self.edges)+1),"source":a,"target":b,"relation":relation,"evidence":evidence})
    def spec(self,assets):
        missing=sorted(self.required-set(assets))
        if missing:raise ValueError("Missing exact validated artwork: "+", ".join(missing))
        nodes=[{**n,"asset_id":assets[n["asset_query"]]} if n["kind"]=="asset" else n for n in self.nodes]
        return validate({"version":1,"canvas":self.canvas,"regions":self.regions,"placements":self.places,"scene":{"version":1,"mode":self.mode,"title":self.title,"nodes":nodes,"edges":self.edges}})

def mechanism():
    f=Figure("Cellular response | illustrative hypothesis",canvas=(1600,1160))
    f.region("overview","A  |  Cellular context",[0,0,.26,1])
    f.region("main","B  |  Proposed intracellular response",[.28,0,.72,1],fill="#F1F7F4")
    f.region("extra","Extracellular context",[.02,.02,.96,.22],parent="main",kind="compartment",fill="#E8F2F7")
    f.region("cyto","Cytoplasm",[.02,.27,.96,.70],parent="main",kind="compartment",fill="#F5F9F5")
    f.region("nuc","Nuclear region",[.58,.04,.39,.55],parent="cyto",kind="compartment",fill="#F1EDF7")
    for id,label,q,y in [("brain","Brain","brain",.03),("mg","Microglia","microglia",.35),("neuron","Neuron","neuron",.67)]:
        f.node(id,label,"overview",[.14,y,.72,.25],q)
    f.chain("brain","mg","neuron",relation="line")
    f.node("cue","External cue","extra",[.06,.08,.25,.75])
    f.node("sensor","Sensor","extra",[.64,.08,.28,.75])
    f.chain("cue","sensor",evidence="hypothesis")
    f.node("sig","Signal A","cyto",[.05,.05,.23,.17])
    f.node("relay","Relay","cyto",[.31,.05,.21,.17])
    f.node("mito","Mitochondrion","cyto",[.03,.31,.24,.25],"mitochondrion")
    f.node("lyso","Lysosome","cyto",[.30,.31,.23,.25],"lysosome")
    f.node("response","Cell response","cyto",[.12,.68,.40,.17])
    f.node("reg","Regulator","nuc",[.08,.05,.84,.24])
    f.node("dna","DNA","nuc",[.10,.36,.80,.27],"dna")
    f.node("transcript","Transcript","nuc",[.08,.72,.84,.22])
    f.node("test","Readout target","cyto",[.63,.66,.30,.25])
    f.node("endpoint","Outcome to test","cyto",[.61,.88,.35,.11]);f.places[-2]["box"]=[.65,.62,.25,.23]
    for a,b in [("sensor","sig"),("sig","relay"),("relay","reg"),("reg","dna"),("dna","transcript"),("sig","mito"),("relay","lyso"),("mito","response"),("lyso","response"),("response","test"),("test","endpoint")]:f.chain(a,b,evidence="hypothesis")
    return f

def abstract():
    f=Figure("Graphical abstract | study design and hypothesis","graphical_abstract",canvas=(1600,1020))
    for id,title,x,fill in [("A","Model and sampling",0,"#ECF3F8"),("B","Cellular investigation",.34,"#EFF7F2"),("C","Readouts and interpretation",.68,"#F6F0E7")]:
        f.region(id,title,[x,0,.32,1],fill=fill)
    rows=[
      ("A",[("mouse","Mouse","mouse"),("brain","Brain","brain"),("mg","Microglia","microglia"),("sample","Sample","test tube"),("design","Study groups",None)]),
      ("B",[("culture","Culture","culture dish"),("pipette","Treatment","pipette"),("mito","Mitochondrion","mitochondrion"),("lyso","Lysosome","lysosome"),("model","Proposed pathway",None)]),
      ("C",[("ab","Antibody","antibody"),("scope","Imaging","microscope"),("dna","DNA","dna"),("assay","Molecular assay",None),("result","Outcome to test",None)])]
    for region,items in rows:
        for i,(id,label,q) in enumerate(items):
            f.node(id,label,region,[.17,.025+i*.195,.66,.145],q)
        f.chain(*(x[0] for x in items))
    f.chain("design","model","result",evidence="hypothesis")
    return f

def workflow():
    f=Figure("Experimental workflow | parallel analysis branches","workflow",canvas=(1600,1100))
    f.region("start","A  |  Study preparation",[0,0,1,.23],fill="#EAF2F7")
    f.region("animal","B  |  Animal branch",[0,.26,.32,.55],fill="#EFF6F1")
    f.region("cell","C  |  Cell branch",[.34,.26,.32,.55],fill="#F1EDF7")
    f.region("assay","D  |  Assay branch",[.68,.26,.32,.55],fill="#FBF3E8")
    f.region("finish","E  |  Integration",[0,.84,1,.16],fill="#EFF4F7")
    for i,(id,label,q) in enumerate([("design","Design",None),("mouse","Mouse","mouse"),("sample","Samples","test tube")]):
        f.node(id,label,"start",[.06+i*.33,.08,.23,.84],q)
    f.chain("design","mouse","sample")
    for region,items in [("animal",[("brain","Brain","brain"),("inject","Injection","syringe"),("animalread","Animal readouts",None)]),("cell",[("culture","Culture dish","culture dish"),("mg","Microglia","microglia"),("cellread","Cell readouts",None)]),("assay",[("ab","Antibody","antibody"),("scope","Microscope","microscope"),("assayread","Assay readouts",None)])]:
        for i,(id,label,q) in enumerate(items):f.node(id,label,region,[.17,.03+i*.32,.66,.24],q)
        f.chain(*(x[0] for x in items));f.chain("sample",items[0][0])
    for i,(id,label) in enumerate([("qc","QC"),("stats","Analysis"),("summary","Interpretation")]):f.node(id,label,"finish",[.06+i*.33,.06,.23,.85])
    for id in ("animalread","cellread","assayread"):f.chain(id,"qc")
    f.chain("qc","stats","summary")
    return f

def interaction():
    f=Figure("Multi-cell communication | illustrative research questions",canvas=(1600,1100))
    for id,label,x,y,fill in [("MG","Microglial region",0,0,"#E8F3EC"),("NE","Neuronal region",.52,0,"#EAF0F7"),("AS","Astrocytic region",0,.52,"#F3EDF6"),("READ","Experimental readouts",.52,.52,"#F8F1E7")]:
        f.region(id,label,[x,y,.48,.48],fill=fill)
    for region,items in [("MG",[("mg","Microglia","microglia"),("mito","Mitochondrion","mitochondrion"),("mgcue","Signal A",None),("mgout","Response A",None)]),("NE",[("ne","Neuron","neuron"),("dna","DNA","dna"),("necue","Signal B",None),("neout","Response B",None)]),("AS",[("as","Astrocyte","astrocyte"),("lyso","Lysosome","lysosome"),("ascue","Signal C",None),("asout","Response C",None)]),("READ",[("scope","Microscope","microscope"),("ab","Antibody","antibody"),("analysis","Analysis",None),("out","Outcome to test",None)])]:
        for i,(id,label,q) in enumerate(items):
            row,col=divmod(i,2);f.node(id,label,region,[.06+col*.50,.04+row*.49,.38,.39],q)
        f.chain(items[0][0],items[2][0],items[3][0],evidence="hypothesis" if region!="READ" else "illustrative")
    for a,b in [("mgcue","necue"),("ascue","mgcue"),("neout","out"),("asout","out")]:f.chain(a,b,evidence="hypothesis")
    return f

def panels():
    f=Figure("Multifaceted study | sample, cell and assay panels","graphical_abstract",canvas=(1600,1200))
    for i,(region,label,fill) in enumerate([("A","A  |  Sample preparation","#EAF2F7"),("B","B  |  Cell context","#EFF7F1"),("C","C  |  Organelle details","#F1EDF7"),("D","D  |  Molecular readouts","#FAF3E7")]):
        row,col=divmod(i,2);f.region(region,label,[col*.51,row*.51,.49,.49],fill=fill)
    for region,items in [("A",[("mouse","Mouse","mouse"),("brain","Brain","brain"),("tube","Sample","test tube"),("inject","Injection","syringe")]),("B",[("mg","Microglia","microglia"),("as","Astrocyte","astrocyte"),("ne","Neuron","neuron"),("culture","Culture","culture dish")]),("C",[("mito","Mitochondrion","mitochondrion"),("lyso","Lysosome","lysosome"),("dna","DNA","dna"),("detail","Detail to test",None)]),("D",[("ab","Antibody","antibody"),("scope","Microscope","microscope"),("pip","Pipette","pipette"),("res","Readout",None)])]:
        for i,(id,label,q) in enumerate(items):
            row,col=divmod(i,2);f.node(id,label,region,[.06+col*.50,.04+row*.48,.38,.39],q)
        f.chain(*(x[0] for x in items),relation="line")
    return f

def run(folder,library):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    assets,inventory=acquire(library);records=[]
    for name,fn in (("mechanism",mechanism),("graphical-abstract",abstract),("workflow",workflow),("cell-interaction",interaction),("multi-panel",panels)):
        fig=fn()
        try:
            spec=fig.spec(assets)
            result=render(spec,folder/name,library,asset_first=False)
            item={"name":name,"nodes":len(result["nodes"]),"asset_nodes":len(result["assets"]),"edges":len(result["edges"]),"routed":sum(e["routed"] for e in result["edges"]),"quality":result["quality"]["counts"],"pixel_exact_reopen":result["pixel_exact_reopen"],"status":"rendered"}
            item["complete_relations"]=item["edges"]==item["routed"] and not item["quality"].get("missing_relation_label",0)
        except (ValueError,OSError,RuntimeError) as exc:item={"name":name,"status":"blocked","reason":str(exc)[:300]}
        records.append(item);print("FIGURE "+json.dumps(item,ensure_ascii=True),flush=True)
    report={"inventory":inventory,"figures":records,"publication_ready":False,"visual_review_completed":False,"paid_generation_requests":0}
    (folder/"benchmark.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    # Compact thumbnail sheet only for actual produced figures; full PNGs and SVGs in artifact.
    rendered=[r for r in records if r["status"]=="rendered"]
    if rendered:
        sheet=Image.new("RGB",(720,300*((len(rendered)+1)//2)),"white");draw=ImageDraw.Draw(sheet)
        for i,r in enumerate(rendered):
            with Image.open(folder/r["name"]/"preview.png") as im:
                im=im.convert("RGBA");im.thumbnail((350,270));x=(i%2)*360;y=(i//2)*300
                sheet.paste(im,(x+(360-im.width)//2,y+23),im);draw.text((x+8,y+5),r["name"],fill="black")
        sheet.save(folder/"contact-sheet.png")
        out=io.BytesIO();sheet.save(out,format="JPEG",quality=55)
        print("BENCHMARK_PREVIEW "+base64.b64encode(out.getvalue()).decode(),flush=True)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--library",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();r=run(a.output,Library(a.library))
    if not all(x["status"]=="rendered" and x.get("complete_relations") and x.get("pixel_exact_reopen") for x in r["figures"]):raise SystemExit("Incomplete figure benchmark; inspect artifact diagnostics (not publication acceptance)")
if __name__=="__main__":main()
