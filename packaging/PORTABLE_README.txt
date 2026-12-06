VectorStudio Pro V2.8 private Windows portable preview
Extract the entire VectorStudioPro folder; run VectorStudioPro.exe.
This console-enabled preview bundles the core Free-Svg offline tracer and editor.
Keep _internal beside the EXE. No Python installation is needed for the built-in tracer if packaged smoke passes.
Cell Precision 32/64, reviewed RapidOCR, Tesseract, Codex, Inkscape, Illustrator and Office integration require independently provisioned external runtimes/applications; they are NOT bundled or certified by this smoke.
No public or commercial distribution until upstream/dependency licensing and real Windows installation/compatibility are checked.
Do not process raw experimental or clinical images. The private build does not include user source images, API keys, fonts/models downloaded by external runtimes, or paid-service calls.

For local browser preview, open a terminal inside the extracted folder and run VectorStudioPro.exe --local-web. It binds to 127.0.0.1 only. The preview supports conversion, metrics and SVG download; precise object editing remains desktop-only. Close the terminal or Ctrl+C to stop the server.

V3.x adds local AssetHub, new drawing, editable SVG insertion, reviewed isolated-object replacement and limited original-SVG/simple native PPTX extraction. Personal libraries stay local. Complex PPT groups/freeform geometry not supported by this initial importer. A successful smoke is a private-use technical validation, not clearance for distribution.
