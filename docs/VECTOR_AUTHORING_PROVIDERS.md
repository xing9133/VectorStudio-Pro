# V3.5.30–31 vector authoring providers

## DeepSeek
Official references: https://api-docs.deepseek.com/guides/responses_api/ and
https://api-docs.deepseek.com/guides/vision/. DeepSeek also documents using its
provider in Codex. This implementation deliberately does not modify the user's
global Codex configuration: it sends a bounded task packet directly to the
official Responses endpoint, then uses the same local SVG safety, structure,
visibility and reference comparison as Codex. It is not an autonomous Codex
agent, and does not execute model-written code or request web tools.

Default remains Codex. Explicitly set DEEPSEEK_API_KEY locally and select:
    python -m vectorstudio.scientific_codex scene.json --provider deepseek --model deepseek-flash --reference reference.png --output deepseek-figure --consent
The Flash model supports images; v4-pro is text-only in this adapter.
The packet contains scene/brief and selected local SVG/draft content; the
reference is resized to at most 1600px. The JSON text packet is limited to 1 MiB.
One request only, default max_output_tokens 16384 (1024–32768), no automatic
retry or paid fallback. An output token cap is not a total cost ceiling.
Token usage is recorded when returned, not a price quote. Very large drawings
may exceed model context or the local strict SVG limit. Review scientific
identity, semantics, aesthetics and output rights. No actual live account
request was made by CI.

## TT Image 2.6
The LK666 documentation URL supplied by the user could not be read; the live
2.6 model identifier, pricing, request/response schema and result retrieval
remain unverified. The existing tt-image-2 raster candidate adapter is
unchanged. No guessed SVG endpoint is called.

Download the actual original SVG from the provider's web UI. In AI drawing,
choose TT 2.6 SVG cache for full figures, or in Generated Asset Vault register
a tt_image_2.6 single-object task and import the file for review.
CLI:
    python -m vectorstudio.tt_svg_import downloaded.svg --purpose figure
    python -m vectorstudio.tt_svg_import cell.svg --purpose asset --query "specific cell morphology" --prompt brief.txt
Full figures are stored by SHA256 in AssetHub/generated_assets/figures/
with original.svg, normalized editable.svg, preview.png and report.json.
Reuse the original locally instead of regenerating. Single text-free
illustrations follow existing vault review and approved SVG reuse workflow.
Source identity is user-reported. Strict local SVG normalization can reject
unsupported constructs and uses a bounded preview viewport; the original bytes
are retained for accepted files. Native text and groups are counted, but no
claim of correct semantic groups or native PowerPoint/Illustrator behavior.
No network calls or charges occur during import. Actual generated provider
samples have not been supplied or tested yet.
