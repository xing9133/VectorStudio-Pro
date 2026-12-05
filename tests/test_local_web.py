import base64,io,json,threading,unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from xml.etree import ElementTree as ET
from PIL import Image,ImageDraw
from vectorstudio.local_web import LocalServer

class LocalWebTests(unittest.TestCase):
    def test_actual_http_roundtrip_and_guards(self):
        with LocalServer() as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            try:
                with urlopen(server.origin+"/",timeout=10) as r:self.assertIn(b"VectorStudio Pro",r.read())
                with urlopen(server.origin+"/app.js",timeout=10) as r:self.assertIn(server.token.encode(),r.read())
                im=Image.new("RGB",(180,120),"white")
                ImageDraw.Draw(im).rectangle((20,20,140,90),fill="#6699bb")
                buf=io.BytesIO();im.save(buf,format="PNG")
                headers={"Content-Type":"application/octet-stream","Origin":server.origin,
                         "X-VS-Token":server.token,"X-VS-Engine":"free-svg",
                         "X-VS-Quality":"style","X-VS-Diagram":"yes"}
                def post(extra):
                    return urlopen(Request(server.origin+"/convert",data=buf.getvalue(),headers={**headers,**extra}),timeout=90)
                for extra,code in [({"Origin":"https://invalid.example"},403),({"X-VS-Token":"bad"},403),({"X-VS-Diagram":"no"},400),({"X-VS-Engine":"cell-precision-64"},400)]:
                    with self.assertRaises(HTTPError) as caught:post(extra)
                    self.assertEqual(caught.exception.code,code)
                with post({}) as r:result=json.load(r)
                self.assertEqual(result["audit"]["raster_node_count"],0)
                self.assertGreater(result["audit"]["vector_element_count"],0)
                self.assertEqual(result["metrics"]["full_resolution_size"],[180,120])
                self.assertGreater(result["metrics"]["full_resolution_rgb_ssim"],.9)
                self.assertEqual(ET.fromstring(base64.b64decode(result["svg"])).tag,"{http://www.w3.org/2000/svg}svg")
                self.assertEqual(Image.open(io.BytesIO(base64.b64decode(result["preview"]))).size,(180,120))
            finally:server.shutdown();worker.join(timeout=10)
