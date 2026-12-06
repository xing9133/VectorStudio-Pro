"""Deterministic orthogonal routing between explicit illustration boxes.

Routes avoid inflated rectangular node/label footprints. Region borders are
not obstacles. Crossings between distinct routes are not prohibited.
"""
import heapq,math
from .ai_layout import intersects_segment

def expand(b,gap):
    x,y,X,Y=b;return (x-gap,y-gap,X+gap,Y+gap)

def inside(p,b):
    return b[0]+1e-6<p[0]<b[2]-1e-6 and b[1]+1e-6<p[1]<b[3]-1e-6

def clear(a,b,obstacles):
    # Only interior is forbidden; travel along expanded borders is permitted.
    return not any(intersects_segment(a,b,(x+.001,y+.001,X-.001,Y-.001)) for x,y,X,Y in obstacles)

def ports(box,sides):
    x,y,X,Y=box;cx=(x+X)/2;cy=(y+Y)/2
    pts={"left":(x,cy),"right":(X,cy),"top":(cx,y),"bottom":(cx,Y)}
    return [pts[s] for s in sides]

def route(source,target,boxes,canvas,*,gap=8,source_sides=("left","right","top","bottom"),target_sides=("left","right","top","bottom")):
    if source==target or source not in boxes or target not in boxes:raise ValueError("Invalid endpoints")
    W,H=canvas;lim=(10,65,W-10,H-45)
    obs=[expand(b,gap) for b in boxes.values()]
    starts=ports(expand(boxes[source],gap),source_sides)
    ends=ports(expand(boxes[target],gap),target_sides)
    # Visibility grid from obstacle boundaries, endpoints and canvas margins.
    xs={lim[0],lim[2]};ys={lim[1],lim[3]}
    for x,y,X,Y in obs:xs.update((x,X));ys.update((y,Y))
    for x,y in starts+ends:xs.add(x);ys.add(y)
    xs=sorted(x for x in xs if lim[0]<=x<=lim[2]);ys=sorted(y for y in ys if lim[1]<=y<=lim[3])
    points={(x,y) for x in xs for y in ys if not any(inside((x,y),b) for b in obs)}
    adj={p:[] for p in points}
    def connect(line,axis):
        for a,b in zip(line,line[1:]):
            if clear(a,b,obs):
                length=abs(a[0]-b[0])+abs(a[1]-b[1])
                if length>1e-6:
                    adj[a].append((b,axis,length));adj[b].append((a,axis,length))
    for y in ys:connect([(x,y) for x in xs if (x,y) in points],1)
    for x in xs:connect([(x,y) for y in ys if (x,y) in points],2)
    goals=set(ends)&points
    heap=[];best={};prev={}
    for p in sorted(set(starts)&points):
        state=(p,0);best[state]=0.;heapq.heappush(heap,(0.,state))
    finish=None
    while heap:
        cost,state=heapq.heappop(heap)
        if cost!=best[state]:continue
        p,axis=state
        if p in goals and axis:finish=state;break
        for q,new_axis,length in adj[p]:
            nxt=(q,new_axis);score=cost+length+(24 if axis and axis!=new_axis else 0)
            if score<best.get(nxt,math.inf):
                best[nxt]=score;prev[nxt]=state;heapq.heappush(heap,(score,nxt))
    if finish is None:raise ValueError("No obstacle-free orthogonal route")
    path=[];cur=finish
    while True:
        path.append(cur[0])
        if cur not in prev:break
        cur=prev[cur]
    path.reverse();out=[]
    for p in path:
        if len(out)>=2 and ((out[-2][0]==out[-1][0]==p[0]) or (out[-2][1]==out[-1][1]==p[1])):out[-1]=p
        else:out.append(p)
    if len(out)<2:raise ValueError("Degenerate route")
    return out
