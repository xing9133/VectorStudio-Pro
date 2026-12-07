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
    # Exercise the optional local ChatGPT authorization prerequisites in the
    # frozen process. No browser, credentials or network access is involved.
    from jwt import PyJWK
    from cryptography.hazmat.primitives.asymmetric import rsa
    if PyJWK is None or rsa is None:
        raise RuntimeError("Packaged ChatGPT authorization dependencies missing")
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
            if app.engine_choice.get()!="cell-precision-64":raise RuntimeError("Packaged default is not Cell Precision 64")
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
            from .asset_library import Library
            from .asset_starter import seed
            from .asset_pptx import extract
            from pptx import Presentation
            from pptx.enum.shapes import MSO_SHAPE
            from pptx.util import Inches
            from pptx.dml.color import RGBColor
            lib=Library(p/"AssetHub")
            if seed(lib)!=10 or seed(lib)!=0:raise RuntimeError("Packaged asset seed/dedup failed")
            presentation=Presentation();slide=presentation.slides.add_slide(presentation.slide_layouts[6])
            shape=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,Inches(1),Inches(1),Inches(2),Inches(1))
            shape.fill.solid();shape.fill.fore_color.rgb=RGBColor(66,126,166)
            shape.line.fill.background()
            deck=p/"asset.pptx";presentation.save(deck)
            # Theme effect style may be present; remove it in a controlled source fixture
            # so the extraction tests only explicit shape appearance.
            from zipfile import ZipFile
            from xml.etree import ElementTree as ET
            cleaned=p/"explicit.pptx"
            with ZipFile(deck) as srczip, ZipFile(cleaned,"w") as destzip:
                for info in srczip.infolist():
                    payload=srczip.read(info.filename)
                    if info.filename=="ppt/slides/slide1.xml":
                        tree=ET.fromstring(payload)
                        ns="{http://schemas.openxmlformats.org/presentationml/2006/main}"
                        for node in tree.iter(ns+"sp"):
                            style=node.find(ns+"style")
                            if style is not None:node.remove(style)
                        payload=ET.tostring(tree,encoding="utf-8")
                    destzip.writestr(info,payload)
            stats=extract(cleaned,lib)
            if stats["added"]!=1 or stats["native_shapes"]!=1:raise RuntimeError("Packaged PPTX extraction failed")
            canvas=SVGDocument.blank(400,300)
            key=canvas.add_asset(lib.get(lib.search("mitochondria")[0]["id"]),(20,20,170,120))
            canvas.add_text("NF-κB",180,130)
            proposal=canvas.preview_asset_replacement(key,lib.get(lib.search("nuclear")[0]["id"]))
            canvas.apply_asset_replacement(proposal)
            canvas_project=p/"drawing.vsproj";save_project(canvas_project,Image.new("RGBA",(400,300),"white"),canvas)
            _,restored=load_project(canvas_project)
            if canvas.preview().tobytes()!=restored.preview().tobytes():raise RuntimeError("Asset project roundtrip failed")
            web_metrics=smoke_web()
            from .codex_skill import ENGINE as CODEX_ENGINE
            from .desktop import discover_runtime_root
            print(json.dumps({"package_smoke":"PASS","tk":True,"worker":True,"project_roundtrip":True,"localhost_http":True,"chatgpt_auth_dependencies":True,"runtime_root":str(discover_runtime_root()) if discover_runtime_root() else None,"codex_options_configured":bool(app.codex_options),"codex_engine_auto_selected":app.engine_choice.get()==CODEX_ENGINE,"cell_runtime_configured":bool(app.cell_checkout and app.cell_python and Path(app.cell_checkout).is_dir() and Path(app.cell_python).is_file()),"asset_hub":True,"pptx_asset_import":True,"asset_replacement":True,"web_metrics":web_metrics,
                 "metrics":full_resolution_metrics(image,preview),"audit":report["audit"]},ensure_ascii=True))
        finally:
            if job:job.close()
            app.close()
    return 0
