import unittest,tempfile,os
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from vectorstudio.ppt_native import A,P,T,group_svg
from vectorstudio.asset_svg import normalize
from vectorstudio.asset_pptx import extract
from vectorstudio.asset_legacy_ppt import import_deck
from vectorstudio.asset_library import Library
from vectorstudio.svg_document import SVGDocument

NS='xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
GROUP='''<p:grpSp><p:nvGrpSpPr><p:cNvPr id="1" name="Nested scientific shape"/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="95250" y="190500"/><a:ext cx="952500" cy="476250"/><a:chOff x="0" y="0"/><a:chExt cx="952500" cy="476250"/></a:xfrm></p:grpSpPr><p:grpSp><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="952500" cy="476250"/><a:chOff x="0" y="0"/><a:chExt cx="952500" cy="476250"/></a:xfrm></p:grpSpPr><p:sp><p:spPr><a:xfrm flipH="1"><a:off x="0" y="0"/><a:ext cx="952500" cy="476250"/></a:xfrm><a:custGeom><a:pathLst><a:path w="100" h="50"><a:moveTo><a:pt x="5" y="25"/></a:moveTo><a:cubicBezTo><a:pt x="5" y="2"/><a:pt x="95" y="2"/><a:pt x="95" y="25"/></a:cubicBezTo><a:lnTo><a:pt x="95" y="45"/></a:lnTo><a:lnTo><a:pt x="5" y="45"/></a:lnTo><a:close/></a:path></a:pathLst></a:custGeom><a:solidFill><a:srgbClr val="6699BB"/></a:solidFill><a:ln w="9525" cap="rnd"><a:solidFill><a:srgbClr val="334455"/></a:solidFill><a:round/></a:ln></p:spPr></p:sp></p:grpSp></p:grpSp>'''
class NativeGroupTests(unittest.TestCase):
    def test_group_native_path_and_insert(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);deck=p/"test.pptx"
            with ZipFile(deck,"w") as z:z.writestr("ppt/slides/slide1.xml",f"<p:sld {NS}><p:cSld><p:spTree>{GROUP}</p:spTree></p:cSld></p:sld>")
            lib=Library(p/"assets");before=deck.read_bytes();report=extract(deck,lib)
            self.assertEqual(report["native_groups"],1,report)
            self.assertEqual(report["added"],1)
            self.assertEqual(deck.read_bytes(),before)
            data=lib.get(lib.search()[0]["id"]);root=ET.fromstring(data)
            self.assertEqual(len(list(root.iter(T("path")))),1)
            self.assertIn("C ",next(root.iter(T("path"))).get("d"))
            self.assertTrue(any("scale(-1 1)" in x.get("transform","") for x in root.iter(T("g"))))
            d=SVGDocument.blank(400,300);key=d.add_asset(data,(30,20,230,120))
            self.assertIn(key,d.nodes)
            d.export(p/"out.svg")
    def test_unsupported_child_rejects_whole_group(self):
        group=ET.fromstring(GROUP.replace("<p:grpSp>",f"<p:grpSp {NS}>",1))
        ET.SubElement(group,P+"pic")
        with self.assertRaises(ValueError):group_svg(group)
    def test_legacy_requires_trusted_and_binary_signature(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"fake.ppt";p.write_bytes(b"not a ppt")
            with patch("vectorstudio.asset_legacy_ppt.find_soffice") as soffice:
                with self.assertRaises(ValueError):import_deck(p,None)
                with self.assertRaises(ValueError):import_deck(p,None,trusted=True)
                soffice.assert_not_called()
