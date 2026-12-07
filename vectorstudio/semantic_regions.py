"""Open-category reviewed region-to-vector grouping. No disease dictionary.
Only conservative partial groups are claimed; unseen anatomy is not recovered.
"""
import json,re,math,argparse
from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET
import numpy as np
from PIL import Image,ImageDraw
from .svg_document import NS,SVGDocument,tag,xml,render
from .spatial_paths import polygons,split
from .fusion import sha

KINDS={'path','rect','ellipse','circle','line','polygon','polyline'}
ATTRS={'id','data-name','data-structure-kind','d','x','y','width','height','rx','ry','cx','cy','r','x1','y1','x2','y2','points','fill','stroke','stroke-width','fill-rule','fill-opacity','stroke-opacity','opacity'}
def bounds(n):
    if tag(n) not in KINDS or len(n) or set(n.attrib)-ATTRS:return None
    if any(n.get(k,'1') not in ('1','1.0') for k in ('opacity','fill-opacity','stroke-opacity')):return None
    if any(n.get(k,'none')!='none' and not re.fullmatch(r'#[0-9a-fA-F]{6}',n.get(k,'')) for k in ('fill','stroke')):return None
    k=tag(n);f=lambda key,default=0:float(n.get(key,str(default)))
    if k=='path':
        parts=polygons(n.get('d',''))
        if not parts:return None
        boxes=[b for _,b in parts];b=(min(x[0] for x in boxes),min(x[1] for x in boxes),max(x[2] for x in boxes),max(x[3] for x in boxes))
    elif k=='rect':b=(f('x'),f('y'),f('x')+f('width'),f('y')+f('height'))
    elif k in ('ellipse','circle'):
        x,y=f('cx'),f('cy');rx,ry=(f('r'),f('r')) if k=='circle' else (f('rx'),f('ry'));b=(x-rx,y-ry,x+rx,y+ry)
    elif k=='line':b=(min(f('x1'),f('x2')),min(f('y1'),f('y2')),max(f('x1'),f('x2')),max(f('y1'),f('y2')))
    else:return None
    pad=(f('stroke-width',1)/2 if n.get('stroke','none')!='none' else 0)+1
    if not all(math.isfinite(v) for v in (*b,pad)) or not 0<=pad<=81:return None
    return (math.floor(b[0]-pad),math.floor(b[1]-pad),math.ceil(b[2]+pad),math.ceil(b[3]+pad))

def reviewed(rows,size):
    W,H=size
    if not isinstance(rows,list) or not 1<=len(rows)<=24 or len(rows)*W*H>64_000_000:raise ValueError('Use 1–24 reviewed regions within memory budget')
    ids=set();occupied=np.zeros((H,W),bool);out=[]
    for r in rows:
        if not isinstance(r,dict) or set(r)!={'id','label','polygon'}:raise ValueError('Invalid region')
        k,label,pts=r['id'],r['label'],r['polygon']
        if not isinstance(k,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}',k) or k in ids:raise ValueError('Unique region ID required')
        if not isinstance(label,str) or not label.strip() or len(label)>100 or any(ord(c)<32 for c in label):raise ValueError('Invalid open-category label')
        if not isinstance(pts,list) or not 3<=len(pts)<=128 or any(not isinstance(p,list) or len(p)!=2 or any(type(v) is not int for v in p) or not(0<=p[0]<W and 0<=p[1]<H) for p in pts):raise ValueError('Invalid pixel polygon')
        from .polygon_cut import polygon
        polygon(pts,size)
        im=Image.new('1',(W,H));ImageDraw.Draw(im).polygon([tuple(p) for p in pts],fill=1);mask=np.array(im,dtype=bool)
        if (mask&occupied).any() or mask.sum()<16 or mask.mean()>.4:raise ValueError('Overlapping or excessive region; review separately')
        occupied|=mask;ids.add(k);out.append((r,mask,im.getbbox()))
    return out

def same(a,b):return a.size==b.size and a.tobytes()==b.tobytes()
def refs(root):
    out=set()
    for n in root.iter():
        for k,v in n.attrib.items():
            if k.rsplit('}',1)[-1]=='href' and v.startswith('#'):out.add(v[1:])
            out.update(re.findall(r'url\(\s*[\'\"]?#([^\)\'\"\s]+)',v))
    return out

def plan(doc,regions,*,split_paths=True):
    return plan_items(doc,reviewed(regions,doc.preview().size),split_paths=split_paths)

def plan_items(doc,items,*,split_paths=True,precise_masks=False,local_components=False,exact_cuts=False,footprint_limit=160):
    if type(footprint_limit) is not int or not 1<=footprint_limit<=1200:
        raise ValueError("Footprint limit must be 1–1200")
    before=doc.preview();W,H=before.size
    if tuple(doc.viewbox)!=(0,0,W,H) or W*H>16_000_000:raise ValueError('Require native pixel registration')
    root=deepcopy(doc.root)
    if set(root.attrib)-{'viewBox','width','height','version','id','preserveAspectRatio'}:raise ValueError('Unsupported root presentation')
    report=[];occupied=np.zeros((H,W),bool)
    if not 1<=len(items)<=24 or len(items)*W*H>64_000_000:raise ValueError('Invalid region budget')
    for r,mask,box in items:
        if mask.shape!=(H,W) or mask.dtype!=np.bool_ or mask.sum()<16 or mask.mean()>.4 or (mask&occupied).any():raise ValueError('Invalid or overlapping mask')
        occupied|=mask
    for r,mask,box in items:
        trial=deepcopy(root);split_report=None
        if split_paths:
            try:
                s=split(trial,region=box,max_new=2000,local_components=local_components)
                if same(before,render(trial)):split_report=s
                else:trial=deepcopy(root)
            except (ValueError,RuntimeError):trial=deepcopy(root)
        used=refs(trial);selected=[];crossing=0;footprint_tests=0;footprint_selected=0;footprint_pixels=0;footprint_budget_skips=0;cut_candidates=[];cut_report=None
        for n in trial:
            if not n.get('id') or n.get('id') in used:continue
            try:b=bounds(n)
            except (ValueError,TypeError):continue
            if b is None:continue
            x,y,X,Y=b
            if not (0<=x<X<=W and 0<=y<Y<=H):continue
            if mask[y:Y,x:X].all():selected.append(n)
            elif mask[y:Y,x:X].any():
                crossing+=1
                pixels=(X-x)*(Y-y)
                if precise_masks and pixels<=500000:
                    # Cap both candidate count and total raster work. The high
                    # budget is only used in a separately verified retry.
                    if footprint_tests>=footprint_limit or footprint_pixels+pixels>48_000_000:
                        footprint_budget_skips+=1;continue
                    footprint_tests+=1;footprint_pixels+=pixels
                    # Render only this primitive in its native pixel-aligned
                    # bounding viewport; never infer ownership from paint color.
                    isolated=ET.Element(trial.tag,dict(trial.attrib))
                    isolated.set('viewBox',f'{x} {y} {X-x} {Y-y}')
                    isolated.set('width',str(X-x));isolated.set('height',str(Y-y))
                    isolated.append(deepcopy(n))
                    im=render(isolated)
                    if im.size!=(X-x,Y-y):continue
                    alpha=np.asarray(im.convert('RGBA'))[:,:,3]>0
                    if alpha.any() and not (alpha&~mask[y:Y,x:X]).any():
                        selected.append(n);footprint_selected+=1
                    elif exact_cuts and 'polygon' in r and alpha.any() and tag(n)=='path':
                        overlap=int((alpha&mask[y:Y,x:X]).sum())
                        fraction=overlap/int(alpha.sum())
                        # Never cut large backgrounds or low-overlap ambiguous structures.
                        if fraction>=.75 and overlap>=4:
                            cut_candidates.append((fraction,overlap,n.get('id')))
        if cut_candidates:
            from .polygon_cut import partition
            # One bounded batch on a copy, preserving the exact full-image render.
            cut_trial=deepcopy(trial);by_id={n.get('id'):n for n in cut_trial}
            ordered=sorted(cut_candidates,key=lambda v:(-v[0],-v[1],v[2]))[:16]
            try:
                cr=partition(cut_trial,[by_id[k] for _,_,k in ordered],r['polygon'],(W,H))
                if cr['inside_ids'] and same(before,render(cut_trial)):
                    ids={n.get('id') for n in selected}|set(cr['inside_ids'])
                    trial=cut_trial;selected=[n for n in trial if n.get('id') in ids];cut_report=cr
            except (ValueError,RuntimeError):pass
        if not selected:
            report.append({'id':r['id'],'label':r['label'],'status':'unresolved','reason':'no contained supported vector paths','footprint_tests':footprint_tests,'footprint_budget_skips':footprint_budget_skips});continue
        indices=[list(trial).index(n) for n in selected];keys=[n.get('id') for n in selected]
        groupid='vs-semantic-'+r['id'];existing={n.get('id') for n in trial.iter()}
        while groupid in existing:groupid+='-x'
        accepted=None
        for pos in sorted(set((indices[0],indices[-1],indices[len(indices)//2]))):
            cand=deepcopy(trial);children=list(cand);g=ET.Element('{'+NS+'}g',{'id':groupid,'data-name':r['label']})
            members=[children[i] for i in indices]
            for n in members:cand.remove(n);g.append(n)
            cand.insert(pos-sum(i<pos for i in indices),g)
            if same(before,render(cand)):accepted=cand;break
        if accepted is None:
            report.append({'id':r['id'],'label':r['label'],'status':'unresolved','reason':'grouping changes painter order pixels','candidate_paths':len(keys),'footprint_tests':footprint_tests,'footprint_budget_skips':footprint_budget_skips});continue
        removed=deepcopy(accepted);removed.remove(next(n for n in removed if n.get('id')==groupid));delta=np.any(np.asarray(before)!=np.asarray(render(removed)),axis=2)
        if not delta.any() or (delta&~mask).any():
            report.append({'id':r['id'],'label':r['label'],'status':'unresolved','reason':'no visible contribution or change outside reviewed mask','footprint_tests':footprint_tests,'footprint_budget_skips':footprint_budget_skips});continue
        root=accepted;report.append({'id':r['id'],'label':r['label'],'status':'partial_group','group_id':groupid,'child_count':len(keys),'visible_pixels':int(delta.sum()),'region_pixels':int(mask.sum()),'crossing_path_candidates':crossing,'footprint_tests':footprint_tests,'footprint_limit':footprint_limit,'footprint_pixels':footprint_pixels,'footprint_budget_skips':footprint_budget_skips,'footprint_selected':footprint_selected,'uncovered_mask_pixels':int((mask&~delta).sum()),'visible_mask_coverage':float((delta&mask).sum()/mask.sum()),'split_paths':split_report['split_paths'] if split_report else 0,'local_components_used':local_components,'exact_cut_candidates':len(cut_candidates),'exact_cuts_accepted':len(cut_report['inside_ids']) if cut_report else 0,'pixel_exact':True,'semantic_completeness_verified':False})
    if not same(before,render(root)):raise ValueError('Final group proof failed')
    return root,{'regions':report,'pixel_exact':True,'semantic_completeness_verified':False,'automatic_segmentation_used':False,'pixel_masks_used':precise_masks,'publication_ready':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('manifest',type=Path);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args(argv)
    if a.output.exists() or a.output.is_symlink() or not a.output.parent.is_dir():raise ValueError('Choose new output folder')
    if a.manifest.stat().st_size>256*1024:raise ValueError('Manifest too large')
    m=json.loads(a.manifest.read_text(encoding='utf-8'))
    if not isinstance(m,dict) or set(m)!={'source_sha256','regions'} or m['source_sha256']!=sha(a.source):raise ValueError('Manifest must bind exact input SVG')
    doc=SVGDocument(a.source);root,r=plan(doc,m['regions'])
    if sha(a.source)!=m['source_sha256']:raise ValueError('Source changed')
    a.output.mkdir();out=a.output/'grouped.svg';out.write_bytes(xml(root));reopened=SVGDocument(out)
    if not same(doc.preview(),reopened.preview()):raise ValueError('Reopen proof failed')
    reopened.preview().save(a.output/'preview.png');(a.output/'report.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(r,ensure_ascii=False))
if __name__=='__main__':main()
