"""Retrieve a genuine larger public figure for acceptance; never upscale."""
import io,json,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from PIL import Image
from xml.etree import ElementTree as ET
import tarfile
ARTICLE="PMC8147235"
NAME="pharmaceuticals-14-00416-g002.jpg"
CREDIT="Moraes et al. (2021), Pharmaceuticals 14(5), 416, Fig. 2, doi:10.3390/ph14050416, CC BY 4.0; derived automated benchmark."
def get(url,limit):
    with urlopen(Request(url,headers={"User-Agent":"VectorStudio research benchmark/1.0"}),timeout=60) as r:
        if urlparse(r.geturl()).scheme!="https":raise ValueError("Expected HTTPS")
        data=r.read(limit+1)
    if len(data)>limit:raise ValueError("Download exceeds limit")
    return data
def retrieve():
    # Use the open-access repository's explicit full-article asset listing.
    url="https://www.ncbi.nlm.nih.gov/pmc/utils/oa/oa.fcgi?id="+ARTICLE
    xml=ET.fromstring(get(url,1_000_000))
    links=[n.get("href") for n in xml.iter("link") if n.get("format")=="tgz"]
    if len(links)!=1 or not links[0]:raise ValueError("No unique open-access archive")
    archive=links[0]
    if archive.startswith("ftp://"):archive="https://"+archive[6:]
    p=urlparse(archive)
    if p.scheme!="https" or p.hostname!="ftp.ncbi.nlm.nih.gov":raise ValueError("Unexpected archive host")
    data=get(archive,100_000_000)
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:gz") as tar:
        # Never extract a third-party archive to disk.
        items=[m for m in tar.getmembers() if m.isfile() and Path(m.name).name==NAME]
        if len(items)!=1 or items[0].size>24*1024*1024:raise ValueError("No unique bounded source figure")
        f=tar.extractfile(items[0])
        if f is None:raise ValueError("Cannot read figure")
        raw=f.read(24*1024*1024+1)
    with Image.open(io.BytesIO(raw)) as im:
        if im.width<1200 or im.width*im.height>16_000_000 or getattr(im,"n_frames",1)!=1:
            raise ValueError("Original figure does not meet native high-resolution target; no upscaling")
        if abs(im.width/im.height-550/332)>.025:raise ValueError("Unexpected aspect ratio")
        image=im.convert("RGBA")
    return image,{"article":ARTICLE,"archive":archive,"original_name":NAME,"asset_sha256":hashlib.sha256(raw).hexdigest(),"native_size":list(image.size),"credit":CREDIT,"upscaled":False}
def main():
    image,report=retrieve()
    image.save("highres-reference.png")
    Path("highres-source.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print("HIGHRES_SOURCE "+json.dumps(report),flush=True)
if __name__=="__main__":main()
