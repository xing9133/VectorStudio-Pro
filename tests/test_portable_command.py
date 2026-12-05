import unittest
from unittest.mock import patch
from vectorstudio.desktop_job import worker_command

class PackageCommandTests(unittest.TestCase):
    def test_frozen_worker_routes(self):
        with patch("sys.frozen",True,create=True),patch("sys.executable",r"C:\VectorStudioPro.exe"):
            self.assertEqual(worker_command("vectorstudio",["trace","a.png","b.svg"]),
                [r"C:\VectorStudioPro.exe","--worker-trace","trace","a.png","b.svg"])
            self.assertEqual(worker_command("vectorstudio.codex_skill",["reconstruct"])[1],"--worker-codex")
            with self.assertRaises(ValueError):worker_command("untrusted.module",[])
    def test_normal_python_keeps_module_route(self):
        with patch("sys.frozen",False,create=True):
            self.assertEqual(worker_command("vectorstudio",["trace"])[1:],["-X","utf8","-m","vectorstudio","trace"])
