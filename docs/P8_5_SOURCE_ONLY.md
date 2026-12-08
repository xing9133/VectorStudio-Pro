# P8.5 source-only product hardening

User requested no EXE build or packaging. Do not invoke build_exe.bat, PyInstaller, Windows portable workflow or installer construction during this phase.

## Changes
- Separate Cell and Free-Svg root discovery, including sibling and user-home runtime folders; no external processes at detection time.
- Blank saved paths are automatic on startup; nonempty saved paths remain explicit. Cell readiness requires app.py and a Python file; this is not a runtime version or integrity certification. Existing pinned runtime verification remains unchanged.
- Source Windows setup handles a missing py launcher when Python 3.12 is available and checks dependency consistency. No auto-download, credential handling or AI calls.

## Size reduction candidates (not executed)
P8.4 baseline: 340977807 directory bytes, 147029058 ZIP bytes, 19959812 executable bytes. FFmpeg video DLL: 41171968 bytes; candidate for future exclusion only after verifying still-image imports and all supported source/export paths. Do not remove numerical DLLs by filename or alter precision. No new bundle metrics claimed.

## Acceptance
Source-only regression: test_runtime_settings.py and existing platform regression. Windows source setup must be checked on an actual Windows machine. New EXE size/startup results and clean-install certification are deferred until user authorizes packaging. Keep Cell Precision 64, object recognition, manual repair and opt-in OCR unchanged. No public redistribution pending license clearance.
