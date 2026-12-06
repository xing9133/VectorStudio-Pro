# V3.5.33 reference acceptance

Reuse existing compare_runs and fusion full-resolution metrics, with explicit
reviewed pixel boxes and native label occurrence checks. Separate fidelity
of reconstruction from aesthetics of independent drawings. Do not score
TT Image or a separately authored SVG against another composition as if it
were a faithful trace. Do not infer scientific accuracy from SSIM.

Local source checkout:
    python -m vectorstudio.reference_acceptance reference.png --input-kind diagram --offline --output new-acceptance --pending Codex-direct --pending Codex-hybrid

Optional --candidate NAME path.svg (repeatable), --regions reviewed-boxes.json
(array of objects with name and [left,top,right,bottom] integer pixel box),
--labels reviewed-labels.json (array of exact expected live label strings).
Only measured, validated raster-free SVGs of the original dimensions receive
metrics. Pending and failed methods have no invented metrics. All comparison
outputs remain local; no automatic model call or upload. The 0.97 global SSIM
threshold is a challenge target, not publication certification. Editor
reopening and counts are not proof of independent semantic biological
objects or correct arrows. Human editing tests and real Office/Illustrator
verification remain mandatory.

The CI fixture is the existing published 550x332 web rendition from Moraes
et al. (2021), Pharmaceuticals 14(5), 416, Fig. 2, doi:10.3390/ph14050416,
declared CC BY 4.0 in the existing benchmark. It is not a ChatGPT-generated
reference. CI uses the two local Free-Svg presets and records Codex modes as
pending. New user-generated high-resolution references must be evaluated
locally unless separately authorized for repository upload.

Output includes reference PNG, actual offline SVGs (when requested),
candidate PNGs, heatmaps, comparison sheet and JSON. Reference and candidate
hashes are checked during measurement. No API charges. A high-quality
ChatGPT reference with actual Codex-direct and hybrid outputs remains
necessary for end-to-end V3.5.33 acceptance.

## Expanded offline comparison and native-resolution source gate

Provide a prepared pinned Cell checkout and Python interpreter to measure the
32-color precision, 64-color precision, and contour modes individually in the
same report (in addition to Free-Svg style/fidelity):

    python -m vectorstudio.reference_acceptance reference.png --input-kind diagram --offline --cell-checkout CELL_CHECKOUT --cell-python CELL_PYTHON --output all-offline --pending Codex-direct --pending Codex-hybrid

The highres-reference workflow attempts the actual original Fig. 2 asset
from PMC8147235 via the PMC open-access package, records its SHA-256 and native
dimensions, and rejects files below 1200 pixels wide. It never enlarges a
low-resolution preview. Retrieval and native dimensions must be confirmed
from the actual workflow result; the public figure is a supplementary test,
not a ChatGPT-generated high-quality reference.

End-to-end user acceptance remains: compare the original and each SVG at
identical native dimensions, inspect the full-size render and important
reviewed local regions, edit at least one reviewed scientific label and
one reviewed biological object independently, undo and reopen, then test
native PowerPoint and Illustrator editability. An unmeasured provider,
OCR text count or successful build does not satisfy these gates. Keep
unpublished source files and paid model calls local and explicitly authorized.
