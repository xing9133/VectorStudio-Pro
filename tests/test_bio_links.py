import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.bio_components import insert as component,edit
from vectorstudio.bio_links import insert,detach,point,is_link
from vectorstudio.manual_connector import describe

class DynamicBioLinkTests(unittest.TestCase):
    def scene(self):
        doc=SVGDocument.blank(800,600)
        a=component(doc,"receptor",{},(180,200))
        b=component(doc,"protein_complex",{},(550,200))
        link=insert(doc,a,b,gap=4,kind="inhibition")
        return doc,a,b,link

    def test_follow_transform_parameter_and_undo_reopen(self):
        doc,a,b,link=self.scene()
        before=xml(doc.root);old=describe(doc.nodes[link])
        doc.transform(a,dx=25,dy=30)
        now=describe(doc.nodes[link])
        self.assertNotEqual(old["start"],now["start"])
        self.assertNotEqual(old["end"],now["end"]) # gap follows segment direction
        self.assertTrue(doc.undo());self.assertEqual(xml(doc.root),before)
        self.assertTrue(doc.redo());self.assertEqual(describe(doc.nodes[link]),now)
        doc.transform(b,sx=1.25,sy=1.15,angle=17,pivot=(550,200))
        rotated=describe(doc.nodes[link]);self.assertNotEqual(rotated["end"],now["end"])
        edit(doc,a,{"width":70})
        self.assertNotEqual(describe(doc.nodes[link])["start"],rotated["start"])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"linked.svg";doc.export(path)
            reopened=SVGDocument(path)
            self.assertEqual(describe(reopened.nodes[link]),describe(doc.nodes[link]))
            self.assertEqual(reopened.preview().tobytes(),doc.preview().tobytes())
            self.assertTrue(is_link(reopened.nodes[link]))

    def test_lock_delete_copy_detach_guards(self):
        doc,a,b,link=self.scene()
        doc.lock(link)
        before=xml(doc.root)
        with self.assertRaisesRegex(ValueError,"Unlock dynamic"):doc.transform(a,dx=10)
        self.assertEqual(xml(doc.root),before)
        doc.lock(link,False);before=xml(doc.root)
        with self.assertRaises(ValueError):doc.delete_objects([a])
        self.assertEqual(xml(doc.root),before)
        with self.assertRaises(ValueError):doc.transform(link,dx=10)
        self.assertEqual(xml(doc.root),before)
        with self.assertRaises(ValueError):doc.duplicate_objects([link])
        self.assertEqual(xml(doc.root),before)
        with self.assertRaises(ValueError):doc.edit_connector(link,start=(10,10))
        self.assertEqual(xml(doc.root),before)
        detach(doc,link)
        self.assertFalse(is_link(doc.nodes[link]))
        fixed=describe(doc.nodes[link])
        doc.transform(a,dx=20)
        self.assertEqual(describe(doc.nodes[link]),fixed)
        doc.delete_objects([a])
        self.assertNotIn(a,doc.nodes)

    def test_anchor_close_and_manual_geometry_guards(self):
        doc,a,b,link=self.scene()
        before=xml(doc.root)
        with self.assertRaises(ValueError):insert(doc,a,a)
        self.assertEqual(xml(doc.root),before)
        child=doc.nodes[a][0].get("id")
        with self.assertRaisesRegex(ValueError,"children were edited"):doc.style(child,fill="#123456")
        self.assertEqual(xml(doc.root),before)

if __name__=="__main__":unittest.main()
