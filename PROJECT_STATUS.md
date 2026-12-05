| Accepted | Stage 1 engine and Stage 2 single/batch flow. Native Windows desktop, Windows EXE, Web, OCR and PPTX not yet accepted. |

| Category | State |
|---|---|
| Developed | On this branch: desktop diagram import, side-by-side source/real SVG preview, cancel, explicit SVG save, and a sequential desktop batch queue with per-item outcomes. The underlying CLI keeps source bytes unchanged. |
| Committed | Merged via [PR #1](https://github.com/xing9133/VectorStudio-Pro/pull/1) into private `main` as `68e7723`. |
| Tested | [Exact-head GitHub CI](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47482534997) passed on Ubuntu and Windows, including tests and six SVG benchmarks per runner. |
| Accepted | Stage 1 offline PNG/JPEG to SVG engine. The single-image checkpoint passed on Linux GUI and Windows controller CI. Batch GUI and controller CI are pending. No Windows EXE, Web, OCR, PPTX or real client acceptance yet. |
| Build | Python developer wheel, not a self-contained EXE or an installer. |
| Downloads | Private chat delivery of source, Git bundle, developer wheel and sample SVG. No public or GitHub releases. |

## Actions in order

1. Done: both corrected-head CI jobs passed, and PR #1 was merged without deleting the feature branch.
2. Done: desktop single and batch smoke passed on Linux, and Windows controller CI passed. Native Windows application/EXE verification remains a release gate.
3. Use approved, de-identified diagrams as a separately managed real-world corpus. Never check hospital images, unpublished figures, credentials or any data requiring permission into Git.
4. Review license conflict before public/commercial release. Review exact third-party binary dependencies, font policies and model terms before redistributing artifacts.
