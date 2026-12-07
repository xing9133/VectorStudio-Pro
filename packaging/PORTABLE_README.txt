VectorStudio Pro — private Windows portable release candidate (not yet certified)
Extract the entire VectorStudioPro folder; run VectorStudioPro.exe. Keep _internal beside the EXE.
The built-in Free-Svg tracer is the offline fallback. The formal desktop defaults to Cell Precision 64, even when optional AI runtimes are configured. Configure the verified local Cell runtime before using the default engine. No automatic remote upload, Codex selection or full-image OCR.
Optional Cell, SAM 2.1, reviewed OCR, Tesseract, Codex, Inkscape, Illustrator and Office runtimes are separately provisioned and are not certified merely by the packaged self-test. User-supplied SAM checkpoints must be trusted. Each external AI image submission needs explicit authorization.
The application can discover a sibling VectorStudio-Runtimes directory; otherwise use the Runtime settings panel or VECTORSTUDIO_RUNTIME_ROOT and the explicit runtime environment variables.
The self-test checks local application startup, built-in trace, native editing, project roundtrip, asset operations and loopback web access. Authentication dependency imports do not establish account eligibility or live AI operation.
SVG export preserves supported native elements. Complex clipped SVG may be rejected by native PPTX export; there is no promise of universally editable 1:1 PowerPoint output.
Local browser mode remains a compatibility route: VectorStudioPro.exe --local-web (127.0.0.1 only).
Do not process raw experimental or clinical images; work on illustrative diagrams with appropriate rights.
No public or commercial distribution until upstream/dependency licensing, actual packaged Windows startup, clean installation and compatibility gates are reviewed. See docs/RELEASE_CANDIDATE_P6_P8.md in the source repository.
