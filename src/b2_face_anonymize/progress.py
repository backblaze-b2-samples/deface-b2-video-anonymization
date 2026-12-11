"""Progress on stderr: animated on a terminal, a line every few seconds otherwise."""
from __future__ import annotations

import sys
import time

_START = time.monotonic()
_LIVE = False  # an animated line is on the terminal, with no newline after it yet


def clear() -> None:
    """Erase the animated progress line, if one is showing, so the next output starts on a clean line."""
    global _LIVE
    if _LIVE:
        _LIVE = False
        print("\r\x1b[K", end="", file=sys.stderr, flush=True)


def emit(line: str) -> None:
    """Print a result line on stdout, never glued to an animated progress line on the terminal."""
    clear()
    print(line, flush=True)


def say(message: str) -> None:
    clear()
    print(f"{message} [{time.monotonic() - _START:.0f}s]", file=sys.stderr, flush=True)


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} GB"


class Progress:
    """`label: done/total unit (pct)`; bytes are shown as sizes when unit == "bytes"."""

    def __init__(self, label: str, total: float | None, unit: str, every: float = 2.0):
        self.label, self.total, self.unit, self.every = label, total, unit, every
        self.done = 0.0
        self.tty = sys.stderr.isatty()
        self.started = time.monotonic()
        self.last = 0.0
        clear()
        size = f" ({self._fmt(total)})" if total else ""
        print(f"{label}: starting{size}", file=sys.stderr, flush=True)

    def _fmt(self, n: float | None) -> str:
        if n is None:
            return "?"
        return human_bytes(n) if self.unit == "bytes" else f"{int(n)} {self.unit}"

    def _line(self) -> str:
        if self.total:
            pct = min(100.0, 100.0 * self.done / self.total)
            if self.unit == "bytes":
                body = f"{human_bytes(self.done)}/{human_bytes(self.total)} ({pct:.0f}%)"
            else:
                body = f"{int(self.done)}/{int(self.total)} {self.unit} ({pct:.0f}%)"
        else:
            body = self._fmt(self.done)
        return f"{self.label}: {body} [{time.monotonic() - self.started:.0f}s]"

    def advance(self, n: float = 1) -> None:
        global _LIVE
        self.done += n
        now = time.monotonic()
        if self.tty:
            if now - self.last >= 0.1:
                self.last = now
                _LIVE = True
                print("\r" + self._line(), end="", file=sys.stderr, flush=True)
        elif now - self.last >= self.every:
            self.last = now
            print(self._line(), file=sys.stderr, flush=True)

    def finish(self) -> None:
        if self.total is not None and self.done < self.total:
            self.total = self.done or self.total
        clear()
        print(f"{self._line()} done", file=sys.stderr, flush=True)
