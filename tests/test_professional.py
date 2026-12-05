"""Loopback fixture checks actual multipart upload and one-credit result protocol."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from PIL import Image
from vectorstudio.professional import XiaomiaoClient,trace_professional


class ProfessionalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/"source.png"
        self.out=self.root/"geometry.svg"
        Image.new("RGB",(100,80),"white").save(self.src)
        self.calls=[]
        self.amount=2
        self.svg=b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80"><rect width="100" height="80" fill="white"/></svg>'
        case=self
        class H(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def send(self,status,data,charged=False):
                self.send_response(status)
                self.send_header("Content-Length",str(len(data)))
                if charged: self.send_header("x-xiaomiao-charged","1")
                self.end_headers()
                self.wfile.write(data)
            def do_GET(self):
                case.calls.append(self.path)
                if self.path=="/api/balance":
                    self.send(200,json.dumps({"ok":True,"available_credits":case.amount,"checked_at":"fixture","query_cost":0,"services":{"images":{"can_submit":True}}}).encode())
                elif self.path.endswith("/result"):
                    self.send(200,case.svg,True)
                elif self.path=="/api/images/img_1":
                    self.send(200,b'{"status":"completed"}')
                else: self.send(404,b'')
            def do_POST(self):
                body=self.rfile.read(int(self.headers["Content-Length"]))
                case.calls.append(self.path)
                if b'name="image"' not in body or self.headers.get("Authorization")!="Bearer test":
                    self.send(400,b'')
                else: self.send(201,b'{"image_id":"img_1"}')
        self.server=ThreadingHTTPServer(("127.0.0.1",0),H)
        Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url=f"http://127.0.0.1:{self.server.server_port}"
    def client(self):
        return XiaomiaoClient("test",consent=True,base_url=self.url,poll_seconds=0)
    def test_actual_http_protocol_and_editability(self):
        before=self.src.read_bytes()
        result=trace_professional(self.src,self.out,self.client())
        self.assertEqual(result["billing"]["charged"],"1")
        self.assertEqual(self.calls,["/api/balance","/api/images","/api/images/img_1","/api/images/img_1/result"])
        self.assertEqual(self.src.read_bytes(),before)
        self.assertEqual(result["audit"]["status"],"PASS")
    def test_insufficient_balance_stops_before_upload(self):
        self.amount=0
        with self.assertRaises(ValueError): trace_professional(self.src,self.out,self.client())
        self.assertEqual(self.calls,["/api/balance"])
        self.assertFalse(self.out.exists())
    def test_invalid_paid_svg_never_published(self):
        self.svg=b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80"><image href="bad"/></svg>'
        with self.assertRaises(RuntimeError): trace_professional(self.src,self.out,self.client())
        self.assertFalse(self.out.exists())
    def test_explicit_consent_and_fixed_origin(self):
        with self.assertRaises(ValueError): XiaomiaoClient("test")
        with self.assertRaises(ValueError): XiaomiaoClient("test",consent=True,base_url="https://other.invalid")
        self.assertFalse(self.calls)
