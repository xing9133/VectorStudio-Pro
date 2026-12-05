"""Manual browser handoff, no browser automation, cookies, or network calls."""
import json
import secrets
from pathlib import Path
from .ai_vision import PROMPT,parse_labels,MAX_REPLY
from .engine import read_diagram
from . import ocr

def create_task(source):
    identity=ocr._identity(source)
    image=read_diagram(source)
    if image.size!=(identity["source_canvas"]["width"],identity["source_canvas"]["height"]):
        raise ValueError("Normalize oriented source first")
    if ocr._identity(source)!=identity:raise ValueError("Source changed")
    return {"task_id":secrets.token_hex(12),"identity":identity,"size":image.size}

def prompt(task):
    return PROMPT.replace('{"labels":[', '{"task_id":"'+task["task_id"]+'","labels":[') + (
        "\nEcho the exact task_id in the JSON. Original image dimensions: "
        +str(task["size"][0])+" x "+str(task["size"][1])+
        ". Return only the object, with all positions normalized to 0..1000. Do not generate a new image.")

def import_reply(source,task,text):
    if not isinstance(text,str) or len(text.encode("utf-8"))>MAX_REPLY:raise ValueError("Reply exceeds size limit")
    if ocr._identity(source)!=task["identity"]:raise ValueError("Original image changed; create a fresh browser task")
    reply=json.loads(text.strip())
    if not isinstance(reply,dict) or set(reply)!={"task_id","labels"} or reply["task_id"]!=task["task_id"]:
        raise ValueError("Reply does not match current task ID")
    labels=parse_labels({"labels":reply["labels"]},*task["size"])
    document={"schema_version":"1.0",**task["identity"],"review_schema":ocr.SCHEMA,
              "text_elements":[],"origin":"manual-browser-suggestions","skipped_detections":[]}
    for text,box in labels:
        row=ocr.add_manual_label(document,text,box)
        row["origin"]="manual-browser"
    if ocr._identity(source)!=task["identity"]:raise ValueError("Original changed during import")
    return document
