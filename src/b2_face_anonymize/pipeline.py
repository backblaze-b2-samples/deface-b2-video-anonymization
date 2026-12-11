"""The B2 workflow: ingest raw footage, anonymize it into a release, verify, deliver, clean up.

Layout under the root prefix:
  raw/<site>/<date>/<file>                     restricted footage (raw-reader key reads it)
  anonymized/<release>/<site>/<date>/<file>    blurred counterparts (writer writes, release reads)
  reports/<release>/<UTC time>.jsonl           one row per raw file (writer writes)
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import os
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass

from . import anonymize as an
from .config import (
    RELEASE_RE as RUN_RE,
    AccessDenied,
    AuthError,
    ConfigError,
    MediaError,
    SampleError,
    VerifyError,
    check_date,
    check_name,
    check_release,
    check_site,
    new_run_id,
    utc_stamp,
)
from .progress import Progress, human_bytes, say
from .storage import MB, Store, Upload, sha256_file

MiB = 1024 * 1024
INSIDE_MIN = 8.0    # mean pixel change a blurred face region must reach (0-255 scale)
OUTSIDE_MAX = 3.0   # mean pixel change allowed away from faces (re-encoding noise)


@dataclass(frozen=True)
class Layout:
    root: str

    def raw(self, site: str | None = None, date: str | None = None, name: str | None = None) -> str:
        parts = [p for p in (site, date, name) if p]
        return self.root + "raw/" + "".join(p + "/" for p in parts[:2]) + (parts[2] if len(parts) > 2 else "")

    def anonymized(self, release: str, rel: str = "") -> str:
        return f"{self.root}anonymized/{release}/{rel}"

    def reports(self, release: str) -> str:
        return f"{self.root}reports/{release}/"

    def rel_from_raw(self, key: str) -> str:
        """`<site>/<date>/<name>` of a raw key, or ConfigError for anything else (no traversal)."""
        prefix = self.root + "raw/"
        if not key.startswith(prefix):
            raise ConfigError(f"{key} is not under {prefix}")
        parts = key[len(prefix):].split("/")
        if len(parts) != 3:
            raise ConfigError(f"{key} is not raw/<site>/<date>/<file>")
        site, date, name = parts
        check_site(site), check_date(date), check_name(name)
        return "/".join(parts)


class Ledger:
    """Exact keys and versions one command (a run) wrote under a root, so cleanup deletes only those.

    Stored on this machine as .local/ledger/<root with / as __>/<run id>.jsonl.
    """

    def __init__(self, root: str, run_id: str | None = None):
        self.root = root
        self.recorded = 0
        self.run_id = run_id or new_run_id()
        if not RUN_RE.match(self.run_id):
            raise ConfigError(f"run id {self.run_id!r} must be letters, digits, '.', '_' or '-'")
        self.path = os.path.join(self.folder(root), self.run_id + ".jsonl")

    @staticmethod
    def folder(root: str) -> str:
        return os.path.join(os.getcwd(), ".local", "ledger", root.strip("/").replace("/", "__"))

    @classmethod
    def runs(cls, root: str) -> list[str]:
        d = cls.folder(root)
        if not os.path.isdir(d):
            return []
        return sorted(f[:-len(".jsonl")] for f in os.listdir(d) if f.endswith(".jsonl"))

    def record(self, up: Upload) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"key": up.key, "version_id": up.version_id}) + "\n")
        self.recorded += 1

    def entries(self) -> list[dict]:
        if not os.path.isfile(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def remove(self) -> None:
        if os.path.isfile(self.path):
            os.remove(self.path)


def _sizes(threshold_mib: float, part_mib: float) -> tuple[int, int]:
    for flag, v in (("--multipart-threshold-mb", threshold_mib), ("--part-size-mb", part_mib)):
        if not math.isfinite(v):
            raise ConfigError(f"{flag} must be a finite number")
    part = int(part_mib * MiB)
    threshold = int(threshold_mib * MiB)
    if part < 5 * MiB:
        raise ConfigError("--part-size-mb must be at least 5 (the S3 minimum part size)")
    if threshold < part:
        raise ConfigError("--multipart-threshold-mb must be at least --part-size-mb, so a multipart upload has 2 or more parts")
    return threshold, part


def _upload(store: Store, ledger: Ledger, key: str, path: str, sha: str, threshold: int, part: int, label: str) -> Upload:
    size = os.path.getsize(path)
    how = f"multipart, {-(-size // part)} parts" if size > threshold else "put_object"
    prog = Progress(f"{label} ({how})", size, "bytes")
    up = store.upload_file(key, path, an.content_type(key), sha, threshold, part, prog.advance)
    ledger.record(up)
    prog.finish()
    return up


# ---- ingest -------------------------------------------------------------------------------

def ingest(layout: Layout, items: list[tuple[str, str]], date: str, threshold_mib: float = 16,
           part_mib: float = 8, ledger: Ledger | None = None) -> list[Upload]:
    """Upload local raw files to raw/<site>/<date>/ with the admin key and read each one back."""
    check_date(date)
    threshold, part = _sizes(threshold_mib, part_mib)
    files = []
    for site, path in items:
        check_site(site)
        name = check_name(os.path.basename(path))
        if not an.media_kind(name):
            raise ConfigError(f"{path}: not a supported video ({', '.join(an.VIDEO_EXT)}) or image ({', '.join(an.IMAGE_EXT)})")
        files.append((site, path, layout.raw(site, date, name)))
    if not files:
        raise ConfigError("nothing to ingest: no video or image files found")
    admin = Store.for_role("admin")
    ledger = ledger or Ledger(layout.root)
    out = []
    total = sum(os.path.getsize(p) for _, p, _ in files)
    say(f"ingest: {len(files)} files, {human_bytes(total)}, into {layout.raw()}")
    for n, (site, path, key) in enumerate(files, 1):
        if admin.exists(key):
            raise ConfigError(f"{key} already exists; raw footage is never overwritten (use another --date or --prefix)")
        sha = sha256_file(path)
        up = _upload(admin, ledger, key, path, sha, threshold, part, f"upload {n} of {len(files)} {key}")
        _read_back(admin, key, up.size, sha)
        out.append(up)
        print(f"raw  {key}  {up.size} bytes  sha256 {sha}  upload {'multipart ' + str(up.parts) + ' parts' if up.parts else 'put_object'}")
    return out


def _read_back(store: Store, key: str, size: int, sha: str) -> None:
    head = store.head(key)
    if int(head["ContentLength"]) != size:
        raise VerifyError(f"{key}: B2 reports {head['ContentLength']} bytes, wrote {size}")
    with tempfile.TemporaryDirectory() as tmp:
        got_size, got_sha = store.download(key, os.path.join(tmp, "readback"))
    if got_size != size or got_sha != sha:
        raise VerifyError(f"{key}: read-back does not match what was written (size or SHA-256)")


# ---- anonymize ----------------------------------------------------------------------------

def _listings(layout: Layout, sites: list[str] | None, date: str | None) -> list[str]:
    for s in sites or []:
        check_site(s)
    if date:
        check_date(date)
        if not sites:
            raise ConfigError("--date needs --site (raw keys are raw/<site>/<date>/<file>)")
    return [layout.raw(s, date) for s in sites] if sites else [layout.raw()]


def anonymize(layout: Layout, release: str, sites: list[str] | None = None, date: str | None = None,
              threshold: float = 0.2, mask_scale: float = 1.3, crf: int = 18,
              threshold_mib: float = 16, part_mib: float = 8, ledger: Ledger | None = None) -> tuple[list[dict], str]:
    """Read raw files (raw-reader key), blur faces on CPU, write the release and report (writer key)."""
    check_release(release)
    listings = _listings(layout, sites, date)
    an.check_settings(threshold, mask_scale)
    if not 0 <= crf <= 51:
        raise ConfigError("--crf must be between 0 and 51")
    mp_threshold, part = _sizes(threshold_mib, part_mib)
    raw = Store.for_role("raw-reader")
    writer = Store.for_role("writer")
    ledger = ledger or Ledger(layout.root)
    say(f"anonymize: listing {', '.join(listings)} with the raw-reader key")
    keys, skipped = [], 0
    for key, _ in (obj for listing in listings for obj in raw.list(listing)):
        try:
            layout.rel_from_raw(key)
        except ConfigError as e:
            say(f"anonymize: skipping {e}")
            skipped += 1
            continue
        if an.media_kind(key):
            keys.append(key)
        else:
            skipped += 1
    if not keys:
        raise ConfigError(f"no raw video or image files under {', '.join(listings)}")
    say(f"anonymize: loading the CenterFace model (deface {an.deface_version()}) on onnxruntime")
    det = an.Detector(threshold=threshold, mask_scale=mask_scale)
    say(f"anonymize: {len(keys)} files, detector {an.DETECTOR} on {det.provider}, threshold {threshold}"
        + (f", {skipped} other objects skipped" if skipped else ""))
    rows = []
    for n, key in enumerate(keys, 1):
        rel = layout.rel_from_raw(key)
        out_key = layout.anonymized(release, rel)
        name = os.path.basename(key)
        say(f"anonymize: file {n} of {len(keys)}: {rel}")
        row = {"raw_key": key, "anonymized_key": None, "media": an.media_kind(key), "detector": an.DETECTOR,
               "deface_version": an.deface_version(), "execution_provider": det.provider,
               "threshold": threshold, "mask_scale": mask_scale, "replacewith": "blur"}
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "raw-" + name)
            dst = os.path.join(tmp, name)
            head_size = int(raw.head(key)["ContentLength"])
            prog = Progress(f"download {n} of {len(keys)} {name}", head_size, "bytes")
            raw_size, raw_sha = raw.download(key, src, prog.advance)
            prog.finish()
            try:
                res = det.video(src, dst, crf=crf, label=f"deface {n} of {len(keys)}") if row["media"] == "video" \
                    else det.image(src, dst)
            except MediaError as e:
                row.update(status="failed", error=str(e), raw_bytes=raw_size, raw_sha256=raw_sha)
                rows.append(row)
                say(f"anonymize: {rel} failed: {e}")
                continue
            sha = sha256_file(dst)
            up = _upload(writer, ledger, out_key, dst, sha, mp_threshold, part, f"upload {n} of {len(keys)} {name}")
        row.update(status="ok", anonymized_key=out_key, detections=res.detections, frames=res.frames,
                   frames_with_faces=res.frames_with_faces, max_faces_per_frame=res.max_faces_per_frame,
                   width=res.width, height=res.height, fps=res.fps, raw_bytes=raw_size, raw_sha256=raw_sha,
                   anonymized_bytes=up.size, anonymized_sha256=sha,
                   upload=f"multipart {up.parts} parts" if up.parts else "put_object",
                   sample_regions=res.sample_regions(),
                   processed_at=_dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"))
        rows.append(row)
        print(f"anonymized  {out_key}  detections {res.detections}  max faces/frame {res.max_faces_per_frame}"
              f"  frames {res.frames}  {up.size} bytes  sha256 {sha}  upload {row['upload']}")
    report_key = layout.reports(release) + utc_stamp() + ".jsonl"
    body = report_body(rows)
    up = writer.put_bytes(report_key, body, "application/x-ndjson", hashlib.sha256(body).hexdigest())
    ledger.record(up)
    print(f"report  {report_key}  {len(rows)} rows  {up.size} bytes  sha256 {up.sha256}")
    failed = [r["raw_key"] for r in rows if r["status"] != "ok"]
    if failed:
        raise MediaError(f"{len(failed)} of {len(rows)} files could not be anonymized (see their report rows)")
    return rows, report_key


def report_body(rows: list[dict]) -> bytes:
    """JSONL, strict: a NaN or infinity raises instead of writing invalid JSON."""
    return "".join(json.dumps(r, sort_keys=True, allow_nan=False) + "\n" for r in rows).encode()


# ---- verify -------------------------------------------------------------------------------

def _expect_denied(fn) -> str:
    try:
        fn()
    except (AccessDenied, AuthError) as e:
        return "denied (" + str(e).rsplit(": ", 1)[-1] + ")"
    return ""


def verify(layout: Layout, release: str, sites: list[str] | None = None, date: str | None = None) -> list[tuple[str, bool, str]]:
    """Check coverage, read-back, preserved format, blurred regions and key scoping."""
    check_release(release)
    listings = _listings(layout, sites, date)
    admin = Store.for_role("admin")
    raw = Store.for_role("raw-reader")
    rel_store = Store.for_role("release")
    writer = Store.for_role("writer")
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f": {detail}" if detail else ""))

    say(f"verify: reading reports under {layout.reports(release)} with the admin key")
    rows: dict[str, dict] = {}
    report_keys = sorted(k for k, _ in admin.list(layout.reports(release)) if k.endswith(".jsonl"))
    for rk in report_keys:  # later reports win for the same raw key
        for line in admin.get_bytes(rk).decode().splitlines():
            if line.strip():
                r = json.loads(line)
                rows[r["raw_key"]] = r
    check("reports exist", bool(report_keys), f"{len(report_keys)} report file(s), {len(rows)} rows")

    say(f"verify: listing {', '.join(listings)} with the raw-reader key and the release with the release key")
    raw_keys = sorted(k for listing in listings for k, _ in raw.list(listing) if an.media_kind(k))
    out_prefixes = [layout.anonymized(release, p[len(layout.raw()):]) for p in listings]
    released = {k: v for p in out_prefixes for k, v in rel_store.list(p)}
    missing_rows = [k for k in raw_keys if k not in rows or rows[k].get("status") != "ok"]
    check("every raw file has an ok report row", not missing_rows and bool(raw_keys),
          f"{len(raw_keys)} raw files" + (f"; missing: {', '.join(missing_rows)}" if missing_rows else ""))
    missing_out = [k for k in raw_keys if k in rows and rows[k].get("anonymized_key") not in released]
    check("every raw file has an anonymized counterpart", not missing_out and bool(raw_keys),
          f"{len(released)} objects in the release" + (f"; missing: {', '.join(missing_out)}" if missing_out else ""))
    extra = sorted(set(released) - {rows[k]["anonymized_key"] for k in raw_keys if k in rows})
    check("every anonymized file has a report row and a raw original", not extra, ", ".join(extra))

    todo = [k for k in raw_keys if k in rows and rows[k].get("status") == "ok" and rows[k]["anonymized_key"] in released]
    for n, key in enumerate(todo, 1):
        row = rows[key]
        out_key = row["anonymized_key"]
        say(f"verify: file {n} of {len(todo)}: {layout.rel_from_raw(key)} (downloads the raw and anonymized file)")
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "raw" + os.path.splitext(key)[1]), os.path.join(tmp, "anon" + os.path.splitext(key)[1])
            raw_size, raw_sha = raw.download(key, src)
            meta_sha = rel_store.head(out_key).get("Metadata", {}).get("sha256")
            anon_size, anon_sha = rel_store.download(out_key, dst)
            check(f"{out_key} read back", anon_size == row["anonymized_bytes"] and anon_sha == row["anonymized_sha256"] == meta_sha,
                  f"{anon_size} bytes, sha256 {anon_sha}")
            check(f"{key} unchanged", raw_size == row["raw_bytes"] and raw_sha == row["raw_sha256"], f"sha256 {raw_sha}")
            if row["media"] == "video":
                a, b = an.probe_video(src), an.probe_video(dst)
                check(f"{out_key} keeps resolution, frame rate and frame count",
                      a[:2] == b[:2] and abs(a[2] - b[2]) < 0.01 and a[3] == b[3],
                      f"{b[0]}x{b[1]} at {b[2]:g} fps, {b[3]} frames (raw {a[0]}x{a[1]} at {a[2]:g} fps, {a[3]} frames)")
            else:
                fa, fb = an.read_frames(src, {0})[0], an.read_frames(dst, {0})[0]
                check(f"{out_key} keeps resolution", fa.shape == fb.shape, f"{fb.shape[1]}x{fb.shape[0]}")
            samples = row.get("sample_regions") or [{"frame": 0, "boxes": []}]
            wanted = {s["frame"] for s in samples}
            fa, fb = an.read_frames(src, wanted), an.read_frames(dst, wanted)
            worst_in, worst_out = None, 0.0
            for s in samples:
                inside, outside = an.region_change(fa[s["frame"]], fb[s["frame"]], s["boxes"])
                if s["boxes"]:
                    worst_in = inside if worst_in is None else min(worst_in, inside)
                worst_out = max(worst_out, outside)
            if row["detections"]:
                check(f"{out_key} changed inside detected faces", worst_in is not None and worst_in >= INSIDE_MIN,
                      f"min mean change {worst_in:.1f} over {len(samples)} sampled frames (needs >= {INSIDE_MIN})")
            check(f"{out_key} unchanged outside faces", worst_out <= OUTSIDE_MAX,
                  f"max mean change {worst_out:.2f} (allowed <= {OUTSIDE_MAX})")

    if raw_keys:
        probe = raw_keys[0]
        some_out = next(iter(released), None)
        d = _expect_denied(lambda: rel_store.get_bytes(probe))
        check("release key cannot read raw/", bool(d), d or "read succeeded")
        d = _expect_denied(lambda: next(rel_store.list(layout.raw()), None))
        check("release key cannot list raw/", bool(d), d or "listing succeeded")
        if some_out:
            d = _expect_denied(lambda: writer.get_bytes(some_out))
            check("writer key cannot read what it wrote", bool(d), d or "read succeeded")
            d = _expect_denied(lambda: raw.get_bytes(some_out))
            check("raw-reader key cannot read the release", bool(d), d or "read succeeded")
    failed = [c for c in checks if not c[1]]
    if failed:
        raise VerifyError(f"{len(failed)} of {len(checks)} checks failed")
    return checks


# ---- deliver ------------------------------------------------------------------------------

def redact(url: str, bucket: str) -> str:
    """The link without its signature and without the bucket name."""
    base = url.split("?", 1)[0].replace(f"/{bucket}/", "/<bucket>/", 1)
    return base + "?<signature>"


def deliver(layout: Layout, release: str, expires: int = 3600, out: str | None = None,
            show_links: bool = False, check: bool = False) -> tuple[str, list[dict]]:
    """List the release with the release key, sign a GET link per file and write a delivery manifest."""
    check_release(release)
    if not 60 <= expires <= 7 * 24 * 3600:
        raise ConfigError("--expires must be between 60 seconds and 7 days")
    store = Store.for_role("release")
    prefix = layout.anonymized(release)
    items = []
    now = _dt.datetime.now(_dt.timezone.utc)
    for key, size in store.list(prefix):
        meta = store.head(key)
        items.append({"key": key, "bytes": size, "sha256": meta.get("Metadata", {}).get("sha256"),
                      "url": store.presign(key, expires),
                      "expires_at": (now + _dt.timedelta(seconds=expires)).isoformat(timespec="seconds")})
    if not items:
        raise ConfigError(f"no files under {prefix}; run anonymize for this release first")
    out = out or os.path.join(os.getcwd(), ".local", "deliveries", f"{release}.json")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"release": release, "signed_by": "release key", "files": items}, f, indent=2,
                  allow_nan=False)
    if check:
        prog = Progress("fetch presigned links", len(items), "links")
    for it in items:
        line = f"link  {it['key']}  {it['bytes']} bytes  sha256 {it['sha256']}  {it['url'] if show_links else redact(it['url'], store.bucket)}"
        if check:
            got = _fetch_sha(it["url"])
            it["fetched_sha256"] = got
            if got != it["sha256"]:
                raise VerifyError(f"{it['key']}: presigned link returned different bytes")
            prog.advance()
            line += "  fetched, sha256 matches"
        print(line)
    if check:
        prog.finish()
    return out, items


def _fetch_sha(url: str) -> str:
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            for chunk in iter(lambda: r.read(MB), b""):
                h.update(chunk)
    except urllib.error.HTTPError as e:
        raise VerifyError(f"presigned link returned HTTP {e.code}") from None
    except urllib.error.URLError as e:
        raise VerifyError(f"presigned link could not be fetched: {type(e.reason).__name__}") from None
    return h.hexdigest()


# ---- cleanup ------------------------------------------------------------------------------

def cleanup(layout: Layout, run_ids: list[str]) -> int:
    """Delete, with the admin key, exactly the object versions the named runs recorded on this machine."""
    if not run_ids:
        raise ConfigError("name what to delete: --run <run id> (repeatable) or --all")
    known = Ledger.runs(layout.root)
    unknown = [r for r in run_ids if r not in known]
    if unknown:
        raise ConfigError(f"no run {', '.join(unknown)} recorded under {layout.root} on this machine"
                          + (f" (recorded: {', '.join(known)})" if known else ""))
    ledgers = [Ledger(layout.root, r) for r in run_ids]
    entries = [(lg, e) for lg in ledgers for e in lg.entries()]
    if not entries:
        for lg in ledgers:
            lg.remove()
        say(f"cleanup: nothing recorded for run {', '.join(run_ids)}")
        return 0
    admin = Store.for_role("admin")
    prog = Progress(f"cleanup {layout.root} run {', '.join(run_ids)}", len(entries), "object versions")
    for lg in ledgers:
        for e in lg.entries():
            if not e.get("version_id"):
                raise SampleError(f"{e['key']}: no version recorded; delete it by hand")
            admin.delete_version(e["key"], e["version_id"])
            prog.advance()
        left = sorted({e["key"] for e in lg.entries() if admin.exists(e["key"])})
        lg.remove()
        if left:
            say(f"cleanup: {len(left)} keys of run {lg.run_id} still have a version written by something else")
    prog.finish()
    print(f"cleanup: deleted {len(entries)} object versions recorded by run {', '.join(run_ids)}")
    return len(entries)
