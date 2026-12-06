import io,sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PIL import Image
from vectorstudio.asset_library import Library
from vectorstudio.asset_biocartoon import FIELDS,preview_png
from vectorstudio.asset_query import search_assets
from vectorstudio.asset_synonyms import groups

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
class BilingualAssetTests(unittest.TestCase):
    def test_concepts_and_json_search(self):
        self.assertIn("mitochondrion",groups("线粒体")[0])
        self.assertNotIn("macrophage",groups("小胶质细胞")[0])
        self.assertEqual(len(groups("小胶质细胞 线粒体")),2)
        with tempfile.TemporaryDirectory() as tmp:
            lib=Library(tmp);key,_=lib.add(SVG,"Microglia mitochondrion")
            self.assertEqual(lib.search("小胶质细胞 线粒体")[0]["id"],key)
            self.assertEqual(lib.search("巨噬细胞"),[])
            path=lib.root/"catalogs"/"biocartoon.sqlite";path.parent.mkdir()
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("CREATE TABLE assets ("+",".join(k+" TEXT" for k in FIELDS)+")")
                row=("a","bioart","NIH","Microglia mitochondrion","Cell","organelle","PD","NIH","Artist","https://example.invalid/a","bioart/a.svg","bioart/a.png")
                c.execute("INSERT INTO assets VALUES ("+",".join("?" for _ in FIELDS)+")",row)
            result=search_assets(lib,"小胶质细胞 线粒体")
            self.assertEqual(result["local"][0]["asset_id"],key)
            self.assertTrue(result["local"][0]["editable_vector"])
            self.assertEqual(result["catalog"][0]["catalog_id"],"a")
            self.assertFalse(result["catalog"][0]["editable_vector"])
            buf=io.BytesIO();Image.new("RGBA",(512,256),"red").save(buf,format="PNG")
            with patch("vectorstudio.asset_biocartoon.fetch",return_value=buf.getvalue()) as fetch:
                with self.assertRaises(ValueError):preview_png(path,lib,"a")
                im=preview_png(path,lib,"a",consent=True);self.assertEqual(im.size,(256,128))
                self.assertEqual(preview_png(path,lib,"a",consent=True).size,im.size)
                fetch.assert_called_once()
            self.assertEqual(len(lib.search()),1)
if __name__=="__main__":unittest.main()
