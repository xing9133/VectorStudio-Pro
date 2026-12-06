# V3.5 AI scientific drawing workbench

## Status and boundaries

This is the first integrated implementation of V3.5.1–9, not a release certification. Existing reconstruction engines are unchanged. The model proposes constrained JSON; the local engine generates editable SVG. Scientific claims, graphical meaning and artwork rights require review. A passing vector audit is not journal approval.

| Stage | Implementation |
|---|---|
| 3.5.1 | Strict schema v1, bounded fields, evidence status, no executable markup |
| 3.5.2 | Bilingual local asset search, explicit ID or unique exact concept match; provenance retained |
| 3.5.3 | Stable graph-ordered grid, serpentine workflow, node overlap and straight-edge obstruction diagnostics |
| 3.5.4 | Explicit relationship grammar offline; free-text proposal via opted-in provider |
| 3.5.5 | Explicit workflow steps, native nodes and arrows |
| 3.5.6 | Three-section graphical abstract constructor, editable professional cells and organelles |
| 3.5.7 | OpenAI, DeepSeek and exact HTTPS OpenAI-compatible chat completions endpoint |
| 3.5.8 | Revision-checked restricted edits; separate scene copy, no overwriting existing manually edited SVG |
| 3.5.9 | Three actual generated SVG/PNG examples, reopen checks and cross-platform regression |

The full AI automatic biological search/ranking, general obstacle routing, precise label collision checks, arbitrary free-text offline reasoning and automatic publication quality certification are not implemented. Model API transport is tested with mocks; live credentials and chosen model behavior are not verified by CI. ChatGPT web subscription is not an API key, and no web-session token/cookie automation is included. Some models may reject the common temperature/chat parameters; provider-specific support remains to be tested. Asset links are static until arbitrary vector anchors are implemented. Complex gradient PPTX remains unsupported; Illustrator native-app acceptance is separate.

## Desktop

Use the new AI drawing button. Choose mode, title and explicit input. For model proposals, choose provider/model, set the key in the named environment variable and explicitly enable consent. Review or edit JSON, then open a fresh native editor document. Save the scene JSON separately for later revisions. Existing manually modified drawings are not replaced.

## CLI examples

Create relations.txt containing:
    ? Regulator A -| Transporter B
    ? Transporter B -> Lipid efflux

Then:
    python -m vectorstudio.ai_draw mechanism relations.txt --title "Hypothesis" --output mechanism.json
    python -m vectorstudio.ai_draw render mechanism.json --output mechanism-output
    python -m vectorstudio.ai_draw revision mechanism.json

Workflow: create steps.json containing a JSON array of actual procedure labels, then:
    python -m vectorstudio.ai_draw workflow steps.json --title "Experimental workflow" --output workflow.json
    python -m vectorstudio.ai_draw render workflow.json --output workflow-output

Graphical abstract: create sections.json as an array of three objects, for example {"kind":"microglia_pro","label":"Cell context"}, {"kind":"mitochondrion_pro","label":"Organelle process"}, {"kind":"concept","label":"Outcome to verify"}. Then:
    python -m vectorstudio.ai_draw abstract sections.json --title "Overview" --output abstract.json
    python -m vectorstudio.ai_draw render abstract.json --output abstract-output

Asset search:
    python -m vectorstudio.ai_draw assets "小胶质细胞" --library /path/to/AssetHub

Set node kind to asset with explicit asset_id or unique asset_query. Render with --library. No automatic download; ambiguous matches refuse.

Online:
    python -m vectorstudio.ai_draw propose description.txt --provider openai --model YOUR_MODEL --consent --output proposal.json

Use OPENAI_API_KEY or DEEPSEEK_API_KEY in the process environment; for compatible provider supply --endpoint with exact HTTPS chat/completions URL and --key-env. No keys in scene files. Review proposal.json before render. A model may still propose inaccurate biology; schema validation does not prove facts.

Local revision:
    python -m vectorstudio.ai_draw patch original.json patch.json --output revised.json
    python -m vectorstudio.ai_draw render revised.json --output revised-output

Patch contains base_revision (from revision command) and operations with op palette, label, position, params or edge. For remote edit proposal use propose-edit with scene and instruction text, provider options and explicit consent; then inspect patch and apply. Do not paste secrets or patient information into remote prompts.

## Acceptance

    python -m unittest discover -s tests -p test_ai_draw.py -v
    python -m vectorstudio.ai_acceptance --output acceptance

The acceptance output includes actual SVG, PNG, scene and reports for mechanism, workflow and graphical abstract, plus revised scene. Compare the artifacts at intended publication sizes. Cases are illustrative, not experimental findings. No real provider credentials are required for these tests.
