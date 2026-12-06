"""Reference-registered, reviewed non-text metrics (no post-hoc masking).

The metric excludes all 7x7 SSIM windows that touch a reviewed text box.
This measures the retained regions, not scientific correctness or full-image
fidelity. The same frozen source-bound mask must be used for every candidate.
"""
import hashlib,json
import numpy as np
from scipy.ndimage import minimum_filter
from skimage.metrics import structural_similarity
from .svg_document import white
from .fusion import sha

def validate_mask(raw,source_digest,size):
    if not isinstance(raw,dict) or set(raw)!={"version","source_sha256","canvas","boxes"} or type(raw["version"]) is not int or raw["version"]!=1:
        raise ValueError("Expected reviewed text mask version 1")
    W,H=size
    if raw["source_sha256"]!=source_digest or raw["canvas"]!=[W,H]:
        raise ValueError("Mask must belong to the exact source image and canvas")
    boxes=raw["boxes"]
    if not isinstance(boxes,list) or not 1<=len(boxes)<=200:
        raise ValueError("Select 1–200 reviewed label rectangles")
    include=np.ones((H,W),dtype=bool)
    for b in boxes:
        if not isinstance(b,list) or len(b)!=4 or any(type(v) is not int for v in b):raise ValueError("Integer pixel rectangle required")
        x,y,X,Y=b
        if not(0<=x<X<=W and 0<=y<Y<=H):raise ValueError("Text rectangle outside source")
        include[y:Y,x:X]=False
    if 1-include.mean()>.35:raise ValueError("More than 35% excluded; review mask")
    return include

def measure(reference,candidate,include):
    if reference.size!=candidate.size:raise ValueError("Candidate canvas differs")
    W,H=reference.size
    if min(W,H)<7 or W*H>16_000_000 or include.shape!=(H,W) or include.dtype!=np.bool_:
        raise ValueError("Invalid native-resolution mask")
    if 1-include.mean()>.35:raise ValueError("Excessive exclusions")
    valid=minimum_filter(include,size=7,mode="constant",cval=0)
    if not valid.any():raise ValueError("No valid SSIM windows")
    a=np.asarray(white(reference.convert("RGBA")));b=np.asarray(white(candidate.convert("RGBA")))
    total=0.;count=0;absolute=0;pixels=0
    for y in range(0,H,128):
        stop=min(H,y+128);sel=include[y:stop]
        absolute+=int(np.abs(a[y:stop][sel].astype(np.int16)-b[y:stop][sel].astype(np.int16)).sum(dtype=np.int64))
        pixels+=int(sel.sum())
        top,end=max(3,y),min(H-3,stop)
        if end<=top:continue
        sel=valid[top:end,3:-3]
        if not sel.any():continue
        _,ss=structural_similarity(a[top-3:end+3],b[top-3:end+3],channel_axis=2,data_range=255,win_size=7,full=True)
        total+=float(ss[3:-3,3:-3][sel].sum(dtype=np.float64));count+=int(sel.sum())*3
    return {"nontext_rgb_ssim":total/count,"nontext_rgb_mae":absolute/(pixels*3),
            "excluded_pixel_fraction":float(1-include.mean()),"valid_ssim_windows":count//3,
            "mask_sha256":hashlib.sha256(include.tobytes()).hexdigest(),"reviewed_mask_required":True,
            "full_image_fidelity_claimed":False}
