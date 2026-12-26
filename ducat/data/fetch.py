"""Small HTTP client with an on-disk cache."""

import gzip
import json
import os
import time
import urllib.error
import urllib.request

from .. import USER_AGENT
from ..paths import CACHE_DIR, write_file

TIMEOUT = 30


class Offline(Exception):
    pass


def download(url, headers=None):
    """(status, body, headers); 304 and 404 are answers, not errors."""
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as reply:
            body = reply.read()
            if reply.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return reply.status, body, reply.headers
    except urllib.error.HTTPError as error:
        if error.code in (304, 404):
            return error.code, b"", error.headers
        raise Offline(f"{url}: HTTP {error.code}") from None
    except (OSError, EOFError) as error:
        raise Offline(f"{url}: {error}") from None


def cached(url, name, max_age):
    """A file from the cache, downloaded again only when it is old and changed.

    Returns (path, changed). Falls back to an old copy when offline.
    """
    path = CACHE_DIR / name
    tag_path = CACHE_DIR / (name + ".etag")
    exists = path.exists()
    if exists and time.time() - path.stat().st_mtime < max_age:
        return path, False
    headers = {}
    if exists and tag_path.exists():
        headers["If-None-Match"] = tag_path.read_text("utf-8")
    try:
        status, body, reply = download(url, headers)
        if status == 404:
            raise Offline(f"{url}: not found")
        if status == 200:
            json.loads(body)  # never cache an error page
    except (Offline, ValueError) as error:
        if exists:
            return path, False
        raise Offline(str(error)) from None
    if status == 304:
        os.utime(path)
        return path, False
    write_file(path, body)
    if reply.get("ETag"):
        tag_path.write_text(reply["ETag"], "utf-8")
    return path, True
