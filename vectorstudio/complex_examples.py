"""Explicit complex illustrative examples, not claims or experimental results."""
from .complex_scene import validate
def example():
    nodes=[];places=[];edges=[]
    regions=[
      {"id":"A","parent":"canvas","kind":"panel","label":"A  |  Experimental design","box":[0,0,.28,1],"fill":"#F6F8FB","stroke":"#C2CFDA"},
      {"id":"B","parent":"canvas","kind":"panel","label":"B  |  Cellular schematic","box":[.30,0,.70,1],"fill":"#F9FBFC","stroke":"#B5C7D0"},
      {"id":"extra","parent":"B","kind":"compartment","label":"Extracellular space","box":[.02,.02,.96,.19],"fill":"#E7F1F5","stroke":"#A3BDCD"},
      {"id":"cyto","parent":"B","kind":"compartment","label":"Cytoplasm","box":[.02,.24,.96,.73],"fill":"#EFF7F3","stroke":"#9CBEB1"},
      {"id":"nuclear","parent":"cyto","kind":"compartment","label":"Nucleus","box":[.57,.06,.40,.50],"fill":"#EEE9F5","stroke":"#B3A4CA"},
      {"id":"inset","parent":"cyto","kind":"inset","label":"Organelle detail","box":[.57,.59,.40,.38],"fill":"#FFF7E9","stroke":"#D8B88E"}
    ]
    def node(id,kind,label,region,box,params=None,layer=0):
        n={"id":id,"kind":kind,"label":label}
        if params is not None:n["params"]=params
        nodes.append(n);places.append({"node":id,"region":region,"box":box,"layer":layer})
    def edge(a,b,relation="line",evidence="illustrative"):
        edges.append({"id":"e"+str(len(edges)+1),"source":a,"target":b,"relation":relation,"evidence":evidence})
    for i,(id,label) in enumerate([("sample","Sample collection"),("culture","Cell preparation"),("intervention","Intervention"),("readout","Readout"),("analysis","Analysis")]):
        node(id,"concept",label,"A",[.14,.03+i*.19,.72,.13])
    for a,b in zip(nodes[:4],nodes[1:5]):edge(a["id"],b["id"],"arrow","supplied")
    node("ligand","concept","Ligand","extra",[.05,.05,.24,.8])
    node("receptor","receptor","Receptor","extra",[.40,.02,.22,.94])
    node("outside","concept","Extracellular cue","extra",[.70,.05,.25,.8])
    node("signal","phosphoprotein","Signal A","cyto",[.04,.05,.22,.19])
    node("relay","concept","Signal B","cyto",[.30,.05,.22,.19])
    node("organelle","mitochondrion_pro","Mitochondrion","cyto",[.04,.32,.23,.23])
    node("lysosome","lysosome","Lysosome","cyto",[.30,.32,.22,.23])
    node("outcome","concept","Outcome to verify","cyto",[.12,.69,.35,.17])
    node("tf","concept","Regulator","nuclear",[.06,.06,.84,.27])
    node("dna","dna","DNA","nuclear",[.06,.38,.84,.30])
    node("gene","concept","Target transcript","nuclear",[.06,.73,.84,.23])
    node("detail","mitochondrion_pro","Detail","inset",[.06,.04,.50,.90])
    node("metabolite","metabolite","Metabolite","inset",[.60,.25,.36,.42])
    for a,b in [("ligand","receptor"),("receptor","signal"),("signal","relay"),("relay","tf"),("tf","dna"),("dna","gene"),("gene","outcome"),("signal","organelle"),("organelle","outcome"),("lysosome","outcome"),("detail","metabolite")]:edge(a,b,"arrow","hypothesis")
    return validate({"version":1,"canvas":[2000,1240],"regions":regions,"placements":places,"scene":{"version":1,"mode":"mechanism","title":"Illustrative multi-compartment composition","nodes":nodes,"edges":edges}})
