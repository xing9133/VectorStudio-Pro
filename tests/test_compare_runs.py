import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from vectorstudio.compare_runs import compare

class ComparisonTests(unittest.TestCase):
    def test_render_and_pending_not_scored(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp);src=p/'ref.png';Image.new('RGB',(64,64),'white').save(src)
            svg=p/'good.svg';svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64"><rect id="bg" width="64" height="64" fill="#ffffff"/></svg>')
            bad=p/'bad.svg';bad.write_text(svg.read_text().replace('width="64" height="64"','width="64000" height="64"',1))
            report=compare(src,[('offline',svg),('wrong canvas',bad)],['Codex'])
            a,b,c=report['rows'];self.assertEqual(a['full_resolution_rgb_ssim'],1)
            self.assertEqual(a['full_resolution_rgb_mae'],0)
            self.assertEqual(a['raster_nodes'],0);self.assertEqual(a['live_text_nodes'],0)
            self.assertEqual(b['status'],'rejected');self.assertNotIn('full_resolution_rgb_ssim',b)
            self.assertEqual(c,{'candidate':'Codex','status':'not_measured'})
            self.assertFalse(report['scientific_correctness_verified'])
            with self.assertRaises(ValueError):compare(src,[('same',svg)],['same'])
