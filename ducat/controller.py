"""Holds the app's data, keeps it current and tells the window what changed.

Nothing here polls the game: its log wakes Ducat up, and live missions are
fetched only while the window shows.
"""

import json
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QStandardPaths, QTimer, pyqtSignal

from .config import Config
from .core.history import History
from .core.inventory import Inventory, earned, gained
from .data import catalog, prices, world
from .data.fetch import Offline
from .game.keeper import ARBITRATION, Keeper, kept_logs
from .game.log import GameStarted, Mission, ScoreScreen, Sync, Trouble, is_arbitration, read_log
from .game.reader import InventoryReader, ScoreReader
from .game.watch import LogWatcher
from .jobs import Jobs
from .notify import Notifier
from .paths import DATA_DIR, write_file
from .text import ago
from .update import Updater

WORLD_EVERY = 2 * 60 * 1000
WORLD_HIDDEN = 5 * 60 * 1000  # only with notifications for fissures or Baro
DATA_EVERY = 6 * 3600 * 1000
RETRY = 60 * 1000
SNAPSHOT_FORMAT = 2
DETAILS = 3  # raised when a new version gets more out of the kept logs: 1 in 0.8, 2 in 0.9.2, 3 in 0.10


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
        self.keeper = Keeper(self.jobs, DATA_DIR / "logs", self.config["keep_logs_mb"] << 20, self)
        self.watcher.raw.connect(self._on_raw)
        self.reader = InventoryReader(self)
        self.reader.newest = (self.snapshot or {}).get("synced", 0)
        self.reader.found.connect(self._accept)
        self.reader.changed.connect(self.status_changed)
        self.scores = ScoreReader(self._accept_score, self)
        self._sync = None
        self._score = None  # (started, node, score) of a mission that is not over according to the log
        self._visible = False
        self._world_timer = self._timer(WORLD_EVERY, self.refresh_world)
        self._data_timer = self._timer(DATA_EVERY, self.refresh_data)
        self.notifier = Notifier(self)
        self.updater = Updater(self)

    def _timer(self, interval, call):
        timer = QTimer(self)
        timer.setInterval(interval)
        timer.timeout.connect(lambda: call())
        return timer

    def start(self):
        self.open_log()
        self.refresh_data()
        self.updater.start()
        self._read_details()
        if not self._visible:
            self.follow_world()

    def stop(self):
        self.reader.stop()
        self.scores.stop()
        self.jobs.stop()
        self.keeper.stop()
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
        self.follow_world()

    @property
    def window_open(self):
        return self._visible

    def follow_world(self):
        """Fetch live missions while someone looks at them or wants to hear about them."""
        if self._visible or self.notifier.wants_world:
            self.refresh_world()
            self._world_timer.start(WORLD_EVERY if self._visible else WORLD_HIDDEN)
        else:
            self._world_timer.stop()
        self.notifier.plan()

    # The log

    @property
    def log_path(self):
        return self.watcher.path

    def open_log(self):
        self._sync = None
        self.watcher.open(self.config["log_path"])
        self.log_changed.emit()
        self.status_changed.emit()

    def _on_raw(self, data, restarted):
        if self.config["keep_logs"]:
            self.keeper.feed(data, restarted)

    def kept_logs(self):
        """Logs of earlier sessions, newest first."""
        return [kept for kept in kept_logs(self.keeper.folder) if kept.path != self.keeper.path]

    def arbitration_logs(self):
        """The logs saved after Arbitrations, newest first."""
        return kept_logs(self.keeper.arbitrations, ARBITRATION)

    def _save_arbitrations(self, events):
        """Save the log when an Arbitration is over: once its score screen is there, or it was left without one."""
        over = {}
        for event in events:
            if isinstance(event, GameStarted):
                over.clear()  # the game has erased the log of what came before
            elif isinstance(event, ScoreScreen) and is_arbitration(event.mission):
                over[event.started] = event.mission
            elif isinstance(event, Mission) and is_arbitration(event.name):
                over[event.started] = event.name
        if self.config["save_arbitrations"]:
            for started, name in over.items():
                self.keeper.save_arbitration(self.log_path, name, started)

    def set_save_arbitrations(self, on):
        self.config["save_arbitrations"] = on

    def set_keep_logs(self, on):
        self.config["keep_logs"] = on
        if on:
            self.open_log()  # the part from before this moment belongs in it too
        else:
            self.keeper.finish()

    def set_keep_logs_size(self, megabytes):
        self.config["keep_logs_mb"] = megabytes
        self.keeper.limit = megabytes << 20

    def set_check_updates(self, on):
        self.config["check_updates"] = on
        self.updater.follow()

    def set_notify(self, what, on):
        self.config["notify_" + what] = on
        self.follow_world()

    def _on_events(self, events):
        if any(isinstance(e, (Mission, Trouble, GameStarted)) for e in events):
            self.history.record(events)
            if self._score and self.history.set_score(*self._score):
                self._score = None
            self.missions_changed.emit()
        self.history.touch(self.watcher.parser.epoch, self.watcher.parser.now)
        self._save_arbitrations(events)
        sync = None
        for event in events:
            if isinstance(event, Sync):
                sync = event
            elif isinstance(event, GameStarted):
                sync = None
            elif isinstance(event, ScoreScreen) and self.config["read_inventory"] and self.config["read_scores"]:
                self.scores.request(event)
        if sync:
            self._sync = sync
            self.read_inventory()
        if any(isinstance(e, GameStarted) for e in events):
            self.log_changed.emit()

    def save_log_copy(self, folder=None, now=None, source=None):
        """Copy a log, normally the current one, to the downloads folder. Returns the new file."""
        folder = Path(folder or QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
        folder.mkdir(parents=True, exist_ok=True)
        # A kept log is named after its session already.
        stem = source.name.partition(".")[0] if source else time.strftime("EE-%Y-%m-%d_%H-%M-%S", time.localtime(now))
        target, n = folder / f"{stem}.log", 1
        while target.exists():
            n += 1
            target = folder / f"{stem}-{n}.log"
        target.write_bytes(read_log(source or self.log_path))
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

    def _read_details(self):
        """Once after an update: look up in the kept logs what older versions did not store, or got wrong."""
        def finished(_, error):
            if not error:
                self.config["mission_details"] = DETAILS
                self.missions_changed.emit()

        if self.config["mission_details"] < DETAILS:
            self.import_logs([kept.path for kept in self.kept_logs()], finished)

    # The inventory

    def read_inventory(self):
        """Read the last download the log mentioned, unless that one is already here."""
        if not self.config["read_inventory"] or not self._sync:
            return
        old = self.snapshot or {}
        # Versions before 0.7 did not store the builds of Warframes, and those before 0.10 no Rivens.
        if old.get("at", 0) < self._sync.time or "outfits" not in old or "rivens" not in old:
            self.reader.request(self._sync)

    def allow_reading(self, allowed):
        self.config["read_inventory"] = allowed
        self.reader.cancel()
        self.scores.cancel()
        self.read_inventory()
        self.status_changed.emit()

    def _accept(self, snapshot, at):
        before = self.snapshot
        snapshot.update(at=at, format=SNAPSHOT_FORMAT)
        self.snapshot = snapshot
        write_file(DATA_DIR / "inventory.json", json.dumps(snapshot, separators=(",", ":")).encode())
        if before and self.history.set_gains(before["at"], at, gained(before, snapshot), earned(before, snapshot)):
            self.missions_changed.emit()
        self._rebuild()

    def set_read_scores(self, on):
        self.config["read_scores"] = on
        self.scores.cancel()

    def _accept_score(self, event, screens):
        """Store the score screen that belongs to the mission. False when none does."""
        rows = self.history.recent(20)
        started, node, names = int(event.started), event.node, event.names
        if not started:  # opened from the menu, which shows the last mission
            if not rows or rows[0]["result"] not in ("done", "failed"):
                return True
            started, node = rows[0]["started"], rows[0]["node"]
            names = names + rows[0]["details"].get("mates", [])
        mine = next((row["score"] for row in rows if (row["started"], row["node"]) == (started, node)), {})
        others = [row["score"].get("players") for row in rows if row["score"] and row["score"] is not mine]
        for screen in screens:
            on_it = [player["name"] for player in screen["players"]]
            # The one of an earlier mission can still be in memory.
            if names[0] not in on_it or not set(on_it) <= set(names) or screen["players"] in others:
                continue
            if screen["players"] != mine.get("players"):
                score = {**screen, "you": on_it.index(names[0])}
                if self.history.set_score(started, node, score):
                    self.missions_changed.emit()
                else:
                    self._score = (started, node, score)
            return True
        return False

    def _load_snapshot(self):
        try:
            data = json.loads((DATA_DIR / "inventory.json").read_bytes())
            return data if data.get("format") == SNAPSHOT_FORMAT else None
        except (OSError, ValueError, AttributeError):
            return None

    def _rebuild(self):
        if self.catalog:
            self.inventory = Inventory(self.snapshot, self.catalog, self.config["keep_sets"],
                                       self.config["goals"]) if self.snapshot else None
            self.inventory_changed.emit()

    @property
    def goals_inventory(self):
        """What goals are measured against: the inventory, or an empty one when it is not connected."""
        return self.inventory or Inventory({}, self.catalog, 0, self.config["goals"])

    def set_goal(self, path, on):
        goals = dict(self.config["goals"])
        if on:
            goals.setdefault(path, self.goals_inventory.owned.get(path, 0))
        else:
            goals.pop(path, None)
        self.config["goals"] = goals
        self._rebuild()

    def tick(self, key, ends):
        """Tick a task off the checklist until it comes back; ends 0 takes the tick away."""
        now = time.time()
        ticked = {k: until for k, until in self.config["ticked"].items() if until > now and k != key}
        if ends:
            ticked[key] = ends
        self.config["ticked"] = ticked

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
