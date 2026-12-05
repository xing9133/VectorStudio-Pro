"""Actual portable executable smoke: Tk, worker, resvg, edit, project reload."""
import json,time
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image,ImageDraw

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
            print(json.dumps({"package_smoke":"PASS","tk":True,"worker":True,"project_roundtrip":True,
                 "metrics":full_resolution_metrics(image,preview),"audit":report["audit"]},ensure_ascii=True))
        finally:
            if job:job.close()
            app.close()
    return 0
