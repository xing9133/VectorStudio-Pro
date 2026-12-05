# Roadmap and acceptance gates

| Stage | Work | Acceptance gate |
|---|---|---|
| 1 | Upstream review, independent trace package, baseline and independent repo | Reproducible CLI and metrics, upstream parity, verified private GitHub commit |
| 2 | Desktop import/preview, queue, cancellation, result export | Exercise a real PNG and JPEG through the desktop workflow; preserve original bytes |
| 3 | Offline bilingual OCR and standard shapes | Compare labels/geometry on approved real diagrams; log misses and manual review; no inpainting of raw data |
| 4 | Scene model, editing and persistent projects | Edit text and paths; regroup, undo/redo across layers; save, close and reopen |
| 5 | SVG, PPTX and Illustrator exchange | SVG editable in a desktop editor; PowerPoint opens without repair and edits text/shapes individually; Illustrator actual SVG import and object editing |
| 6 | Optional semantic assistance | Capability-based provider discovery, explicitly reviewed payload, local/offline default and fail-closed for sensitive assets |
| 7 | Scientific and hospital modes | User-approved real diagram regression; raw scientific image bytes are not reconstructed; hospital uploads off by default |
| 8 | Local Web, Windows packaging, release | Repeatable CI, isolated loopback web UI, install/smoke on both Windows 10/11, audited runtime terms, versioned downloads |
