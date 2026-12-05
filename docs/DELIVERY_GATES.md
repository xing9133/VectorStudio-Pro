# V2.7 Final / V2.8 delivery gates

Core raster-to-vector algorithms are frozen. Do not chase SSIM 0.99. Keep 32/64-color presets and Auto Fusion. Quality targets on diagram benchmarks: native-size SSIM >=0.95, preferred >=0.98, MAE <=5; these are targets, not universal guarantees. Scientific correctness and object editability are independent checks.

- Final: explicit native scientific connectors, existing reviewed OCR, undo, lock, portable projects, and SVG/PDF export. No automatic causal inference. Real published figure cut accepted 1/8 paths at exact pixel gate; both gradient candidates rejected. Do not claim complete semantic segmentation.
- V2.8: Windows portable EXE candidate and localhost browser UI. Actual installation/launch/trace/export tests required; external optional Cell/Free OCR/AI/Office runtimes must remain separate unless licensing reviewed.
- V2.9: explicit opt-in AI service comparisons, no paid calls or user image upload in CI.
- V3.0 RC: real high-resolution user acceptance, Office/Illustrator editing, performance and error recovery. No public distribution until upstream licenses and dependencies reviewed.

Latest prior complete CI: 47542952540. Real published image: 47542952569, SSIM 0.974010. Private 2048px IPF baseline 0.980315 unscaled / 0.986567 bounded evaluation, pure geometry only; do not relabel as editable-text acceptance.
