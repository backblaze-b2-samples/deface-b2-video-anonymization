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
[walkthrough](walkthrough.md) read it from the shell variable `B2_SAMPLE_ROOT`. This exports
the root prefix for this sample's objects; the keys below are scoped to it, so set it first, and
export it again in any new terminal:

```bash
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

- `b2 account authorize`: with no arguments, the command prompts for the key ID and the key, so
  neither ends up in your shell history. See "Which key to authorize the CLI with" below.
- `b2 bucket create <bucket> allPrivate`: `allPrivate` means every download needs a key or a
  presigned link. It prints the new bucket's ID.

```bash
b2 account authorize
b2 bucket create <bucket> allPrivate
```

Keep the bucket private. This sample never uses a public bucket or public objects: labelers
get time-limited presigned links instead.

### Which key to authorize the CLI with

Use the master application key, once, for this one-time setup only. Creating keys needs the
`writeKeys` capability, deleting them needs `deleteKeys`, and creating a bucket needs
`writeBuckets` (see
[key create](https://b2-command-line-tool.readthedocs.io/en/master/subcommands/key_create.html),
[key delete](https://b2-command-line-tool.readthedocs.io/en/master/subcommands/key_delete.html)
and [bucket create](https://b2-command-line-tool.readthedocs.io/en/master/subcommands/bucket_create.html));
the master key has all of them.

Where to find it: in the web console, under **B2 Cloud Storage**, click **Application Keys**.
The **Master Application Key** section has the **Generate New Master Application Key** button
(see [Create and Manage App Keys](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys)).
The console shows the master key only when you generate it. **Generating a new master key
invalidates the previous one**, so anything still using the old master key stops working. If
you already have the master key ID and key saved somewhere safe, use those instead of
generating a new one.

Run `b2 account authorize` (no arguments) and paste the master key ID and key when prompted.
The b2 CLI also reads `B2_APPLICATION_KEY_ID` and `B2_APPLICATION_KEY` from the environment
and then uses them instead of the master key, so run it in a terminal where those two
variables are not exported (they belong only in `.env`, see step 3).

Do not use the master key for anything else. It has every capability on every bucket, with no
prefix and no expiry (see
[Application Keys](https://www.backblaze.com/docs/cloud-storage-application-keys) and
[Application Key Capabilities](https://www.backblaze.com/docs/cloud-storage-application-key-capabilities)).
The sample itself only ever uses the four scoped keys below. When setup is done, this removes
the CLI's locally cached authorization, so the master key is no longer stored on this machine:

```bash
b2 account clear
```

## 2. Create the four application keys

**The keys work only for the root they were created for.** If you change `B2_SAMPLE_ROOT`
(or pass a different `--prefix`), B2 refuses the requests with `AccessDenied`: create four new
keys for the new root.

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

The four commands below create, in order:

- admin: used by ingest, by verify to read reports, and by cleanup (`deleteFiles` removes exact
  versions).
- raw reader: the anonymization job's only access to raw footage.
- writer: uploads the anonymized release and the reports; it cannot read or list.
- release: reads the anonymized release and signs the presigned links.

```bash
b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}" \
  deface-admin listBuckets,listFiles,readFiles,writeFiles,deleteFiles

b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}raw/" \
  deface-raw-reader listBuckets,listFiles,readFiles

b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}" \
  deface-writer listBuckets,writeFiles

b2 key create --bucket <bucket> --name-prefix "${B2_SAMPLE_ROOT}anonymized/" \
  deface-release listBuckets,listFiles,readFiles
```

Optional: add `--duration <seconds>` to any of these to make the key expire (see step 4).

To check what you created:

This lists every key with its bucket, expiry, file name prefix and capabilities (no secrets):

```bash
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

`.env` is gitignored; never commit it.

```bash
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

- `b2 key list --long`: shows each key's ID next to its name, so you can pick the four `deface-*`
  keys.
- `b2 key delete <applicationKeyId>`: revokes one key immediately; repeat for each of the four
  key IDs.

```bash
b2 key list --long
b2 key delete <applicationKeyId>
```

You can also delete them on the Application Keys page of the web console (see
[Create and Manage App Keys](https://www.backblaze.com/docs/cloud-storage-create-and-manage-app-keys)).
Then remove the values from `.env`.

Expiry: a key created with `--duration <seconds>` (or a duration in the console form) stops
working and disappears when the time is up. That limits the damage of a key you forget to
delete or that leaks, which suits keys made only to try this sample. The console accepts up
to just under 1,000 days.

## If it does not work

Error messages from the sample start with `error (<class>):`. Each row below shows what you see,
the likely cause and what to do.

| What you see | Likely cause | What to do |
|---|---|---|
| `error (denied): ... is not allowed to ...: AccessDenied (HTTP 403)` (exit code 4) | The `--prefix` you passed is not the root the keys were created for, or `B2_SAMPLE_ROOT` is not exported in this terminal, so `--prefix "$B2_SAMPLE_ROOT"` is empty or different. | Run `echo "$B2_SAMPLE_ROOT"` and compare it with the file name prefixes that `b2 key list --long` shows for the four `deface-*` keys. Export the root the keys were made for, or create four new keys for the new root (step 2). |
| `error (auth): ... key was rejected on ...: SignatureDoesNotMatch (HTTP 403)` or `... InvalidAccessKeyId (HTTP 403)` (exit code 3) | In `.env`, a key ID and its secret are swapped, mistyped, or belong to different keys. | Copy both values again into the `..._KEY_ID` and `..._KEY` variables of the role the message names. If the secret is lost, create that key again: B2 shows it only once. |
| `error (config): missing environment variables: ...` (exit code 2) | `.env` is not filled in, or the command runs from a directory without the `.env`. | Fill in `.env` (step 3) and run the command from the sample's directory, where `.env` is. |
| The b2 CLI creates, lists or deletes keys with an unexpected key, or is refused while you are authorized with the master key | `B2_APPLICATION_KEY_ID` and `B2_APPLICATION_KEY` are exported in your shell, and the b2 CLI uses them instead of the authorized master key. | Open a new terminal where those two variables are not exported, then run `b2 account authorize` again. |
| `zsh: command not found: #` or `no such file or directory` after pasting a command | An older copy of these docs had comments inside the command blocks, or a `<placeholder>` such as `<bucket>` was pasted without being replaced. | Copy the command block again from this version of the guide, and replace every `<...>` placeholder with your own value. |
