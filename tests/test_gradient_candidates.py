import unittest
from vectorstudio.gradient_rebuild import suggest
from vectorstudio.svg_document import xml
from test_gradient_rebuild import fixture

class GradientCandidateTests(unittest.TestCase):
    def test_region_proposals_are_consecutive_and_read_only(self):
        root=fixture();before=xml(root)
        r=suggest(root,(10,10,230,90))
        self.assertGreater(len(r["candidates"]),0)
        self.assertEqual(r["eligible_local_bands"],10)
        for row in r["candidates"]:
            indices=[int(k[1:]) for k in row["ids"]]
            self.assertEqual(indices,list(range(indices[0],indices[-1]+1)))
        self.assertEqual(xml(root),before)
        root[-2].set("data-vs-locked","1")
        self.assertTrue(all("b8" not in row["ids"] for row in suggest(root,(10,10,230,90))["candidates"]))
        self.assertFalse(suggest(root,(0,0,12,12))["candidates"])
