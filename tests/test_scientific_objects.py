from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from vectorstudio.svg_document import SVGDocument, xml, render
from vectorstudio.scientific_objects import confirm, pick_units, export_selection

SVG='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="outer" x="10" y="10" width="40" height="40" fill="#aa8844"/><rect id="keep" x="75" y="10" width="20" height="20" fill="#008855"/><circle id="inner" cx="30" cy="30" r="10" fill="#eeeecc"/></svg>'

class ScientificObjectsTests(unittest.TestCase):
    def test_reviewed_object_pick_promote_export_and_edit(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            doc=SVGDocument(p);before=doc.preview().tobytes()
            doc.name_object_set(["outer","inner"],"Mitochondrion 1")
            self.assertEqual(pick_units(doc,["inner","outer"]),[("outer","inner")])
            self.assertEqual(pick_units(doc,["inner"],deep=True),[("inner",)])
            key=confirm(doc,["outer","inner"],"Mitochondrion 1")
            self.assertEqual(doc.preview().tobytes(),before)
            self.assertEqual(doc.nodes[key].get("data-name"),"Mitochondrion 1")
            self.assertEqual(len(doc.nodes[key]),2)
            output=Path(tmp)/"mitochondrion.svg"
            export_selection(doc,[key],output)
            reopened=SVGDocument(output)
            self.assertEqual(reopened.preview().size,(42,42))
            self.assertNotIn("keep",reopened.nodes)
            self.assertEqual(doc.preview().tobytes(),before)
            duplicate=doc.duplicate_objects([key],60,20)
            self.assertEqual(len(duplicate),1)
            doc.delete_objects(duplicate)
            self.assertEqual(doc.preview().tobytes(),before)
            doc.move_many([key],0,20)
            self.assertEqual(doc.preview().getpixel((30,50))[:3],(238,238,204))
            doc.undo()
            self.assertEqual(doc.preview().tobytes(),before)

    def test_partial_set_rejected(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            doc=SVGDocument(p)
            doc.name_object_set(["outer","inner"],"Mitochondrion")
            before=xml(doc.root)
            with self.assertRaises(ValueError):
                confirm(doc,["outer"],"Incomplete")
            self.assertEqual(xml(doc.root),before)


class ContourExtractionTests(unittest.TestCase):
    def test_current_editor_contour_review_with_graphics_wrapper(self):
        from vectorstudio.scientific_objects import propose_contour, apply_contour
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><g id="vs-graphics-layer" data-name="Graphics"><path id="mixed" d="M 10 10 L 50 10 L 50 50 L 10 50 Z M 90 10 L 120 10 L 120 40 L 90 40 Z" fill="#aa8844"/><circle id="inner" cx="30" cy="30" r="10" fill="#eeeecc"/></g></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(svg)
            d=SVGDocument(p);before=xml(d.root)
            proposal=propose_contour(d,[(5,5),(55,5),(55,55),(5,55)],"Mitochondrion")
            self.assertEqual(xml(d.root),before)
            self.assertEqual(proposal["report"]["status"],"partial_group")
            self.assertEqual(proposal["isolated"].getpixel((100,20))[3],0)
            self.assertEqual(proposal["removed"].getpixel((100,20)),d.preview().getpixel((100,20)))
            self.assertEqual(proposal["removed"].getpixel((30,30))[3],0)
            with self.assertRaises(ValueError):apply_contour(d,proposal)
            key=apply_contour(d,proposal,confirmed=True)
            self.assertEqual(d.nodes[key].get("data-vs-scientific-object"),"candidate")
            self.assertEqual(d.preview().tobytes(),proposal["before"].tobytes())
            d.undo();self.assertEqual(xml(d.root),before)
            d.move_many(["inner"],1,0)
            with self.assertRaises(ValueError):apply_contour(d,proposal,confirmed=True)


class NestedScientificObjectsTests(unittest.TestCase):
    def test_nested_scope_copy_delete_export_and_transform(self):
        from vectorstudio.canvas_pick import hits
        svg='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="150" viewBox="0 0 200 150"><g id="cell" data-name="Cell" data-vs-scientific-object="reviewed" transform="translate(10 10) scale(2)"><rect id="membrane" width="65" height="55" fill="#aaccee"/><g id="mito" data-name="Mitochondrion" data-vs-scientific-object="reviewed"><rect id="outer" x="10" y="10" width="20" height="10" fill="#cc8844"/><circle id="inner" cx="20" cy="15" r="3" fill="#eeeecc"/></g></g></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(svg)
            d=SVGDocument(p);before=xml(d.root);size=d.preview().size
            self.assertEqual(hits(d,50,40,size,limit=1),["cell"])
            self.assertEqual(hits(d,50,40,size,scope="cell",limit=1),["mito"])
            self.assertEqual(hits(d,50,40,size,scope="mito",limit=1),["inner"])
            self.assertEqual(hits(d,180,130,size,scope="cell",limit=1),[])
            dest=Path(tmp)/"mito.svg";export_selection(d,["mito"],dest)
            out=SVGDocument(dest);self.assertEqual(out.preview().size,(42,22))
            self.assertNotIn("membrane",out.nodes)
            copy,=d.duplicate_objects(["mito"],50,40)
            self.assertIs(d.parents[d.nodes[copy]],d.nodes["cell"])
            self.assertEqual(d.preview().getpixel((100,80))[:3],(238,238,204))
            d.delete_objects([copy]);d.undo();d.undo()
            self.assertEqual(xml(d.root),before)
            d.move_many(["mito"],50,40)
            self.assertEqual(d.preview().getpixel((100,80))[:3],(238,238,204))
            d.undo();self.assertEqual(xml(d.root),before)
            d.lock("cell")
            self.assertEqual(hits(d,50,40,size,scope="cell",limit=1),[])
            with self.assertRaises(ValueError):d.delete_objects(["mito"])

    def test_confirm_sibling_group_inside_cell(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg"
            p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><g id="cell" data-vs-scientific-object="reviewed"><rect id="a" x="10" y="10" width="40" height="40" fill="#aa8844"/><circle id="b" cx="30" cy="30" r="10" fill="#eeeecc"/></g></svg>')
            d=SVGDocument(p);before=d.preview().tobytes()
            key=confirm(d,["a","b"],"Mitochondrion")
            self.assertIs(d.parents[d.nodes[key]],d.nodes["cell"])
            self.assertEqual(d.preview().tobytes(),before)
            with self.assertRaises(ValueError):confirm(d,["cell",key],"Invalid")


class ReplacementAndCollectionTests(unittest.TestCase):
    def test_nested_replacement_local_coordinates_and_undo(self):
        from vectorstudio.asset_attribution import collect
        source='<svg xmlns="http://www.w3.org/2000/svg" width="240" height="160" viewBox="0 0 240 160"><g id="cell" data-vs-scientific-object="reviewed" transform="translate(20 10) scale(2)"><rect id="membrane" width="90" height="65" fill="#aaccee"/><ellipse id="mito" data-name="Mitochondrion" cx="30" cy="25" rx="14" ry="8" fill="#cc8844"/><circle id="nucleus" cx="65" cy="25" r="10" fill="#bb99cc"/></g></svg>'
        asset=b'<svg xmlns="http://www.w3.org/2000/svg" width="56" height="32" viewBox="0 0 56 32"><ellipse cx="28" cy="16" rx="28" ry="16" fill="#44aa66"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            original=xml(d.root);before=d.preview()
            proposal=d.preview_asset_replacement("mito",asset,sources=[{"provenance":"Own drawing","license":"Original"}])
            self.assertEqual(xml(d.root),original)
            key=d.apply_asset_replacement(proposal)
            self.assertIs(d.parents[d.nodes[key]],d.nodes["cell"])
            self.assertEqual(d.nodes[key].get("data-name"),"Mitochondrion")
            self.assertEqual(d.nodes["mito"].get("display"),"none")
            self.assertEqual(d.preview().getpixel((80,60))[:3],(68,170,102))
            self.assertEqual(d.preview().getpixel((150,60)),before.getpixel((150,60)))
            self.assertEqual(collect(d)[0]["sources"][0]["provenance"],"Own drawing")
            d.undo();self.assertEqual(xml(d.root),original)
            d.lock("cell")
            with self.assertRaises(ValueError):d.preview_asset_replacement("mito",asset)

    def test_local_collection_deduplicates_and_preserves_source(self):
        from vectorstudio.asset_library import Library
        from vectorstudio.scientific_objects import collect_selection
        from vectorstudio.asset_svg import normalize
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(SVG)
            d=SVGDocument(p);key=confirm(d,["outer","inner"],"Mitochondrion")
            before=xml(d.root);library=Library(Path(tmp)/"assets")
            args=dict(provenance="Original drawing",license="Unknown; user must verify",category="Organelles",tags="mitochondrion")
            with self.assertRaises(ValueError):collect_selection(d,[key],library,"Mitochondrion",**args)
            a=collect_selection(d,[key],library,"Mitochondrion",confirmed=True,**args)
            b=collect_selection(d,[key],library,"Mitochondrion",confirmed=True,**args)
            self.assertTrue(a["new"]);self.assertFalse(b["new"]);self.assertEqual(a["id"],b["id"])
            self.assertEqual(xml(d.root),before)
            self.assertTrue(library.thumbnail(a["id"]).exists())
            self.assertEqual(library.search("mitochondrion")[0]["favorite"],1)
            self.assertEqual(library.sources(a["id"])[0]["license"],args["license"])
            normalized,im=normalize(library.get(a["id"]))
            self.assertTrue(im.getchannel("A").getbbox())


class BatchAndEraserTests(unittest.TestCase):
    def test_batch_one_canvas_and_protect_native_text(self):
        from vectorstudio.scientific_objects import propose_batch,apply_batch
        from vectorstudio.svg_document import render
        source='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="bg" width="160" height="100" fill="#ffffff"/><rect id="a" x="10" y="10" width="30" height="30" fill="#aa8844"/><rect id="b" x="90" y="10" width="30" height="30" fill="#008855"/><text id="label" x="50" y="85" font-size="12">ATP</text></svg>'
        regions=[{"id":"one","label":"First","polygon":[[5,5],[45,5],[45,45],[5,45]]},{"id":"two","label":"Second","polygon":[[85,5],[125,5],[125,45],[85,45]]}]
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            state=xml(d.root);before=d.preview().tobytes();label=xml(d.nodes["label"])
            proposal=propose_batch(d,regions)
            self.assertEqual(xml(d.root),state)
            self.assertEqual([r["status"] for r in proposal["rows"]],["partial_group","partial_group"])
            keys=apply_batch(d,proposal,confirmed=True)
            self.assertEqual(len(keys),2);self.assertEqual(d.preview().tobytes(),before)
            other=xml(d.nodes[keys[1]])
            d.move_many([keys[0]],0,25)
            self.assertEqual(xml(d.nodes[keys[1]]),other)
            self.assertEqual(xml(d.nodes["label"]),label)
            d.undo();d.undo();self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):propose_batch(d,[regions[0],dict(regions[0],id="overlap")])

    def test_eraser_partial_selected_path_background_and_undo(self):
        from vectorstudio.vector_eraser import propose,apply
        source='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="bg" width="160" height="100" fill="#aaccee"/><rect id="residue" x="20" y="20" width="80" height="20" fill="#cc8844"/><rect id="other" x="55" y="24" width="10" height="10" fill="#008855"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p);state=xml(d.root)
            other=xml(d.nodes["other"]);bg=xml(d.nodes["bg"])
            points=[(48,15),(72,15),(72,45),(48,45)]
            proposal=propose(d,["residue"],points)
            self.assertEqual(xml(d.root),state);self.assertEqual(proposal["outside_changed_pixels"],0)
            with self.assertRaises(ValueError):apply(d,proposal)
            apply(d,proposal,confirmed=True)
            self.assertEqual(d.preview().getpixel((50,30))[:3],(170,204,238))
            self.assertEqual(d.preview().getpixel((60,30))[:3],(0,136,85))
            self.assertEqual(d.preview().getpixel((30,30))[:3],(204,136,68))
            self.assertEqual(xml(d.nodes["other"]),other);self.assertEqual(xml(d.nodes["bg"]),bg)
            self.assertEqual(d.nodes["residue"].tag.rsplit("}",1)[-1],"path")
            d.undo();self.assertEqual(xml(d.root),state)
            d.lock("residue")
            with self.assertRaises(ValueError):propose(d,["residue"],points)


    def test_brush_swept_path_preserves_unselected_geometry(self):
        from vectorstudio.vector_eraser import propose_brush,apply
        source='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="bg" width="160" height="100" fill="#aaccee"/><rect id="residue" x="20" y="20" width="80" height="40" fill="#cc8844"/><rect id="other" x="55" y="30" width="10" height="10" fill="#008855"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            state=xml(d.root);other=xml(d.nodes["other"])
            q=propose_brush(d,["residue"],[(45,35),(75,35)],8)
            self.assertEqual(xml(d.root),state)
            self.assertEqual(q["outside_changed_pixels"],0)
            apply(d,q,confirmed=True)
            self.assertEqual(d.preview().getpixel((50,35))[:3],(170,204,238))
            self.assertEqual(d.preview().getpixel((60,35))[:3],(0,136,85))
            self.assertEqual(d.preview().getpixel((30,35))[:3],(204,136,68))
            self.assertEqual(xml(d.nodes["other"]),other)
            d.undo();self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):propose_brush(d,["residue"],[(45,35)],100)

    def test_native_background_patch_gradient_and_undo(self):
        from vectorstudio.background_patch import propose,apply
        source='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="bg" width="160" height="100" fill="#aaccee"/><rect id="residue" x="20" y="20" width="80" height="40" fill="#cc8844"/><g id="protected" data-vs-scientific-object="reviewed"><rect id="other" x="55" y="30" width="10" height="10" fill="#008855"/></g></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            state=xml(d.root);other=xml(d.nodes["protected"])
            points=[(45,25),(75,25),(75,50),(45,50)]
            q=propose(d,"residue",points,"#aaccee")
            self.assertEqual(q["outside_changed_pixels"],0)
            with self.assertRaises(ValueError):apply(d,q)
            key=apply(d,q,confirmed=True)
            self.assertEqual(d.preview().getpixel((50,35))[:3],(170,204,238))
            self.assertEqual(d.preview().getpixel((60,35))[:3],(0,136,85))
            self.assertEqual(xml(d.nodes["protected"]),other)
            self.assertEqual(d.nodes[key].tag.rsplit("}",1)[-1],"path")
            d.undo();self.assertEqual(xml(d.root),state)
            q=propose(d,"residue",points,"#aaccee",end_color="#ddeeff")
            key=apply(d,q,confirmed=True)
            self.assertTrue(d.nodes[key].get("fill").startswith("url(#vs-background-gradient-"))
            self.assertNotEqual(d.preview().getpixel((48,45)),d.preview().getpixel((70,45)))
            d.undo();self.assertEqual(xml(d.root),state)


    def test_manual_replace_shared_glyph_path_and_preserve_graphics(self):
        from vectorstudio.manual_text_replace import propose,apply
        from vectorstudio.text_table import native_rows,replace_text
        source='<svg xmlns="http://www.w3.org/2000/svg" width="200" height="120" viewBox="0 0 200 120"><rect id="bg" width="200" height="120" fill="#ffffff"/><path id="shared" fill="#222222" d="M 25 30 L 33 30 L 33 45 L 25 45 Z M 40 30 L 48 30 L 48 45 L 40 45 Z M 150 30 L 175 30 L 175 34 L 150 34 Z"/><g id="cell" data-vs-scientific-object="reviewed"><circle id="body" cx="100" cy="80" r="16" fill="#aaccee"/></g><text id="existing" x="120" y="100" font-size="12">ATP</text></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p);state=xml(d.root)
            other=xml(d.nodes["cell"]);label=xml(d.nodes["existing"]);arrow=d.preview().getpixel((160,31))
            q=propose(d,["shared"],(17,20,100,55),"NF-κB",family="Arial")
            self.assertEqual(xml(d.root),state);self.assertEqual(q["outside_changed_pixels"],0)
            self.assertEqual(q["cleared"].getpixel((28,35))[:3],(255,255,255))
            with self.assertRaises(ValueError):apply(d,q)
            key=apply(d,q,confirmed=True)
            self.assertEqual(d.nodes[key].text,"NF-κB")
            self.assertEqual(d.preview().getpixel((160,31)),arrow)
            self.assertEqual(xml(d.nodes["cell"]),other);self.assertEqual(xml(d.nodes["existing"]),label)
            self.assertTrue(next(r for r in native_rows(d) if r["id"]==key)["editable"])
            self.assertEqual(replace_text(d,[key],"NF-κB","FADD"),1)
            out=Path(tmp)/"edited.svg";d.export(out);self.assertEqual(SVGDocument(out).nodes[key].text,"FADD")
            self.assertTrue(d.undo());self.assertTrue(d.undo());self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):propose(d,["cell"],(17,20,100,55),"NF-κB")


    def test_eyedropper_median_and_patch_color(self):
        from PIL import Image
        from vectorstudio.color_sampler import sample
        from vectorstudio.background_patch import propose,apply
        im=Image.new("RGBA",(9,9),(170,204,238,255));im.putpixel((4,4),(0,0,0,255))
        self.assertEqual(sample(im,4,4)["color"],"#000000")
        result=sample(im,4,4,radius=1)
        self.assertEqual(result["color"],"#aaccee")
        self.assertTrue(result["mixed"])
        with self.assertRaises(ValueError):sample(Image.new("RGBA",(3,3)),1,1)
        source='<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80" viewBox="0 0 100 80"><rect id="bg" width="100" height="80" fill="#aaccee"/><rect id="residue" x="20" y="20" width="25" height="20" fill="#ffffff"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            state=xml(d.root);color=sample(d.preview(),17,17,radius=1)["color"]
            q=propose(d,"residue",[(19,19),(46,19),(46,41),(19,41)],color)
            self.assertEqual(q["outside_changed_pixels"],0)
            apply(d,q,confirmed=True)
            self.assertEqual(d.preview().getpixel((30,30))[:3],(170,204,238))
            d.undo();self.assertEqual(xml(d.root),state)


    def test_multistroke_no_bridge_and_atomic_undo(self):
        from vectorstudio.vector_eraser import propose_strokes,apply
        source='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="bg" width="160" height="100" fill="#aaccee"/><rect id="residue" x="10" y="20" width="140" height="60" fill="#cc8844"/><rect id="other" x="35" y="35" width="10" height="10" fill="#008855"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p);state=xml(d.root)
            strokes=[{"points":[(25,40),(45,40)],"radius":6},{"points":[(110,50),(130,50)],"radius":12}]
            q=propose_strokes(d,["residue"],strokes)
            self.assertEqual(q["stroke_count"],2);self.assertEqual(q["outside_changed_pixels"],0)
            self.assertEqual(xml(d.root),state)
            apply(d,q,confirmed=True)
            im=d.preview()
            self.assertEqual(im.getpixel((28,40))[:3],(170,204,238))
            self.assertEqual(im.getpixel((120,50))[:3],(170,204,238))
            self.assertEqual(im.getpixel((80,45))[:3],(204,136,68))
            self.assertEqual(im.getpixel((40,40))[:3],(0,136,85))
            self.assertEqual(im.getpixel((120,59))[:3],(170,204,238))
            d.undo();self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):propose_strokes(d,["residue"],strokes*9)

    def test_two_point_gradient_patch(self):
        from vectorstudio.background_patch import propose,apply
        source='<svg xmlns="http://www.w3.org/2000/svg" width="160" height="100" viewBox="0 0 160 100"><rect id="bg" width="160" height="100" fill="#ffffff"/><rect id="residue" x="20" y="20" width="80" height="60" fill="#cc8844"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p);state=xml(d.root)
            points=[(30,23),(90,23),(90,77),(30,77)]
            q=propose(d,"residue",points,"#000000",end_color="#ffffff",gradient_points=[(60,20),(60,80)])
            self.assertEqual(q["outside_changed_pixels"],0)
            apply(d,q,confirmed=True);im=d.preview()
            self.assertLess(im.getpixel((60,30))[0],im.getpixel((60,70))[0])
            self.assertEqual(im.getpixel((35,50)),im.getpixel((85,50)))
            d.undo();self.assertEqual(xml(d.root),state)
            with self.assertRaises(ValueError):propose(d,"residue",points,"#000000",end_color="#ffffff",gradient_points=[(60,20),(60,20)])


class ContourDeepScanTests(unittest.TestCase):
    def test_bounded_retry_on_same_polygon(self):
        from unittest.mock import patch
        from vectorstudio.scientific_objects import propose_contour
        from vectorstudio.semantic_regions import plan_items
        source='<svg xmlns="http://www.w3.org/2000/svg" width="140" height="140" viewBox="0 0 140 140"><circle id="a" cx="40" cy="40" r="10" fill="#008855"/><circle id="b" cx="85" cy="85" r="10" fill="#aa8844"/></svg>'
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.svg";p.write_text(source);d=SVGDocument(p)
            before=d.preview();state=xml(d.root)
            polygon=[(18,1),(138,121),(121,138),(1,18)]
            def reduced_budget(*args,**kwargs):
                # Exercise actual geometry at a small cap, not a fake outcome.
                if "footprint_limit" not in kwargs:kwargs["footprint_limit"]=1
                return plan_items(*args,**kwargs)
            with patch("vectorstudio.semantic_regions.plan_items",side_effect=reduced_budget):
                old=propose_contour(d,polygon,"Two components",deep_scan=False)
                new=propose_contour(d,polygon,"Two components")
            a,b=old["report"],new["report"]
            self.assertEqual(a["status"],"partial_group")
            self.assertEqual(b["status"],"partial_group")
            self.assertTrue(b["deep_scan_attempted"])
            self.assertEqual(a["visible_pixels"],b["ordinary_enhanced_visible_pixels"])
            self.assertGreater(b["visible_pixels"],a["visible_pixels"])
            self.assertEqual(a["region_pixels"],b["region_pixels"])
            self.assertEqual(xml(d.root),state)
            self.assertEqual(render(new["root"]).tobytes(),before.tobytes())
