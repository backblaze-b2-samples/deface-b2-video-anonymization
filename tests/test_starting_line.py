"""The `starting` line belongs to commands that do work, not to --help or argparse errors."""
import argparse

import pytest

from b2_face_anonymize import cli, pipeline as pl

STARTING = "b2-face-anonymize: starting"


def _subcommands() -> list[str]:
    parser = cli.build_parser()
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return sorted(action.choices)


@pytest.mark.parametrize("argv", [[], *[[name] for name in _subcommands()]], ids=lambda a: " ".join(a) or "top-level")
def test_help_prints_only_the_help(argv, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main([*argv, "--help"])
    out, err = capsys.readouterr()
    assert stop.value.code == 0
    assert "usage:" in out
    assert "starting" not in err


def test_every_subcommand_is_covered():
    assert {"ingest", "anonymize", "verify", "release", "cleanup", "demo"} <= set(_subcommands())


def test_a_usage_error_prints_only_the_usage_error(capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["release"])  # --release is required
    assert stop.value.code == 2
    assert "starting" not in capsys.readouterr().err


def test_a_validation_error_prints_no_starting_line(fake_env, capsys):
    assert cli.main(["release", "--prefix", "fleet/", "--release", "r1", "--expires", "1"]) == 2
    err = capsys.readouterr().err
    assert "error (config)" in err and "starting" not in err


def test_a_command_that_does_work_still_prints_starting(fake_env, monkeypatch, capsys):
    monkeypatch.setattr(pl, "deliver", lambda *a, **k: ("manifest.json", []))
    assert cli.main(["release", "--prefix", "fleet/", "--release", "r1"]) == 0
    out, err = capsys.readouterr()
    assert err.splitlines()[0] == STARTING
    assert "manifest  " in out
