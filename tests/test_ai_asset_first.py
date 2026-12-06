import sqlite3,tempfile,unittest
from contextlib import closing
from unittest.mock import patch
from vectorstudio.asset_library import Library
from vectorstudio.asset_biocartoon import FIELDS
from vectorstudio.ai_scene import validate
from vectorstudio.ai_asset_first import plan
from vectorstudio.ai_layout import build

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="#88AACC"/></svg>'
SVG2=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><ellipse cx="10" cy="10" rx="8" ry="6" fill="#AACCAA"/></svg>'
def scene():
    return validate({"version":1,"mode":"mechanism","title":"Asset first",
       "nodes":[{"id":"cell","kind":"microglia_pro","label":"Microglia"},
          {"id":"mito","kind":"mitochondrion_pro","label":"Mitochondrion"},
          {"id":"label","kind":"concept","label":"Outcome"},
          {"id":"explicit","kind":"mitochondrion","label":"Custom mitochondrion","params":{"cristae":8}}],
       "edges":[{"id":"e1","source":"cell","target":"mito","relation":"line","evidence":"illustrative"}]})
def catalog(lib):
    path=lib.root/"catalogs"/"biocartoon.sqlite";path.parent.mkdir(exist_ok=True)
    with closing(sqlite3.connect(path)) as c,c:
        c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
        row=("m","bioart","NIH","Mitochondrion","Cell","organelle","PD","NIH","Artist","https://example.invalid/m","bioart/m.svg","")
        c.execute("INSERT INTO assets VALUES ("+",".join("?" for _ in FIELDS)+")",row)
    return path
class AssetFirstTests(unittest.TestCase):
    def test_local_then_catalog_then_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);key,_=lib.add(SVG,"Microglia");catalog(lib)
            old=scene()
            with patch("vectorstudio.ai_asset_first.import_asset") as imp:
                prepared,report=plan(old,lib)
                imp.assert_not_called()
            self.assertEqual(prepared["nodes"][0]["asset_id"],key)
            self.assertEqual(prepared["edges"],old["edges"])
            self.assertEqual([r["decision"] for r in report["records"]],
                ["local_svg","catalog_download_pending","native_required","native_explicit_parameters"])
            self.assertFalse(report["records"][1]["generation_needed"])
            with patch("vectorstudio.asset_biocartoon.cached_svg",return_value=SVG2):
                prepared,report=plan(old,lib,download=True)
            self.assertEqual(prepared["nodes"][1]["kind"],"asset")
            self.assertEqual(report["records"][1]["decision"],"catalog_svg")
            self.assertEqual(prepared["nodes"][3],old["nodes"][3])
            doc,facts=build(prepared,lib)
            self.assertEqual(len(facts["assets"]),2)
            self.assertEqual(old["nodes"][0]["kind"],"microglia_pro")
    def test_missing_catalog_not_a_confirmed_miss(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp)
            prepared,report=plan(scene(),lib)
            self.assertEqual(report["records"][0]["decision"],"catalog_not_available")
            self.assertFalse(report["records"][0]["generation_needed"])
            catalog(lib)
            prepared,report=plan(scene(),lib)
            self.assertEqual(report["records"][0]["decision"],"no_match_in_index")
            self.assertTrue(report["records"][0]["generation_needed"])
if __name__=="__main__":unittest.main()
