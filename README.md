# VectorStudio Pro

## 当前开发阶段：V3.5.35（2026-12-06，源码测试版）

**AI 驱动的高保真科研图形矢量重建与专业编辑工作站。** 默认分支 `main` 已包含 V3.5.34–V3.5.35 的主要源码；这不是正式 EXE 或 GitHub Release。Python 包元数据目前仍为 `0.1.0.dev1`，与开发阶段编号不同，待正式打包前统一。

### 当前功能与验收状态

| 功能 | 当前状态 |
|---|---|
| Cell Precision 64、多引擎矢量复刻 | 已实现；实际引擎需另行准备 |
| 图形与原生文字层分离、固定文字遮罩保真度 | 已实现，需核对残留与遮罩 |
| OCR 文字属性表、原生文字批量编辑 | 已实现；统一文字表专项 Windows/Linux 测试通过 |
| Codex / DeepSeek 开放类别识别 | 接口与审阅流程已实现；真实账户推理待实机验证 |
| SAM 2.1 精细分割 | 可选本地适配器；模拟掩膜回归通过，实际模型权重与分割质量待验收 |
| 语义分组及局部精修 | 支持候选分组；尚不能保证完整独立对象提取 |
| 矢量编辑、素材库、SVG/PDF/PPTX 导出 | 已有实现；复杂图及 Office/Illustrator 实机兼容仍待验证 |
| TIFF/PNG/JPEG 自定义 DPI 专业导出 | 待开发 |
| AI 自由绘图 | 默认隐藏于高级实验功能，不再作为重点 |

### 现代桌面 UI 预览（V3.5.35 收尾改造）

界面采用统一蓝灰色设计系统、深色侧栏、双图预览卡片、分类编辑菜单和三栏编辑工作区。OCR 默认折叠高级设置。配置 AI 账号不会改变默认离线复刻引擎。已有命令保留，未修改矢量算法。

- [第一版新版 UI 实际截图与双平台 GUI 回归](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47669737165)：通过，使用合成示意图。
- [第一版 Windows x64 便携测试包](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47669646867/artifacts/15996286521)：打包和 EXE 自检通过。解压完整目录后运行 VectorStudioPro.exe；外部引擎与 AI 账户仍需单独配置。
- [第二轮视觉微调的源码回归](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47670051808) 与 [便携包构建](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47670051829)：本次文档更新时尚未核实完成。

以上是预览测试包，不是正式公开发行；不同 Windows 屏幕分辨率、125%/150% DPI 缩放及真实用户操作需要实机检查。自定义 DPI 位图导出仍待开发。

### 当前开发约束：暂停 EXE 打包

`windows-portable.yml` 已改为仅手动触发；日常源码提交不再自动打包 EXE，已有历史测试包保留。当前优先优化真实桌面操作体验，运行 Windows/Linux 源码 GUI 回归，而非发布安装包。

新增“运行环境与 AI 设置”：集中保存 Cell、Free-Svg OCR 和原生 Codex 的本地路径（不保存密钥），配置 OCR 不再依赖 Codex 安装。路径存在仅表示已配置，不代表通过版本、依赖或账户验收。新增快速入门及 Ctrl+O 导入入口；窗口初始尺寸按屏幕范围调整。当前小屏幕与设置回归：[源码专项测试](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47671090271)，本次文档更新时尚未确认结果。文件拖拽、真实高 DPI Windows 适配、正式品牌资源、DPI 位图导出仍待完善。

### Cell Precision 编辑修复（源码验收阶段）

- 普通 Cell Precision 描摹的文字仍是轮廓路径；新增原生文字数量提示、直接 OCR 恢复入口，并支持 JPG 参考图的本地 PNG 工作副本。
- 密集路径命中改为局部原生渲染、按需缓存和首个命中即停止；可选择组内路径。已有复合路径不代表独立生物对象，框选空间拆分仍要求像素一致。
- 新增保留底稿文字回填：仅尝试已核对的平坦背景文字框；复杂背景、重叠区域或不支持的 SVG 结构拒绝或跳过。需要核对框内是否误删结构。不安装 OCR 时也可手动录入并校对。原始 SVG 不被覆盖。
- [密集 SVG 实际 Tk 点击、编辑与撤销双平台专项](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47672494442) 已通过；[保留底稿文字回填专项](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47673006936) 与 [最新手动录入整合回归](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47673089380) 仍需核实。真实科研图独立细胞提取和实际 OCR 推理仍待进一步验收。
- 暂停 EXE 打包；旧 EXE 不会自动包含源码修复。

### 文字恢复与局部编辑操作改进

- [上一轮保留底稿文字回填与手动录入专项](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47673089380)：Windows/Linux 均通过。
- 主窗口 OCR 恢复入口现在携带已经完成的复刻 SVG 快照。点击「框选录入文字」，在原图拖动选框并输入内容，人工批准后可尝试「保留底稿回填」。无需安装 OCR 或 Cell 即可尝试平坦 SVG 的手动局部恢复；自动 OCR 与整图重描仍依赖相应运行环境。取消框选不修改标签，复杂背景、旧字与图形重叠等必须核对。
- 局部路径拆分支持受限的纯结构 Graphics 图层和框内完整的原生线段、矩形、圆形、椭圆；不自动切断跨界线段。几何拆分仍须通过全图像素一致性验证，之后才允许移动、改色。
- [本轮专项源码测试](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47715119001)：新增真实 Tk 鼠标框选到文字回填的测试及结构图层拆分测试，文档更新时尚未确认结果。不代表真实神经网络 OCR、完整语义对象提取已通过。
- EXE 打包继续暂停（仅手动触发）。DPI 导出尚未完成。

### Windows 快速开始

安装 Python 3.12（含 Tk）及 Git。首次克隆：

```powershell
git clone https://github.com/xing9133/VectorStudio-Pro.git
cd VectorStudio-Pro
.\scripts\install_local_windows.ps1 -Launch
```

已有源码：先确认本地修改已妥善保存，在干净的仓库执行 `git pull --ff-only`，再运行安装脚本。脚本只准备 Python 项目，不自动安装外部 Cell/OCR/SAM 模型，也不调用付费 AI。

若 PowerShell 策略不允许执行脚本，参阅 [本地安装与真实 Codex 验收](docs/LOCAL_ACCEPTANCE_V3535.md) 的手工安装步骤。第一轮可直接导入已有 SVG 和对齐原图，使用已登录的原生 Codex CLI，暂不安装 SAM。

### 最新模块与文档

- [图形与文字层分离](vectorstudio/manual_label_layers.py)、[非文字区域保真度](vectorstudio/graphic_metrics.py)
- [开放类别 AI 识别](docs/SEMANTIC_AI.md)、[语义区域分组](docs/SEMANTIC_REGIONS.md)
- [SAM 2.1 掩膜分割](docs/SEMANTIC_MASKS.md)
- [文字属性表](vectorstudio/text_table_ui.py)、[OCR 校对界面](vectorstudio/ocr_dialog.py)
- [当前验收状态](PROJECT_STATUS.md)

### 最新已核实回归（源码快照 b40df349）

- [统一文字表专项](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47645395675)：Windows、Linux 均成功。
- [完整离线引擎回归](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47645395688)：Windows、PPTX visual、vector PDF 成功；Linux 外部 Cell 引擎准备阶段失败。
- [真实科研图回归](https://github.com/xing9133/VectorStudio-Pro/actions/runs/47645395673)：外部引擎准备失败。两项失败日志均报告 GitHub HTTPS 用户名认证错误（exit 128），并非已确认的绘图算法失败；仍需要排除外部依赖访问问题后重新运行。

以上是指定快照的工程证据，不代表全部功能已正式验收，也不代表真实 Codex/SAM 已经运行。下一步优先完成 DPI 导出及本地实机验收，不扩大原创绘图功能。

---

## 历史开发记录（V3.2 及以前）

以下保留此前各阶段的安装、接口、功能和授权说明，属于历史记录。与上方当前状态冲突的旧版限制或界面描述不再作为当前版本说明。

Private development package for offline, editable diagram tracing. Not a finished app or published release.

Requires Python 3.12. First installation normally gets dependencies from the package index; once installed the CLI does not install or download anything.

```text
python -m venv .venv
# activate .venv (Windows: .venv\Scripts\Activate.ps1; Linux: source .venv/bin/activate)
python -m pip install -c requirements-stage1.lock .
python -m vectorstudio trace input.png diagram.svg --input-kind diagram
python -m unittest discover -s tests -v
python -m benchmarks.run --out results
```

The CLI accepts single-frame PNG/JPEG diagrams, with an input pixel limit of 16 million. It outputs validated SVG with no embedded raster node. By default it refuses to replace existing output. `--quality style` favors a smaller, more selectable SVG; use `--quality fidelity` only after checking object count and visual quality. Text is not restored as editable text at this stage. Do not use tracing on raw scientific or clinical imagery.

For reproducible results, use the checked-in lock as a constraints file. To prepare an offline install, download/build wheels on a connected machine of the same OS, Python ABI and architecture, then install with `--no-index --find-links wheelhouse` and the lock. The project wheel alone does not include native dependencies. No prebuilt Windows EXE is checked into the repository.

## Desktop (preview and batch)

With Python 3.12 plus Tk installed, run `vectorstudio-desktop` or
`python -m vectorstudio.desktop` after installation. Run `python -m tkinter`
to check that the local Tk installation opens a window. The app opens a
PNG/JPG diagram, previews the source and re-rendered result side by side,
and saves the editable SVG only after you choose a destination. It requires
a diagram confirmation and runs tracing in a cancellable background process.
For multiple diagrams, click **批量转换**. Choose inputs and an existing output
directory, review the queue, then confirm the inputs are diagrams. The app
processes files sequentially, assigns collision-safe SVG names, and reports
each item. Cancellation keeps completed files and stops the rest. A corrupt
image fails its own row without blocking other diagrams.

After tracing, choose **编辑当前复刻图** to open the three-panel editor in a
separate window. The left panel compares the read-only source with the current
replica, the center canvas edits SVG objects, and the right tabs show object
layers, OCR text properties, and selected-object attributes. OCR candidates
must be reviewed and approved before they become native SVG text. Traced text
without OCR remains editable vector outlines.

See TEST_REPORT.md for observed results, PROJECT_STATUS.md for current acceptance status, and THIRD_PARTY_NOTICES.md for publishing restrictions. The `benchmarks` harness is run from a source checkout.

### Optional local OCR review (CLI preview, PNG diagrams only)

This preview requires a separately provisioned Free-Svg checkout at
`a4902ec2a2150330458008d68d925b36364679fd` and its ready local runtime.
No OCR runtime, model or installer is bundled; conversion never provisions one.
Use the runtime instructions in the [pinned Free-Svg repository](https://github.com/ther-185/Free-Svg/blob/a4902ec2a2150330458008d68d925b36364679fd/docs/agent-compatibility.md).
Run each command with the same flags and source PNG; create the output folder first.
The checkout must be an unmodified Git checkout. Use paths to your own prepared
checkout, data directory and interpreter (for Windows the runtime interpreter is
normally under `venvs\free-svg\Scripts\python.exe`).

```sh
python -m vectorstudio.ocr --free-checkout FREE_CHECKOUT --free-home FREE_HOME --free-python FREE_PYTHON detect input.png review.json --input-kind diagram
# Open review.json as UTF-8. Review the original before setting approved to true.
# Correct the content field if needed. Leave unchecked candidates at false.
python -m vectorstudio.ocr --free-checkout FREE_CHECKOUT --free-home FREE_HOME --free-python FREE_PYTHON apply input.png output.svg --review review.json --input-kind diagram
```

Only explicitly approved text is restored as SVG text; unapproved source strokes
are left to ordinary geometry tracing. No automatic content acceptance.
Export rechecks the original PNG hash, traces a temporary text-cleaned copy,
and verifies the SVG text matches the approved strings. Inspect the resulting
visual layout, especially when text overlaps a shape or a corrected label is
longer. Do not use it to redraw raw research/clinical images. It does not
overwrite the source or any existing output. This is not a desktop dialog or a
native PPTX export yet. The original `vectorstudio trace` and desktop workflows
are unaffected.

### Desktop OCR review (optional)

Open a PNG diagram, affirm the diagram checkbox, and click **离线 OCR 校对（PNG）**.
Point the dialog at the pinned Free-Svg checkout and its installed data
directory (the directory containing `venvs/free-svg`). An existing
`VECTORSTUDIO_FREE_CHECKOUT` or `FREE_SVG_HOME` environment variable fills in
its corresponding field. No runtime is downloaded. The original tracing
and batch buttons do not need OCR configuration.

Click **离线识别**, choose a row to show its position on the original, edit the
text if needed, check the review checkbox and click **应用此条修改**. Inspect
**预览回填**, then **保存 SVG** to a new filename. Text changes invalidate a
previous preview. The dialog is responsive while it processes, but it waits
for the local operation to finish before closing. The app does not add a
candidate for text the detector missed; inspect the original and complete
missing labels in a vector editor if needed. Geometry in label masks can
change on the tracing copy: inspect the actual rendering before using an
output. PNG only, no raw clinical/scientific imagery or automatic uploads.

### Optional native PPTX export (CLI preview)

Provide an independently prepared `cell_su7` checkout pinned to
`6397b07c446487b4c51f48e2f677b011246d6bd1` and its Python environment using
the upstream lock file. No backend code, models or installers are bundled.
The wrapper only calls the local geometry and OOXML scripts, not any image
service or live COM integration.

```sh
python -m vectorstudio.pptx_export check reviewed.svg --input-kind diagram
python -m vectorstudio.pptx_export export reviewed.svg new_slide.pptx --input-kind diagram --cell-checkout CELL_CHECKOUT --cell-python CELL_PYTHON
```

The first command is a static preflight, not an export guarantee. Geometry
preflight may additionally reject crops with non-redundant clipping, content
outside a full-canvas clip, empty or implicitly filled open paths, and labels
with inadequate text-box space. Unsupported gradients, even-odd fills, rich
text, bitmaps and some stroke styles are not silently flattened. Keep the
source SVG; resolve the reported feature or use its SVG workflow. Wide text
boxes are enlarged around their original text anchors where the slide has
room. Original typography still depends on installed fonts and the renderer.

Success produces a new single-slide PPTX, checks native shape order, compound
contours and exact editable text, and rejects embedded media before publication.
Geometry is editable as freeforms, not necessarily semantic PowerPoint
connectors or preset shapes. No desktop PPTX button, insertion into an existing
deck, Microsoft PowerPoint real-app, or EXE acceptance is claimed.

### Export PPTX from the desktop

After a regular SVG preview or a reviewed OCR preview, choose **导出 PPTX…**.
The dialog needs the pinned `cell_su7` checkout and the Python executable from
its separately prepared runtime. Set `VECTORSTUDIO_CELL_CHECKOUT` and
`VECTORSTUDIO_CELL_PYTHON` to populate the fields automatically, or browse to
them in the dialog. No automatic setup or account is used. Select a new
destination; existing files will not be overwritten. Conversion runs in the
background on a snapshot of the preview. The failure reason appears in the
dialog; the original, preview and existing SVG remain intact. If OCR edits
have not been applied and previewed, the app refuses to export a stale copy.

The output is a one-slide PowerPoint with individually editable freeforms
and approved text boxes. Trace-only labels remain outlines. Diagram arrows
are editable forms, not yet connectors that reattach on object movement.
Common solid line caps and joins (including round) are written as native
DrawingML properties. Gradients, dashed lines and other unsupported
features remain fail-closed. LibreOffice validation does not replace a
real Windows PowerPoint pass; do not treat synthetic checks as evidence of
near-exact fidelity for arbitrary real figures.

## Integration V2.1 candidate

Both development lines are present in this branch. RapidOCR review creates the full traced SVG with approved text; the separate **框选 OCR（文字层）** button uses Tesseract for a transparent text layer, with PNG/JPEG and region selection. These are distinct workflows, not interchangeable manifests. The CLI also exposes `ocr`, `text-layer`, `shapes` and `compose` (Tesseract/structured candidates). See [Stage 3 usage](docs/STAGE3_USAGE.md). A structured-only compose omits unsupported art. Existing desktop PPTX export remains optional and needs the pinned local backend. Do not treat candidate outputs as verified reconstruction. Integration regression is pending until exact-head CI is verified.

## V2.2 dual-engine preview

The regular single-image desktop workflow now offers Free-Svg, cell-su7free Precision and Contour. Select the latter using the engine menu and point to an independently installed clean checkout at `79244920f94b127e87fb958ab1b7418b25e70500` and its Python. No package installation, OCR or cloud call occurs during conversion; AI is disabled. The batch and OCR review flows still use Free-Svg. Native PPTX compatibility is checked separately and may reject unsupported gradients.

```sh
python -m vectorstudio trace diagram.png output.svg --input-kind diagram --engine cell-precision --cell-checkout PATH --cell-python PYTHON
```

The engine must pass strict raster-free SVG validation. The external runtime is not bundled. Setup requires its own environment and is not an EXE installation. Real integration test acceptance is pending exact-head CI.

## V2.3 reviewed text + selected geometry engine

The full-image RapidOCR review dialog now keeps the engine selected in the main window. After text is approved, Free-Svg OCR prepares a text-cleaned copy; the selected Free-Svg or cell-su7free backend traces the geometry; the approved labels are restored as exact live SVG text. The existing reviewed-SVG-to-PPTX button remains available subject to exporter compatibility. Use **补录漏识文字** for missed text: provide a source-pixel rectangle, review/approve it and inspect the fitted label. Manual boxes use the actual ink for font geometry; they can fail on ambiguous or empty areas. This is not a complete path/semantic editor.

To apply with cell-su7free via CLI, append `--engine cell-precision --cell-checkout PATH --cell-python PYTHON` to the documented OCR apply command. Both independently provisioned runtimes are required; no new downloads occur in the conversion itself. Real combined runtime regression is required before acceptance.

## V2.4a AI vision label suggestions

The OCR dialog includes **AI 识别** using a user-configured OpenAI-compatible chat-completions endpoint and a vision-capable model. The key is read from VECTORSTUDIO_AI_KEY or entered for one request; it is not written to disk. The upload requires explicit confirmation of destination, image permissions and possible costs. AI returns source-coordinate text proposals only, initially unapproved. Review them, then use the existing local text removal/selected-engine reconstruction. No live provider call is performed by CI; a real loopback HTTP fixture verifies the transport and review contract. No claim of actual provider accuracy or full AI image editing/Codex dispatch.

CLI: `python -m vectorstudio.ai_vision source.png review.json --input-kind diagram --base-url https://api.openai.com/v1 --model MODEL_ID --allow-upload`. Set the key securely outside command arguments. A text-only endpoint (including some DeepSeek services) cannot process images; compatibility must be tested against the actual provider.

## V2.4b optional masked AI text removal

In the OCR review window approve labels and use **AI 去字预览**. The separately configured image-edit endpoint receives the original diagram and a PNG mask. Only pixels changed by local OCR inpainting and inside reviewed text polygons are eligible; the returned image is composited into the unchanged source outside that mask. A differing canvas size, empty/oversized mask or unsupported response fails rather than silently rescaling. The provider may still reconstruct masked details incorrectly; inspect the SVG against the original before export. This applies only to authorized schematic artwork, not experimental measurements. External requests are never automatic. CLI OCR apply accepts `--ai-edit-model MODEL --ai-base-url URL --allow-ai-edit-upload`; the provider must support multipart images/edits with inline b64_json and same-sized output. No live provider acceptance claimed.

## V2.4c Codex Skill bridge (experimental)

Choose **codex-skill** in the main window. Provide a native Codex CLI executable, the pinned Free-Svg checkout and an already prepared runtime. Use a preauthenticated Codex account. Each conversion needs explicit image/usage authorization. The bridge stages only the pinned skill in a temporary workspace, runs Codex noninteractively under workspace-write sandbox with command network disabled, and validates the actual result.svg, source identity and canvas before preview/export. The selected OCR review dialog is not used in this mode; the candidate requires manual scientific review. Local CLI flags and prepared runtime are verified before the request; no automatic login, setup, third-party paid service or bypass. The real model/skill interaction has not yet been verified.

`python -m vectorstudio.codex_skill doctor --codex PATH` checks required flags without a model call. The integration tests simulate the subprocess contract and validate real SVG rendering; these do not prove actual skill execution or fidelity. Current CLI reference: https://developers.openai.com/codex/cli/reference/.

## V2.4d Professional path reconstruction

The reviewed OCR dialog offers **小描专业重建**. It prepares the local text-cleaned PNG, checks fresh available credits, uploads once to the official path service, polls the job, downloads only its SVG result, validates canvas and vectors, and restores reviewed editable labels. First retrieval costs one credit even if subsequent validation fails. No auto retries; no watermark or journal generation API. Requires explicit consent and a user-supplied key (VECTORSTUDIO_XIAOMIAO_KEY or temporary dialog). CLI OCR apply: `--engine xiaomiao --allow-professional-upload`. See https://xiaomiao-ai.com/docs. Loopback protocol tests do not prove live service quality. No paid calls in CI.

## V2.4e AI profile configuration and capability probes

The OCR window now saves separate non-secret vision and image-edit API URLs/model IDs under the user's local configuration directory. Keys are requested per request and never persisted or silently reused at a third-party URL. Explicitly authorized capability probes send newly generated synthetic images only, distinguish valid response/expected text or canvas from scientific fidelity, and may incur charges. No external model probe runs in CI. The Xiaomiao adapter additionally requires documented fresh balance metadata and affirmative images.can_submit; the UI shows the job ID and charge response after successful reconstruction.

## V2.5a engine-neutral SVG editor

After ordinary trace or reviewed OCR preview, use **矢量编辑**. The independent editor preserves the original SVG structure (paths, groups, defs and paint order) instead of reconverting the picture. Select by object ID/tree; drag the selected visible region, or enter movement/scale/rotation; modify fill, stroke, opacity and plain text; hide/show, move sibling order, undo/redo. Actual resvg rendering backs the preview. Save a new SVG or pass the edited snapshot to the existing guarded PPTX exporter. Complex text spans, unsupported SVG and incompatible PPTX features are not silently flattened. This is an independent editor snapshot, not yet project persistence or anchor-node editing. Large/occluded selections may be slow or lack a visible box. No upstream source is vendored; this follows the previously reviewed editor interaction pattern with a common SVG data model.

## V2.5b editable projects and safe grouping

Save a self-contained `.vsproj` snapshot from the editor, or reopen it from the desktop toolbar. The archive holds an integrity-checked SVG and normalized read-only PNG reference; it does not contain API keys, original absolute paths, external dependencies, or undo history. Reopened objects remain editable. Ctrl-select contiguous sibling objects for grouping; plain groups can be ungrouped without flattening or silently changing paint order. Transformed or styled groups are intentionally rejected by ungroup. SVG import is restricted to static, self-contained geometry; unsupported constructs fail closed. Exact-head regression pending.

## V2.5c path anchor preview

Select a path and enable **路径锚点**. The canvas shows endpoint squares and control-point circles; drag to edit the actual path coordinates, including nested affine transforms. Supported commands are M/L/H/V/C/Q/Z (absolute or relative); unsupported smooth and arc commands are refused instead of approximated. Editing very large paths is limited to 2,000 displayed points. Undo/redo and project save retain changed geometry. This is initial node editing, not a full Illustrator-compatible Bézier tool.

## V2.5d layer locks and typography

Lock/unlock individual SVG objects or groups in the editor. Locked ancestry and descendants block geometry, paint, visibility, reorder, grouping and path edits. Locks are undoable and persist in the SVG/project using a private data attribute; they are editor guards, not a security boundary or Office lock. Added font-family and stroke-width editing.

## V2.5e guarded local region retracing

Select contiguous root-level shapes or groups, then use **局部重建** with source-pixel coordinates. Only isolated regions (16x16 minimum, 1 MP maximum) are allowed. Uses actual local Free-Svg tracing and inserts a translated vector group with new IDs. Locked objects, existing live text, referenced objects, nonuniform overlapping artwork or changes outside the selected rectangle reject the operation. Undo/redo preserves the original candidate. The preview may still need scientific review; labels originally baked into raster can become paths. This is a synchronous initial local patch, not general arbitrary cross-layer fusion or AI repair.

The left read-only source canvas also supports drag-to-select for region coordinates; the repair dialog pre-fills the selected bounds for explicit confirmation.

## V2.6a native standard PPTX mode

The existing PPTX dialog now offers `complex` (pinned cell_su7 freeform path route) and `standard` (built-in native rectangles, ellipses, straight connectors, single-line editable text and axis-aligned full-box linear gradients with stop transparency). Standard mode needs no separate cell_su7 runtime. It deliberately rejects non-flat SVG, unsupported transforms, rounded rectangles, arbitrary gradients and text layout risks. Straight connectors are native but not semantically attached to neighboring objects. Text metrics require visual verification; no bitmap fallback. Tests generate and reopen actual PPTX files.

## V2.6b SVG and PDF export

The existing professional export dialog also offers Illustrator-compatible SVG and vector PDF. The SVG keeps native geometry, text and gradients, not a renamed .ai. PDF needs installed Inkscape; the adapter checks the single page, raster XObjects and inline images, vector operators, extracted source text, and page ratio before publishing. A separate CI job tests actual Inkscape output against an independent Poppler render and rejects raster PDF. No upload. Unsupported SVG/font cases fail rather than silently flatten. Adobe Illustrator application compatibility and native AI remain unverified.

## V2.6c native AI bridge and export CLI

On Windows the export dialog offers `native-ai`, requiring already installed Adobe Illustrator and COM automation permission. The bridge opens a private SVG copy, saves a new PDF-compatible AI, closes/reopens that new document, verifies no raster/placed objects and exact live text, and publishes only after the returned app facts pass. It does not operate on the pre-existing active document. Actual Illustrator execution is **not yet verified**; COM, PowerShell policy, font substitutions and SVG import support may prevent export. The tests check the script and report contracts only. No application is installed or launched in CI. The unified CLI is `python -m vectorstudio.vector_export INPUT.svg OUTPUT --format FORMAT --input-kind diagram` with `--inkscape` or prepared `--cell-checkout` and `--cell-python` as required. Illustrator-compatible SVG remains the portable fallback.

## V2.6d independent native PPTX visual regression

A separate CI job renders an original standard-shape gradient/transparency fixture with LibreOffice and Poppler, calculates pixel MAE and selected interior color probes, and publishes the report even if acceptance fails. Native XML shape/text checks remain separate. This is not Microsoft PowerPoint real-app acceptance.

## V2.7a Auto Fusion offline candidate selection

Choose `auto-fusion` in the desktop engine menu or use `vectorstudio trace ... --engine auto-fusion --input-kind diagram`. Runs Free-Svg style/fidelity plus Cell Precision/Contour if a separate pinned runtime has been configured. Evaluates actual SVG render at matching canvas using white/dark composites, SSIM, RGB/foreground MAE, CIEDE2000, edges and opacity. Chooses a complete vector candidate; within 0.001 heuristic visual-loss margin, prefer simpler paths. Reports every candidate including rejected ones. OCR review uses the same geometry selection on the cleaned image, then restores exact reviewed text with existing validation. Not semantic recognition, not local multi-engine blending, no cloud calls. Metrics are measured on a bounded resolution; visual review required.

## V2.7b quality inspection

Open **质量分析** from normal reconstruction, OCR preview or the editor. Shows current full-image metrics, fixed-scale difference heatmap, and original candidate ranking where available. The OCR ranking measures cleaned geometry; final render metrics are separate. Save PNG heatmap or JSON report without overwriting. OCR CLI now supports auto-fusion; combined runtime regression checks exact reviewed text. No automatic scientific-label accuracy estimate.

## V2.7c local Auto Fusion repair

The editor's local replacement now compares Free-Svg style/fidelity, plus the optional pinned Cell runtime configured via VECTORSTUDIO_CELL_CHECKOUT/PYTHON environment variables. The actual full-document candidate must preserve pixels outside the chosen rectangle and improve the cropped visual loss. Otherwise the transaction rolls back. Existing root-object, text, lock and overlap restrictions remain. Not arbitrary overlapping-layer or semantic correction.

## V2.7 Pro spatial editability

In the editor, use **空间拆分** on the full canvas, or draw a rectangle on the original image first. Only opaque flat polygon compound paths without stroke or references are eligible. Touching/nested bounding boxes stay together (including holes). The transaction requires exact RGBA render equality or rolls back. A region selects contained eligible pieces without changing global painter order; use the Move button to translate all selected objects in one undoable operation. This is spatial separation, not semantic organelle identification; cross-boundary/unsupported artwork stays unchanged. The full SCI benchmark now includes the split SVG.

## V2.7 Pro typography fitting

After reviewing OCR labels, choose **字体定位拟合预览** (or OCR apply --fit-typography). A bounded local search uses installed bold fonts, font sizes and baseline/position offsets against the source image. Only simple horizontal plain text is eligible; no label content changes. Final resvg render must improve whole-image MAE and individually degraded crops are rejected. No font downloads, no automatic Greek or subscript corrections. The ordinary preview remains available. Font availability and renderer metrics vary; review final scientific labels and positions.

## Scientific text and batch paint

Select a native text object and open 文字 to edit content, font family/size/weight/style and color together. Explicit Unicode scientific symbol palette is available in both the OCR review and editor (Greek, numeric super/subscripts, scientific presets). These are characters, not arbitrary baseline-shift rich text. Ctrl-select objects for atomic batch fill/stroke/opacity/line-width changes; a locked object rejects the whole transaction. Group attributes are inherited, and explicitly painted child elements retain their own paint. No automatic scientific corrections.

## V2.7 Pro 3b optional bounded polygon simplification

The editor offers **简化路径** for selected eligible root-level polygons or all when none selected. Closed rings retain their count and winding; short/tiny rings, referenced objects, strokes, locks and unsupported constructs are skipped. At most 0.5 source-pixel tolerance and 2.5% ring-area change; global RGBA MAE <=0.15 and <=0.5% pixels with channel delta >16 or rollback. This is explicitly approximate, not topology or semantic preservation and not Bézier smoothing. User must review at magnification. No automatic default simplification.

## V2.7 Pro 4a cross-color object sets

After spatial splitting and manual selection, name an object set (e.g. mitochondrion 1). Unlike an SVG group, a logical set links noncontiguous objects through metadata without changing paint order. Re-select the saved set, drag or apply a shared translation/scale/rotation to its members; batch style and undo remain available. Membership persists in SVG and .vsproj. Naming requires exact render equality. This is manually verified membership, not automatic biological segmentation or an Illustrator-native group; external editors need not interpret metadata.

## V2.7 Pro 5a optional flat-background text repair

Choose 纯色背景修复预览 (or OCR apply --flat-repair --fit-typography) to try conservative correction of flat background residuals. Only pixels changed by upstream local cleaning and inside approved OCR polygons may be modified further. A narrow ring of untouched source samples must be uniformly colored; mixed edges and transparent patches are skipped. No invented arrows, generative fill or automatic text correction. Compare with ordinary preview; source accuracy is not guaranteed. Real published benchmark compares fitted text with and without this option.

## V2.7 Pro 4b reviewed region candidates

After selecting a region and optionally spatial splitting, choose 区域候选 to select fully contained flat paths, lines, rectangles and ellipses/circles across colors. Cross-boundary items are counted but not selected. Unsupported or protected objects are skipped; bounds are conservative geometry, not segmentation. Use `python -m vectorstudio.ai_regions INPUT.png OUTPUT.json --input-kind diagram --model MODEL --allow-upload` with VECTORSTUDIO_AI_KEY and optional --base-url only when authorized to send the diagram. Import the source-pixel-bound JSON in the editor and show one proposed box at a time. No automatic grouping or biological inference. Provider tests use mocked responses; live services require acceptance. A fixed region of the published test figure is used for candidate-count regression.

The editor also offers **AI定位** for direct vision requests, using the configured vision profile as a suggestion. Confirm the exact endpoint/model and per-image permission, then enter a temporary provider-specific key. The worker returns only source-bound region proposals, shown for manual review; no automatic grouping or inferred causal links. No live provider has been tested by CI.

## V2.7 Pro 6a guarded cubic fitting

Choose 曲线拟合 for eligible selected flat polygon paths (or all if none selected). Fits sampled closed-ring spans with native cubic control points; only accepts a smaller coordinate count, same signed-area direction and <=1% sampled ring-area change. Tiny/short rings, strokes, references, locks, transforms and unsupported paths remain unchanged. Approximate, not a topology guarantee. Default sample tolerance 0.6 source pixels; rendered RGBA MAE <=0.15, fraction pixels with channel delta >16 <=0.5%, and max channel delta <=96, otherwise rollback. Inspect at magnification. Control points remain editable with existing anchor tool. A real SCI benchmark records fitted SVG and metrics independently of ordinary polygon simplification.

## V2.7 Pro 4d polygon lasso review

After spatial splitting, draw a rectangular source region, then choose 轮廓套索. Click polygon vertices on the enlarged reference crop; compute isolated native-render alpha overlap of supported flat paths. Completely contained paths are preselected, >=80% overlap and other crossing paths are shown separately and never automatically selected. Review the list before selecting and naming an object set. Bounds prefilter and 180-candidate/2MP limits protect runtime. No SVG mutation or inferred biological segmentation. Isolated alpha includes potentially occluded geometry; not a semantic score. Real SCI benchmark uses a manually outlined blue mitochondrion region for coverage measurement.

## High-resolution precision preset and native-resolution quality

Select `cell-precision-64` in the desktop or CLI `--engine cell-precision-64` (including reviewed OCR). This explicit preset uses the pinned Cell engine with exactly 64 colors instead of its default 32. The normal preset and four-candidate Auto Fusion policy remain unchanged. Larger SVG and more paths are expected. Quality Analysis now separately reports unscaled white-background RGB SSIM/MAE alongside bounded multi-background metrics, with 7x7 SSIM strip halos and a 16MP cap. No scientific correctness or text editability inference.

High-resolution font-fit now allows up to 8MP, up to 80-pixel plain horizontal normal/bold text and known installed condensed fonts, with bounded crop search and strip MAE. The label cap remains 100; source text content is not changed. Only actual SVG-render improvements are published. This is not a guarantee for dense graphical abstracts.

## High-resolution tiled OCR

Choose 分区识别（高清） or OCR detect --tiled. Overlapping 1024px tiles (192px overlap), at most 36, run the pinned local OCR runtime. Source-coordinate boxes are deduplicated, cut-edge detections rejected, conflicting transcriptions retained as alternatives in the review document. All candidates are unapproved and use full-source geometry refit when approved. No automatic scientific correction, no full-image erasure at detection time. Tile mode can take longer than ordinary detection. Human review remains mandatory.

## Protected text cleanup preview

Use 保护框外·文字回填 or OCR apply --protect-outside --fit-typography. After local removal, restore exact source RGBA pixels outside approved text polygons before tracing. Reject invalid, overly broad (>45% canvas) or empty removal masks. The protection covers only the raster working copy, not final vector geometry; crossing lines inside a box still require review. Tiled transcription alternatives appear in the review UI. Added actual overlapping RapidOCR/Cell-64 integration test in Linux CI, distinct from synthetic mask invariant tests.

The OCR review has aligned original/preview label-detail modes (up to 6×, same source-coordinate crop) and an explicit Apply and Next button. No automatic approval; invalidated previews display the source with a notice. This is intended for glyph-level checking of dense high-resolution labels.

## V2.7 Pro 13a native gradient reconstruction

Select 3–64 consecutive root-level opaque, unreferenced flat polygon or rectangle color bands and choose 重建渐变. Uses a pathops union silhouette and nine-stop linear/radial model against original source pixels. Requires fewer coordinates, isolated alpha agreement, exact outside-bound pixels, and bounded local source error; otherwise rolls back. Native SVG gradient, no bitmap. Manually selected regions only; not general automatic decomposition of complex illustrations. Undo and native SVG export remain available.

Native gradient shapes now have a 渐变色标 editor for the individual color, opacity and position of a simple explicit stop. Shared paint servers are copied on write; linked/CSS gradient definitions are not edited. Undo supported.

Use 渐变候选 after framing a region to identify a bounded list of adjacent, consecutive flat color-band groups with similar colors. This only selects candidates; apply 重建渐变 separately. The published figure benchmark attempts up to three groups and records accepted/rejected results without touching the baseline SVG. Heuristic proposal counts do not establish gradient accuracy.

## V2.7 Pro 14a guarded polygon cut

Select 1–16 reviewed root-level opaque flat shapes crossing an outlined region, then choose 切分选中路径. Native pathops intersection/difference partitions the shape in place, preserving both pieces and paint order. Each isolated crop and the full document must be RGBA pixel-exact; antialias seams or unsupported shapes are rejected. Accepted inside pieces can be selected/moved/combined and undone. No inferred biological object membership or reconstruction of occluded structures. Published figure benchmark attempts up to eight crossing paths.

## V2.7 Pro 14b high-resolution lasso review

Coverage review supports up to 8MP (including 2048×2048). Eligible flat polygon/rect shapes are rendered in their full integer-aligned bounding crop (not just the lasso), preserving the coverage denominator. Other geometry uses the old full-canvas renderer only on canvases ≤2MP and is reported skipped on larger canvases. A 48MP aggregate render-work cap and 180-candidate cap remain; review skipped items manually. Exact cropped-vs-full alpha coverage is tested on a 2048px fractional-coordinate polygon with a hole. No change to SVG content.

## V2.7 Final

Core fidelity algorithms frozen; see docs/DELIVERY_GATES.md. Add manually reviewed native straight arrow, inhibition bar or line via 箭头/抑制符号. Edit endpoints (local SVG coordinates), reverse, stroke, color and head size. Plain editable SVG path with project metadata, not automatic scientific relationship inference. Customized anchor geometry is not overwritten by metadata regeneration. Project roundtrip and undo tested by regression; complex PPTX native mapping not yet validated.

## V2.8 private portable build candidate

Windows workflow builds a console-enabled one-folder PyInstaller candidate with an allowlisted trace worker re-entry and an actual packaged Tk/trace/render/project reload smoke. Do not claim an EXE is delivered until the build artifact and smoke pass. Optional pinned Cell/OCR runtimes and professional apps remain separate; no public release until licensing review.

On Windows, double-click `build_exe.bat` in the source folder to create a private local build. It needs Python 3.12 with Tk, or `uv` (which can provision Python 3.12), and internet access for the first dependency installation. The script installs into `.venv-build`, creates a new `dist/build-TIMESTAMP/VectorStudioPro/VectorStudioPro.exe` folder on each run so an open older EXE is not overwritten, copies the license and third-party notices, and runs the packaged `--self-test`. The build includes the optional ChatGPT sign-in verification dependencies, and its self-test checks that they can load; an actual account sign-in still needs a separate user-authorized browser test. Keep the entire generated `VectorStudioPro` folder together when moving it. The build is a one-folder portable application, not a system installer; optional external runtimes are not bundled. At launch, it detects a sibling `VectorStudio-Runtimes` folder and configures available Cell and Codex runtimes automatically. See `PORTABLE_README.txt` for use and distribution limits.
The EXE detects a sibling `VectorStudio-Runtimes` folder and the native Codex CLI installed for the current user. With the pinned Free-Svg runtime ready, it starts with `codex-skill` selected and rechecks the CLI/runtime before the first conversion. Cell runtime paths are discovered from the same folder. Each Codex image still needs explicit permission.

## V2.8b localhost browser preview

Run `python -m vectorstudio.local_web` (or the portable EXE `--local-web` after packaging validation). Bound only to 127.0.0.1, random port/session token, strict Host/Origin guard, single-job limit, bounded PNG/JPEG input, no arbitrary paths, no AI upload. Optional `--cell-checkout` and `--cell-python` enable separately installed pinned Cell engines. Browser shows actual PNG preview, native-size metrics and downloads a validated SVG. No SVG injection into page. Browser object editing/OCR is not included yet; use desktop. HTTP roundtrip regression added; actual browser GUI and packaged route still require validation.

## V2.9a multi-provider settings and manual ChatGPT web assistance

OCR model settings now offer OpenAI, DeepSeek Flash (vision only), custom compatible and loopback presets, still with explicit endpoint/model confirmation and per-request key. ChatGPT网页辅助 copies a task-bound instruction and optionally opens chatgpt.com; the user manually attaches the same image and pastes the returned strict JSON. The local importer verifies task ID and source identity and creates unapproved text proposals; no Cookie access, browser automation or code execution. Task ID is an accidental mix-up guard, not proof of model accuracy. Official Sign in with ChatGPT OAuth/Responses integration remains separate and not yet implemented. No remote calls in tests.

### Experimental official ChatGPT plan authorization (local personal use only)

Install the optional `.[siwc]` extra in the source Python environment. The OCR dialog's ChatGPT订阅识别（实验） uses documented dynamic client registration, loopback PKCE, fixed OpenAI endpoints, verified JWT identity, explicit plan scopes, model catalog and streamed Responses API. Stable local host/client registration is saved; the user may keep credentials in memory for this session or explicitly choose Windows DPAPI encrypted storage for renewal. Single registration only; no account-switch UI yet. No external upload without per-image consent, no fallback billing or use of unofficial backend APIs. The local EXE build now includes and checks the optional authorization dependencies. Live account eligibility, actual login and inference have not been tested; follow https://developers.openai.com/siwc/token-sharing-open-source and SIWC terms. No public/paid distribution until reviewed.

### V2.9c Windows optional persistent sign-in (experimental)

Windows opt-in DPAPI encrypted credential record and exclusive refresh lock; uses saved issued client ID, preserves grant, rotates access/refresh together. Unknown token/earliest-refresh formats fail closed; no plaintext fallback, no background refresh, no remote API fallback. Sign-in and refresh are still unverified against a real account. Single registration limitation remains. `forget_local` only removes local encrypted credentials; remote revocation and full account picker are not implemented. Actual Windows DPAPI and OAuth flow require independent verification before release.

## V2.9d reviewed multi-provider candidate fusion

AI API, ChatGPT subscription and manual browser suggestions merge into the existing source-bound local OCR review rather than replacing it. Preserve local geometry, manual corrections and explicit prior approvals. New nonoverlapping labels are unapproved and refitted against original ink; conflicting labels become alternatives; ambiguous overlapping detections are skipped and counted. Unapplied drafts block AI recognition. This is label-level fusion, not automated geometry recovery or verified scientific transcription.

## V2.9e offline comparison of actual SVG candidates

`python -m vectorstudio.compare_runs reference.png comparison.json --input-kind diagram --candidate offline offline.svg --candidate Codex codex.svg --pending DeepSeek` renders actual candidate SVGs, requires strict raster-free IDs and matching canvas, reports unscaled white-composited RGB SSIM/MAE, SVG size, path commands and native text count. Pending providers have no score; rejected files are distinguished. Evaluation time is not conversion latency or service cost. No provider calls, no credentials, no automatic claims of scientific accuracy or independent semantic objects.

## Repository maintenance

The canonical development/default branch is `main` as of 2026-12-06. Historical development branches are no longer required after migration. See [branch migration](docs/BRANCH_MIGRATION.md). The local-runtime archive workflow is available for manual runs only. This is a private V2.9 development baseline, not a fully validated V3.0 release.

## V3.0a AssetHub local vector foundation

Managed user-local SVG and thumbnail files plus SQLite index, exact normalized-content deduplication, recursive bounded scans, search/category/tags/favorites, original source untouched. Initial conservative native SVG subset (paths/shapes/text, inline presentation styles, local gradients and clipping), no active/external/raster content, CSS stylesheets, use/symbol, or filter chains. Per-instance reference and ID rewriting, viewport clipping, editable geometry. Unsupported items reported, not silently rasterized. No user assets or third-party icon packs committed. UI, PPTX ingestion and replacement follow.

## V3.0b manual drawing and AssetHub pane

Desktop 新建绘图 creates an empty native canvas. Open 素材库 in either a blank drawing or a reconstructed document; local folder import runs in a thread, browse/search 30 thumbnails per page, edit metadata and favorite, double-click or drag onto the right preview to insert editable groups. Ten original simple schematic symbols are seeded locally; not a comprehensive or anatomically verified icon library. Add native scientific text and existing connectors. Inserted geometry and local definitions are embedded into SVG/.vsproj. No personal material committed. Complex SVG/PPTX imports and semantic replacement remain separate.

## V3.0c reviewed isolated-object replacement

Choose a single visible root-level object/group, select an AssetHub SVG, preview the actual local before/after render and explicitly confirm. Fits the source viewport into the old object's visible box, keeps old object hidden at its original paint order, inserts editable geometry beside it, verifies no RGBA difference outside its visible contribution (+2px antialiasing), refuses referenced/locked/large objects and stale plans. No automatic segmentation, hidden-background reconstruction, or semantic equivalence claim. Fixed Windows SQLite connection lifetime after actual CI detected a file handle leak.

## V3.1a conservative PPTX asset extraction

AssetHub can import a local .pptx (up to 256 MiB), extracting the original embedded SVG from a picture's SVG relationship, and explicit native rectangular/elliptic/diamond shapes with direct RGB/no-fill and simple lines. Original embedded asset does not include slide crop/rotation; no raster fallback. Reject native text, complex groups, theme-only color, custom geometry, SmartArt, EMF/WMF and legacy .ppt; report counts/reasons. This is not general PowerPoint-to-SVG conversion. Fixed normalized viewport precision for wide assets. No user PPTX available or uploaded.

## V3.1.1–2 native medical PowerPoint import

AssetHub supports trusted legacy `.ppt` through locally installed LibreOffice (or manual Save As PPTX), nested native groups, explicit freeform Béziers and simple RGB paint with rotation/flip. Reject entire unsupported group, no raster substitution. See [native importer limitations](docs/PPT_NATIVE_IMPORT.md). Personal source files remain local. The independent sample comparison is not proof of all PowerPoint rendering parity.

## V3.1.4 Bioicons Asset Store

Opt-in fixed-version public ZIP download/cache or local ZIP import, restricted initial CC0/CC BY science core selection. Candidate count 940 at pin, accepted count requires actual run. Browse and reuse locally; duplicate assets preserve each recorded source/author/license. See [Asset Store](docs/ASSET_STORE.md). No bundled external icon pack; source dialog records provenance. Actual import acceptance uses public upstream only.

### V3.1 SVG compatibility pass

Static local simple CSS selectors (tag/class/id, combined/comma selectors), inline cascade and inert Inkscape path-effect metadata now supported. CSS conversion is accepted only when actual normalized-viewport RGBA rendering is exactly unchanged. No external references, arbitrary CSS, filters, bitmap content or unvalidated selector syntax. Asset Store reports full rejection reason histogram; same pinned 940-icon core acceptance reruns. Baseline was 521 new + 1 duplicate / 940 scanned (run 47592747354); new results pending.

## V3.2a independent native object alignment

Align selected root-level objects/groups by isolated actual rendered alpha bounds: left/center/right, top/center/bottom, equal horizontal/vertical gaps. Atomic undo, original object size, z-order and editable vector retained. Refuses locked/hidden/referenced/named-set and edge-clipped selections; max 24 and 96MP aggregate render budget. Not a semantic layout or automatic overlap resolver. Added regression tests; updated old CSS rejection fixture to reject unsupported descendant selectors and guard masked unsafe original references.

### V3.1 compatibility pass 2

Verified first CSS pass on same Bioicons archive SHA256: 555 new + 2 duplicates / 940, 383 rejected (47593349898). Add bounded presentation properties, drop known nonvisual Illustrator `data-name`, strip only exact W3C SVG 1.1 legacy public DTD without resolution, retain strict rejection of all entity declarations/other DTDs, and allow inert isolation only when blend/effect features are absent. Actual render gate still required for CSS. Next pinned corpus acceptance pending.

## V3.2 portable asset provenance and credit review

AssetHub insertions/replacements now snapshot bounded provenance/license records on the editable group; preserved by SVG and .vsproj without the original library. Editor 素材署名清单 exports a TXT review list, counts potentially visible instances, excludes display=none originals, deduplicates sources, identifies unresolved legacy IDs, and warns that uncatalogued geometry or traced source rights are not certified. Attribution is a recorded claim, not verification or automated permission. No private paths or user assets sent externally by this feature. Existing professional export formats may not retain the metadata; export the separate TXT.
