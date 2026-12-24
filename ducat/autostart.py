"""Start with the desktop session, through the usual autostart folder."""

import os
import shutil
import sys
from pathlib import Path

from . import APP_ID, APP_NAME


def _path():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / f"{APP_ID}.desktop"


def enabled():
    return _path().exists()


def set_enabled(on):
    path = _path()
    if not on:
        path.unlink(missing_ok=True)
        return
    command = shutil.which("ducat") or os.path.abspath(sys.argv[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'[Desktop Entry]\nType=Application\nName={APP_NAME}\nExec="{command}" --hidden\nIcon={APP_ID}\n'
                    "Terminal=false\n")
