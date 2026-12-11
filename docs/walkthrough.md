# Walkthrough

Anonymize the example footage in `examples/raw/` step by step: upload it as restricted raw
footage, blur the faces on CPU, check the release, and share it through presigned links. Every
command reads the `B2_*` variables from the environment or from `.env` in the current directory.

`<prefix>` below is the root prefix your keys are scoped to (for example `fleet-video/`), `<date>` is today's date (UTC) and
`<bucket>` is your bucket. The example clips show StyleGAN-generated people who do not exist
(see [ASSETS.md](../ASSETS.md)).

## 1. Set up

`make install` puts `b2-face-anonymize` on your PATH (it runs `uv tool install --editable .`).
Then copy `.env.example` to `.env` and fill in the bucket, region and the four keys.

```bash
git clone https://github.com/backblaze-b2-samples/deface-b2-video-anonymization.git
cd deface-b2-video-anonymization
make setup
make install
cp .env.example .env
```

The four keys are described in `.env.example` and in the README section "Keys". Each one is
scoped to a prefix under the root you will use, so create them for that root before step 2,
or pass a `--prefix` your keys already cover.
New to B2? [setup-b2.md](setup-b2.md) creates the private bucket and the four keys, step by step.
The commands below pass `--prefix "$B2_SAMPLE_ROOT"`, so export `B2_SAMPLE_ROOT` as in [setup-b2.md](setup-b2.md) in every terminal you use.
The keys work only for the root they were created for: if you change `B2_SAMPLE_ROOT`, create new keys for it.
If a command fails, see [If it does not work](setup-b2.md#if-it-does-not-work).

Expected: `make setup` ends with `Installed ... packages`; `b2-face-anonymize --help` lists the
subcommands `ingest`, `anonymize`, `verify`, `release`, `cleanup` and `demo`.

## 2. Upload the raw footage

This writes to B2 with the admin key: `raw/<site>/<date>/<file>`, one site per directory.
Files over 5 MiB go through a multipart upload; every file is read back and its SHA-256 checked.

```bash
b2-face-anonymize ingest examples/raw/depot-north examples/raw/depot-south \
  --prefix "$B2_SAMPLE_ROOT" --multipart-threshold-mb 5 --part-size-mb 5
```

stdout shows a `run  <run id>  (...)` line before the uploads: keep the id, step 6 uses it.
If you leave out `--prefix`, `ingest` picks a fresh
`deface-b2-video-anonymization/<UTC time>-<4 hex>/`, prints it on a `prefix` line before the
`run` line, and you pass that value to every later command (your keys must cover it).

Expected: four `raw` lines on stdout, one per file, for example

```text
raw  <prefix>raw/depot-south/<date>/cam2-loading-bay.mp4  5290456 bytes  sha256 53a542ad...d685  upload multipart 2 parts
```

## 3. Blur the faces

This reads `raw/` with the raw-reader key, runs deface on the CPU, and writes
`anonymized/<release>/` and `reports/<release>/<UTC time>.jsonl` with the write-only writer key.

```bash
b2-face-anonymize anonymize --prefix "$B2_SAMPLE_ROOT" --release first-release \
  --multipart-threshold-mb 5 --part-size-mb 5
```

On a prefix that already holds other footage, add `--site depot-north --site depot-south
--date <date>` here and in step 4, so only these files are processed and checked.

Expected: a `run  <run id>` line first; stderr shows `detector CenterFace on CPUExecutionProvider` and frame progress per
clip; stdout shows one `anonymized` line per file and a `report` line with 4 rows. Detections:
`badge-check-0001.jpg` 3, `empty-bay-0002.jpg` 0, and both clips 2 faces per frame (250
detections over 125 frames for `cam1-entrance.mp4`, 600 over 300 frames for
`cam2-loading-bay.mp4`).

## 4. Check the release

This reads reports with the admin key, `raw/` with the raw-reader key and the release with the
release key, then tries reads each key must be refused.

```bash
b2-face-anonymize verify --prefix "$B2_SAMPLE_ROOT" --release first-release
```

Expected: every line starts with `PASS`, including `release key cannot read raw/` and
`release key cannot list raw/`, and the last line is `verify: all <n> checks passed`.

## 5. Share the release

This signs a GET link per anonymized file with the release key, writes the manifest
`.local/deliveries/first-release.json` (mode 600) and fetches each link to compare SHA-256.

```bash
b2-face-anonymize release --prefix "$B2_SAMPLE_ROOT" --release first-release --check
```

Expected: four `link` lines ending in `fetched, sha256 matches`, with the bucket shown as `<bucket>` and the query as
`<signature>`. The full links are in the manifest; open one in a browser to watch a blurred
clip. `--show-links` prints them on stdout instead (they embed the release key id).

## 6. Clean up

This deletes, with the admin key, exactly the object versions that steps 2 and 3 recorded on
this machine under their run ids; nothing else under `<prefix>` is touched.

```bash
b2-face-anonymize cleanup --prefix "$B2_SAMPLE_ROOT" --run <run id of step 2> --run <run id of step 3>
```

Expected: `cleanup: deleted 9 object versions recorded by run <run id of step 2>, <run id of
step 3>` (4 raw files, 4 anonymized files, 1 report).
