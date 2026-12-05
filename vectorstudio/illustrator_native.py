"""Optional native Adobe Illustrator save-as bridge (Windows COM).

Open a private SVG copy as a new document. No mutation of active existing
artwork; no Illustrator install, login, licensing bypass or network action.
Actual Illustrator application and visual compatibility are required.
"""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .vector_export import check_output,inspect

PS=r'''
param([Parameter(Mandatory=$true)][string]$ScriptPath)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$app = New-Object -ComObject Illustrator.Application
try {
    $code = [System.IO.File]::ReadAllText($ScriptPath,[System.Text.Encoding]::UTF8)
    $result = $app.DoJavaScript($code)
    [Console]::WriteLine([string]$result)
} finally {
    [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
'''

def make_script(svg,dest):
    # JSON string literal quoting prevents filenames from becoming JS code.
    source=json.dumps(str(svg),ensure_ascii=True)
    output=json.dumps(str(dest),ensure_ascii=True)
    return r'''
(function() {
    var doc = null;
    var source = new File('''+source+r''');
    var target = new File('''+output+r''');
    // Only the newly opened temporary file may be saved or closed.
    if (!source.exists || target.exists) throw Error("Invalid isolated input/output");
    function hex(s) {
        var result="";
        for (var i=0;i<s.length;i++) {
            var h=s.charCodeAt(i).toString(16);
            result+=("0000"+h).slice(-4);
        }
        return result;
    }
    function facts(d) {
        if (d.rasterItems.length || d.placedItems.length)
            throw Error("Raster or placed art found; refusing native AI export");
        var labels=[];
        for (var i=0;i<d.textFrames.length;i++) labels.push(hex(d.textFrames[i].contents));
        return [String(d.pathItems.length),String(d.compoundPathItems.length),
                String(d.textFrames.length),labels.join(",")].join("|");
    }
    try {
        doc=app.open(source);
        var before=facts(doc);
        if (doc.pathItems.length+doc.compoundPathItems.length+doc.textFrames.length===0)
            throw Error("No editable artwork");
        var opts=new IllustratorSaveOptions();
        opts.pdfCompatible=true;
        doc.saveAs(target,opts);
        doc.close(SaveOptions.DONOTSAVECHANGES);
        doc=null;
        doc=app.open(target);
        var after=facts(doc);
        if (before!==after) throw Error("Native AI reopen changed object or text facts");
        return "VS-AI|"+String(app.version)+"|"+after;
    } finally {
        if (doc!==null) doc.close(SaveOptions.DONOTSAVECHANGES);
    }
})();
'''

def parse_report(stdout,expected_labels):
    lines=[line.strip() for line in stdout.splitlines() if line.startswith("VS-AI|")]
    if len(lines)!=1:raise ValueError("Missing verified Illustrator application report")
    parts=lines[0].split("|")
    if len(parts)!=6:raise ValueError("Invalid Illustrator report")
    _,version,paths,compounds,texts,encoded=parts
    if not version or len(version)>100:raise ValueError("Invalid Illustrator version")
    try:
        paths,compounds,texts=map(int,(paths,compounds,texts))
        labels=[bytes.fromhex(x).decode("utf-16-be") for x in encoded.split(",")] if encoded else []
    except (ValueError,UnicodeError) as exc:raise ValueError("Invalid Illustrator object data") from exc
    if min(paths,compounds,texts)<0 or paths+compounds+texts<=0 or texts!=len(labels):
        raise ValueError("Invalid Illustrator editable counts")
    if Counter(labels)!=Counter(expected_labels):
        raise ValueError("Native Illustrator live text does not exactly match the source")
    return {"illustrator_version":version,"path_items":paths,"compound_paths":compounds,
            "editable_text_frames":texts,"raster_or_placed_items":0,"reopened_in_illustrator":True}

def _run_powershell(ps,jsx):
    if os.name!="nt":raise ValueError("Native AI bridge requires Windows and installed Adobe Illustrator")
    exe=shutil.which("powershell.exe")
    if not exe:raise ValueError("Windows PowerShell unavailable")
    result=subprocess.run([exe,"-NoLogo","-NoProfile","-NonInteractive","-File",str(ps),str(jsx)],
                          stdin=subprocess.DEVNULL,capture_output=True,encoding="utf-8",errors="replace",timeout=180)
    if result.returncode:raise RuntimeError("Illustrator native save/reopen failed; inspect local app or use SVG")
    return result.stdout

def export(source,output):
    if os.name!="nt":raise ValueError("Native AI bridge currently supports Windows only")
    source=Path(source);output=check_output(output,".ai")
    before=sha256(source.read_bytes()).digest()
    doc,info=inspect(source)
    with TemporaryDirectory(prefix=".vs-ai-",dir=output.parent) as tmp:
        work=Path(tmp);svg=work/"isolated.svg";ai=work/"native.ai"
        doc.export(svg)
        jsx=work/"save.jsx";jsx.write_text(make_script(svg,ai),encoding="utf-8")
        ps=work/"driver.ps1";ps.write_text(PS,encoding="utf-8-sig")
        report=parse_report(_run_powershell(ps,jsx),info["labels"])
        if not ai.is_file() or ai.stat().st_size>256*1024*1024:
            raise ValueError("Native AI artifact missing or too large")
        with ai.open("rb") as stream:
            if not stream.read(5).startswith(b"%PDF-"):
                raise ValueError("Expected a PDF-compatible Illustrator file, not an SVG renamed .ai")
        if sha256(source.read_bytes()).digest()!=before:raise ValueError("Source changed")
        os.link(ai,output)
    return {**report,"output":str(output),"format":"native-ai","human_review_required":True}
