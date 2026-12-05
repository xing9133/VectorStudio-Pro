"""Sequential, cancellable local conversion queue, independent of Tk."""

from collections import deque
from dataclasses import dataclass
from pathlib import Path

from .desktop_job import TraceJob
from .engine import PRESETS


@dataclass
class BatchEntry:
    source: Path
    target: Path
    state: str = "waiting"
    detail: str = ""


class BatchQueue:
    def __init__(self, paths, output: Path, quality: str):
        if quality not in PRESETS:
            raise ValueError("Unknown quality preset.")
        self.output = Path(output).resolve(strict=True)
        if not self.output.is_dir():
            raise ValueError("Choose an existing output directory.")
        self.quality = quality
        self.entries = []
        occupied = {p.name.casefold() for p in self.output.iterdir()}
        for path in dict.fromkeys(Path(p).resolve() for p in paths):
            index = 1
            while True:
                tail = "" if index == 1 else f"-{index}"
                name = f"{path.stem}{tail}.svg"
                if name.casefold() not in occupied:
                    break
                index += 1
            occupied.add(name.casefold())
            self.entries.append(BatchEntry(path, self.output / name))
        if not self.entries:
            raise ValueError("Select at least one diagram.")
        self._waiting = deque(self.entries)
        self._entry = None
        self._job = None

    @property
    def finished(self):
        return self._entry is None and not self._waiting

    def tick(self):
        """Advance at most one state transition; return only the changed row."""
        if self._entry is not None:
            entry = self._entry
            try:
                if self._job.poll() is None:
                    return None
                self._job.export(entry.target)
                entry.state = "done"
            except (OSError, RuntimeError, ValueError) as exc:
                entry.state, entry.detail = "failed", str(exc)
            self._job.close()
            self._job = self._entry = None
            return entry

        if not self._waiting:
            return None
        entry = self._waiting.popleft()
        try:
            self._job = TraceJob(entry.source, self.quality)
        except (OSError, ValueError) as exc:
            entry.state, entry.detail = "failed", str(exc)
        else:
            self._entry = entry
            entry.state = "running"
        return entry

    def cancel(self):
        """Stop the worker and mark all unfinished entries, keeping written SVGs."""
        if self._job is not None:
            self._job.close()
            self._entry.state = "cancelled"
            self._job = self._entry = None
        while self._waiting:
            self._waiting.popleft().state = "cancelled"
