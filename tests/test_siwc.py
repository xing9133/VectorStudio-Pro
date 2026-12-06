import io,json,time,unittest
from urllib.parse import urlsplit,parse_qs
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from vectorstudio import siwc

class SIWCTests(unittest.TestCase):
    def test_persist_host_and_registration_no_token(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"registration.json"
            reg=siwc.load_registration(p);self.assertEqual(reg,siwc.load_registration(p))
            url=siwc.authorize_url(reg,"http://127.0.0.1:1234/auth/callback","state","nonce","v"*43)
            params=parse_qs(urlsplit(url).query)
            self.assertEqual(params["client_id"],["dynamic_agent_client"])
            self.assertEqual(params["agent_name_hint"],["VectorStudio Pro"])
            self.assertEqual(params["code_challenge_method"],["S256"])
            self.assertIn("chatgpt.tokens.use.direct",params["scope"][0])
            returning={**reg,"client_id":"oaiapp_test","subject_hash":"a"*64}
            returning_params=parse_qs(urlsplit(siwc.authorize_url(returning,"http://127.0.0.1:1234/auth/callback","state","nonce","v"*43)).query)
            self.assertNotIn("agent_name_hint",returning_params)
            self.assertEqual(siwc.callback_values("state=state&code=abc&client_id=oaiapp_test","state",""),("oaiapp_test","abc"))
            for q in ["state=wrong&code=a&client_id=oaiapp_test","state=state&error=access_denied","state=state&code=a&client_id=oaiapp_other"]:
                with self.assertRaises(ValueError):siwc.callback_values(q,"state","oaiapp_test")
            self.assertNotIn("access_token",p.read_text())
    def test_completed_stream_required(self):
        def event(typ,**kw):return ("data: "+json.dumps({"type":typ,**kw})+"\n\n").encode()
        delta=event("response.output_text.delta",delta="hello")
        self.assertEqual(siwc.collect_sse(io.BytesIO(delta+event("response.completed"))),"hello")
        for tail in [b"",event("response.failed"),event("response.incomplete")]:
            with self.assertRaises(RuntimeError):siwc.collect_sse(io.BytesIO(delta+tail))
    def test_plan_scope_and_expiry_guard(self):
        for exp,scope in [(time.time()+100,frozenset()),(0,frozenset(siwc.REQUIRED))]:
            with self.assertRaises(ValueError):siwc.Session("oaiapp_test",exp,scope,"secret").bearer()
        with patch("vectorstudio.siwc.webbrowser.open") as browser:
            with self.assertRaises(ValueError):siwc.sign_in()
            browser.assert_not_called()
        session=siwc.Session("oaiapp_test",time.time()+100,frozenset(siwc.REQUIRED),"secret")
        self.assertNotIn("secret",repr(session))
        with patch("vectorstudio.siwc.http.client.HTTPSConnection") as conn:
            with self.assertRaises(ValueError):siwc.recognize("not-a-file",session,"model")
            conn.assert_not_called()
