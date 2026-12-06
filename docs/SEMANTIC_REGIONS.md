# V3.5.34.4 reviewed region grouping

This is a category-independent geometric matching stage, not automatic biological
segmentation. It accepts arbitrary user-reviewed labels and pixel polygons,
with no disease-specific recognition dictionary. The manifest is bound to the
exact SHA-256 of the input SVG. The pixel-aligned source and its reviewed
regions must share the same canvas. Region proposals from future visual
models must be reviewed before use.

CLI:
    python -m vectorstudio.semantic_regions cell64.svg regions.json --output grouped-output

regions.json contains source_sha256 and regions (an array of objects with id,
label, polygon: [[x,y],...] in native integer pixel coordinates). No overlapping
regions in this release. 1–24 reviewed polygons. Existing flat polygon
separation may be reused, but only if the original RGBA render is unchanged.
Conservative full-bounding-box containment selects eligible vector shapes.
Group ordering is tested by rendering before and after. A group must make
visible contributions inside its reviewed polygon, and no contribution
outside it. Any failed candidate is reported unresolved. Input is unchanged.

A partial_group is NOT an entire biological object. Shared or crossing paths,
background shapes, unsupported transforms/gradients and occluded geometry can
remain behind. A moved group can reveal missing edges or misplaced background
fragments, even when its initial appearance is pixel-exact. Do not cache such
groups as approved reusable artwork without visual extraction review.
Complete-object segmentation, foreground/background ownership and overlap
handling remain separate future gates. No automatic segmentation model is
called here. No private images are included in the repository.

CI tests arbitrary labels, actual group rendering, movement and undo.
The local cross-disease tests use user-provided reference images and reviewed
regions, and their results remain local. No claim of native Office or
Illustrator acceptance. Do not equate path counts or pixel-exact grouping
with complete semantic extraction.
