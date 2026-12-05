"""Non-secret AI profiles; active capability probes use only synthetic artwork."""
from __future__ import annotations
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile

from PIL import Image, ImageDraw, ImageFont
from .ai_vision import VisionConfig, DEFAULT_URL, suggest
from .ai_edit import request_edit
from . import ocr

FIELDS={"base_url","model"}
MODES=("vision","edit")


def config_path():
    root=Path(os.environ.get("APPDATA",str(Path.home()/".config"))) if os.name=="nt" else Path(os.environ.get("XDG_CONFIG_HOME",str(Path.home()/".config")))
    return root/"VectorStudioPro"/"ai-profiles.json"


@dataclass(frozen=True)
class Profile:
    base_url:str=DEFAULT_URL
    model:str=""

    def validate(self,mode):
        config=VisionConfig(self.base_url,self.model,120 if mode=="vision" else 240)
        config.endpoint("/chat/completions" if mode=="vision" else "/images/edits")
        return config


def load_profiles(path=None):
    path=Path(path or config_path())
    if not path.exists():
        return {m:Profile() for m in MODES}
    with path.open("rb") as inp:
        data=inp.read(16385)
    if len(data)>16384:
        raise ValueError("AI settings exceed size limit")
    obj=json.loads(data.decode("utf-8"))
    if not isinstance(obj,dict) or set(obj)!={"version",*MODES} or obj["version"]!=1:
        raise ValueError("Unsupported AI profile file")
    result={}
    for mode in MODES:
        row=obj[mode]
        if not isinstance(row,dict) or set(row)!=FIELDS or not all(isinstance(x,str) for x in row.values()):
            raise ValueError("Invalid AI profile; secret fields are never supported")
        profile=Profile(**row)
        if profile.model:
            profile.validate(mode)
        elif profile.base_url!=DEFAULT_URL:
            raise ValueError("An empty model requires the default URL")
        result[mode]=profile
    return result


def save_profiles(profiles,path=None):
    if set(profiles)!=set(MODES):
        raise ValueError("Expected vision and image-edit profiles")
    obj={"version":1}
    for mode,p in profiles.items():
        if not isinstance(p,Profile):
            raise ValueError("Invalid profile")
        if p.model:
            p.validate(mode)
        elif p.base_url!=DEFAULT_URL:
            raise ValueError("An empty model requires the default URL")
        obj[mode]={"base_url":p.base_url,"model":p.model}
    path=Path(path or config_path())
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent,prefix=".vs-settings-") as folder:
        tmp=Path(folder)/"profiles.json"
        tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        os.chmod(tmp,0o600)
        os.replace(tmp,path)
    return path


def probe(profile,mode,key,*,consent=False):
    """No private image or account files: only a newly generated test diagram."""
    if not consent:
        raise ValueError("Explicit authorization for a potentially billable test is required")
    if mode not in MODES:
        raise ValueError("Unknown capability")
    config=profile.validate(mode)
    size=(1024,1024)
    image=Image.new("RGBA",size,"white")
    draw=ImageDraw.Draw(image)
    draw.rectangle((100,350,900,750),outline="#3377aa",width=10)
    font=ImageFont.load_default(size=100)
    draw.text((150,120),"TEST 123",font=font,fill="black")
    if mode=="vision":
        with tempfile.TemporaryDirectory(prefix="vs-probe-") as folder:
            src,out=Path(folder)/"synthetic.png",Path(folder)/"review.json"
            image.save(src)
            suggest(src,out,config,key,consent=True)
            labels=ocr._json(out)["text_elements"]
        matching=any("TEST123" in "".join(row["content"].upper().split()) for row in labels)
        return {"mode":mode,"response_valid":True,"expected_label_found":matching,
                "scientific_fidelity_verified":False}
    mask=Image.new("L",size)
    ImageDraw.Draw(mask).rectangle((130,100,850,250),fill=255)
    result=request_edit(config,key,image,mask)
    return {"mode":mode,"response_valid":True,"same_canvas":result.size==size,
            "scientific_fidelity_verified":False}


def provider_presets(mode):
    """Public endpoint defaults, never assume a model supports image editing."""
    if mode not in MODES:raise ValueError("Unknown capability")
    rows={"OpenAI API":Profile(DEFAULT_URL,""),
          "OpenAI compatible / 自定义":Profile(DEFAULT_URL,""),
          "本机 OpenAI 兼容服务":Profile("http://127.0.0.1:11434/v1","")}
    if mode=="vision":rows["DeepSeek API"]=Profile("https://api.deepseek.com","deepseek-flash")
    return rows
