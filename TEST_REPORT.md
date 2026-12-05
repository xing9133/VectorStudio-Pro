# Stage 1 test report

Run date: 2026-12-05, Linux x86-64, Python 3.12.16, direct and transitive runtime versions in `requirements-stage1.lock`. Benchmark timing uses one OpenBLAS/OMP thread and is illustrative, not a hardware guarantee.

## Upstream audit and tests

- Free-Svg pinned to `a4902ec2a2150330458008d68d925b36364679fd`; no checkout or origin changed.
- Original test suite: 31 discovered, 27 passed, 4 skipped for Windows/PowerShell. Includes upstream OCR and DrawingML automation, not a claim that VectorStudio implements those.
- Upstream is a script pipeline: `free-svg.py` traces geometry; `run_from_image.py` orchestrates tracing, optional OCR and exporter subprocesses; `prepare_ocr.py` handles separate text workflow; `draw_ppt_ooxml.py` writes native freeforms and text; Illustrator live scripts need the applicable desktop app. The current package imports the geometry core only.
- Original wrapper vs installed standalone tracer on upstream's public 600 × 400 self-test image: 31 editable geometry elements, zero raster nodes. Byte-identical PNG renders for the two SVGs using resvg. The fixture was not copied to the independent repository.

## Own tests
- Clean virtual environment: built and installed the wheel, passed pip check and 7/7 tests, then converted an actual PNG through the installed console entry point. Wheel inspection confirmed both license and acknowledgment files.

- Run `python -m unittest discover -s tests -v` from source after package installation. Cases cover the actual tracing API/entry point, no-clobber, corrupt/unsupported input, source hash and safe workflow, plus a Python socket audit guard. The operating system rejected ptrace, so no OS syscall audit is claimed.
- Run `python -m benchmarks.run --out results`. Re-render each SVG using resvg at the same canvas size. Compare RGB on white using mean absolute channel error (MAE, 0–255); also record pixels with maximum per-channel error above 32, editable SVG node count, byte count and elapsed seconds.
- The table below records the initial run; three original geometric fixtures × two presets, all accepted by strict SVG audit with zero raster nodes.

| Case | Preset | MAE | >32 pixel % | Editable nodes | Seconds |
|---|---|---:|---:|---:|---:|
| Flowchart PNG | style | 0.714 | 0.832 | 23 | 0.529 |
| Flowchart PNG | fidelity | 0.714 | 0.832 | 23 | 0.185 |
| Holes/strokes PNG | style | 0.359 | 0.662 | 3 | 0.125 |
| Holes/strokes PNG | fidelity | 0.232 | 0.420 | 436 | 0.175 |
| Flowchart JPEG | style | 1.607 | 1.034 | 23 | 2.686 |
| Flowchart JPEG | fidelity | 1.183 | 0.564 | 92 | 1.893 |

Smaller error does not guarantee better editability. For holes/strokes, fidelity added 433 nodes to slightly reduce MAE, so style remains the default. No broad fidelity claim from these small fixtures: no complex real-work diagram corpus, color-profile validation or human editability review yet. OCR text accuracy, Windows, PowerPoint and Illustrator acceptance are unverified for the independent product.

## GitHub CI: first run

[Run 47481784389](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47481784389) on `faa8d72`: Ubuntu install, tests and benchmark passed. Windows installed successfully and passed six engine/CLI tests, but the offline guard incorrectly blocked `socket.gethostname` (local hostname retrieval). Windows benchmark was skipped by CI after that failure. The guard now permits only this local lookup, still rejects other socket audit events, and explicitly checks that Python socket creation is rejected. This is Python audit coverage, not native network monitoring. 
## Stage 1 acceptance

[Run 47482534997](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47482534997) passed on exact PR head `fbe232c` on both GitHub-hosted Ubuntu and Windows. Each job passed installation, dependency validation, all seven tests, benchmark execution and metric artifact upload. PR #1 was merged as `68e7723`. Windows runner validation is for the Python engine, not an EXE or a physical Windows 10/11 desktop.

## Stage 2 desktop checkpoint

Linux local tests: nine passed; one display-dependent test skipped in the shell environment, which has no usable display. The desktop controller exercised real child-process traces for PNG and JPEG, loaded the SVG renders, saved SVGs whose hashes match the validation report, refused overwrite by default, verified original image bytes, and checked cancellation cleanup. GitHub CI now runs a real Tk-widget import/trace/preview/save smoke on Linux under a virtual display, in addition to controller tests on both operating systems. [Run 47483762924](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47483762924) passed at exact head `e0d8fec`: Ubuntu exercised the actual Tk single-image import/trace/preview/save GUI, and Windows passed engine and controller tests. The Windows hosted job did not exercise Tk widgets and this is not a Windows EXE test.

## Stage 2 queue checkpoint

Batch tests exercise PNG/JPEG conversion, corrupt-file isolation, duplicate-input removal, same-stem collision-safe naming, preservation of original and pre-existing files, and cancellation after a completed file. Added a two-file real Tk batch workflow test to Linux CI. [Run 47484488969](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47484488969) passed both Ubuntu GUI tests. Windows completed a real batch and cancellation, but one assertion compared two spellings (8.3 and long paths) of the same destination. The assertion now requires one actual file and verifies identity with samefile.

[Final Stage 2 CI, run 47484641958](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47484641958) passed on exact head `806b48d`: both real Linux Tk smoke tests and all eleven headless tests on Windows including batch and cancellation. The Stage 2 PR was merged as `c4d711b`. Windows Tk widgets, physical Windows desktops, and EXE packaging were not verified.

## V2.0 four-project checkpoint

- Exact prior Stage 2 snapshot `3fdc988`: 11 baseline tests passed in normal Linux headless mode; both skipped Tk tests were separately enabled and passed on an authenticated virtual display, for 13/13 in total. Tests exercised installed entry point, real single JPEG/PNG conversion and actual batch widgets. No modifier to existing engine or desktop files.
- Pinned `cell-su7free`: 43 core geometry/OCR/regression tests, 8 Tk tests, and 21 local HTTP/mock-AI/editor tests passed in the host validation. Actual app launch produced a Tk window. On `flowchart-01`, the CLI produced SVG with 74 geometry objects, PPTX with 74 native freeforms/no pictures, raster-free PDF, scene graph and quality report; not a demonstration of 74 semantic native preset shapes. The separate Tesseract test missed every exact English label in this image.
- Free-Svg: 27 original upstream tests passed with 4 platform skips; end-to-end Chinese case produced SVG with 3 editable correct labels, PPTX with 39 native objects. Illustrator dry-run only.
- Custom V2 benchmark: 30 originals, eight modes, **240/240** generated and parsed as non-raster SVG, source hashes unchanged. This is technical output validity, not fidelity or readiness acceptance. Two separate three-worker runs (180 + 60). See [metrics and protocol](BENCHMARK.md).
- Local native PowerPoint test: both professional repositories' provided cross-platform tests ran. The separate round-trip hole test and actual chain from both local engines into the preferred OOXML comparator exposed downstream feature incompatibility; details in [upstream audit](docs/V2_UPSTREAM_AUDIT.md).
- No Windows 10/11 EXE, PowerPoint COM, Illustrator live or real provider testing in this Linux checkpoint. Codex CLI capability remains blocked before model dispatch; no provider requests.

## Local OCR review preview

Four product-level simulated-input tests cover manual approval, literal glyph
retention, source binding, output non-overwrite and duplicate-ID rejection.
Separately ran the real pinned RapidOCR/Free-Svg scripts on the benchmark's
`hospital_zh-01.png`: three candidates, default export refused, then selectively
approved two and corrected one. The final editable SVG contained exactly
`入院评估` and `联合会诊（示例校订）`; `风险分层` was not emitted as live text.
Verified source hash and strict SVG geometry/bitmap audit. This is Linux CLI
evidence, not Windows desktop UI or native Office acceptance.

## Desktop OCR review checkpoint

- Linux authenticated Xvfb: three Tk tests pass (ordinary single-image PNG/JPEG
  UI and batch regressions, plus the new review dialog using a fixture adapter).
  The same new test separately passed with actual RapidOCR and a generated
  Chinese hospital diagram: default all unchecked, accept one row, real SVG
  preview, exact editable text, no raster nodes, no overwrite, unchanged source.
  Local headless suite: 15 passed, 3 Tk tests separately exercised.
- The independent, five-fixture controlled proof uses the same reviewed OCR
  pipeline on two mechanisms, one cell schematic, one signaling flow and one
  Chinese route map. Before review, 12/15 labels matched the references exactly.
  After review, 15/15 matched as native editable SVG text (including NF-κB,
  Ca²⁺ and a Unicode arrow) and all five SVGs had no bitmap nodes; source SHA
  unchanged in every case.
- Thirteen spot probes, including arrow tip/background, inhibition bar,
  compound-hole interior/ring, feedback line, color and overlap, passed the
  RGB delta threshold in [raw results](docs/v2-desktop-fidelity.json).
  Whole-image RGB MAE on the 0–255 scale ranged from 1.27 to 2.70.
  Spot checks and pixel averages do not certify exact geometry, whole-scene
  scientific meaning or standard editable connector semantics. Only selected
  synthetic cases were tested; complex layouts, missing detections and
  background damage near text need review. No real figure, Windows UI OCR,
  PowerPoint/Illustrator operation or desktop installer was accepted.
- Repeat the five-fixture proof with the V2 corpus generated as in BENCHMARK.md:
  `python -m benchmarks.v2_review_probe --corpus CORPUS --free-checkout FREE_CHECKOUT --free-home FREE_HOME --free-python FREE_PYTHON`.
  To exercise real Tk OCR, set `VECTORSTUDIO_GUI_TEST=1`,
  `VECTORSTUDIO_OCR_GUI_FIXTURE` to the generated hospital_zh-01.png,
  `VECTORSTUDIO_FREE_CHECKOUT` to the pinned checkout, and `FREE_SVG_HOME`
  to the installed runtime root, then run
  `python -m unittest discover -s tests -p test_desktop_gui.py -k test_ocr_widgets`.

## Native PPTX preview

Actual Linux use of the new CLI with pinned cell_su7 backend and separate
dependencies. Reopened native results as PPTX and exported them independently
via LibreOffice:

| Original diagram | Native shapes including text | Editable text boxes | Embedded media |
|---|---:|---:|---:|
| Compound ring, curve, transparency, rotated text | 6 | 2 | 0 |
| Synthetic Chinese hospital PNG → reviewed SVG | 39 | 3 | 0 |
| Compatible cell-su7free Precision SVG, no gradient | 75 | 0 | 0 |

At 720×360 the normalized ring's inner (195,130) was backdrop RGB
(253,240,220); outer (60,60) was red (211,69,83); blue curve (400,41) was
(36,87,136); overlap (330,220) differed from both ring and circle alone,
consistent with the native shape order. The closed ring is one DrawingML
freeform with two moveTo records; both labels are native text, and rotated
English text kept its 340° PowerPoint rotation. The text-sizing adjustment
kept the regular Chinese labels on one line in the same LibreOffice render.
The deliberately overlong approved label near the edge was blocked before
publication, not clipped or shortened. Width estimation and font-dependent
layout still require review.

First export on a copy for evaluation. Test the compound fixture with
`benchmarks/fixtures_pptx/compound_winding.svg` via the documented CLI. Actual
negative tests: nonzero→even-odd change, gradient, non-redundant crop, rounded
stroke style and overlong wide text all rejected without output or changes to
the source. Five unit tests exercise guarded feature rejection, source/output
safety, editable Unicode text, compound contour and shape-media/order checks and
wide-text edge behavior. Linux rendering is not Microsoft Office or native
Windows validation.

## Desktop native PPTX and controlled complex figures

- Local Linux, authenticated Tk virtual display: 4/4 tests with prepared
  cell_su7 and RapidOCR. Exercised both ordinary PNG trace + native desktop
  export and reviewed OCR + native desktop export, checked no embedded media
  and no overwrite. Regression includes original PNG/JPEG workflow and batch.
  Simulated incompatible input surfaced the exact reason without replacing
  the SVG snapshot. Headless suite: 21 passed, 4 display-gated.
- The prior preview's rejection of round stroke ends/joins was resolved:
  preserving native DrawingML caps and joins has a focused unit test and a
  LibreOffice rounded-line pixel test with max channel deviation ≤6 at four
  preselected inside/near-edge/outside samples. Dashed strokes and complex
  clip paths still reject; no automatic raster fallback.

Three original synthetic cases exercised direct vector export, raster trace and
a separate exact-label-only OCR review. Independent resvg and LibreOffice PNG
renders, 720 × 420, 0–255 whole-image RGB mean absolute error (lower is
better; not a measure of scientific fidelity):

| Drawing | Known vector text boxes | Direct SVG→PPTX RGB MAE | PNG→trace→PPTX RGB MAE | PNG→review→PPTX RGB MAE | Reviewed text exact |
|---|---:|---:|---:|---:|---:|
| SCI mechanism | 7 | 2.096 | 1.348 | 3.734 | 7/7 |
| Graphical abstract | 5 | 2.108 | 1.373 | 3.994 | 5/5 |
| Technical roadmap | 8 | 2.062 | 1.380 | 3.671 | 8/8 |

All three controlled raster cases exported native PPTX with no embedded
media. With approved text the files held 282, 242 and 244 objects respectively;
the direct vector reference decks held 25, 23 and 27. Thus native path
editability does not imply semantic grouping, aligned presets or movable
standard Office connectors. Across the direct reference figures, all 30
test pixels stayed within RGB channel deviation 6 at the selected locations
(including opposite arrow directions, inhibition, feedback, compound holes
and transparency). For PNG reconstruction, 28/30 stayed within 8; two tips
in the graphical abstract were shortened where the arrows cross panel
borders, with deviations 185/216. The issue appears with or without OCR,
so the result is **not** a near-1:1 reconstruction pass. The gradient
stress case was rejected rather than silently approximated.

Reproduce:
```sh
python -m benchmarks.pptx_fidelity_suite --out NEW_OUTPUT \
  --cell-checkout CELL_CHECKOUT --cell-python CELL_PYTHON \
  --free-checkout FREE_CHECKOUT --free-home FREE_HOME --free-python FREE_PYTHON
```
Requires separately prepared pinned runtimes, `soffice`, `pdftoppm`, and
the project Python dependencies. Raw observations:
[metrics](docs/v2-desktop-pptx-fidelity.json). These samples contain no
real research or patient data. No Microsoft PowerPoint/Windows desktop or
arbitrary corpus acceptance was tested. Next accuracy gate: preserve
edge-crossing arrows and contours, then group meaningful diagram objects;
known-vector native export alone is not sufficient.
