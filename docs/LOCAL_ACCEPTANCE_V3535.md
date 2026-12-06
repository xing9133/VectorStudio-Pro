# V3.5.35 focused local acceptance (source test build)

Product direction: preserve high-fidelity geometry and improve independent
editing. Original AI drawing, automatic layout, complex scene authoring and
direct full SVG generation are retained as experimental code and are not the
default workspace. No assets, providers, projects or CLI commands are removed.

## Local installation on Windows

Install Python 3.12 with Tk and Git first. Clone the repository or update an
existing clean checkout (do not discard local edits). From PowerShell inside
VectorStudio-Pro:

    .\scripts\install_local_windows.ps1

If PowerShell policy prevents the script from running, use these equivalent
manual commands rather than bypassing the machine policy:

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -c requirements-stage1.lock .
    .\.venv\Scripts\python.exe -m vectorstudio.desktop

The script installs the main Python project, not Codex, SAM, Cell runtime,
Office or Illustrator. Optional -WithSubscriptionAuth adds the existing
experimental SIWC dependency; it is not required for Codex CLI semantics.
-Launch opens the desktop after successful installation.

## First real Codex acceptance

Install an official native Codex CLI executable and authenticate using your
account separately. No API key is needed for the subscription-login route,
subject to actual account availability and usage limits. Windows requires
codex.exe rather than an npm .cmd shim.

    & "D:\Codex\codex.exe" login
    & "D:\Codex\codex.exe" login status
    .\.venv\Scripts\python.exe -m vectorstudio.codex_skill doctor --codex "D:\Codex\codex.exe"

Replace the example path. More tools > Codex local environment check performs
the same flag/version check; it is not proof of live login or inference.

1. Use your existing source PNG and aligned Cell64 SVG (no Cell runtime
   installation needed for this first test).
2. Main window > AI 语义重建 > AI 通用对象识别; choose Codex, executable,
   local output directory, and authorize sending the reference preview.
3. Inspect proposal.json and review.png; correct polygons if necessary.
4. 审阅后生成对象组; confirm current outlines, save grouped.svg and report.json.
5. Open existing SVG directly, optionally choose the registered reference,
   and move individual groups. Record leftovers, wrong names, missing
   objects, latency, failures and actual user-visible quota consumption.
6. Test all three local research images separately. Keep unpublished inputs
   and outputs private; do not add them to GitHub or issue trackers.

The first round does not require SAM, DeepSeek API keys, or experimental SIWC.
If local proposals are insufficient, optionally configure SAM 2.1 later
(see SEMANTIC_MASKS.md). Existing asset insertion and replacement are in the
vector editor. Local SVG repair is a core workflow. More tools > 高级实验功能
or the semantic window's opt-in switch shows the previous original drawing
tools without deleting any of them. Independent SVG export uses the existing
validated export dialog; native Office/Illustrator compatibility is still
a separate acceptance gate.

No EXE release is claimed here. GUI smoke uses real Tk, mocked file picker
and editor/export opening where indicated; it is not an actual live model or
Windows user-machine installation test. No provider fallback, automatic
model installation or paid request is made by setup or smoke tests.
