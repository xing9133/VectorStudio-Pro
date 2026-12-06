# V3.5.24 complex scientific composition

This is a first hierarchical layout implementation, not publication-quality certification.

- Composition schema v1 wraps the existing scene; no old scene migration required. It supports up to 24 scientific nodes, 48 edges, 16 region frames, depth three. Regions and node slots are normalized to their parent's interior. A region is a visual rectangle with a title, not a verified anatomical boundary.
- Panel, compartment and inset frames are native editable SVG shapes. They are logical layout regions, not editable nested SVG groups. Artwork is fitted proportionally to its assigned slot. Layer number specifies painter order of node objects. Region backgrounds precede nodes; connectors follow nodes.
- Orthogonal router uses a visibility grid of inflated node/label footprints and a bend penalty. It reports unresolved routes rather than drawing through an obstacle. Edge crossings and shared routes are not yet optimized; region borders may be crossed. Routed edges are ordinary native paths, not dynamic connectors. Moving a node in the editor does not reroute it. Edit the composition and regenerate to recalculate.
- Text labels remain live SVG text. Edge label placement is best-effort; unresolved labels are recorded. Hypothesis/evidence categories are visually distinguished. Explicit source scientific graph is preserved.
- ChatGPT official subscription interface proposes only geometry and region labels. User review is necessary for region localization, scientific interpretation, visual quality, and rights. Live account eligibility is not tested; no paid fallback.
- Asset-first retrieval remains default; unresolved asset queries may require manual selection. No paid image generation.

Desktop: AI drawing > Complex composition workbench. Load an example or JSON; optionally use the authorized subscription model to propose composition for the current scene. Review, then open native editable SVG.

CLI:
    python -m vectorstudio.complex_draw example --output example.json
    python -m vectorstudio.complex_draw render example.json --native-only --output example-figure
    python -m vectorstudio.complex_draw render example.json --library AssetHub --output asset-first-figure

The native-only example is a synthetic 18-node engineering fixture, not actual experimental evidence. Test SVG export and reopen, raster preview, diagnostic report, and obstacle routing. The example uses native components and generic rectangles rather than a fully curated professional illustration collection. Inspect output artifacts before claiming visual quality. Actual native PPTX/Illustrator editability, true membrane boundary geometry, inset source callout linking, layer grouping, edge-edge crossings, font collision, dynamic rerouting and live AI quality remain to be improved.
