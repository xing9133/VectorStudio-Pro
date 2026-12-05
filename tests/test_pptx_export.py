from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from vectorstudio.pptx_export import (A, P, Unsupported, audit_pptx, export, preflight,
                                      preserve_stroke_layout, preserve_wide_text_layout)


def diagram(content):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200">'
            +content+'</svg>').encode()


RING = '<path d="M20 25H190V150H20Z M40 50V120H160V50Z" fill-rule="nonzero"/>'
LABEL = '<text x="230" y="110">NF-κB → Ca²⁺</text>'
GOOD = diagram(RING + LABEL)


def package(path, native, *, media=False, reverse=False):
    root = ET.Element(P+"sld")
    tree = ET.SubElement(root,P+"spTree")
    ET.SubElement(tree,P+"nvGrpSpPr")
    ET.SubElement(tree,P+"grpSpPr")
    for name,text,contours in native[::-1] if reverse else native:
        node=ET.SubElement(tree,P+"sp")
        ET.SubElement(node,P+"cNvPr",{"name":name})
        if text:
            ET.SubElement(node,A+"t").text=text
        for _ in range(contours):
            ET.SubElement(node,A+"moveTo")
    with ZipFile(path,"w") as z:
        z.writestr("ppt/slides/slide1.xml",ET.tostring(root))
        if media:
            z.writestr("ppt/media/image1.png",b"not permitted")


class StubExport:
    def __init__(self, *, reverse=False, media=False):
        self.reverse,self.media=reverse,media
        self.calls=0

    def prepare(self, source, _work):
        self.calls+=1
        assert source.read_bytes()==GOOD
        closed=lambda: {"points":[{},{}],"closed":True}
        return {"atoms":[{"kind":"path","objectName":"ring","subpaths":[closed(),closed()],
                          "paintParts":[{"filled":True}]},
                         {"kind":"text","objectName":"label",
                          "text":{"contents":"NF-κB → Ca²⁺","opacity":100,"fontSize":25}}]}

    def render(self, _work, dest):
        package(dest,[("ring_PAINT_000",None,2),("label","NF-κB → Ca²⁺",0)],
                reverse=self.reverse,media=self.media)


class TestPPTXExport(unittest.TestCase):
    def test_native_shape_text_contract(self):
        with TemporaryDirectory() as d:
            source,out=Path(d)/"one.svg",Path(d)/"one.pptx"
            source.write_bytes(GOOD)
            facts=export(source,out,StubExport())
            self.assertEqual(facts["editable_text_boxes"],1)
            self.assertEqual(facts["native_objects"],2)
            self.assertEqual(source.read_bytes(),GOOD)
            with self.assertRaises(FileExistsError):
                export(source,out,StubExport())

    def test_reject_complex_without_touching_source_or_backend(self):
        fixtures=[
            (RING.replace("nonzero","evenodd"),"even-odd"),
            ('<defs><linearGradient id="ink"/></defs>'+RING,"linearGradient"),
            (RING.replace("fill-rule", "stroke-dasharray=\"2 2\" fill-rule"),"stroke-dasharray"),
            ('<g opacity=".6">'+RING+RING+'</g>',"group blending"),
            ('<image href="https://example.org/data.png"/>',"image"),
            ('<text x="20 30" y="40">two</text>',"one finite unitless number"),
        ]
        with TemporaryDirectory() as d:
            source,out=Path(d)/"one.svg",Path(d)/"one.pptx"
            runtime=StubExport()
            for svg, reason in fixtures:
                with self.subTest(reason=reason):
                    data=diagram(svg)
                    source.write_bytes(data)
                    with self.assertRaisesRegex(Unsupported,reason):
                        export(source,out,runtime)
                    self.assertEqual(source.read_bytes(),data)
                    self.assertFalse(out.exists())
            self.assertEqual(runtime.calls,0)

    def test_conditional_clip_preserved_for_backend_validation(self):
        full = '<clipPath id="c"><rect x="0" y="0" width="400" height="200"/></clipPath>'
        value=preflight(diagram(full+'<g clip-path="url(#c)">'+RING+'</g>'+LABEL))
        self.assertTrue(value["canvas_clip_requires_backend_check"])
        with self.assertRaisesRegex(Unsupported,"clipped live text"):
            preflight(diagram(full+'<g clip-path="url(#c)">'+LABEL+'</g>'))

    def test_rejects_changed_order_media_and_split_compound(self):
        with TemporaryDirectory() as d:
            source,out=Path(d)/"one.svg",Path(d)/"one.pptx"
            source.write_bytes(GOOD)
            for runner,detail in ((StubExport(reverse=True),"order"),(StubExport(media=True),"media")):
                with self.assertRaisesRegex(ValueError,detail):
                    export(source,out,runner)
                self.assertFalse(out.exists())
            bad=Path(d)/"bad.pptx"
            package(bad,[("ring_PAINT_000",None,1),("label","NF-κB → Ca²⁺",0)])
            with self.assertRaisesRegex(ValueError,"compound"):
                audit_pptx(bad,[("ring_PAINT_000",None,2),("label","NF-κB → Ca²⁺",0)])

    def test_wide_text_expands_and_blocks_edge_clipping(self):
        def make(path,x):
            root=ET.Element(P+"sld")
            shape=ET.SubElement(root,P+"sp")
            nv=ET.SubElement(shape,P+"nvSpPr")
            ET.SubElement(nv,P+"cNvPr",{"name":"cjk"})
            props=ET.SubElement(shape,P+"spPr")
            trans=ET.SubElement(props,A+"xfrm")
            ET.SubElement(trans,A+"off",{"x":str(x),"y":"120000"})
            ET.SubElement(trans,A+"ext",{"cx":"220000","cy":"220000"})
            ET.SubElement(shape,A+"rPr",{"sz":"1000"})
            presentation=ET.Element(P+"presentation")
            ET.SubElement(presentation,P+"sldSz",{"cx":"1000000","cy":"1000000"})
            with ZipFile(path,"w") as z:
                z.writestr("ppt/slides/slide1.xml",ET.tostring(root))
                z.writestr("ppt/presentation.xml",ET.tostring(presentation))
        cache={"atoms":[{"kind":"text","objectName":"cjk",
                          "text":{"contents":"转诊流程","textAnchor":"start"}}]}
        with TemporaryDirectory() as d:
            source, output=Path(d)/"raw.pptx",Path(d)/"adjusted.pptx"
            make(source,100000)
            self.assertEqual(preserve_wide_text_layout(source,output,cache),1)
            with ZipFile(output) as z:
                root=ET.fromstring(z.read("ppt/slides/slide1.xml"))
            self.assertEqual(root.find(f".//{A}off").get("x"),"100000")
            self.assertGreater(int(root.find(f".//{A}ext").get("cx")),220000)
            make(source,800000)
            with self.assertRaisesRegex(Unsupported,"may be clipped"):
                preserve_wide_text_layout(source,Path(d)/"edge.pptx",cache)
            self.assertFalse((Path(d)/"edge.pptx").exists())

    def test_native_round_cap_and_join_survive_bridge(self):
        self.assertEqual(preflight(diagram(
            '<path d="M10 30H120V140" stroke="#a054bc" fill="none" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
        ))["svg_objects"],1)
        with TemporaryDirectory() as d:
            source, output=Path(d)/"raw.pptx",Path(d)/"adjusted.pptx"
            root=ET.Element(P+"sld")
            shape=ET.SubElement(root,P+"sp")
            nv=ET.SubElement(shape,P+"nvSpPr")
            ET.SubElement(nv,P+"cNvPr",{"name":"rounded_PAINT_000"})
            props=ET.SubElement(shape,P+"spPr")
            line=ET.SubElement(props,A+"ln",{"w":"2000"})
            ET.SubElement(line,A+"solidFill")
            with ZipFile(source,"w") as z:
                z.writestr("ppt/slides/slide1.xml",ET.tostring(root))
            cache={"atoms":[{"kind":"path","objectName":"rounded",
                            "paintParts":[{"stroked":True,"strokeCap":"round","strokeJoin":"round"}]}]}
            self.assertEqual(preserve_stroke_layout(source,output,cache),1)
            with ZipFile(output) as z:
                root=ET.fromstring(z.read("ppt/slides/slide1.xml"))
            ln=root.find(f".//{A}ln")
            self.assertEqual(ln.get("w"),"2000")
            self.assertEqual(ln.get("cap"),"rnd")
            self.assertIsNotNone(ln.find(A+"round"))


if __name__=="__main__":
    unittest.main()
