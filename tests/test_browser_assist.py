import json,unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image
from vectorstudio.browser_assist import create_task,prompt,import_reply
from vectorstudio.ai_profiles import provider_presets

class BrowserAssistTests(unittest.TestCase):
    def test_task_and_unapproved_import(self):
        with TemporaryDirectory() as tmp:
            src=Path(tmp)/"source.png";Image.new("RGB",(300,200),"white").save(src)
            task=create_task(src);before=src.read_bytes()
            self.assertIn(task["task_id"],prompt(task))
            response={"task_id":task["task_id"],"labels":[{"text":"NF-κB","box":[100,100,200,100]}]}
            doc=import_reply(src,task,json.dumps(response))
            self.assertEqual(doc["text_elements"][0]["content"],"NF-κB")
            self.assertFalse(doc["text_elements"][0]["approved"])
            self.assertEqual(src.read_bytes(),before)
            with self.assertRaises(ValueError):import_reply(src,task,json.dumps({**response,"task_id":"different"}))
            with self.assertRaises(ValueError):import_reply(src,task,json.dumps({**response,"approved":True}))
            Image.new("RGB",(300,200),"red").save(src)
            with self.assertRaises(ValueError):import_reply(src,task,json.dumps(response))
    def test_presets(self):
        rows=provider_presets("vision")
        self.assertEqual(rows["DeepSeek API"].model,"deepseek-flash")
        self.assertEqual(rows["DeepSeek API"].validate("vision").endpoint("/chat/completions")[1],"/chat/completions")
        self.assertNotIn("DeepSeek API",provider_presets("edit"))
