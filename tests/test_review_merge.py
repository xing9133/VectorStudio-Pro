import unittest
from copy import deepcopy
from vectorstudio.review_merge import merge_reviews,SCHEMA

IDENTITY={"source_canvas":{"width":400,"height":200},"source_sha256":"fixture"}
def row(i,text,box,approved=False):
    x,y,X,Y=box
    return {"id":f"ocr-{i:03d}","content":text,"ocr_polygon":[[x,y],[X,y],[X,Y],[x,Y]],"approved":approved}
def doc(rows):return {"review_schema":SCHEMA,**deepcopy(IDENTITY),"text_elements":rows}

class ReviewMergeTests(unittest.TestCase):
    def test_keep_local_geometry_and_approval_and_add_missing(self):
        base=doc([row(1,"NF-KB",(10,20,80,40),True),row(2,"ETV4",(120,20,180,40))])
        ai=doc([row(9,"NF-κB",(11,19,81,41),True),row(10,"ETV4",(120,20,180,40)),
                row(11,"COL7A1",(220,20,290,40),True),row(12,"merged",(0,10,195,50))])
        saved=deepcopy(base);candidate,stats=merge_reviews(base,ai,IDENTITY,"ChatGPT")
        rows=candidate["text_elements"]
        self.assertEqual(base,saved)
        self.assertTrue(rows[0]["approved"])
        self.assertEqual(rows[0]["content"],"NF-KB")
        self.assertEqual(rows[0]["ocr_polygon"],base["text_elements"][0]["ocr_polygon"])
        self.assertEqual(rows[0]["alternatives"],["NF-κB"])
        self.assertEqual(rows[2]["content"],"COL7A1");self.assertFalse(rows[2]["approved"])
        self.assertEqual((stats["matched"],stats["added"],stats["ambiguous"]),(2,1,1))
        self.assertEqual(stats["approved_preserved"],1)
    def test_source_mismatch_and_invalid_box(self):
        with self.assertRaises(ValueError):merge_reviews(None,{**doc([]),"source_sha256":"other"},IDENTITY,"GPT")
        with self.assertRaises(ValueError):merge_reviews(None,doc([row(1,"bad",(-1,0,20,20))]),IDENTITY,"GPT")
    def test_no_base_and_repeated_merge(self):
        d=doc([row(1,"α-SMA",(10,20,80,40),True)])
        first,_=merge_reviews(None,d,IDENTITY,"A")
        second,s=merge_reviews(first,d,IDENTITY,"B")
        self.assertEqual(len(second["text_elements"]),1)
        self.assertFalse(second["text_elements"][0]["approved"])
        self.assertEqual(second["text_elements"][0]["suggestion_sources"],["A","B"])
        self.assertEqual(s["matched"],1)
