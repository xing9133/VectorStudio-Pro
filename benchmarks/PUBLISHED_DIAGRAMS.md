# Stage 3 public-source diagram baseline

Published examples, not generated fixtures and not clinical material. The original images, rasterized SVG, outputs, OCR models and font are not checked into this repository.

1. [LampFlowchart.png](https://commons.wikimedia.org/w/index.php?title=File:LampFlowchart.png&oldid=477122615), Ilkant, CC BY-SA 3.0 (also GFDL 1.2+). Use the exact original PNG, not its thumbnail or vector translation.
2. [FlowChart.svg](https://commons.wikimedia.org/w/index.php?title=File:FlowChart.svg&oldid=1123178225), Abbas2024, CC0 1.0. The benchmark rasterizes it with resvg-py 0.5.0, system fonts disabled, and the local DejaVu Sans Bold file pinned by SHA-256. Only visible nodes and printed text are annotated; missing nodes are not inferred from empty spaces.

Download URLs, payload digests, fixed canvas sizes, pixel boxes and links are listed in [published_diagrams.json](published_diagrams.json). The checker verifies the two originals and derived raster hashes and does not use the network, or overwrite the originals. In this run: Linux Python 3.12, Tesseract 5.5.0, separately obtained English tessdata_fast 4.1.0, and DejaVuSans-Bold.ttf (see checker for hash).

```sh
python -m benchmarks.published_diagrams /path/to/originals --tessdata /path/to/tessdata
# Override --font if the exact reference font is elsewhere.
```

Object match: same shape kind and bounding box IoU at least 0.5, one-to-one. Rounded rectangles, diamonds, parallelograms and bent arrows appear in the denominator even though they are unsupported. Link match: link glyph, direction and both visible endpoints must all match. OCR: raw whole-image labels matched to manually annotated phrase regions by word center; normalized English characters and numbers must match exactly. Punctuation and whitespace are not scored. A second run through the supported region API with **human-supplied exact text boxes** and local block OCR is a diagnostic only, not automatic detection or an acceptance score. Visual trace fidelity is computed by rendering the independent core SVG on white, then comparing mean RGB absolute error on the same canvas. Blank background affects this score.

| Source | Native objects | Suggested links | Whole-image OCR phrases | Human-region diagnostic | Visual trace MAE (0–255) | Vector/raster nodes |
|---|---:|---:|---:|---:|---:|---:|
| Lamp | 0/11 | 0/5 | 4/10 | 10/10 | 0.887 | 293/0 |
| FlowChart | 0/12 | 0/3 | 0/2 | 2/2 | 0.120 | 19/0 |

Current interpretation: the core trace reproduces their appearance as paths, not structured diagrams or editable text. Native shape recognition on isolated generated fixtures does not generalize to touching diagrams, mixed stroke/fill, or unsupported silhouettes. Text inside frames was missed; manually isolated recognition recovered it on this sample. The new region workflow lets the person mark those areas without changing the original; its tests verify returned coordinates. Automatic region detection remains unverified. These two English diagrams are development examples, not a broad estimate or a release/Stage 3 pass.

## Interior segmentation follow-up

Rerunning the same pinned originals and same match criteria after separating colored interiors from dark strokes recovered all six workflow nodes in Lamp, but none of its five attached arrows (6/11 objects). On FlowChart it recovered the decision diamond and square-corner rectangle (2/12 objects); the near-edge rounded nodes, parallelogram and arrows remain misses. Thus 8/23 objects total, 0/8 verified links. Whole-image and manually bounded OCR remained 4/12 and 12/12 respectively. Improvement is measured on the two development samples, not a general accuracy estimate.

## Attached-arrow follow-up

The candidate detector verifies a straight shaft, closed hollow head and facing colored nodes, and records directed SVG association metadata. Rerunning the exact same published sources yielded Lamp 11/11 objects and 5/5 links; FlowChart 2/12 objects and 0/3 links. Combined 13/23 objects and 5/8 links. Whole-image labels remained 4/12; human-defined region score remained 12/12. Unsupported bent and other arrow styles remain unresolved. These examples were used to guide development, so scores are not held-out estimates.

## Held-out WMF diagram

[Flow - Process Diagram.svg](https://commons.wikimedia.org/wiki/File:Flow_-_Process_Diagram.svg), Jorm (WMF), simplified SVG by Wikiwide, CC0 1.0. This third diagram was not used to tune the colored-node or arrow detector. The held-out manifest pins the original and derived raster SHA-256. Scoring covers its five major shapes, five connecting arrows, five graph edges, and 11 complete headings/list labels. The right secondary cards are excluded from the annotation scope; one heading is clipped in the reference raster. No held-out asset or output is checked into Git.

```sh
python -m benchmarks.published_diagrams /path/to/originals --tessdata /path/to/tessdata --held-out
```

Held-out result: **0/10** major native objects, **0/5** links, **9/11** whole-image phrases, **11/11** human-box diagnostic, trace RGB MAE **2.830** (3.013% of pixels above 32 maximum-channel error, 828 vector objects, 0 raster). The dominant node fill is neutral gray or white, with thin borders; arrowheads include diagonal and broad hollow styles. These misses show the two development figures are not representative. The held-out score is not acceptance, and it should be marked a development input if used to tune subsequent changes.
