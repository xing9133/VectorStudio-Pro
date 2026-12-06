import unittest,tempfile
from pathlib import Path
from PIL import Image
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.asset_starter import svg,ITEMS
from vectorstudio.asset_attribution import collect,export_report
from vectorstudio.project_file import save_project,load_project
SOURCES=[{"provenance":"Example author / https://example.invalid/public-icon","license":"CC BY 4.0"}]
OTHER=[{"provenance":"Original project starter","license":"Original project symbol"}]
class AttributionTests(unittest.TestCase):
    def test_portable_source_record_hidden_replacement_and_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);doc=SVGDocument.blank(400,300)
            a=doc.add_asset(svg(ITEMS[0][3]),(30,30,150,110),sources=SOURCES)
            b=doc.add_asset(svg(ITEMS[0][3]),(200,30,320,110),sources=SOURCES)
            self.assertEqual(collect(doc)[0]["instances"],2)
            proposal=doc.preview_asset_replacement(a,svg(ITEMS[1][3]),sources=OTHER)
            doc.apply_asset_replacement(proposal)
            rows=collect(doc);self.assertEqual(len(rows),2)
            self.assertEqual(sum(i["instances"] for i in rows),2)
            self.assertEqual(next(i for i in rows if i["sources"]==SOURCES)["instances"],1)
            save_project(p/"copy.vsproj",Image.new("RGBA",(400,300),"white"),doc)
            _,loaded=load_project(p/"copy.vsproj")
            self.assertEqual(collect(loaded),rows)
            out=export_report(p/"credits.txt",loaded)
            self.assertIn("CC BY 4.0",out.read_text(encoding="utf-8"))
            self.assertIn("https://example.invalid/public-icon",out.read_text(encoding="utf-8"))
            doc.undo();self.assertEqual(collect(doc)[0]["instances"],2)
    def test_unknown_and_bad_source_data(self):
        doc=SVGDocument.blank(200,200)
        original=xml(doc.root)
        with self.assertRaises(ValueError):doc.add_asset(svg(ITEMS[0][3]),(30,30,100,100),sources=[{"provenance":"bad\nline","license":"unknown"}])
        self.assertEqual(xml(doc.root),original)
        doc.add_asset(svg(ITEMS[0][3]),(30,30,100,100))
        self.assertEqual(collect(doc)[0]["unresolved_instances"],1)
