"""Optional isolated local LibreOffice conversion of trusted legacy PPT."""
import hashlib,os,shutil,subprocess,tempfile
from pathlib import Path

def file_hash(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for part in iter(lambda:f.read(1024*1024),b""):h.update(part)
    return h.hexdigest()

def find_soffice():
    for name in ("soffice","libreoffice"):
        path=shutil.which(name)
        if path:return path
    if os.name=="nt":
        for env in ("ProgramFiles","ProgramFiles(x86)"):
            base=os.environ.get(env)
            if base:
                for binary in ("soffice.com","soffice.exe"):
                    path=Path(base)/"LibreOffice"/"program"/binary
                    if path.is_file():return str(path)
    raise ValueError("Install LibreOffice locally to import legacy .ppt, or save as .pptx in PowerPoint")

def import_deck(source,library,*,trusted=False):
    from .asset_pptx import extract,MAX_ZIP
    source=Path(source).resolve(strict=True)
    if source.suffix.lower()==".pptx":return extract(source,library)
    if source.suffix.lower()!=".ppt" or source.stat().st_size>MAX_ZIP:raise ValueError("Choose a PPT/PPTX up to 256 MiB")
    if not trusted:raise ValueError("Legacy conversion requires a trusted local deck")
    with source.open("rb") as f:
        if f.read(8)!=bytes.fromhex("d0cf11e0a1b11ae1"):raise ValueError("Invalid legacy PPT container")
    before=file_hash(source);binary=find_soffice()
    with tempfile.TemporaryDirectory(prefix="vs-legacy-ppt-") as tmp:
        folder=Path(tmp);profile=(folder/"profile").as_uri()
        out=folder/"converted";out.mkdir()
        result=subprocess.run([binary,"-env:UserInstallation="+profile,"--headless","--nologo",
             "--nodefault","--norestore","--convert-to","pptx:Impress MS PowerPoint 2007 XML",
             "--outdir",str(out),str(source)],stdin=subprocess.DEVNULL,capture_output=True,timeout=180)
        output=out/(source.stem+".pptx")
        if result.returncode or not output.is_file() or not output.stat().st_size or output.stat().st_size>MAX_ZIP:
            raise RuntimeError("LibreOffice conversion failed; try Save As PPTX manually")
        if file_hash(source)!=before:raise ValueError("Source changed during conversion")
        stats=extract(output,library)
        if file_hash(source)!=before:raise ValueError("Source changed during import")
        stats["converted_legacy_ppt"]=True
        return stats
