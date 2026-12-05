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

## V2.0 evaluation checkpoint (unreleased)
- Pin four public upstreams and document source overlap, compatibility, and licensing gates.
- Add a 30-image synthetic corpus generator and comparative adapters for two independent offline runtimes.
- Record actual GUI and loopback test evidence, native OOXML compound-fill differential, and Codex environment blocker.
- Preserve the existing tracing, desktop and batch implementations; no new app UI, cloud API integration, EXE or release.

## V2 local OCR review preview (unreleased)
- Optional `python -m vectorstudio.ocr` detect/apply flow: local OCR candidates, explicit per-label review, source hash check and editable SVG text restore.
- No bundled runtime or models, no automatic provisioning and no changes to the existing non-OCR entry points.

## Desktop OCR review (unreleased)
- Connect the optional pinned OCR workflow to the existing image-import GUI.
- Highlight candidate positions; edit, explicitly accept and apply individual
  labels; independently preview rendered SVG before exclusive save.
- Existing non-OCR single and batch workflows remain unchanged.

## Native PPTX preview (unreleased)
- Add one local backend adapter, strict SVG compatibility checks and native
  shape/order/compound/text-package audit before exclusive publication.
- Preserve native wide-glyph labels without shifting their anchor; reject
  estimated text-box clipping. No raster fallback, paid service, or bundled backend.

## Desktop native PPTX (unreleased)
- Expose the local native PPTX adapter from ordinary trace and reviewed OCR previews.
- Keep preview snapshots, display preflight errors, and never overwrite a destination.
- Restore native solid stroke end caps and joins from the audited geometry cache;
  no bitmap fallback and no new backend distribution.
- Add a controlled complex-figure round-trip benchmark for mechanisms, graphical
  abstracts and technical roadmaps, separating visual metrics and native editability.
