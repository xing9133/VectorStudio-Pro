"""Cancellable single-image tracing workflow shared by the desktop controls."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile

from PIL import Image

from .engine import PRESETS
from .engine_ids import ENGINES,CODEX_ENGINE,FUSION_ENGINE


def worker_command(module,args):
    """Frozen desktop re-enters its allowlisted worker instead of -m Python."""
    python=Path(sys.executable)
    if getattr(sys,"frozen",False):
        routes={"vectorstudio":"--worker-trace","vectorstudio.codex_skill":"--worker-codex"}
        if module not in routes:raise ValueError("Unsupported packaged worker")
        return [str(python),routes[module],*map(str,args)]
    if os.name=="nt" and python.name.lower()=="pythonw.exe":
        python=python.with_name("python.exe")
    return [str(python),"-X","utf8","-m",module,*map(str,args)]


class TraceJob:
    """Run the actual CLI in an isolated process; nothing is exported implicitly."""

    def __init__(self, source: Path, quality: str, *, engine="free-svg",
                 cell_checkout=None, cell_python=None, codex_options=None, codex_consent=False):
        if engine not in (*ENGINES,CODEX_ENGINE,FUSION_ENGINE):
            raise ValueError("Unknown tracing engine.")
        if engine == CODEX_ENGINE and (not codex_options or not codex_consent):
            raise ValueError("Configure Codex and explicitly authorize this image first.")
        if engine in ENGINES[1:] and (not cell_checkout or not cell_python):
            raise ValueError("Configure cell-su7free first.")
        self.engine = engine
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
        if engine == CODEX_ENGINE:
            binary,checkout,home,free_python=codex_options
            command=worker_command("vectorstudio.codex_skill",["reconstruct",
                     str(self.source),str(self._output),"--input-kind","diagram",
                     "--codex",str(binary),"--free-checkout",str(checkout),
                     "--free-home",str(home),"--free-python",str(free_python),"--allow-codex-upload"])
        else:
            flags = ["--engine", engine]
            if engine in ENGINES[1:] or (engine==FUSION_ENGINE and cell_checkout and cell_python):
                flags.extend(["--cell-checkout", str(cell_checkout), "--cell-python", str(cell_python)])
            command=worker_command("vectorstudio",["trace",
                     str(self.source),str(self._output),"--quality",quality,
                     "--input-kind","diagram",*flags])
        try:
            with self._stdout.open("wb") as out, self._stderr.open("wb") as err:
                self._process = subprocess.Popen(
                    command,
                    stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    start_new_session=(os.name != "nt"),
                )
        except BaseException:
            self._temp.cleanup()
            raise

    @staticmethod
    def _tail(path,limit=8192):
        with path.open('rb') as f:
            f.seek(max(0,path.stat().st_size-limit));return f.read(limit).decode('utf-8',errors='replace').strip()

    def poll(self):
        """Return the engine report on success, None while running or after cancel."""
        if self._closed or self.cancelled:
            return None
        status = self._process.poll()
        if status is None:
            return None
        if status != 0:
            reason = self._tail(self._stderr)
            raise RuntimeError(reason[-1600:] or f"Vectorization stopped ({status}).")
        if self.result is None:
            if self._stdout.stat().st_size>8*1024*1024:raise RuntimeError("Engine report exceeds size limit")
            try:
                report=json.loads(self._stdout.read_text(encoding="utf-8"))
                valid=report["audit"]["status"]=="PASS" and self._output.is_file()
            except (ValueError,TypeError,KeyError,UnicodeError) as exc:raise RuntimeError("Malformed engine report") from exc
            if not valid:raise RuntimeError("No validated SVG was produced.")
            self.result=report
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
        # Invalidate result immediately, even if cleanup must be retried.
        self.cancelled = True
        self.result = None
        if self._process.poll() is None:
            # External engine runs below our CLI process; stop the entire tree.
            if os.name == "nt" and self.engine != "free-svg":
                taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/taskkill.exe"
                try:
                    subprocess.run([str(taskkill), "/PID", str(self._process.pid), "/T", "/F"],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=5,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except (OSError, subprocess.TimeoutExpired):
                    pass
            try:
                if os.name != "nt":
                    os.killpg(self._process.pid, signal.SIGTERM)
                elif self._process.poll() is None:
                    self._process.terminate()
            except ProcessLookupError:
                pass
            try:
                self._process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    if os.name != "nt":
                        os.killpg(self._process.pid, signal.SIGKILL)
                    else:
                        self._process.kill()
                except ProcessLookupError:
                    pass
                try:
                    self._process.wait(timeout=2)
                except subprocess.TimeoutExpired as exc:
                    # Do not delete files still owned by a live worker.
                    raise RuntimeError("Worker did not stop; retry cleanup before starting another task.") from exc
        self._temp.cleanup()
        self._closed = True
        self.result=None
