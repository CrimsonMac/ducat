"""Find Warframe's EE.log and the running game."""

import os
import re
from pathlib import Path

WARFRAME_APPID = "230410"
STEAM_ROOTS = (
    "~/.local/share/Steam",
    "~/.steam/steam",
    "~/.var/app/com.valvesoftware.Steam/.local/share/Steam",
    "~/snap/steam/common/.local/share/Steam",
)
LOG_IN_PREFIX = "pfx/drive_c/users/*/AppData/Local/Warframe/EE.log"
# The kernel cuts process names to 15 characters.
GAME_COMM = "Warframe.x64.ex"


def steam_libraries(roots=STEAM_ROOTS):
    found = {}
    for root in roots:
        apps = Path(root).expanduser() / "steamapps"
        if not apps.is_dir():
            continue
        found[apps.resolve()] = True
        try:
            text = (apps / "libraryfolders.vdf").read_text(errors="replace")
        except OSError:
            continue
        for path in re.findall(r'"path"\s+"([^"]+)"', text):
            library = Path(path.replace("\\\\", "/")) / "steamapps"
            if library.is_dir():
                found[library.resolve()] = True
    return list(found)


def find_log(override=""):
    """The EE.log written most recently, or None."""
    if override:
        path = Path(override).expanduser()
        return path if path.is_file() else None
    logs = []
    for library in steam_libraries():
        logs += (library / "compatdata" / WARFRAME_APPID).glob(LOG_IN_PREFIX)
    logs = [p for p in logs if p.is_file()]
    return max(logs, key=lambda p: p.stat().st_mtime, default=None)


def find_game():
    """PID of the running game, or None. The newest wins after a relaunch."""
    newest = None
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            with open(f"/proc/{entry.name}/comm") as f:
                if f.read().strip() != GAME_COMM:
                    continue
            with open(f"/proc/{entry.name}/stat") as f:
                started = int(f.read().rpartition(")")[2].split()[19])
        except (OSError, ValueError, IndexError):
            continue
        if newest is None or started > newest[0]:
            newest = (started, int(entry.name))
    return newest and newest[1]
