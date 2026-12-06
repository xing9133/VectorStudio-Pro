import importlib.util,tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml,tag
from vectorstudio.bio_components import insert as component,edit,describe
from vectorstudio.bio_links import insert as connect
from vectorstudio.manual_connector import describe as link_info
from vectorstudio.chem_depict import depict,insert

class PathwayTests(unittest.TestCase):
    def test_labels_modifications_and_dynamic_pathway(self):
        doc=SVGDocument.blank(800,600)
        a=component(doc,"metabolite",{"label":"Glucose"},(150,140))
        b=component(doc,"enzyme",{"label":"HK2"},(430,140))
        c=component(doc,"phosphoprotein",{"label":"AKT","mod_count":2},(160,380))
        d=component(doc,"ubiquitin_chain",{"mod_count":4},(550,380))
        link=connect(doc,a,b)
        old=link_info(doc.nodes[link])
        edit(doc,a,{"width":160,"label":"G6P"})
        self.assertNotEqual(link_info(doc.nodes[link])["start"],old["start"])
        for key,count in ((c,3),(d,5)):
            texts=[n.text for n in doc.nodes[key].iter() if tag(n)=="text"]
            self.assertEqual(len(texts),count)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"pathway.svg";doc.export(path)
            opened=SVGDocument(path)
            self.assertEqual(describe(opened.nodes[a])[1]["label"],"G6P")
            self.assertEqual(link_info(opened.nodes[link]),link_info(doc.nodes[link]))
        before=xml(doc.root)
        with self.assertRaises(ValueError):edit(doc,c,{"mod_count":5})
        self.assertEqual(xml(doc.root),before)

@unittest.skipUnless(importlib.util.find_spec("rdkit"),"Optional chemistry dependency not installed")
class ChemistryTests(unittest.TestCase):
    def test_real_smiles_aromatic_stereo_charge_and_reopen(self):
        from rdkit import Chem
        for smiles in ("c1ccccc1","C[C@H](O)C(=O)O","[NH4+]","CC(=O)[O-]","O=C(O)C1=CC=CC=C1"):
            with self.subTest(smiles=smiles):
                data,info=depict(smiles)
                self.assertNotIn(b"<image",data)
                self.assertEqual(info["canonical_smiles"],Chem.MolToSmiles(Chem.MolFromSmiles(smiles),isomericSmiles=True))
                self.assertGreater(info["atom_count"],0)
        doc=SVGDocument.blank(800,600)
        key,info=insert(doc,"C[C@H](O)C(=O)O",(100,100,450,400))
        self.assertIn("data-vs-chemical-depiction",doc.nodes[key].attrib)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"chemical.svg";doc.export(path)
            opened=SVGDocument(path)
            self.assertEqual(opened.preview().tobytes(),doc.preview().tobytes())
        with self.assertRaises(ValueError):depict("not_smiles")
        with self.assertRaises(ValueError):depict("C"*513)

if __name__=="__main__":unittest.main()
