import unittest,tempfile
from pathlib import Path
from xml.etree import ElementTree as ET
from vectorstudio.asset_svg import normalize,build_group,T
from vectorstudio.svg_document import SVGDocument,render

SVG='''<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" xml:space="preserve" viewBox="0 0 100 80" x="0px" y="0px">
<defs><inkscape:path-effect id="unused"/><linearGradient id="g"><stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#778899"/></linearGradient></defs>
<style type="text/css">/* local only */ rect,.a {fill:#ffffff;stroke:#112233} rect.a {fill:#ff0000} #b{fill:url(#g)} .c{stroke-width:2}</style>
<rect class="a c" id="b" x="5" y="5" width="80" height="40"/>
<path class="a" style="fill:#445566;vector-effect:none" d="M10 50 L90 50 L50 75 Z" inkscape:path-effect="#unused"/>
</svg>'''
class CssImportTests(unittest.TestCase):
    def test_css_cascade_exact_and_reinsert(self):
        data,im=normalize(SVG.encode());root=ET.fromstring(data)
        self.assertEqual(root.find(T("rect")).get("fill"),"url(#g)")
        self.assertEqual(root.find(T("rect")).get("stroke-width"),"2")
        self.assertEqual(root.find(T("path")).get("fill"),"#445566")
        self.assertFalse(list(root.iter(T("style"))))
        self.assertNotIn(b"path-effect",data)
        again,out=normalize(data);self.assertEqual(again,data)
        self.assertEqual(im.tobytes(),out.tobytes())
        with tempfile.TemporaryDirectory() as tmp:
            d=SVGDocument.blank(300,240)
            key=d.add_asset(data,(20,20,120,100))
            self.assertIn(key,d.nodes)
            d.export(Path(tmp)/"out.svg")
    def test_unknown_css_and_external_rejected(self):
        for source in (SVG.replace("rect,.a","g rect"),SVG.replace('class="a c"','class="a c" fill="url(https://invalid.example/a)"'),SVG.replace("#ff0000","url(https://invalid.example/a)"),SVG.replace("fill:#ff0000","filter:blur(1px)"),SVG.replace("/* local only */","@import 'bad';"),SVG.replace("#ff0000","#ff0000!important"),SVG.replace('x="0px"','x="2px"')):
            with self.assertRaises(ValueError):normalize(source.encode())
    def test_inert_metadata_only(self):
        raw=b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" viewBox="0 0 10 10"><defs><inkscape:path-effect id="e"/></defs><path d="M1 1 L9 1 L9 9 Z" inkscape:path-effect="#e"/></svg>'
        data,_=normalize(raw);self.assertNotIn(b"path-effect",data)


class LegacySvgCompatibilityTests(unittest.TestCase):
    def test_standard_dtd_not_resolved_and_metadata(self):
        raw=b"""<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80" data-name="Illustrator label"><path data-name="Shape" d="M10 10 L90 10 L90 70 Z" style="fill:#445566;stroke:#111;stroke-width:4;paint-order:stroke fill;isolation:isolate"/></svg>"""
        data,im=normalize(raw)
        self.assertNotIn(b"DOCTYPE",data);self.assertNotIn(b"data-name",data)
        self.assertEqual(ET.fromstring(data).find(T("path")).get("paint-order"),"stroke fill")
        self.assertEqual(normalize(data)[1].tobytes(),im.tobytes())
        for unsafe in (raw.replace(b"www.w3.org",b"invalid.example"),raw.replace(b'svg11.dtd">',b'svg11.dtd" [<!ENTITY x SYSTEM "file:///secret">]>'),raw.replace(b"paint-order:stroke fill",b"mix-blend-mode:multiply")):
            with self.assertRaises(ValueError):normalize(unsafe)


class AdditionalCompatibilityTests(unittest.TestCase):
    def test_default_editor_hints_and_accessibility(self):
        raw=b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80" role="img" aria-label="Cell"><rect x="10" y="10" width="70" height="50" style="fill:#88aacc;mix-blend-mode:normal;-inkscape-font-specification:Arial;text-align:center;font-variation-settings:normal;white-space:normal"/></svg>'''
        data,im=normalize(raw)
        self.assertNotIn(b"mix-blend-mode",data)
        self.assertNotIn(b"aria-label",data)
        self.assertEqual(normalize(data)[1].tobytes(),im.tobytes())
        with self.assertRaises(ValueError):normalize(raw.replace(b"mix-blend-mode:normal",b"mix-blend-mode:multiply"))
        with self.assertRaises(ValueError):normalize(raw.replace(b"font-variation-settings:normal",b"font-variation-settings:'wght' 800"))

    def test_standard_svg10_dtd_only(self):
        raw=b'''<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.0//EN" "http://www.w3.org/Graphics/SVG/1.0/DTD/svg10.dtd"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'''
        self.assertNotIn(b"DOCTYPE",normalize(raw)[0])
        for bad in (raw.replace(b"www.w3.org",b"example.invalid"),raw.replace(b"SVG 1.0//EN",b"SVG 1.1 Basic//EN"),raw.replace(b'svg10.dtd">',b'svg10.dtd" [<!ENTITY x SYSTEM "file:///secret">]>')):
            with self.assertRaises(ValueError):normalize(bad)

    def test_quoted_local_paints_only(self):
        for attr in ('fill="url(&apos;#g&apos;)"','style="fill:url(&quot;#g&quot;)"'):
            raw=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><defs><linearGradient id="g"><stop offset="0" stop-color="red"/><stop offset="1" stop-color="blue"/></linearGradient></defs><rect width="10" height="10" '+attr+'/></svg>').encode()
            data,im=normalize(raw)
            self.assertEqual(ET.fromstring(data).find(T("rect")).get("fill"),"url(#g)")
            self.assertEqual(normalize(data)[1].tobytes(),im.tobytes())
            with self.assertRaises(ValueError):normalize(raw.replace(b"#g",b"https://example.invalid/g"))
