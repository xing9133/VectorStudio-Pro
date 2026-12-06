import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.canvas_pick import hits
FIXTURE='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200"><rect id="background" width="200" height="200" fill="white"/><circle id="a" cx="60" cy="60" r="30" fill="red"/><circle id="b" cx="80" cy="60" r="25" fill="blue"/><g id="group" transform="translate(110 100)"><rect id="child" width="30" height="40" fill="green"/></g><rect id="hidden" x="20" y="20" width="150" height="150" display="none"/><rect id="transparent" width="200" height="200" opacity="0"/></svg>'
class PickTests(unittest.TestCase):
    def test_overlap_group_lock_and_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"test.svg";p.write_text(FIXTURE)
            d=SVGDocument(p);size=d.preview().size;before=xml(d.root)
            self.assertEqual(hits(d,65,60,size),["b","a","background"])
            self.assertEqual(hits(d,115,105,size),["group","background"])
            self.assertEqual(hits(d,34,34,size),["background"])
            self.assertEqual(hits(d,-1,60,size),[])
            self.assertEqual(xml(d.root),before)
            self.assertEqual(len(d.history),0)
            d.lock("b")
            self.assertEqual(hits(d,65,60,size),["a","background"])
            d.lock("child")
            self.assertEqual(hits(d,115,105,size),["background"])
    def test_asset_clipping_and_nonzero_viewbox(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"test.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="10 20 100 100"><defs><clipPath id="c"><rect x="20" y="30" width="10" height="10"/></clipPath></defs><g id="g" clip-path="url(#c)"><rect id="r" x="10" y="20" width="100" height="100" fill="red"/></g></svg>')
            d=SVGDocument(p);size=d.preview().size
            self.assertEqual(hits(d,25,35,size),["g"])
            self.assertEqual(hits(d,50,50,size),[])
if __name__=="__main__":unittest.main()
