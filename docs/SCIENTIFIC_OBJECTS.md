# Scientific object editing — V3.5.36 initial increment

- Canvas hits expand manually named logical sets by default; deep path mode bypasses expansion.
- Confirm reviewed root selection as one named SVG group only if full-frame RGBA rendering is identical. Noncontiguous members are tried conservatively; no forced regrouping.
- Export selected roots as tightly cropped transparent native SVG, with definitions, strict SVG audit, and pixel-exact crop check. Existing files are not overwritten.
- A confirmed root group uses existing transform, clipboard, delete, and asset replacement features.
- Tests added for synthetic noncontiguous set selection, promotion, export, duplication, movement, deletion and partial-set rejection.
- Not yet verified on a real complex Cell Precision image. Automatic complete object detection, nested cells and overlapping/occluded anatomy, path ownership splitting, and real model acceptance remain open. No claim of completeness from pixel equality. EXE packaging remains paused.


## V3.5.37–38 initial editor integration

The existing AI bounding-box proposal may locate the object; in the editor choose
Precision → contour extraction, trace the contour over the current vector preview,
then inspect the original, isolated, and removed views before applying a candidate.
This is manual contour review, not a new automatic AI or SAM integration.
A neutral Graphics wrapper may be flattened on a trial copy only if pixel exact.
Undo restores the original wrapper and painter order. Stale proposals are rejected.
Objects are marked candidate, never certified complete by the grouping algorithm.
