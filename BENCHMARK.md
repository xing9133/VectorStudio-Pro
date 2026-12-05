# V2.0 benchmark protocol

The corpus generator produces 30 original diagrams at 640×400: six mechanism, six cell-structure, six pathway, six flowchart and six Chinese hospital-slide mock diagrams. Six variants per family intentionally vary palette, scale/spacing, arrowheads or inhibition bars, loops, compound holes and selected scientific glyphs. This is a controlled synthetic corpus, not 30 independent real-work figures, and nothing in it depicts patients or study results. There are 90 exact reference labels and a SHA-256 for every original. Fonts are supplied by the evaluation host, not bundled. The benchmark never uploads these fixtures.

## Reproduce

Use Python 3.12, pinned upstream checkouts under `upstream/`, separately prepared runtimes for Free-Svg and cell-su7free, and Latin/CJK fonts that include the tested symbols. The benchmark Python additionally needs Pillow, NumPy, defusedxml and resvg-py. Prepare Free-Svg before starting, with `FREE_SVG_HOME` and its published local tools; the benchmark disables auto-provisioning. To run Tesseract OCR supply Tesseract plus a directory with `eng.traineddata` and `chi_sim.traineddata`. Use a new output directory.

```sh
python -m benchmarks.v2_compare \
  --out results-v2 --upstream upstream \
  --free-python upstream-env/free/bin/python --free-home /absolute/local/free-home \
  --cell-python upstream-env/cell/bin/python --tessdata /absolute/local/tessdata \
  --latin-font /absolute/local/DejaVuSans.ttf --cjk-font /absolute/local/NotoSansCJK-Regular.ttc
```

The comparison CLI checks both upstream Git pins and tracked changes and passes the same normalized result contract through two independent subprocess adapters. It does not modify or import either upstream into the shipped app. Result fields include RGB mean absolute error and percentage of high-error pixels (independently rasterized on white with resvg), command wall time, SVG bytes, editable geometry/live text counts, path command letters (a complexity proxy), and exact reference labels found. Count alone is not a measure of semantic editability. Exact label matching uses Unicode NFC, ignores case and whitespace, but preserves symbols. An outlined label never counts as recovered editable text. OCR misses do not count as successful recognition just because SVG structure passed. Geometry-only modes are not OCR comparators. Timing is indicative, includes process startup, and is not a hardware-independent latency claim. RapidOCR pipeline time includes two extra process starts. Do not use this synthetic benchmark alone to choose clinical or scientific production defaults.

The native PPT differential is separate: independent OOXML, rotation/text, two-slide preservation, ring-centre pixel on an independent render, and downstream SVG feature compatibility. See [source audit](docs/V2_UPSTREAM_AUDIT.md). No actual PowerPoint/Illustrator GUI or commercial service acceptance is claimed.

## Observed; Python 3.12.16, Linux, 3-worker runs

| Mode | Passed | RGB MAE ↓ | Pixels >32 % ↓ | Wall sec | SVG bytes | Geometry | Path command proxy | Editable labels (exact) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| free_style | 30/30 | 0.633 | 0.746 | 4.480 | 55,223 | 108.5 | 1702.0 | n/a |
| free_fidelity | 30/30 | 0.633 | 0.746 | 4.171 | 55,223 | 108.5 | 1702.0 | n/a |
| cell_contour | 30/30 | 2.919 | 2.553 | 0.515 | 13,634 | 19.0 | 1120.0 | n/a |
| cell_precision | 30/30 | 0.031 | 0.000 | 0.833 | 93,393 | 83.0 | 9008.0 | n/a |
| cell_vtracer | 30/30 | 2.537 | 1.679 | 0.515 | 39,461 | 56.5 | 917.5 | n/a |
| cell_ocr | 30/30 | 1.098 | 0.838 | 1.067 | 84,566 | 77.0 | 7521.0 | 6/90 |
| free_ocr | 30/30 | 1.828 | 1.530 | 5.511 | 16,744 | 41.0 | 494.0 | 82/90 |
| cell_auto | 30/30 | 0.031 | 0.000 | 0.849 | 93,393 | 83.0 | 9008.0 | n/a |

All numbers except pass/label counts are medians. Free style and fidelity gave byte-identical output on all 30 samples; cell auto likewise matched precision byte-for-byte. More diverse/complex data are needed to distinguish those profiles. Free-Svg OCR: **82/90**, including **18/18** Chinese and **64/72** other labels. Cell-SU7Free precision with local Tesseract: **6/90**, including **0/18** Chinese with the selected language pack and defaults. These results are pipeline-specific, not a general OCR engine ranking. The wrong text must remain a suggestion; never overwrite the scientific source. No OCR mode is accepted for unattended use.

Parent process metrics: OpenCV 5.1.0.95 in Free-Svg vs 4.14.0.94 in Cell-SU7Free; resvg-py 0.5.0; RapidOCR 3.10.0/ONNX Runtime 1.32.0; vtracer 1.0.0. See reproducible hashes in [manifest](docs/v2-corpus-manifest.json).
