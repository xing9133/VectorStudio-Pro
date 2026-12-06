import tempfile,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
from vectorstudio.asset_library import Library
from vectorstudio.asset_biocartoon import FIELDS,counts,search,import_asset,import_batch
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><ellipse cx="50" cy="30" rx="40" ry="20" fill="#9988bb"/></svg>'
class CatalogTests(unittest.TestCase):
    def test_catalog_vs_native_counts_and_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);db=p/"assets.sqlite";c=sqlite3.connect(db)
            c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
            for row in [
                ("a","bioart","NIH","Mitochondrion","Cell","organelle","PD","NIH artist","Artist","https://example.invalid/a","bioart/a.svg","bioart/a.png"),
                ("b","servier","Servier","Cell","Cell","cell","CC-BY-4.0","Servier","Servier","https://example.invalid/b",None,"servier/b.png"),
                ("c","reactome","Reactome","Receptor","Membrane","receptor","CC-BY-4.0","Author","Author","https://example.invalid/c","../unsafe.svg","reactome/c.png"),
            ]:c.execute("INSERT INTO assets VALUES ("+",".join("?" for _ in FIELDS)+")",row)
            c.commit();c.close()
            self.assertEqual(counts(db)["records"],3)
            self.assertEqual(counts(db)["svg_candidates"],2)
            self.assertEqual([r["id"] for r in search(db,"organelle",svg_only=True)],["a"])
            lib=Library(p/"library")
            with patch("vectorstudio.asset_biocartoon.fetch",return_value=SVG) as fetch:
                with self.assertRaises(ValueError):import_asset(db,lib,"a")
                with self.assertRaises(ValueError):import_asset(db,lib,"b",consent=True)
                with self.assertRaises(ValueError):import_asset(db,lib,"c",consent=True)
                fetch.assert_not_called()
                key,new=import_asset(db,lib,"a",consent=True)
                self.assertTrue(new);self.assertIn("NIH",lib.sources(key)[0]["provenance"])
                self.assertEqual(lib.sources(key)[0]["license"],"Review required: PD")
                self.assertFalse(import_asset(db,lib,"a",consent=True)[1])
                fetch.assert_called_once()
                report=import_batch(db,lib,["a","a","b","c"],consent=True)
                self.assertEqual((report["scanned"],report["added"],report["duplicates"],report["rejected"]),(3,0,1,2))
                self.assertEqual(report["imported"],[{"catalog_id":"a","local_id":key}])
                fetch.assert_called_once()
                self.assertTrue((lib.root/"catalogs"/"biocartoon-last-batch.json").is_file())
if __name__=="__main__":unittest.main()
