import os

import pytest

ROLE_VARS = ["B2_APPLICATION_KEY_ID", "B2_APPLICATION_KEY", "B2_BUCKET_NAME", "B2_REGION",
             "B2_RAW_READER_KEY_ID", "B2_RAW_READER_KEY", "B2_WRITER_KEY_ID", "B2_WRITER_KEY",
             "B2_RELEASE_KEY_ID", "B2_RELEASE_KEY"]
EXAMPLES = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "examples", "raw"))


def pytest_addoption(parser):
    parser.addoption("--prefix", default=None,
                     help="root prefix for the B2 integration test (default: a fresh one)")


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    """No B2 variables and no dotenv file: offline tests never see real credentials."""
    for name in ROLE_VARS + ["B2_PUBLIC_URL_BASE"]:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def fake_env(clean_env, monkeypatch):
    values = {n: f"placeholder-{n.lower()}" for n in ROLE_VARS}
    values["B2_REGION"] = "ab-fake-001"
    for k, v in values.items():
        monkeypatch.setenv(k, v)
    return values
