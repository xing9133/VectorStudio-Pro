# Known issues

- MIT LICENSE and README selling restrictions differ. Public or commercial release is not cleared. Binary dependencies and model redistribution require specific audit.
- The CLI traces diagrams as geometry; it cannot establish whether input is real data. The affirmative diagram option is required. Do not trace raw microscopy, blots, flow plots used as primary measurements, or other raw scientific imagery.
- Stage 2 batch is sequential; its queue is not persisted across launches. No SVG import, object editing, PowerPoint, Illustrator, Web or EXE. The Stage 3 OCR checkpoint is a separate CLI/desktop label layer, not automatic replacement of traced glyphs. Current box/font size are OCR estimates; original font, color and alignment are not reconstructed. Linux desktop OCR widget CI passed; Windows Tesseract and GUI remain unverified.
- Small objects can produce many more paths in fidelity mode; local colors may change when JPEG artifacts are traced.
- Output no-clobber publication uses hard links; filesystems without hard-link support reject this operation rather than silently replacing a file. Use local NTFS/ext4 for dev tests.
- No approved real-world/clinical diagrams in the regression corpus. Fixtures are geometric and cannot establish general image quality. The CLI passed on a hosted Windows runner; this is not desktop or EXE validation.
- Shape candidates are limited to isolated solid and uniform-outline rectangles/circles/ellipses on flat backgrounds up to 4 MP. Dashed, broken, multihole, touching, very thin, small, low-contrast, rotated, partially cropped or textured shapes can be missed. No connector or arrow reconstruction, and no automatic merge with the main trace. Candidates require review.
