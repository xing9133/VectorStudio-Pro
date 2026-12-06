# Current checkpoint — V3.5.35 source test build (2026-12-06)

Default branch: main. Last audited functional snapshot: [b40df349](https://github.com/xing9133/VectorStudio-Pro/commit/b40df349b53f3f913063414875ad3b76924ea45a). Development checkpoint number is not a release or installed package version; pyproject still uses 0.1.0.dev1.

Implemented: graphics-first reviewed label separation and non-text metrics; open-category Codex/DeepSeek proposals with reviewed polygon grouping; optional SAM 2.1 native mask adapter and removal diagnostics; focused desktop with original drawing hidden by default; unified OCR/native SVG text properties. See [README](README.md) and [local acceptance guide](docs/LOCAL_ACCEPTANCE_V3535.md).

Verified at the functional snapshot: [text table Windows/Linux](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47645395675) passed. [Full regression](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47645395688) Windows, native PPTX visual and vector PDF jobs passed; Linux failed during external Cell runtime preparation. [Real SCI figure run](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47645395673) failed during external engine preparation. Both failures report GitHub HTTPS authentication error (exit 128). Full end-to-end acceptance remains open.

Not delivered/verified: real authenticated Codex and DeepSeek inference in user's local environment, actual SAM weights/inference on private figures, full independent semantic extraction, custom DPI raster export, complex Office/Illustrator acceptance and final Windows installer. Prior actual figure measurements are case-specific, not general guarantees.

Next: finish DPI raster export, resolve external runtime availability and conduct local acceptance. Do not declare a release based on the stage number.

---

Historical checkpoints below are retained for provenance; their status does not supersede the current checkpoint.

# Integration V2.1 — candidate, not accepted

This branch combines the V2 desktop PPTX line (2d1eafd26935e28709e5f6ca1ee89a9d028e82d2) and Stage 3 (b366aee3259f07d9f13fe97c0ade772336bc59c2). Prior branch-specific evidence below is historical, not evidence that the merged tree passes. Preserve both OCR workflows: RapidOCR full-image reviewed reconstruction and Tesseract region-based independent text layer. Preserve Stage 3 CLI primitives, connector suggestions and structured composition. No additional upstream code/model bundle, remote calls or release.

Acceptance gates: exact-head Linux/Windows regression; actual Linux region OCR widgets; native PPTX GUI and real external runtimes; Windows desktop and Office verification still outstanding. Dual-engine application integration, live AI, visual object editor, real scientific figure fidelity, Web and EXE are not delivered.

---

# Project status: V2.0 evaluation checkpoint; existing Stages 1 and 2 retained

| Category | State |
|---|---|
| Implemented before V2 | Offline CLI, desktop single image import, side-by-side real SVG preview, explicit save, cancellation, and sequential batch conversion. Prior product unchanged in V2 evaluation. |
| Committed before V2 | [Stage 2 PR #2](https://github.com/xing9133/VectorStudio-Pro/pull/2) already merged on private main, with previous acceptance documented at `3fdc988`. |
| Implemented in this checkpoint | Original corpus generator, fixed-pin subprocess comparison adapters, evidence and source/license ledger. These are evaluation tooling, not a new app or release. |
| Tested | 240 local SVG candidate cases; 30 original samples; actual Linux Tk/loopback tests, and native OOXML evidence on independent cases. Self-contained application regression tests: 13/13 locally. AI tests were mocked. |
| Previously accepted | Stages 1 and 2 offline geometry and desktop smoke, including prior Windows controller CI. |
| Not accepted | Production dual-engine UI, semantic PPT reproduction, release EXE, Web UI, PowerPoint/Illustrator practical editability, live model endpoints, Professional or Codex Skill dispatch. |

See [V2 audit](docs/V2_UPSTREAM_AUDIT.md), [benchmark](BENCHMARK.md) and [test report](TEST_REPORT.md). Next implementation: add an explicit local OCR review path on top of the existing application; evaluate one native OOXML adapter with a reviewed compound-winding preflight. Do not redistribute additional upstream components pending third-party release clearance. Real service costs and sensitive uploads require separate approval.

## V2 local OCR review preview

- Added an opt-in CLI adapter around a separately installed pinned Free-Svg runtime. The desktop app and existing generic tracing entry points are unchanged. Candidate labels default to unapproved; the original PNG must match before export.
- Real Linux test: three Chinese labels detected on the synthetic hospital fixture; unapproved export refused; one approved label and one corrected/approved label exported as two literal editable SVG text nodes, one unapproved label not emitted as live text. Source SHA-256 unchanged.
- Desktop OCR review UI, installer/bundled-model clearance, actual Office verification and native PPT preflight are not part of this preview.

## Desktop OCR review checkpoint

- Added the optional PNG desktop review dialog alongside the existing tracing
  workflow: candidate preview with position marks, per-label review, actual
  SVG render and save to a new file. Retains the separate runtime requirement.
- Local Tk smoke covers original PNG/JPEG workflows, file safety and reviewed
  OCR text; the original Chinese fixture also exercised real RapidOCR through
  the actual UI. See TEST_REPORT.md for fidelity probes and limits.
- Not a native PPTX, Windows EXE or acceptance of near-1:1 complex scientific
  diagrams. The samples are controlled synthetic drawings, not research data.

## Native PPTX CLI preview checkpoint

- Added optional locally pinned cell_su7 adapter: one new slide with native
  shapes and text; checks input features, drawing order, editable labels,
  compound contour count and absence of media. Desktop and source unaffected.
- Three actual local export cases, including a PNG → reviewed OCR SVG → PPTX
  chain, passed OOXML inspection and LibreOffice rendering. Unsupported
  gradients, non-redundant clipping, even-odd fill and select stroke styles
  deliberately block conversion rather than degrade. CJK edge overflow blocks.
- Microsoft PowerPoint real app, Windows use of the external renderer, semantic
  connectors, original deck insertion and EXE remain unaccepted.

## Desktop PPTX checkpoint

- Tk now exposes native PPTX export for both ordinary trace and reviewed OCR.
  It needs an already prepared separate backend, does not overwrite and leaves
  the displayed SVG in place on failure.
- Real Linux tests covered both desktop entry points with native output.
  Added precision checks on three complex original drawings and a negative
  gradient. Standard round strokes work as native lines.
- True Office/Windows runtime acceptance, preservation of arbitrary
  gradients, diagram connectors as semantic Office connectors, and installer
  release remain open. Inspect TEST_REPORT.md for fidelity and OCR limits.


## V2.2 implementation candidate

Added opt-in pinned cell-su7free Precision and Contour into the actual CLI and single-image Tk workflow, including local runtime selection, audit, preview and source/no-clobber checks. Free-Svg default, batch and reviewed OCR remain unchanged. CI now explicitly provisions the independent public upstream in a Linux runtime and exercises actual CLI and GUI. Acceptance pending; no claims about Windows real runtime, complex scientific fidelity, integrated OCR across engines, AI or EXE.

## V2.3 combined OCR implementation candidate

The selected geometry backend now participates in the reviewed RapidOCR pipeline, and manually missed labels can be added as unapproved source-coordinate boxes and fitted from actual ink. Prior V2.1 exact-head CI passed (47516884911), V2.2 exact-head CI passed (47517177805), including actual Linux cell-su7free CLI/process/GUI. The new combined OCR run must be separately verified. No new online AI, Windows native runtime, Office or production-quality scientific fidelity accepted.

## V2.4a AI vision candidate

V2.3 exact-head Linux/Windows CI passed (47517534958); Linux exercised actual RapidOCR and Cell Precision combined reconstruction. Added explicit opt-in OpenAI-compatible vision OCR suggestions and GUI entry; source-bound and unapproved review records use existing local reconstruction. Loopback HTTP tests added; CI pending. Live provider, AI image edit, Codex Skill, professional service and Windows desktop remain unverified.

## V2.4b masked image-edit candidate

Added opt-in masked image edit to reviewed OCR preview and CLI. Local mask is intersected with approved polygons; original pixels outside mask are protected by explicit compositing and invariant check. Tests use real HTTP transport against a synthetic local service. Live provider capability, scientific accuracy and Codex remain unaccepted. Exact-head CI pending.

## V2.4c Codex bridge candidate

Added explicit desktop and CLI launcher for pinned Free-Svg skill via installed Codex CLI. Guarded execution, per-image consent, runtime readiness check and actual SVG output validation. Contract tests added; no live account/model call or verified skill invocation. V2.4a CI passed (47520319364); V2.4b and c exact-head acceptance pending.

## V2.4d professional adapter candidate

V2.4c exact-head CI passed (47520821592), still no authenticated Codex dispatch. Added Xiaomiao documented path recognition API to reviewed OCR, with live-balance preflight, one explicit paid-job authorization, fixed origin, one submission, result-only download and strict vector/canvas validation. Loopback tests added. No paid provider request performed; exact-head CI pending.

## V2.4e configuration candidate

Added independent local non-secret model profiles, explicit destination-specific ephemeral keys, synthetic vision/edit probes and compact toolbar layout. Strengthened Xiaomiao balance gate and display of billing metadata. Regression pending; real commercial provider, live Codex and professional service quality not accepted.

## V2.5a common SVG editor candidate

V2.4e exact-head CI passed (47521593032); real external providers still pending. Added actual SVG document model and Tk editor for both ordinary and reviewed output, including native transforms, basic properties, sibling order, visibility, undo/redo, new SVG save and guarded PPTX snapshot. Tests exercise rendered geometry and Tk widgets; exact-head CI pending. No anchor editing, project persistence, true Office testing or complex scientific fidelity accepted.

## V2.5b project persistence candidate

Added bounded self-contained project save/reopen with exact asset hashes, static SVG preflight, contiguous sibling grouping and safe plain-group ungroup. Project retains edited vector objects and reference pixels, not undo history. Regression pending. Anchor editing and local region replacement remain open.

V2.5a first CI (47526338080) failed on both OSes because the selected-object difference render did not suppress the target using inline CSS !important. Replaced the temporary-only suppression with removal of the target in a cloned SVG tree. Regression must be checked at the new head.

## V2.5c native path anchor candidate

Added native SVG endpoint/control-point editing for supported absolute/relative M/L/H/V/C/Q/Z paths. Nested transforms map drag coordinates into path space. Unsupported path commands fail closed, and the current edit can be undone. New tests cover actual rendered curve changes; exact-head CI pending. Full Bézier tooling, locked layers, region replacement and Windows GUI acceptance remain open.

## V2.5d layer management candidate

V2.5c exact-head CI passed (47526740030). Added hierarchy-aware object locks, persisted lock state, typography and stroke width UI. New tests verify edit rejection, undo and project reopening. Exact-head CI pending.

## V2.5e region replacement candidate

Added explicit isolated region retracing from reference pixels, contiguous root-object replacement, unique IDs, outside-region pixel equality guard and undo. Actual Free-Svg tracing test plus rejection cases. Exact-head CI pending; arbitrary overlapping layers and semantic repair remain unsupported.

Added visual rectangle selection on the original image and coordinate prefill for the guarded local repair dialog, with a Tk regression. Exact-head acceptance pending.

## V2.6a native standard PPTX candidate

V2.5f exact-head CI passed (47527242321). Added a second strict native standard-shape exporter with editable rectangles/ellipses, straight connectors, text, horizontal/vertical linear gradients and opacity. Existing complex path backend retained. Actual PPTX generation and structure tests added; visual/Office acceptance pending.

## V2.6b professional export candidate

Added unified export modes for Illustrator-compatible SVG and native vector PDF with an installed Inkscape executable. PDF content audit and independent render tests added. No native AI file or actual Illustrator acceptance. Exact-head CI pending.

## V2.6c native Illustrator and CLI candidate

V2.6a Linux/Windows exact-head CI passed (47527675181). V2.6b dedicated PDF job passed (47527818421), full matrix still pending at implementation time. Added isolated Windows Illustrator save-as/reopen bridge and unified multi-format CLI. The COM and actual visual behavior are NOT accepted; only contract tests run. Exact-head CI pending.

## V2.6d visual verification candidate

V2.6b exact-head full CI passed (47527818421), including actual Inkscape vector PDF export/Poppler parity and raster rejection. Added independent native PPTX gradient and opacity rendering check with report artifact, and corrected DrawingML run fill order plus Illustrator contract assertion. Latest full CI pending; native AI and real Office acceptance not established.

## V2.7a Auto Fusion candidate

V2.6d independent PPTX render passed with RGB MAE 3.5906, max sampled delta 23 (47528111240); Windows and PDF passed, Linux matrix checked separately. Added offline multi-engine selection integrated in CLI, desktop and reviewed OCR, including perceptual diagnostics and complexity tie-break. Real dual-runtime tests added. Exact-head CI pending. No claim of semantic accuracy or real scientific-image acceptance.

## V2.7b quality dialog candidate

V2.6d all four CI jobs passed (47528111240). Added current-render metrics/heatmap and report export in normal, OCR and editor windows, plus Auto Fusion OCR CLI and real dual-runtime OCR test. Exact-head CI pending. Scores are heuristic, not scientific semantic accuracy.

## V2.7c guarded local Auto Fusion

V2.7a full CI passed (47528480459), including real dual-engine candidate runs. Added local candidate selection, measured improvement gate, rollback when no improvement, and GUI status with winner and before/after loss. New tests exercise real region tracing. Exact-head CI pending; V2.7b report UI and reviewed OCR fusion acceptance pending. Real complex scientific image benchmark remains open.

## V2.7 Pro 1 spatial partition

Based on the supplied published-figure benchmark, separate same-color polygons spatially without changing pixels. Added editor selection, transactional multi-object translation, and exact render gate. Independent local CairoSVG prototype on uploaded 550x332 offline SVG split 152 paths, 170 to 884 total paths, zero differing pixels; application resvg and exact-head CI still pending. No claim of semantic segmentation or path-count reduction.

## V2.7 Pro 2 typography candidate

Spatial commit 1fdb0a7 passed all four standard CI jobs (47530889482). Local independent CairoSVG/Pillow prototype on supplied OCR figure, with 5 manually corrected source labels, improved SSIM 0.893043 to 0.938969 and RGB MAE 5.817904 to 4.310978. This is an independent prototype, not production resvg acceptance. Added optional bounded local font fitting to actual OCR preview/CLI with no text changes and measured rollback gate. Tests and published figure benchmark updated; exact-head verification pending.

## V2.7 Pro 3a scientific edit controls

Typography exact-head standard CI and real SCI acceptance passed (47531326956, 47531326991). Actual resvg fit retained 37 raw OCR labels, SSIM 0.948602 and MAE 3.876097 (from 5.955812); no content changes. Added scientific Unicode insertion, native text properties and atomic multi-object styles. Tests pending; true rich-text tspan editing remains unsupported.

## V2.7 Pro 3b bounded simplification candidate

Independent local CairoSVG test on spatial SCI SVG: exact collinear removal yielded no changes. 0.5-pixel RDP prototype removed 2424/70802 eligible polygon vertices, RGBA MAE 0.096365 vs spatial baseline, 0.3308% pixels with max channel delta >16; no claim of lossless or semantic equivalence. Added opt-in guarded document transaction, editor controls and benchmark; exact-head CI pending. Also preserves unchanged text properties and disallows overlapping ancestor/child batch styles.

## V2.7 Pro 4a cross-color logical object sets

Previous bounded simplification CI and real SCI run passed (47532070707, 47532070743); actual eligible vertices 70802→68378, SSIM 0.97298, maximum channel delta 82, hence opt-in only. Added named noncontiguous cross-color object sets, persistent metadata and atomic shared transformations plus multi-selection bounding box and drag. Initial tests pending. No automatic semantic recognition or Illustrator-native grouping claim.

## V2.7 Pro 5a flat-background repair candidate

Added opt-in local background correction limited to already changed, approved OCR pixels, with strict color-ring uniformity and no extra edits outside permitted mask. Does not restore intersecting lines or gradients, and retains ordinary OCR preview. New tests and real SCI comparison pending. Not a replacement for human-reviewed labels or semantic repair.

## V2.7 Pro 4b geometry and vision region candidates

Flat repair exact-head standard CI passed (47533174367). Added region-based contained/crossing selection, optional explicitly consented AI visual region proposals with strict pixel-identity binding and manual import/review. No automatic semantic or arrow-direction acceptance. Real published-figure candidate-count test and synthetic/mock tests added; exact-head CI pending.

## V2.7 Pro 4c direct AI candidate UI

Actual flat-repair published benchmark completed (47533174364): 36 candidates, 0 repaired components, 0 modified pixels; fitted SSIM 0.948602 and MAE 3.876097 unchanged. Retain optional mode, no real-image improvement claim. Added direct editor AI region request with explicit endpoint/model/key and consent, background UI worker, and review-only selection. Tk refusal/review regression added. No live provider test, semantic segmentation or arrow-relation verification yet. Latest CI pending.

## V2.7 Pro 6a guarded cubic curve fitting candidate

AI candidate GUI exact-head standard CI passed (47534005125). Real prior region selection confirmed 26 contained and 24 crossing (47533795739). Local independent CairoSVG experiment on actual spatial SCI SVG: tolerance 0.35 gave no curves; 0.6 produced 310 cubics, coordinate pairs 70802→69744, RGBA MAE 0.039065, 0.1101% pixels delta>16, max delta 69. 0.75 produced 499 cubics but max delta 113, hence would be refused by new gate. Added optional native curve fitting, anchor compatibility test, and actual SCI CI. Production resvg acceptance pending. Not semantic segmentation or guaranteed topology preservation.

## V2.7 Pro 4d polygon lasso candidate

Independent local CairoSVG experiment on the supplied regional SCI SVG with a manually outlined blue mitochondrion (excluding red ROS and nearby arrow) found 20 intersecting paths, 2 fully contained and 6 >=80% but not fully contained. This demonstrates cross-boundary structure remains unresolved. Added read-only native alpha coverage, click polygon and review UI with explicit selection; tests and real figure regression pending. No automatic semantic object membership.

Curve CI 47534594620 rejected the transparent synthetic success fixture at the intentional max-channel render gate. Kept the production limits unchanged; use a white-background smooth contour and 0.1 tolerance for the successful path test, add explicit rejection/rollback test. Exact-head rerun pending.

## V2.7 Pro high-resolution 64-color preset

Private local 2048x2048 graphical abstract benchmark on previous project head: default Cell Precision full-size SSIM 0.975165 / MAE 2.5783; explicit 64-color experiment 0.980315 / 2.0831; no raster nodes, no live text. Source kept local, not committed. Added named 64-color preset and exact-size white-composite metric with bounded strips, tests and GUI integration. New head CI pending; gradient/semantic separation and editable text remain open. No change to default Auto Fusion candidate policy.

## High-resolution OCR investigation

64-color preset and full-resolution metric exact-head standard CI passed (47538258616). Private 2048px abstract local experiment using the pinned Cell upstream Tesseract option (not the production reviewed RapidOCR workflow): 64 unreviewed live labels, SSIM 0.845894 / MAE 12.683032, versus 0.980315 / 2.083118 without OCR. False icons and missing scientific text. Two experimental restricted flat-background overlay/font fits on 13 reviewed labels rejected every patch under the chosen crop thresholds; no overlay feature shipped. No private source committed/uploaded. Production text-fit previously refused 2048x2048 (>4M); extend to 8MP with compact uint8 canvas buffers, signed strip MAE, normal-weight and condensed fonts, bounded larger glyph search. New CI pending; private real-image reviewed OCR improvement not established.

## V2.7 Pro 11 tiled reviewed OCR

High-resolution typography exact-head standard CI passed (47538915027). Added overlapping local tile recognition, source-bound coordinate lifting, edge and duplicate handling, review-only candidates, desktop entry and CLI, regression fixtures. Real high-resolution OCR improvement not yet measured. Latest CI pending; private abstract not uploaded.

## V2.7 Pro 12a outside-mask protection

Added exact RGBA restoration outside explicitly approved OCR quadrilaterals on the temporary cleaned image, optional protected preview and CLI, plus visible alternate transcriptions. Added real tiled RapidOCR and Cell-64 reviewed roundtrip test to existing Linux dual runtime CI. This is not a guarantee of preserved final SVG geometry or automatic background restoration inside the polygons. Latest CI and private 2048px test pending. No user source uploaded.

## V2.7 Pro 11b high-resolution review detail

Tiled OCR first head standard CI passed (47539298930). Added source/preview detail zoom with shared coordinates, explicit apply-and-next review, and crop regression tests. No automatic approval. Exact latest CI pending; actual private 2048px RapidOCR comparison not yet available in local runtime.

## V2.7 Pro 13a native gradient candidate

Previous detail-review standard CI passed (47539741770). Added opt-in contiguous opaque polygon/rectangle union and native linear/radial gradient fitting with silhouette and local source-error guards. Synthetic actual-render success and rollback tests added; exact head CI pending. Private 2048px abstract not uploaded. No automatic semantic segmentation or arbitrary gradient recovery claimed.

## V2.7 Pro 13b gradient editing

Added native gradient stop color/opacity/position editor and copy-on-write protection for shared gradients. Actual render and undo regression added. Exact-head CI pending. Local inspection of the prior private 64-color SVG confirms one existing native linear gradient (background), but does not establish additional successful gradient reconstruction on that image.

## V2.7 Pro 13c region gradient candidate prefilter

Gradient reconstruction standard CI passed (47541958928). Added bounded read-only color/geometry candidate selection and a real published-figure benchmark that attempts up to three groups and records rejections as well as successes. Gradient stop edit and candidate latest-head CI pending. Private IPF local preflight shows 2962 opaque flat polygon/rect objects but no private gradient success has been measured; no source uploaded. No automated whole-figure replacement.

## V2.7 Pro 14a geometric object partition

Added manually confirmed polygon cuts on selected flat vector shapes using native intersection/difference and exact isolated/full-document render guards. Preserves both pieces and paint order; no automatic semantic segmentation. Tests for integer cuts, holes, movement, rollback/skip and invalid polygons; actual published figure crossing-path benchmark added. Latest CI pending. No private input uploaded.

## V2.7 Pro 14b high-resolution coverage

Previous gradient candidate exact-head standard CI and published benchmark passed (47542398866, 47542398897). Published figure: 884 eligible bands, 2 proposed groups, both rejected as non-smooth source colors; zero replacements. Added local cropped alpha rendering for eligible opaque polygon/rect geometry up to 8MP, with explicit high-res skip and render-work limits. Added 2048px actual-render coverage equality test. Polygon cut and new coverage head tests pending. Private abstract remains local; no new SSIM claim.

## V2.7 Final connector and delivery freeze

45d678c all four standard jobs and real figure passed (47542952540/47542952569); real cut accepted 1/8, SSIM unchanged 0.974010. Freeze fidelity algorithms. Added manually authored native arrow/inhibition/line, endpoint and style edits, project roundtrip tests, delivery gate document. No automatic arrow semantic recognition. Latest CI pending.

## V2.8a Windows portable candidate

Added frozen-worker routing, explicit entry point, packaged Tk+trace+resvg+connector+project smoke, private Windows build workflow with hash/artifact. No external OCR/Cell/Office/AI runtimes bundled. Build pending; no public release or user image upload.

## V2.8b localhost web conversion preview

Added loopback-only browser conversion page, pinned optional Cell configuration, request/session and diagram guards, native-resolution SSIM, actual SVG download and HTTP integration test. Browser editor and packaged GUI route not yet verified. Latest CI pending; no external upload, public release or high-resolution private input included.

Initial packaged EXE 45504e7 built but smoke failed on missing scipy._external.array_api_compat.numpy.fft (47582292640). Explicitly collect dynamic scipy._external/scipy._lib and skimage package data/submodules. Extend packaged smoke to actual localhost HTTP conversion as well. Retry pending; do not publish an untested EXE.

## V2.9a API-key optional workflow

Windows packaged smoke passed (47582535988), actual Tk/worker/project/HTTP test, artifact 15958464751. Added provider presets and manual task-bound ChatGPT browser label import. No service calls, no keys saved or image uploads. Official SIWC OAuth registration/credential storage/Responses streaming remains to be implemented and validated; not equivalent to API key. New head tests pending.

## V2.9b official SIWC experimental source integration

Implemented local OAuth authorization with PKCE/state/nonce, stable host and issued-client registration, signature/issuer/audience/expiry/identity validation via optional PyJWT, required plan scopes, memory-only access token, official model discovery and Responses completion guard. OCR GUI explicitly authorizes account and individual image separately; no paid API fallback. No real sign-in or inference exercised; optional dependencies/credential refresh and packaged authentication still pending. CI contract tests only. No actual user source or credentials transmitted.

## V2.9c optional protected Windows credential renewal

Source implementation of DPAPI vault, opt-in resume, issued-client refresh rotation and cross-process lock; synthetic credential tests. No login or refresh called in development. Latest prior CI failed before steps/logs available, cause unconfirmed. Full account switching, revocation UI, real DPAPI tests and packaged SIWC still open.

## V2.9d reviewed candidate fusion

Added conservative source-identity/overlap-based AI candidate merge for all three review paths, with existing geometry/approval preservation and unapproved new labels. Added three focused regression tests. Previous CI 47587202098 failed before executable steps, no verified cause. No commercial inference or private source upload. Latest full CI pending/unavailable.

## V2.9e local acceptance utility

Added same-source native-resolution comparison CLI. Local 3 merge tests and 1 actual render/mismatched viewport/pending comparison test passed on a restored pinned runtime with the shipped native-resolution metric. Review merge module and test Git blob hashes matched local files. Full latest desktop/Windows/SIWC not tested; Actions runs 47587202098, 47587381630 failed before executable steps, cause unconfirmed. No private source uploaded or commercial request made.

## Single-main migration (2026-12-06)

Canonical development moves to main; all integration commits preserved by fast-forward, Windows and real-SCI workflow targeting updated, independent local-runtime recipe preserved as manual-only. V2.9 experimental account authorization and newest complete CI remain unverified. No public release or change of repository visibility.

## V3.0a AssetHub local vector foundation

Latest pre-AssetHub main dc0599b complete regression, real SCI and packaged Windows smoke succeeded after repo public (47588208506/519/553). Added local managed SVG library, conservative import, thumbnail/search, deduplication, and collision-safe native insertion builder. Regression fixtures only; user assets never read or uploaded. New CI pending. Third-party asset pack redistribution still requires license audit; no new icon corpus bundled.

## V3.0b manual drawing and local asset pane

Added blank native canvas, new text objects, ten original geometric seed symbols, actual paged thumbnail pane, folder scan worker, click/drag insertion and metadata editing, saved project roundtrip and Tk widget regression. No third-party assets imported. New CI pending; actual user library compatibility and PPTX import remain unverified.

## V3.0c reviewed native replacement and Windows DB fix

V3.0a Windows regression (47589941740) found SQLite handle cleanup error; explicitly close every connection after transaction. Added conservative single-root-object replacement, before/after preview, hidden retained original, outside-region RGBA guard and stale-plan/undo tests. Real user assets not available; region reconstruction and PPTX extraction remain open. Exact new head CI pending.

## V3.1a PPTX asset extraction foundation

Added local bounded PPTX ZIP extraction for original embedded SVG and explicit supported native basic shapes. Unsupported types counted, no raster fallback. Source untouched and no data sent. Asset viewport normalization precision fix; integration fixture tests. Real PowerPoint source/group fidelity remains pending. Exact head CI pending.

## V3.1b packaged AssetHub acceptance

Extend Windows build path filters to all application source/dependencies. Actual frozen smoke now creates local SQLite assets, seeds/deduplicates originals, extracts an explicitly colored PowerPoint native shape from a generated deck, inserts SVG, replaces a single asset, saves/reopens project, and exercises existing local web. Strict UTF-8 PPTX XML guard. New package and CI pending; no third-party assets or private user decks in repo.

## V3.1 native groups and legacy PPT

Preceding exact head 45d9974 all regression, real figure and portable smoke passed (47590469668/714/633). Native group adapter developed using real local medical decks: 151/152 rendered, eight independent comparisons seven >.99 and one .937. Integrated guarded library import and optional local legacy conversion, generated regression fixtures. Local actual native geometry test only; full integrated library import, packaging and Windows legacy conversion still need tests. No private source assets uploaded. Latest CI pending.

## V3.1.4 pinned Bioicons local Asset Store

Verified upstream tree at 30f1dd7: 2,830 SVG candidates, core permissive-license selection 940 (before format validation). Added explicit one-time download/cache, ZIP import, individual source/license metadata, dedup provenance table and GUI. Generated fixtures and actual upstream import CI. No private assets uploaded and no new third-party icon corpus committed. Actual pack count and latest package/CI pending; unsupported SVG features still require review.

## V3.1 SVG compatibility pass

Previous Bioicons actual import passed 521 new, 1 duplicate, 418 rejected / 940 candidates; archive 231509374 bytes; exact head 6dccd74 standard and EXE CI passed. Added bounded CSS cascade flattening, exact rendered-pixel guard, Inkscape inert metadata, root XML whitespace/zero offsets, full rejection histogram and fixture tests. Same pinned corpus rerun pending. No additional external library bundled; no claims of improved coverage before measurement.

## V3.2a native alignment and CSS guard follow-up

Added root-level isolated render-based alignment/equal-gap distribution with atomic transform and undo, bounded render budget and lock/reference guards. Old blanket stylesheet rejection regression changed to unsupported descendant selector; new unsafe-original-attribute test. Latest CI pending; no new third-party source reuse.

## V3.1 compatibility pass 2

Actual first CSS pass 557/940 compatible, 555 unique (+34 vs baseline), 383 rejected; same archive SHA256 ebee303b160c900ab713acf884a98bb8613771fb36857df8e27f5928303857c0. Full rejection histogram informed this targeted pass: Illustrator metadata, strict known standard DTD removal, preserved paint/text properties. No entity expansion, external DTD resolution, arbitrary CSS, image support or relaxed reference gates. New CI pending. Alignment exact head ebc4d13 CI pending.

## V3.2 portable asset credit review

Snapshot local library source/permit records at SVG asset insertion and replacement; persist in editable SVG and project. Separate credit TXT for review, hidden original excluded and unresolved older assets marked. Fixture tests for replacement, portable reopen and validation. No new third-party code imported. Exact head CI pending.

## Local Windows EXE and Cell runtime check (2026-12-06)\n\nBuilt a private one-folder EXE with the optional SIWC signature-verification dependencies. Packaged self-test passed Tk, worker tracing, project reload, loopback HTTP and local auth-library imports. Actual ChatGPT browser authorization, account eligibility and inference have not been tested. The build script now creates a new timestamped folder to avoid overwriting a running EXE.\n\nProvisioned `cell-su7free` outside the repository at exact commit `79244920f94b127e87fb958ab1b7418b25e70500` from a public mirror after the documented upstream URL returned 404. Its checkout is clean. The rebuilt EXE's actual worker processed a synthetic 240x160 diagram through `cell-precision`: SVG audit passed with three vector objects and zero raster nodes, and Microsoft Edge independently rendered the output. Seven Cell tests passed with the real pinned runtime, including Tk engine selection, worker tracing and 64-color output. This does not establish arbitrary scientific figure fidelity or native Office editability. The separately installed Codex CLI passed the local capability check and reported ChatGPT login; a real Codex conversion still requires the pinned Free-Svg runtime and per-image authorization and was not performed.\n\n## Local Codex runtime and automatic configuration (2026-12-06)\n\nInstalled the pinned Free-Svg tree and separate runtime under sibling `VectorStudio-Runtimes`; source commit and clean status verified, `local_runtime.py --status` reports ready with matching pins and tools. The next packaging update discovers runtime paths beside the EXE and the native Codex CLI installed for the current user, fills in Cell paths, preselects Codex when ready, and checks the CLI/runtime before an authorized task. No model dispatch or image upload was performed.\n\n## OCR-native text workbench visibility fix (2026-12-06)\n\nCell precision tracing preserves text appearance as vector paths, so those labels are editable as geometry but are not semantic text objects. The main OCR action was disabled whenever Codex was selected, and the OCR window did not inherit the discovered local Free-Svg runtime. The OCR workbench is now visible for PNG inputs with Codex selected; it routes text restoration through local Cell precision, inherits the local Free-Svg OCR paths, and keeps per-label approval. The vector editor tab is explicitly named “统一 OCR 文字属性工作台”. No image was uploaded during this change.\n\nPackaged EXE rebuild for this fix succeeded at `dist/build-20261206-231521-654/VectorStudioPro/VectorStudioPro.exe`; `package-smoke.json` reports PASS. The UI workflow is wired but was not manually exercised with the user’s figure in this build. The earlier output remains path based; create a new reviewed OCR result to get editable text nodes.\n\n## Dense SVG canvas picking fix (2026-12-06)\n\nThe editor's direct canvas picker capped candidate objects at 96 and rendered each candidate at full-document resolution. On the 1,149-object Cell output, clicks exceeded that budget and aborted selection. Picking now tests a pointer-sized crop and caches geometry bounds until the SVG changes. A local probe against `results/user-image-cell/cell-precision.svg` selected the top painted object at a title coordinate; first bound computation took 1.36 s and the repeated pick took 0.038 s. A fresh packaged build is pending.\n\nThe dense-SVG picker fix is packaged at `dist/build-20261206-232234-757/VectorStudioPro/VectorStudioPro.exe`. Its packaged self-test reports PASS. Direct picking was verified against the 1,149-object user fixture; a repeated pick takes about 0.04 s after its initial bounds cache. The independent render of the SVG is unchanged by this interaction-only update.\n\n## Three-panel editing workspace (2026-12-06)\n\nThe launcher remains a trace/import workbench and opens the editor in a separate window. The prior editor split the original and editable SVG across equal panes but did not include a compact side-by-side reference panel or an object-properties tab. The editor is now arranged as a left original/reconstruction comparison, a central editable SVG canvas, and a right notebook for object layers, OCR text properties, and selected-object attributes.\n\nThe three-panel editor build completed at `dist/build-20261206-232905-261/VectorStudioPro/VectorStudioPro.exe`; packaged self-test reports PASS. A Tk construction probe confirms three top-level panes and three inspector tabs. The importer/tracer remains the launcher window; use “编辑当前复刻图” after a trace to open this workspace. User-image visual interaction has not been manually reviewed in the packaged UI.\n
