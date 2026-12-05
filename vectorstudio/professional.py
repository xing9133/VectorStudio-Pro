"""Explicitly authorized Xiaomiao vector-path adapter, independent of account storage.

Only the documented path-recognition API is used. No automatic retries,
cross-origin redirects, watermark operations, or journal-image generation.
"""
from __future__ import annotations
import http.client
import io
import json
import math
import os
from pathlib import Path
import ssl
import tempfile
import time
from urllib.parse import urlsplit, quote
import uuid

from PIL import Image
from .engine import read_diagram, _supply_missing_ids
from .cell_engine import safe_svg, digest
from ._free_svg.validate_vector_svg import audit_svg

OFFICIAL = "https://xiaomiao-ai.com"
MAX_UPLOAD = 10 * 1024 * 1024
MAX_RESULT = 64 * 1024 * 1024


class XiaomiaoClient:
    def __init__(self,key,*,consent=False,base_url=OFFICIAL,poll_seconds=5,timeout=840):
        if not consent:
            raise ValueError("Explicit upload and one-credit result authorization required")
        if not key or any(ord(c)<33 or ord(c)>126 for c in key):
            raise ValueError("Provide a valid Xiaomiao API key")
        u=urlsplit(base_url)
        loopback=u.scheme=="http" and u.hostname in {"127.0.0.1","::1","localhost"}
        if base_url!=OFFICIAL and not (loopback and not u.path and not u.username and not u.password and not u.query and not u.fragment):
            raise ValueError("Xiaomiao credentials may only be sent to the official HTTPS host (or a local fixture)")
        if not 0<=poll_seconds<=30 or not 1<=timeout<=900:
            raise ValueError("Invalid polling settings")
        self.key,self.url,self.poll_seconds,self.timeout=key,u,poll_seconds,timeout

    def request(self,method,path,expected,body=None,content_type=None,limit=1024*1024):
        u=self.url
        conn=(http.client.HTTPSConnection(u.hostname,u.port,timeout=45,context=ssl.create_default_context())
              if u.scheme=="https" else http.client.HTTPConnection(u.hostname,u.port,timeout=45))
        headers={"Authorization":"Bearer "+self.key}
        if content_type:
            headers["Content-Type"]=content_type
        try:
            conn.request(method,path,body=body,headers=headers)
            r=conn.getresponse()
            if r.status!=expected:
                raise RuntimeError(f"Xiaomiao HTTP {r.status}; stopped without retry")
            data=r.read(limit+1)
            if len(data)>limit:
                raise ValueError("Xiaomiao response exceeds size limit")
            return data,{k.lower():v for k,v in r.getheaders()}
        except (OSError,http.client.HTTPException) as exc:
            raise RuntimeError("Xiaomiao connection interrupted; check account/job status before retrying") from exc
        finally:
            conn.close()

    def json(self,*args,**kwargs):
        data,_=self.request(*args,**kwargs)
        result=json.loads(data.decode("utf-8"))
        if not isinstance(result,dict):
            raise ValueError("Invalid Xiaomiao JSON response")
        return result

    def balance(self):
        doc=self.json("GET","/api/balance",200)
        amount=doc.get("available_credits")
        if doc.get("ok") is not True or type(amount) not in (int,float) or not math.isfinite(amount) or amount<1:
            raise ValueError("Cannot verify sufficient available credits; upload refused")
        # If a service-specific deny is supplied, honor it.
        services=doc.get("services")
        if (doc.get("query_cost")!=0 or type(doc.get("query_cost")) is not int
                or not isinstance(doc.get("checked_at"),str) or not doc["checked_at"]
                or not isinstance(services,dict) or not isinstance(services.get("images"),dict)
                or services["images"].get("can_submit") is not True):
            raise ValueError("Path service permission or fresh balance metadata missing; upload refused")
        return amount

    def trace(self,image,svg):
        data=io.BytesIO()
        image.save(data,format="PNG")
        payload=data.getvalue()
        if len(payload)>MAX_UPLOAD:
            raise ValueError("Normalized PNG exceeds 10 MB")
        available=self.balance()
        boundary="vs-"+uuid.uuid4().hex
        body=(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="diagram.png"\r\n'
              'Content-Type: image/png\r\n\r\n').encode()+payload+f"\r\n--{boundary}--\r\n".encode()
        submitted=self.json("POST","/api/images",201,body=body,
                            content_type="multipart/form-data; boundary="+boundary)
        job_id=submitted.get("image_id")
        if not isinstance(job_id,str) or not job_id or len(job_id)>200:
            raise ValueError("Missing or invalid image ID; do not automatically resubmit")
        path="/api/images/"+quote(job_id,safe="")
        deadline=time.monotonic()+self.timeout
        try:
            while time.monotonic()<deadline:
                job=self.json("GET",path,200)
                state=job.get("status")
                if state=="completed":
                    break
                if state not in {"received","queued","pending","processing"}:
                    raise RuntimeError("Path recognition stopped in an unexpected or terminal state")
                time.sleep(self.poll_seconds)
            else:
                raise RuntimeError("Path recognition timed out")
            # Only /result returns SVG. /file is the original raster.
            result,headers=self.request("GET",path+"/result",200,limit=MAX_RESULT)
            svg.write_bytes(result)
            return {"job_id":job_id,"available_before":available,
                    "charged":headers.get("x-xiaomiao-charged","unknown")}
        except (RuntimeError,ValueError,OSError) as exc:
            raise RuntimeError(f"Xiaomiao job {job_id[:200]} did not finish locally; check provider before resubmitting") from exc


def trace_professional(source,output,client):
    source=Path(source).resolve(strict=True)
    output=Path(output).absolute()
    if output.suffix.lower()!=".svg" or output.exists() or output.is_symlink():
        raise ValueError("Select a new SVG output")
    before=digest(source)
    image=read_diagram(source)
    if digest(source)!=before:
        raise ValueError("Source changed during import")
    with tempfile.TemporaryDirectory(prefix=".vs-professional-",dir=output.parent) as folder:
        svg=Path(folder)/"geometry.svg"
        billing=client.trace(image,svg)
        try:
            safe_svg(svg)
            _supply_missing_ids(svg)
            report=audit_svg(svg,strict_ids=True,allow_raster=False)
            if report["status"]!="PASS" or report["view_box"]!=[0,0,*image.size]:
                raise ValueError("Invalid vector output or different canvas")
            import resvg_py
            with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(svg)))) as rendered:
                if rendered.size!=image.size:
                    raise ValueError("Render size mismatch")
            if digest(source)!=before:
                raise ValueError("Source changed during conversion")
            os.link(svg,output)
        except Exception as exc:
            raise RuntimeError(f"Downloaded job {billing['job_id']} (charge header {billing['charged']}) failed SVG validation; no output published") from exc
    report["file"]=str(output)
    return {"output":str(output),"engine":"xiaomiao","audit":report,"billing":billing,
            "human_review_required":True}
