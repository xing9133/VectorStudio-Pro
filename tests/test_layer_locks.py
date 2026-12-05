from pathlib import Path
import tempfile
import unittest
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml,white
from vectorstudio.project_file import save_project,load_project

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><g id="g"><path id="a" d="M10 10 L30 10 L30 30 Z" fill="red"/><rect id="b" x="40" y="10" width="20" height="20" fill="blue"/></g><text id="t" x="10" y="75">NF-κB</text></svg>'

class LocksTests(unittest.TestCase):
    def test_lock_protects_children_ancestor_and_order_and_survives_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG,encoding="utf-8")
            doc=SVGDocument(p);before=white(doc.preview()).tobytes()
            doc.lock("a")
            self.assertEqual(white(doc.preview()).tobytes(),before)
            state=xml(doc.root)
            for fn in (lambda:doc.transform("a",dx=5),lambda:doc.style("a",fill="#000000"),
                       lambda:doc.visibility("g",True),lambda:doc.reorder("b",-1),
                       lambda:doc.group(["a","b"]),lambda:doc.ungroup("g"),
                       lambda:doc.move_path_point("a",0,0,20,20)):
                with self.assertRaises(ValueError):fn()
                self.assertEqual(xml(doc.root),state)
            doc.lock("g")
            with self.assertRaises(ValueError):doc.lock("a",False)
            doc.lock("g",False);doc.lock("a",False)
            doc.transform("a",dx=3)
            doc.style("t",font_family="Arial",font_size=14)
            doc.lock("g")
            path=Path(tmp)/"test.vsproj"
            save_project(path,Image.new("RGBA",(160,100),"white"),doc)
            _,restored=load_project(path)
            self.assertTrue(restored.is_locked("a"))
            self.assertEqual(restored.nodes["t"].get("font-family"),"Arial")
            restored.lock("g",False);self.assertFalse(restored.is_locked("a"))

    def test_lock_undo_redo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG,encoding="utf-8")
            doc=SVGDocument(p);doc.lock("g")
            self.assertTrue(doc.is_locked("a"));doc.undo()
            self.assertFalse(doc.is_locked("a"));doc.redo()
            self.assertTrue(doc.is_locked("a"))
