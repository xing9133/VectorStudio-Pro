"""Experimental official Sign in with ChatGPT for local personal use.

No browser cookies, no backend-api, no API-key fallback. Single local account,
session-only by default; optional Windows DPAPI renewable credentials.
Live eligibility and login must be verified on the user's machine.
"""
import base64,hashlib,http.client,io,json,os,re,secrets,ssl,tempfile,time,uuid,webbrowser
from dataclasses import dataclass,field
from http.server import HTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlencode,urlsplit,parse_qs
from .ai_profiles import config_path
from .ai_vision import MAX_IMAGE,MAX_REPLY
from .browser_assist import create_task,prompt,import_reply
from .engine import read_diagram

AUTH="auth.openai.com"
RESOURCE="https://api.openai.com/v1"
CALLBACK="/auth/callback"
SCOPES="openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
REQUIRED={"resource.invoke","chatgpt.tokens.use.direct"}

def b64(data):return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")
def registration_path():return config_path().with_name("siwc-registration.json")
def load_registration(path=None):
    p=Path(path or registration_path())
    if p.exists():
        if p.stat().st_size>4096:raise ValueError("Invalid local registration")
        doc=json.loads(p.read_text(encoding="utf-8"))
        if set(doc)!={"host_id","client_id","subject_hash"} or not re.fullmatch(r"urn:uuid:[0-9a-f-]{36}",doc["host_id"]):raise ValueError("Invalid local registration")
        if doc["client_id"] and (not re.fullmatch(r"oaiapp_[A-Za-z0-9_-]{1,250}",doc["client_id"]) or not re.fullmatch(r"[0-9a-f]{64}",doc["subject_hash"])):raise ValueError("Invalid saved client")
        return doc
    doc={"host_id":"urn:uuid:"+str(uuid.uuid4()),"client_id":"","subject_hash":""}
    save_registration(doc,p)
    return doc

def save_registration(doc,path):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=p.parent,prefix=".vs-siwc-") as temp:
        candidate=Path(temp)/"registration.json"
        candidate.write_text(json.dumps(doc),encoding="utf-8");os.chmod(candidate,0o600);os.replace(candidate,p)

def authorize_url(reg,redirect,state,nonce,verifier):
    params={
        "client_id":reg["client_id"] or "dynamic_agent_client",
        "ext_agent_host_id":reg["host_id"],
        "response_type":"code","redirect_uri":redirect,"scope":SCOPES,
        "resource":RESOURCE,"state":state,"nonce":nonce,
        "code_challenge_method":"S256","code_challenge":b64(hashlib.sha256(verifier.encode("ascii")).digest())}
    if not reg["client_id"]:params["agent_name_hint"]="VectorStudio Pro"
    return "https://"+AUTH+"/api/accounts/authorize?"+urlencode(params)

def callback_values(query,state,registered):
    fields=parse_qs(query,keep_blank_values=True,max_num_fields=20)
    if any(len(v)!=1 for v in fields.values()):raise ValueError("Ambiguous callback")
    data={k:v[0] for k,v in fields.items()}
    if not secrets.compare_digest(data.get("state",""),state):raise ValueError("OAuth state mismatch")
    if "error" in data:raise ValueError("Authorization declined or unavailable")
    client=data.get("client_id",registered)
    if not re.fullmatch(r"oaiapp_[A-Za-z0-9_-]{1,250}",client) or (registered and client!=registered):raise ValueError("Unexpected issued client")
    if not data.get("code") or len(data["code"])>4096:raise ValueError("Missing authorization code")
    return client,data["code"]

def json_request(host,path,method="GET",body=None,headers=None):
    conn=http.client.HTTPSConnection(host,timeout=30,context=ssl.create_default_context())
    try:
        conn.request(method,path,body=body,headers=headers or {})
        r=conn.getresponse()
        if r.status!=200:raise RuntimeError(f"Official service HTTP {r.status}")
        raw=r.read(MAX_REPLY+1)
        if len(raw)>MAX_REPLY:raise ValueError("Response exceeds limit")
        return json.loads(raw)
    finally:conn.close()

def verify_identity(id_token,client,nonce):
    # Maintained JWT implementation. Never trust unverified decoded claims.
    try:import jwt
    except ImportError as exc:raise RuntimeError("Install optional vectorstudio-pro[siwc] first") from exc
    try:
        # Fixed trusted origin, never use a token-supplied key URL.
        jwks=json_request(AUTH,"/.well-known/jwks.json")
        header=jwt.get_unverified_header(id_token)
        keys=[k for k in jwks["keys"] if k.get("kid")==header.get("kid") and k.get("kty")=="RSA" and k.get("use","sig")=="sig"]
        if len(keys)!=1 or header.get("alg")!="RS256":raise ValueError("Unsupported signing key")
        key=jwt.PyJWK.from_dict(keys[0],algorithm="RS256").key
        claims=jwt.decode(id_token,key,algorithms=["RS256"],issuer="https://"+AUTH,audience=client,
                          options={"require":["exp","iss","aud","sub"]+(["nonce"] if nonce is not None else [])},leeway=5)
        if (nonce is not None and claims.get("nonce")!=nonce) or not isinstance(claims["sub"],str) or not claims["sub"]:raise ValueError("Invalid identity")
        return claims
    except Exception as exc:raise ValueError("Official identity verification failed") from exc

@dataclass
class Session:
    client_id:str
    expires:float
    scopes:frozenset
    _token:str=field(repr=False)
    def bearer(self):
        if time.time()>=self.expires or not REQUIRED.issubset(self.scopes):raise ValueError("Sign in again and authorize ChatGPT plan usage")
        return {"Authorization":"Bearer "+self._token}

def sign_in(*,consent=False,path=None,remember=False):
    if remember:
        from .siwc_vault import Vault
        p=Path(path or registration_path());vault=Vault(p)
        if not consent:raise ValueError("Explicit account authorization required")
        with vault.locked():return _sign_in(consent=True,path=p,vault=vault)
    return _sign_in(consent=consent,path=path)

def _sign_in(*,consent=False,path=None,vault=None):
    if not consent:raise ValueError("Explicit account authorization required")
    # Fail before opening browser if signature verification dependency absent.
    try:import jwt
    except ImportError as exc:raise RuntimeError("Install optional vectorstudio-pro[siwc] first") from exc
    if not hasattr(jwt,"PyJWK"):raise RuntimeError("PyJWT unavailable")
    p=Path(path or registration_path());reg=load_registration(p)
    state,nonce,verifier=(secrets.token_urlsafe(32) for _ in range(3))
    result={}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            u=urlsplit(self.path)
            if self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}" or u.path!=CALLBACK:
                self.send_error(404);return
            try:
                fields=parse_qs(u.query,keep_blank_values=True,max_num_fields=20)
                if fields.get("state")!=[state]:raise ValueError("State mismatch")
            except ValueError:self.send_error(400);return
            try:result["callback"]=callback_values(u.query,state,reg["client_id"])
            except ValueError as exc:result["error"]=str(exc)
            data=b"Authorization response received. Return to VectorStudio Pro for validation."
            self.send_response(200);self.send_header("Content-Type","text/plain");self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    with HTTPServer(("127.0.0.1",0),Handler) as server:
        server.timeout=1
        redirect=f"http://127.0.0.1:{server.server_port}"+CALLBACK
        if not webbrowser.open(authorize_url(reg,redirect,state,nonce,verifier)):raise RuntimeError("Unable to open system browser")
        deadline=time.monotonic()+180
        while not result and time.monotonic()<deadline:server.handle_request()
    if "callback" not in result:raise ValueError(result.get("error","Authorization timed out"))
    client,code=result["callback"]
    doc=json_request(AUTH,"/api/accounts/oauth/token","POST",
        urlencode({"grant_type":"authorization_code","client_id":client,"code":code,"code_verifier":verifier,"redirect_uri":redirect,"resource":RESOURCE}),
        {"Content-Type":"application/x-www-form-urlencoded"})
    claims=verify_identity(doc.get("id_token",""),client,nonce)
    digest=hashlib.sha256(claims["sub"].encode()).hexdigest()
    if reg["subject_hash"] and reg["subject_hash"]!=digest:raise ValueError("Returned account differs from saved registration")
    scopes=frozenset(doc.get("scope","").split())
    # A valid identity does not establish permission to consume plan usage.
    if not REQUIRED.issubset(scopes):raise ValueError("ChatGPT plan permission not granted")
    token=doc.get("access_token","");expires=doc.get("expires_in",0)
    if not isinstance(token,str) or not token or any(ord(c)<33 or ord(c)>126 for c in token) or type(expires) not in (int,float) or not 0<expires<=86400*30:raise ValueError("Invalid access token response")
    save_registration({"host_id":reg["host_id"],"client_id":client,"subject_hash":digest},p)
    session=Session(client,time.time()+expires-5,scopes,token)
    if vault is not None:
        vault.write(credential_record(doc,client,digest,reg["host_id"]))
    return session

def list_models(session):
    doc=json_request("api.openai.com","/v1/models",headers=session.bearer())
    rows=doc.get("models")
    if not isinstance(rows,list) or len(rows)>1000:raise ValueError("Invalid model catalog")
    return [(r["slug"],r.get("display_name",r["slug"])) for r in rows if isinstance(r,dict) and r.get("visibility")=="list" and isinstance(r.get("slug"),str) and 0<len(r["slug"])<=200]

def collect_sse(stream):
    parts=[];total=0;size=0;deadline=time.monotonic()+180
    while time.monotonic()<deadline:
        line=stream.readline(MAX_REPLY+1)
        if not line:break
        total+=len(line)
        if total>16*MAX_REPLY:raise ValueError("Stream exceeds limit")
        if not line.startswith(b"data:"):continue
        obj=json.loads(line[5:].strip())
        kind=obj.get("type")
        if kind=="response.output_text.delta":
            delta=obj["delta"]
            if not isinstance(delta,str):raise ValueError("Invalid text delta")
            size+=len(delta.encode("utf-8"))
            if size>MAX_REPLY:raise ValueError("Text exceeds limit")
            parts.append(delta)
        elif kind in {"response.failed","response.incomplete","error"}:raise RuntimeError("Official inference did not complete")
        elif kind=="response.completed":
            text="".join(parts)
            if not text.strip():raise ValueError("Empty completed response")
            return text
    raise RuntimeError("No response.completed event")

def recognize(source,session,model,*,consent=False):
    if not consent:raise ValueError("Explicit per-image upload permission required")
    headers=session.bearer()
    task=create_task(source)
    buf=io.BytesIO();read_diagram(source).save(buf,format="PNG")
    data=buf.getvalue()
    if len(data)>MAX_IMAGE:raise ValueError("Image exceeds request limit")
    body={"model":model,"store":False,"stream":True,"input":[{"role":"user","content":[
        {"type":"input_text","text":prompt(task)},
        {"type":"input_image","image_url":"data:image/png;base64,"+base64.b64encode(data).decode("ascii")}]}]}
    conn=http.client.HTTPSConnection("api.openai.com",timeout=120,context=ssl.create_default_context())
    try:
        conn.request("POST","/v1/responses",json.dumps(body).encode("utf-8"),{**headers,"Content-Type":"application/json","Accept":"text/event-stream"})
        response=conn.getresponse()
        if response.status!=200:raise RuntimeError(f"Official Responses HTTP {response.status}; no fallback")
        result=collect_sse(response)
    finally:conn.close()
    doc=import_reply(source,task,result);doc["origin"]="siwc-suggestions"
    return doc


def token_value(value):
    if not isinstance(value,str) or not 1<=len(value)<=32768 or any(ord(c)<33 or ord(c)>126 for c in value):
        raise ValueError("Invalid credential response")
    return value

def credential_record(doc,client,subject,host,*,previous=None):
    if doc.get("token_type","").lower()!="bearer":raise ValueError("Unexpected token type")
    scopes=doc.get("scope")
    if not isinstance(scopes,str) or not REQUIRED.issubset(scopes.split()):raise ValueError("Required plan scopes missing")
    expires=doc.get("expires_in")
    if type(expires) not in (int,float) or not 30<expires<=86400:raise ValueError("Invalid credential lifetime")
    now=time.time()
    earliest=doc.get("earliest_refresh_at",now)
    # Only accept numeric absolute epoch timestamps here; an unknown format
    # fails closed rather than attempting early refresh.
    if type(earliest) not in (int,float) or not now-86400<=earliest<=now+86400:
        raise ValueError("Unsupported earliest-refresh timestamp")
    return {"client_id":client,"subject_hash":subject,"host_id":host,
            "access_token":token_value(doc.get("access_token")),
            "refresh_token":token_value(doc.get("refresh_token")),
            "id_token":token_value(doc.get("id_token") or (previous or {}).get("id_token")),
            "scopes":sorted(set(scopes.split())),"expires_at":now+expires,
            "earliest_refresh_at":earliest}

def record_session(record,reg):
    if not isinstance(record,dict) or set(record)!={"client_id","subject_hash","host_id","access_token","refresh_token","id_token","scopes","expires_at","earliest_refresh_at"}:
        raise ValueError("Invalid saved authorization")
    if any(record[k]!=reg[k] for k in ("client_id","subject_hash","host_id")):
        raise ValueError("Saved credential does not match registered account")
    for k in ("access_token","refresh_token","id_token"):token_value(record[k])
    scopes=record["scopes"]
    if not isinstance(scopes,list) or any(not isinstance(x,str) for x in scopes) or not REQUIRED.issubset(scopes):
        raise ValueError("Saved plan authorization missing")
    if any(type(record[k]) not in (int,float) or not 0<record[k]<1e11 for k in ("expires_at","earliest_refresh_at")):
        raise ValueError("Invalid saved expiration")
    return Session(reg["client_id"],record["expires_at"]-5,frozenset(scopes),record["access_token"])

def resume(*,consent=False,path=None,vault=None):
    """Explicitly resume local account; no background refresh or API fallback."""
    if not consent:raise ValueError("Explicit account authorization required")
    from .siwc_vault import Vault
    p=Path(path or registration_path());vault=vault or Vault(p)
    with vault.locked():
        reg=load_registration(p);record=vault.read()
        if record is None:return None
        session=record_session(record,reg)
        now=time.time()
        if now<session.expires-60:return session
        if now<record["earliest_refresh_at"]:
            session.bearer()
            return session
        doc=json_request(AUTH,"/api/accounts/oauth/token","POST",
            urlencode({"grant_type":"refresh_token","client_id":reg["client_id"],
                       "refresh_token":record["refresh_token"],"resource":RESOURCE}),
            {"Content-Type":"application/x-www-form-urlencoded"})
        # Refresh is bound to the same issued client and stored credential.
        # If a new ID token is returned, verify its signed identity before
        # using it. Refresh responses do not require the old auth nonce.
        if doc.get("id_token"):
            claims=verify_identity(doc["id_token"],reg["client_id"],None)
            if hashlib.sha256(claims["sub"].encode()).hexdigest()!=reg["subject_hash"]:
                raise ValueError("Refreshed identity differs from saved account")
        updated=credential_record(doc,reg["client_id"],reg["subject_hash"],reg["host_id"],previous=record)
        vault.write(updated)
        return record_session(updated,reg)

def forget_local(*,consent=False,path=None):
    """Remove local credential only; explicitly distinguish remote revocation."""
    if not consent:raise ValueError("Explicit local sign-out confirmation required")
    from .siwc_vault import Vault
    p=Path(path or registration_path());vault=Vault(p)
    with vault.locked():vault.clear()
    return {"local_credentials_removed":True,"remote_revocation_confirmed":False}
