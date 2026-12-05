import unittest
import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity
from vectorstudio.fusion import full_resolution_metrics

class FullResolutionTests(unittest.TestCase):
    def test_strip_ssim_matches_whole_image(self):
        rng=np.random.default_rng(123)
        a=rng.integers(0,256,(275,101,3),dtype=np.uint8)
        b=a.copy();b[124:132,20:90]=255-b[124:132,20:90]
        r=full_resolution_metrics(Image.fromarray(a),Image.fromarray(b))
        self.assertAlmostEqual(r["full_resolution_rgb_ssim"],structural_similarity(a,b,channel_axis=2,data_range=255),places=12)
        self.assertAlmostEqual(r["full_resolution_rgb_mae"],float(np.abs(a.astype(np.int16)-b.astype(np.int16)).mean()),places=12)
        self.assertEqual(r["full_resolution_size"],[101,275])
    def test_identical_and_mismatched(self):
        a=Image.new("RGBA",(17,21),(127,80,20,130))
        r=full_resolution_metrics(a,a)
        self.assertEqual(r["full_resolution_rgb_ssim"],1)
        self.assertEqual(r["full_resolution_rgb_mae"],0)
        with self.assertRaises(ValueError):full_resolution_metrics(a,Image.new("RGB",(17,20)))
