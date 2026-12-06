import tempfile,unittest
from pathlib import Path
from vectorstudio.svg_document import SVGDocument,xml
from vectorstudio.bio_components import KEY,insert,edit,describe

class BioComponentTests(unittest.TestCase):
    def test_native_bilayer_edit_undo_reopen(self):
        doc=SVGDocument.blank(600,400)
        key=insert(doc,"bilayer",{},(300,200))
        node=doc.nodes[key];self.assertEqual(describe(node)[0],"bilayer")
        before=xml(doc.root);pixels=doc.preview().tobytes();size=len(node)
        edit(doc,key,{"length":320,"curvature":35,"head_color":"#FFAA44"})
        self.assertGreater(len(doc.nodes[key]),size)
        self.assertNotEqual(doc.preview().tobytes(),pixels)
        self.assertTrue(doc.undo());self.assertEqual(xml(doc.root),before)
        self.assertTrue(doc.redo());self.assertEqual(describe(doc.nodes[key])[1]["curvature"],35)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"component.svg";path.write_bytes(xml(doc.root))
            reopened=SVGDocument(path)
            self.assertEqual(describe(reopened.nodes[key])[1]["length"],320)

    def test_receptor_channel_lock_and_manual_child_change(self):
        doc=SVGDocument.blank(600,400)
        rec=insert(doc,"receptor",{},(100,150))
        channel=insert(doc,"channel",{},(400,150))
        self.assertEqual(len(doc.nodes[channel]),2)
        doc.lock(channel)
        with self.assertRaises(ValueError):edit(doc,channel,{"pore":20})
        doc.lock(channel,False)
        edit(doc,channel,{"pore":20})
        child=doc.nodes[rec][0]
        doc.change(lambda:child.set("fill","#123456"))
        before=xml(doc.root)
        with self.assertRaisesRegex(ValueError,"children were edited"):edit(doc,rec,{"width":50})
        self.assertEqual(xml(doc.root),before)
        with self.assertRaises(ValueError):insert(doc,"channel",{"pore":80},(200,200))
        self.assertEqual(xml(doc.root),before)
    def test_organelle_geometry_and_parameter_roundtrip(self):
        doc=SVGDocument.blank(800,600)
        cases=[
            ("mitochondrion",(150,150),{"cristae":8},10),
            ("lysosome",(400,150),{"cargo_count":12},13),
            ("nucleus",(650,150),{"pore_count":16},19),
            ("er",(400,400),{"layers":6,"ribosomes":0},12),
        ]
        keys=[]
        for kind,center,params,count in cases:
            key=insert(doc,kind,{},center);keys.append(key)
            old=doc.preview().tobytes()
            edit(doc,key,params)
            self.assertEqual(len(doc.nodes[key]),count)
            self.assertNotEqual(doc.preview().tobytes(),old)
            self.assertEqual(describe(doc.nodes[key])[0],kind)
            for name,val in params.items():self.assertEqual(describe(doc.nodes[key])[1][name],val)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"organelles.svg";p.write_bytes(xml(doc.root));reopened=SVGDocument(p)
            for key,(kind,_,params,_) in zip(keys,cases):
                self.assertEqual(describe(reopened.nodes[key])[0],kind)
                for name,val in params.items():self.assertEqual(describe(reopened.nodes[key])[1][name],val)
        before=xml(doc.root)
        for kind,params in (("mitochondrion",{"cristae":2.5}),("lysosome",{"cargo_count":17}),("nucleus",{"nucleolus_ratio":.9}),("er",{"height":30,"layers":8})):
            with self.assertRaises(ValueError):insert(doc,kind,params,(400,300))
            self.assertEqual(xml(doc.root),before)
    def test_molecular_components_detail_and_roundtrip(self):
        doc=SVGDocument.blank(800,600)
        cases=[("antibody",(150,150),{"width":120}),("protein_complex",(400,150),{"subunits":6}),("dna",(200,400),{"turns":4,"base_pairs":24}),("rna",(600,400),{"bases":24})]
        keys=[]
        for kind,center,params in cases:
            key=insert(doc,kind,{},center);keys.append(key)
            edit(doc,key,params);self.assertEqual(describe(doc.nodes[key])[0],kind)
            before=doc.preview().tobytes();n=len(doc.nodes[key])
            edit(doc,key,{"detail":0})
            self.assertLess(len(doc.nodes[key]),n)
            self.assertNotEqual(doc.preview().tobytes(),before)
            self.assertTrue(doc.undo());self.assertEqual(doc.preview().tobytes(),before)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"molecules.svg";path.write_bytes(xml(doc.root))
            self.assertNotIn(b"<image",path.read_bytes())
            opened=SVGDocument(path)
            for key,(kind,_,params) in zip(keys,cases):
                self.assertEqual(describe(opened.nodes[key])[0],kind)
                for name,val in params.items():self.assertEqual(describe(opened.nodes[key])[1][name],val)
        with self.assertRaises(ValueError):edit(doc,keys[2],{"turns":6,"base_pairs":6})
    def test_cell_morphology_composition_and_roundtrip(self):
        doc=SVGDocument.blank(1000,600)
        cases=[
            ("microglia",(150,160),{"branches":8,"branch_length":.45}),
            ("astrocyte",(500,160),{"branches":9}),
            ("macrophage",(850,160),{"ruffles":12}),
            ("neuron",(250,440),{"branches":7}),
            ("cell_section",(700,440),{"organelles":4}),
        ]
        keys=[]
        for kind,center,params in cases:
            key=insert(doc,kind,{},center);keys.append(key)
            before=doc.preview().tobytes()
            edit(doc,key,params)
            self.assertNotEqual(doc.preview().tobytes(),before)
            self.assertEqual(describe(doc.nodes[key])[0],kind)
            for name,val in params.items():self.assertEqual(describe(doc.nodes[key])[1][name],val)
        from vectorstudio.svg_document import tag
        group=doc.nodes[keys[-1]]
        self.assertEqual(sum(tag(n)=="g" for n in group),4)
        ids=[n.get("id") for n in doc.root.iter() if n.get("id")]
        self.assertEqual(len(ids),len(set(ids)))
        self.assertTrue(all(n.get("id") in doc.nodes for n in group.iter()))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"cells.svg";path.write_bytes(xml(doc.root))
            reopened=SVGDocument(path)
            for key,(kind,_,params) in zip(keys,cases):
                self.assertEqual(describe(reopened.nodes[key])[0],kind)
                for name,val in params.items():self.assertEqual(describe(reopened.nodes[key])[1][name],val)
        before=xml(doc.root)
        with self.assertRaises(ValueError):edit(doc,keys[0],{"branches":11})
        self.assertEqual(xml(doc.root),before)
        # A failed transaction restores a fresh XML tree; reacquire live nodes.
        group=doc.nodes[keys[-1]]
        child=next(n for n in group.iter() if tag(n)=="path")
        doc.change(lambda:child.set("fill","#123456"))
        with self.assertRaisesRegex(ValueError,"children were edited"):edit(doc,keys[-1],{"organelles":2})
    def test_professional_variants_preserve_legacy_and_roundtrip(self):
        doc=SVGDocument.blank(800,600)
        simple=insert(doc,"mitochondrion",{},(180,140))
        detailed=insert(doc,"mitochondrion_pro",{},(500,140))
        membrane=insert(doc,"bilayer_pro",{},(400,400))
        self.assertEqual(describe(doc.nodes[simple])[0],"mitochondrion")
        from vectorstudio.svg_document import tag
        paths=[n for n in doc.nodes[detailed] if tag(n)=="path"]
        self.assertEqual(len(paths),3)
        self.assertTrue(paths[-1].get("d").endswith("Z"))
        before=doc.preview().tobytes()
        edit(doc,detailed,{"cristae":8})
        edit(doc,membrane,{"curvature":30,"highlight_color":"#FFFFFF"})
        self.assertNotEqual(doc.preview().tobytes(),before)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"professional.svg";doc.export(path);reopened=SVGDocument(path)
            self.assertEqual(describe(reopened.nodes[detailed])[1]["cristae"],8)
            self.assertEqual(describe(reopened.nodes[membrane])[1]["curvature"],30)
            self.assertEqual(reopened.preview().tobytes(),doc.preview().tobytes())
    def test_professional_cells_gradient_copy_and_palette(self):
        from vectorstudio.svg_document import tag
        from vectorstudio.bio_palette import preset
        doc=SVGDocument.blank(1000,700)
        a=insert(doc,"microglia_pro",{},(160,160))
        b=insert(doc,"astrocyte_pro",{},(450,160))
        c=insert(doc,"macrophage_pro",{},(780,160))
        def check():
            ids=[n.get("id") for n in doc.root.iter() if n.get("id")]
            self.assertEqual(len(ids),len(set(ids)))
            for n in doc.root.iter():
                fill=n.get("fill","")
                if fill.startswith("url(#"):self.assertIn(fill[5:-1],ids)
        check()
        duplicate=doc.duplicate_objects([a],dx=0,dy=320)[0]
        self.assertEqual(describe(doc.nodes[a]),describe(doc.nodes[duplicate]))
        check()
        before=doc.preview().tobytes()
        edit(doc,duplicate,preset("microglia_pro","cool"))
        self.assertNotEqual(doc.preview().tobytes(),before)
        self.assertNotEqual(describe(doc.nodes[a])[1]["color"],describe(doc.nodes[duplicate])[1]["color"])
        check()
        for key in (a,b,c,duplicate):
            self.assertEqual(sum(tag(n)=="linearGradient" for n in doc.nodes[key].iter()),2)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"professional-cells.svg";doc.export(path);reopened=SVGDocument(path)
            self.assertEqual(reopened.preview().tobytes(),doc.preview().tobytes())
            for key in (a,b,c,duplicate):self.assertEqual(describe(reopened.nodes[key]),describe(doc.nodes[key]))
        node=next(n for n in doc.nodes[a].iter() if n.get("fill","").startswith("url(#"))
        doc.edit_gradient_stop(node.get("id"),0,color="#FFFFFF")
        with self.assertRaisesRegex(ValueError,"children were edited"):edit(doc,a,{"branches":8})
if __name__=="__main__":unittest.main()
