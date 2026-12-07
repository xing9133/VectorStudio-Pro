import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.project_file import save_project,load_project

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160" viewBox="0 0 240 160"><rect id="bg" width="240" height="160" fill="#ffffff"/></svg>'

class ConnectorTests(unittest.TestCase):
    def test_add_edit_reverse_and_project_roundtrip(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/"source.svg";src.write_text(SVG);d=SVGDocument(src)
            before=d.preview()
            key=d.add_connector((20,40),(140,40),kind="arrow",color="#224466",width=4,head=12)
            first=d.preview();self.assertNotEqual(first.tobytes(),before.tobytes())
            self.assertEqual(d.connector_info(key)["kind"],"arrow")
            d.edit_connector(key,kind="inhibition",start=(140,40),end=(20,40),color="#aa1122")
            self.assertEqual(d.connector_info(key)["kind"],"inhibition")
            self.assertEqual(d.connector_info(key)["end"],(20.,40.))
            self.assertNotEqual(d.preview().tobytes(),first.tobytes())
            d.move_many([key],0,30)
            original=Image.new("RGBA",(240,160),"white")
            project=p/"p.vsproj";save_project(project,original,d)
            _,loaded=load_project(project)
            self.assertEqual(loaded.preview().tobytes(),d.preview().tobytes())
            self.assertEqual(loaded.connector_info(key),d.connector_info(key))
            loaded.lock(key)
            with self.assertRaises(ValueError):loaded.edit_connector(key,color="#ffffff")
            d.undo();d.undo();self.assertEqual(d.preview().tobytes(),first.tobytes())
            d.undo();self.assertEqual(d.preview().tobytes(),before.tobytes())
    def test_invalid_and_customized_geometry_refused(self):
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.svg";src.write_text(SVG);d=SVGDocument(src)
            state=xml(d.root)
            with self.assertRaises(ValueError):d.add_connector((20,40),(20,40))
            self.assertEqual(xml(d.root),state)
            key=d.add_connector((20,40),(140,40))
            d.nodes[key].set("d","M 20 40 L 150 40")
            with self.assertRaises(ValueError):d.edit_connector(key,kind="inhibition")

    def test_filled_arrow_roundtrip_and_switch(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG);d=SVGDocument(p)
            k=d.add_connector((20,40),(140,40),kind="filled_arrow",width=4,head=15,color="#224466")
            self.assertEqual(d.nodes[k].get("stroke"),"none")
            self.assertEqual(d.connector_info(k)["width"],4)
            state=xml(d.root);d.edit_connector(k,kind="arrow")
            self.assertEqual(d.nodes[k].get("fill"),"none")
            self.assertEqual(d.nodes[k].get("stroke"),"#224466")
            self.assertTrue(d.undo());self.assertEqual(xml(d.root),state)
