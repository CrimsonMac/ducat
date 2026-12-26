"""Linux: Steam's Proton folders, /proc, XDG folders and the desktop's autostart."""

import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from .. import APP_ID, APP_NAME

__all__ = ["CONFIG_DIR", "DATA_DIR", "CACHE_DIR", "UPDATE_FILE", "WATCH_BY_TIME", "Memory", "autostart_enabled", "find_game",
           "find_logs", "install_update", "installed", "lower_priority", "restart", "set_autostart", "show_in_folder"]

WATCH_BY_TIME = False
UPDATE_FILE = "-linux.tar.gz"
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
GAME_EXE = "Warframe.x64.exe"


def _xdg(variable, fallback):
    return Path(os.environ.get(variable) or Path.home() / fallback)


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / "ducat"
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "ducat"
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache") / "ducat"


# The game


def steam_libraries(roots=STEAM_ROOTS):
    found = {}
    for root in roots:
        apps = Path(root).expanduser() / "steamapps"
        if not apps.is_dir():
            continue
        found[apps.resolve()] = True
        try:
            text = (apps / "libraryfolders.vdf").read_text("utf-8", errors="replace")
        except OSError:
            continue
        for path in re.findall(r'"path"\s+"([^"]+)"', text):
            library = Path(path.replace("\\\\", "/")) / "steamapps"
            if library.is_dir():
                found[library.resolve()] = True
    return list(found)


def find_logs():
    return [log for library in steam_libraries()
            for log in (library / "compatdata" / WARFRAME_APPID).glob(LOG_IN_PREFIX)]


def is_game(pid):
    """By process name, or by command line when a launcher renamed the process."""
    with open(f"/proc/{pid}/comm") as f:
        if f.read().strip() == GAME_COMM:
            return True
    with open(f"/proc/{pid}/cmdline", "rb") as f:
        program = f.read(4096).split(b"\0")[0].decode("utf-8", "replace")
    return re.split(r"[\\/]", program)[-1] == GAME_EXE


def find_game():
    """The newest wins after a relaunch."""
    newest = None
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit():
            continue
        try:
            if entry.stat().st_uid != os.getuid() or not is_game(entry.name):
                continue
            with open(f"/proc/{entry.name}/stat") as f:
                started = int(f.read().rpartition(")")[2].split()[19])
        except (OSError, ValueError, IndexError):
            continue
        if newest is None or started > newest[0]:
            newest = (started, int(entry.name))
    return newest and newest[1]


def data_regions(maps):
    """Private writable memory that belongs to no file, joined where it touches."""
    regions = []
    for line in maps:
        fields = line.split(None, 5)
        if not fields[1].startswith("rw") or fields[1][3] != "p" or fields[4] != "0":
            continue
        if len(fields) > 5 and fields[5].startswith("[") and "heap" not in fields[5] and "anon" not in fields[5]:
            continue
        start, end = (int(x, 16) for x in fields[0].split("-"))
        if regions and regions[-1][1] == start:
            regions[-1][1] = end
        else:
            regions.append([start, end])
    return regions


class Memory:
    """Raises PermissionError, or another OSError when the process is gone."""

    def __init__(self, pid):
        with open(f"/proc/{pid}/maps") as f:
            self.regions = data_regions(f)
        self._fd = os.open(f"/proc/{pid}/mem", os.O_RDONLY)

    def read_into(self, view, address):
        """Fill the view as far as the memory is readable. Returns the number of bytes."""
        try:
            return os.preadv(self._fd, [view], address)
        except OSError:
            return 0

    def close(self):
        os.close(self._fd)


def lower_priority():
    os.nice(10)


# The desktop


def _autostart_file():
    return _xdg("XDG_CONFIG_HOME", ".config") / "autostart" / f"{APP_ID}.desktop"


def autostart_enabled():
    return _autostart_file().exists()


def set_autostart(on):
    path = _autostart_file()
    if not on:
        path.unlink(missing_ok=True)
        return
    command = shutil.which("ducat") or os.path.abspath(sys.argv[0])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'[Desktop Entry]\nType=Application\nName={APP_NAME}\nExec="{command}" --hidden\nIcon={APP_ID}\n'
                    "Terminal=false\n", "utf-8")


def show_in_folder(path):
    """False when no file manager answers."""
    try:
        from PyQt6.QtCore import QMetaType, QUrl
        from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusMessage
    except ImportError:
        return False
    bus = QDBusConnection.sessionBus()  # first: this also registers the type used below
    call = QDBusMessage.createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                                         "org.freedesktop.FileManager1", "ShowItems")
    # A plain list would go out as a list of variants, which file managers refuse.
    files = QDBusArgument()
    files.add([QUrl.fromLocalFile(str(path)).toString()], QMetaType.Type.QStringList.value)
    call.setArguments([files, ""])
    return bus.call(call, timeout=3000).type() != QDBusMessage.MessageType.ErrorMessage


# Updates


def _home():
    """Where install.sh puts Ducat."""
    return Path.home() / ".local" / "lib" / "ducat"


def installed():
    return Path(__file__).resolve().parents[2] == _home().resolve()


def install_update(archive):
    """Unpack a release and run its install.sh."""
    with tempfile.TemporaryDirectory(prefix="ducat-") as folder:
        with tarfile.open(archive) as files:
            for entry in files:
                parts = Path(entry.name).parts
                if not (entry.isfile() or entry.isdir()) or ".." in parts or Path(entry.name).is_absolute():
                    raise OSError(f"unexpected entry in the archive: {entry.name}")
                files.extract(entry, folder, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        script, = Path(folder).glob("*/install.sh")
        done = subprocess.run(["sh", str(script)], capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise OSError((done.stdout + done.stderr).strip())
    return True


def restart():
    """Replace this process with the version that is installed now."""
    os.execv(sys.executable, [sys.executable, str(_home() / "bin" / "ducat")])
