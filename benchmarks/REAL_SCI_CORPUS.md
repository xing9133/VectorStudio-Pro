# V3.5.50 first multi-publication acceptance batch

User-prioritized over V3.5.49. Six fixed candidate publisher web figures
from five papers, one existing development baseline, five new figures.
The article-level CC BY license and figure captions were inspected; verify
figure-specific third-party restrictions before reuse or distribution.
The new publisher asset URLs follow the publisher naming scheme; only the
clinical flow and old baseline delivery were previously confirmed.
Failed retrieval stays in the denominator. First-run new-file digests are
observations, not pre-pinned source validation; freeze verified bytes for
later reruns. Same nominal 550px publisher web rendition, not print resolution.

Run matrix independently, no fail-fast. Compare Cell Precision 64 and
embedded Free-Svg on the same decoded source; record full-resolution SSIM,
RGB metrics, strict vector audit, count and size, elapsed time, rendered
preview and heatmap. Primary visual gate SSIM >=0.97 and zero raster nodes.
Native geometry edit/undo is a primitive smoke check only. The OCR mode
runs protected Cell64 with raw test-only approved OCR; records detected
row recovery and one text edit/undo, not source transcription accuracy.
Original source label counts, semantic contours and full object operations
on new images still require manual annotation. No OCR approval for publication.
No actual paid AI calls or automatic object naming in this batch.
No requirement to pass embedded engine; its failures are recorded.

No claim of stage completion until real outputs are retrieved and inspected,
then extend to higher-resolution images, independent annotations, graphical
abstracts and multi-journal examples, native object editing and local retouch
checks. All original art and reconstructions are diagnostic, not new research
figures. Prior V3.5.49 tasks remain open.


## First run artifact recovery (47832283093)

All six sources downloaded and all 18 SVG/PNG pairs existed in the six
uploaded artifacts. All jobs failed during reporting because the
full_resolution_metrics return key is full_resolution_rgb_ssim, not ssim.
The five new publisher payload digests and all canvas dimensions are now
pinned to the observed first-run originals. A regression test covers both
passing and failing full-resolution gates.

Independent rescore of the actual archived rendered PNGs (white RGB,
skimage SSIM 7x7, no scaling) gave:

| Figure | Cell64 | Embedded | Cell64+OCR | native OCR text |
|---|---:|---:|---:|---:|
| baseline | .97830 | .96002 | .95032 | 37 |
| stroke-autophagy | .98229 | .95103 | .91172 | 71 |
| stroke-prisma | .99505 | .95831 | .91141 | 32 |
| ipf-fibroblast | .96899 | .93830 | .90252 | 40 |
| sepsis-aki | .96047 | .93489 | .88221 | 18 |
| clinical-flow | .99974 | .95376 | .86962 | 22 |

Cell64 meets the visual SSIM threshold on four of six; embedded and
OCR modes meet it on none. All 18 SVGs have zero image/feImage elements
by XML inspection; the complete strict audit and edit/undo test were
not recorded due to the reporting exception and must run again.
The raw OCR outputs contain 220 native text nodes whose IDs and literal
content match detected rows; this is not source transcription accuracy
or verified editability. The visual comparison showed conspicuous OCR
mistakes including a repeated M-like label over the IPF DNA helix.
Do not recommend automatic full-image OCR by default for high-fidelity
work. This first batch consists solely of 550px publisher previews;
no high-resolution, full object, PPTX or broad accuracy acceptance yet.


## Default desktop workflow decision

The user explicitly chose Cell Precision 64 → independent object recognition
→ manual local retouch → native export. The primary desktop engine now
defaults to Cell64 even if not configured. Missing runtime prompts
configuration; Free-Svg is an explicit selection. Successful traces enable
a current-result object recognition button, binding a temporary registered
reference/trace snapshot without asking the user to select files again.
No remote inference or OCR starts automatically. The semantic workspace
still requires separate approval, optional SAM installation and candidate
review. The local editor promotes manual label replacement, while full-image
OCR stays optional. GUI regression exercises an explicitly selected
Free-Svg fallback and the bound snapshot lifecycle.

Corrected run 47833974838: four of six passed the primary visual gate and
native primitive and OCR edit/undo. Sepsis-AKI was measured and failed the
0.97 visual gate; IPF publisher retrieval did not match its pinned digest.
The five measured cases had strict vector audit PASS and zero raster nodes
in all three modes, and passed the primitive and OCR edit/undo checks.
The first-run IPF result remains 0.96899 but is not a successful second-run
reproduction. The corpus accepts a local exact original via --local-source
and reports received/expected digests for mismatches; never repin silently.
New default GUI and source changes still require regression verification.


## V3.5.50.2 first object-level expansion

Three of the first-batch actual source figures were visually inspected
and nine rough development contours added (brain and microglia, two
receptor glyphs and a pathway node, bacterial cluster, kidneys and a
workflow node). The existing first-run Cell64 SVG bytes and publisher
payloads are SHA256-pinned, retrieved from run 47832283093 artifacts
rather than relying on a changing CDN. If artifacts expire, the job fails
rather than replacing the source. For each object run the existing seven
operation diagnostic and attempt same-canvas grouping. Correct source
attribution is passed to the local collection test. Contours may include
nearby connected paths and are not expert completeness truth. This batch
does not yet run SAM on these new images or test ten unique figures.


## V3.5.50.2 first object results and official SAM expansion

Run 47835603962 passed all three jobs: 9/9 candidate groups, 63/63
operation checks and 3/3 same-canvas grouping/delete checks. Sampled
topmost hits were 104/108 (not 108/108; old diagnostic passes if at least
one hit). Original polygon visible-change fractions were brain 79.60%,
M0 28.22%, M1 41.73%, TGF-beta receptor 52.60%, Fas 72.88%, Caveolin-1
78.36%, bacteria 66.07%, kidneys 84.32%, tissue swelling 84.75%.
These figures demonstrate partial object editing, not complete cells.
The default desktop workflow commit bf602e6 passed full Windows/Linux,
PPTX and vector PDF regression (47835143793).

The new three-job official SAM2.1 Tiny CPU workflow reuses the exact first
run archived source and SVG, the pinned model/weights, and the same nine
manual development polygons. Reports both predicted-mask visible-change
coverage and change INSIDE the original polygon (fixed denominator);
records changes outside that original polygon separately, not as a
verified biological false positive. No masks are silently cropped.
Each grouped candidate gets delete, strict 12/12 sampled topmost click,
move/scale, duplicate/delete and native standalone export checks.
Every test starts from the immutable grouped SVG. Unresolved prompts
and operation failures stay in the denominator. No claim of semantic
accuracy or actual SAM success until workflow results are available.
