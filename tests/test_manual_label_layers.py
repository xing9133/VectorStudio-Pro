import hashlib,tempfile,unittest
from pathlib import Path
from PIL import Image,ImageDraw
import numpy as np
from vectorstudio.svg_document import SVGDocument,xml,render,tag
from vectorstudio.graphic_metrics import validate_mask,measure
from vectorstudio.manual_label_layers import plan
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200" viewBox="0 0 300 200"><rect id="background" x="0" y="0" width="300" height="200" fill="#ffffff"/><path id="traced-label" d="M 32 32 L 72 32 L 72 42 L 32 42 Z" fill="#222222"/><rect id="cell" x="180" y="100" width="60" height="50" fill="#88aacc"/><line id="arrow" x1="120" y1="60" x2="160" y2="60" stroke="#333333" stroke-width="2"/></svg>'
def row(key,box,text="FADD"):
    x,y,X,Y=box
    return {"id":key,"box":box,"background":"#ffffff","text":text,"x":x+3,"y":Y-4,"size":12,"fill":"#222222","weight":"normal"}
class TextLayerTests(unittest.TestCase):
    def test_reviewed_mask_and_nontext_metric(self):
        ref=Image.new("RGBA",(300,200),"white");candidate=ref.copy()
        ImageDraw.Draw(candidate).rectangle((30,30,72,46),fill="#222222")
        digest="a"*64;m={"version":1,"source_sha256":digest,"canvas":[300,200],"boxes":[[25,25,80,55]]}
        include=validate_mask(m,digest,ref.size);r=measure(ref,candidate,include)
        self.assertAlmostEqual(r["nontext_rgb_ssim"],1);self.assertEqual(r["nontext_rgb_mae"],0)
        ImageDraw.Draw(candidate).rectangle((180,100,240,150),fill="#88aacc")
        self.assertLess(measure(ref,candidate,include)["nontext_rgb_ssim"],1)
        with self.assertRaises(ValueError):validate_mask(m,"b"*64,ref.size)
        with self.assertRaises(ValueError):validate_mask({**m,"boxes":[[0,0,300,200]]},digest,ref.size)
    def test_actual_native_layer_separation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_bytes(SVG);doc=SVGDocument(p);before=xml(doc.root)
            clean,layered,r=plan(doc,[row("label",[25,25,80,55]),row("unsafe",[130,50,150,72])])
            self.assertEqual(before,xml(doc.root));self.assertEqual(r["live_text_count"],1);self.assertEqual(r["rejected"][0]["id"],"unsafe")
            self.assertTrue(r["strict_outside_exact"])
            self.assertFalse(any(tag(n)=="text" for n in clean.iter()))
            self.assertFalse(any(n.get("id")=="traced-label" for n in clean.iter()))
            self.assertEqual(render(clean).getpixel((40,36)),(255,255,255,255))
            self.assertEqual(render(clean).getpixel((200,120)),doc.preview().getpixel((200,120)))
            f=Path(tmp)/"layered.svg";f.write_bytes(xml(layered));d=SVGDocument(f)
            geometry=xml(d.nodes["vs-graphics-layer"]);label="vs-text-label";orig=xml(d.root)
            d.style(label,text="ATP8A1",font_family="Arial",font_size=12)
            self.assertEqual(d.nodes[label].text,"ATP8A1");self.assertEqual(xml(d.nodes["vs-graphics-layer"]),geometry)
            self.assertTrue(d.undo());self.assertEqual(orig,xml(d.root))
            with self.assertRaises(ValueError):plan(doc,[row("a",[25,25,80,55]),row("b",[30,30,90,60])])
if __name__=="__main__":unittest.main()
