"""Curated optional component color families, not journal-mandated palettes."""
from .bio_components import DEFAULTS,validate

PALETTES={
    "muted":{"color":"#83B5AA","outline":"#3F6C66","nucleus_color":"#7A8FAF","highlight_color":"#E0F0EC","head_color":"#8FBFD1","tail_color":"#4C778A","membrane":"#815E47","matrix_color":"#F9E8D4","text_color":"#273648","secondary_color":"#C9A47F","mod_color":"#E7C98B"},
    "cool":{"color":"#A1BEDB","outline":"#496A8B","nucleus_color":"#887EA9","highlight_color":"#E4EFFA","head_color":"#92BEDB","tail_color":"#466A8B","membrane":"#496A8B","matrix_color":"#DFE9F5","text_color":"#233B54","secondary_color":"#B5A4C8","mod_color":"#F1D495"},
    "warm":{"color":"#E4BA91","outline":"#986A4A","nucleus_color":"#947CA8","highlight_color":"#FAEDD8","head_color":"#E0B484","tail_color":"#986A4A","membrane":"#986A4A","matrix_color":"#FDF1DF","text_color":"#41352C","secondary_color":"#A6BFAE","mod_color":"#DCC6E7"},
}
def preset(kind,name):
    if kind not in DEFAULTS or name not in PALETTES:raise ValueError("Unknown palette or component")
    return {k:v for k,v in PALETTES[name].items() if k in DEFAULTS[kind]}

def parameters(kind,name,params=None):
    return validate(kind,{**(params or {}),**preset(kind,name)})
