"""Fresh process source-mode startup comparison; not a frozen EXE benchmark."""
import argparse,json,os,statistics,subprocess,sys
from pathlib import Path
PROBE=r"""
import json,sys,time
start=time.perf_counter()
from vectorstudio.desktop import Desktop
import tkinter as tk
imported=time.perf_counter()
root=tk.Tk();app=Desktop(root);root.update_idletasks();root.update()
ready=time.perf_counter()
result={"import_ms":(imported-start)*1000,"first_frame_ms":(ready-start)*1000,
"skimage_loaded":any(k=="skimage" or k.startswith("skimage.") for k in sys.modules),
"torch_loaded":any(k=="torch" or k.startswith("torch.") for k in sys.modules),
"default_engine":app.engine_choice.get()}
app.close();print(json.dumps(result))
"""
def main():
    p=argparse.ArgumentParser();p.add_argument("--baseline",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    report={}
    for mode,folder in (("before",a.baseline.resolve()),("after",Path.cwd())):
        rows=[]
        for _ in range(5):
            env=dict(os.environ,PYTHONPATH=str(folder))
            result=subprocess.run([sys.executable,"-c",PROBE],cwd=folder,env=env,capture_output=True,text=True,timeout=60,check=True)
            rows.append(json.loads(result.stdout.strip().splitlines()[-1]))
        report[mode]={"samples":rows,"median_import_ms":statistics.median(r["import_ms"] for r in rows),"median_first_frame_ms":statistics.median(r["first_frame_ms"] for r in rows)}
    if any(r["default_engine"]!="cell-precision-64" or r["skimage_loaded"] or r["torch_loaded"] for r in report["after"]["samples"]):raise ValueError("Eager optional import or wrong default")
    a.output.mkdir(parents=True,exist_ok=True);(a.output/"startup.json").write_text(json.dumps(report,indent=2))
    print("STARTUP_PERF_RESULT",json.dumps(report),flush=True)
if __name__=="__main__":main()
