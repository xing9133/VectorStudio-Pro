# VectorStudio Pro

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

For reproducible results, use the checked-in lock as a constraints file. To prepare an offline install, download/build wheels on a connected machine of the same OS, Python ABI and architecture, then install with `--no-index --find-links wheelhouse` and the lock. The project wheel alone does not include native dependencies. No Windows EXE is delivered here.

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
image fails its own row without blocking other diagrams. Object editing and PPTX are not part of the desktop workflow yet.

## Optional local OCR and editable labels

Install [Tesseract 5](https://github.com/tesseract-ocr/tesseract) separately
and put its executable on PATH. Provision the English (`eng`) and/or simplified
Chinese (`chi_sim`) files; for local paths use `--tessdata path/to/tessdata`.
The program fails if any requested language is missing; it never fetches a model.

```text
python -m vectorstudio ocr diagram.png review.json --lang chi_sim+eng --input-kind diagram
python -m vectorstudio text-layer diagram.png review.json labels.svg --input-kind diagram
```

Between the two commands, correct or remove labels in the JSON and set
`"reviewed": true`. Preserve the source hash and dimensions. Boxes are
`[left, top, width, height]` in normalized source pixels. The exported SVG
is a transparent, separate layer of native text, not a merged artwork.
Verify placement and font appearance by eye. It does not automatically
erase lettering, trace original data, or modify the source file.

See TEST_REPORT.md for observed results, PROJECT_STATUS.md for current acceptance status, and THIRD_PARTY_NOTICES.md for publishing restrictions. The `benchmarks` harness is run from a source checkout.

### 校对桌面 OCR

安装本机 Tesseract 5 并将其加入 PATH；按需安装 `eng` 和 `chi_sim`，非默认数据目录可用 `TESSDATA_PREFIX`。导入普通示意图、勾选类型确认，再点「框选 OCR（文字层）」和「开始本机识别」。点击候选可在原图预览中定位。修改后点「应用校正」，错误候选可移除。核对保留项并确认后，导出独立 SVG 文字层。它没有背景图，不擦掉原图或描摹结果里的文字。只保存到新的文件名；不联网，也不下载字体或模型。关闭窗口不导出，已启动的识别会在后台自行结束。

### 框选文字区域

在「框选 OCR（文字层）」窗口勾选「框选文字区」，在原图预览上拖出最多 16 个不重叠的区域，再点「开始本机识别」。未框选时不会回退到整图；关闭该选项才会识别整图。结果仍需校对并确认后才能导出独立 SVG 文字层。

命令行可以重复使用 `--region x,y,width,height`（从左上角起算，单位为原图像素）。例如：
`vectorstudio ocr diagram.png review.json --input-kind diagram --lang chi_sim+eng --region 100,200,360,110`

### 导出基础图形候选

`vectorstudio shapes diagram.png candidates.svg --input-kind diagram`

对于平坦背景、不超过 400 万像素的 PNG/JPG 示意图，尝试识别独立的实心或均匀描边矩形、圆和椭圆，以及有稳定填色和深色描边的圆角矩形、菱形，并生成透明的原生 SVG 图形层，须人工核对。没有匹配项时命令返回原因而不写文件。还可提取孤立的水平或垂直直线、简单实心单头箭头，以及部分与图形相接的直线空心单头箭头；暂不处理虚线、斜线和折线。如果两个端点各自只有一个正对且相近的图形，候选 SVG 会记录 `data-vs-from` 和 `data-vs-to` 建议关系；目前移动图形不会自动重连；不自动替换主描摹，不修改原图，不覆盖已有文件。

### 合成可编辑结构 SVG

`vectorstudio compose diagram.png reviewed.json diagram-structured.svg --input-kind diagram`

将同一张图的原生图形候选与已人工校对的文字合成独立图层。文字清单须匹配原图指纹，图形仍须核对。不嵌入原图或描摹的字形，不覆盖文件。识别不到的细节会留空；若需要保留整体外观，请使用独立的 `trace` 输出。当前合成入口是命令行，连接信息不会自动跟随拖动。
