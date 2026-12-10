"""Backblaze B2 through boto3 and the S3-compatible API: one client per role key."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from typing import Callable, Iterator

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, EndpointConnectionError

from .config import (
    USER_AGENT_EXTRA,
    AccessDenied,
    AuthError,
    ConfigError,
    StorageError,
    endpoint_url,
    region,
    require,
    role_credentials,
)

MB = 1000 * 1000
MIN_PART = 5 * 1024 * 1024  # smallest part size S3 and B2 accept (except the last part)
CHUNK = 1024 * 1024

AUTH_CODES = {"InvalidAccessKeyId", "SignatureDoesNotMatch", "InvalidToken", "ExpiredToken",
              "Unauthorized", "InvalidSecurity"}
DENIED_CODES = {"AccessDenied", "Forbidden", "AllAccessDisabled"}


def make_client(key_id: str, key: str, region_name: str):
    """An S3 client for B2 that identifies this sample in its user agent."""
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url(region_name),
        region_name=region_name,
        aws_access_key_id=key_id,
        aws_secret_access_key=key,
        config=Config(
            user_agent_extra=USER_AGENT_EXTRA,
            signature_version="s3v4",
            retries={"max_attempts": 5, "mode": "standard"},
            connect_timeout=10,
            read_timeout=120,
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def status_of(err: ClientError) -> int:
    return int(err.response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0)


def translate(err: Exception, role: str, op: str, key: str = "") -> Exception:
    """Map a boto3 failure to a secret-safe SampleError naming role, operation and object key."""
    where = f"{op} {key}".strip()
    if isinstance(err, ClientError):
        code = err.response.get("Error", {}).get("Code", "")
        status = status_of(err)
        detail = f"{code or 'HTTP ' + str(status)} (HTTP {status})"
        if code in AUTH_CODES or status == 401:
            return AuthError(f"{role} key was rejected on {where}: {detail}. Check that key id and key match.")
        if code in DENIED_CODES or status == 403:
            return AccessDenied(f"{role} key is not allowed to {where}: {detail}")
        if code == "NoSuchBucket":
            return ConfigError(f"bucket in B2_BUCKET_NAME was not found by the {role} key ({op})")
        return StorageError(f"{where} failed for the {role} key: {detail}")
    if isinstance(err, EndpointConnectionError):
        return StorageError(f"cannot reach the B2 endpoint for B2_REGION ({op}); check the region and network")
    if isinstance(err, BotoCoreError):
        return StorageError(f"{where} failed for the {role} key: {type(err).__name__}")
    return err


@dataclass
class Upload:
    key: str
    size: int
    sha256: str
    version_id: str | None
    parts: int  # 0 = single put_object


class Store:
    """One role key, one client, one bucket."""

    def __init__(self, role: str, client, bucket: str):
        self.role, self.client, self.bucket = role, client, bucket

    @classmethod
    def for_role(cls, role: str) -> "Store":
        key_id, key = role_credentials(role)
        bucket = require("B2_BUCKET_NAME")["B2_BUCKET_NAME"]
        return cls(role, make_client(key_id, key, region()), bucket)

    def _call(self, op: str, key: str, fn: Callable, **kw):
        try:
            return fn(Bucket=self.bucket, **kw)
        except (ClientError, BotoCoreError) as e:
            raise translate(e, self.role, op, key) from None

    def put_bytes(self, key: str, data: bytes, content_type: str, sha256: str) -> Upload:
        r = self._call("put_object", key, self.client.put_object, Key=key, Body=data,
                       ContentType=content_type, Metadata={"sha256": sha256})
        return Upload(key, len(data), sha256, r.get("VersionId"), 0)

    def upload_file(self, key: str, path: str, content_type: str, sha256: str,
                    multipart_threshold: int, part_size: int,
                    on_bytes: Callable[[int], None] | None = None) -> Upload:
        """put_object up to the threshold, multipart above it. SHA-256 goes into object metadata."""
        size = os.path.getsize(path)
        if size <= multipart_threshold:
            with open(path, "rb") as f:
                data = f.read()
            up = self.put_bytes(key, data, content_type, sha256)
            if on_bytes:
                on_bytes(size)
            return up
        part_size = max(part_size, MIN_PART)
        mpu = self._call("create_multipart_upload", key, self.client.create_multipart_upload, Key=key,
                         ContentType=content_type, Metadata={"sha256": sha256})
        upload_id, parts = mpu["UploadId"], []
        try:
            with open(path, "rb") as f:
                number = 1
                while True:
                    chunk = f.read(part_size)
                    if not chunk:
                        break
                    r = self._call("upload_part", key, self.client.upload_part, Key=key,
                                   UploadId=upload_id, PartNumber=number, Body=chunk)
                    parts.append({"PartNumber": number, "ETag": r["ETag"]})
                    if on_bytes:
                        on_bytes(len(chunk))
                    number += 1
            r = self._call("complete_multipart_upload", key, self.client.complete_multipart_upload,
                           Key=key, UploadId=upload_id, MultipartUpload={"Parts": parts})
        except BaseException:
            try:  # leave no half-written large file behind (also on Ctrl-C)
                self.client.abort_multipart_upload(Bucket=self.bucket, Key=key, UploadId=upload_id)
            except Exception:
                pass
            raise
        return Upload(key, size, sha256, r.get("VersionId"), len(parts))

    def download(self, key: str, path: str, on_bytes: Callable[[int], None] | None = None) -> tuple[int, str]:
        """Stream an object to a file; return (size, sha256)."""
        r = self._call("get_object", key, self.client.get_object, Key=key)
        h, size = hashlib.sha256(), 0
        try:
            with open(path, "wb") as f:
                for chunk in r["Body"].iter_chunks(CHUNK):
                    f.write(chunk)
                    h.update(chunk)
                    size += len(chunk)
                    if on_bytes:
                        on_bytes(len(chunk))
        except (ClientError, BotoCoreError) as e:
            raise translate(e, self.role, "get_object", key) from None
        return size, h.hexdigest()

    def get_bytes(self, key: str) -> bytes:
        r = self._call("get_object", key, self.client.get_object, Key=key)
        try:
            return r["Body"].read()
        except (ClientError, BotoCoreError) as e:
            raise translate(e, self.role, "get_object", key) from None

    def head(self, key: str) -> dict:
        return self._call("head_object", key, self.client.head_object, Key=key)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            if status_of(e) == 404:
                return False
            raise translate(e, self.role, "head_object", key) from None
        except BotoCoreError as e:
            raise translate(e, self.role, "head_object", key) from None

    def list(self, prefix: str) -> Iterator[tuple[str, int]]:
        token = None
        while True:
            kw = {"Prefix": prefix, "MaxKeys": 1000}
            if token:
                kw["ContinuationToken"] = token
            r = self._call("list_objects_v2", prefix, self.client.list_objects_v2, **kw)
            for obj in r.get("Contents", []):
                yield obj["Key"], int(obj["Size"])
            if not r.get("IsTruncated"):
                return
            token = r["NextContinuationToken"]

    def presign(self, key: str, expires: int) -> str:
        try:
            return self.client.generate_presigned_url(
                "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires)
        except (ClientError, BotoCoreError) as e:
            raise translate(e, self.role, "generate_presigned_url", key) from None

    def delete_version(self, key: str, version_id: str) -> None:
        self._call("delete_object", key, self.client.delete_object, Key=key, VersionId=version_id)


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()
