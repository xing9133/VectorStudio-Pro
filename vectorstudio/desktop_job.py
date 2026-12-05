"""Cancellable single-image tracing workflow shared by the desktop controls."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image

from .engine import PRESETS


class TraceJob:
    """Run the actual CLI in an isolated process; nothing is exported implicitly."""

    def __init__(self, source: Path, quality: str):
        if quality not in PRESETS:
            raise ValueError("Unknown quality profile.")
        self.source = Path(source).resolve(strict=True)
        self._temp = tempfile.TemporaryDirectory(prefix="vectorstudio-desktop-")
        folder = Path(self._temp.name)
        self._output = folder / "result.svg"
        self._stdout = folder / "stdout.txt"
        self._stderr = folder / "stderr.txt"
        self.result = None
        self.cancelled = False
        self._closed = False
        python = Path(sys.executable)
        if os.name == "nt" and python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        try:
            with self._stdout.open("wb") as out, self._stderr.open("wb") as err:
                self._process = subprocess.Popen(
                    [str(python), "-X", "utf8", "-m", "vectorstudio", "trace",
                     str(self.source), str(self._output), "--quality", quality,
                     "--input-kind", "diagram"],
                    stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
        except BaseException:
            self._temp.cleanup()
            raise

    def poll(self):
        """Return the engine report on success, None while running or after cancel."""
        if self._closed or self.cancelled:
            return None
        status = self._process.poll()
        if status is None:
            return None
        if status != 0:
            reason = self._stderr.read_text(encoding="utf-8", errors="replace").strip()
            raise RuntimeError(reason[-1600:] or f"Vectorization stopped ({status}).")
        if self.result is None:
            self.result = json.loads(self._stdout.read_text(encoding="utf-8"))
            if self.result["audit"]["status"] != "PASS" or not self._output.is_file():
                raise RuntimeError("No validated SVG was produced.")
        return self.result

    def preview(self) -> Image.Image:
        if not self.poll():
            raise RuntimeError("No finished trace to preview.")
        import resvg_py
        with Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_path=str(self._output)))) as image:
            return image.convert("RGBA")

    def export(self, destination: Path, *, overwrite: bool = False) -> Path:
        if not self.poll():
            raise RuntimeError("No finished trace to save.")
        destination = Path(destination).absolute()
        if destination.suffix.lower() != ".svg":
            raise ValueError("Choose a .svg output path.")
        if self.source == destination.resolve() or (
                destination.exists() and self.source.exists() and self.source.samefile(destination)):
            raise ValueError("The selected output is the source image.")
        if not destination.parent.is_dir():
            raise FileNotFoundError(destination.parent)
        with tempfile.TemporaryDirectory(prefix=".vectorstudio-", dir=destination.parent) as dirpath:
            ready = Path(dirpath) / "result.svg"
            shutil.copyfile(self._output, ready)
            if overwrite:
                os.replace(ready, destination)
            else:
                os.link(ready, destination)
        return destination

    def close(self):
        """Terminate any active child before releasing its temporary output."""
        if self._closed:
            return
        if self._process.poll() is None:
            self.cancelled = True
            try:
                self._process.terminate()
            except ProcessLookupError:
                pass
            try:
                self._process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait(timeout=2)
        self._closed = True
        self._temp.cleanup()
