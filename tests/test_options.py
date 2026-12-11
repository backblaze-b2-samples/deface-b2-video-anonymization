"""Every float option is finite and validated before any B2 call, model load or run id."""
import pytest

from b2_face_anonymize import anonymize as an, cli, pipeline as pl
from b2_face_anonymize.storage import Upload

from conftest import EXAMPLES

NORTH = f"{EXAMPLES}/depot-north"
CASES = [
    ["anonymize", "--prefix", "fleet/", "--release", "r1", "--threshold"],
    ["anonymize", "--prefix", "fleet/", "--release", "r1", "--mask-scale"],
    ["anonymize", "--prefix", "fleet/", "--release", "r1", "--part-size-mb"],
    ["anonymize", "--prefix", "fleet/", "--release", "r1", "--multipart-threshold-mb"],
    ["ingest", NORTH, "--prefix", "fleet/", "--part-size-mb"],
    ["ingest", NORTH, "--prefix", "fleet/", "--multipart-threshold-mb"],
    ["demo", "--prefix", "fleet/", "--examples", EXAMPLES, "--part-size-mb"],
    ["demo", "--prefix", "fleet/", "--examples", EXAMPLES, "--multipart-threshold-mb"],
]


@pytest.fixture
def nothing_runs(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("B2 or the model was reached")
    monkeypatch.setattr(pl.Store, "for_role", staticmethod(refuse))
    monkeypatch.setattr(an, "Detector", refuse)


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
@pytest.mark.parametrize("argv", CASES, ids=lambda a: f"{a[0]}{a[-1]}")
def test_non_finite_float_options_are_config_errors(fake_env, nothing_runs, capsys, argv, value):
    code = cli.main(argv[:-1] + [f"{argv[-1]}={value}"])  # "--opt=-inf": argparse reads -inf as a value
    out, err = capsys.readouterr()
    assert code == 2, err
    assert "error (config)" in err and "Traceback" not in err
    assert "run  " not in out  # no run id is allocated for a command that fails validation


def test_a_bad_date_fails_before_a_run_id_is_printed(fake_env, nothing_runs, capsys):
    assert cli.main(["ingest", NORTH, "--prefix", "fleet/", "--date", "2026-13-01"]) == 2
    assert "run  " not in capsys.readouterr().out


def test_report_rows_are_strict_json():
    with pytest.raises(ValueError):
        pl.report_body([{"mask_scale": float("inf")}])
    assert pl.report_body([{"a": 1}]) == b'{"a": 1}\n'


def test_interrupt_names_the_cleanup_command_for_what_was_written(fake_env, monkeypatch, capsys):
    def interrupted(layout, items, date, *a, ledger=None, **k):
        ledger.record(Upload("fleet/raw/depot-north/2026-01-01/x.jpg", 1, "h", "v1", 0))
        raise KeyboardInterrupt

    monkeypatch.setattr(pl, "ingest", interrupted)
    assert cli.main(["ingest", NORTH, "--prefix", "fleet/"]) == 130
    out, err = capsys.readouterr()
    run_id = out.split()[1]
    assert f"cleanup --prefix fleet/ --run {run_id}" in err


def test_interrupt_before_any_write_says_nothing_was_written(fake_env, monkeypatch, capsys):
    def interrupted(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(pl, "ingest", interrupted)
    assert cli.main(["ingest", NORTH, "--prefix", "fleet/"]) == 130
    assert "nothing was written" in capsys.readouterr().err
