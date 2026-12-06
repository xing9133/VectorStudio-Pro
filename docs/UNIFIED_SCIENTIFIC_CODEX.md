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
and real rendering are reused. A bounded proof render checks actual visible contribution of required groups,
geometry and labels. Structural checks do not verify shape semantics, arrow
direction, exact reference fidelity, or publication suitability. Draft and final scientific claims require human review.

Output: drawing.svg, preview.png, task.json, report.json. The task JSON records
staged asset candidates, not proof that the agent used each asset. A new output
directory is required. Current local scene limit: 24 nodes/48 edges; SVG safety
limit 2 MiB/5000 elements. Actual live Codex visual quality, desktop runtime,
DeepSeek provider configuration, direct TT Image 2.6 SVG requests and native
export remain unverified or separate tasks.
CI mocks agent execution and checks actual local SVG processing; no paid model
requests.

## V3.5.28–29: actual local trace and proof tools

Desktop: AI drawing > Codex 自由绘图 / 精修. Review scene first, select original or reconstruct, optionally select reference, use a preexisting draft or the existing local fidelity tracer. Select installed native Codex executable and a new output folder. No credentials are requested by this dialog. A local user may need to install/login to Codex first. Packaged EXE interpreter availability must be verified on Windows; source Python installation is the currently intended proof-tool runtime.

Automatic local trace followed by agent refinement:

    python -m vectorstudio.scientific_codex scene.json --mode reconstruct --reference reference.png --trace-first --output hybrid-figure --consent

The staged skill invokes the local proof command using tool_python from task.json:

    python -m vectorstudio.scientific_codex check result.svg task.json --preview proof.png

The checker works on a temporary copy, never modifies the source SVG. It validates visible contribution on a proof render up to 1200px. A fully occluded or nearly invisible group may be rejected even if intentionally present. The user must review scientific identity, arrow meaning and aesthetics. Reference and draft comparisons use white-composited, bounded RGB SSIM and MAE, at common dimensions up to 1600px. They do not prove scientific accuracy, nor are they comparable to previous benchmark scores calculated at other sizes. Different draft aspect ratios skip baseline comparisons. The baseline SVG is retained in the result folder. A lower SSIM is not automatically rejected, since restoration of text/labels may change pixels; users choose whether to accept the new result. No extra AI generation request is made for comparison. No real Codex model output is tested by CI: the new hybrid regression runs the real local tracer and simulates the agent output.
