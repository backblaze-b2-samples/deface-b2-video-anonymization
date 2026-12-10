import os

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from botocore.stub import ANY, Stubber

from b2_face_anonymize import config as c
from b2_face_anonymize.storage import MIN_PART, Store, make_client, translate


class Captured(Exception):
    pass


def test_every_request_carries_the_sample_user_agent():
    """Fails if the custom user agent is missing from the requests the client sends."""
    client = make_client("placeholder-id", "placeholder-key", "ab-fake-001")
    seen = {}

    def capture(request, **_):
        seen["ua"] = request.headers.get("User-Agent", b"")
        seen["url"] = request.url
        raise Captured()

    client.meta.events.register("before-send.s3.*", capture)
    with pytest.raises(Captured):
        client.list_objects_v2(Bucket="example-bucket", Prefix="p/")
    ua = seen["ua"].decode() if isinstance(seen["ua"], bytes) else seen["ua"]
    assert c.USER_AGENT_EXTRA in ua
    assert seen["url"].startswith("https://s3.ab-fake-001.backblazeb2.com/")


def test_presigned_links_come_from_the_region_endpoint():
    client = make_client("placeholder-id", "placeholder-key", "ab-fake-001")
    url = client.generate_presigned_url("get_object", Params={"Bucket": "b", "Key": "k"}, ExpiresIn=60)
    assert url.startswith("https://s3.ab-fake-001.backblazeb2.com/b/k?")


def _err(code, status):
    return ClientError({"Error": {"Code": code, "Message": "server text"},
                        "ResponseMetadata": {"HTTPStatusCode": status}}, "GetObject")


@pytest.mark.parametrize("code,status,cls", [
    ("AccessDenied", 403, c.AccessDenied),
    ("InvalidAccessKeyId", 403, c.AuthError),
    ("SignatureDoesNotMatch", 403, c.AuthError),
    ("", 401, c.AuthError),
    ("NoSuchBucket", 404, c.ConfigError),
    ("InternalError", 500, c.StorageError),
])
def test_failures_map_to_distinct_errors(code, status, cls):
    e = translate(_err(code, status), "release", "get_object", "root/raw/a/2026-01-01/x.mp4")
    assert isinstance(e, cls)
    assert "release" in str(e)


def test_unreachable_endpoint_is_a_storage_error():
    e = translate(EndpointConnectionError(endpoint_url="https://s3.example"), "admin", "list_objects_v2")
    assert isinstance(e, c.StorageError) and "B2_REGION" in str(e)


def _store():
    return Store("writer", make_client("placeholder-id", "placeholder-key", "ab-fake-001"), "bucket")


def test_large_files_use_multipart_with_two_or_more_parts(tmp_path):
    path = tmp_path / "big.mp4"
    path.write_bytes(os.urandom(MIN_PART + 1000))
    store = _store()
    with Stubber(store.client) as st:
        st.add_response("create_multipart_upload", {"UploadId": "u1"},
                        {"Bucket": "bucket", "Key": "k", "ContentType": "video/mp4", "Metadata": {"sha256": "abc"}})
        st.add_response("upload_part", {"ETag": '"e1"'},
                        {"Bucket": "bucket", "Key": "k", "UploadId": "u1", "PartNumber": 1, "Body": ANY})
        st.add_response("upload_part", {"ETag": '"e2"'},
                        {"Bucket": "bucket", "Key": "k", "UploadId": "u1", "PartNumber": 2, "Body": ANY})
        st.add_response("complete_multipart_upload", {"VersionId": "v1"},
                        {"Bucket": "bucket", "Key": "k", "UploadId": "u1",
                         "MultipartUpload": {"Parts": [{"PartNumber": 1, "ETag": '"e1"'},
                                                       {"PartNumber": 2, "ETag": '"e2"'}]}})
        up = store.upload_file("k", str(path), "video/mp4", "abc", MIN_PART, MIN_PART)
    assert up.parts == 2 and up.version_id == "v1"


def test_a_failed_multipart_upload_is_aborted(tmp_path):
    path = tmp_path / "big.mp4"
    path.write_bytes(os.urandom(MIN_PART + 10))
    store = _store()
    with Stubber(store.client) as st:
        st.add_response("create_multipart_upload", {"UploadId": "u1"})
        st.add_client_error("upload_part", "AccessDenied", http_status_code=403)
        st.add_response("abort_multipart_upload", {}, {"Bucket": "bucket", "Key": "k", "UploadId": "u1"})
        with pytest.raises(c.AccessDenied):
            store.upload_file("k", str(path), "video/mp4", "abc", MIN_PART, MIN_PART)
        st.assert_no_pending_responses()


def test_small_files_use_put_object(tmp_path):
    path = tmp_path / "small.jpg"
    path.write_bytes(b"x" * 100)
    store = _store()
    with Stubber(store.client) as st:
        st.add_response("put_object", {"VersionId": "v9"})
        up = store.upload_file("k", str(path), "image/jpeg", "abc", MIN_PART, MIN_PART)
    assert up.parts == 0 and up.size == 100


def test_listing_follows_continuation_tokens():
    store = _store()
    with Stubber(store.client) as st:
        st.add_response("list_objects_v2", {"Contents": [{"Key": "a", "Size": 1}], "IsTruncated": True,
                                            "NextContinuationToken": "t"})
        st.add_response("list_objects_v2", {"Contents": [{"Key": "b", "Size": 2}], "IsTruncated": False})
        assert list(store.list("p/")) == [("a", 1), ("b", 2)]

