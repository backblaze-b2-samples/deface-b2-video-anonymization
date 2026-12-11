import os
import re

import pytest

from b2_face_anonymize import config as c
from b2_face_anonymize.cli import main


def test_missing_variables_are_named_without_values(clean_env, monkeypatch):
    monkeypatch.setenv("B2_APPLICATION_KEY", "very-secret-value-123")
    with pytest.raises(c.ConfigError) as e:
        c.role_credentials("admin")
    assert "B2_APPLICATION_KEY_ID" in str(e.value)
    assert "very-secret-value-123" not in str(e.value)


def test_cli_reports_config_error_with_its_own_exit_code(clean_env, capsys):
    code = main(["verify", "--prefix", "p/", "--release", "r1"])
    err = capsys.readouterr().err
    assert code == c.ConfigError.exit_code == 2
    assert "error (config): missing environment variables" in err


def test_commands_other_than_ingest_need_a_prefix(fake_env, capsys):
    assert main(["anonymize", "--release", "r1"]) == 2
    assert "--prefix is required" in capsys.readouterr().err


def test_error_classes_have_distinct_exit_codes():
    codes = [cls.exit_code for cls in (c.ConfigError, c.AuthError, c.AccessDenied, c.StorageError,
                                       c.MediaError, c.VerifyError)]
    assert len(set(codes)) == len(codes)


def test_region_is_validated_and_drives_the_endpoint(clean_env, monkeypatch):
    monkeypatch.setenv("B2_REGION", "not a region")
    with pytest.raises(c.ConfigError):
        c.region()
    monkeypatch.setenv("B2_REGION", "ef-fake-003")
    assert c.endpoint_url(c.region()) == "https://s3.ef-fake-003.backblazeb2.com"


def test_default_prefix_is_named_after_the_sample_and_fresh():
    a, b = c.default_prefix(), c.default_prefix()
    assert re.match(r"^deface-b2-video-anonymization/\d{8}T\d{6}Z-[0-9a-f]{4}/$", a)
    assert a != b


@pytest.mark.parametrize("bad", ["", "/", "a/../b", "a//b", "a b/", "./x"])
def test_prefix_rejects_unsafe_values(bad):
    with pytest.raises(c.ConfigError):
        c.normalize_prefix(bad)


def test_prefix_is_normalized():
    assert c.normalize_prefix("/fleet/video") == "fleet/video/"


@pytest.mark.parametrize("fn,bad", [(c.check_site, "Site A"), (c.check_date, "2026-13-01"),
                                    (c.check_release, "../r"), (c.check_name, "..mp4")])
def test_names_are_validated(fn, bad):
    with pytest.raises(c.ConfigError):
        fn(bad)


def test_dotenv_fills_gaps_but_environment_wins(clean_env, monkeypatch):
    (clean_env / ".env").write_text("B2_BUCKET_NAME=from-dotenv\nB2_REGION=cd-fake-002\n")
    monkeypatch.setenv("B2_REGION", "ab-fake-001")
    monkeypatch.delenv("B2_BUCKET_NAME", raising=False)
    c.load_env()
    assert os.environ["B2_BUCKET_NAME"] == "from-dotenv"
    assert os.environ["B2_REGION"] == "ab-fake-001"
    monkeypatch.delenv("B2_BUCKET_NAME")


def test_shown_paths_are_relative_inside_the_current_directory(clean_env):
    from b2_face_anonymize.cli import _shown
    assert _shown(os.path.join(os.getcwd(), ".local", "deliveries", "r1.json")) == os.path.join(".local", "deliveries", "r1.json")


def test_access_denied_points_at_the_prefix_the_key_was_created_for(fake_env, monkeypatch, capsys):
    from botocore.exceptions import ClientError

    from b2_face_anonymize import cli
    from b2_face_anonymize.storage import translate

    def denied(args):
        err = ClientError({"Error": {"Code": "AccessDenied", "Message": "server text"},
                           "ResponseMetadata": {"HTTPStatusCode": 403}}, "ListObjectsV2")
        raise translate(err, "raw-reader", "list_objects_v2", "fleet/raw/")
    monkeypatch.setattr(cli, "run", denied)
    code = main(["anonymize", "--prefix", "fleet/", "--release", "r1"])
    err = capsys.readouterr().err
    assert code == c.AccessDenied.exit_code == 4
    assert ("error (denied): raw-reader key is not allowed to list_objects_v2 fleet/raw/: "
            "AccessDenied (HTTP 403). Check that --prefix is the root this key was created for "
            '(see docs/setup-b2.md, "If it does not work").') in err
    assert "placeholder-b2_raw_reader_key" not in err
