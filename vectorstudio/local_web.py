"""Private localhost conversion preview. No cloud upload or arbitrary file access."""
import argparse
import base64
import io
import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from .engine import PRESETS,read_diagram
from .cell_engine import ENGINES,MAX_SVG_BYTES
from .fusion import ENGINE as FUSION_ENGINE,full_resolution_metrics
from .desktop_job import TraceJob

MAX_INPUT=32*1024*1024
PAGE="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>VectorStudio Pro · 本地工作站</title>
<style>
*{box-sizing:border-box}body{margin:auto;max-width:1280px;padding:24px;font:15px system-ui,sans-serif;color:#25334a;background:#f5f7fa}h1{font-size:25px;margin:0 0 8px}p{line-height:1.55}header{margin-bottom:20px}.panel{background:#fff;border:1px solid #dce3eb;border-radius:12px;padding:16px;margin:12px 0}label{display:block;margin:10px 0}button,select,input{font:inherit}button,select{padding:8px 12px;border:1px solid #aebdcd;border-radius:6px;background:white}button{cursor:pointer}button:disabled{opacity:.5;cursor:default}#run{background:#245e8b;color:white;border:0}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}.pair img{width:100%;height:auto;max-height:65vh;object-fit:contain;background:white;border:1px solid #e1e5eb}.stats{display:flex;flex-wrap:wrap;gap:20px;font-variant-numeric:tabular-nums}#notice{white-space:pre-wrap;overflow-wrap:anywhere}.muted{color:#526477}@media(max-width:720px){.pair{grid-template-columns:1fr}body{padding:12px}}
</style><header><h1>VectorStudio Pro</h1><p class="muted">V2.8 本地转换预览 · 仅本机处理 · 不自动上传</p></header>
<section class="panel"><label>原始科研示意图（PNG/JPEG，最大32 MiB）<br><input id="file" type="file" accept="image/png,image/jpeg"></label>
<label>引擎 <select id="engine"></select> 预设 <select id="quality"></select></label>
<label><input id="confirm" type="checkbox"> 我确认这是示意图或流程图，不是原始实验或临床影像。</label>
<button id="run" disabled>开始本地转换</button> <button id="download" disabled>下载真实 SVG</button>
<p id="notice" role="status">请选择图像并确认类型。</p></section>
<section class="pair"><div class="panel"><strong>原始图像</strong><p><img id="original" alt="原始图片"></p></div><div class="panel"><strong>实际 SVG 渲染</strong><p><img id="preview" alt="转换后渲染"></p></div></section>
<section class="panel"><strong>原尺寸质量指标</strong><p class="stats"><span>SSIM：<b id="ssim">—</b></span><span>RGB MAE：<b id="mae">—</b></span><span>矢量元素：<b id="nodes">—</b></span><span>嵌入位图：<b id="rasters">—</b></span></p><p class="muted">SSIM 不是科学信息正确率。当前 Web 预览只支持转换、评分与导出；对象/文字精细编辑仍在桌面端完成。</p></section>
<script src="/app.js" defer></script></html>"""
JS=r"""
const $=id=>document.getElementById(id);
const config=CONFIG;
let busy=false, result=null, sourceUrl=null, previewUrl=null;
function options(id,items){for(const item of items){const o=document.createElement('option');o.value=item;o.textContent=item;$(id).append(o)}}
options('engine',config.engines);options('quality',config.presets);
function refresh(){$('run').disabled=busy||!$('file').files.length||!$('confirm').checked;$('download').disabled=busy||!result;for(const id of ['file','engine','confirm'])$(id).disabled=busy;$('quality').disabled=busy||$('engine').value!=='free-svg'}
function reset(){result=null;if(previewUrl){URL.revokeObjectURL(previewUrl);previewUrl=null}$('preview').removeAttribute('src');for(const id of ['ssim','mae','nodes','rasters'])$(id).textContent='—';refresh()}
$('file').addEventListener('change',()=>{reset();$('confirm').checked=false;if(sourceUrl)URL.revokeObjectURL(sourceUrl);const f=$('file').files[0];if(f){sourceUrl=URL.createObjectURL(f);$('original').src=sourceUrl}else{$('original').removeAttribute('src')}refresh()});
$('engine').addEventListener('change',reset);$('quality').addEventListener('change',reset);$('confirm').addEventListener('change',refresh);
function decode(data,type){const raw=atob(data),bytes=new Uint8Array(raw.length);for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);return new Blob([bytes],{type})}
$('run').addEventListener('click',async()=>{const f=$('file').files[0];if(!f||!$('confirm').checked||busy)return;reset();busy=true;refresh();$('notice').textContent='正在本机转换与评分…';
try{if(f.size>config.maxInput)throw Error('文件超过32 MiB');const r=await fetch('/convert',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-VS-Token':config.token,'X-VS-Engine':$('engine').value,'X-VS-Quality':$('engine').value==='free-svg'?$('quality').value:'style','X-VS-Diagram':'yes'},body:f});
const out=await r.json();if(!r.ok)throw Error(out.error||'转换失败');result=decode(out.svg,'image/svg+xml');previewUrl=URL.createObjectURL(decode(out.preview,'image/png'));$('preview').src=previewUrl;$('ssim').textContent=out.metrics.full_resolution_rgb_ssim.toFixed(6);$('mae').textContent=out.metrics.full_resolution_rgb_mae.toFixed(4);$('nodes').textContent=out.audit.vector_element_count;$('rasters').textContent=out.audit.raster_node_count;$('notice').textContent='转换完成。请核对科学细节后下载。';
}catch(e){result=null;$('notice').textContent='未完成：'+e.message}finally{busy=false;refresh()}});
$('download').addEventListener('click',()=>{if(!result)return;const url=URL.createObjectURL(result),a=document.createElement('a');a.href=url;a.download='VectorStudio-reconstruction.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)});
refresh();
"""

class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,port=0,*,cell_checkout=None,cell_python=None):
        if bool(cell_checkout)!=bool(cell_python):raise ValueError("Supply both optional Cell runtime paths")
        self.token=secrets.token_urlsafe(32)
        self.cell_checkout=cell_checkout;self.cell_python=cell_python
        self.engines=list(ENGINES if cell_checkout else ENGINES[:1])+[FUSION_ENGINE]
        self.gate=threading.Lock()
        super().__init__(("127.0.0.1",port),Handler)
        self.host=f"127.0.0.1:{self.server_address[1]}"
        self.origin="http://"+self.host
    def get_request(self):
        sock,addr=super().get_request();sock.settimeout(20);return sock,addr

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_bytes(self,status,data,kind):
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Connection","close")
        self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
        self.close_connection=True
    def json(self,status,data):
        self.send_bytes(status,json.dumps(data,ensure_ascii=True).encode("utf-8"),"application/json; charset=utf-8")
    def good_host(self):
        return self.headers.get("Host")==self.server.host
    def do_GET(self):
        if not self.good_host():return self.json(403,{"error":"Invalid local host"})
        if self.path=="/":return self.send_bytes(200,PAGE.encode("utf-8"),"text/html; charset=utf-8")
        if self.path=="/app.js":
            config={"token":self.server.token,"engines":self.server.engines,"presets":list(PRESETS),"maxInput":MAX_INPUT}
            return self.send_bytes(200,JS.replace("CONFIG",json.dumps(config),1).encode("utf-8"),"text/javascript; charset=utf-8")
        self.json(404,{"error":"Unknown route"})
    def do_POST(self):
        if not self.good_host() or self.headers.get("Origin")!=self.server.origin or not secrets.compare_digest(self.headers.get("X-VS-Token",""),self.server.token):
            return self.json(403,{"error":"Local session validation failed"})
        if self.path!="/convert":return self.json(404,{"error":"Unknown route"})
        if self.headers.get("X-VS-Diagram")!="yes":return self.json(400,{"error":"Confirm diagram type"})
        engine=self.headers.get("X-VS-Engine","");quality=self.headers.get("X-VS-Quality","")
        if engine not in self.server.engines or quality not in PRESETS or (engine!="free-svg" and quality!="style"):
            return self.json(400,{"error":"Unsupported engine or preset"})
        if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Type")!="application/octet-stream":return self.json(400,{"error":"Invalid request encoding"})
        try:length=int(self.headers.get("Content-Length","0"))
        except ValueError:return self.json(400,{"error":"Invalid file size"})
        if not 0<length<=MAX_INPUT:return self.json(413,{"error":"File exceeds supported size"})
        if not self.server.gate.acquire(blocking=False):return self.json(409,{"error":"Another local conversion is running"})
        job=None
        try:
            payload=self.rfile.read(length)
            if len(payload)!=length:raise ValueError("Incomplete input")
            with TemporaryDirectory(prefix="vs-web-") as tmp:
                p=Path(tmp);source=p/"input.png";source.write_bytes(payload)
                original=read_diagram(source)
                # Normalize decoded pixels and remove embedded input metadata.
                original.save(source,format="PNG")
                job=TraceJob(source,quality,engine=engine,cell_checkout=self.server.cell_checkout,cell_python=self.server.cell_python)
                deadline=time.monotonic()+210;report=None
                while time.monotonic()<deadline:
                    report=job.poll()
                    if report:break
                    time.sleep(.05)
                if not report:raise RuntimeError("Local conversion timeout")
                svg=job.export(p/"output.svg")
                if svg.stat().st_size>MAX_SVG_BYTES:raise ValueError("SVG too large")
                preview=job.preview()
                metrics=full_resolution_metrics(original,preview)
                small=preview.copy();small.thumbnail((1400,1400),Image.Resampling.LANCZOS)
                buf=io.BytesIO();small.save(buf,format="PNG")
                self.json(200,{"svg":base64.b64encode(svg.read_bytes()).decode("ascii"),"preview":base64.b64encode(buf.getvalue()).decode("ascii"),"metrics":metrics,"audit":{k:report["audit"][k] for k in ("vector_element_count","raster_node_count")}})
        except (ValueError,RuntimeError,OSError) as exc:
            self.json(422,{"error":str(exc)[:300]})
        finally:
            if job:job.close()
            self.server.gate.release()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=0)
    p.add_argument("--no-browser",action="store_true")
    p.add_argument("--cell-checkout",type=Path)
    p.add_argument("--cell-python",type=Path)
    args=p.parse_args(argv)
    with LocalServer(args.port,cell_checkout=args.cell_checkout,cell_python=args.cell_python) as server:
        print("VectorStudio local web: "+server.origin,flush=True)
        if not args.no_browser:webbrowser.open(server.origin)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
    return 0

if __name__=="__main__":raise SystemExit(main())
