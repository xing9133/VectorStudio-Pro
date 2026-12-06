# V3.5.32 reference-driven local repair

Focus on preservation of a high-quality reference, not invention of new art.

In AI drawing > SVG 局部精修, choose a saved editable SVG. Select contiguous
fragments and choose 语义组合 to preview a native SVG group. The complete
RGBA render must be pixel-exact before/after, and all previous editable
object IDs must remain. Confirm to create one undo checkpoint. This is
user-assisted semantic grouping, not automatic biological segmentation.

Choose one independent text-free root-level object/group, then 原图局部重建.
Select the original PNG/JPEG. The reference and SVG must have the identical
pixel canvas and a zero-origin, one-pixel-per-unit viewBox. The user must
confirm the reference is aligned and the crop contains only the intended
artwork, no text or other scientific objects. The crop is based on the actual
visible contribution plus selected padding; maximum 2 MP. The native
document must render white/transparent in the crop when the selection is
removed. Crowded/overlapping regions are deliberately refused. Referenced,
locked, special metadata-bearing or linked objects are refused.

Offline uses the existing Free-Svg fidelity tracer. Optional Codex uses
only the source crop and its traced draft, a separate bounded workspace
and the already authenticated guarded executor; explicit consent required.
No API-key environment variables, no automatic paid fallback, no full
figure transmission in this repair path. Actual live Codex quality is
unverified. The candidate must be static text-free vector geometry,
match the original crop viewport, and have safe local references. Imported
definitions are remapped to unique IDs, placed inside the replacement group.
The original top-level ID is preserved; obsolete child IDs are recorded in
the report and original retained in undo/history, not hidden in the output.

The gate compares white-composited local SSIM and RGB MAE using the existing
bounded proof metric. SSIM must not decrease (numerical tolerance only),
MAE must strictly improve. No unselected XML change or outside-crop RGBA
pixel change is permitted. No automatic acceptance: preview and confirm.
The numerical gate is deliberately conservative; it may reject a legitimate
semantic edit, and scores do not verify biological identity or aesthetics.
A crop containing other objects visible only in the reference can still
produce misleading artwork; users must inspect the reference and candidate.
This is not a general overlap-aware segmentation, OCR, gradient recovery,
or automatic scientific object recognition engine.

保存对比版本 writes a new directory with before.svg, candidate.svg,
before.png, candidate.png, report.json. It never overwrites an existing
version. Confirming applies the candidate to the current document with one
native undo checkpoint. The source SVG remains unchanged unless separately
edited elsewhere. Existing OCR, path editing, gradient reconstruction and
native connector tools are reused as separate operations, not claimed to
be automatically solved by crop repair.

The acceptance tests run the real offline tracer on a simple synthetic
reference, compare a controlled replacement, check isolation and undo,
and simulate the guarded Codex result. They do not establish complex SCI
figure quality, live model behavior, or Windows GUI/Office/Illustrator
compatibility. Proceed to real high-quality reference benchmark next;
defer further speculative feature growth.
