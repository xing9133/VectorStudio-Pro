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

## Stage 3: reviewed text checkpoint

Local Linux with Tesseract 5.5.0: 17 tests discovered, 15 passed, and the two display-dependent GUI tests skipped in the headless shell. The real OCR test generated a bilingual high-contrast input, recognized the simplified Chinese and English labels, manually corrected a recognized string in the draft manifest, and checked that SVG exported native text with no source-byte changes. This is a smoke on a controlled fixture, not a real-world OCR accuracy estimate. The first run exposed that a custom data-only directory lacks Tesseract's named TSV config; the adapter now requests the TSV renderer explicitly, and the test passed with only the two traineddata files installed there.

Local models (test-only, separate from repository) used [tessdata_fast 4.1.0](https://github.com/tesseract-ocr/tessdata_fast/tree/65727574dfcd264acbb0c3e07860e4e9e9b22185):
- chi_sim.traineddata SHA-256: a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730
- eng.traineddata SHA-256: 7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2

The Linux runner is configured to exercise real bilingual OCR with separately installed distribution packages. Windows CI exercises the manifest/source guards and text export only. [Exact-head run 47485459444](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47485459444) passed Linux real bilingual CLI and Tk single/batch smoke; Windows manifest/export and controller passed, with real Tesseract and widget tests skipped there.

## Stage 3 desktop review checkpoint

Local Linux, with real bilingual CLI OCR: 18 discovered, 15 passed, three GUI tests skipped for no display. Added a Linux Xvfb test that drives actual OCR, review, bounding-box highlight, correction/removal, SVG native text export, source integrity and no-clobber. Exact head `62ec33e`, [run 47486520366](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47486520366): Linux Xvfb really executed and passed the OCR review test (verified job log) plus prior desktop and CLI coverage; Windows manifest/controller passed, but Windows GUI and Tesseract were skipped.

## Stage 3 solid shape candidates

Four local CLI tests include PNG and JPEG, real independent SVG rendering, native rect/circle/ellipse nodes, geometry within 2 px and interior color error at most 3 channel levels on those controlled fixtures. Tests also check unchanged source, output no-clobber, transparent sources, and rejection of hollow shapes, triangles, rounded rectangles, touching colors, edge-touching objects and nonuniform borders. No real-world accuracy claim. [Exact head run 47487442895](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47487442895) verified all four shape tests on Linux and Windows (checked both job logs).

## Stage 3 closed outlines

Local PNG and JPEG tests also exercise isolated uniform strokes exported as native rectangle, circle and ellipse, checking rendered transparent interiors, independent stroke locations, widths and unchanged input bytes. Broken outlines, asymmetrical holes and components with two holes are not accepted. Exact head `73f961d` passed on [Linux and Windows](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47488730220); both job logs actually ran the new outline test.

## Stage 3 straight line and single-head arrow candidates

Local automated CLI test decodes actual PNG and JPEG fixtures, exports two editable SVG lines and four editable arrow polygons (each cardinal direction), and uses an independent renderer to check each tip, shaft and negative locations. Crossed, attached and interrupted strokes, short text and symmetric double arrows are not accepted in the fixture. Source bytes are compared before and after. These are conservative suggestions, not automatic matching to endpoints or a broad accuracy estimate. Exact-head [run 47490290234](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47490290234) passed this test on Linux and Windows; verified both job logs.

## Stage 3 connector relationship candidates

The PNG/JPEG tests verify that unique facing line/arrow endpoints link to the intended shape IDs and preserve their rendered gaps. Additional fixtures verify that nested competing candidates and non-facing corners do not create links. The source is unchanged. Stage 3 does not infer links for touching, bent or diagonal lines, and does not reattach them when moving shapes. Exact [connector run 47491125635](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47491125635) passed all three new connector tests on Linux and Windows; confirmed from both logs.

## Published-diagram baseline (not an acceptance pass)

See [methodology, sources and results](benchmarks/PUBLISHED_DIAGRAMS.md). Two actual published diagrams were measured: 0/23 native objects, 0/8 visible endpoint links and 4/12 whole-image OCR phrases. Visual-only trace RGB MAE was 0.887 and 0.120. A separate manual-region diagnostic recognized 12/12 annotated phrases; the regions were provided by a person, not detected. This is evidence for improving the workflow, not a general accuracy estimate.

## Stage 3 supported region OCR

Local tests run actual Tesseract 5 on two bounded Chinese/English blocks, exclude a third label, verify original-coordinate boxes, refuse unreviewed export, verify native reviewed SVG and unchanged input. Validation rejects overlap, out-of-image coordinates and over-limit requests. The published benchmark reruns the 12 annotated regions through the supported region API, not a direct Tesseract probe. The Tk drag interaction is covered by a new cloud Xvfb case; local shell has no display and the new widget case is pending there. Windows native OCR/GUI and EXE are not claimed.

[Run 47494325339](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47494325339) on `7b398d4` passed actual Linux bilingual CLI region OCR and real Tk drag selection (verified both named tests in logs); both Linux and Windows jobs passed. Windows native Tk/Tesseract/EXE not tested.

## Colored workflow nodes

Local PNG/JPEG regression confirms rounded nodes/diamonds with text and touching lines recover as editable filled and stroked shapes, independently re-rendered. Broken outlines and a non-diamond parallelogram remain rejected in the test. On the two pinned published diagrams, structured object matches improved from 0/23 to 8/23 (6/11 and 2/12); real links remain 0/8. No hospital data used. New commit cross-platform CI pending.

[Run 47495689672](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47495689672) passed the colored workflow node regression on both Linux and Windows; confirmed named test in both logs.

## Straight attached hollow-head arrows

Local PNG/JPEG fixtures test both connection directions, verify a transparent arrowhead interior and independent rendering, and reject a T-junction. No source edits. The published benchmark found five of five Lamp arrow links, giving 11/11 objects and 5/5 links on Lamp; FlowChart remains 2/12 and 0/3. Total 13/23 objects and 5/8 links on these two development inputs. New API head cloud verification pending.

[Run 47498043838](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47498043838) on `cd10403` passed Linux and Windows; explicitly confirmed the attached-arrow test in both logs.

## Structured-only composition

Local CLI tests compose reviewed SVG text with native shape candidates and directed IDs from the same source, reject unreviewed/mismatched input and missing shapes, verify source bytes and no-clobber, and independently render moved shape and edited text. The published Lamp example was separately composed with 11 shape objects, 5 links and 10 manually reviewed native labels, zero raster images, rendered at 640 × 834. The full visual trace remains a separate output. Cloud CI for the new composition tests is pending.

The separate, provenance-pinned [held-out WMF case](benchmarks/PUBLISHED_DIAGRAMS.md#held-out-wmf-diagram) returned 0/10 major native objects, 0/5 links, 9/11 selected whole-image phrases and 11/11 human-box diagnostics; trace RGB MAE was 2.830. This shows remaining geometry limitations despite the initial development pair improving.
