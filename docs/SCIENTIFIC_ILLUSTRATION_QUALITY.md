# Scientific illustration quality gates

## Scope

Native components are editable, stylized schematics, not measured ultrastructure or structural biology data. Detail mode changes rendering and geometry only; it does not establish molecular conformation or experimental evidence. A receptor icon is not a validated model of a specific receptor.

## Three drawing paths

- Parametric schematic components: clear silhouettes, biologically meaningful topology and controlled editable parts.
- Reviewed professional vectors: source/license tracked; check scientific identity and intended use before publication.
- High-fidelity reconstruction: retain the existing engine, compare visual similarity, and separately inspect biological meaning. Pixel similarity does not establish scientific correctness or permission.

## Acceptance before publication

1. Scientific review: correct compartments, membrane orientation, subunits, relation direction, evidence vs hypothesis; label simplified structure where appropriate.
2. Layout review at target printed width: readable fonts, consistent outline weights, sufficient spacing, contrast and distinguishable colors, no clipping, unintended overlaps or decoration obscuring meaning.
3. Editable source: independent text/paths, reopening and editing, no hidden raster pretending to be vectors. Check actual export in PowerPoint or Illustrator where required.
4. Rights and attribution: verify each third-party asset and any target-journal requirements; pending source records are not publication clearance.
5. Actual render review: generate the contact sheet with `python -m vectorstudio.bio_gallery --output gallery`. The gallery is an inspection aid, not certification.
6. Complete mechanism figure review: at least one technical route, cellular mechanism and graphical abstract end-to-end, not merely individual icons.

Reference: Nature research figure guide:
https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/
https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/

The first molecular detail mode remains schematic. Fine anatomical shapes and biologically specific topology, publication-size checks, and real end-to-end visual benchmarks are future acceptance work. Do not claim that any component or figure is automatically journal-ready.
