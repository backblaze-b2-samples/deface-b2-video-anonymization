# Set up Backblaze B2 for this sample

This guide takes you from a Backblaze account to a filled `.env`: one private bucket and the
four scoped application keys described in the README section [Keys](../README.md#keys).

Why four keys: the anonymization job is the only reader of raw footage, the writer can upload
but never read, and the release key can read only the anonymized release. A leaked key then
exposes as little as possible. The sample's `verify` command checks that each key is refused
outside its prefix.

You need a Backblaze account with B2 Cloud Storage enabled. Below, `<bucket>` is your bucket
name and `<root>` is the root prefix you will pass to the sample with `--prefix`, ending in a
slash (for example `fleet-video/`).

Set the root once, before you create the keys. The commands in this guide and in the
[walkthrough](walkthrough.md) read it from the shell variable `B2_SAMPLE_ROOT`:

```bash
# Root prefix for this sample's objects. The keys below are scoped to it, so set it first;
# export it again in any new terminal.
export B2_SAMPLE_ROOT=deface-b2-video-anonymization/my-first-run/
```

`B2_SAMPLE_ROOT` only exists in your shell for these docs: the sample never reads it, and it
does not go in the env file.

## 1. Create a private bucket

**Web console.** Follow Backblaze's
[Create and Manage Buckets](https://www.backblaze.com/docs/cloud-storage-create-and-manage-buckets)
guide: Buckets, then Create a Bucket. Choose a name (at least six characters, unique across
all of B2) and set the privacy to **Private**. After the bucket is created, copy its
**Endpoint** value, for example `s3.us-west-004.backblazeb2.com`: the part between `s3.` and
`.backblazeb2.com` (`us-west-004`) is your `B2_REGION`.

**CLI.** Install the official B2 command-line tool as described in
[Install the Backblaze B2 Command-Line Tool](https://www.backblaze.com/docs/cloud-storage-command-line-tools)
(for example `pip3 install --upgrade b2` or `brew install b2-tools`). The full command
reference is the [B2 Command Line Tool documentation](https://b2-command-line-tool.readthedocs.io/en/master/).
Backblaze also has a short tutorial,
[Create a Bucket with the B2 Command-Line Tool](https://www.backblaze.com/docs/cloud-storage-create-a-bucket-with-the-cli).

```bash
# With no arguments, the command prompts for the key ID and the key, so neither ends up in
# your shell history. See "Which key to authorize the CLI with" below.
b2 account authorize

# allPrivate: every download needs a key or a presigned link. Prints the new bucket's ID.
b2 bucket create <bucket> allPrivate
```

Keep the bucket private. This sample never uses a public bucket or public objects: labelers
get time-limited presigned links instead.

### Which key to authorize the CLI with

Creating keys needs the `writeKeys` capability, deleting them needs `deleteKeys`, and
creating a bucket needs `writeBuckets` (see
[key create](https://b2-command-line-tool.readthedocs.io/en/master/subcommands/key_create.html),
[key delete](https://b2-command-line-tool.readthedocs.io/en/master/subcommands/key_delete.html)
and [bucket create](https://b2-command-line-tool.readthedocs.io/en/master/subcommands/bucket_create.html)).
Authorize the CLI with a key that has those capabilities, or with the master application key
only for this one-time setup.

Do not use the master key, or any key with `writeKeys`, for routine work. The master key has
every capability on every bucket, with no prefix and no expiry, and a key with `writeKeys` can
create unrestricted keys, so it is just as powerful (see
[Application Keys](https://www.backblaze.com/docs/cloud-storage-application-keys) and
[Application Key Capabilities](https://www.backblaze.com/docs/cloud-storage-application-key-capabilities)).
The sample itself only ever uses the four scoped keys below. When setup is done, remove the
CLI's cached authorization:

```bash
# Removes the CLI's locally cached account authorization.
b2 account clear
```

## 2. Create the four application keys

All four keys are for the same bucket. Each one is limited to a file name prefix under
`<root>`.

| Key | Capabilities | File name prefix | `.env` variables |
|---|---|---|---|
| admin | listBuckets, listFiles, readFiles, writeFiles, deleteFiles | `<root>` | `B2_APPLICATION_KEY_ID`, `B2_APPLICATION_KEY` |
| raw reader | listBuckets, listFiles, readFiles | `<root>raw/` | `B2_RAW_READER_KEY_ID`, `B2_RAW_READER_KEY` |
| writer | listBuckets, writeFiles | `<root>` | `B2_WRITER_KEY_ID`, `B2_WRITER_KEY` |
| release | listBuckets, listFiles, readFiles | `<root>anonymized/` | `B2_RELEASE_KEY_ID`, `B2_RELEASE_KEY` |

The README allows the admin key to have no prefix; scoping it to `<root>` is safer. The admin
key needs `deleteFiles` because `cleanup` deletes exact object versions, and the writer key
covers all of `<root>` because a key takes only one prefix (see [Keys](../README.md#keys)).

### With the CLI (exact capabilities)

The CLI sets the exact capability list, so this is the way to get the four keys exactly as in
the table. Each command prints the new key ID followed by the secret key. **The secret is
printed only once**: copy both values into `.env` right away (step 3).

```bash
# admin: ingest, reading reports in verify, and cleanup (deleteFiles removes exact versions).
b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}" \
  deface-admin listBuckets,listFiles,readFiles,writeFiles,deleteFiles

# raw reader: the anonymization job's only access to raw footage.
b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}raw/" \
  deface-raw-reader listBuckets,listFiles,readFiles

# writer: uploads the anonymized release and the reports; it cannot read or list.
b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}" \
  deface-writer listBuckets,writeFiles

# release: reads the anonymized release and signs the presigned links.
b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}anonymized/" \
  deface-release listBuckets,listFiles,readFiles
```

Optional: add `--duration <seconds>` to any of these to make the key expire (see step 4).

To check what you created:

```bash
# Lists every key with its bucket, expiry, file name prefix and capabilities (no secrets).
b2 key list --long
```

### With the web console

Backblaze's [Create and Manage App Keys](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys)
guide covers the form: Application Keys, then Add a New Application Key. For each key:

| Field | admin | raw reader | writer | release |
|---|---|---|---|---|
| Key name | `deface-admin` | `deface-raw-reader` | `deface-writer` | `deface-release` |
| Allow access to Bucket(s) | `<bucket>` | `<bucket>` | `<bucket>` | `<bucket>` |
| Allow List All Bucket Names | off | off | off | off |
| Type of Access | Read and Write | Read Only | Write Only | Read Only |
| File name prefix | `<root>` | `<root>raw/` | `<root>` | `<root>anonymized/` |
| Duration (seconds) | optional | optional | optional | optional |

Click Create New Key and copy the key ID and the secret: the console shows the secret only
once.

**Limit of the console.** The console offers three preset access types (Read and Write, Read
Only, Write Only), not a capability list. Backblaze's docs name the three presets but do not
say which capabilities each one grants:
[Create and Manage App Keys](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys)
lists them as options, and [Application Keys](https://www.backblaze.com/docs/cloud-storage-application-keys)
and [Application Key Capabilities](https://www.backblaze.com/docs/cloud-storage-application-key-capabilities)
document capabilities without mapping the presets to them. So this guide cannot promise that
a console key matches the table:

- **admin:** not confirmed. Nothing in the docs says Read and Write includes `deleteFiles`,
  which `cleanup` needs. Create it with the CLI.
- **raw reader, release:** Read Only with the prefix gives read access to that prefix only,
  but whether it adds capabilities beyond `listBuckets, listFiles, readFiles` is not documented.
  For the exact list, use the CLI.
- **writer:** Write Only with the prefix is the intent, but its exact capabilities are not
  documented. For the exact list (`listBuckets, writeFiles`), use the CLI.

If you create keys in the console anyway, run `b2 key list --long` afterwards to see the
capabilities each key actually got, and recreate with the CLI any key that does not match.
`b2-face-anonymize verify` also checks that the release, writer and raw-reader keys are
refused where they must be.

## 3. Fill in `.env`

```bash
# .env is gitignored; never commit it.
cp .env.example .env
```

Open `.env` in an editor (not with `echo`, which would leave the secrets in your shell
history) and set:

- `B2_BUCKET_NAME`: your bucket name.
- `B2_REGION`: the region from the bucket's Endpoint, for example `us-west-004`.
- For each key, the `..._KEY_ID` and `..._KEY` variables in the table in step 2: the key ID
  and the secret that `b2 key create` (or the console) printed.

Leave `B2_PUBLIC_URL_BASE` commented out: this sample never uses public URLs. Then use the
same root you scoped the keys to as `--prefix`, for example
`b2-face-anonymize demo --prefix "$B2_SAMPLE_ROOT"`.

## 4. Remove the keys afterwards

Run `b2-face-anonymize cleanup` first: it needs the admin key. Deleting a key does not delete
any data. Then delete the four keys:

```bash
# Shows each key's ID next to its name, so you can pick the four deface-* keys.
b2 key list --long

# Revokes one key immediately; repeat for each of the four key IDs.
b2 key delete <applicationKeyId>
```

You can also delete them on the Application Keys page of the web console (see
[Create and Manage App Keys](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys)).
Then remove the values from `.env`.

Expiry: a key created with `--duration <seconds>` (or a duration in the console form) stops
working and disappears when the time is up. That limits the damage of a key you forget to
delete or that leaks, which suits keys made only to try this sample. The console accepts up
to just under 1,000 days.
