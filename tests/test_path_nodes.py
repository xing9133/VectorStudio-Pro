from pathlib import Path
import tempfile
import unittest
from vectorstudio.path_nodes import parse_path,serialize,coordinates,update
from vectorstudio.svg_document import SVGDocument,white

class PathNodesTests(unittest.TestCase):
    def test_relative_commands_and_close(self):
        p=parse_path("m10,20 10,0 h10 v10 q5,5 10,0 c1,2 3,4 5,6 z m5,0 l3,4")
        self.assertEqual(p[0],("M",[10,20]))
        self.assertEqual(p[1],("L",[20,20]))
        self.assertEqual(p[2],("L",[30,20]))
        self.assertEqual(p[3],("L",[30,30]))
        self.assertEqual(p[-2],("M",[15,20]))
        self.assertEqual(parse_path(serialize(p)),p)
        with self.assertRaises(ValueError):parse_path("M0 0 A20 20 0 0 1 20 20")
        with self.assertRaises(ValueError):parse_path("M1 2 L")
        with self.assertRaises(ValueError):parse_path("M1 2 Z 3 4")

    def test_move_anchor_and_control_point_in_world_coordinates(self):
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><g transform="translate(10 10) scale(2)"><path id="p" d="M10 10 C15 0 25 0 30 10 L30 30 L10 30 Z" fill="red"/></g></svg>'
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"in.svg";p.write_text(svg)
            doc=SVGDocument(p)
            before=white(doc.preview()).tobytes()
            points=doc.path_points("p")
            self.assertEqual(points[1],(1,0,40,10,"handle"))
            doc.move_path_point("p",1,0,50,20)
            self.assertEqual(doc.path_points("p")[1],(1,0,50,20,"handle"))
            self.assertNotEqual(white(doc.preview()).tobytes(),before)
            doc.undo();self.assertEqual(white(doc.preview()).tobytes(),before)
            doc.redo();self.assertEqual(doc.path_points("p")[1],(1,0,50,20,"handle"))
            self.assertEqual(p.read_text(),svg)
