# Image-model-first scientific artwork integration

The V3.5 baseline's small graph fixtures validate execution, not publication-level illustration quality. Treat these as engineering smoke tests only.

## Four complementary routes

1. Direct SVG from supported OpenAI image models: gpt-image-2.6-sunburst/flare and compatible 2.5 variants, with project SVG access. API returns base64 XML, using a reference image and SVG author. No local PNG tracing required for this route. Local acceptance is deliberately strict (2 MiB, existing asset normalization limits; unsupported geometry refuses).
2. Isolated text-free scientific artwork: generate one component, review visual and biological identity, store in AssetHub, bind to scene ID. Labels and scientific relationships stay in native scene objects.
3. Image-first reconstruction: retain original high-fidelity engine, later add region-by-region segmentation, text recovery and independent semantic groups.
4. Structured native drawing: workflow and deterministic diagrams remain supported.

## Implemented CLI

Set OPENAI_API_KEY in the environment. No ChatGPT browser session reuse. Live API access is not validated by CI.

    python -m vectorstudio.image_svg_cli generate brief.txt --purpose figure --output direct-svg --consent

For reviewed isolated artwork:
    
    python -m vectorstudio.image_svg_cli generate cell.txt --purpose asset --output cell-svg --consent
    python -m vectorstudio.image_svg_cli import cell-svg/source.svg --purpose asset --library AssetHub --name "Reviewed cell" --output accepted-cell

Alternatively generate with --library and --name only when the user explicitly wants to cache unreviewed artwork; it is marked as review required. For import, source identity remains unverified. Do not imply an uploaded SVG came from an AI model unless its provenance is known.

    python -m vectorstudio.ai_draw revision scene.json
    python -m vectorstudio.ai_draw bind-artwork scene.json --node cell --asset-id HASH --library AssetHub --base-revision REVISION --output revised.json
    python -m vectorstudio.ai_draw render revised.json --library AssetHub --output result

The desktop AI workbench offers direct SVG, isolated SVG and local SVG import. Scene binding is currently CLI-only. Imported asset connectors are still static native paths. The strict vector checks do not certify semantic grouping, reference-image similarity, biological identity, scientific evidence, or publication rights.

## Real quality acceptance to complete

Use approved complex briefs with actual user-specified relationships, not invented results: cell membrane-to-nucleus mechanism (15+ semantic elements), multi-compartment graphical abstract, and branched experimental workflow. Compare full-figure direct SVG, assembled component SVG, and raster reconstruction; review source text/arrow correctness, element groups, independent edits, typography at print width, vector count and rendering. Inspect the actual output, including PowerPoint/Illustrator native application compatibility. Do not promote the baseline based solely on fixture tests or raw path counts.

Official reference: https://developers.openai.com/api/docs/guides/image-generation (Generate SVG output). API access and model availability are project-specific.
