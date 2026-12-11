import pytest

from b2_face_anonymize import pipeline as pl
from b2_face_anonymize.config import ConfigError
from b2_face_anonymize.storage import Upload

L = pl.Layout("fleet/")


def test_layout_matches_the_card():
    assert L.raw("depot-a", "2026-01-02", "cam.mp4") == "fleet/raw/depot-a/2026-01-02/cam.mp4"
    assert L.raw("depot-a") == "fleet/raw/depot-a/"
    assert L.anonymized("r1", "depot-a/2026-01-02/cam.mp4") == "fleet/anonymized/r1/depot-a/2026-01-02/cam.mp4"
    assert L.reports("r1") == "fleet/reports/r1/"


@pytest.mark.parametrize("key", [
    "fleet/raw/depot-a/2026-01-02/../../anonymized/x.mp4",
    "fleet/raw/depot-a/x.mp4",
    "fleet/raw/Depot A/2026-01-02/x.mp4",
    "fleet/raw/depot-a/2026-01-02/sub/x.mp4",
    "other/raw/depot-a/2026-01-02/x.mp4",
])
def test_raw_keys_outside_the_layout_are_rejected(key):
    """Negative test: object names from the bucket never become paths outside the layout."""
    with pytest.raises(ConfigError):
        L.rel_from_raw(key)


def test_ledger_records_exact_keys_per_root_and_run(clean_env):
    a, b = pl.Ledger("fleet/run-1/", "r1"), pl.Ledger("fleet/run-2/", "r1")
    a.record(Upload("fleet/run-1/raw/s/2026-01-01/x.mp4", 1, "h", "v1", 0))
    assert [e["key"] for e in a.entries()] == ["fleet/run-1/raw/s/2026-01-01/x.mp4"]
    assert b.entries() == []
    assert pl.Ledger.runs("fleet/run-1/") == ["r1"]
    a.remove()
    assert a.entries() == []


def test_cleanup_of_an_unknown_run_deletes_nothing(clean_env):
    with pytest.raises(ConfigError):
        pl.cleanup(pl.Layout("fleet/run-3/"), ["r9"])


@pytest.mark.parametrize("threshold,part", [(16, 4), (5, 8)])
def test_upload_sizes_keep_multipart_to_two_or_more_parts(threshold, part):
    with pytest.raises(ConfigError):
        pl._sizes(threshold, part)


def test_presigned_links_are_redacted_by_default():
    assert pl.redact("https://s3.ab-fake-001.backblazeb2.com/b/k.mp4?query=abc", "b") == \
        "https://s3.ab-fake-001.backblazeb2.com/<bucket>/k.mp4?<signature>"


def test_redacted_links_hide_the_bucket_name():
    url = "https://s3.ab-fake-001.backblazeb2.com/my-private-bucket/fleet/anonymized/r1/a.mp4?query=abc"
    shown = pl.redact(url, "my-private-bucket")
    assert "my-private-bucket" not in shown
    assert shown == "https://s3.ab-fake-001.backblazeb2.com/<bucket>/fleet/anonymized/r1/a.mp4?<signature>"


def test_progress_lines_end_with_a_single_newline(capsys):
    from b2_face_anonymize.progress import Progress
    p = Progress("step", 2, "files")
    p.advance(2)
    p.finish()
    err = capsys.readouterr().err
    assert "\n\n" not in err and err.endswith("done\n")
