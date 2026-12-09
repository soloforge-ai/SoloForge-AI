"""Authenticated, bounded I/O for immutable Supabase Storage objects."""

import json
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .shared_supabase import required_env


class StorageUnavailable(Exception):
    pass


class ObjectUnavailable(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_open = build_opener(_NoRedirect()).open


def _request(path, *, method="GET", data=None, content_type=None):
    try:
        url = required_env("SUPABASE_URL").rstrip("/") + "/storage/v1/" + path
        key = required_env("SUPABASE_SECRET_KEY")
    except RuntimeError:
        raise StorageUnavailable("Private storage is not configured") from None
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    if data is not None:
        headers.update({"Content-Type": content_type, "x-upsert": "false"})
    return _open(Request(url, data=data, headers=headers, method=method), timeout=30)


def read_private(bucket: str, name: str, max_bytes: int) -> bytes:
    path = f"object/authenticated/{quote(bucket, safe='')}/{quote(name, safe='/')}"
    try:
        with _request(path) as response:
            data = response.read(max_bytes + 1)
    except HTTPError as exc:
        with exc:
            if exc.code == 404:
                raise ObjectUnavailable("Private object is missing") from None
            if exc.code == 400:
                # Older Storage servers return 400 with a JSON 404 status.
                try:
                    missing = str(json.loads(exc.read(4096)).get("statusCode")) == "404"
                except (ValueError, AttributeError, OSError):
                    missing = False
                if missing:
                    raise ObjectUnavailable("Private object is missing") from None
        raise StorageUnavailable("Private object could not be read") from None
    except OSError:
        raise StorageUnavailable("Private object could not be read") from None
    if not data or len(data) > max_bytes:
        raise ObjectUnavailable("Private object is empty or exceeds the size limit")
    return data


def put_immutable(bucket: str, name: str, data: bytes, content_type: str) -> None:
    bucket_path = quote(bucket, safe="")
    try:
        with _request(f"bucket/{bucket_path}") as response:
            metadata = json.loads(response.read(4096))
    except (OSError, ValueError):
        raise StorageUnavailable("Private bucket could not be verified") from None
    if not isinstance(metadata, dict) or metadata.get("id") != bucket or metadata.get("public") is not False:
        raise StorageUnavailable("Storage bucket must be private")
    try:
        with _request(f"object/{bucket_path}/{quote(name, safe='/')}", method="POST",
                      data=data, content_type=content_type):
            return
    except HTTPError as exc:
        with exc:
            if exc.code not in {400, 409}:
                raise StorageUnavailable("Private object could not be stored") from None
    except OSError:
        raise StorageUnavailable("Private object could not be stored") from None
    # Supabase can report existing objects as 400 or 409. Only accept a
    # conflict if the bytes already at this immutable key match exactly.
    if read_private(bucket, name, len(data)) != data:
        raise ObjectUnavailable("Immutable storage conflict")
