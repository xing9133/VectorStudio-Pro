import os
import unittest
from xml.etree import ElementTree as ET

@unittest.skipUnless(os.environ.get("VECTORSTUDIO_GUI_TEST")=="1","requires display")
class ScientificTextGui(unittest.TestCase):
    def test_symbol_insertion_and_properties_callback(self):
        import tkinter as tk
        from vectorstudio.scientific_text import TextProperties,insert_symbol
        root=tk.Tk();results=[]
        node=ET.fromstring('<text font-size="12" fill="#111111">NF-KB</text>')
        dialog=TextProperties(root,node,results.append)
        try:
            dialog.entry.delete(0,"end")
            for value in ("NF-","κ","B"," Ca","²","⁺"):insert_symbol(dialog.entry,value)
            dialog.vars["font_size"].set("14")
            dialog.vars["fill"].set("#336699")
            dialog.save()
            self.assertEqual(results[0]["text"],"NF-κB Ca²⁺")
            self.assertEqual(results[0]["font_size"],14)
            self.assertEqual(results[0]["fill"],"#336699")
        finally:root.destroy()
