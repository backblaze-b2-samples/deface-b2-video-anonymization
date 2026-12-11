"""End to end against real Backblaze B2 with the four role keys. Skipped without credentials.

Writes under --prefix (default: a fresh deface-b2-video-anonymization/<UTC time>-<hex>/), into a
site of its own, and deletes exactly the object versions it wrote.
"""
import json
import os
import secrets
import shutil

import pytest

from b2_face_anonymize import config, pipeline as pl, storage
from b2_face_anonymize.config import AccessDenied, AuthError, utc_stamp

from conftest import EXAMPLES, ROLE_VARS

pytestmark = pytest.mark.b2


@pytest.fixture
def b2_env(request, monkeypatch, tmp_path):
    config.load_env()  # .env in the repo root, if any
    missing = [n for n in ROLE_VARS if not os.environ.get(n)]
    if missing:
        pytest.skip("B2 integration test needs " + ", ".join(missing))
    monkeypatch.chdir(tmp_path)  # the cleanup ledger goes to a temporary directory
    agents = []
    real = storage.make_client

    def recording_client(*args, **kw):
        client = real(*args, **kw)
        client.meta.events.register(
            "before-send.s3.*", lambda request, **_: agents.append(request.headers.get("User-Agent", b"")))
        return client

    monkeypatch.setattr(storage, "make_client", recording_client)
    root = config.normalize_prefix(request.config.getoption("--prefix") or config.default_prefix())
    return pl.Layout(root), tmp_path, agents


def test_anonymize_release_and_deliver_against_b2(b2_env, capsys):
    layout, tmp, agents = b2_env
    site = f"it-{secrets.token_hex(3)}"
    site_dir = tmp / "input" / site
    site_dir.mkdir(parents=True)
    for d in sorted(os.listdir(EXAMPLES)):
        for f in sorted(os.listdir(os.path.join(EXAMPLES, d))):
            shutil.copy(os.path.join(EXAMPLES, d, f), site_dir / f)
    items = [(site, str(site_dir / f)) for f in sorted(os.listdir(site_dir))]
    date, release = config.today(), f"it-{utc_stamp()}"
    ledger = pl.Ledger(layout.root)
    try:
        ups = pl.ingest(layout, items, date, threshold_mib=5, part_mib=5, ledger=ledger)
        assert len(ups) == 4 and any(u.parts >= 2 for u in ups), "the 1080p clip goes multipart"

        rows, report_key = pl.anonymize(layout, release, [site], date, threshold_mib=5, part_mib=5, ledger=ledger)
        assert len(rows) == 4 and all(r["status"] == "ok" for r in rows)
        by_name = {os.path.basename(r["raw_key"]): r for r in rows}
        assert by_name["badge-check-0001.jpg"]["detections"] == 3
        assert by_name["empty-bay-0002.jpg"]["detections"] == 0
        assert by_name["cam1-entrance.mp4"]["max_faces_per_frame"] == 2
        assert by_name["cam2-loading-bay.mp4"]["max_faces_per_frame"] == 2
        assert any(r["upload"].startswith("multipart") for r in rows)
        for r in rows:
            assert r["execution_provider"] == "CPUExecutionProvider"
            assert r["deface_version"] == "1.5.0" and r["detector"] == "CenterFace" and r["threshold"] == 0.2
            assert r["anonymized_key"] == layout.anonymized(release, layout.rel_from_raw(r["raw_key"]))

        checks = pl.verify(layout, release, [site], date)
        names = [c[0] for c in checks]
        assert all(ok for _, ok, _ in checks)
        for needed in ("release key cannot read raw/", "release key cannot list raw/",
                       "writer key cannot read what it wrote", "raw-reader key cannot read the release"):
            assert needed in names

        # The release key is refused on raw/ with an HTTP 401 or 403.
        release_store = storage.Store.for_role("release")
        with pytest.raises((AccessDenied, AuthError)) as e:
            release_store.get_bytes(rows[0]["raw_key"])
        assert "HTTP 401" in str(e.value) or "HTTP 403" in str(e.value)

        # The report rows read back through the admin key match what anonymize returned.
        admin = storage.Store.for_role("admin")
        stored = [json.loads(x) for x in admin.get_bytes(report_key).decode().splitlines()]
        assert stored == json.loads(json.dumps(rows))

        manifest, items_out = pl.deliver(layout, release, expires=600, check=True)
        assert len(items_out) == 4
        assert all(i["fetched_sha256"] == i["sha256"] for i in items_out)
        assert oct(os.stat(manifest).st_mode & 0o777) == "0o600"
    finally:
        written = {e["key"] for e in ledger.entries()}
        pl.cleanup(layout, [ledger.run_id])
    admin = storage.Store.for_role("admin")
    assert written and not any(admin.exists(k) for k in written)
    ua = [a.decode() if isinstance(a, bytes) else a for a in agents]
    assert ua and all(config.USER_AGENT_EXTRA in a for a in ua)
