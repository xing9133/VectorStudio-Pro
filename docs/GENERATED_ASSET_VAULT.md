# Generated Asset Vault (V3.5.19–20)

The vault is stored in the configured AssetHub root under generated_assets/:
- vault.sqlite3: local jobs, prompt hashes, provider, task ID/cost when recorded, candidates, review events.
- raw/: immutable SHA-256-named original files and separately attached SVG outputs.
- thumb/: local previews.

No API key, cookie or signed result URL is stored. Source provider is user-reported unless separately verified. Originals remain byte-identical; identical content is stored once even when linked to multiple jobs. Style and qualifiers are part of the concept key: activated/ramified etc. are not interchangeable. Exact concept-alias keys are a conservative first-stage reuse method, not visual similarity matching.

Open AI drawing > Generated Asset Vault. Register a missing job (or use the manual ChatGPT batch), download artwork manually, select job and import original. Raster artwork remains a reference; copy its local path into the existing reconstruction workflow, then attach a vetted SVG. Approve after checking scientific identity and rights. Approved SVG enters the standard editable AssetHub with provenance and source job reference. No journal publication certification. Reject/revise/duplicate are explicit review outcomes; no automatic paid retry.

The manual ChatGPT batch reserves missing artwork jobs in the vault and suppresses already registered concepts. View pending prompts in vault history. The CLI batch/bind retains task association.

TT Image 2:
    python -m vectorstudio.tt_image_provider --base YOUR_VERIFIED_BASE --consent submit brief.txt --purpose asset --query "specific missing concept"
A same-concept same-style active or previously closed job blocks a new paid submission, irrespective of provider. A closed rejected/revise job can be explicitly retried via --retry-reviewed. A submission is marked uncertain before sending; timeout/error does not silently resubmit. Verify provider task history before resolving an uncertain task. CLI asset submission is explicit, not automatically invoked by drawing. Full-figure generation is separate. Actual LK666 endpoint and account access remain unverified. Result downloads remain manual; no real paid requests in CI.

Known limits: first-stage cache key ignores prompt changes within the same concept/style; use a distinct scientifically specific query or style for a genuinely different variant. No vectorization quality metric, near-duplicate visual embeddings, actual cost reconciliation, database-backed usage accounting, or direct raster-to-vector handoff button yet. Back up the complete AssetHub directory. Approvals across the vault and AssetHub use separate databases; a crash may leave an already imported SVG, but content-addressed reimport is deduplicated. Tests verify local behavior and mocked transport, not live generation.
