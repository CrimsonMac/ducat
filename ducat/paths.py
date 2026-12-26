"""Ducat's own files."""

import os
import tempfile
import time
from pathlib import Path

from .system import CACHE_DIR, CONFIG_DIR, DATA_DIR  # noqa: F401

RES_DIR = Path(__file__).parent / "resources"
ATTEMPTS = 20


def _replace(new, old):
    """Windows refuses while another program, like a virus scanner, has the file open for a moment."""
    for left in reversed(range(ATTEMPTS)):
        try:
            return os.replace(new, old)
        except PermissionError:
            if os.name != "nt" or not left:
                raise
            time.sleep(0.02)


def write_file(path, data):
    """Replace a file in one step, readable by the owner only.

    The temporary name is unique, so two writers cannot trip over each other.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        _replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
