# P8.6 source-only startup and memory checkpoint

P8.5 regression: Linux full, PDF, PPTX, real SCI, focused desktop and dense editing succeeded; Windows full and modern review Windows job failed solely on long/8.3 short-path assertion (350 tests, 32 skipped, one failed). Tests now compare filesystem identity. Do not claim new-head acceptance before CI completes.

- Move engine identifiers to the shared lightweight module, retaining cell_engine re-export.
- Defer label and SVG editor imports until their first use; add fresh-process import regression.
- Stream Cell source digest instead of reading the entire file at once; verify hash equivalence.
- Use lossless lower-compression temporary Free-Svg PNG, retaining pixel data and export validation.
- Release source and preview images and closed job references on actual desktop exit; retain cancellation guards.
- Reuse runtime discovery and cached initial readiness where available.

No core rendering parameters changed. No EXE, installer, build workflow invocation or binary publication. Source CI only; performance timing and Windows clean install remain to be measured.
