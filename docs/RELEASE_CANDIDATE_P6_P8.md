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
