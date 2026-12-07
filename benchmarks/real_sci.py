"""Real published, licensed schematic benchmark. No AI upload, no hand-redrawn substitute."""
import json,os,time
from pathlib import Path
from xml.etree import ElementTree as ET
from urllib.request import urlopen,Request
from PIL import Image,ImageDraw,ImageFont
from vectorstudio.fusion import reconstruct,render_svg,heatmap,metrics
from vectorstudio.cell_engine import LocalCellRuntime
from vectorstudio import ocr

URL="https://mdpi-res.com/pharmaceuticals/pharmaceuticals-14-00416/article_deploy/html/images/pharmaceuticals-14-00416-g002-550.jpg"
CREDIT="Moraes et al. (2021), Pharmaceuticals 14(5), 416, Fig. 2, doi:10.3390/ph14050416. CC BY 4.0 https://creativecommons.org/licenses/by/4.0/. Derived automated reconstruction, not original artwork."
out=Path("real-sci-results");out.mkdir(exist_ok=True)
src=out/"original.png"
req=Request(URL,headers={"User-Agent":"VectorStudio research benchmark/1.0"})
with urlopen(req,timeout=35) as response:
    data=response.read(20_000_001)
if len(data)>20_000_000:raise ValueError("Figure download too large")
import io
with Image.open(io.BytesIO(data)) as im:
    if im.width<500 or im.width*im.height>16_000_000:raise ValueError("Unexpected figure dimensions")
    im.convert("RGBA").save(src)
reference=Image.open(src).convert("RGBA")
(out/"SOURCE.txt").write_text(CREDIT+"\n"+URL+"\nPublisher web rendition, 550 px nominal width.\n",encoding="utf-8")
cell=None
try:cell=LocalCellRuntime(os.environ["VECTORSTUDIO_CELL_CHECKOUT"],os.environ["VECTORSTUDIO_CELL_PYTHON"])
except Exception as exc:print("CELL_SETUP_FAILED",str(exc)[:250],flush=True)
report={"credit":CREDIT,"source":URL,"size":list(reference.size),"modes":{}}
def record(name,svg,extra):
    rendered=render_svg(svg)
    rendered.save(out/(name+".png"))
    heatmap(reference,rendered).save(out/(name+"-heat.png"))
    root=ET.parse(svg).getroot()
    labels=["".join(t.itertext()) for t in root.iter(ocr.SVG+"text")]
    report["modes"][name]={"metrics":metrics(reference,rendered),"live_text":labels,"extra":extra,"svg_bytes":svg.stat().st_size}
    print("REAL_SCI_RESULT",name,json.dumps(report["modes"][name],ensure_ascii=False),flush=True)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
svg=out/"offline.svg"
r=reconstruct(src,svg,cell_runtime=cell)
record("offline",svg,r["fusion"])
try:
    from vectorstudio.svg_document import SVGDocument
    doc=SVGDocument(svg)
    prior=doc.preview()
    split_report=doc.split_spatial()
    split_report["pixel_exact"]=prior.tobytes()==doc.preview().tobytes()
    split_path=out/"offline-spatial.svg";doc.export(split_path)
    record("offline-spatial",split_path,split_report)
    # Fixed manually located region for this particular 550px published figure.
    # Candidate inclusion is geometry only, not a validated organelle mask.
    from vectorstudio.region_candidates import candidates
    regional=SVGDocument(svg)
    if reference.size==(550,332):
        region=(236,190,306,225)
        regional.split_spatial(region=region)
        facts=candidates(regional,region)
        facts["region"]=list(region)
        facts["contained_count"]=len(facts["contained"])
        facts["crossing_count"]=len(facts["crossing"])
        report["region_candidates"]=facts
        print("REAL_REGION_CANDIDATES",json.dumps(facts),flush=True)
        overlay=reference.copy();draw=ImageDraw.Draw(overlay)
        draw.rectangle(region,outline="#ff6600",width=2)
        overlay.save(out/"review-region.png")
        if len(facts["contained"])>=2:
            regional.name_object_set(facts["contained"],"Mitochondrion region - unverified candidates")
            regional.export(out/"review-region.svg")
        try:
            from vectorstudio.mask_candidates import mask_candidates
            maskdoc=SVGDocument(svg);maskdoc.split_spatial(region=region)
            polygon=[(247,198),(257,194),(275,192),(288,194),(298,198),(303,205),(299,214),(287,220),(270,222),(252,220),(247,216)]
            maskfacts=mask_candidates(maskdoc,polygon)
            report["mask_candidates"]=maskfacts
            print("REAL_MASK_CANDIDATES",json.dumps(maskfacts),flush=True)
            outline=reference.copy();ImageDraw.Draw(outline).line(polygon+[polygon[0]],fill="#ff9900",width=1)
            outline.save(out/"review-mask.png")
            crossing=[r["id"] for r in maskfacts["rows"] if not r["whole"]][:8]
            if crossing:
                cut=maskdoc.cut_polygon(crossing,polygon)
                report["polygon_cut"]=cut
                print("REAL_POLYGON_CUT",json.dumps(cut),flush=True)
                if cut["inside_ids"]:
                    outcut=out/"review-mask-cut.svg";maskdoc.export(outcut)
                    record("review-mask-cut",outcut,cut)
        except Exception as exc:
            report["mask_failure"]=str(exc)[:500]
            print("MASK_BENCHMARK_FAILED",report["mask_failure"],flush=True)
    # Try only a few candidates on the published image, never infer success
    # from the synthetic fixture or modify the original benchmark SVG.
    try:
        from vectorstudio.gradient_rebuild import suggest
        gradient_doc=SVGDocument(split_path)
        region=(0,0,reference.width,reference.height)
        proposal=suggest(gradient_doc.root,region,limit=3)
        facts={"proposed":len(proposal["candidates"]),"eligible_local_bands":proposal["eligible_local_bands"],"attempts":[]}
        for i,row in enumerate(proposal["candidates"]):
            try:
                gd=SVGDocument(split_path)
                rr=gd.reconstruct_gradient(row["ids"],reference)
                candidate=out/f"offline-gradient-{i+1}.svg";gd.export(candidate)
                record(f"offline-gradient-{i+1}",candidate,rr)
                facts["attempts"].append({"candidate":row,"status":"accepted","report":rr})
            except Exception as exc:
                facts["attempts"].append({"candidate":row,"status":"rejected","reason":str(exc)[:250]})
        report["gradient_candidates"]=facts
        print("REAL_GRADIENT_CANDIDATES",json.dumps(facts),flush=True)
    except Exception as exc:
        report["gradient_failure"]=str(exc)[:500]
        print("GRADIENT_BENCHMARK_FAILED",report["gradient_failure"],flush=True)
    try:
        curves=SVGDocument(split_path)
        curve_report=curves.fit_curves()
        curve_path=out/"offline-curves.svg";curves.export(curve_path)
        record("offline-curves",curve_path,curve_report)
    except Exception as exc:
        report["curve_failure"]=str(exc)[:500]
        print("CURVE_BENCHMARK_FAILED",report["curve_failure"],flush=True)
    try:
        simplification=doc.simplify_polygons()
        simplified=out/"offline-spatial-simplified.svg";doc.export(simplified)
        record("offline-spatial-simplified",simplified,simplification)
    except Exception as exc:
        report["simplification_failure"]=str(exc)[:500]
        print("SIMPLIFICATION_BENCHMARK_FAILED",report["simplification_failure"],flush=True)
except Exception as exc:
    report["spatial_failure"]=str(exc)[:500]
    print("SPATIAL_BENCHMARK_FAILED",report["spatial_failure"],flush=True)
# OCR raw candidates are explicitly NOT human-reviewed. Run this isolated test
# to measure the automatic pipeline, not to approve a scientific figure.
try:
    home=Path(os.environ["FREE_SVG_HOME"])
    rt=ocr.LocalRuntime(os.environ["VECTORSTUDIO_FREE_CHECKOUT"],home,home/"venvs/free-svg/bin/python")
    review=out/"ocr-detected.json";ocr.detect(src,review,rt)
    doc=ocr._json(review)
    report["ocr_detected"]=[row["content"] for row in doc["text_elements"]]
    print("OCR_DETECTED",json.dumps(report["ocr_detected"],ensure_ascii=False),flush=True)
    # Test-only approval to expose raw OCR errors; never production auto-approval.
    for row in doc["text_elements"]:row["approved"]=True
    unreviewed=out/"ocr-unreviewed-test.json";ocr._write_json(unreviewed,doc)
    svg=out/"ocr-uncorrected.svg"
    r=ocr.apply(src,unreviewed,svg,rt,engine="auto-fusion",cell_runtime=cell)
    record("ocr-uncorrected",svg,{"warning":"Uncorrected OCR test only; not human-approved",**r})
    from vectorstudio.text_fit import calibrate
    import shutil
    fitted=out/"ocr-font-fit.svg";shutil.copyfile(svg,fitted)
    typography=calibrate(src,fitted,doc["text_elements"])
    record("ocr-font-fit",fitted,typography)
    try:
        if cell is None:raise ValueError("Cell runtime unavailable")
        from vectorstudio.text_table import recovery_audit,replace_text,native_rows
        from vectorstudio.svg_document import SVGDocument,xml,tag
        high=out/"ocr-cell64-protected.svg"
        high_stats=ocr.apply(src,unreviewed,high,rt,engine="cell-precision-64",cell_runtime=cell,fit_typography=True,protect_outside=True)
        hd=SVGDocument(high);audit=recovery_audit(hd,doc["text_elements"])
        high_stats["native_text_audit"]=audit
        original=xml(hd.root);nodes=native_rows(hd)
        # Edit a real recovered label on a test copy, then verify all nontext subtrees and undo.
        if not nodes:raise AssertionError("No editable native labels")
        row=next(r for r in nodes if r["editable"] and not r["hidden"] and r["text"])
        geometry={k:xml(n) for k,n in hd.nodes.items() if tag(n) not in ("text","g")}
        replacement="VectorStudio test label"
        if replace_text(hd,[row["id"]],row["text"],replacement)!=1:raise AssertionError("Native label edit failed")
        if any(xml(hd.nodes[k])!=v for k,v in geometry.items()):raise AssertionError("Text editing changed geometry")
        hd.export(out/"ocr-cell64-label-edit-test.svg")
        if not hd.undo() or xml(hd.root)!=original:raise AssertionError("Text undo failed")
        high_stats["native_edit_roundtrip"]={"passed":True,"id":row["id"],"geometry_preserved":True,"undo_exact":True,"test_only":True}
        record("ocr-cell64-protected",high,{"warning":"Uncorrected OCR test; denominator is detected rows, not all source labels",**high_stats})
    except Exception as exc:
        report["cell64_ocr_failure"]=str(exc)[:500]
        print("CELL64_OCR_BENCHMARK_FAILED",report["cell64_ocr_failure"],flush=True)
    try:
        flat=out/"ocr-flat-fit.svg"
        flat_stats=ocr.apply(src,unreviewed,flat,rt,engine="auto-fusion",cell_runtime=cell,fit_typography=True,flat_repair=True)
        record("ocr-flat-fit",flat,{"warning":"Uncorrected OCR test only",**flat_stats})
    except Exception as exc:
        report["flat_failure"]=str(exc)[:500]
        print("FLAT_REPAIR_BENCHMARK_FAILED",report["flat_failure"],flush=True)
except Exception as exc:
    report["ocr_failure"]=str(exc)[:500]
    print("OCR_BENCHMARK_FAILED",report["ocr_failure"],flush=True)
(out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
# Actual generated contact sheet, not a design illustration.
files=[("Original","original.png"),("Offline winner","offline.png"),("Offline difference","offline-heat.png")]
if (out/"ocr-uncorrected.png").exists():files.extend([("OCR uncorrected","ocr-uncorrected.png"),("OCR difference","ocr-uncorrected-heat.png")])
w,h=reference.size;sheet=Image.new("RGB",(w*2,(h+35)*((len(files)+1)//2)),"white");d=ImageDraw.Draw(sheet)
for i,(label,file) in enumerate(files):
    x=(i%2)*w;y=(i//2)*(h+35);d.text((x+8,y+8),label,fill="black")
    im=Image.open(out/file).convert("RGBA");sheet.paste(im,(x,y+30),im)
sheet.save(out/"comparison.png")
