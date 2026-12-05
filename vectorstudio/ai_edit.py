"""Masked AI text removal for reviewed schematic labels only.

The local OCR clean copy defines the permitted pixel mask. A provider's
image is never trusted outside that mask. No requests without consent.
"""
from __future__ import annotations

import base64
import http.client
import io
import json
import ssl
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .ai_vision import VisionConfig, MAX_IMAGE
from .engine import read_diagram

MAX_REPLY = 64 * 1024 * 1024
PROMPT = ("Remove only the existing visible lettering indicated by the mask. "
          "Reconstruct the small background areas, keeping the identical canvas, "
          "scientific symbols outside the mask, arrows, line geometry and colors. "
          "Do not add any labels, shapes or scientific content.")


def png_bytes(image):
    buf=io.BytesIO()
    image.save(buf,format="PNG")
    return buf.getvalue()


def build_mask(original, local_clean, approved):
    """Only changed pixels inside explicitly approved polygons may be edited."""
    if original.size!=local_clean.size:
        raise ValueError("Local text-cleaned copy has a different canvas")
    allowed=Image.new("L",original.size)
    draw=ImageDraw.Draw(allowed)
    for row in approved:
        draw.polygon([tuple(p) for p in row["ocr_polygon"]],fill=255)
    changed=np.any(np.asarray(original.convert("RGBA"))!=np.asarray(local_clean.convert("RGBA")),axis=2)
    mask=np.where(changed & (np.asarray(allowed)>0),255,0).astype(np.uint8)
    if not mask.any():
        raise ValueError("No eligible local text-removal pixels; check reviewed boxes")
    # Guard against a large mislabeled region being used for generative redraw.
    if np.count_nonzero(mask)>mask.size*.25:
        raise ValueError("Text mask exceeds 25% of image; use local tracing or smaller reviewed areas")
    return Image.fromarray(mask)


def multipart(model, source, mask):
    boundary="vs-"+uuid.uuid4().hex
    chunks=[]
    for name,value in (("model",model),("prompt",PROMPT),("size","auto"),("n","1")):
        chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'+value+"\r\n").encode())
    for name,data in (("image",source),("mask",mask)):
        chunks.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{name}.png"\r\nContent-Type: image/png\r\n\r\n').encode()+data+b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks),"multipart/form-data; boundary="+boundary


def request_edit(config, key, image, mask):
    u,path=config.endpoint("/images/edits")
    if not key or any(ord(c)<33 or ord(c)>126 for c in key):
        raise ValueError("A valid API key is required")
    source_bytes=png_bytes(image.convert("RGBA"))
    api_mask=Image.new("RGBA",image.size,(0,0,0,255))
    api_mask.putalpha(Image.fromarray(255-np.asarray(mask)))
    mask_bytes=png_bytes(api_mask)
    if len(source_bytes)>MAX_IMAGE or len(mask_bytes)>4*1024*1024:
        raise ValueError("Source or mask exceeds request size limit")
    body,ctype=multipart(config.model,source_bytes,mask_bytes)
    if u.scheme=="https":
        conn=http.client.HTTPSConnection(u.hostname,u.port,timeout=config.timeout,context=ssl.create_default_context())
    else:
        conn=http.client.HTTPConnection(u.hostname,u.port,timeout=config.timeout)
    try:
        conn.request("POST",path,body=body,headers={"Content-Type":ctype,"Authorization":"Bearer "+key,
                                                    "Accept":"application/json"})
        response=conn.getresponse()
        if response.status!=200:
            raise RuntimeError(f"Image-edit provider HTTP {response.status}; check model and dimensions")
        data=response.read(MAX_REPLY+1)
        if len(data)>MAX_REPLY:
            raise ValueError("Image-edit reply exceeds size limit")
        doc=json.loads(data.decode("utf-8"))
        # Do not follow remote image URLs; only accept inline base64.
        content=base64.b64decode(doc["data"][0]["b64_json"],validate=True)
        with Image.open(io.BytesIO(content)) as result:
            if result.size!=image.size:
                raise ValueError("AI image dimensions differ; refusing to rescale or warp scientific graphics")
            if result.format not in {"PNG","JPEG","WEBP"} or getattr(result,"n_frames",1)!=1:
                raise ValueError("Unsupported image-edit output")
            return result.convert("RGBA")
    except (OSError,http.client.HTTPException) as exc:
        raise RuntimeError("Image-edit provider connection or decoding failed") from exc
    except (KeyError,IndexError,TypeError) as exc:
        raise ValueError("Image-edit response must contain inline b64_json") from exc
    finally:
        conn.close()


class MaskedCleaner:
    def __init__(self, config:VisionConfig,key,*,consent=False):
        if not consent:
            raise ValueError("Explicit consent to image-edit upload and potential charges is required")
        self.config,self.key=config,key

    def __call__(self,source,local_clean,destination,approved):
        original=read_diagram(Path(source))
        local=read_diagram(Path(local_clean))
        mask=build_mask(original,local,approved)
        candidate=request_edit(self.config,self.key,original,mask)
        # Even if the provider ignored its mask, preserve all original pixels
        # outside our locally established mask. The user must inspect the result.
        final=Image.composite(candidate,original,mask)
        permitted=np.asarray(mask)>0
        a,b=np.asarray(original),np.asarray(final)
        if np.any(a[~permitted]!=b[~permitted]):
            raise RuntimeError("Image protection invariant failed")
        final.save(destination,format="PNG")
        return {"mask_pixels":int(permitted.sum()),"outside_mask_changes":0,
                "human_review_required":True}
