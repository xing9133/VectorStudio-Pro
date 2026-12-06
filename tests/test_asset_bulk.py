import tempfile,sqlite3,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from vectorstudio.asset_library import Library
from vectorstudio.asset_biocartoon import FIELDS
from vectorstudio.asset_bulk import run,inventory
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="red"/></svg>'
class BulkTests(unittest.TestCase):
    def test_checkpoint_resume_and_cross_source_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);p=lib.root/"catalogs"/"biocartoon.sqlite";p.parent.mkdir()
            with closing(sqlite3.connect(p)) as c, c:
                c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
                for key,source in (("a","bioart"),("b","bioart"),("c","reactome")):
                    row=(key,source,source,"Cell","Cells","cell","PD","Credit","Artist","https://example.invalid/"+key,source+"/"+key+".svg",source+"/"+key+".png")
                    c.execute("INSERT INTO assets VALUES ("+",".join("?" for _ in FIELDS)+")",row)
            def importer(path,library,key,*,consent=False):
                if key=="b":raise ValueError("temporary failure")
                return library.add(SVG,"Cell",provenance=key)
            with patch("vectorstudio.asset_bulk.catalog.import_asset",side_effect=importer) as mock:
                a=run(p,lib,"bioart",limit=1,consent=True,pause=0)
                self.assertEqual((a["attempted"],a["added"],a["remaining"]),(1,1,1))
                b=run(p,lib,"bioart",limit=1,consent=True,pause=0)
                self.assertEqual((b["skipped"],b["rejected"],b["remaining"]),(1,1,0))
                c=run(p,lib,"bioart",limit=1,consent=True,pause=0)
                self.assertEqual((c["attempted"],c["skipped"]),(0,2))
                d=run(p,lib,"reactome",limit=1,consent=True,pause=0)
                self.assertEqual(d["duplicates"],1)
                self.assertEqual(inventory(lib)["unique_vectors"],1)
                self.assertEqual(inventory(lib)["source_records"],2)
                self.assertEqual(mock.call_count,3)
            with patch("vectorstudio.asset_bulk.catalog.import_asset",return_value=lib.add(SVG,"Cell",provenance="b")):
                e=run(p,lib,"bioart",limit=1,consent=True,retry_failed=True,pause=0)
                self.assertEqual(e["duplicates"],1)
                self.assertEqual(e["checkpoint_totals"],{"added":1,"duplicates":1})
            with self.assertRaises(ValueError):run(p,lib,"bioart",pause=0)
if __name__=="__main__":unittest.main()
