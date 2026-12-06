"""Independent adapter for documented LingKe media-task protocol.

The base URL is deliberately mandatory: an associated client's API hostname
does not establish the correct endpoint for the user's LK666 account.
No paid request is made without explicit consent. No automatic resubmission.
"""
import argparse,base64,io,json,os,re,time,urllib.request,urllib.error
from urllib.parse import urlsplit,urlencode
from pathlib import Path
from PIL import Image
from .ai_provider import NoRedirect

MODEL="tt-image-2"
MAX_JSON=1024*1024
MAX_IMAGE=8*1024*1024
QUALITIES=("auto","high","medium","low")
TASK=re.compile(r"[A-Za-z0-9_-]{1,160}\Z")

def validate_base(base):
    if not isinstance(base,str):raise ValueError("Provide your account's verified API base URL")
    u=urlsplit(base)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment or u.path.rstrip("/")!="/api":
        raise ValueError("Expected an exact HTTPS API base ending in /api, verified in your provider's documentation")
    return base.rstrip("/")

def raster_prompt(brief,purpose):
    if not isinstance(brief,str) or not brief.strip() or len(brief)>12000:raise ValueError("Enter a bounded drawing brief")
    common="Professional biomedical illustration with accurate topology, restrained scientific colors, clean contours, flat or gently shaded fills, no fake data or invented scientific findings. "
    if purpose=="asset":common+="One isolated complete object, plain pure white background, no words, arrows, shadows or checkerboard. Leave a generous clear margin. "
    elif purpose=="figure":common+="Complete coherent scientific figure, clearly separated objects and compartments; do not invent relationships. "
    else:raise ValueError("Unknown drawing purpose")
    return common+brief.strip()

def check_size(size):
    if size=="auto":return size
    if not isinstance(size,str) or not re.fullmatch(r"\d{3,4}x\d{3,4}",size):raise ValueError("Use pixel dimensions or auto")
    w,h=map(int,size.split("x"))
    if w%16 or h%16 or max(w,h)>3840 or max(w,h)>3*min(w,h) or not 655360<=w*h<=8294400:
        raise ValueError("Size outside documented TT Image 2 constraints")
    return size

def _reference(path):
    with Path(path).open("rb") as stream:data=stream.read(MAX_IMAGE+1)
    if len(data)>MAX_IMAGE:raise ValueError("Reference image exceeds 8 MiB")
    with Image.open(io.BytesIO(data)) as im:
        if im.format not in {"PNG","JPEG","WEBP"} or im.width*im.height>16_000_000:raise ValueError("Unsupported reference image")
        fmt={"PNG":"png","JPEG":"jpeg","WEBP":"webp"}[im.format];im.verify()
    return "data:image/"+fmt+";base64,"+base64.b64encode(data).decode("ascii")

class Client:
    def __init__(self,base,key_env="LK666_API_KEY"):
        self.base=validate_base(base)
        if not isinstance(key_env,str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}",key_env):raise ValueError("Invalid key variable")
        self.key_env=key_env
    def _request(self,method,path,body=None,timeout=30):
        key=os.environ.get(self.key_env)
        if not key or any(c in key for c in "\r\n"):raise ValueError("Set "+self.key_env+" locally")
        req=urllib.request.Request(self.base+path,data=None if body is None else json.dumps(body,ensure_ascii=False).encode("utf-8"),
            headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json"},method=method)
        try:
            with urllib.request.build_opener(NoRedirect()).open(req,timeout=timeout) as response:raw=response.read(MAX_JSON+1)
        except urllib.error.HTTPError as exc:raise RuntimeError("Media API HTTP "+str(exc.code)+"; verify account endpoint and protocol") from None
        except (urllib.error.URLError,TimeoutError):raise RuntimeError("Request failed; a submitted task may still be billed. Do not blindly resubmit.") from None
        if len(raw)>MAX_JSON:raise ValueError("Response too large")
        result=json.loads(raw)
        if not isinstance(result,dict) or result.get("code",200) not in (0,200,"0","200"):raise ValueError("Provider returned an error or unknown response schema")
        return result
    def models(self,*,consent=False):
        if consent is not True:raise ValueError("Authorize connection to the selected provider")
        result=self._request("GET","/v1/media/models?type=image")
        if not isinstance(result.get("models"),list):raise ValueError("Unexpected model list")
        # Return names only; no credentials or arbitrary server metadata.
        return [m["name"] for m in result["models"] if isinstance(m,dict) and isinstance(m.get("name"),str)]
    def submit(self,brief,*,purpose="figure",size="1536x1024",quality="high",references=(),consent=False):
        if consent is not True:raise ValueError("Explicit consent required for one paid generation and any reference uploads")
        if quality not in QUALITIES:raise ValueError("Invalid quality")
        if len(references)>10:raise ValueError("At most 10 references")
        params={"size":check_size(size),"quality":quality,"n":1}
        if references:
            images=[_reference(p) for p in references]
            if sum(map(len,images))>24*1024*1024:raise ValueError("Reference payload too large")
            params["images"]=images
        result=self._request("POST","/v1/media/generate",{"model":MODEL,"prompt":raster_prompt(brief,purpose),"params":params},timeout=120)
        data=result.get("data")
        task=data.get("task_id") if isinstance(data,dict) else None
        task=task or result.get("task_id")
        if not isinstance(task,(str,int)) or not TASK.fullmatch(str(task)):
            raise ValueError("Unexpected task ID; inspect provider history before resubmitting")
        return str(task)
    def status(self,task_id,*,consent=False):
        if consent is not True:raise ValueError("Authorize task status query")
        if not isinstance(task_id,str) or not TASK.fullmatch(task_id):raise ValueError("Invalid task ID")
        data=self._request("GET","/v1/media/status?"+urlencode({"task_id":task_id}))
        final=data.get("is_final")
        if type(final) is not bool:raise ValueError("Unexpected status schema; confirm your provider protocol")
        urls=data.get("result_urls") or ([data["result_url"]] if data.get("result_url") else [])
        if not isinstance(urls,list) or len(urls)>4 or any(not isinstance(u,str) or urlsplit(u).scheme!="https" or not urlsplit(u).hostname or urlsplit(u).username or urlsplit(u).password for u in urls):
            raise ValueError("Unexpected result URL schema")
        return {"task_id":task_id,"state":str(data.get("state",""))[:80],"is_final":final,
                "result_urls":urls if final and data.get("state")=="success" else [],
                "cost":data.get("cost") if isinstance(data.get("cost"),(str,int,float)) else None,
                "output_kind":"raster_candidate","svg_supported":False}
    def wait(self,task_id,*,consent=False,timeout=600):
        if not 5<=timeout<=900:raise ValueError("Invalid polling duration")
        end=time.monotonic()+timeout
        while True:
            result=self.status(task_id,consent=consent)
            if result["is_final"]:return result
            if time.monotonic()>=end:raise TimeoutError("Task "+task_id+" may still be running; resume status query, do not resubmit")
            time.sleep(5)

def submit_cached(client,vault,query,brief,*,style="scientific",size="1536x1024",quality="high",references=(),consent=False,retry=False):
    """Reserve before a potentially billable request; uncertain submissions block repeat charges."""
    if consent is not True:raise ValueError("Explicit paid generation consent required")
    prompt=raster_prompt(brief,"asset");check_size(size)
    if quality not in QUALITIES or len(references)>10:raise ValueError("Invalid generation parameters")
    # Validate references before recording an uncertain submission.
    if sum(len(_reference(p)) for p in references)>24*1024*1024:raise ValueError("Reference payload too large")
    job=vault.reserve(query,prompt,"tt_image_2",style,retry=retry)
    if not job["created"]:return {**job,"request_sent":False}
    vault.mark_submission(job["id"],uncertain=True)
    task=client.submit(brief,purpose="asset",size=size,quality=quality,references=references,consent=True)
    vault.mark_submission(job["id"],task_id=task)
    return {"id":job["id"],"task_id":task,"state":"submitted","created":True,"request_sent":True}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",required=True);p.add_argument("--key-env",default="LK666_API_KEY")
    p.add_argument("--consent",action="store_true",required=True)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("models")
    a=sub.add_parser("submit");a.add_argument("brief",type=Path);a.add_argument("--purpose",choices=["asset","figure"],default="figure");a.add_argument("--size",default="1536x1024");a.add_argument("--quality",choices=QUALITIES,default="high");a.add_argument("--reference",type=Path,action="append",default=[]);a.add_argument("--query");a.add_argument("--library",type=Path);a.add_argument("--style",default="scientific");a.add_argument("--retry-reviewed",action="store_true")
    a=sub.add_parser("status");a.add_argument("task_id");a.add_argument("--wait",action="store_true")
    a=p.parse_args(argv);client=Client(a.base,a.key_env)
    if a.command=="models":result=client.models(consent=a.consent)
    elif a.command=="submit":
        with a.brief.open("rb") as f:brief=f.read(48001)
        if len(brief)>48000:raise ValueError("Brief too large")
        if a.purpose=="asset":
            if not a.query:p.error("Asset generation requires --query for persistent duplicate protection")
            from .asset_library import Library
            from .generated_vault import Vault
            result=submit_cached(client,Vault(Library(a.library)),a.query,brief.decode("utf-8"),style=a.style,size=a.size,quality=a.quality,references=a.reference,consent=a.consent,retry=a.retry_reviewed)
        else:result={"task_id":client.submit(brief.decode("utf-8"),purpose=a.purpose,size=a.size,quality=a.quality,references=a.reference,consent=a.consent)}
    else:result=(client.wait if a.wait else client.status)(a.task_id,consent=a.consent)
    # Result URLs can be signed; display locally, never save in project metadata.
    print(json.dumps(result,ensure_ascii=False));return 0
if __name__=="__main__":raise SystemExit(main())
