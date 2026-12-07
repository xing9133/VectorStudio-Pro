# Scientific object editing — V3.5.36 initial increment

- Canvas hits expand manually named logical sets by default; deep path mode bypasses expansion.
- Confirm reviewed root selection as one named SVG group only if full-frame RGBA rendering is identical. Noncontiguous members are tried conservatively; no forced regrouping.
- Export selected roots as tightly cropped transparent native SVG, with definitions, strict SVG audit, and pixel-exact crop check. Existing files are not overwritten.
- A confirmed root group uses existing transform, clipboard, delete, and asset replacement features.
- Tests added for synthetic noncontiguous set selection, promotion, export, duplication, movement, deletion and partial-set rejection.
- Not yet verified on a real complex Cell Precision image. Automatic complete object detection, nested cells and overlapping/occluded anatomy, path ownership splitting, and real model acceptance remain open. No claim of completeness from pixel equality. EXE packaging remains paused.


## V3.5.37–38 initial editor integration

The existing AI bounding-box proposal may locate the object; in the editor choose
Precision → contour extraction, trace the contour over the current vector preview,
then inspect the original, isolated, and removed views before applying a candidate.
This is manual contour review, not a new automatic AI or SAM integration.
A neutral Graphics wrapper may be flattened on a trial copy only if pixel exact.
Undo restores the original wrapper and painter order. Stale proposals are rejected.
Objects are marked candidate, never certified complete by the grouping algorithm.


## V3.5.39–40 first nested editing increment

Manual contour extraction now uses the existing precise footprint mode as well
as conservative disconnected polygon splitting. This does not cut continuous
cross-object paths. Enter/leave group scope selects immediate child groups
without accidentally selecting the entire cell; deep path mode remains available.
Reviewed/candidate scientific parent groups support sibling promotion, nested
copy/paste, duplicate, delete, and standalone SVG export with retained affine
ancestors. Non-neutral parent presentation, mixed-level selections and locked
objects are rejected. Nested asset replacement and fully automatic hierarchical
recognition are not implemented here. Regression fixtures are synthetic.


## V3.5.41–42 replacement and local collection increment

Nested replacement now supports neutral scientific ancestor groups, converts a
world-axis-aligned placement into local coordinates, retains the old object
hidden in the same parent, and checks all changed pixels against the selected
visible bounding box. This is proportional fitting, not automatic orientation
recognition or reconstruction of occluded anatomy. The reviewed preview must
match the applied transaction after link synchronization.

The object menu also accepts a local SVG for replacement and collects audited
standalone native SVG selections into AssetHub, with explicit source/permission
records, inherited attribution, exact content deduplication, thumbnail and
favorite marking. The ordinary safe asset subset and its size limits apply;
unsupported effects, metadata and references are rejected rather than rasterized.
The library is local, not a cloud upload. The new tests use synthetic fixtures.


## V3.5.43 real-source acceptance increment

The upstream aka-num/cell-su7free repository currently returns 404 via the
accessible GitHub API, and prior CI logs show a clone authentication failure.
Its status/cause is unknown. Existing Cell acceptance is retained, not silently
substituted. A new independent workflow downloads the already used licensed
published figure (Moraes et al., Pharmaceuticals 2021, figure 2), reconstructs
with the embedded Free-Svg candidates, and tests the prior manually located
development contour. The source hash, full-resolution SSIM, grouping, isolation,
removal and seven editing operations are reported separately. The actual SVG
and diagnostic renders are artifacts. A failed extraction or operation is
reported as incomplete, not an acceptance pass. The contour is not independent
ground truth and no semantic completeness or general accuracy is claimed.
Run locally with `python -m benchmarks.real_objects --reference original.png
--svg existing-registered.svg --output real-object-results` to inspect an
existing authorized reconstruction; the supplied SVG engine is unverified.
No EXE packaging. A full multi-object held-out real-image evaluation remains open.


## Cell upstream recovery (V3.5.43)

The user-supplied archive contains the original Git object at exactly the
previous PIN, version 4.2.1, MIT license. A source-only snapshot was generated
using git archive of that commit (58 tracked files; no .git history/config).
The recovery module verifies both the exact ZIP SHA-256 and the canonical
SHA-256 of every tracked file before running the source. Existing Git checkout
verification is unchanged. Restore using:

    python -m vectorstudio.cell_recovery third_party/cell-su7free-7924492-clean.zip /path/to/new/cell-su7free

Set the existing local Cell runtime checkout to that extracted folder, with
a separate Python interpreter containing requirements.txt. The two primary
CI workflows prefer the verified archive at the above repository-relative
path, falling back to their old clone only when the archive is absent.
The ZIP is not yet in the repository; upload the source-only ZIP (not the
original backup containing Git history) after reviewing redistribution rights.
Do not claim restored CI until the archive is present and tests pass.


### Restored Cell Precision 64 comparison

The uploaded archive on main has the expected Git blob
1765e307736edc0e254186d6e7d1603203442f51 (183037 bytes). The embedded-engine
published-figure run at commit c6d0e7f measured full-resolution RGB SSIM
0.9600230866853388; the target contour was unresolved ("no contained supported
vector paths"), so no downstream operation was tested. The independent benchmark
now compares that baseline with the restored Cell Precision 64 in separate
jobs, same publisher bytes and development contour. No automatic semantic
recognition or completeness claim is made. Both jobs publish diagnostic
artifacts even on failure. Local references supplied by the user remain
explicitly separate from the pinned publisher source.


### Real result and local ownership refinement

At 3f5e47c, restored Cell Precision 64 produced SSIM 0.9783034 on the
published 550x332 source, 345 native vector elements, zero raster nodes.
The contour candidate contains 21 elements, all seven operation checks pass,
but deletion changes only 273/1384 contour pixels (19.725%). This is not an
object completeness score. Embedded Free-Svg remains unresolved. The next
increment separates disconnected components individually near the contour
rather than bundling same-color fragments by bounding-box membership. It also
tries up to 16 high-overlap plain polygon paths for exact cuts (>=75% isolated
footprint inside, excluding low-overlap/background candidates). Both isolated
and full-frame RGBA equality and no deletion outside the reviewed mask remain
mandatory. The old candidate is retained unless the new visible-change count
is higher. The report logs baseline and enhanced coverage and actual click
sample successes; no claim of automatic or complete extraction. The new
synthetic regression isolates a component inside a concave contour.


### Multi-object development validation

At db5684e, the Cell Precision 64 candidate improved from 273 to 1332 of
1384 contour pixels changed on removal (96.2428%), with 378 editable vector
elements, zero changed pixels outside the contour, 12/12 sampled topmost
clicks, and all seven operation checks. No exact cuts were needed; the
improvement came from local disconnected components. Embedded Free-Svg remains
unresolved. The actual artifact was visually inspected: the isolated candidate
retains the mitochondrial glyph, but completeness is not established.

A new pinned manifest adds five visually located development contours on the
same published illustration (IL-23R, GLUT1, P2X7R, NMDAR and radial NLRP3
inflammasome glyphs). These are approximate glyph-only contours, not expert
segmentation annotations and not an independent held-out source. Each candidate
starts from a fresh baseline document; independent tests do not establish
simultaneous object separation or automatic recognition. The workflow retains
per-object unresolved and failure records rather than dropping them. The editor
and benchmark now show the orange unchanged-area overlay, explicitly diagnostic
rather than semantic residual truth. No SAM model execution is claimed.


### Same-canvas batch and vector eraser increment

Six independently tested Cell Precision 64 glyph candidates passed 42/42
operation checks at c39bc57, with contour visible-change fractions ranging
from 44.69% to 96.24%. This does not establish complete object recognition.
The new batch transaction plans disjoint contours on the same native SVG,
retains previous object subtrees and native text, records unresolved candidates,
checks each final group's removal outside its contour, and undoes as a unit.
The real benchmark now checks all six same-canvas deletion operations too.

A selected-path lasso eraser (精修 → 矢量橡皮擦) offers a practical alternative
to increasingly aggressive automatic extraction. Select only the residual
plain polygon paths or rectangles, draw the contour, review before/after,
and confirm. Native path difference removes only the inside portion, with
no bitmap or white paint overlay. Existing underlying geometry can show
through; missing/occluded background is not reconstructed. Root or neutral
scientific parent coordinates are supported; unsupported curves, referenced,
locked, grouped or complex paint paths are rejected. Full RGBA changes outside
the lasso are forbidden. Undo restores the original. A brush-style freehand
UI, arbitrary Bezier/gradient geometry and eraser-assisted real-source
evaluation remain open.


### Freehand erasing and manual background patch

At 7d1fef0 the same-canvas six-group Cell Precision 64 development benchmark
passes, with zero outside-contour deletion changes and all other groups
preserved; focused Windows/Linux and full regression pass. Embedded Free-Svg
remains unresolved.

The next increment adds a single-stroke freehand eraser (radius 1–64 native
pixels, at most 256 samples). Round caps and segment sweeps are polygon unions;
subtract the resulting shape from explicitly selected flat geometry, retain
the SVG path and gate against its rendered brush footprint. The preview is
confirmed before editing. A separate manual background patch is inserted above
a selected root-level background shape, below existing later layers, with an
explicit solid color or horizontal two-color SVG gradient. It refuses an
anchor above protected scientific groups or native text. It is an editable
visual patch, not a recovery of missing biological structure. Other layers
remain structurally unchanged; translucent foreground colors may naturally
change where their background is modified. Both operations have undo and
synthetic regression coverage. Real-source brush/patch and GUI interaction
validation still required. No automatic color sampling, arbitrary curved
paths, or continuous multi-stroke painting is claimed.


### Native text visibility and Cell Precision 64 OCR acceptance

At 5fb99e9, freehand eraser/background patch focused tests and complete
regression passed. Direct Cell Precision 64 tracing still outlines letters
as geometry; the earlier 0.978303 SSIM result had no native text. OCR is a
distinct reviewed restoration workflow. The main OCR preview now enables
font fitting and outside-mask protection of the intermediate raster (not an
exact guarantee for the final retraced SVG). The output audit separately
counts approved rows, visible editable exact matches, missing/mismatching
rows and unapproved rows; no claim is made about undetected source labels.
The editor displays visible editable/native counts and warns that path
glyphs are not counted. The published-figure benchmark adds an explicit
Cell Precision 64 protected OCR mode with native edit/undo verification.
Raw OCR test-only approvals are not expert transcription verification.
No automatic biology/Greek-letter correction is done.


### V3.5.46 local outlined-text replacement

A direct Cell Precision 64 SVG need not undergo full OCR/retracing to correct
a few labels. The editor's 局部换字 action uses the explicitly selected
polygon paths and reviewed rectangular label region. The selected path
difference preserves any shared geometry outside the box, then adds a plain
native text node using a chosen font/color/weight and a measured fitting
rectangle. The three-panel original/cleared/new-label preview requires
confirmation. Both clearing and final replacement reject any changed pixel
outside the box; existing unselected nodes are preserved, undo is atomic.
No automatic glyph detection, font identification or occluded-background
recovery is claimed. Unsupported shapes or excessive text fail closed.
Synthetic tests cover a shared old-glyph/arrow path, existing editable text,
and preservation of a previously grouped cell. The previous dense GUI test
is updated to assert the new explicit native-text counter instead of the
retired wording. Real published figure manual correction is still pending.


### Eyedropper follow-up to V3.5.46

The user can sample a visible opaque composite pixel or an optional 3x3
median around it, with a warning for mixed neighborhoods, then confirm
the sampled color in the existing background patch dialog. The crop includes
24 surrounding pixels. This is not a hidden-background reconstruction or
automatic gradient estimation. The patch remains native vector and uses
the existing preview/undo/outside-pixel gate. New tests check sampling,
mixed/transparent cases and the patch roundtrip. The OCR GUI mock now
accepts the new protected preview keywords and acknowledges the intentionally
incomplete-text save warning. Actual workflow results remain required.


### V3.5.47 remaining precision tools

At 776a976 all six triggered workflows passed, including the eyedropper
and updated protected OCR GUI regression. The next increment adds a
multi-stroke brush: at most 16 independent strokes, 512 total sampled
points, radius stored per stroke, [ / ] changes the next brush size,
Ctrl+Z inside the picker retracts the most recent stroke. Geometry uses
one union of separate sweeps with no bridge between strokes. The final
preview includes the full affected footprint, and applying is one undo
transaction. Two-point sampled gradient patches use explicit opaque
composite sample colors and native user-space gradient endpoints; this
is user-directed visual repair, not automatic recovery of hidden anatomy.
Tests exercise independent brush footprints, preserved unselected geometry,
undo, gradient direction, and real Tk dialog construction and callbacks.
The new tests must pass before stage completion. Actual published-figure
manual retouch evaluation is still outstanding.


### V3.5.48 official SAM CPU validation

The previous SAM adapter was exercised with a fake predictor. This increment
fixes missing reference-image import in mask review, uses a per-mask
conservative/local-component comparison, preserves earlier reviewed groups
and text, and marks groups as editable candidates. Reviewed AI polygons
also use the same-canvas enhanced batch planner. The new separate Linux
CPU workflow installs official SAM 2.1 tiny, disables CUDA extension
building, records checkpoint SHA256 and upstream commit, and reconstructs
the same pinned published image with Cell Precision 64. Six manual
development polygons are the prompts; actual model execution does not
establish automatic semantic recognition or biological ground-truth IoU.
Candidate masks, overlays, unresolved rows, extraction coverage, native
export/deletion/undo diagnostics and CPU time are recorded. No paid
model calls, no weights bundled with desktop, no GPU required by the
test. The official runtime remains optional. Real workflow results are
required before claiming actual model validation.


### Official SAM response compatibility

The first official CPU run (47764426384) installed and loaded SAM 2.1
and called prediction, but rejected the returned mask before grouping.
The pinned upstream predictor explicitly casts its thresholded output
to floating point; the earlier fake predictor returned bool. The adapter
now requests return_logits=False, validates shape, and accepts only
finite, exactly binary numeric 0/1 values or bool. It records raw mask
dtype and shape; arbitrary probability/logit arrays are rejected rather
than silently thresholded. A writable RGB image copy also avoids the
PyTorch readonly-array warning. The test predictor now reproduces the
official float32 contract. The CI checkpoint digest is fixed to the
previous successfully downloaded official URL's observed SHA256 (not a
separately published vendor checksum). Actual model retry and native
grouping metrics remain necessary; no segmentation accuracy claim.


### V3.5.48 real CPU result and dense mask retry

At ff6da0f the official SAM 2.1 Tiny CPU run returned six accepted masks
from six manual prompts in 5.46 seconds including model loading. All six
native candidate groups, 72/72 sampled clicks, independent export/delete/
undo and outside-mask pixel proofs passed. Grouping was pixel exact.
The mask-specific visible-change fractions were 92.42%, 92.66%, 87.82%,
94.92%, 99.24%, and 52.99% (NLRP3). These are not expert mask IoUs or
biological completeness; comparison with polygon coverage uses different
denominators. All five triggered workflows passed.

The NLRP3 run had 535 crossing candidates but exhausted the 160 isolated
footprint test cap. This increment records skipped candidates and render
work, and retries a dense mask with up to 1000 candidate checks only if
coverage is below 85% and the prior local-component pass exhausted its
budget. Total isolated render work is capped at 48 MP per pass. Retains
the previous result unless a higher visible-change count passes the
same full-pixel, outside-mask and protected-group checks. No mask dilation,
forced cutting or altered denominator. The real benchmark reports
same-mask 160-budget and retry outcomes separately and requires every
prompted object's click/export/delete/undo checks. A synthetic two-circle
test verifies a small cap skips a later component and the higher cap
recovers it without changing the rendered canvas. Official real retry
and regression results remain pending. Automatic AI object naming and
held-out complex figures are still unverified.


### External vision reply and localization evaluation

At 930f4e1 the official SAM retry raised NLRP3 same-mask visible-change
coverage from 789/1489 to 1316/1489 with 535 footprint tests. All six groups
and 72 sampled clicks passed; the six-object mean coverage was 92.57%.
The Cell Precision 64 real-object job passed; embedded Free-Svg failed.

The external JSON import accepts the same strictly validated normalized
polygon schema as Codex/DeepSeek, binds the exact reference and SVG hashes,
requires review and never transmits files or calls a paid model. The GUI
exposes a copyable prompt and a local JSON import. Imported provenance
is not proof of an actual model call. The independent semantic evaluation
CLI compares unique spatial matches at IoU >=0.5 against the fixed six
development target contours. Label correctness requires human review;
unmatched proposals are not necessarily false positives, since only six
objects are annotated. The source must be the exact original publisher
JPEG, not its re-encoded PNG. Example:

    python -m vectorstudio.semantic_evaluation original.jpg baseline.svg benchmarks/real_object_regions.json --provider codex --consent --output ai-loc-results

Alternatively use --reply response.json without a network call. No actual
remote AI request was performed in this increment. Real model naming,
unseen-image generalization and GUI interaction still require validation.
