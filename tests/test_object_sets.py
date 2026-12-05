from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.project_file import save_project,load_project

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="outer" x="10" y="10" width="40" height="40" fill="#aa8844"/><rect id="keep" x="75" y="10" width="20" height="20" fill="#008855"/><circle id="inner" cx="30" cy="30" r="10" fill="#eeeecc"/><text id="label" x="5" y="85">ROS</text></svg>'

class ObjectSetTests(unittest.TestCase):
    def test_noncontiguous_set_exact_render_and_transform_roundtrip(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            d=SVGDocument(p);before=d.preview();order=[n.get("id") for n in d.root]
            d.name_object_set(["outer","inner"],"Mitochondrion 1")
            self.assertEqual(d.preview().tobytes(),before.tobytes())
            self.assertEqual([n.get("id") for n in d.root],order)
            keys=d.object_sets()["Mitochondrion 1"]
            d.move_many(keys,0,20)
            self.assertEqual(d.preview().getpixel((30,50))[:3],(238,238,204))
            self.assertEqual(d.preview().getpixel((80,15)),before.getpixel((80,15)))
            d.undo();self.assertEqual(d.preview().tobytes(),before.tobytes())
            d.transform_many(keys,sx=.5,sy=.5,pivot=(30,30))
            self.assertEqual(d.preview().getpixel((15,15))[3],0)
            self.assertEqual(d.preview().getpixel((30,30))[:3],(238,238,204))
            path=Path(tmp)/"out.vsproj";save_project(path,before,d)
            _,reopened=load_project(path)
            self.assertEqual(reopened.object_sets(),{"Mitochondrion 1":["outer","inner"]})
            self.assertEqual(reopened.preview().tobytes(),d.preview().tobytes())
            reopened.lock("inner");state=xml(reopened.root)
            with self.assertRaises(ValueError):reopened.move_many(keys,0,5)
            with self.assertRaises(ValueError):reopened.remove_object_set("Mitochondrion 1")
            self.assertEqual(xml(reopened.root),state)
            reopened.lock("inner",False);reopened.remove_object_set("Mitochondrion 1")
            self.assertFalse(reopened.object_sets())
