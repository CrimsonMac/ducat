"""Holds the app's data, keeps it current and tells the window what changed.

Nothing here polls the game: its log wakes Ducat up, and live missions are
fetched only while the window shows.
"""

import json
import shutil
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QStandardPaths, QTimer, pyqtSignal

from .config import Config
from .core.history import History
from .core.inventory import Inventory, gained
from .data import catalog, prices, world
from .data.fetch import Offline
from .game.log import GameStarted, Mission, Sync
from .game.reader import InventoryReader
from .game.watch import LogWatcher
from .jobs import Jobs
from .paths import DATA_DIR, write_file
from .text import ago

WORLD_EVERY = 2 * 60 * 1000
DATA_EVERY = 6 * 3600 * 1000
RETRY = 60 * 1000
SNAPSHOT_FORMAT = 1


class Controller(QObject):
    # What changed. A page names the ones it depends on.
    inventory_changed = pyqtSignal()  # what is owned, or the item data and prices behind it
    world_changed = pyqtSignal()
    missions_changed = pyqtSignal()
    log_changed = pyqtSignal()  # another log file, or a new launch
    status_changed = pyqtSignal()

    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.config = config or Config()
        self.jobs = Jobs(self)
        self.history = History()
        self.catalog = self.prices = self.world = self.inventory = None
        self.offline = ""
        self.world_failed = False
        self.snapshot = self._load_snapshot()
        self.watcher = LogWatcher(self)
        self.watcher.events.connect(self._on_events)
        self.reader = InventoryReader(self)
        self.reader.newest = (self.snapshot or {}).get("synced", 0)
        self.reader.found.connect(self._accept)
        self.reader.changed.connect(self.status_changed)
        self._sync = None
        self._visible = False
        self._world_timer = self._timer(WORLD_EVERY, self.refresh_world)
        self._data_timer = self._timer(DATA_EVERY, self.refresh_data)

    def _timer(self, interval, call):
        timer = QTimer(self)
        timer.setInterval(interval)
        timer.timeout.connect(lambda: call())
        return timer

    def start(self):
        self.open_log()
        self.refresh_data()

    def stop(self):
        self.jobs.stop()
        self.history.close()

    # Data from the network

    def refresh_data(self, force=False):
        def loaded(result, error):
            if error:
                self.offline = ("Item data could not be downloaded. Trying again in a minute."
                                if isinstance(error, Offline) else "Item data could not be read.")
            else:
                self.offline = ""
                self.catalog, self.prices = result
                self._rebuild()
            self._data_timer.start(RETRY if error else DATA_EVERY)
            self.status_changed.emit()

        self.jobs.run(lambda: (catalog.load(0 if force else catalog.DAY), prices.load()), loaded)

    def refresh_world(self):
        def loaded(result, error):
            self.world_failed = bool(error)
            self.world = result or self.world
            self.world_changed.emit()

        self.jobs.run(world.load, loaded)

    def set_visible(self, visible):
        if visible == self._visible:
            return
        self._visible = visible
        if visible:
            if not self.log_path:
                self.open_log()  # the game may have been installed or started since
            self.refresh_world()
            self._world_timer.start()
        else:
            self._world_timer.stop()

    # The log

    @property
    def log_path(self):
        return self.watcher.path

    def open_log(self):
        self._sync = None
        self.watcher.open(self.config["log_path"])
        self.log_changed.emit()
        self.status_changed.emit()

    def _on_events(self, events):
        missions = [e for e in events if isinstance(e, Mission)]
        if missions and self.history.add(missions):
            self.missions_changed.emit()
        sync = None
        for event in events:
            if isinstance(event, Sync):
                sync = event
            elif isinstance(event, GameStarted):
                sync = None
        if sync:
            self._sync = sync
            self.read_inventory()
        if any(isinstance(e, GameStarted) for e in events):
            self.log_changed.emit()

    def save_log_copy(self, folder=None, now=None):
        """Copy the current log to the downloads folder. Returns the new file."""
        folder = Path(folder or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
        folder.mkdir(parents=True, exist_ok=True)
        stem = "EE-" + time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(now))
        target, n = folder / f"{stem}.log", 1
        while target.exists():
            n += 1
            target = folder / f"{stem}-{n}.log"
        shutil.copyfile(self.log_path, target)
        return target

    def import_logs(self, paths, then):
        """Add the missions in saved logs, then call then(how many are new, error)."""
        def work():
            history = History()  # a database connection belongs to one thread
            try:
                return history.import_logs(paths)
            finally:
                history.close()

        def finished(added, error):
            if added:
                self.missions_changed.emit()
            then(added, error)

        self.jobs.run(work, finished)

    # The inventory

    def read_inventory(self):
        """Read the last download the log mentioned, unless that one is already here."""
        if not self.config["read_inventory"] or not self._sync:
            return
        if (self.snapshot or {}).get("at", 0) < self._sync.time:
            self.reader.request(self._sync)

    def allow_reading(self, allowed):
        self.config["read_inventory"] = allowed
        self.reader.cancel()
        self.read_inventory()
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
        except (OSError, ValueError, AttributeError):
            return None

    def _rebuild(self):
        if self.catalog:
            self.inventory = Inventory(self.snapshot, self.catalog, self.config["keep_sets"]) if self.snapshot else None
            self.inventory_changed.emit()

    def set_keep(self, copies):
        self.config["keep_sets"] = copies
        self._rebuild()

    def status(self):
        """(text, is it a problem) for the line at the bottom of the window."""
        if not self.catalog:
            return (self.offline, True) if self.offline else ("Loading item data…", False)
        if self.reader.busy:
            return "Reading inventory…", False
        if not self.log_path:
            return "Warframe's log was not found. Choose it in Settings.", True
        if not self.config["read_inventory"]:
            return "Inventory not connected", False
        if self.reader.problem:
            return self.reader.problem, True
        if self.snapshot:
            return "Inventory from " + ago(self.snapshot["at"]), False
        return "Waiting for Warframe to download your inventory", False
