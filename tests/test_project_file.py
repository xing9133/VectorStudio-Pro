import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
from PIL import Image

from vectorstudio.svg_document import SVGDocument,white
from vectorstudio.project_file import save_project,load_project

FIXTURE='<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80" viewBox="0 0 120 80"><rect id="a" width="20" height="20" x="10" y="10" fill="red"/><rect id="b" width="20" height="20" x="40" y="10" fill="blue"/><text id="t" x="10" y="65">ATP8A1</text></svg>'

class ProjectTests(unittest.TestCase):
    def test_save_reload_editable_objects_exact_pixels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);svg=root/"input.svg";svg.write_text(FIXTURE)
            doc=SVGDocument(svg)
            before=white(doc.preview()).tobytes()
            key=doc.group(["b","a"])
            self.assertEqual(white(doc.preview()).tobytes(),before)
            doc.ungroup(key)
            self.assertEqual(white(doc.preview()).tobytes(),before)
            doc.transform("a",dx=5);doc.style("t",text="NF-κB")
            reference=Image.new("RGBA",(120,80),"white")
            path=root/"test.vsproj"
            save_project(path,reference,doc)
            original,reopened=load_project(path)
            self.assertEqual(original.tobytes(),reference.tobytes())
            self.assertEqual(reopened.nodes["t"].text,"NF-κB")
            self.assertEqual(white(reopened.preview()).tobytes(),white(doc.preview()).tobytes())
            with self.assertRaises(ValueError):save_project(path,reference,doc)
            self.assertEqual(svg.read_text(),FIXTURE)
            with self.assertRaises(ValueError):doc.group(["a","t"])

    def test_corrupt_or_unsafe_archive_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/"bad.vsproj"
            with ZipFile(p,"w") as z:z.writestr("../outside.svg",FIXTURE)
            with self.assertRaises(ValueError):load_project(p)
            self.assertFalse((root.parent/"outside.svg").exists())
            svg=root/"bad.svg";svg.write_text(FIXTURE.replace('width="120"','width="100000000"'))
            with self.assertRaises(ValueError):SVGDocument(svg)
