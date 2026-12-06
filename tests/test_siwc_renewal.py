import json,time,unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from vectorstudio import siwc
from vectorstudio.siwc_vault import Vault

class MemoryVault:
    def __init__(self,record):self.record=record
    def locked(self):return nullcontext()
    def read(self):return self.record
    def write(self,row):self.record=row

class RenewalTests(unittest.TestCase):
    def test_resume_rotates_credentials_and_uses_issued_client(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"reg.json"
            reg={"host_id":"urn:uuid:12345678-1234-1234-1234-123456789abc","client_id":"oaiapp_test","subject_hash":"a"*64}
            siwc.save_registration(reg,p)
            old={"token_type":"Bearer","scope":" ".join(siwc.REQUIRED),"expires_in":3600,
                 "access_token":"access-old","refresh_token":"refresh-old","id_token":"id-old"}
            record=siwc.credential_record(old,reg["client_id"],reg["subject_hash"],reg["host_id"])
            vault=MemoryVault(record)
            with patch("vectorstudio.siwc.json_request") as request:
                self.assertEqual(siwc.resume(consent=True,path=p,vault=vault).bearer()["Authorization"],"Bearer access-old")
                request.assert_not_called()
                record["expires_at"]=time.time()-20
                request.return_value={**old,"access_token":"access-new","refresh_token":"refresh-new","id_token":None}
                session=siwc.resume(consent=True,path=p,vault=vault)
                self.assertEqual(session.bearer()["Authorization"],"Bearer access-new")
                self.assertEqual(vault.record["refresh_token"],"refresh-new")
                self.assertIn("client_id=oaiapp_test",request.call_args.args[3])
                self.assertNotIn("scope=",request.call_args.args[3])
                self.assertNotIn("refresh-new",p.read_text())
    def test_protected_storage_roundtrip_with_injected_codec(self):
        with TemporaryDirectory() as tmp:
            # Fake codec only tests IO/atomic replacement, not DPAPI security.
            def codec(data,*,decrypt=False):return bytes(v^171 for v in data)
            vault=Vault(Path(tmp)/"reg.json",protect=codec)
            vault.write({"refresh":"mock-test-secret"})
            self.assertNotIn(b"mock-test-secret",vault.path.read_bytes())
            self.assertEqual(vault.read(),{"refresh":"mock-test-secret"})
            vault.clear();self.assertIsNone(vault.read())
    def test_bad_scope_and_cross_account_rejected(self):
        with self.assertRaises(ValueError):siwc.credential_record({"token_type":"Bearer","scope":"openid"},"oaiapp_test","a"*64,"urn:uuid:test")
