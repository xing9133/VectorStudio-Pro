# Changelog

## 0.1.0.dev1 (unreleased)
- Narrow offline diagram tracing engine adapted from Free-Svg revision a4902ec.
- Python package and independent CLI for PNG/JPEG; four quality presets.
- Stable generated IDs, structural SVG validation, and atomic no-clobber output.
- Seven CLI/engine cases and a re-render benchmark for editable path count and pixel error.
- Linux/Windows CI configuration; remote execution not yet verified.

- Fix Windows offline audit false positive for local hostname retrieval; prove the guard still blocks socket creation.
- Begin Stage 2 on a separate branch: desktop PNG/JPG import, actual SVG render preview, cancellable tracing and explicit export.
- Add a cancellable batch queue with collision-safe output naming and per-file result status.
- Start Stage 3 with offline bilingual OCR, mandatory manifest review and native editable SVG text overlay. No artwork removal.
- Add offline OCR review in the desktop: preview label positions, edit or remove candidates, and export a confirmed native-text layer.
- Add conservative solid rectangle, circle and ellipse candidate detection and editable SVG-only export.
- Recognize closed, uniform outlines as native SVG strokes while preserving empty interiors.
- Export isolated horizontal/vertical lines and four directions of simple filled single-head arrow candidates without identifying semantic links.
- Annotate unambiguous line/arrow relations as reviewable SVG endpoint metadata; ambiguous shapes remain unlinked.
- Add an offline, provenance-pinned published diagram baseline for visual trace, native objects, links and OCR phrases.
- Support explicit source-pixel OCR regions in the CLI and desktop, retaining source coordinates and mandatory review.
- Separate colored workflow-node fills from touching dark outlines/connectors, recovering native rounded rectangles and diamonds.
- Predict straight attached hollow-arrow candidates and directed endpoint links from independently supported shaft/head geometry.
- Add structured-only SVG composition of native shape candidates and same-source reviewed text, without traced glyphs or raster backgrounds.
