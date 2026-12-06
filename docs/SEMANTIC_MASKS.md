# V3.5.34.4.2 native mask grouping

AI remains the open-category object decision maker. The optional local SAM 2.1
adapter uses the reviewed rough polygons from semantic_ai as pixel XYXY boxes
and deepest interior positive points. It selects a predicted binary mask
only if its dimensions, approximate overlap and leakage limits pass. Scores
are model estimates, not scientific or segmentation ground truth. Overlap
between candidate objects is refused rather than silently erased.

Install the official SAM 2 project (https://github.com/facebookresearch/sam2)
and compatible PyTorch in a source Python environment separately. Obtain a
trusted official checkpoint matching the SAM 2.1 config. This app does not
install packages, download models, request HF access, or auto-run remote
services. The checkpoint is hashed before/after inference. Packaged EXE
PyTorch/SAM runtime has not been verified. CPU or CUDA device is explicit.

Desktop: AI workbench > AI 通用对象识别; then SAM 精细轮廓; then 审阅掩膜并分组.
The latter displays each current hash-checked mask for individual review.
Original image and existing traced SVG must use identical pixel registration.
A user may reject the run or use the earlier polygon-only method instead.

CLI:
    python -m vectorstudio.semantic_masks refine reference.png cell64.svg semantic-proposal/proposal.json --checkpoint sam2.1_hiera_tiny.pt --config configs/sam2.1/sam2.1_hiera_t.yaml --device cpu --confirmed --output masks
    python -m vectorstudio.semantic_masks review reference.png cell64.svg masks/masks.json --output mask-review
    python -m vectorstudio.semantic_masks apply reference.png cell64.svg masks/masks.json --confirmed --output mask-grouped

Binary masks are lossless full-canvas grayscale PNGs, tied by SHA256 to
both reference and SVG, and to their local file content. Do not silently
replace a mask or edit a hash to bypass review. Output remains a candidate.
In mask matching, a supported path whose bounding rectangle intersects but
is not wholly within the mask can undergo a bounded isolated native-pixel
render to test its actual alpha footprint. This improves selection of
nonrectangular geometry without inventing new shapes. Crossing or unsupported
paths remain unassigned; only opaque simple flat artwork is supported.
Painter-order changes are rejected unless full RGBA pixels are identical.
The exact result is checked again after reopening.

Report lists mask coverage by actual changed pixels when each group is
removed, crossing paths and footprint matches. removed-NN.png shows the
image without the group; uncovered-NN.png overlays mask pixels not changed
by removal. These uncovered pixels can include background, occlusion, mask
errors and actual leftovers. They are diagnostics, not ground-truth residual
segmentation, and cannot establish completeness. No automatic reusable asset
approval. Human inspection, movement, and later AI feedback still needed.

CI runs real SVG matching and rendering with simulated SAM outputs.
It does not load neural network weights, validate official checkpoint
execution or measure recognition accuracy on the three private research
references. No paid request, no private figure upload.
