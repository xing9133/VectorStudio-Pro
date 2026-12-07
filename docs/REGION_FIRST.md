# Region-first reconstruction, first implementation

User-requested parallel workflow, not a replacement for default full-image
Cell Precision 64. Import original, confirm illustration, click 框选区域复刻,
drag a rectangle, optionally refine via polygon lasso, run Cell64 locally,
review the transparent preview, export standalone SVG or open independent
object editor. The crop does not depend on whole-image trace. Rectangle mode
retains all content inside the box. A lasso is a manually reviewed silhouette,
not semantic segmentation. The native group contains original trace paths and
a native vector clip of a binary pixel mask. The upstream Cell engine composites
RGBA on white and creates a background shape; nearest foreground RGB extension
outside the reviewed mask followed by native clipping avoids opaque white
rectangular output. Partial original alpha is composited on white and explicitly
reported; not an alpha-matting or hidden-structure recovery algorithm.
Clipped paths may extend beyond the visible silhouette; internal geometry
editing and PPTX clip fidelity need separate testing. No embedded bitmap.
No automatic OCR, SAM inference or whole-canvas replacement in this first
increment. Backend accepts a registered binary mask for subsequent SAM use.
Strict SVG audit, outside-alpha proof, explicit review and no-clobber save.
Real workflow tests nine fixed development contours from three archived
published figures, records foreground RGB error and tests native group
move/undo and standalone export. No expert semantic accuracy claim.
