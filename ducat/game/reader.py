"""Runs the memory reader when the log says there is something new to read."""

import json
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal

from ..system import find_game
from .memory import READ

DELAYS = (500, 4000, 15000)  # the log can be a few seconds behind the game
RECENT = 60  # seconds
PROBLEMS = {
    "permission": "This system does not allow reading the game's memory. See Troubleshooting in the README.",
    "not-found": "The inventory was not in the game's memory. Ducat tries again when you change location.",
    "no-game": "The running game was not found, so the inventory was not read.",
    "closed": "Warframe closed before the inventory could be read.",
    "failed": "Reading the inventory failed.",
}


class InventoryReader(QObject):
    found = pyqtSignal(dict, float)  # snapshot, when the game downloaded it
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False
        self.problem = ""
        self.newest = 0  # server time of the snapshot already held
        self._sync = self._current = None
        self._attempt = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start)

    def request(self, sync):
        self._sync, self._attempt, self.problem = sync, 0, ""
        self._timer.start(DELAYS[0])

    def cancel(self):
        self._timer.stop()
        self._sync = None
        self.problem = ""

    def _start(self):
        if self.busy or not self._sync:
            return
        pid = find_game()
        if not pid:
            # Normal for a log from an earlier session, not for one written just now.
            if time.time() - self._sync.time < RECENT:
                self.problem = PROBLEMS["no-game"]
                self.changed.emit()
            return
        self.busy, self._current = True, self._sync
        process = QProcess(self)
        process.finished.connect(lambda *_: self._done(process))
        process.errorOccurred.connect(
            lambda error: self._done(process) if error == QProcess.ProcessError.FailedToStart else None)
        # The Windows build is one program; from source it is Python that has to be started.
        start = [] if getattr(sys, "frozen", False) else [str(Path(__file__).parents[2] / "bin" / "ducat")]
        process.start(sys.executable, [*start, READ, str(pid), "--size", str(self._sync.size)])
        self.changed.emit()

    def _done(self, process):
        self.busy = False
        try:
            result = json.loads(bytes(process.readAllStandardOutput()))
        except ValueError:
            result = {"error": "failed"}
        process.deleteLater()
        if self._current is not self._sync:
            # Switched off, or the game downloaded a newer one in the meantime.
            if self._sync:
                self.request(self._sync)
            self.changed.emit()
            return
        error = result.get("error")
        if not error and not result.get("exact") and result.get("synced", 0) < self.newest:
            error = "not-found"  # an old copy the game has not cleaned up yet
        if not error:
            self.problem = ""
            self.newest = result.get("synced", 0)
            self.found.emit(result, self._current.time)
        elif error != "permission" and self._attempt + 1 < len(DELAYS):
            self._attempt += 1
            self._timer.start(DELAYS[self._attempt])
        else:
            self.problem = PROBLEMS.get(error, PROBLEMS["failed"])
        self.changed.emit()
