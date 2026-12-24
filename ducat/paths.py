"""Where Ducat keeps its files (XDG directories)."""

import os
import tempfile
from pathlib import Path


def _xdg(variable, fallback):
    return Path(os.environ.get(variable) or Path.home() / fallback) / "ducat"


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config")
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share")
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache")
RES_DIR = Path(__file__).parent / "resources"


def write_file(path, data):
    """Replace a file in one step, readable by the owner only.

    The temporary name is unique, so two writers cannot trip over each other.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
