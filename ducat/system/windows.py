"""Windows: the game's own folder, the process list, ReadProcessMemory and the registry's Run key."""

import ctypes
import os
import subprocess
import sys
import winreg
from ctypes import wintypes
from pathlib import Path

from .. import APP_NAME

__all__ = ["CONFIG_DIR", "DATA_DIR", "CACHE_DIR", "UPDATE_FILE", "WATCH_BY_TIME", "Memory", "autostart_enabled", "find_game",
           "find_logs", "install_update", "installed", "lower_priority", "set_autostart", "show_in_folder"]

# The game keeps its log open, and Windows reports a new size only once a file is closed.
WATCH_BY_TIME = True
UPDATE_FILE = "-setup.exe"
GAME_EXE = "warframe.x64.exe"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _folder(variable, fallback):
    return Path(os.environ.get(variable) or Path.home() / "AppData" / fallback)


CONFIG_DIR = _folder("APPDATA", "Roaming") / APP_NAME
DATA_DIR = _folder("LOCALAPPDATA", "Local") / APP_NAME
CACHE_DIR = DATA_DIR / "cache"

# Windows itself

SNAP_PROCESS = 0x2
QUERY_AND_READ = 0x0400 | 0x0010  # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, and nothing that could write
QUERY_LIMITED = 0x1000
COMMITTED, PRIVATE = 0x1000, 0x20000
READ_WRITE, GUARD = 0x04, 0x100
BELOW_NORMAL = 0x4000
ACCESS_DENIED = 5
INVALID = ctypes.c_void_p(-1).value


class ProcessEntry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


class Region(ctypes.Structure):
    """MEMORY_BASIC_INFORMATION of a 64-bit process."""

    _fields_ = [("BaseAddress", ctypes.c_uint64), ("AllocationBase", ctypes.c_uint64),
                ("AllocationProtect", wintypes.DWORD), ("PartitionId", wintypes.WORD),
                ("RegionSize", ctypes.c_uint64), ("State", wintypes.DWORD), ("Protect", wintypes.DWORD),
                ("Type", wintypes.DWORD)]


def _function(name, result, *arguments):
    function = getattr(_kernel, name)
    function.restype, function.argtypes = result, arguments
    return function


_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_snapshot = _function("CreateToolhelp32Snapshot", wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD)
_first = _function("Process32FirstW", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
_next = _function("Process32NextW", wintypes.BOOL, wintypes.HANDLE, ctypes.POINTER(ProcessEntry))
_open = _function("OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_close = _function("CloseHandle", wintypes.BOOL, wintypes.HANDLE)
_query = _function("VirtualQueryEx", ctypes.c_size_t, wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(Region),
                   ctypes.c_size_t)
_read = _function("ReadProcessMemory", wintypes.BOOL, wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                  ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t))
_times = _function("GetProcessTimes", wintypes.BOOL, wintypes.HANDLE, *[ctypes.POINTER(ctypes.c_uint64)] * 4)
_myself = _function("GetCurrentProcess", wintypes.HANDLE)
_priority = _function("SetPriorityClass", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD)


# The game


def find_logs():
    return [_folder("LOCALAPPDATA", "Local") / "Warframe" / "EE.log"]


def _started(pid):
    """When a process began, 0 when Windows does not say."""
    handle = _open(QUERY_LIMITED, False, pid)
    if not handle:
        return 0
    times = [ctypes.c_uint64() for _ in range(4)]
    _times(handle, *map(ctypes.byref, times))
    _close(handle)
    return times[0].value


def find_game(name=GAME_EXE):
    """The newest wins after a relaunch."""
    snapshot = _snapshot(SNAP_PROCESS, 0)
    if snapshot in (None, INVALID):
        return None
    entry, found = ProcessEntry(dwSize=ctypes.sizeof(ProcessEntry)), []
    more = _first(snapshot, ctypes.byref(entry))
    while more:
        if entry.szExeFile.lower() == name:
            found.append(entry.th32ProcessID)
        more = _next(snapshot, ctypes.byref(entry))
    _close(snapshot)
    return max(found, key=_started, default=None)


class Memory:
    """Raises PermissionError, or another OSError when the process is gone."""

    def __init__(self, pid):
        self._handle = _open(QUERY_AND_READ, False, pid)
        if not self._handle:
            code = ctypes.get_last_error()
            raise PermissionError(code, "OpenProcess") if code == ACCESS_DENIED else OSError(code, "OpenProcess")
        self.regions = self._data_regions()

    def _data_regions(self):
        """Private writable memory that belongs to no file, joined where it touches."""
        regions, address, info = [], 0, Region()
        while _query(self._handle, address, ctypes.byref(info), ctypes.sizeof(info)):
            end = info.BaseAddress + info.RegionSize
            if info.State == COMMITTED and info.Type == PRIVATE and info.Protect & READ_WRITE \
                    and not info.Protect & GUARD:
                if regions and regions[-1][1] == info.BaseAddress:
                    regions[-1][1] = end
                else:
                    regions.append([info.BaseAddress, end])
            if end <= address:
                break
            address = end
        return regions

    def read_into(self, view, address):
        """Fill the view as far as the memory is readable. Returns the number of bytes."""
        count = ctypes.c_size_t()
        target = (ctypes.c_char * len(view)).from_buffer(view)
        try:
            _read(self._handle, address, target, len(view), ctypes.byref(count))
        finally:
            del target  # it holds on to the view
        return count.value

    def close(self):
        _close(self._handle)


def lower_priority():
    _priority(_myself(), BELOW_NORMAL)


# The desktop


def _command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --hidden'
    window = Path(sys.executable).with_name("pythonw.exe")
    start = Path(__file__).parents[2] / "bin" / "ducat"
    return f'"{window if window.exists() else sys.executable}" "{start}" --hidden'


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, APP_NAME)[0])
    except OSError:
        return False


def set_autostart(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _command())
        elif autostart_enabled():
            winreg.DeleteValue(key, APP_NAME)


def show_in_folder(path):
    # Explorer wants the comma and the quotes exactly like this, so not as a list.
    subprocess.Popen(f'explorer /select,"{Path(path)}"')
    return True


# Updates


def installed():
    return bool(getattr(sys, "frozen", False)) and Path(sys.executable).with_name("unins000.exe").exists()


def install_update(setup):
    """Start the setup. It closes Ducat, replaces it and starts it again."""
    # The variable keeps the new program from taking itself for a part of this one.
    subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=yes"],
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    return False
