# AGENTS.md

Canonical instructions for AI coding agents and people working on
`deface-b2-video-anonymization`. `CLAUDE.md` only points here.

## What this is

A Python CLI, `b2-face-anonymize`, that reads raw video and images from Backblaze B2, blurs faces
with deface (CenterFace on the onnxruntime CPU execution provider), writes an anonymized release
and a JSONL report row per file back to B2, and shares the release only through presigned links.

- Entrypoints: `src/b2_face_anonymize/cli.py` (`main`, subcommands `ingest`, `anonymize`,
  `verify`, `release`, `cleanup`, `demo`); `src/b2_face_anonymize/pipeline.py` holds one function
  per subcommand.
- Extension points: a new media type in `anonymize.py` (`VIDEO_EXT`, `IMAGE_EXT`,
  `Detector.video` / `Detector.image`); a new report field in `pipeline.anonymize` (`row`); a new
  verification in `pipeline.verify` (`check(...)`); a new key role in `config.ROLES`.

## Commands

| Purpose | Command | Needs B2 credentials |
|---|---|---|
| Setup | `make setup` | No |
| Install the command globally (editable) | `make install` | No |
| Tests | `make test` (offline tests plus the B2 end-to-end test, skipped without the role keys) | Yes, for the B2 test |
| Offline tests (CI) | `make test-offline` | No |
| Demo against real B2 | `make demo` | Yes |
| Cleanup after `make demo KEEP=1` | `make cleanup PREFIX=<prefix> RUN=<run id>` (without RUN: every run recorded under PREFIX) | Yes |

## B2 integration

- boto3 over the S3-compatible API. Every client is built in `storage.make_client` with
  `Config(user_agent_extra="b2ai-deface-video-anonymization")`; the endpoint is derived from
  `B2_REGION` (`https://s3.<region>.backblazeb2.com`). `tests/test_storage.py` fails if the user
  agent is missing from a request.
- Four keys, four clients (`config.ROLES`, `storage.Store.for_role`):
  - admin: `B2_APPLICATION_KEY_ID` / `B2_APPLICATION_KEY` (ingest, read reports, cleanup);
  - raw-reader: `B2_RAW_READER_KEY_ID` / `B2_RAW_READER_KEY`, prefix `<root>raw/`;
  - writer: `B2_WRITER_KEY_ID` / `B2_WRITER_KEY`, write-only, prefix `<root>`;
  - release: `B2_RELEASE_KEY_ID` / `B2_RELEASE_KEY`, prefix `<root>anonymized/`, signs links.
- Bucket and region: `B2_BUCKET_NAME`, `B2_REGION`. `B2_PUBLIC_URL_BASE` is declared (commented)
  and unused: nothing is public.
- Every key goes under the root prefix given with `--prefix` (`ingest` and `demo` default to a
  fresh `deface-b2-video-anonymization/<UTC time>-<4 hex>/`). Layout: `raw/<site>/<date>/`,
  `anonymized/<release>/<site>/<date>/`, `reports/<release>/<UTC time>.jsonl`.
- Operations: get_object, put_object, create_multipart_upload, upload_part,
  complete_multipart_upload (abort on failure), head_object, list_objects_v2,
  generate_presigned_url, delete_object (cleanup only: exact versions from the per-run local
  ledger `.local/ledger/<root>/<run id>.jsonl`; `demo` deletes only its own run). No bucket, lifecycle, CORS or key changes.

## Conventions

- Credentials, bucket names, account and bucket ids, tokens and signed URLs never reach output,
  logs or commits. Presigned links print with the bucket name replaced by `<bucket>` and the query by
  `<signature>` unless
  `--show-links` is given; the delivery manifest is written with mode 600 under `.local/`.
  `.env` and `.local/` stay gitignored.
- Results go to stdout; progress goes to stderr, animated only on a terminal. Steps over 10
  seconds (downloads, uploads, frame loops) announce themselves and show n of N or bytes.
- Every option is validated (finite numbers, ranges, names) before any B2 call, model load or
  run id (`cli.validate`, `anonymize.check_settings`); report JSON is written strictly (no NaN).
- Errors are `config.SampleError` subclasses with distinct exit codes: config 2, auth 3,
  denied 4, storage 5, media 6, verify 7. Messages name the role, operation and object key, never
  a secret.
- Raw footage is never overwritten (`ingest` refuses an existing key). Object names from the
  bucket are validated against the layout before they become local paths
  (`Layout.rel_from_raw`, negative test in `tests/test_pipeline.py`).
- deface runs with its defaults (threshold 0.2, mask scale 1.3, ellipse blur). Detection is best
  effort; never describe the output as compliant or complete.
- Example media must show no real person; every media file has a row in `ASSETS.md`.
