# Region-first reconstruction, first implementation

User-requested parallel workflow, not a replacement for default full-image
Cell Precision 64. Import original, confirm illustration, click 框选区域复刻,
drag a rectangle, optionally refine via polygon lasso, run Cell64 locally,
review the transparent preview, export standalone SVG or open independent
object editor. The crop does not depend on whole-image trace. Rectangle mode
retains all content inside the box. A lasso is a manually reviewed silhouette,
not semantic segmentation. The native group contains original trace paths and
a native vector clip of a binary pixel mask. The upstream Cell engine composites
RGBA on white and creates a background shape; nearest foreground RGB extension
outside the reviewed mask followed by native clipping avoids opaque white
rectangular output. Partial original alpha is composited on white and explicitly
reported; not an alpha-matting or hidden-structure recovery algorithm.
Clipped paths may extend beyond the visible silhouette; internal geometry
editing and PPTX clip fidelity need separate testing. No embedded bitmap.
No automatic OCR, SAM inference or whole-canvas replacement in this first
increment. Backend accepts a registered binary mask for subsequent SAM use.
Strict SVG audit, outside-alpha proof, explicit review and no-clobber save.
Real workflow tests nine fixed development contours from three archived
published figures, records foreground RGB error and tests native group
move/undo and standalone export. No expert semantic accuracy claim.

## Previous corpus status

Second-batch run 47838991415: five real publisher images traced in both
engines, one HTTP 404 (lysosomal-pathways; retained as failed retrieval).
Cell64 SSIM for the five was .98563, .96618, .97352, .95608, .98420;
three of six candidate jobs met the .97 gate. All ten actual SVGs passed
strict native audit and all five primary primitive edit probes passed.
Region-first work does not silently change full-image default behavior.

## R2–R3 local mask selection and correction

R1 real run 47841234423 passed nine objects and all move/undo/export tests;
foreground RGB MAE 0.978–4.071, no raster nodes or outside-mask alpha.
Latest prior full offline regression passed (47841440751).
R2 uses the official SAM box prompt on a bounded local context crop, no
prior full SVG required. Up to three distinct candidate masks are ranked
by model score and shown for explicit selection. Masks are clipped to the
user rectangle, reporting clipped pixels and boundary contact; enlarge the
box if necessary. No claim of automatic recognition or semantic completeness.
R3 allows direct add/remove binary foreground brush strokes, 1–64 source
pixel radius and up to 20 undo snapshots. Manual changes invalidate prior
SVG review. The trace remains Cell64 with native clipping. No automatic OCR
or network calls. Actual SAM corpus and desktop interaction still need
verification. Original in-place replacement remains separate.

The new separate region-first SAM workflow runs official pinned Tiny CPU on nine boxes, retains all candidate masks and previews, measures rough-contour IoU only as a diagnostic, traces the top-score candidate for test reproducibility and checks group movement/undo and strict standalone output. No human mask approval or semantic ground truth implied. A real Tk brush test covers add/remove/undo and confirmation; actual workflow results required.


## R4 registered in-place replacement

R2–R3 official workflow 47842848260 passed all nine real SAM box traces,
native movement/undo/export, and Tk brush tests. All traces had zero
raster nodes and outside-alpha pixels; M0/M1 had low model scores and
clipped predictions. Full offline regression 47842848412 passed.
R4 adds an editor entry: select explicit old root geometry, optionally
frame the source region, use the region-first dialog with SAM or manual
mask, review the local result, then review the original/cleared/replaced
canvas. Exact original coordinates and source color registration checked.
Native inverse clip wrappers retain each selected old path outside the
mask in its original paint position; locked residual wrappers prevent
accidental moves. The new independent native group is inserted above
the last selected path. Reject referenced geometry, visible protected
native text or other scientific groups intersecting the mask, and any
outside-mask pixel change. All unselected geometry remains unchanged.
One atomic undo. Original occluded background cannot be recovered;
unselected paths inside the mask may remain or be obscured; the user
must inspect the cleared and final previews. No blanket removal, no
semantic completeness guarantee. This is not yet actual published-image
replacement acceptance; synthetic fixture covers a shared path and
independent new-object movement. New regression results pending.

Real R4 acceptance reuses the exact first-run publisher/whole-trace bytes and the nine archived R1 local traces. Each case selects the earlier rough-polygon candidate group, tests exact-coordinate replacement, strict native audit, standalone export, independent movement and both undo transactions. Reports old cleared pixel counts, not the completeness of old removal. All failures retained. The synthetic shared-path test passed in the first R4 corpus job; real R4 and full regression still pending.


## R4 compatibility retry and R5 first connector fitter

R4 real run 47845439176 rejected all nine archived crops at asset import
because of Cell's inert data-structure-kind metadata. Strip only the
known internal classification fields before the unchanged strict asset
normalizer; preserve exact-coordinate render proof. Regression fixture
now includes this real metadata. Real R4 retry is necessary.

R5 first increment: select a single straight connector on the reference
image, then use 科研组件 → 框选连接符拟合. Estimate background from the
border, reject crowded/cropped/low-contrast regions, use the dominant
connected foreground and principal axis, estimate shaft width, ink color
and asymmetric endpoint spread. Propose native editable line or open arrow
using the existing connector dialog. User can change kind (including
inhibition), reverse direction, adjust endpoints, stroke and head; original
crop displayed for comparison. This is a heuristic suggestion, not semantic
recognition. Adds a new native connector without deleting old geometry.
Curved, filled-head, multi-segment arrows and automatic old-path replacement
are not yet supported. Synthetic horizontal/vertical/crowded cases added;
actual published arrow and full GUI validation remain pending.

## R4 verified and R5 filled connectors

At a5160b3 all eight workflows passed. R4 real run 47846289431 confirmed nine registered replacements, zero outside-mask changed pixels, native audit, independent movement, standalone export and exact undo. Clearing selected old geometry is not complete old-object removal; M0 cleared 672 of 2381 reviewed mask pixels. R5 adds filled_arrow as a single closed native path with editable connector metadata. Straight-arrow proposals compare rendered foreground overlap for open and filled candidates; only a sufficiently better filled candidate is suggested. User reviews direction. Synthetic tests added; real arrow corpus and curved/multi-segment connectors remain outstanding. No automatic old-path deletion or default OCR changes.

R5 simple-shape fitter estimates a uniform background, isolates a single solid-color connected foreground, compares native rect/ellipse/circle rendered binary overlap (minimum .94 IoU). The new editor entry previews source and candidate before confirmed undoable insertion. It does not erase old paths. Rejects crowded or clipped regions and multicolor interiors; no rotated ellipse, rounded rectangle, complex stroke or gradient support yet. Synthetic tests and Windows/Linux workflow added; actual results pending.


## R5.4–R7 guided mixed canvas

R5.3 scientific object workflow 47848368615 passed. R5.4 uses a
reviewed manually clicked polyline or quadratic Bézier path, with open
arrow or inhibition head aligned to the final tangent; control points
remain native path anchors. No automatic curved-path recognition.
R6 fits one human-confirmed text label from a source rectangle, or
runs optional local Tesseract on that region. It previews native text
and can either append it or call the existing explicit-path manual
replacement transaction. No whole-image OCR runs by default.
R7 starts a transparent registered canvas from the region-first dialog
and can repeatedly append approved object crops with unique IDs,
verified render registration and undo. Editor menus add shapes,
connectors and text on the same canvas. Later objects paint above older
ones; unselected areas stay transparent rather than being inferred.
GUI and real mixed-canvas acceptance still required.


## R8 real mixed acceptance

R5.4–R7 core full regression 47849604924 passed; integrated Windows/Linux
scientific-object workflow 47850218864 passed, including guided path,
native text and two-region append/undo tests. Actual full desktop
interaction still requires separate GUI testing.

R8 uses the pinned publisher images, whole-image Cell64 traces and
nine actual archived local traces for three new figures. Tests consecutive
assembly, independent movement/undo, registered whole-canvas replacement
and strict native SVG audit. The visually inspected sepsis figure adds
the actual Sepsis label and one horizontal gray arrow, and attempts
reviewed native text/arrow replacement on the full trace. Reports
before/after full-image fidelity, actual native text nodes, no raster
nodes and PPTX native preflight rejection or acceptance, not an actual
PPTX export. No automatic hidden background recovery. Partial canvas
assembly is not complete reproduction; original polygon annotations
are development examples, not expert semantic ground truth. Failures
are retained. Run results and final visual review remain required.

R8 adds actual Tk event tests for guided curve, native text and repeated append review reset. Hybrid imported straight connector is a generic native path after stripping its four internal metadata attributes; the standalone assembly version preserves parametric connector metadata. This is an explicit limitation of the current strict import path. No actual model or OCR call in GUI tests. The R8 run must still finish before reporting its pass count.


## Desktop simplification (user request)

Formal desktop exposes only Cell Precision 64 and Free-Svg fallback.
Remove redundant standalone AI entry, original drawing experiments,
Free-Svg-only batch UI, Codex doctor button, direct existing SVG export
button, duplicate OCR dialogs, and duplicate quality button. Keep
bound object recognition, region-first workflows, existing SVG/project
open, settings and native export. OCR and quality remain available
in the editor. Remove the AI core's original-generation toggle,
TT import, duplicate asset/edit routes and unrelated subscription UI.
Remove duplicate editor preview, named-set toolbar, grid controls,
duplicate appearance menu, old low-level split/curve/path repair
routes, SMILES, de novo component generation and dynamic-link creation
from formal desktop menus. Keep the native object editing, masking,
replacement, guided connector/shape/text, palette/property panel,
and library operations. Legacy backend/CLI and existing project
decoding are deliberately retained; this is product surface reduction,
not destructive deletion of old data or shared algorithms.
Tests still exercise retired services by direct calls for compatibility.
No EXE rebuild. New desktop visual and regression acceptance required.

Asset panel imports/public downloads are grouped into two menus; keep attribution export in the library, not the reconstruction toolbar. The compact desktop regression previously referred to the retired OCR button (47852806960); update it to require the actual region trace and object recognition buttons and test conditional Free-Svg presets. Do not reinstate obsolete controls.

## Performance and polish P1

User requested speed, stability, appearance before new features. Exact XML keyed one-frame SVG preview cache (8 MP bound, defensive copies); no reduced resolution or altered export. Reuse GUI thumbnails by immutable frame identity, overlay and requested size, coalesce Configure and scale callbacks, flush before selection, cancel pending callbacks on destruction. Update existing layer rows rather than rebuilding unchanged hierarchies, preserve expanded nodes. Prefer installed CJK UI fonts and compact neutral theme; fit editor window to screen. Unit tests check exact renderer call counts, mutable return isolation, direct XML edits, undo/redo, cache invalidation and idle cancellation. Actual wall-clock benchmark and screenshots still required; no EXE rebuild.

Performance benchmark compares 25 cache-evicted previews versus 25 warm-cache previews on the same pinned archived SCI SVGs; checks exact pixels and unchanged SVG, measures actual renderer counts and median timing. Timing is preview-only, not tracing speed or full UI latency; no universal time-ratio gate. The previous simplification visual workflow 47853405371 passed.

## P2–P5 focused optimization

P1 verified preview medians 51.58→2.24 ms, 47.75→2.40 ms, 75.90→3.75 ms on three archived real SCI images (47854885697), exact pixels. P2 caches up to 128 small hit lists by exact XML and tile/selection options; new points use existing native-alpha tests. P3 retains one SAM predictor per dialog; resets crop embeddings after inference, reloads on checkpoint file metadata/device/model change, clears on errors/close. Cell64 lossless temporary PNG compression level 1 and crop-before-RGBA conversion, no persistent subprocess or altered vectorization parameters. P4 bounds stderr/report reads and caches only valid worker results. P5 uses conservative system DPI awareness before Tk creation, screen-clamped windows and compact pane headers/status. Per-monitor DPI and packaged Windows verification outstanding. No EXE rebuild.

P2 actual picking benchmark on each pinned corpus figure compares repeated cold cache eviction vs warm query results at three fixed contour centers. P3 real official SAM Tiny CPU benchmark on stroke-autophagy compares three fresh loads vs one reused predictor, requires identical masks, model index and scores. Timing includes load and inference, not Cell64 tracing. No claim of speed until results return. P2–P5 visual workflow 47858715421 passed on both platforms; P2–P3 region trace 47858466148 and dense editing 47858466348 passed. Cell64 real object job passed, Free-Svg embedded old semantic extraction failure retained.
