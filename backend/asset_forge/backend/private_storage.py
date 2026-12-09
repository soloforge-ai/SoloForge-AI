"""Authenticated I/O and short-lived links for private Supabase Storage."""

import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .shared_supabase import required_env


class StorageUnavailable(RuntimeError):
    pass


class ObjectUnavailable(Exception):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_open = build_opener(_NoRedirect()).open


def _storage_url() -> str:
    try:
        return required_env("SUPABASE_URL").rstrip("/") + "/storage/v1"
    except RuntimeError:
        raise StorageUnavailable("Private storage is not configured") from None


def _request(path, *, method="GET", data=None, content_type=None, immutable=False):
    try:
        key = required_env("SUPABASE_SECRET_KEY")
    except RuntimeError:
        raise StorageUnavailable("Private storage is not configured") from None
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    if data is not None:
        headers["Content-Type"] = content_type
    if immutable:
        headers["x-upsert"] = "false"
    return _open(Request(f"{_storage_url()}/{path}", data=data, headers=headers, method=method), timeout=30)


def signed_storage_url(bucket: str, name: str, expires_in: int = 1200, *, minimum: int = 300) -> str:
    """Sign the requested object and accept links only from this Storage service."""
    resource = f"/object/sign/{quote(bucket, safe='')}/{quote(name, safe='/')}"
    payload = json.dumps({"expiresIn": max(minimum, min(int(expires_in), 3600))}).encode()
    try:
        with _request(resource[1:], method="POST", data=payload, content_type="application/json") as response:
            body = json.loads(response.read(16 * 1024))
        value = (body.get("signedURL") or body.get("signedUrl")) if isinstance(body, dict) else None
        if not isinstance(value, str) or not value:
            raise ValueError("Missing URL")
        base = _storage_url()
        origin = urlsplit(base)
        link = urlsplit(value)
        if link.fragment or not parse_qs(link.query).get("token"):
            raise ValueError("Missing token or invalid fragment")
        relative = not link.scheme and not link.netloc
        path = unquote(link.path)
        same_origin = (link.scheme, link.netloc.lower()) == (origin.scheme, origin.netloc.lower())
        if not ((relative and path == unquote(resource))
                or ((relative or same_origin) and path == unquote(origin.path + resource))):
            raise ValueError("Signed URL does not match the requested object")
        # Storage can return an unescaped filename. Use the encoded request
        # path and preserve the signature in the response query.
        return f"{base}{resource}?{quote(link.query, safe='!$&()*+,-./:;=?@_%~')}"
    except HTTPError as exc:
        exc.close()
        raise StorageUnavailable("Could not create signed media URL") from None
    except (OSError, ValueError):
        raise StorageUnavailable("Could not create signed media URL") from None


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
                      data=data, content_type=content_type, immutable=True):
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
