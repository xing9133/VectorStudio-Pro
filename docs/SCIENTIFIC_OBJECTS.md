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


## V3.5.39–40 first nested editing increment

Manual contour extraction now uses the existing precise footprint mode as well
as conservative disconnected polygon splitting. This does not cut continuous
cross-object paths. Enter/leave group scope selects immediate child groups
without accidentally selecting the entire cell; deep path mode remains available.
Reviewed/candidate scientific parent groups support sibling promotion, nested
copy/paste, duplicate, delete, and standalone SVG export with retained affine
ancestors. Non-neutral parent presentation, mixed-level selections and locked
objects are rejected. Nested asset replacement and fully automatic hierarchical
recognition are not implemented here. Regression fixtures are synthetic.
