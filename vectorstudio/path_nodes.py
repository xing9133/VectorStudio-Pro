"""Lossless geometry normalization for explicitly supported SVG path commands.

Smooth and arc commands are intentionally refused rather than approximated.
Only the selected coordinate is changed; all other control points are retained.
"""
import math
import re

NUM=r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
TOKEN=re.compile(NUM+r"|[A-Za-z]")
ARITY={"M":2,"L":2,"H":1,"V":1,"C":6,"Q":4,"Z":0}

def parse_path(data):
    if not isinstance(data,str) or len(data)>8*1024*1024:
        raise ValueError("Invalid path data")
    tokens=[];end=0
    for match in TOKEN.finditer(data):
        if data[end:match.start()].strip(" ,\t\r\n"):
            raise ValueError("Unsupported path syntax")
        tokens.append(match.group());end=match.end()
    if data[end:].strip(" ,\t\r\n") or not tokens:
        raise ValueError("Invalid path syntax")
    result=[];i=0;command=None;x=y=sx=sy=0.
    while i<len(tokens):
        if tokens[i].isalpha():
            command=tokens[i];i+=1
        elif command is None:
            raise ValueError("Missing path command")
        name=command.upper()
        if name not in ARITY:
            raise ValueError("Anchor editing supports M/L/H/V/C/Q/Z only; other paths remain unchanged")
        if not result and name!="M":
            raise ValueError("Path must begin with M")
        if name=="Z":
            result.append(("Z",[]));x,y=sx,sy;command=None
            continue
        count=ARITY[name]
        if i+count>len(tokens) or any(v.isalpha() for v in tokens[i:i+count]):
            raise ValueError("Incomplete path command")
        values=[float(v) for v in tokens[i:i+count]];i+=count
        if not all(math.isfinite(v) and abs(v)<1e9 for v in values):
            raise ValueError("Invalid path coordinate")
        rel=command.islower()
        if name=="H":
            values=[values[0]+(x if rel else 0),y];name="L"
        elif name=="V":
            values=[x,values[0]+(y if rel else 0)];name="L"
        elif rel:
            values=[v+(x if j%2==0 else y) for j,v in enumerate(values)]
        result.append((name,values))
        x,y=values[-2:]
        if name=="M":
            sx,sy=x,y;command="l" if rel else "L"
        if len(result)>100000:
            raise ValueError("Path exceeds anchor editing limit")
    return result

def coordinates(commands):
    for index,(name,values) in enumerate(commands):
        for offset in range(0,len(values),2):
            kind="anchor" if offset==len(values)-2 else "handle"
            yield index,offset,values[offset],values[offset+1],kind

def serialize(commands):
    return " ".join(name+(" ".join(format(v,".15g") for v in vals) if vals else "") for name,vals in commands)

def update(commands,index,offset,x,y):
    if not all(math.isfinite(v) and abs(v)<1e9 for v in (x,y)):
        raise ValueError("Invalid coordinate")
    if not 0<=index<len(commands) or offset%2 or not 0<=offset<len(commands[index][1])-1:
        raise ValueError("Unknown anchor")
    commands[index][1][offset:offset+2]=[x,y]
    return serialize(commands)
