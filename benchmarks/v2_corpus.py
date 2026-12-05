"""Generate 30 original synthetic diagrams; no third-party figure assets."""
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (640, 400)
LABELS = {
    "mechanism": ("Stimulus", "Signal relay", "Cell response"),
    "cell": ("Cell membrane", "Nucleus", "Vesicle"),
    "pathway": ("Signal A", "Kinase B", "Target C"),
    "flowchart": ("Intake", "Check record", "Review"),
    "hospital_zh": ("入院评估", "风险分层", "联合会诊"),
}
PALETTES = (
    ("#c5e1ff", "#cbefdf", "#f5ccdb"), ("#fce4ad", "#d7e2fa", "#baf0ed"),
    ("#e1d5fa", "#def3a9", "#ffdbd2"),
)

def arrow(d, a, b, ink, inhibitory=False):
    x, y = b
    d.line((a, b), fill=ink, width=3)
    if inhibitory:
        d.line((x, y - 8, x, y + 8), fill=ink, width=3)
    else:
        d.polygon([(x, y), (x - 11, y - 5), (x - 11, y + 5)], fill=ink)

def generate(out, latin_font, cjk_font):
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    ink = "#233654"
    for kind, labels0 in LABELS.items():
        font_path = cjk_font if kind == "hospital_zh" else latin_font
        for variant in range(6):
            image = Image.new("RGB", SIZE, "white")
            d = ImageDraw.Draw(image)
            c = PALETTES[variant % len(PALETTES)]
            labels = list(labels0)
            if variant >= 3 and kind != "hospital_zh":
                labels[1] = {"mechanism":"NF-κB", "cell":"Ca²⁺ vesicle", "pathway":"ATP → ADP",
                             "flowchart":"Check #2"}[kind]
            y = 145 + variant * 9
            font = ImageFont.truetype(str(font_path), 24 if variant != 4 else 20)
            if kind == "cell":
                d.ellipse((48,68,590,315), fill=c[0], outline=ink, width=4)
                d.ellipse((170,120,325,259), fill=c[1], outline=ink, width=3)
                for j in range(3 + variant):
                    qx, qy = 375 + 38 * (j % 4), 116 + 44 * (j // 4)
                    d.ellipse((qx,qy,qx+27,qy+27), fill=c[2], outline=ink, width=2)
                    d.ellipse((qx+8,qy+8,qx+19,qy+19), fill=c[0])
                positions = [(136, 278), (248, 190), (462, 237)]
            else:
                if kind == "mechanism":
                    d.ellipse((215,76,427,330), fill="#f2f8fc", outline="#88a3bc", width=3)
                    d.arc((235,92,410,310), 65, 295, fill="#aac5d8", width=2)
                if kind == "hospital_zh":
                    d.rounded_rectangle((23,35,615,72), 8, fill="#dbeafa")
                    d.rounded_rectangle((23,300,615,350), 8, fill="#eef4f9")
                    for k in range(3):
                        d.ellipse((94+210*k,108,124+210*k,138), fill=c[k], outline=ink, width=2)
                if kind == "pathway" or variant == 5:
                    d.line([(324,y+35),(324,275),(525,275),(525,y+36)], fill=ink, width=2)
                positions = [(109,y),(319,y),(529,y)]
                for j,(x,yj) in enumerate(positions):
                    b = (x-72,yj-34,x+72,yj+34)
                    if kind == "flowchart" and j == 1:
                        d.polygon([(x-78,yj),(x,yj-56),(x+78,yj),(x,yj+56)],
                                  fill=c[j], outline=ink, width=2)
                    elif kind == "pathway" and j == 0:
                        d.ellipse(b, fill=c[j], outline=ink, width=3)
                    else:
                        d.rounded_rectangle(b, radius=9+variant, fill=c[j], outline=ink, width=3)
                    if j:
                        arrow(d,(positions[j-1][0]+77,yj),(x-77,yj),ink,
                              inhibitory=kind in {"pathway","mechanism"} and variant % 2 == 1)
            for (x,yy), label in zip(positions, labels):
                d.text((x,yy), label, fill=ink, font=font, anchor="mm")
            name = f"{kind}-{variant+1:02d}.png"
            path = out / name
            image.save(path)
            rows.append({"file":name,"category":kind,"labels":labels,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
    (out / "manifest.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    return rows
