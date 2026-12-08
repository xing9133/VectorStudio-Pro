import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from vectorstudio.runtime_settings import load,save,status,free_python,discover_root,merge_discovered,cell_python_candidates

class RuntimeSettingsTests(unittest.TestCase):
    def test_local_paths_only_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);cfg=p/"config"/"paths.json";data={k:"" for k in ("cell_checkout","cell_python","free_checkout","free_home","codex")}
            self.assertEqual(load(cfg),{})
            self.assertTrue(status(data)["offline"])
            self.assertFalse(status(data)["codex"])
            data["cell_checkout"]=str(p)
            exe=p/"python.exe";exe.touch();data["cell_python"]=str(exe)
            data["free_checkout"]=str(p/"free");data["free_home"]=str(p/"home")
            ocr=Path(data["free_checkout"])/"scripts/prepare_ocr.py";ocr.parent.mkdir(parents=True);ocr.touch()
            fp=free_python(data);fp.parent.mkdir(parents=True);fp.touch()
            self.assertFalse(status(data)["cell"])
            (p/"app.py").touch()
            self.assertTrue(status(data)["cell"]);self.assertTrue(status(data)["ocr"])
            save(data,cfg);self.assertEqual(load(cfg),data)
            with self.assertRaises(ValueError):save({**data,"api_key":"not supported"},cfg)
            with self.assertRaises(ValueError):save({**data,"codex":"relative.exe"},cfg)
            self.assertEqual(load(cfg),data)
            fp.unlink();self.assertFalse(status(data)["ocr"])
    def test_independent_runtime_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);anchor=p/"app"/"vectorstudio"/"desktop.py"
            sibling=p/"VectorStudio-Runtimes";cell=sibling/"cell-su7free"/"app.py"
            cell.parent.mkdir(parents=True);cell.touch()
            home=p/"user";free=home/"VectorStudio-Runtimes"/"Free-Svg"/"scripts"/"local_runtime.py"
            free.parent.mkdir(parents=True);free.touch()
            self.assertTrue(discover_root(anchor,component="cell",environ={},home=home).samefile(sibling))
            self.assertTrue(discover_root(anchor,component="free",environ={},home=home).samefile(home/"VectorStudio-Runtimes"))
            free.unlink()
            self.assertIsNone(discover_root(anchor,component="free",environ={},home=home))
            explicit=p/"explicit";marker=explicit/"cell-su7free"/"app.py"
            marker.parent.mkdir(parents=True);marker.touch()
            self.assertTrue(discover_root(anchor,component="cell",environ={"VECTORSTUDIO_RUNTIME_ROOT":str(explicit)},home=home).samefile(explicit))
    def test_complete_automatic_runtime_preferred(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);anchor=p/"app"/"desktop.py"
            partial=p/"app"/"VectorStudio-Runtimes";complete=p/"home"/"VectorStudio-Runtimes"
            for root in (partial,complete):
                marker=root/"cell-su7free"/"app.py";marker.parent.mkdir(parents=True);marker.touch()
            exe=cell_python_candidates(complete/"cell-su7free")[0]
            exe.parent.mkdir(parents=True);exe.touch()
            self.assertTrue(discover_root(anchor,component="cell",environ={},home=p/"home").samefile(complete))
            self.assertTrue(discover_root(anchor,component="cell",environ={"VECTORSTUDIO_RUNTIME_ROOT":str(partial)},home=p/"home").samefile(partial))
    def test_blank_settings_do_not_hide_detected_runtimes(self):
        detected={"cell_checkout":"/detected/cell","cell_python":"/detected/python","codex":"/detected/codex"}
        merged=merge_discovered(detected,{"cell_checkout":"","cell_python":"/manual/python","codex":""})
        self.assertEqual(merged["cell_checkout"],detected["cell_checkout"])
        self.assertEqual(merged["cell_python"],"/manual/python")
        self.assertEqual(merged["codex"],detected["codex"])
        self.assertEqual(merged["free_home"],"")
    def test_corrupt_configuration_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"bad.json";p.write_text('{"version":99,"paths":{}}')
            with self.assertRaises(ValueError):load(p)

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class CompactDesktopTests(unittest.TestCase):
    def test_compact_window_and_settings(self):
        import tkinter as tk
        from vectorstudio.desktop import Desktop
        from vectorstudio.runtime_settings import RuntimeDialog
        root=tk.Tk()
        try:
            with patch("vectorstudio.runtime_settings.load",return_value={}):
                d=Desktop(root)
            root.geometry("1024x640+0+0");root.update()
            for w in (d.open_button,d.start_button,d.editor_button,d.pptx_button,d.engine_config,d.region_trace_button,d.objects_button):
                self.assertTrue(w.winfo_ismapped())
                self.assertGreaterEqual(w.winfo_rootx(),root.winfo_rootx())
                self.assertLessEqual(w.winfo_rootx()+w.winfo_width(),root.winfo_rootx()+root.winfo_width()+1)
                self.assertLessEqual(w.winfo_rooty()+w.winfo_height(),root.winfo_rooty()+root.winfo_height()+1)
            self.assertEqual(d.engine_choice.get(),"cell-precision-64")
            self.assertFalse(d.preset.winfo_ismapped())
            d.engine_choice.set("free-svg");d.engine_changed();root.update()
            self.assertTrue(d.preset.winfo_ismapped())
            d.engine_choice.set("cell-precision-64");d.engine_changed()
            self.assertEqual(str(d.objects_button["state"]),"disabled")
            d.configure_engine();root.update()
            self.assertIsInstance(d.runtime_dialog,RuntimeDialog)
            self.assertIn("基础离线复刻",d.runtime_dialog.summary.get())
            d.runtime_dialog.window.destroy()
            d.show_guide();root.update()
            for child in root.winfo_children():
                if isinstance(child,tk.Toplevel):child.destroy()
            d.close()
        finally:
            try:root.destroy()
            except tk.TclError:pass
if __name__=="__main__":unittest.main()
