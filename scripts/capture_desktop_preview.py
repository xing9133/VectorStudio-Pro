"""Capture real Tk windows against a synthetic local fixture (no private data)."""
from pathlib import Path
import sys,tempfile,time
import tkinter as tk
from PIL import ImageGrab
from vectorstudio.desktop import Desktop
from vectorstudio.svg_document import SVGDocument
from vectorstudio.editor_dialog import EditorDialog
from vectorstudio.ocr_dialog import OCRDialog

SVG="""<svg xmlns="http://www.w3.org/2000/svg" width="960" height="600" viewBox="0 0 960 600">
<rect id="paper" width="960" height="600" fill="#ffffff"/>
<rect id="left" x="30" y="86" width="440" height="470" rx="22" fill="#e7f3fa" stroke="#97b9cb" stroke-width="3"/>
<rect id="right" x="490" y="86" width="440" height="470" rx="22" fill="#eaf3e8" stroke="#a3bfa4" stroke-width="3"/>
<text id="title" x="480" y="51" text-anchor="middle" font-family="Arial" font-size="30" font-weight="bold" fill="#203a50">Scientific illustration · demo</text>
<g id="cell"><path id="cell-body" d="M130 192 Q205 123 265 182 Q318 163 365 238 Q403 306 345 353 Q330 417 245 422 Q158 432 125 358 Q65 291 130 192Z" fill="#bfdeeb" stroke="#6ea2b9" stroke-width="4"/><ellipse id="nucleus" cx="213" cy="292" rx="51" ry="58" fill="#9eb8d3" stroke="#6987a9" stroke-width="3"/><ellipse id="mitochondrion" cx="313" cy="270" rx="39" ry="22" fill="#efc3ac" stroke="#b87f68" stroke-width="3"/><path id="cristae" d="M281 270 Q289 248 297 270 T313 270 T329 270 T345 270" fill="none" stroke="#bb7b67" stroke-width="4"/></g>
<text id="label-cell" x="250" y="478" text-anchor="middle" font-family="Arial" font-size="26" fill="#31536a">Cellular response</text>
<g id="mechanism"><rect id="box-a" x="565" y="148" width="290" height="76" rx="12" fill="#ffffff" stroke="#aac4a9" stroke-width="3"/><rect id="box-b" x="565" y="280" width="290" height="76" rx="12" fill="#ffffff" stroke="#aac4a9" stroke-width="3"/><rect id="box-c" x="565" y="412" width="290" height="76" rx="12" fill="#ffffff" stroke="#aac4a9" stroke-width="3"/><path id="arrows" d="M710 224 V275 M698 262 L710 275 L722 262 M710 356 V407 M698 394 L710 407 L722 394" fill="none" stroke="#558363" stroke-width="5"/>
<text id="ocr-001" x="710" y="195" text-anchor="middle" font-family="Arial" font-size="25" fill="#305440" data-vs-ocr-confidence="98">Signal A</text><text id="ocr-002" x="710" y="327" text-anchor="middle" font-family="Arial" font-size="25" fill="#305440" data-vs-ocr-confidence="91">Protein B</text><text id="ocr-003" x="710" y="459" text-anchor="middle" font-family="Arial" font-size="25" fill="#305440" data-vs-ocr-confidence="96">Response C</text></g></svg>"""

def capture(root,window,out):
    window.update_idletasks();window.lift();root.update();time.sleep(.2);root.update()
    x,y=window.winfo_rootx(),window.winfo_rooty()
    W,H=window.winfo_width(),window.winfo_height()
    ImageGrab.grab(bbox=(x,y,x+W,y+H)).save(out)

def main():
    out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
    root=tk.Tk();d=Desktop(root);root.geometry("1280x800+20+20")
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp);svg=p/"sample.svg";svg.write_text(SVG,encoding="utf-8")
        doc=SVGDocument(svg);png=p/"sample.png";doc.preview().save(png)
        capture(root,root,out/"01-welcome.png")
        d.set_source(png);d.diagram_confirmed.set(True);d.enable_start()
        capture(root,root,out/"02-imported.png")
        root.geometry("1024x640+20+20");capture(root,root,out/"05-compact.png")
        root.geometry("1280x800+20+20");root.update()
        d.configure_engine();capture(root,d.runtime_dialog.window,out/"06-runtime-settings.png");d.runtime_dialog.window.destroy()
        e=EditorDialog(root,doc.preview(),None,"Synthetic sample",document=doc)
        e.window.geometry("1420x850+10+10");e.right_tabs.select(e.text_table.frame)
        e.tree.selection_set("ocr-002");e.select()
        capture(root,e.window,out/"03-editor.png")
        e.window.destroy();root.update()
        o=OCRDialog(root,png,doc.preview(),"style")
        o.window.geometry("1240x790+10+10")
        o.show_review({"text_elements":[{"id":"ocr-001","content":"Signal A","approved":True,"ocr_confidence":.98,"ocr_polygon":[[650,170],[770,170],[770,198],[650,198]]},{"id":"ocr-002","content":"Protein B","approved":False,"ocr_confidence":.91,"ocr_polygon":[[650,301],[770,301],[770,330],[650,330]]}]})
        capture(root,o.window,out/"04-ocr.png")
        o.close()
    d.close()
if __name__=="__main__":main()
