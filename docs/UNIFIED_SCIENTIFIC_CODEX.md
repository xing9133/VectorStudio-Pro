# Unified scientific Codex workflow (V3.5.27)

Do not maintain separate agents for every drawing mode. Reuse the existing
codex_skill guarded subprocess and native editor. The old pinned Free-Svg
reconstruction command remains unchanged for pure image tracing.

New entry: python -m vectorstudio.scientific_codex
- Original: provide a reviewed scene JSON (ai_scene v1), optional brief/reference.
- Reconstruct: provide reviewed scene and source PNG/JPEG. Canvas follows source.
- Hybrid: add --draft with an SVG previously produced by local tracing or composition.

Examples:
    python -m vectorstudio.scientific_codex scene.json --output new-figure --library AssetHub --consent
    python -m vectorstudio.scientific_codex scene.json --mode reconstruct --reference reference.png --draft traced.svg --output revised-figure --consent

Use an installed native Codex CLI and preauthenticated account. The new
subprocess excludes API-key environment variables, ignores user configuration,
uses workspace-write sandbox, disables command network and web search. It does
not guarantee subscription billing eligibility; the local account must be
verified. Never inject tokens or use a browser session cookie. An actual model
call requires per-task consent; the user must be entitled to send the scene,
selected assets and optional reference/draft. No automatic paid fallback.

The temporary task directory contains the validated scene, drawing brief,
bounded selected local SVG copies with provenance, optional input PNG and
validated draft, and a staged scientific-vector-drawing SKILL.md. The source
library is not modified. Existing task inputs are hashed and checked before
publishing. Output must be static SVG, match canvas dimensions, and have required
node/edge groups with geometry and native labels. The original safe SVG audit
and real rendering are reused. Structural checks do not verify visual group
visibility, shape semantics, arrow direction, exact reference fidelity, or
publication suitability. Draft and final scientific claims require human review.

Output: drawing.svg, preview.png, task.json, report.json. The task JSON records
staged asset candidates, not proof that the agent used each asset. A new output
directory is required. Current local scene limit: 24 nodes/48 edges; SVG safety
limit 2 MiB/5000 elements. CLI-only first implementation. Actual live Codex
visual quality, desktop integration, DeepSeek provider configuration, direct TT
Image 2.6 SVG requests and native export remain unverified or separate tasks.
CI mocks agent execution and checks actual local SVG processing; no paid model
requests.
