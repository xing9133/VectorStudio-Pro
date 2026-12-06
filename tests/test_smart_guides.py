import unittest,tempfile
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.smart_guides import candidates,snap,zoom_anchor

class SmartGuideTests(unittest.TestCase):
    def test_edge_and_center_alignment(self):
        box=(10.,20.,30.,40.)
        targets=[(50.,60.,80.,90.)]
        dx,dy,gx,gy=snap(box,18,38,targets,3,3)
        self.assertEqual((dx,dy,gx,gy),(20.,40.,50.,60.))
        dx,dy,gx,gy=snap(box,44,53,targets,2,3)
        self.assertEqual((dx,dy,gx,gy),(45.,55.,65.,75.))
        self.assertEqual(snap(box,0,0,targets,2,2),(0,0,None,None))

    def test_native_bounds_and_no_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"guide.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><rect id="a" x="10" y="10" width="20" height="20" fill="red"/><g id="b" transform="translate(50 30)"><rect id="child" width="40" height="20" fill="blue"/></g><rect id="h" width="200" height="120" opacity="0"/></svg>')
            doc=SVGDocument(p);before=xml(doc.root)
            self.assertEqual(candidates(doc,["a"],doc.preview().size),[(50.,30.,90.,50.)])
            self.assertEqual(candidates(doc,["child"],doc.preview().size),[])
            self.assertEqual(xml(doc.root),before)
            self.assertEqual(len(doc.history),0)

    def test_pointer_anchor(self):
        offset=zoom_anchor((50,25),(100,50),(200,100),(100,50),(80,40),(0,0))
        self.assertEqual(offset,(20.,10.))
        self.assertEqual(zoom_anchor((20,10),(200,100),(100,50),(100,50),(80,40),offset),(0.,0.))

if __name__=="__main__":unittest.main()
