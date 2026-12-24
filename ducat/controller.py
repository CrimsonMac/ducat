"""Keeps the data current and tells the window when something changed.

Nothing here polls the game. The log file wakes Ducat up; the log says when the
inventory is worth reading; live missions are fetched only while the window shows.
"""

import json
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QFileSystemWatcher, QObject, QProcess, QRunnable, QThreadPool, QTimer, pyqtSignal

from .config import Config
from .core.history import History
from .core.inventory import Inventory, gained
from .data import catalog, prices, world
from .data.fetch import Offline
from .game.locate import find_game, find_log
from .game.log import GameStarted, LogParser, LogTail, Mission, Sync
from .paths import DATA_DIR, write_file

WORLD_EVERY = 2 * 60 * 1000
DATA_EVERY = 6 * 3600 * 1000
SETTLE = 400  # the game writes its log in bursts
READ_DELAYS = (500, 4000, 15000)
SNAPSHOT_FORMAT = 1

PROBLEMS = {
    "permission": "This system does not allow reading the game's memory. See Troubleshooting in the README.",
    "not-found": "Could not find the inventory in the game yet. It is tried again when you change location.",
    "closed": "Warframe closed before the inventory could be read.",
    "failed": "Reading the inventory failed.",
}


class Job(QRunnable):
    class Signals(QObject):
        done = pyqtSignal(object, object)

    def __init__(self, work, then):
        super().__init__()
        self.work = work
        self.signals = Job.Signals()
        self.signals.done.connect(then)

    def run(self):
        try:
            result, error = self.work(), None
        except Exception as caught:  # reported to the window, whatever it was
            result, error = None, caught
        self.signals.done.emit(result, error)


class Controller(QObject):
    changed = pyqtSignal()  # inventory, prices or catalog
    world_changed = pyqtSignal()
    missions_changed = pyqtSignal()
    status_changed = pyqtSignal()

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.config = config or Config()
        self.history = History()
        self.catalog = self.prices = self.world = self.inventory = None
        self.snapshot = self._load_snapshot()
        self.problem = self.offline = ""
        self.reading = False
        self.log_path = None
        self._jobs = set()
        self._sync = None
        self._attempt = 0
        self._visible = False
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._wake)
        self._watcher.directoryChanged.connect(self._wake)
        self._settle = self._timer(SETTLE, self._read_log, single=True)
        self._retry = self._timer(0, self._read_game, single=True)
        self._world_timer = self._timer(WORLD_EVERY, self.refresh_world)
        self._data_timer = self._timer(DATA_EVERY, self.refresh_data)

    def _timer(self, interval, call, single=False):
        timer = QTimer(self)
        timer.setInterval(interval)
        timer.setSingleShot(single)
        timer.timeout.connect(call)
        return timer

    def start(self):
        self.open_log()
        self.refresh_data()
        self._data_timer.start()

    def stop(self):
        self._pool.waitForDone(3000)
        self.history.close()

    # Data from the network

    def _run(self, work, then):
        job = Job(work, lambda result, error: (self._jobs.discard(job), then(result, error)))
        job.setAutoDelete(False)
        self._jobs.add(job)
        self._pool.start(job)

    def refresh_data(self, force=False):
        def loaded(result, error):
            if error:
                self.offline = ("Could not download item data. Check the internet connection."
                                if isinstance(error, Offline) else "Item data could not be read. Try “Update item data now” in Settings.")
                print(f"ducat: {error!r}", file=sys.stderr)
            else:
                self.catalog, self.prices = result
                self.offline = ""
                self._rebuild()
            self.status_changed.emit()

        self._run(lambda: (catalog.load(0 if force else catalog.DAY), prices.load()), loaded)

    def refresh_world(self):
        def loaded(result, error):
            if not error:
                self.world = result
                self.world_changed.emit()

        self._run(world.load, loaded)

    def set_visible(self, visible):
        if visible == self._visible:
            return
        self._visible = visible
        if visible:
            self.refresh_world()
            self._world_timer.start()
        else:
            self._world_timer.stop()

    # The log

    def open_log(self):
        if self._watcher.files() or self._watcher.directories():
            self._watcher.removePaths(self._watcher.files() + self._watcher.directories())
        self.log_path = find_log(self.config["log_path"])
        self._parser = LogParser()
        self._tail = LogTail(self.log_path) if self.log_path else None
        if self.log_path:
            # The folder too: the file itself may be replaced at a new launch.
            self._watcher.addPaths([str(self.log_path), str(Path(self.log_path).parent)])
            self._read_log()
        self.status_changed.emit()

    def _wake(self):
        if not self._settle.isActive():
            self._settle.start()

    def _read_log(self):
        path = str(self.log_path)
        if path not in self._watcher.files() and Path(path).exists():
            self._watcher.addPath(path)
        missions, sync = [], None
        for line in self._tail.lines():
            for event in self._parser.feed(line):
                if isinstance(event, Mission):
                    missions.append(event)
                elif isinstance(event, Sync):
                    sync = event
                elif isinstance(event, GameStarted):
                    sync = None
        if missions and self.history.add(missions):
            self.missions_changed.emit()
        if sync:
            self._sync = sync
            self.read_inventory()

    # The inventory

    def read_inventory(self):
        """Read once more for the last download the log mentioned."""
        if not self.config["read_inventory"]:
            return
        if self._sync and self.snapshot and self.snapshot.get("at", 0) >= self._sync.time:
            return
        self._attempt = 0
        self._retry.start(READ_DELAYS[0])

    def _read_game(self):
        if self.reading:
            return
        pid = find_game()
        if not pid or not self._sync:
            return
        self.reading, self._reading_for = True, self._sync
        process = QProcess(self)
        process.setWorkingDirectory(str(Path(__file__).resolve().parent.parent))
        process.finished.connect(lambda *_: self._read_done(process))
        process.start(sys.executable, ["-m", "ducat.game.memory", str(pid), "--size", str(self._sync.size)])
        self.status_changed.emit()

    def _read_done(self, process):
        self.reading = False
        try:
            result = json.loads(bytes(process.readAllStandardOutput()))
        except ValueError:
            result = {"error": "failed"}
        process.deleteLater()
        if self._reading_for is not self._sync:
            # The game downloaded a newer one in the meantime.
            self.read_inventory()
            return
        stale = self.snapshot and not result.get("exact") and result.get("synced", 0) < self.snapshot.get("synced", 0)
        if result.get("error") or stale:
            self._attempt += 1
            if self._attempt < len(READ_DELAYS) and result.get("error") != "permission":
                self._retry.start(READ_DELAYS[self._attempt])
            else:
                self.problem = PROBLEMS.get(result.get("error", "not-found"), PROBLEMS["failed"])
        else:
            self.problem = ""
            self._accept(result, self._reading_for.time)
        self.status_changed.emit()

    def _accept(self, snapshot, at):
        before = self.snapshot
        snapshot.update(at=at, format=SNAPSHOT_FORMAT)
        self.snapshot = snapshot
        write_file(DATA_DIR / "inventory.json", json.dumps(snapshot, separators=(",", ":")).encode())
        if before and self.history.set_gains(before["at"], at, gained(before, snapshot)):
            self.missions_changed.emit()
        self._rebuild()

    def _load_snapshot(self):
        try:
            data = json.loads((DATA_DIR / "inventory.json").read_bytes())
            return data if data.get("format") == SNAPSHOT_FORMAT else None
        except (OSError, ValueError):
            return None

    def _rebuild(self):
        if self.catalog:
            self.inventory = Inventory(self.snapshot, self.catalog, self.config["keep_sets"]) if self.snapshot else None
            self.changed.emit()

    # Settings

    def allow_reading(self, allowed):
        self.config["read_inventory"] = allowed
        self.problem = ""
        if allowed:
            self.read_inventory()
        self.status_changed.emit()

    def set_keep(self, copies):
        self.config["keep_sets"] = copies
        self._rebuild()

    def status(self):
        """(text, kind) for the line at the bottom of the sidebar."""
        if self.offline and not self.catalog:
            return self.offline, "bad"
        if not self.catalog:
            return "Loading item data…", ""
        if self.reading:
            return "Reading inventory…", ""
        if not self.log_path:
            return "Warframe's log was not found. Set it in Settings.", "bad"
        if not self.config["read_inventory"]:
            return "Inventory not connected", ""
        if self.problem:
            return self.problem, "bad"
        if self.snapshot:
            return "Updated " + ago(self.snapshot["at"]), "good"
        return "Waiting for Warframe. Start the game or visit a relay.", ""


def ago(then, now=None):
    seconds = max(0, (now or time.time()) - then)
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'s' if count > 1 else ''} ago"
    return "just now"


def span(seconds):
    seconds = max(0, int(seconds))
    if seconds >= 86400:
        return f"{seconds // 86400}d {seconds % 86400 // 3600}h"
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"
    return f"{seconds // 60}m" if seconds >= 60 else "under a minute"
