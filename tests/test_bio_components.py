import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.bio_components import KEY,insert,edit,describe

class BioComponentTests(unittest.TestCase):
    def test_native_bilayer_edit_undo_reopen(self):
        doc=SVGDocument.blank(600,400)
        key=insert(doc,"bilayer",{},(300,200))
        node=doc.nodes[key];self.assertEqual(describe(node)[0],"bilayer")
        before=xml(doc.root);pixels=doc.preview().tobytes();size=len(node)
        edit(doc,key,{"length":320,"curvature":35,"head_color":"#FFAA44"})
        self.assertGreater(len(doc.nodes[key]),size)
        self.assertNotEqual(doc.preview().tobytes(),pixels)
        self.assertTrue(doc.undo());self.assertEqual(xml(doc.root),before)
        self.assertTrue(doc.redo());self.assertEqual(describe(doc.nodes[key])[1]["curvature"],35)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"component.svg";path.write_bytes(xml(doc.root))
            reopened=SVGDocument(path)
            self.assertEqual(describe(reopened.nodes[key])[1]["length"],320)

    def test_receptor_channel_lock_and_manual_child_change(self):
        doc=SVGDocument.blank(600,400)
        rec=insert(doc,"receptor",{},(100,150))
        channel=insert(doc,"channel",{},(400,150))
        self.assertEqual(len(doc.nodes[channel]),2)
        doc.lock(channel)
        with self.assertRaises(ValueError):edit(doc,channel,{"pore":20})
        doc.lock(channel,False)
        edit(doc,channel,{"pore":20})
        child=doc.nodes[rec][0]
        doc.change(lambda:child.set("fill","#123456"))
        before=xml(doc.root)
        with self.assertRaisesRegex(ValueError,"children were edited"):edit(doc,rec,{"width":50})
        self.assertEqual(xml(doc.root),before)
        with self.assertRaises(ValueError):insert(doc,"channel",{"pore":80},(200,200))
        self.assertEqual(xml(doc.root),before)
if __name__=="__main__":unittest.main()
