import unittest,tempfile
from pathlib import Path
from zipfile import ZipFile
from vectorstudio.asset_library import Library
from vectorstudio.asset_pptx import extract
from vectorstudio.asset_svg import normalize

SLIDE='''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main"><p:cSld><p:spTree><p:pic><p:nvPicPr><p:cNvPr id="1" name="Mito"/></p:nvPicPr><p:blipFill><a:blip r:embed="rIdPng"><a:extLst><a:ext uri="svg"><asvg:svgBlip r:embed="rIdSvg"/></a:ext></a:extLst></a:blip></p:blipFill></p:pic><p:sp><p:nvSpPr><p:cNvPr id="2" name="Node"/></p:nvSpPr><p:spPr><a:xfrm><a:ext cx="952500" cy="476250"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="88AAFF"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr></p:sp><p:pic><p:nvPicPr><p:cNvPr id="3" name="Raster"/></p:nvPicPr></p:pic><p:grpSp/></p:spTree></p:cSld></p:sld>'''
REL='''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdSvg" Target="../media/image1.svg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"/></Relationships>'''
SVG=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 23"><rect x="1" y="1" width="298" height="21" fill="#bb7733"/></svg>'
class PptxAssetTests(unittest.TestCase):
    def test_import_original_svg_and_explicit_native_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);file=p/"source.pptx"
            with ZipFile(file,"w") as z:
                z.writestr("ppt/slides/slide1.xml",SLIDE);z.writestr("ppt/slides/_rels/slide1.xml.rels",REL);z.writestr("ppt/media/image1.svg",SVG)
            before=file.read_bytes();lib=Library(p/"lib")
            stats=extract(file,lib)
            self.assertEqual((stats["scanned"],stats["added"],stats["rejected"]),(4,2,2))
            self.assertEqual((stats["embedded_svg"],stats["native_shapes"]),(1,1))
            self.assertEqual(file.read_bytes(),before)
            self.assertEqual(extract(file,lib)["duplicates"],2)
            for item in lib.search():normalize(lib.get(item["id"]))
    def test_normalize_idempotent_for_wide_asset(self):
        a,_=normalize(SVG);b,_=normalize(a);self.assertEqual(a,b)
