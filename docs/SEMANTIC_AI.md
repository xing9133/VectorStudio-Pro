# V3.5.34.4.1 Open-category AI object identification

The existing guarded Codex CLI is reused as the default vision proposal
provider. The optional DeepSeek Flash adapter uses the already supported
official Responses endpoint, one explicit paid request capped at 8192
output tokens. Neither provider receives SVG source, credentials in a
prompt, or permission to modify the source files. Only a white-composited
reference preview (maximum 1600px side) is sent. No automatic fallback,
retry, external tool installation or model-written SVG is accepted.

Source checkout CLI (select an original image that is pixel-aligned with
its existing Cell 64 or other compatible flat traced SVG):

    python -m vectorstudio.semantic_ai propose reference.png cell64.svg --provider codex --consent --output semantic-proposal

For DeepSeek, set DEEPSEEK_API_KEY locally and explicitly choose
--provider deepseek. A Codex binary can be specified with --codex.
Desktop: AI workbench > AI 通用对象识别. The proposal directory contains
proposal.json (native pixel coordinates), review.png (numbered outlines),
transport.json (provider metadata). Review all labels and outlines before
applying. The manifest binds the exact reference file and SVG SHA-256
and canvas. Edit the native integer polygon coordinates if necessary,
preserving the binding. Source dimensions alone do not prove registration.
Never treat proposals or model confidence as a biological ground truth.

    python -m vectorstudio.semantic_ai apply reference.png cell64.svg semantic-proposal/proposal.json --confirmed --output semantic-grouped

Desktop: 审阅后生成对象组. The existing semantic_regions engine selects
eligible paths, optionally separates disjoint compounds, and tests
painter order by actual rendering. The grouping result remains explicitly
partial_group or unresolved. The initial render must be pixel-exact.
Input files stay unchanged. The output directory is new.

Limitations: this is open-category approximate polygon localization,
not a learned pixel mask. Up to 24 disjoint polygons, each up to 128
vertices; nested/overlapping objects are listed as unresolved or rejected.
The model may mislabel, miss or poorly localize an object. Moving groups
can reveal leftover fragments, and precise segmentation / path ownership
is not yet implemented. A group cannot automatically enter the approved
asset vault. SAM integration, nested boundaries, movement residual review
and real multi-disease AI accuracy are subsequent gates. Tests simulate
both remote providers and execute real native grouping; no live account
call or scientific recognition quality is claimed by CI. Windows desktop
runtime and paid account eligibility remain unverified.
