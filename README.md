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
