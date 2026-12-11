"""Progress animates on stderr with `\\r`; a result line on stdout must never be glued to it."""
import sys

import pytest

from b2_face_anonymize import pipeline as pl
from b2_face_anonymize import progress as pg


class Terminal:
    """One screen shared by stdout and stderr: replays `\\r`, erase-to-end-of-line and newlines."""

    def __init__(self, tty: bool):
        self.tty = tty
        self.rows: list[str] = []
        self.line: list[str] = []
        self.col = 0
        self.out = Stream(self, tty=False)  # stdout content is the same on or off a terminal
        self.err = Stream(self, tty=tty)

    def feed(self, text: str) -> None:
        i = 0
        while i < len(text):
            if text.startswith("\x1b[K", i):
                del self.line[self.col:]
                i += 3
                continue
            ch = text[i]
            i += 1
            if ch == "\r":
                self.col = 0
            elif ch == "\n":
                self.rows.append("".join(self.line))
                self.line, self.col = [], 0
            else:
                if self.col < len(self.line):
                    self.line[self.col] = ch
                else:
                    self.line.append(ch)
                self.col += 1

    def screen(self) -> list[str]:
        return self.rows + (["".join(self.line)] if self.line else [])


class Stream:
    def __init__(self, term: Terminal, tty: bool):
        self.term, self.tty, self.text = term, tty, ""

    def write(self, s: str) -> int:
        self.text += s
        self.term.feed(s)
        return len(s)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return self.tty


class FakeStore:
    bucket = "my-bucket"

    def list(self, prefix):
        return iter([(f"{prefix}a{n}.jpg", 10 + n) for n in range(3)])

    def head(self, key):
        return {"Metadata": {"sha256": "abc"}}

    def presign(self, key, expires):
        return f"https://s3.example.test/my-bucket/{key}?sig=1"


@pytest.fixture
def deliver_on(monkeypatch, tmp_path):
    def run(tty: bool) -> Terminal:
        term = Terminal(tty)
        monkeypatch.setattr(sys, "stdout", term.out)
        monkeypatch.setattr(sys, "stderr", term.err)
        monkeypatch.setattr(pl.Store, "for_role", classmethod(lambda cls, role: FakeStore()))
        monkeypatch.setattr(pl, "_fetch_sha", lambda url: "abc")
        monkeypatch.setattr(pg.time, "monotonic", iter(range(0, 10_000, 1)).__next__)  # every update is due
        pl.deliver(pl.Layout("fleet/"), "r1", out=str(tmp_path / "m.json"), check=True)
        return term
    return run


def test_progress_is_cleared_before_a_result_line_on_a_terminal(deliver_on):
    term = deliver_on(tty=True)
    glued = [r for r in term.screen() if "fetch presigned links" in r and "link  " in r]
    assert glued == []
    links = [r for r in term.screen() if r.startswith("link  ")]
    assert len(links) == 3 and all(r.endswith("fetched, sha256 matches") for r in links)
    assert term.screen()[-1].startswith("fetch presigned links: 3/3 links (100%)") and term.screen()[-1].endswith("done")


def test_stdout_content_is_the_same_on_or_off_a_terminal(deliver_on):
    on, off = deliver_on(tty=True), deliver_on(tty=False)
    assert on.out.text == off.out.text
    assert on.out.text.count("\n") == 3 and "\r" not in on.out.text and "\x1b" not in on.out.text


def test_without_a_terminal_progress_and_results_never_share_a_line(deliver_on):
    term = deliver_on(tty=False)
    assert "\r" not in term.err.text and "\x1b" not in term.err.text
    assert [r for r in term.screen() if "fetch presigned links" in r and "link  " in r] == []
