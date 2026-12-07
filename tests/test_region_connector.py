import unittest
from PIL import Image,ImageDraw
from vectorstudio.region_connector import suggest_connector
from vectorstudio.manual_connector import attributes

class RegionConnectorTests(unittest.TestCase):
    def test_horizontal_arrow_fit(self):
        im=Image.new("RGBA",(140,90),"white");d=ImageDraw.Draw(im)
        d.line((20,45,110,45),fill="#224466",width=3)
        d.line((94,36,110,45,94,54),fill="#224466",width=3)
        q=suggest_connector(im,(10,25,125,65))
        self.assertEqual(q["kind"],"arrow")
        self.assertEqual(q["color"],"#224466")
        self.assertLess(q["start"][0],q["end"][0])
        self.assertAlmostEqual(q["start"][1],45.5,delta=2)
        self.assertAlmostEqual(q["width"],3,delta=1)
        self.assertIn("data-vs-connector",attributes(**q))
    def test_vertical_line_and_crowded_rejection(self):
        im=Image.new("RGBA",(100,140),"#eeeeee");d=ImageDraw.Draw(im)
        d.line((50,20,50,120),fill="#222222",width=4)
        q=suggest_connector(im,(35,10,65,130))
        self.assertEqual(q["kind"],"line")
        self.assertAlmostEqual(q["start"][0],50.5,delta=2)
        d.rectangle((37,30,42,46),fill="#222222")
        with self.assertRaises(ValueError):suggest_connector(im,(35,10,65,130))
    def test_blank_and_edge_rejected(self):
        im=Image.new("RGBA",(100,100),"white")
        with self.assertRaises(ValueError):suggest_connector(im,(10,10,90,90))
        ImageDraw.Draw(im).line((10,50,90,50),fill="black",width=3)
        with self.assertRaises(ValueError):suggest_connector(im,(10,10,90,90))

    def test_filled_arrow_fit(self):
        im=Image.new("RGBA",(160,100),"white");d=ImageDraw.Draw(im)
        d.polygon([(20,48),(105,48),(105,37),(135,50),(105,63),(105,52),(20,52)],fill="#224466")
        q=suggest_connector(im,(10,20,150,80))
        self.assertEqual(q["kind"],"filled_arrow")
        self.assertLess(q["start"][0],q["end"][0])
        self.assertEqual(attributes(**q)["fill"],"#224466")
