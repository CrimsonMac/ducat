"""Warframe's own public export: an index of files whose names change with their contents."""

import json
import lzma
import time
from concurrent.futures import ThreadPoolExecutor

from ..paths import CACHE_DIR, write_file
from .fetch import Offline, download

INDEX = "https://origin.warframe.com/PublicExport/index_en.txt.lzma"
MANIFEST = "https://content.warframe.com/PublicExport/Manifest/"


def unpack(data):
    """Decompress the index. It states its size and has an end marker as well, which older versions of the
    library, like the one in Python for Windows, take for damage. So the size is replaced by "unknown"."""
    return lzma.LZMADecompressor(format=lzma.FORMAT_ALONE).decompress(data[:5] + b"\xff" * 8 + data[13:])


def published(starts, max_age=0):
    """The current file names that start like this. An index younger than max_age is not downloaded again."""
    kept = CACHE_DIR / "export" / "index.txt"
    if kept.exists() and time.time() - kept.stat().st_mtime < max_age:
        text = kept.read_text("utf-8")
    else:
        try:
            text = unpack(download(INDEX)[1]).decode()
        except (lzma.LZMAError, ValueError) as error:
            raise Offline(f"{INDEX}: {error}") from None
        write_file(kept, text.encode())
    names = text.split()
    try:
        return [next(name for name in names if name.startswith(start)) for start in starts]
    except StopIteration:
        raise Offline(f"{INDEX}: a file is missing") from None


def part(name, key=None):
    """One list out of a file, or all of them by name."""
    data = json.loads(download(MANIFEST + name)[1].decode("utf-8", "replace"), strict=False)
    return data[key] if key else data


def parts(names):
    """All lists of several files, by name."""
    with ThreadPoolExecutor(6) as pool:
        return {key: entries for found in pool.map(part, names) for key, entries in found.items()}
