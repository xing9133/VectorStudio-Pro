# P6–P8 release candidate gates (not a release)

Scope frozen: high-fidelity Cell64 default, Free-Svg optional fallback, regional reconstruction and native editing; no full-image OCR by default.

## Evidence from P1–P5
- 47854885697: three actual source SVGs, 150 preview timing samples, exact pixels, warm median 2.24–3.75 ms versus 47.75–75.90 ms uncached.
- 47859311475: three actual SVGs, 45 cold and 45 warm pick samples, exact hit lists; warm medians 3.07–5.38 ms.
- 47859311297: official SAM2.1 tiny CPU, three boxes, fresh 7167.42 ms vs reused 5675.12 ms; all masks and scores equal.
- 47859311678: complete Windows/Linux and PPTX/PDF regression passed.
- Embedded Free-Svg has a known complex independent-object extraction failure; do not advertise equivalent Cell64 semantic capability.

## P6–P7 acceptance
- Reject oversized mutated canvas dimensions before the renderer allocates a frame.
- Real archived SVG stress at native viewport and 6x viewport; 40 + 8 edit/undo/redo/undo cycles per figure, history bound, native audit, project roundtrip and peak process RSS. Enlarged viewport is NOT a native high-resolution source image. Peak RSS is not evidence of zero leaks; sustained live RSS, actual Windows GPU memory and multi-hour use remain outstanding.
- Remove eager fusion/skimage import from desktop/trace CLI engine identifier access, lazy-load legacy batch UI; compare five independent source-mode starts before/after with same dependencies. No numerical EXE startup claim until measured frozen build.
- Retain packaging collection lists and cryptographic libraries until real frozen self-test and license review; optional Cell runtime, SAM weights and OCR runtime remain separately provisioned. No package rebuilt, no size savings claimed.

## P8 gate status
- Source-code performance/regression: run new candidate jobs; record actual conclusions.
- Native high-resolution publisher source tracing: outstanding.
- Windows 4K/mixed DPI transitions: outstanding.
- Native PPTX export for complex clipped SVG: outstanding; no silent raster fallback.
- Packaged EXE smoke and clean Windows installation: outstanding.
- Upstream/dependency licenses, notices and actual redistribution permissions: outstanding.
- User-facing default and documentation must match current Cell64 selection, no automatic Codex selection.

Do not mark release ready until the outstanding gates are closed or explicitly scoped out. No public release artifact is produced by this workflow.

## Verified P6/P7 results (run 47940465463)
All four jobs passed. Three archived figures exercised at native and 6x vector viewport: 144 edit/undo/redo/undo cycles (576 operations), plus 123 history-bound edit operations. All six SVG/project roundtrips passed, zero raster nodes, source hashes unchanged. Peak process RSS (MiB) at enlarged viewport: stroke 222.97, IPF 216.23, sepsis 219.68. Cycle medians native/enlarged (ms): stroke 308.49/1569.42, IPF 301.90/2749.98, sepsis 444.25/4920.67. This is a combined edit/preview/undo/redo/preview/undo cycle, not single click latency. High-resolution edit cycles remain relatively slow. No memory-leak-free claim from peak RSS.
Five source-mode fresh-process startup samples per version (Linux virtual display): median import 342.99 -> 56.68 ms; first frame 425.50 -> 137.20 ms. All new samples avoid eager scikit-image and torch imports, default Cell64 preserved. Not frozen Windows EXE measurement; no size reduction claim. P8 full regression 47940465359 still needs final conclusions, with PDF and PPTX visual jobs passed at this check. Native high-resolution source, actual packaged EXE, complex clipped PPTX, multi-monitor and redistribution gates remain open.

## P8 exact large-frame follow-up
Latest full regression 47940465359 completed all four jobs successfully. Previously previews above 8 MP were never cached; now cache current and preceding full-resolution frames with an 80 MiB combined retained RGBA + exact XML key budget per document. Cache keys remain exact bytes, returned frames are defensive copies. This intentionally trades bounded extra retained memory for fewer duplicate renders during commit/undo/redo; transient renderer memory and total multi-document RSS are not capped by this budget. Updated stress gate and large-frame unit test; actual comparative performance and memory results pending.

P8 publisher full-size acquisition workflow: test unsuffixed PNG/JPG URLs derived from the existing publisher thumbnail URLs, record all attempts, select eligible full-size source (longest side >=2000, total <=16 MP) and save exact bytes/hash/source attribution. No resizing or synthetic substitution. Actual Cell64 trace and native full-resolution SSIM >=.97 gate. Candidate URLs and original publisher raster dimensions are not yet verified; if neither candidate qualifies the job fails. First acquisition is not independently pinned; successful source bytes must subsequently be pinned. No claim of original author's source artwork or semantic completeness.

P8.2 first acquisition 47941793036: all three full-size PNGs acquired (3905x2343, 3345x1952, 3163x2690) but all three Cell64 traces failed at upstream Precision shape limit. Pin exact archived bytes for retry. For large >=2 MP Cell64 input only, retry the explicit shape-limit error once with --max-shapes 20000; no other retry, no downsampling, no disabling separate regions, no change to palette or timeout/size/native gates. This increases potential runtime and complexity; actual success not yet verified. Full regressions 47941486056 and 47941791966 passed all four jobs.

P8.3 first conservative native clip normalizer: only opaque filled closed polygons/rectangles, simple groups and user-space polygon clips, bounded geometry, preserves transforms/painter order, intersects in leaf coordinates, verifies exact transparent RGBA at native and 2x scale before exporting temporary geometry. Original SVG remains unchanged, no raster fallback. The previous backend route remains available with unmodified original data when normalization rejects, and its existing preflight/backend restrictions still apply. Curves, stroked/gradient shapes, non-neutral groups, complex clips and larger verification viewports may reject. Synthetic regression added; real clipped SCI geometry and actual PowerPoint render are not yet verified.

Verified high-resolution rerun 47943333449 passed 3/3 exact publisher PNGs: stroke 3905x2343 SSIM .97007133, 7049 vectors, 65.40s; IPF 3345x1952 SSIM .98382910, 4745 vectors, 27.83s; sepsis 3163x2690 SSIM .97362093, 14436 vectors, 52.13s. All strict native audits PASS and zero raster nodes. No semantic completeness claim. P8.3 now accepts closed Q/C geometry without curve flattening, reuses polygon clip masks for same transforms, still requires exact RGBA at two scales. New real diagnostic workflow downloads nine actual SAM object SVGs from 47842848260, attempts verified normalization and pinned OOXML export, independently renders through LibreOffice + Poppler, checks no embedded media and RGB MAE <8. Failed cases remain in denominator. Actual run results pending; native group/semantic edit completeness and Windows PowerPoint rendering still not certified.

Actual clipped SAM export run 47944071875: 5/9 pass, all five native PPTX, no embedded media, independent Office RGB MAE 1.002–2.140. Directly inspected actual archived SVGs for four rejects: caveolin has four flat horizontal 1px lines; brain gradient; M0 gradient and two lines; kidneys gradient and vertical lines. Add exact rectangle outlining of opaque, axis-aligned butt-cap lines before intersection, preserve transforms and two-scale equality gate. Gradient fill remains unsupported rather than silently replaced with a solid color. Real rerun required.

P8.3 simple gradient adapter: preserve the original objectBoundingBox gradient in the clipped SVG by converting it to explicit userSpaceOnUse coordinates; exact RGBA required at native and double scale. Only increasing full-axis opaque RGB linear gradients on straight-edged paths and positive diagonal transforms supported. For native PPTX transport replace the gradient with a temporary sentinel paint, bind via audited leaf order and native shape name, then restore one native DrawingML gradient to that shape. Crop the gradient stop range to actual clipped bounds (8-bit boundary color and OOXML stop quantization; not a claim of exact Office pixels). Verify sentinel, coverage and original native audit. Reject unsupported gradient types. Independent actual Office render still required. No source mutation, no raster fallback. Tests and actual nine-object rerun pending.

P8.4 preparation: private manually dispatched Windows portable build now includes the current release gate document, asserts frozen default Cell64 during the packaged smoke, measures actual EXE and complete one-folder/archive bytes, five separate frozen process startup probes (real mapped Tk window), and records full process wall time and Python first-frame time separately. No claim of true disk-cache-cold timing. No build dispatch in this change; wait for P8.3 visual evidence before producing the private candidate. No public release or claim of bundled optional Cell/SAM/Office runtimes.
