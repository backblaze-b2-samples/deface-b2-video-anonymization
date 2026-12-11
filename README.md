# Blur faces in video with deface and Backblaze B2: batch video anonymization before labeling

Automatically blur faces in captured video and images with Python before labeling or sharing a
dataset. This CLI reads restricted raw clips from
[Backblaze B2 Cloud Storage](https://www.backblaze.com/sign-up/ai-cloud-storage?utm_source=github&utm_medium=referral&utm_campaign=ai_artifacts&utm_content=b2ai-deface-video-anonymization),
runs the open-source [deface](https://github.com/ORB-HD/deface) face detector locally on CPU,
writes an anonymized release with a JSONL report row per file, and shares that release only
through presigned links. It talks to B2 through boto3 and the S3-compatible API.

Vehicle fleets and robots capture far more video than anyone can review by hand, and that
footage shows bystanders. B2 keeps the raw footage and the anonymized release in one bucket with
separate scoped keys: the anonymization job is the only reader of `raw/`, the release key can
read only `anonymized/`, and labelers get time-limited links, never a key or a public bucket.

## Quick start

You need a Backblaze B2 bucket, [uv](https://docs.astral.sh/uv/), and four application keys
scoped as described in [Keys](#keys); [docs/setup-b2.md](docs/setup-b2.md) creates the private
bucket and the keys step by step. `b2-face-anonymize` is a sample, not part of the official
B2 CLI. It reads the variables in [.env.example](.env.example) from the environment or from a
`.env` in the current directory.

Copy `.env.example` to `.env`, then fill in the bucket, region and the four keys. The `demo`
command uploads `examples/raw` to B2, blurs the faces on CPU, checks the result, signs and
fetches the links, then deletes exactly what it wrote; `--prefix` must be the root your keys
are scoped to.

```bash
uv tool install git+https://github.com/backblaze-b2-samples/deface-b2-video-anonymization
git clone https://github.com/backblaze-b2-samples/deface-b2-video-anonymization.git
cd deface-b2-video-anonymization
cp .env.example .env
b2-face-anonymize demo --prefix "$B2_SAMPLE_ROOT"
```

`B2_SAMPLE_ROOT` is the root prefix your keys are scoped to, ending in a slash; export it as in
[docs/setup-b2.md](docs/setup-b2.md). It is a shell variable for these docs only, the sample does not read it.

Try it without installing: `uvx --from git+https://github.com/backblaze-b2-samples/deface-b2-video-anonymization b2-face-anonymize -h`.
From a clone, `make install` installs the same command from your checkout (`uv tool install
--editable .`); `uv run b2-face-anonymize` runs it without installing. `make demo PREFIX="$B2_SAMPLE_ROOT"`
and `make test PREFIX="$B2_SAMPLE_ROOT"` do the same from a clone; `make test-offline` needs no
credentials.

Step by step, with the test inputs in `examples/`: [docs/walkthrough.md](docs/walkthrough.md).

The demo takes about 2 minutes on an Apple M4 Max CPU; most of it is deface on the 10-second
1080p clip (about 40 seconds). Expect roughly 0.1 seconds per 1080p frame on a recent laptop CPU.
The demo prints links with the bucket name and signature hidden; the usable links are in the
delivery manifest it writes (mode 600), and `--show-links` prints them in full.

## Expected output

From `b2-face-anonymize demo --prefix <prefix> --keep` (stdout and stderr together). `<prefix>`,
`<date>`, `<release>`, `<run id>` and `<bucket>` stand for your values. Trimmed: most progress
lines (the per-step `starting` and periodic lines), 3 of the 4 `link` lines, and the per-file
`PASS` lines of the other three files (each file gets the same read back, unchanged, resolution
and outside-faces lines, plus changed inside detected faces when it has faces; 27 PASS lines in
all, every one shown in a real run). The raw
SHA-256 values match the files in `examples/`; the anonymized ones depend on the ffmpeg and
onnxruntime builds, so yours can differ.

```text
b2-face-anonymize: starting
run  <run id>  (cleanup --prefix <prefix> --run <run id> deletes what this command writes)
demo: 4 files under <prefix>, release <release> [0s]
ingest: 4 files, 7.1 MB, into <prefix>raw/ [0s]
upload 3 of 4 <prefix>raw/depot-south/<date>/cam2-loading-bay.mp4 (multipart, 2 parts): 5.3 MB/5.3 MB (100%) [3s] done
raw  <prefix>raw/depot-north/<date>/badge-check-0001.jpg  228371 bytes  sha256 ac26ddab101fc6fb6016f19d9e6f6c2f240b2a6cb773c9417a29a749c2671add  upload put_object
raw  <prefix>raw/depot-north/<date>/cam1-entrance.mp4  1359098 bytes  sha256 4578bc42e5257a9bf5ebb5ae977b60f7a5ed8cbf5f662c61d6c6a98f81e235e8  upload put_object
raw  <prefix>raw/depot-south/<date>/cam2-loading-bay.mp4  5290456 bytes  sha256 53a542ad6353c51c00fd0457f4b63339f899f4e8d41843882625df6ce577d685  upload multipart 2 parts
raw  <prefix>raw/depot-south/<date>/empty-bay-0002.jpg  217821 bytes  sha256 261fa36b99a30cf583cdb696c54b94872d953c0e96f2a3f1b7c24937d2dec339  upload put_object
anonymize: loading the CenterFace model (deface 1.5.0) on onnxruntime [11s]
anonymize: 4 files, detector CenterFace on CPUExecutionProvider, threshold 0.2 [12s]
anonymize: file 3 of 4: depot-south/<date>/cam2-loading-bay.mp4 [24s]
deface 3 of 4 cam2-loading-bay.mp4: 300/300 frames (100%) [41s] done
upload 3 of 4 cam2-loading-bay.mp4 (multipart, 2 parts): 7.6 MB/7.6 MB (100%) [6s] done
anonymized  <prefix>anonymized/<release>/depot-north/<date>/badge-check-0001.jpg  detections 3  max faces/frame 3  frames 1  276537 bytes  sha256 b8d3d66d...5f983  upload put_object
anonymized  <prefix>anonymized/<release>/depot-north/<date>/cam1-entrance.mp4  detections 250  max faces/frame 2  frames 125  1905071 bytes  sha256 bc12cdf9...34b4b  upload put_object
anonymized  <prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4  detections 600  max faces/frame 2  frames 300  7612319 bytes  sha256 a7301229...f5435  upload multipart 2 parts
anonymized  <prefix>anonymized/<release>/depot-south/<date>/empty-bay-0002.jpg  detections 0  max faces/frame 0  frames 1  308899 bytes  sha256 56b1d0af...44f68  upload put_object
report  <prefix>reports/<release>/<UTC time>.jsonl  4 rows  4381 bytes  sha256 dadd6153...e6f29
PASS  reports exist: 1 report file(s), 4 rows
PASS  every raw file has an ok report row: 4 raw files
PASS  every raw file has an anonymized counterpart: 4 objects in the release
PASS  every anonymized file has a report row and a raw original
PASS  <prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4 read back: 7612319 bytes, sha256 a7301229...f5435
PASS  <prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4 keeps resolution, frame rate and frame count: 1920x1080 at 30 fps, 300 frames (raw 1920x1080 at 30 fps, 300 frames)
PASS  <prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4 changed inside detected faces: min mean change 31.0 over 5 sampled frames (needs >= 8.0)
PASS  <prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4 unchanged outside faces: max mean change 0.95 (allowed <= 3.0)
PASS  release key cannot read raw/: denied (AccessDenied (HTTP 403))
PASS  release key cannot list raw/: denied (AccessDenied (HTTP 403))
PASS  writer key cannot read what it wrote: denied (AccessDenied (HTTP 403))
PASS  raw-reader key cannot read the release: denied (AccessDenied (HTTP 403))
link  <prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4  7612319 bytes  sha256 a7301229...f5435  https://s3.<region>.backblazeb2.com/<bucket>/<prefix>anonymized/<release>/depot-south/<date>/cam2-loading-bay.mp4?<signature>  fetched, sha256 matches
fetch presigned links: 4/4 links (100%) [6s] done
manifest  .local/deliveries/<release>.json

faces per file (detections summed over frames; max faces in one frame):
  raw/depot-north/<date>/badge-check-0001.jpg  image  detections    3  max faces/frame 3  1280x720
  raw/depot-north/<date>/cam1-entrance.mp4     video  detections  250  max faces/frame 2  1280x720 25 fps 125 frames
  raw/depot-south/<date>/cam2-loading-bay.mp4  video  detections  600  max faces/frame 2  1920x1080 30 fps 300 frames
  raw/depot-south/<date>/empty-bay-0002.jpg    image  detections    0  max faces/frame 0  1280x720
kept: clean up later with: b2-face-anonymize cleanup --prefix <prefix> --run <run id>
```

Without `--keep`, the demo ends with
`cleanup: deleted 9 object versions recorded by run <run id>`: only what this demo wrote, never
the objects of an earlier kept demo under the same prefix.
The full links are in the manifest `.local/deliveries/<release>.json` (mode 600); open one to
watch a blurred clip.

## Commands

| Command | What it does |
|---|---|
| `b2-face-anonymize ingest SITE_DIR... [--date D]` | Uploads raw footage to `raw/<site>/<date>/` with the admin key (one directory per site), reads each file back and checks SHA-256; never overwrites raw footage. |
| `b2-face-anonymize anonymize --release R [--site S]... [--date D]` | Reads `raw/` with the raw-reader key, blurs faces with deface on CPU, writes `anonymized/R/...` and `reports/R/<UTC time>.jsonl` with the writer key. |
| `b2-face-anonymize verify --release R [--site S]... [--date D]` | Checks report and counterpart coverage, read-back by size and SHA-256, kept resolution and frame rate, pixel change inside and outside faces, and that each key is refused outside its prefix. |
| `b2-face-anonymize release --release R [--expires S] [--out PATH] [--show-links] [--check]` | Signs a GET link per release file with the release key and writes the delivery manifest (default `.local/deliveries/R.json`, mode 600); `--show-links` prints the full links, `--check` fetches every link and compares SHA-256. |
| `b2-face-anonymize cleanup --run ID... \| --all` | Deletes, with the admin key, exactly the object versions recorded on this machine by the named runs (`--run`, repeatable) or by every run under `--prefix` (`--all`, kept demos included). It never deletes anything it did not record. |
| `b2-face-anonymize demo [--keep] [--date D]` | Runs ingest, anonymize, verify and release on `examples/raw`, then deletes only what this demo wrote, unless `--keep`. Also on failure, it deletes only its own writes. |

Each command that writes (`ingest`, `anonymize`, `demo`) prints a run id first; the exact object
versions it writes are recorded under that id in `.local/ledger/` on this machine, which is what
`cleanup` reads. Every command takes `--prefix <root>/`. `ingest` and `demo` default to a fresh
`deface-b2-video-anonymization/<UTC time>-<4 hex>/` and print it; the other commands require it.
`anonymize` also takes `--threshold` (deface detection threshold, default 0.2), `--mask-scale`
(blur area relative to the face box, default 1.3) and `--crf` (H.264 quality, default 18).
`ingest`, `anonymize` and `demo` take `--multipart-threshold-mb` and `--part-size-mb` (MiB;
the demo uses 5 and 5 so its 1080p clip goes through a multipart upload). Exit codes: 2
configuration, 3 rejected key, 4 access denied, 5 storage or network, 6 unreadable media,
7 a verification failed.

## Keys

Create four application keys in the B2 web console (or with the B2 CLI), all for the same bucket.
`<root>` is the prefix you pass with `--prefix`. [docs/setup-b2.md](docs/setup-b2.md) walks through
the bucket, the exact CLI commands for these keys, what the web console can and cannot set, and
filling in `.env`. The keys work only for the `<root>` they were created for. If a command
fails, see [If it does not work](docs/setup-b2.md#if-it-does-not-work).

| Variables | Capabilities | File name prefix | Used for |
|---|---|---|---|
| `B2_APPLICATION_KEY_ID`, `B2_APPLICATION_KEY` | listBuckets, listFiles, readFiles, writeFiles, deleteFiles | `<root>` or none | ingest, reading reports in verify, cleanup |
| `B2_RAW_READER_KEY_ID`, `B2_RAW_READER_KEY` | listBuckets, listFiles, readFiles | `<root>raw/` | the anonymization job's only access to raw footage |
| `B2_WRITER_KEY_ID`, `B2_WRITER_KEY` | listBuckets, writeFiles | `<root>` | writing `anonymized/` and `reports/`; it cannot read or list anything |
| `B2_RELEASE_KEY_ID`, `B2_RELEASE_KEY` | listBuckets, listFiles, readFiles | `<root>anonymized/` | reading the release and signing presigned links |

A B2 application key takes one file name prefix, so a single key cannot be limited to both
`anonymized/` and `reports/`. The writer key therefore covers all of `<root>` but has write
access only: it could overwrite raw footage by name, but it can never read raw footage. Keep
versioning on (the B2 default) so an overwrite never destroys the earlier version, or use
object lock if raw footage must be immutable. Presigned links embed the id of the key that signed them, which is why the
release key, the narrowest reader, signs them.

## Faces found in the example footage

The example footage shows StyleGAN-generated people who do not exist (public-domain portraits
from Wikimedia Commons, rendered into clips for this sample; sources and licenses per file in
[ASSETS.md](ASSETS.md)). Face counts from the demo run above, with deface 1.5.0 at threshold 0.2
on `CPUExecutionProvider`:

| File | Media | Detections | Max faces in one frame | Frames with faces |
|---|---|---|---|---|
| `examples/raw/depot-north/badge-check-0001.jpg` | image 1280x720 | 3 | 3 | 1 of 1 |
| `examples/raw/depot-north/cam1-entrance.mp4` | video 1280x720, 25 fps | 250 | 2 | 125 of 125 |
| `examples/raw/depot-south/cam2-loading-bay.mp4` | video 1920x1080, 30 fps | 600 | 2 | 300 of 300 |
| `examples/raw/depot-south/empty-bay-0002.jpg` | image 1280x720 | 0 | 0 | 0 of 1 |

The demo uses synthetic portraits of people who do not exist, composited onto a generated
background, because licensing and consent prevent this sample from publishing footage of real
people. That is why the demo looks artificial. For results on real-world photos, see the
before/after examples in the [deface project README](https://github.com/ORB-HD/deface#readme),
which show a real street photo with default, box, mosaic and threshold variants. Detection stays
best effort.

## Human spot-check

Checked by a maintainer on 2026-12-11, on the anonymized demo release made from `examples/` (the four
files in the table above): every synthetic face in `badge-check-0001.jpg`, `cam1-entrance.mp4` and
`cam2-loading-bay.mp4` was blurred in the frames reviewed, the rest of each frame was unchanged, and
`empty-bay-0002.jpg` had no blur. The walkthrough and [docs/setup-b2.md](docs/setup-b2.md) were
followed end to end against B2.

To check your own footage, run `b2-face-anonymize demo --prefix "$B2_SAMPLE_ROOT" --keep` or your own
release, open the links in the manifest, step through each clip, and remove the kept objects
afterwards with the `cleanup --prefix "$B2_SAMPLE_ROOT" --run <run id>` command the demo prints.

## How it works

1. `ingest` uploads each file with `put_object`, or `create_multipart_upload`, `upload_part` and
   `complete_multipart_upload` above the threshold, storing its SHA-256 in object metadata, then
   reads it back with `head_object` and `get_object`.
2. `anonymize` lists `raw/` with `list_objects_v2` (raw-reader key), downloads each file with
   `get_object`, and runs deface's CenterFace model through onnxruntime pinned to
   `CPUExecutionProvider`. Each detected face is blurred with deface's ellipse blur, enlarged by
   the mask scale. Videos are decoded and re-encoded through the imageio-ffmpeg binary (H.264,
   same resolution, frame rate and frame count); images keep their size and format.
3. The writer key uploads the anonymized file to `anonymized/<release>/<site>/<date>/` (multipart
   for large clips) and one JSONL report per run to `reports/<release>/`, with a row per raw
   file: raw and anonymized keys, detections, frames with faces, max faces per frame, detector
   `CenterFace`, deface version, execution provider, threshold, mask scale, sizes, SHA-256
   values and the blurred boxes of up to 5 sample frames.
4. `verify` reads everything back with the narrowest key that can, and tries reads each key
   must be refused.
5. `release` lists the release with the release key, signs a `get_object` link per file with
   `generate_presigned_url`, and writes the delivery manifest locally. Links are printed with
   the bucket name and signature hidden unless you pass `--show-links`.

## When to use it

- Your vehicles or robots capture video or photos that show bystanders, and you need faces
  blurred before labelers, vendors or partners see them.
- You want raw footage retained, but readable only by the anonymization job.
- You want a per-file record of what was detected and with which detector settings.
- You want to run anonymization on your own CPUs instead of sending footage to a hosted API.

## When not to use it

- You need other identifiers removed (license plates, name tags, screens, voices): deface only
  detects faces.
- You need real-time or on-device anonymization, or a review UI.
- You need a guarantee that every face is removed: detection is best effort (see Limits).
- Surveillance or CCTV monitoring of people: out of scope for this sample.

## Limits

- **Detection is best effort.** CenterFace misses some faces (small, turned away, occluded,
  motion-blurred, unusual lighting) and can blur things that are not faces. Lower `--threshold`
  to find more faces at the cost of more false blurs, and keep a human spot-check in your
  process. The sample makes no privacy-regulation compliance claim.
- Audio is not carried over to the anonymized videos, and image metadata (EXIF, GPS) is dropped.
- Videos need even width and height (H.264 yuv420p). Frame rates are kept to two decimals
  (29.97 stays 29.97).
- Supported inputs: `.mp4`, `.mov`, `.mkv`, `.avi`, `.jpg`, `.jpeg`, `.png`. Files are processed
  one at a time on one machine.
- `cleanup` deletes only what was recorded in `.local/ledger/` on the machine that wrote it.
- On a prefix shared with other footage, scope `anonymize` and `verify` with `--site` (and
  `--date`): without them they cover every file under `raw/`.
- The ffmpeg binary in the imageio-ffmpeg wheel is a GPL build (see
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

## FAQ

**Does it use a GPU?** No. onnxruntime is pinned to `CPUExecutionProvider`, and every report row
records the provider that ran.

**Can I rerun `anonymize` for the same release?** Yes. It writes new versions of the anonymized
files and a new report file; `verify` uses the latest row per raw file. Use a new release name
for a new delivery.

**Why can the writer key not read back what it wrote?** So a leaked writer key exposes nothing.
`verify` reads the release with the release key instead.

**How long do links last?** One hour by default; `release --expires` takes 60 seconds to 7 days.

## License

MIT, see [LICENSE](LICENSE). Third-party components: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
