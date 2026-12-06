import json,tempfile,unittest
from pathlib import Path
from zipfile import ZipFile
from vectorstudio.asset_library import Library
from vectorstudio.asset_manifest_pack import import_manifest_pack

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><ellipse cx="50" cy="30" rx="40" ry="20" fill="#9988bb"/></svg>'
def row(path,author="Artist",license="CC-BY-4.0"):
    return {"path":path,"name":"Mitochondrion","category":"Cell organelles","tags":["线粒体","mitochondria"],"author":author,"source":"https://example.invalid/art/"+author,"license":license}
def pack(path,rows,files,slug="test-pack"):
    with ZipFile(path,"w") as z:
        z.writestr("manifest.json",json.dumps({"schema":1,"pack":slug,"version":"v1","assets":rows}))
        for name,data in files.items():z.writestr(name,data)

class ManifestPackTests(unittest.TestCase):
    def test_multi_source_dedup_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"library");a=p/"a.zip";b=p/"b.zip"
            pack(a,[row("one.svg")],{"one.svg":SVG},"first")
            pack(b,[row("two.svg","Other","CC0-1.0"),row("unsafe.svg")],{"two.svg":SVG,"unsafe.svg":SVG.replace(b"<ellipse",b"<image/><ellipse")},"second")
            with self.assertRaises(ValueError):import_manifest_pack(a,lib)
            self.assertEqual(lib.search(),[])
            x=import_manifest_pack(a,lib,reviewed=True)
            y=import_manifest_pack(b,lib,reviewed=True)
            self.assertEqual((x["added"],y["duplicates"],y["rejected"]),(1,1,1))
            result=lib.search("线粒体")
            self.assertEqual(len(result),1)
            self.assertEqual(len(lib.sources(result[0]["id"])),2)
            self.assertEqual(len(list((lib.root/"packs").glob("*.json"))),2)
            self.assertTrue(lib.thumbnail(result[0]["id"]).is_file())
    def test_invalid_metadata_before_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"library")
            bad=[row("../escape.svg"),row("x.svg",license="Unknown"),dict(row("x.svg"),source="file:///tmp/private"),row("missing.svg")]
            for idx,r in enumerate(bad):
                z=p/f"bad{idx}.zip";pack(z,[row("ok.svg"),r],{"ok.svg":SVG,"x.svg":SVG})
                with self.subTest(idx=idx):
                    with self.assertRaises((ValueError,KeyError)):import_manifest_pack(z,lib,reviewed=True)
                    self.assertEqual(lib.search(),[])
    def test_duplicate_manifest_paths_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);lib=Library(p/"library");z=p/"a.zip"
            pack(z,[row("x.svg"),row("x.svg")],{"x.svg":SVG})
            with self.assertRaises(ValueError):import_manifest_pack(z,lib,reviewed=True)
            self.assertEqual(lib.search(),[])
if __name__=="__main__":unittest.main()
