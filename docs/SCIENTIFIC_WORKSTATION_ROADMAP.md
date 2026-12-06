# Scientific workstation integration roadmap

Decision (2026-12-06): retain the existing high-fidelity reconstruction engine, and prioritize the complementary strengths of five reference projects. This document specifies intended implementation and acceptance criteria, not claims of code integration.

## Preserve the reconstruction baseline

- Existing raster-to-vector candidate engines, OCR review and editable text, local reconstruction, native SVG document, editable PPTX export and quality metrics.
- Never replace the existing working engine with a wholesale upstream application. Keep existing real-figure and desktop regression gates. Benchmark identical sources and distinguish visual similarity from semantic editability.
- Baseline 7ab3d5292328ffb3097fdf580157b765888c8996 passed standard CI (47597390505) and real SCI acceptance (47597390474); latest Windows packaged validation and manual end-to-end acceptance remain separate.

## Reference strengths and implementation targets

| Reference | Target capability | Current status / next work |
| --- | --- | --- |
| [Morphly](https://github.com/SAADAT-Abu/Morphly) | Offline multi-library illustration workflow, independent subobject editing, reusable panel layouts, import editable scientific plots | Native editor and local AssetHub exist; expand packs and user workflows. MCP in the inspected upstream README is planned, not shipped there. |
| [BioCartoon](https://github.com/josephrich98/biocartoon) | Unified cross-source catalog, searchable metadata, asset selection by AI/CLI/MCP | Local searchable library exists. Add catalog adapters, deduplication and bounded opt-in retrieval with per-asset licenses. No direct catalog/MCP integration established. |
| [SiliCoDraw](https://github.com/Alex-D-C/SiliCoDraw) | Parameterized bilayer/membranes, connectors, structured editable figure JSON, AI/human co-editing | Native SVG arrows and edits exist; add versioned semantic document model and component generators. |
| [OpenBioFigure](https://github.com/Voldigoade/openbiofigure) | Local-first editable figures, provenance-aware imports and portable attribution | Existing metadata snapshots and credit reports are independent implementations. Full upstream source audit still needed; repository README fetch unavailable on this pass. |
| [ppt-paper-figures](https://github.com/HUC-he/ppt-paper-figures) | Text-free illustration assets, native labels, final print size, overlap and out-of-canvas gates, verified output | Existing export and quality functions are partial; add explicit physical-size profile, native label validation, overlap review and post-export verification. |

## Execution order

1. V3.3: audit source licenses and versions; implement catalog/pack adapter contract, Servier/NIH/Reactome imports or catalog discovery where permitted; test actual unique usable vectors, provenance, and local insertion. Do not claim the entire upstream catalog as usable.
2. V3.4: versioned editable scene/component schema, membrane/bilayer, receptors, channels, organelle components and anchored biological arrows; parameters re-editable and SVG output native. Preserve manually edited source SVG; no destructive conversion.
3. V3.5: validated structured AI proposals with asset IDs, editable labels, biological relations and layout, human review, local CLI/MCP interface; no invented evidence or private-image upload by default. Optional providers and secrets explicitly controlled.
4. V3.6: journal-specific final-width typography, panel alignment, label-overlap review (intentional overlaps supported), clipping/out-of-canvas checks, attribution export, SVG/PDF/TIFF/PNG/PPTX with physical size and actual rendering validation. Never silently rasterize unsupported vector content.
5. V4.0: acceptance on at least three real workflows: editable graphical abstract reconstruction, new cellular mechanism drawing with assets/parameterized components, and multi-panel technical route or figure. Check re-open, text and component edits, source/license tracking, export and independent PowerPoint/Illustrator compatibility. Retain Windows EXE, local web and agent interface goals.

## Reuse policy

Audit actual implementation and licenses at pinned commits before copying code or redistributing artwork. Code licenses and illustration licenses differ. Favor small adapters and independent modules rather than importing five full apps. Keep third-party notices and per-asset license/source records. Use permitted reference material; do not treat AI-generated schematic artwork as experimental data.

Do not extend ordinary canvas features unless a demonstrated regression or target workflow blocks the work. Report code submission, CI results, actual asset counts and end-to-end acceptance separately.
