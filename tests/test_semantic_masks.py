import tempfile,unittest,json
from pathlib import Path
from PIL import Image
import numpy as np
from vectorstudio.svg_document import SVGDocument
from vectorstudio.fusion import sha
from vectorstudio.semantic_masks import refine,save_masks,apply_masks,choose_mask
from vectorstudio.semantic_regions import same

SVG=b'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200" viewBox="0 0 300 200"><rect id="bg" width="300" height="200" fill="#ffffff"/><circle id="cell" cx="70" cy="70" r="20" fill="#88aacc"/><rect id="other" x="210" y="130" width="40" height="40" fill="#cc8866"/></svg>'
class FakePredictor:
    def set_image(self,im):self.image=im
    def predict(self,**kw):
        self.kw=kw;y,x=np.ogrid[:200,:300];mask=(x-69.5)**2+(y-69.5)**2<=22**2
        bad=np.ones_like(mask);return np.stack([bad,mask]).astype(np.float32),np.array([.99,.89]),None
class MaskTests(unittest.TestCase):
    def test_reviewed_mask_real_group_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);s=p/"original.svg";s.write_bytes(SVG);ref=p/"ref.png";doc=SVGDocument(s);doc.preview().save(ref)
            manifest={"version":1,"reference_sha256":sha(ref),"source_sha256":sha(s),"canvas":[300,200],"regions":[{"id":"unseen","label":"Any unknown object","polygon":[[43,43],[97,43],[97,97],[43,97]]}],"unresolved":[],"review_required":True}
            model=FakePredictor()
            with self.assertRaises(ValueError):refine(ref,s,manifest,model)
            binding,entries,im=refine(ref,s,manifest,model,confirmed=True)
            self.assertEqual(model.image.shape,(200,300,3));self.assertTrue(model.image.flags.writeable)
            self.assertFalse(model.kw["return_logits"]);self.assertEqual(entries[0][2]["model_mask_dtype"],"float32")
            self.assertEqual(entries[0][2]["status"],"candidate")
            self.assertEqual(entries[0][2]["model_score"],.89)
            save_masks(p/"masks",binding,entries,im,provenance={"provider":"mock"})
            m=p/"masks/masks.json"
            with self.assertRaises(ValueError):apply_masks(ref,s,m,p/"group")
            r=apply_masks(ref,s,m,p/"group",confirmed=True)
            self.assertTrue(r["pixel_masks_used"]);self.assertEqual(r["regions"][0]["status"],"partial_group")
            self.assertGreater(r["regions"][0]["footprint_selected"],0)
            self.assertTrue(same(doc.preview(),SVGDocument(p/"group/grouped.svg").preview()))
            self.assertTrue((p/"group/removed-01.png").exists());self.assertTrue((p/"group/uncovered-01.png").exists())
            self.assertFalse(r["complete_object_extraction_verified"])
            self.assertEqual(SVGDocument(p/"group/grouped.svg").nodes[r["regions"][0]["group_id"]].get("data-vs-scientific-object"),"candidate")
            from vectorstudio.semantic_masks import review_masks
            self.assertEqual(len(review_masks(ref,s,m)),1)
            (p/"masks/mask-01.png").write_bytes(b"bad")
            with self.assertRaises(ValueError):apply_masks(ref,s,m,p/"bad",confirmed=True)
    def test_official_binary_float_response(self):
        from vectorstudio.semantic_masks import normalize_model_masks
        a=np.zeros((3,100,100),np.float32);a[0,10:20,10:20]=1
        b=normalize_model_masks(a,(100,100))
        self.assertEqual(b.dtype,np.bool_);self.assertEqual(int(b.sum()),100)
        self.assertTrue(np.array_equal(normalize_model_masks(b,(100,100)),b))
        for invalid in (np.full_like(a,.5),np.full_like(a,np.nan),np.full_like(a,-1),a[:,::2]):
            with self.assertRaises(ValueError):normalize_model_masks(invalid,(100,100))
    def test_reject_invalid_and_far_masks(self):
        hint=np.zeros((100,100),bool);hint[10:30,10:30]=True
        far=np.zeros_like(hint);far[65:85,65:85]=True
        self.assertIsNone(choose_mask(far[None],np.array([.99]),hint))
        with self.assertRaises(ValueError):choose_mask(far[None].astype(float),np.array([.99]),hint)
if __name__=="__main__":unittest.main()
