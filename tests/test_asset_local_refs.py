import unittest
from xml.etree import ElementTree as ET
from vectorstudio.asset_svg import normalize
from vectorstudio.svg_document import SVGDocument,tag

def svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">'+body+'</svg>').encode()

class LocalReferenceTests(unittest.TestCase):
    def test_gradient_inheritance_and_multiple_insertions(self):
        data=svg('<defs><linearGradient id="base"><stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/></linearGradient><linearGradient id="mid" xlink:href="#base" x2="0" y2="1"/><linearGradient id="end" href="#mid" x1="1"/></defs><rect width="100" height="100" fill="url(#end)"/>')
        normalized,image=normalize(data)
        root=ET.fromstring(normalized)
        end=next(n for n in root.iter() if n.get("id")=="end")
        self.assertEqual(len(end),2)
        self.assertEqual(end.get("x2"),"0")
        self.assertEqual(end.get("x1"),"1")
        self.assertFalse(any(k.endswith("href") for n in root.iter() for k in n.attrib))
        doc=SVGDocument.blank(300,150)
        doc.add_asset(normalized,(0,0,100,100))
        doc.add_asset(normalized,(150,0,250,100))
        a=doc.preview()
        self.assertEqual(a.crop((0,0,100,100)).tobytes(),a.crop((150,0,250,100)).tobytes())
        ids=[n.get("id") for n in doc.root.iter() if n.get("id")]
        self.assertEqual(len(ids),len(set(ids)))
    def test_use_expanded_to_independent_native_shape(self):
        data=svg('<defs><circle id="shape" cx="10" cy="10" r="8"/></defs><use id="one" href="#shape" x="10" y="10" fill="#ff0000"/><use id="two" xlink:href="#shape" x="50" y="50" fill="#0000ff"/>')
        normalized,_=normalize(data)
        root=ET.fromstring(normalized)
        self.assertFalse(any(tag(n)=="use" for n in root.iter()))
        one,two=[next(n for n in root.iter() if n.get("id")==k) for k in ("one","two")]
        self.assertEqual(tag(one[0]),"circle")
        self.assertNotEqual(one[0].get("id"),two[0].get("id"))
        self.assertEqual(two.get("fill"),"#0000ff")
    def test_unsafe_links_rejected(self):
        for body in [
            '<use href="https://example.invalid/a.svg#x"/>',
            '<use href="file:///tmp/a.svg#x"/>',
            '<use href="#missing"/>',
            '<defs><use id="loop" href="#loop"/></defs><use href="#loop"/>',
            '<defs><linearGradient id="a" href="#b"/><linearGradient id="b" href="#a"/></defs><rect width="100" height="100" fill="url(#a)"/>',
            '<defs><g id="g"><rect width="20" height="20"/></g></defs><use href="#g"/>',
            '<defs><circle id="a" r="5"/></defs><use href="#a" xlink:href="#a"/>',
            '<defs><circle id="a" r="5"/></defs><use href="#a" x="10%"/>',
            '<rect width="100" height="100" href="#a"/>',
        ]:
            with self.subTest(body=body),self.assertRaises(ValueError):
                normalize(svg(body))

if __name__=="__main__":unittest.main()
