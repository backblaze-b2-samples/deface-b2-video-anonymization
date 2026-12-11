"""b2-face-anonymize: blur faces in raw fleet footage stored in Backblaze B2 and deliver an
anonymized release through presigned links. Results go to stdout, progress to stderr."""
from __future__ import annotations

import argparse
import math
import os
import sys

from . import pipeline as pl
from .anonymize import check_settings
from .config import AccessDenied, ConfigError, SampleError, check_date, check_release, check_site, default_prefix, load_env, normalize_prefix, today, utc_stamp
from .progress import clear, emit, say


def _sites(dirs: list[str], site: str | None) -> list[tuple[str, str]]:
    if site and len(dirs) != 1:
        raise ConfigError("--site works with exactly one directory")
    items = []
    for d in dirs:
        if not os.path.isdir(d):
            raise ConfigError(f"{d} is not a directory (pass one directory per site)")
        name = site or os.path.basename(os.path.normpath(d))
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if os.path.isfile(p) and pl.an.media_kind(f):
                items.append((name, p))
    return items


def _root(args, fresh: bool) -> pl.Layout:
    if args.prefix:
        return pl.Layout(normalize_prefix(args.prefix))
    if not fresh:
        raise ConfigError("--prefix is required: pass the root prefix that ingest printed")
    root = default_prefix()
    emit(f"prefix  {root}  (pass --prefix {root} to the next commands)")
    return pl.Layout(root)


def _upload_flags(p, threshold: float = 16, part: float = 8) -> None:
    p.add_argument("--multipart-threshold-mb", type=float, default=threshold, metavar="MiB",
                   help=f"files larger than this use a multipart upload (default {threshold:g})")
    p.add_argument("--part-size-mb", type=float, default=part, metavar="MiB",
                   help=f"multipart part size, at least 5 (default {part:g})")


def _scope_flags(p) -> None:
    p.add_argument("--site", action="append", dest="sites", metavar="SITE",
                   help="only raw/<site>/ (repeat for several sites; default: every site)")
    p.add_argument("--date", help="only raw/<site>/<date>/ (needs --site)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="b2-face-anonymize",
        description="Blur faces in raw video and images stored in Backblaze B2 with deface on CPU, "
                    "write an anonymized release with per-file JSONL reports, and share it through presigned links.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def cmd(name, help_):
        p = sub.add_parser(name, help=help_, description=help_)
        p.add_argument("--prefix", help="root prefix in the bucket (default for ingest and demo: "
                                        "deface-b2-video-anonymization/<UTC time>-<4 hex>/)")
        return p

    p = cmd("ingest", "upload raw footage to raw/<site>/<date>/ with the admin key and read it back")
    p.add_argument("dirs", nargs="+", metavar="SITE_DIR", help="a directory per site; its name is the site")
    p.add_argument("--site", help="site name when one directory is given (default: the directory name)")
    p.add_argument("--date", default=None, help="capture date YYYY-MM-DD (default: today, UTC)")
    _upload_flags(p)

    p = cmd("anonymize", "blur faces in raw/ into anonymized/<release>/ and write reports/<release>/*.jsonl")
    p.add_argument("--release", required=True, help="release name, for example 2026-12-labeling")
    _scope_flags(p)
    p.add_argument("--threshold", type=float, default=0.2, help="deface detection threshold (default 0.2)")
    p.add_argument("--mask-scale", type=float, default=1.3, help="blur area relative to the face box (default 1.3)")
    p.add_argument("--crf", type=int, default=18, help="H.264 quality of anonymized videos, lower is better (default 18)")
    _upload_flags(p)

    p = cmd("verify", "check report coverage, read-back, kept format, blurred regions and key scoping")
    p.add_argument("--release", required=True)
    _scope_flags(p)

    p = cmd("release", "sign presigned links for the release with the release key and write a delivery manifest")
    p.add_argument("--release", required=True)
    p.add_argument("--expires", type=int, default=3600, help="link lifetime in seconds (default 3600)")
    p.add_argument("--out", help="manifest path (default .local/deliveries/<release>.json)")
    p.add_argument("--show-links", action="store_true",
                   help="print full links (they embed the release key id and grant access until they expire)")
    p.add_argument("--check", action="store_true", help="fetch every link and compare SHA-256")

    p = cmd("cleanup", "delete, with the admin key, exactly the object versions that the named runs "
                       "(ingest, anonymize or demo commands on this machine) wrote under --prefix")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--run", action="append", dest="runs", metavar="RUN_ID",
                   help="run id that ingest, anonymize or demo printed (repeatable)")
    g.add_argument("--all", action="store_true",
                   help="every run recorded under --prefix on this machine, kept demos included")

    p = cmd("demo", "run ingest, anonymize, verify and release on examples/raw, then clean up")
    p.add_argument("--examples", default=os.path.join("examples", "raw"),
                   help="directory with one subdirectory per site (default examples/raw)")
    p.add_argument("--date", default=None, help="capture date for the demo files (default: today, UTC)")
    p.add_argument("--keep", action="store_true", help="keep what the demo wrote (clean up later with cleanup)")
    p.add_argument("--show-links", action="store_true", help="print full presigned links")
    # Small sizes so the demo's larger clip goes through create_multipart_upload/upload_part.
    _upload_flags(p, threshold=5, part=5)
    return ap


def run(args) -> None:
    if args.cmd == "ingest":
        layout = _root(args, fresh=True)
        items = _sites(args.dirs, args.site)
        ledger = _run(layout)
        pl.ingest(layout, items, args.date or today(),
                  args.multipart_threshold_mb, args.part_size_mb, ledger=ledger)
    elif args.cmd == "anonymize":
        layout = _root(args, False)
        pl.anonymize(layout, args.release, args.sites, args.date, args.threshold,
                     args.mask_scale, args.crf, args.multipart_threshold_mb, args.part_size_mb,
                     ledger=_run(layout))
    elif args.cmd == "verify":
        checks = pl.verify(_root(args, False), args.release, args.sites, args.date)
        emit(f"verify: all {len(checks)} checks passed")
    elif args.cmd == "release":
        out, items = pl.deliver(_root(args, False), args.release, args.expires, args.out,
                                args.show_links, args.check)
        emit(f"manifest  {_shown(out)}  {len(items)} files, links expire in {args.expires}s")
    elif args.cmd == "cleanup":
        layout = _root(args, False)
        runs = pl.Ledger.runs(layout.root) if args.all else args.runs
        if not runs:
            raise ConfigError("cleanup needs --run <run id> (printed by ingest, anonymize and demo) or --all"
                              if not args.all else f"no runs recorded under {layout.root} on this machine")
        pl.cleanup(layout, runs)
    elif args.cmd == "demo":
        demo(args)


_CURRENT: list[pl.Ledger] = []  # the run of this invocation, for the interrupt message

FLOAT_OPTIONS = ("threshold", "mask_scale", "multipart_threshold_mb", "part_size_mb")


def validate(args) -> None:
    """Every option, before any B2 call, model load or run id."""
    for name in FLOAT_OPTIONS:
        v = getattr(args, name, None)
        if v is not None and not math.isfinite(v):
            raise ConfigError(f"--{name.replace('_', '-')} must be a finite number")
    if getattr(args, "prefix", None):
        normalize_prefix(args.prefix)
    if getattr(args, "threshold", None) is not None:
        check_settings(args.threshold, args.mask_scale)
    if getattr(args, "crf", None) is not None and not 0 <= args.crf <= 51:
        raise ConfigError("--crf must be between 0 and 51")
    if getattr(args, "part_size_mb", None) is not None:
        pl._sizes(args.multipart_threshold_mb, args.part_size_mb)
    if getattr(args, "date", None):
        check_date(args.date)
    if getattr(args, "release", None):
        check_release(args.release)
    for site in (getattr(args, "sites", None) or []) + ([args.site] if getattr(args, "site", None) else []):
        check_site(site)
    if getattr(args, "date", None) and getattr(args, "sites", "unset") is None:
        raise ConfigError("--date needs --site (raw keys are raw/<site>/<date>/<file>)")
    if getattr(args, "expires", None) is not None and not 60 <= args.expires <= 7 * 24 * 3600:
        raise ConfigError("--expires must be between 60 seconds and 7 days")


def _run(layout: pl.Layout) -> pl.Ledger:
    ledger = pl.Ledger(layout.root)
    _CURRENT.append(ledger)
    emit(f"run  {ledger.run_id}  (cleanup --prefix {layout.root} --run {ledger.run_id} deletes what this command writes)")
    return ledger


def _shown(path: str) -> str:
    """A path relative to the current directory when it is inside it (no home paths in output)."""
    rel = os.path.relpath(path)
    return path if rel.startswith("..") else rel


def demo(args) -> None:
    items = _sites(sorted(os.path.join(args.examples, d) for d in os.listdir(args.examples)
                          if os.path.isdir(os.path.join(args.examples, d))), None) \
        if os.path.isdir(args.examples) else []
    if not items:
        raise ConfigError(f"{args.examples} has no site directories with video or image files; "
                          "run the demo from a clone of the repository or pass --examples")
    layout = _root(args, fresh=True)
    ledger = _run(layout)
    release = f"demo-{utc_stamp()}"
    say(f"demo: {len(items)} files under {layout.root}, release {release}")
    try:
        pl.ingest(layout, items, args.date or today(), args.multipart_threshold_mb, args.part_size_mb,
                  ledger=ledger)
        sites = sorted({site for site, _ in items})
        date = args.date or today()
        rows, _ = pl.anonymize(layout, release, sites, date, threshold_mib=args.multipart_threshold_mb,
                               part_mib=args.part_size_mb, ledger=ledger)
        pl.verify(layout, release, sites, date)
        out, _ = pl.deliver(layout, release, 3600, None, args.show_links, check=True)
        emit(f"manifest  {_shown(out)}")
        emit("\nfaces per file (detections summed over frames; max faces in one frame):")
        for r in rows:
            emit(f"  {r['raw_key'][len(layout.root):]:<48} {r['media']:<5}  detections {r['detections']:>4}"
                 f"  max faces/frame {r['max_faces_per_frame']}  {r['width']}x{r['height']}"
                 + (f" {r['fps']:g} fps {r['frames']} frames" if r["media"] == "video" else ""))
    finally:
        if args.keep:
            emit(f"kept: clean up later with: b2-face-anonymize cleanup --prefix {layout.root} --run {ledger.run_id}")
        elif ledger.entries():  # only what this demo wrote, never an earlier kept run
            pl.cleanup(layout, [ledger.run_id])
        else:
            ledger.remove()


# A refusal almost always means --prefix differs from the root the keys were created for.
DENIED_HINT = ('. Check that --prefix is the root this key was created for '
               '(see docs/setup-b2.md, "If it does not work").')


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # results and progress stay in order when piped
        sys.stdout.reconfigure(line_buffering=True)
    args = build_parser().parse_args(argv)  # --help and usage errors print only their own output
    load_env()
    _CURRENT.clear()
    try:
        validate(args)
        print("b2-face-anonymize: starting", file=sys.stderr, flush=True)  # only a command that will do work
        run(args)
    except SampleError as e:
        clear()
        hint = DENIED_HINT if isinstance(e, AccessDenied) else ""
        print(f"error ({e.kind}): {e}{hint}", file=sys.stderr)
        return e.exit_code
    except KeyboardInterrupt:
        clear()
        written = [lg for lg in _CURRENT if lg.entries()]
        if written:
            lg = written[0]
            print(f"interrupted: {len(lg.entries())} object versions were written; delete them with: "
                  f"b2-face-anonymize cleanup --prefix {lg.root} --run {lg.run_id}", file=sys.stderr)
        elif any(lg.recorded for lg in _CURRENT):
            print("interrupted: what this run wrote was already deleted; rerun the command", file=sys.stderr)
        else:
            print("interrupted: nothing was written to B2; rerun the command", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
