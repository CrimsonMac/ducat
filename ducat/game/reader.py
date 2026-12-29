"""Runs the memory readers when the log says there is something new to read."""

import json
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal

from ..system import find_game
from . import memory, scores

DELAYS = (500, 4000, 15000)  # the log can be a few seconds behind the game
SCORE_DELAYS = (1000, 3000, 6000, 12000)  # the score screen closes by itself after 10 to 15 seconds
RECENT = 60  # seconds
PROBLEMS = {
    "permission": "This system does not allow reading the game's memory. See Troubleshooting in the README.",
    "not-found": "The inventory was not in the game's memory. Ducat tries again when you change location.",
    "no-game": "The running game was not found, so the inventory was not read.",
    "closed": "Warframe closed before the inventory could be read.",
    "failed": "Reading the inventory failed.",
}


def run(parent, what, then):
    """Start one of the readers as a process of its own, and call then(its result)."""
    process = QProcess(parent)

    def done(*_):
        try:
            result = json.loads(bytes(process.readAllStandardOutput()))
        except ValueError:
            result = {"error": "failed"}
        process.deleteLater()
        then(result)

    process.finished.connect(done)
    process.errorOccurred.connect(lambda error: done() if error == QProcess.ProcessError.FailedToStart else None)
    # The Windows build is one program; from source it is Python that has to be started.
    start = [] if getattr(sys, "frozen", False) else [str(Path(__file__).parents[2] / "bin" / "ducat")]
    process.start(sys.executable, [*start, *map(str, what)])


def stop_all(parent):
    """End the readers that still run, before Ducat closes. Nobody is told their result."""
    for process in parent.findChildren(QProcess):
        process.blockSignals(True)
        process.kill()
        process.waitForFinished(1000)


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

    def stop(self):
        self.cancel()
        stop_all(self)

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
        run(self, [memory.READ, pid, "--size", self._sync.size], self._done)
        self.changed.emit()

    def _done(self, result):
        self.busy = False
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


class ScoreReader(QObject):
    """Reads the score screen while it is open. accept(event, screens) says whether the right one was among them."""

    def __init__(self, accept, parent=None):
        super().__init__(parent)
        self.accept = accept
        self._event = None
        self._attempt = 0
        self._busy = False
        self._name = 0  # where the screen's script was last time, which saves half of the search
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start)

    def request(self, event):
        if time.time() - event.time < RECENT:
            self._event, self._attempt = event, 0
            self._timer.start(SCORE_DELAYS[0])

    def cancel(self):
        self._timer.stop()
        self._event = None

    def stop(self):
        self.cancel()
        stop_all(self)

    def _start(self):
        pid = find_game()
        if self._busy or not self._event or not pid:
            return
        self._busy, event = True, self._event
        run(self, [scores.READ, pid, "--name", self._name], lambda result: self._done(event, result))

    def _done(self, event, result):
        self._busy = False
        self._name = result.get("name", self._name)
        if event is not self._event:
            if self._event and not self._timer.isActive():
                self._start()
        elif "screens" in result and self.accept(event, result["screens"]):
            self._event = None
        elif result.get("error") != "permission" and self._attempt + 1 < len(SCORE_DELAYS):
            self._attempt += 1
            self._timer.start(SCORE_DELAYS[self._attempt] - SCORE_DELAYS[self._attempt - 1])
        else:
            self._event = None  # the player can open the screen again from the menu
