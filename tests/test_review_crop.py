import unittest
from PIL import Image
from vectorstudio.review_crop import label_crop,detail

class ReviewCropTests(unittest.TestCase):
    def test_exact_crop_on_large_canvas_and_same_geometry(self):
        a=Image.new("RGBA",(2048,2048),"white")
        b=Image.new("RGBA",a.size,"black")
        polygon=[[100,150],[180,150],[180,173],[100,173]]
        left,points,box=detail(a,polygon,(600,400))
        right,points2,box2=detail(b,polygon,(600,400))
        self.assertEqual(box,box2);self.assertEqual(points,points2)
        self.assertEqual(left.size,right.size)
        self.assertGreater(left.width,box[2]-box[0])
        self.assertAlmostEqual(points[0][0],(100-box[0])*left.width/(box[2]-box[0]))
        self.assertEqual(left.getpixel((0,0)),(255,255,255,255))
        self.assertEqual(right.getpixel((0,0)),(0,0,0,255))
    def test_edge_and_invalid_geometry(self):
        self.assertEqual(label_crop([[0,0],[20,0],[20,10],[0,10]],(100,100))[:2],(0,0))
        with self.assertRaises(ValueError):label_crop([[-1,0],[20,0],[20,10],[-1,10]],(100,100))
