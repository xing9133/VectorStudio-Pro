"""Conservative spatial separation of opaque, closed polygon subpaths.

Preserve touching/nested bounding boxes, holes, fill rules and paint order.
This is spatial partitioning, not semantic organelle segmentation.
"""
from collections import defaultdict
from copy import deepcopy
import math
import re

TOKEN = re.compile(r'[MLZ]|[-+]?\d+(?:\.\d+)?')
ALLOWED = {'id','d','fill','stroke','stroke-width','fill-opacity','stroke-opacity','fill-rule','opacity','data-name','data-structure-kind','data-vs-locked'}

def polygons(data):
    tokens = TOKEN.findall(data)
    if TOKEN.sub('',data).strip(' ,\t\r\n') or len(tokens)>600000:
        return None
    result=[];i=0
    while i<len(tokens):
        start=i;points=[]
        if tokens[i]!='M':return None
        i+=1
        while True:
            if i+1>=len(tokens):return None
            try:x,y=float(tokens[i]),float(tokens[i+1])
            except ValueError:return None
            if not all(math.isfinite(v) and abs(v)<=32000 for v in (x,y)):return None
            points.append((x,y));i+=2
            if i>=len(tokens):return None
            if tokens[i]=='Z':i+=1;break
            if tokens[i]!='L':return None
            i+=1
        if len(points)<3:return None
        xs,ys=zip(*points)
        result.append((' '.join(tokens[start:i]),(min(xs),min(ys),max(xs),max(ys))))
    return result

def components(parts,tile):
    parents=list(range(len(parts)));bins=defaultdict(list);comparisons=0
    def find(i):
        while parents[i]!=i:parents[i]=parents[parents[i]];i=parents[i]
        return i
    for i,(_,b) in enumerate(parts):
        x,y,X,Y=b
        u0,u1=math.floor(x/tile),math.floor(X/tile)
        v0,v1=math.floor(y/tile),math.floor(Y/tile)
        if (u1-u0+1)*(v1-v0+1)>4096:return None
        cells=[(u,v) for u in range(u0,u1+1) for v in range(v0,v1+1)]
        near=set(j for cell in cells for j in bins[cell])
        comparisons+=len(near)
        if comparisons>2_000_000:return None
        for j in near:
            a,c,A,C=parts[j][1]
            if x<=A and X>=a and y<=C and Y>=c:parents[find(i)]=find(j)
        for cell in cells:bins[cell].append(i)
    groups=defaultdict(list)
    for i in range(len(parts)):groups[find(i)].append(i)
    return list(groups.values())

def split(root,tile=48,region=None,max_new=4000,*,local_components=False):
    if not 16<=tile<=256:raise ValueError('Tile must be 16–256 SVG units')
    if root.get('transform') or root.get('style') or root.get('data-vs-locked')=='1':
        raise ValueError('Unsupported transformed/styled/locked root')
    if region is not None and (len(region)!=4 or not all(math.isfinite(v) for v in region) or region[0]>=region[2] or region[1]>=region[3]):raise ValueError('Invalid region')
    used={n.get('id') for n in root.iter()};refs=set()
    for n in root.iter():
        for k,v in n.attrib.items():
            if k!='id':refs.update(re.findall(r'#([\w.-]+)',v))
    report={'split_paths':0,'new_paths':0,'region_ids':[],'skipped':0,'native_primitives':0,'crossing_primitives':0};serial=0
    # The plain graphics wrapper produced by manual_label_layers is purely
    # structural. Never descend into arbitrary biological or transformed groups.
    parents=[root]+[n for n in root if n.tag.endswith('}g') and n.get('data-name')=='Graphics' and n.get('id','').startswith('vs-graphics-layer') and not(set(n.attrib)-{'id','data-name','data-structure-kind'}) and n.get('id') not in refs]
    for parent,node in [(p,n) for p in parents for n in list(p)]:
        kind=node.tag.rsplit('}',1)[-1]
        key=node.get('id')
        if kind!='path':
            if region is None or kind not in ('rect','line','circle','ellipse'):continue
            # Keep whole simple primitives, never split a crossing native line.
            if not key or key in refs or node.get('data-vs-locked')=='1' or node.get('data-vs-object-set') or len(node) or node.get('opacity','1') not in ('1','1.0'):
                report['skipped']+=1;continue
            from .region_candidates import bounds as primitive_bounds
            b=primitive_bounds(node)
            if b is None or node.get('marker') or node.get('display') or node.get('visibility'):
                report['skipped']+=1;continue
            x,y,X,Y=b;a,t,A,B=region
            if a<=x and t<=y and A>=X and B>=Y:
                report['region_ids'].append(key);report['native_primitives']+=1
            elif x<=A and X>=a and y<=B and Y>=t:report['crossing_primitives']+=1
            continue
        if (not key or key in refs or set(node.attrib)-ALLOWED or len(node) or node.get('data-vs-locked')=='1' or node.get('stroke','none')!='none' or not re.fullmatch(r'#[0-9a-fA-F]{6}',node.get('fill','')) or node.get('fill-opacity','1') not in ('1','1.0') or node.get('opacity','1') not in ('1','1.0')):
            report['skipped']+=1;continue
        parts=polygons(node.get('d',''))
        if not parts or len(parts)>10000:continue
        connected=components(parts,tile)
        if connected is None:report['skipped']+=1;continue
        buckets=defaultdict(list)
        for component in connected:
            bounds=[parts[i][1] for i in component]
            x=min(b[0] for b in bounds);y=min(b[1] for b in bounds);X=max(b[2] for b in bounds);Y=max(b[3] for b in bounds)
            if region is not None:
                if local_components and x<=region[2] and X>=region[0] and y<=region[3] and Y>=region[1]:
                    # Keep each potentially relevant disconnected component separate.
                    # The component still retains touching rings and nested holes.
                    bucket=('local',component[0])
                else:
                    bucket='inside' if region[0]<=x and region[1]<=y and region[2]>=X and region[3]>=Y else 'outside'
            else:
                bucket=(math.floor(x/tile),math.floor(y/tile)) if X-x<=tile and Y-y<=tile else ('component',component[0])
            buckets[bucket].extend(component)
        if len(buckets)<2:
            if 'inside' in buckets:report['region_ids'].append(key)
            continue
        if report['new_paths']+len(buckets)>max_new:report['skipped']+=1;continue
        pos=list(parent).index(node);parent.remove(node)
        for offset,(bucket,indices) in enumerate(buckets.items()):
            child=deepcopy(node)
            while True:
                serial+=1;new=f'vs-spatial-{serial}'
                if new not in used:used.add(new);break
            child.set('id',new);child.set('d',' '.join(parts[i][0] for i in sorted(indices)))
            parent.insert(pos+offset,child)
            if bucket=='inside':report['region_ids'].append(new)
        report['split_paths']+=1;report['new_paths']+=len(buckets)
    return report
