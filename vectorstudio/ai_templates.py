"""V3.5.4–6: offline explicit relation input and reusable workflow/abstract templates.

No free-text biological inference is performed by these offline constructors.
"""
import re
from .ai_scene import validate,string

def _scene(mode,title,nodes,edges,note=""):
    return validate({"version":1,"mode":mode,"title":title,"nodes":nodes,"edges":edges,"note":note})

def mechanism(title,relations):
    """One explicit relation per line, e.g. FOSL1 -| ATP8A1.

    Optional ? prefix marks hypothesis. No inferred intermediate nodes.
    """
    if not isinstance(relations,str) or len(relations)>6000:raise ValueError("Invalid relation input")
    names={};nodes=[];edges=[]
    for line in relations.splitlines():
        line=line.strip()
        if not line:continue
        hypothesis=line.startswith("?")
        if hypothesis:line=line[1:].strip()
        parts=re.split(r"\s*(->|-\||--|→|⊣)\s*",line)
        if len(parts)!=3:raise ValueError("Use one explicit A -> B, A -| B or A -- B relation per line")
        a,rel,b=parts
        def node(label):
            label=string(label,32)
            if label not in names:
                key=f"n{len(nodes)+1}";names[label]=key
                nodes.append({"id":key,"kind":"enzyme","label":label})
            return names[label]
        x,y=node(a),node(b)
        edges.append({"id":f"e{len(edges)+1}","source":x,"target":y,"relation":{"->":"arrow","→":"arrow","-|":"inhibition","⊣":"inhibition","--":"line"}[rel],"evidence":"hypothesis" if hypothesis else "supplied"})
    return _scene("mechanism",title,nodes,edges,"User-supplied relations; not independently verified.")

def workflow(title,steps):
    if not isinstance(steps,list) or not 2<=len(steps)<=16:raise ValueError("Provide 2–16 explicit steps")
    nodes=[{"id":f"n{i+1}","kind":"metabolite","label":string(step,32),"params":{"width":180,"height":60}} for i,step in enumerate(steps)]
    edges=[{"id":f"e{i+1}","source":f"n{i+1}","target":f"n{i+2}","relation":"arrow","evidence":"supplied"} for i in range(len(nodes)-1)]
    return _scene("workflow",title,nodes,edges,"User-provided experimental steps; verify actual methods.")

def graphical_abstract(title,context,process,outcome):
    items=[context,process,outcome]
    nodes=[]
    for i,item in enumerate(items):
        if not isinstance(item,dict) or set(item)!={"kind","label"}:raise ValueError("Specify kind and label for each abstract section")
        nodes.append({"id":f"n{i+1}","kind":item["kind"],"label":item["label"]})
    edges=[{"id":"e1","source":"n1","target":"n2","relation":"line","evidence":"illustrative"},{"id":"e2","source":"n2","target":"n3","relation":"line","evidence":"illustrative"}]
    return _scene("graphical_abstract",title,nodes,edges,"Overview layout only; no causal relationship inferred.")
