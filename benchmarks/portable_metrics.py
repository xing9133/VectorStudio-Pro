"""Measure real private Windows bundle; no downloads or release publication."""
import argparse,json,statistics,subprocess,time
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument("--app",type=Path,required=True);p.add_argument("--zip",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    folder=a.app.resolve();exe=folder/"VectorStudioPro.exe"
    files=[p for p in folder.rglob("*") if p.is_file()]
    if not exe.is_file() or not (folder/"_internal").is_dir():raise ValueError("Incomplete one-folder bundle")
    samples=[]
    for _ in range(5):
        tick=time.perf_counter()
        proc=subprocess.run([str(exe),"--startup-probe"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=60,check=True)
        elapsed=(time.perf_counter()-tick)*1000
        rows=[json.loads(l) for l in proc.stdout.splitlines() if l.strip().startswith('{"startup_probe"')]
        if len(rows)!=1 or rows[0]["startup_probe"]!="PASS":raise ValueError("Missing successful startup probe")
        samples.append({**rows[0],"process_total_ms":elapsed})
    report={"exe_bytes":exe.stat().st_size,"bundle_bytes":sum(p.stat().st_size for p in files),"bundle_files":len(files),
            "archive_bytes":a.zip.stat().st_size,"largest_files":[{"file":str(p.relative_to(folder)),"bytes":p.stat().st_size} for p in sorted(files,key=lambda p:p.stat().st_size,reverse=True)[:20]],
            "samples":samples,"median_process_total_ms":statistics.median(r["process_total_ms"] for r in samples),
            "median_python_first_frame_ms":statistics.median(r["python_first_frame_ms"] for r in samples),
            "scope":"private Windows runner; process total includes startup, first frame and shutdown; filesystem cache not flushed; not a user machine or clean-install certification"}
    a.output.write_text(json.dumps(report,indent=2),encoding="utf-8");print("PORTABLE_METRICS_RESULT",json.dumps(report),flush=True)
if __name__=="__main__":main()
