"""Actual HTTP protocol against a loopback fixture; never calls a paid provider."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
from threading import Thread
import unittest

from PIL import Image
from vectorstudio import ai_vision as ai, ocr


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.src=Path(self.temp.name)/"source.png"
        self.out=Path(self.temp.name)/"review.json"
        Image.new("RGB",(200,100),"white").save(self.src)
        self.calls=[]
        self.payload={"choices":[{"message":{"content":json.dumps(
            {"labels":[{"text":"NF-κB","box":[100,200,400,300]}]},ensure_ascii=False)}}]}
        case=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                case.calls.append((self.path,self.headers.get("Authorization"),body))
                data=json.dumps(case.payload).encode()
                self.send_response(200)
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        self.thread=Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.config=ai.VisionConfig(f"http://127.0.0.1:{self.server.server_port}/v1","fixture-model")

    def test_consent_then_actual_http_and_unapproved_review(self):
        before=self.src.read_bytes()
        with self.assertRaises(ValueError):
            ai.suggest(self.src,self.out,self.config,"fixture")
        self.assertFalse(self.calls)
        result=ai.suggest(self.src,self.out,self.config,"fixture",consent=True)
        self.assertEqual(result["approved"],0)
        path,auth,body=self.calls[0]
        self.assertEqual(path,"/v1/chat/completions")
        self.assertEqual(auth,"Bearer fixture")
        self.assertTrue(body["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,"))
        doc=ocr._json(self.out)
        row=doc["text_elements"][0]
        self.assertEqual(row["content"],"NF-κB")
        self.assertEqual(row["ocr_polygon"],[[20,20],[100,20],[100,50],[20,50]])
        self.assertFalse(row["approved"])
        self.assertEqual(before,self.src.read_bytes())
        self.assertNotIn("Bearer",self.out.read_text(encoding="utf-8"))
        with self.assertRaises(ValueError):
            ai.suggest(self.src,self.out,self.config,"fixture",consent=True)
        self.assertEqual(len(self.calls),1)

    def test_invalid_reply_fails_without_output(self):
        self.payload["choices"][0]["message"]["content"]='{"labels":[{"text":"bad","box":[900,0,200,100]}]}'
        with self.assertRaises(ValueError):
            ai.suggest(self.src,self.out,self.config,"fixture",consent=True)
        self.assertFalse(self.out.exists())

    def test_endpoint_validation(self):
        for url in ["http://example.com/v1","https://user:secret@example.com/v1",
                    "https://example.com/v1?secret=x","https://example.com/v1/chat/completions"]:
            with self.assertRaises(ValueError):
                ai.VisionConfig(url,"test").endpoint("/chat/completions")
