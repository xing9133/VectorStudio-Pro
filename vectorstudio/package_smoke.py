"""Actual portable executable smoke: Tk, worker, resvg, edit, project reload."""
import json,time
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image,ImageDraw

def smoke_web():
    import threading
    import base64
    import io
    from urllib.request import Request,urlopen
    from .local_web import LocalServer
    from xml.etree import ElementTree as ET
    with LocalServer() as server:
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with urlopen(server.origin+"/",timeout=10) as response:
                if b"VectorStudio Pro" not in response.read():raise RuntimeError("Missing local web page")
            image=Image.new("RGB",(180,120),"white")
            ImageDraw.Draw(image).rectangle((20,20,140,90),fill="#6699bb")
            buf=io.BytesIO();image.save(buf,format="PNG")
            req=Request(server.origin+"/convert",data=buf.getvalue(),headers={
                "Origin":server.origin,"X-VS-Token":server.token,"X-VS-Engine":"free-svg",
                "X-VS-Quality":"style","X-VS-Diagram":"yes","Content-Type":"application/octet-stream"})
            with urlopen(req,timeout=150) as response:result=json.load(response)
            if result["audit"]["raster_node_count"]!=0 or result["metrics"]["full_resolution_size"]!=[180,120]:
                raise RuntimeError("Packaged web conversion failed")
            if ET.fromstring(base64.b64decode(result["svg"])).tag!="{http://www.w3.org/2000/svg}svg":
                raise RuntimeError("Invalid packaged web SVG")
            return result["metrics"]
        finally:server.shutdown();thread.join(timeout=10)

def run():
    import tkinter as tk
    from .desktop import Desktop
    from .desktop_job import TraceJob
    from .svg_document import SVGDocument
    from .project_file import save_project,load_project
    from .fusion import full_resolution_metrics
    with TemporaryDirectory(prefix="vs-package-smoke-") as tmp:
        p=Path(tmp);src=p/"测试图.png"
        image=Image.new("RGBA",(320,200),"white")
        d=ImageDraw.Draw(image);d.rounded_rectangle((20,25,140,130),radius=12,fill="#5294bc")
        d.ellipse((180,40,290,140),fill="#c88c51");image.save(src)
        root=tk.Tk();root.withdraw();app=Desktop(root);root.update()
        job=None
        try:
            app.set_source(src)
            job=TraceJob(src,"style")
            deadline=time.monotonic()+120
            report=None
            while time.monotonic()<deadline:
                report=job.poll()
                if report:break
                root.update();time.sleep(.05)
            if report is None:raise RuntimeError("Packaged worker timed out")
            preview=job.preview()
            output=p/"result.svg";job.export(output)
            doc=SVGDocument(output)
            doc.add_connector((40,170),(150,170),kind="inhibition")
            project=p/"test.vsproj";save_project(project,image,doc)
            _,reloaded=load_project(project)
            if reloaded.preview().tobytes()!=doc.preview().tobytes():
                raise RuntimeError("Project render changed")
            if report["audit"]["raster_node_count"]!=0:raise RuntimeError("Unexpected embedded raster")
            web_metrics=smoke_web()
            print(json.dumps({"package_smoke":"PASS","tk":True,"worker":True,"project_roundtrip":True,"localhost_http":True,"web_metrics":web_metrics,
                 "metrics":full_resolution_metrics(image,preview),"audit":report["audit"]},ensure_ascii=True))
        finally:
            if job:job.close()
            app.close()
    return 0
