"""Local perceptual fingerprints for artwork review, not semantic embeddings.

A low Hamming distance is a duplicate hint only. No files are automatically
deleted and no biological identity or permission is inferred from appearance.
"""
import io,sqlite3
from PIL import Image,ImageOps
from .generated_vault import Vault

VERSION="dhash-foreground-v2"

def fingerprint(im):
    rgba=im.convert("RGBA")
    white=Image.new("RGBA",rgba.size,"white");white.alpha_composite(rgba)
    rgb=white.convert("RGB")
    # Crop nearly-white background, preserving position inside the object.
    from PIL import ImageChops
    diff=ImageChops.difference(rgb,Image.new("RGB",rgb.size,"white")).convert("L").point(lambda v:255 if v>14 else 0)
    box=diff.getbbox()
    if not box:raise ValueError("Blank artwork")
    crop=rgb.crop(box)
    scale=96/max(crop.size)
    crop=crop.resize(tuple(max(1,round(v*scale)) for v in crop.size),Image.Resampling.LANCZOS)
    canvas=Image.new("RGB",(96,96),"white");canvas.paste(crop,((96-crop.width)//2,(96-crop.height)//2))
    gray=canvas.convert("L").resize((9,8),Image.Resampling.LANCZOS)
    px=list(gray.get_flattened_data()) if hasattr(gray,"get_flattened_data") else list(gray.getdata());bits=0
    for y in range(8):
        for x in range(8):bits=(bits<<1)|int(px[y*9+x]>px[y*9+x+1]+8)
    return format(bits,"016x")

def distance(a,b):return (int(a,16)^int(b,16)).bit_count()

def initialize(vault):
    with vault.connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS visual_index(hash TEXT NOT NULL REFERENCES blobs(hash), version TEXT NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(hash,version))")

def index(vault,limit=500):
    if type(limit) is not int or not 1<=limit<=2000:raise ValueError("Invalid index batch size")
    initialize(vault)
    with vault.connect() as c:
        keys=[r[0] for r in c.execute("SELECT b.hash FROM blobs b LEFT JOIN visual_index v ON b.hash=v.hash AND v.version=? WHERE v.hash IS NULL ORDER BY b.hash LIMIT ?",(VERSION,limit))]
    count=0;errors=[]
    for key in keys:
        try:
            vault.get_blob(key)
            with Image.open(vault.root/"thumb"/(key+".png")) as im:fp=fingerprint(im)
            with vault.connect() as c:c.execute("INSERT OR REPLACE INTO visual_index VALUES(?,?,?)",(key,VERSION,fp))
            count+=1
        except (ValueError,OSError) as exc:errors.append({"hash":key,"reason":str(exc)[:100]})
    return {"indexed":count,"errors":errors,"version":VERSION,"scope":"local thumbnails; not semantic similarity"}

def similar(vault,key,*,threshold=8,limit=12):
    if type(threshold) is not int or not 0<=threshold<=16 or not 1<=limit<=50:raise ValueError("Invalid similarity limits")
    vault.get_blob(key);initialize(vault)
    with Image.open(vault.root/"thumb"/(key+".png")) as im:fp=fingerprint(im)
    with vault.connect() as c:
        rows=c.execute("SELECT hash,fingerprint FROM visual_index WHERE version=? AND hash!=?",(VERSION,key)).fetchall()
    matches=sorted((distance(fp,r["fingerprint"]),r["hash"]) for r in rows)
    return [{"hash":h,"distance":d,"manual_review_required":True} for d,h in matches if d<=threshold][:limit]
