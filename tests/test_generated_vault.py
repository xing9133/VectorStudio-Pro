import tempfile,unittest
from pathlib import Path
from unittest.mock import MagicMock
from PIL import Image
from vectorstudio.asset_library import Library
from vectorstudio.generated_vault import Vault,key_for
from vectorstudio.tt_image_provider import submit_cached
from vectorstudio.ai_templates import mechanism
from vectorstudio.ai_scene import validate
from vectorstudio.ai_asset_first import plan
from vectorstudio.asset_biocartoon import FIELDS
import sqlite3
from contextlib import closing

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20"><circle cx="10" cy="10" r="8" fill="#88AACC"/></svg>'
class VaultTests(unittest.TestCase):
    def test_cross_provider_and_qualified_identity(self):
        self.assertEqual(key_for("小胶质细胞"),key_for("microglia"))
        self.assertNotEqual(key_for("activated microglia"),key_for("ramified microglia"))
        self.assertNotEqual(key_for("microglia","cool"),key_for("microglia","warm"))
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);v=Vault(lib)
            a=v.reserve("小胶质细胞","prompt","chatgpt_web")
            b=Vault(lib).reserve("microglia","new prompt","tt_image_2")
            self.assertTrue(a["created"]);self.assertFalse(b["created"]);self.assertEqual(a["id"],b["id"])
    def test_raw_dedup_review_and_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);lib=Library(root/"library");v=Vault(lib)
            a=v.reserve("Example cell","prompt");b=v.reserve("Other cell","prompt")
            png=root/"original.png";Image.new("RGB",(40,30),"white").save(png)
            candidate=v.add_file(a["id"],png)
            self.assertEqual(v.add_file(a["id"],png)["id"],candidate["id"])
            other=v.add_file(b["id"],png);self.assertEqual(candidate["hash"],other["hash"])
            self.assertEqual(len(list((v.root/"raw").iterdir())),1)
            with self.assertRaises(ValueError):v.review(candidate["id"],"approve",confirmed=True)
            svg=root/"reconstructed.svg";svg.write_bytes(SVG)
            v.attach_vector(candidate["id"],svg)
            with self.assertRaises(ValueError):v.review(candidate["id"],"approve")
            result=v.review(candidate["id"],"approve",confirmed=True)
            self.assertFalse(result["publication_ready"]);self.assertTrue(lib.get(result["asset_id"]))
            self.assertEqual(Vault(lib).lookup("Example cell")[0]["state"],"approved")
            self.assertEqual(Vault(lib).get_blob(candidate["hash"]).read_bytes(),png.read_bytes())
            v.review(other["id"],"revise")
            self.assertFalse(v.reserve("Other cell","again")["created"])
            self.assertTrue(v.reserve("Other cell","again",retry=True)["created"])
            self.assertFalse(v.reserve("Example cell","again",retry=True)["created"])
    def test_tt_one_request_and_uncertain_prevents_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            v=Vault(Library(tmp));client=MagicMock()
            client.submit.return_value="task-123"
            a=submit_cached(client,v,"New cell","brief",consent=True)
            b=submit_cached(client,v,"New cell","brief",consent=True)
            self.assertTrue(a["request_sent"]);self.assertFalse(b["request_sent"])
            self.assertEqual(b["state"],"submitted")
            client.submit.assert_called_once()
            client.submit.side_effect=TimeoutError("test timeout")
            with self.assertRaises(TimeoutError):submit_cached(client,v,"Another cell","brief",consent=True)
            b=submit_cached(client,v,"Another cell","brief",consent=True,retry=True)
            self.assertEqual(b["state"],"uncertain");self.assertFalse(b["request_sent"])
            self.assertEqual(client.submit.call_count,2)
    def test_pending_cache_blocks_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);p=lib.root/"catalogs"/"biocartoon.sqlite";p.parent.mkdir()
            with closing(sqlite3.connect(p)) as c,c:c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
            scene=validate({"version":1,"mode":"mechanism","title":"Cache test","nodes":[{"id":"cell","kind":"asset","label":"Unique item","asset_query":"unique item"}],"edges":[]})
            _,report=plan(scene,lib);self.assertTrue(report["records"][0]["generation_needed"])
            Vault(lib).reserve("unique item","prompt")
            _,report=plan(scene,lib);self.assertEqual(report["records"][0]["decision"],"cached_generation_review")
            self.assertFalse(report["records"][0]["generation_needed"])
if __name__=="__main__":unittest.main()
