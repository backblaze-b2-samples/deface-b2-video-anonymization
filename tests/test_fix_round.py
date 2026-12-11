"""Settings validation before any B2 call, and cleanup scoped to one run."""
import pytest

from b2_face_anonymize import cli, pipeline as pl
from b2_face_anonymize.config import ConfigError
from b2_face_anonymize.storage import Upload

from conftest import EXAMPLES


class FakeAdmin:
    def __init__(self):
        self.deleted = []

    def delete_version(self, key, version_id):
        self.deleted.append((key, version_id))

    def exists(self, key):
        return False


@pytest.fixture
def no_b2(monkeypatch):
    def refuse(role):
        raise AssertionError(f"B2 was called with the {role} key")
    monkeypatch.setattr(pl.Store, "for_role", staticmethod(refuse))


@pytest.mark.parametrize("flag,value", [("--threshold", "1.5"), ("--threshold", "0"),
                                        ("--mask-scale", "0.5"), ("--crf", "60")])
def test_invalid_anonymize_settings_are_config_errors_before_any_b2_call(fake_env, no_b2, capsys, flag, value):
    code = cli.main(["anonymize", "--prefix", "fleet/", "--release", "r1", flag, value])
    err = capsys.readouterr().err
    assert code == 2, err
    assert "error (config)" in err


def test_cleanup_deletes_only_the_named_run(clean_env, monkeypatch):
    admin = FakeAdmin()
    monkeypatch.setattr(pl.Store, "for_role", staticmethod(lambda role: admin))
    layout = pl.Layout("fleet/")
    kept, other = pl.Ledger(layout.root, "run-a"), pl.Ledger(layout.root, "run-b")
    kept.record(Upload("fleet/raw/s/2026-01-01/a.mp4", 1, "h", "va", 0))
    other.record(Upload("fleet/raw/s/2026-01-02/b.mp4", 1, "h", "vb", 0))
    assert pl.cleanup(layout, ["run-b"]) == 1
    assert admin.deleted == [("fleet/raw/s/2026-01-02/b.mp4", "vb")]
    assert [e["key"] for e in kept.entries()] == ["fleet/raw/s/2026-01-01/a.mp4"]


def test_a_failed_demo_deletes_only_what_it_wrote(fake_env, monkeypatch, capsys):
    """A kept set from an earlier demo under the same prefix survives a later demo's cleanup."""
    admin = FakeAdmin()
    monkeypatch.setattr(pl.Store, "for_role", staticmethod(lambda role: admin))
    root = "fleet/"
    pl.Ledger(root, "kept-run").record(Upload("fleet/raw/depot-north/2026-01-01/x.jpg", 1, "h", "kept", 0))

    def failing_ingest(layout, items, date, *args, ledger=None, **kw):
        ledger.record(Upload(f"fleet/raw/depot-north/{date}/y.jpg", 1, "h", "new", 0))
        raise ConfigError("simulated failure after one upload")

    monkeypatch.setattr(pl, "ingest", failing_ingest)
    code = cli.main(["demo", "--prefix", root, "--examples", EXAMPLES, "--date", "2026-01-02"])
    assert code == 2
    assert admin.deleted == [("fleet/raw/depot-north/2026-01-02/y.jpg", "new")]


def test_cleanup_needs_an_explicit_run_or_all(fake_env, no_b2, capsys):
    assert cli.main(["cleanup", "--prefix", "fleet/"]) == 2
    assert "--run" in capsys.readouterr().err
