"""Real loopback HTTP fixture; tests that remote pixels cannot escape text mask."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest

import numpy as np
from PIL import Image, ImageDraw
from vectorstudio.ai_edit import MaskedCleaner, build_mask, png_bytes
from vectorstudio.ai_vision import VisionConfig


class MaskedEditTests(unittest.TestCase):
    def test_loopback_remote_whole_image_change_cannot_escape_reviewed_mask(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source,cleaned,out=root/"source.png",root/"cleaned.png",root/"edited.png"
            original=Image.new("RGBA",(100,80),"white")
            draw=ImageDraw.Draw(original)
            draw.rectangle((10,10,20,15),fill="black")
            draw.line((30,40,80,40),fill="red",width=3)
            original.save(source)
            local=original.copy()
            ImageDraw.Draw(local).rectangle((10,10,20,15),fill="white")
            # A local inpaint spill outside the reviewed region must not be sent as mask.
            ImageDraw.Draw(local).point((50,40),fill="white")
            local.save(cleaned)
            approved=[{"ocr_polygon":[[8,8],[25,8],[25,20],[8,20]]}]
            remote=Image.new("RGBA",original.size,"blue")
            data=json.dumps({"data":[{"b64_json":base64.b64encode(png_bytes(remote)).decode()}]}).encode()
            calls=[]
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args): pass
                def do_POST(self):
                    calls.append((self.path,self.rfile.read(int(self.headers["Content-Length"]))))
                    self.send_response(200)
                    self.send_header("Content-Length",str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
            server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                config=VisionConfig(f"http://127.0.0.1:{server.server_port}/v1","fixture-edit")
                with self.assertRaises(ValueError):
                    MaskedCleaner(config,"fixture")
                self.assertFalse(calls)
                report=MaskedCleaner(config,"fixture",consent=True)(source,cleaned,out,approved)
                self.assertEqual(calls[0][0],"/v1/images/edits")
                self.assertIn(b'name="mask"',calls[0][1])
                self.assertEqual(report["outside_mask_changes"],0)
                self.assertEqual(report["mask_pixels"],66)
                with Image.open(out) as final:
                    self.assertEqual(final.getpixel((15,12)),(0,0,255,255))
                    self.assertEqual(final.getpixel((50,40)),(255,0,0,255))
                    self.assertEqual(final.getpixel((0,0)),(255,255,255,255))
                with Image.open(source) as unchanged:
                    self.assertTrue(np.array_equal(np.asarray(unchanged),np.asarray(original)))
            finally:
                server.shutdown()
                server.server_close()

    def test_empty_and_oversize_mask_rejected(self):
        im=Image.new("RGBA",(40,40),"white")
        polygon=[{"ocr_polygon":[[0,0],[39,0],[39,39],[0,39]]}]
        with self.assertRaises(ValueError):
            build_mask(im,im,polygon)
        with self.assertRaises(ValueError):
            build_mask(im,Image.new("RGBA",im.size,"black"),polygon)
