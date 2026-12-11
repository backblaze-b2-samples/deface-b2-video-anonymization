"""Configuration: environment variables, role keys, prefixes and the error types callers see."""
from __future__ import annotations

import datetime as _dt
import os
import re
import secrets

from dotenv import load_dotenv

SAMPLE_NAME = "deface-b2-video-anonymization"
USER_AGENT_EXTRA = "b2ai-deface-video-anonymization"

# Each role is its own application key and its own boto3 client.
ROLES = {
    # Uploads raw footage, reads reports back and deletes what a run wrote.
    "admin": ("B2_APPLICATION_KEY_ID", "B2_APPLICATION_KEY"),
    # Reads raw footage. Scoped to <root>raw/.
    "raw-reader": ("B2_RAW_READER_KEY_ID", "B2_RAW_READER_KEY"),
    # Writes the anonymized release and the reports. Write-only, scoped to <root>.
    "writer": ("B2_WRITER_KEY_ID", "B2_WRITER_KEY"),
    # Reads the anonymized release and signs presigned links. Scoped to <root>anonymized/.
    "release": ("B2_RELEASE_KEY_ID", "B2_RELEASE_KEY"),
}

REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d{3}$")
SITE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RELEASE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class SampleError(Exception):
    """An error a caller can act on. `kind` and `exit_code` tell error classes apart."""

    kind = "error"
    exit_code = 1


class ConfigError(SampleError):
    kind, exit_code = "config", 2


class AuthError(SampleError):
    kind, exit_code = "auth", 3


class AccessDenied(SampleError):
    kind, exit_code = "denied", 4


class StorageError(SampleError):
    kind, exit_code = "storage", 5


class MediaError(SampleError):
    kind, exit_code = "media", 6


class VerifyError(SampleError):
    kind, exit_code = "verify", 7


def load_env() -> None:
    """Fill unset variables from a .env in the current directory; the environment wins."""
    path = os.path.join(os.getcwd(), ".env")
    if os.path.isfile(path):
        load_dotenv(path, override=False)


def require(*names: str) -> dict[str, str]:
    """Return the named variables, or raise ConfigError naming the missing ones (never values)."""
    missing = [n for n in names if not os.environ.get(n, "").strip()]
    if missing:
        raise ConfigError(
            "missing environment variables: " + ", ".join(missing)
            + ". Set them in the environment or in a .env in the current directory (see .env.example)."
        )
    return {n: os.environ[n].strip() for n in names}


def region() -> str:
    value = require("B2_REGION")["B2_REGION"]
    if not REGION_RE.match(value):
        raise ConfigError("B2_REGION must be the region in your bucket's S3 endpoint (s3.<region>.backblazeb2.com)")
    return value


def endpoint_url(region_name: str) -> str:
    return f"https://s3.{region_name}.backblazeb2.com"


def role_credentials(role: str) -> tuple[str, str]:
    id_name, key_name = ROLES[role]
    values = require(id_name, key_name)
    return values[id_name], values[key_name]


def default_prefix() -> str:
    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{SAMPLE_NAME}/{stamp}-{secrets.token_hex(2)}/"


def normalize_prefix(value: str) -> str:
    """A root prefix: no leading slash, one trailing slash, no empty or dot segments."""
    p = value.strip().lstrip("/")
    if not p:
        raise ConfigError("--prefix must not be empty")
    if not p.endswith("/"):
        p += "/"
    parts = p[:-1].split("/")
    if any(s in ("", ".", "..") for s in parts) or not all(re.match(r"^[A-Za-z0-9._-]+$", s) for s in parts):
        raise ConfigError("--prefix may use letters, digits, '.', '_', '-' and '/' between non-empty segments")
    return p


def check_site(site: str) -> str:
    if not SITE_RE.match(site):
        raise ConfigError(f"site {site!r} must be lowercase letters, digits, '.', '_' or '-'")
    return site


def check_date(date: str) -> str:
    if not DATE_RE.match(date):
        raise ConfigError(f"date {date!r} must be YYYY-MM-DD")
    try:
        _dt.date.fromisoformat(date)
    except ValueError:
        raise ConfigError(f"date {date!r} is not a valid calendar date") from None
    return date


def check_release(release: str) -> str:
    if not RELEASE_RE.match(release):
        raise ConfigError(f"release {release!r} must be letters, digits, '.', '_' or '-'")
    return release


def check_name(name: str) -> str:
    if not NAME_RE.match(name) or ".." in name:
        raise ConfigError(f"file name {name!r} must be letters, digits, '.', '_' or '-'")
    return name


def today() -> str:
    return _dt.datetime.now(_dt.timezone.utc).date().isoformat()


def new_run_id() -> str:
    """Names one command's writes in the local cleanup ledger."""
    return f"{utc_stamp()}-{secrets.token_hex(2)}"


def utc_stamp() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
