# Project status: Stages 1 and 2 accepted; Stage 3 reviewed OCR checkpoint

| Category | State |
|---|---|
| Developed | Stages 1/2 on main. On the Stage 3 branch: optional local simplified Chinese/English OCR, JSON review with source digest, and transparent native SVG text export. No inpainting or artwork changes. The desktop now provides candidate preview, correction/removal, and explicit confirmation before publishing a standalone text layer. The source bytes remain unchanged. Shape candidate CLI exports isolated solid and simple uniform-outline rectangles, circles and ellipses as native editable SVG objects in a separate file. The current CLI also emits isolated horizontal/vertical line and simple filled single-head arrow candidates, plus conservative endpoint associations when both nearby shapes are unique. |
| Committed | [PR #2](https://github.com/xing9133/VectorStudio-Pro/pull/2) merged into private `main` as `c4d711b`; [Stage 3 PR #3](https://github.com/xing9133/VectorStudio-Pro/pull/3) remains open. |
| Tested | [Stage 2 exact-head CI](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47484641958) passed real Linux Tk single-image and batch smoke tests plus Windows engine/controller tests. The [Stage 3 CLI baseline](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47485459444) passed; actual [Linux desktop OCR review](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47486520366) also passed. Solid shape CLI [passed Linux and Windows](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47487442895); [Outline checkpoint](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47488730220) passed both operating systems. [Line/arrow PNG/JPEG rendering tests](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47490290234) passed on both; connector association checkpoint tested locally, current-head CI pending. |
| Accepted | Stage 1 engine and Stage 2 single/batch flow. Stage 3 is not yet accepted. Native Windows desktop, Windows EXE, Web and PPTX remain unverified. |
| Build | Python developer wheel, not a self-contained EXE or an installer. |
| Downloads | Private chat delivery of source, Git bundle, developer wheel and sample SVG. No public or GitHub releases. |

## Actions in order

1. Done: both corrected-head CI jobs passed, and PR #1 was merged without deleting the feature branch.
2. Done: desktop single and batch smoke passed on Linux, and Windows controller CI passed. Native Windows application/EXE verification remains a release gate.
3. Baseline OCR and isolated solid/outlined primitive detection are implemented. Next: verify connector association CI, measure coverage on approved real diagrams, and validate a reviewed workflow that avoids duplicate traced glyphs. Runtime connector reattachment belongs to editor work and has not been implemented. Use approved, de-identified diagrams as a separately managed real-world corpus. Never check hospital images, unpublished figures, credentials or any data requiring permission into Git.
4. Review license conflict before public/commercial release. Review exact third-party binary dependencies, font policies and model terms before redistributing artifacts.
