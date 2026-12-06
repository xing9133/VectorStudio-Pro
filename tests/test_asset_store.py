import tempfile,unittest
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch
from vectorstudio.asset_library import Library
from vectorstudio.asset_store import ROOT,PIN,import_archive,download

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 60"><ellipse cx="50" cy="30" rx="40" ry="20" fill="#9988bb"/></svg>'
class AssetPackTests(unittest.TestCase):
    def test_pinned_archive_license_filter_provenance_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);z=p/"bioicons.zip";lib=Library(p/"library")
            with ZipFile(z,"w") as f:
                f.writestr(ROOT+"cc-0/LICENSE","synthetic fixture")
                f.writestr(ROOT+"cc-by-3.0/LICENSE","synthetic fixture")
                f.writestr(ROOT+"cc-0/Intracellular_components/Author_A/mitochondria.svg",SVG)
                f.writestr(ROOT+"cc-by-3.0/Intracellular_components/Author_B/mitochondria.svg",SVG)
                f.writestr(ROOT+"cc-0/Animals/Author_A/mouse.svg",SVG)
                f.writestr(ROOT+"cc-by-sa-4.0/Cell_types/Author_C/cell.svg",SVG)
                f.writestr(ROOT+"cc-0/Cell_types/Author_A/unsafe.svg",SVG.replace(b"<ellipse",b"<image/><ellipse"))
            r=import_archive(z,lib)
            self.assertEqual((r["scanned"],r["added"],r["duplicates"],r["rejected"]),(3,1,1,1))
            self.assertEqual((r["excluded_license"],r["excluded_category"]),(1,1))
            key=lib.search("线粒体")[0]["id"];sources=lib.sources(key)
            self.assertEqual(len(sources),2);self.assertTrue(all(PIN in x["provenance"] for x in sources))
            self.assertTrue((lib.root/"licenses"/PIN/"cc-by-3.0.txt").is_file())
            self.assertEqual(import_archive(z,lib)["duplicates"],2)
            full=import_archive(z,lib,core=False,include_unreviewed=True)
            self.assertEqual((full["scanned"],full["duplicates"],full["rejected"],full["review_required_accepted"]),(5,4,1,1))
            self.assertTrue(any(r["license"].startswith("Review required: cc-by-sa-4.0") for r in lib.sources(key)))
            with patch("vectorstudio.asset_store.urlopen") as req:
                with self.assertRaises(ValueError):download(lib)
                req.assert_not_called()
