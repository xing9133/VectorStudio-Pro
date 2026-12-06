import json,os,unittest
from unittest.mock import MagicMock,patch
from vectorstudio.tt_image_provider import Client,check_size,raster_prompt

class TTProviderTests(unittest.TestCase):
    def test_requires_verified_base_and_consent(self):
        for base in ("https://mz.lk666.ai/apidoc","http://example.invalid/api","https://example.invalid/api?key=abc"):
            with self.assertRaises(ValueError):Client(base)
        client=Client("https://example.invalid/api")
        with patch.object(client,"_request") as request:
            with self.assertRaises(ValueError):client.submit("Cell")
            request.assert_not_called()
        with self.assertRaises(ValueError):check_size("16:9")
        self.assertIn("pure white",raster_prompt("Cell","asset"))
    def test_one_submission_and_status(self):
        client=Client("https://example.invalid/api")
        response=MagicMock()
        response.__enter__.return_value.read.side_effect=[json.dumps({"code":200,"data":{"task_id":"job-123"}}).encode(),json.dumps({"is_final":True,"state":"success","result_urls":["https://cdn.example.invalid/example.png"],"cost":0.1}).encode()]
        with patch.dict(os.environ,{"LK666_API_KEY":"fake-test-key"}),patch("vectorstudio.tt_image_provider.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value=response
            task=client.submit("Cell",purpose="asset",consent=True)
            self.assertEqual(task,"job-123")
            result=client.status(task,consent=True)
            self.assertEqual(result["output_kind"],"raster_candidate")
            self.assertFalse(result["svg_supported"])
            calls=opener.return_value.open.call_args_list
            self.assertEqual(len(calls),2)
            body=json.loads(calls[0].args[0].data)
            self.assertEqual(body["model"],"tt-image-2")
            self.assertEqual(body["params"]["n"],1)
            self.assertNotIn("output_format",body["params"])
            self.assertNotIn("fake-test-key",calls[0].args[0].data.decode())
            self.assertEqual(calls[1].args[0].get_method(),"GET")
    def test_unknown_status_refused(self):
        client=Client("https://example.invalid/api")
        with patch.object(client,"_request",return_value={"status":"completed"}):
            with self.assertRaises(ValueError):client.status("job",consent=True)

if __name__=="__main__":unittest.main()
