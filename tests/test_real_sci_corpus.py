import tempfile,unittest
from pathlib import Path
from PIL import Image
from benchmarks.real_sci_corpus import measure
from vectorstudio.svg_document import SVGDocument

class CorpusMetricsTests(unittest.TestCase):
    def test_full_resolution_metric_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);svg=p/"sample.svg"
            svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect id="bg" width="100" height="100" fill="#ffffff"/><circle id="object" cx="50" cy="50" r="20" fill="#008855"/></svg>')
            ref=SVGDocument(svg).preview()
            r=measure(ref,svg,p,"sample")
            self.assertTrue(r["visual_gate"])
            self.assertAlmostEqual(r["metrics"]["full_resolution_rgb_ssim"],1.)
            self.assertEqual(r["raster_nodes"],0)
            self.assertTrue((p/"sample-heat.png").is_file())
            r=measure(Image.new("RGBA",(100,100),"black"),svg,p,"different")
            self.assertFalse(r["visual_gate"])
