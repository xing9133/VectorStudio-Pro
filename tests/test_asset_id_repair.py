import unittest
from xml.etree import ElementTree as ET
from vectorstudio.asset_svg import normalize,T
from vectorstudio.svg_document import SVGDocument

def svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80">'+body+'</svg>').encode()

class AssetIdRepairTests(unittest.TestCase):
    def test_duplicate_unreferenced_and_invalid_ids(self):
        raw=svg('<rect id="123" width="30" height="30" fill="red"/><rect id="same" x="35" width="30" height="30" fill="blue"/><rect id="same" x="70" width="30" height="30" fill="green"/>')
        data,im=normalize(raw)
        ids=[n.get("id") for n in ET.fromstring(data).iter() if n.get("id")]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertNotIn("123",ids)
        self.assertEqual(normalize(data)[0],data)
        self.assertEqual(normalize(data)[1].tobytes(),im.tobytes())
        d=SVGDocument.blank(300,240)
        d.add_asset(data,(10,10,110,90))
        d.add_asset(data,(150,10,250,90))
        all_ids=[n.get("id") for n in d.root.iter() if n.get("id")]
        self.assertEqual(len(all_ids),len(set(all_ids)))

    def test_rewrite_numeric_gradient_and_css_fragment(self):
        for attr in ('fill="url(#123)"','style="fill:url(#123)"'):
            raw=svg('<defs><linearGradient id="123"><stop offset="0" stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient></defs><rect width="100" height="80" '+attr+'/>')
            data,im=normalize(raw)
            root=ET.fromstring(data)
            g=root.find(".//"+T("linearGradient"))
            self.assertNotEqual(g.get("id"),"123")
            self.assertEqual(root.find(T("rect")).get("fill"),"url(#"+g.get("id")+")")
            self.assertEqual(normalize(data)[1].tobytes(),im.tobytes())

    def test_ambiguous_duplicate_reference_rejected(self):
        raw=svg('<defs><linearGradient id="g"><stop offset="0" stop-color="red"/></linearGradient><linearGradient id="g"><stop offset="0" stop-color="blue"/></linearGradient></defs><rect width="100" height="80" fill="url(#g)"/>')
        with self.assertRaisesRegex(ValueError,"Ambiguous duplicate"):normalize(raw)
        for ref in ("url(https://example.invalid/123)","url(file:///tmp/private)"):
            with self.assertRaises(ValueError):normalize(svg('<rect id="123" width="100" height="80" fill="'+ref+'"/>'))

if __name__=="__main__":unittest.main()
