# TT Image 2 low-cost candidate (experimental)

User-provided LK666 docs: https://mz.lk666.ai/apidoc#model/tt-image-2 (not directly accessible in this review).
Public protocol reference: https://github.com/lingkeai/ComfyUI-LingKe/blob/main/lingke_client.py (GPL-3.0 project, consulted for protocol; independent implementation, no upstream code vendored). The related public client uses /api/v1/media/generate, /api/v1/media/status?task_id=... and /api/v1/media/models?type=image. Its default hostname is not evidence that LK666 credentials work there. Other providers with identical model IDs have different endpoints. Do not guess the endpoint or send a key to a different service.

The adapter requires the actual verified HTTPS API base ending /api and an environment variable LK666_API_KEY. It does not assume the documentation page is an API base. If the user's actual documentation specifies another protocol, implement it separately after inspection. No real provider calls were made.

Commands:
    python -m vectorstudio.tt_image_provider --base YOUR_VERIFIED_BASE --consent models
    python -m vectorstudio.tt_image_provider --base YOUR_VERIFIED_BASE --consent submit brief.txt --purpose asset --size 1536x1024
    python -m vectorstudio.tt_image_provider --base YOUR_VERIFIED_BASE --consent status TASK_ID

Only one image per submission. No automatic resubmission. Polling timeout does not cancel or refund the cloud task. Confirm the actual account pricing first. Result URLs are raster candidates, not SVG or confirmed image bytes. Download manually from the account and use existing local PNG/JPEG reconstruction; inspect file dimensions. No automatic remote download or UI integration yet. Reference uploads are explicit, optional, and bounded. Do not upload unpublished sensitive content or patient data.

TT Image 2 related client reports no supported transparent-background or output_format control. Prefer clean white backgrounds for isolated art, then verified local segmentation and vectorization. Native labels and connectors should be rebuilt separately. Direct SVG route remains separate. Prices from other providers are not LK666 quotes.
