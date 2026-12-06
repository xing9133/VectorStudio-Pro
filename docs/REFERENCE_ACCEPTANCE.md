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
