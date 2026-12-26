"""Wakes up when the game writes to its log, and reports what happened."""

from pathlib import Path

from PyQt6.QtCore import QFileSystemWatcher, QObject, QTimer, pyqtSignal

from ..system import WATCH_BY_TIME, find_logs
from .log import LogParser, LogTail

SETTLE = 400  # the game writes in bursts
LOOK = 2000  # where changes are not reported


def find_log(chosen=""):
    """The chosen EE.log, or the one written most recently. None when there is none."""
    if chosen:
        path = Path(chosen).expanduser()
        return path if path.is_file() else None
    logs = [log for log in find_logs() if log.is_file()]
    return max(logs, key=lambda log: log.stat().st_mtime, default=None)


class LogWatcher(QObject):
    events = pyqtSignal(list)
    grew = pyqtSignal()
    raw = pyqtSignal(object, bool)  # the bytes behind it, and whether they begin a new log

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = None
        self.parser = LogParser()
        self._empty = False
        self._files = QFileSystemWatcher(self)
        self._files.fileChanged.connect(self._wake)
        self._files.directoryChanged.connect(self._wake)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE)
        self._settle.timeout.connect(self._read)
        self._look = QTimer(self)
        self._look.setInterval(LOOK)
        self._look.timeout.connect(self._read)

    def open(self, chosen=""):
        """Follow the chosen log, or the one the game used last."""
        watched = self._files.files() + self._files.directories()
        if watched:
            self._files.removePaths(watched)
        self._settle.stop()
        self.path = find_log(chosen)
        if self.path:
            self.parser, self._tail = LogParser(), LogTail(self.path)
            # The folder too: a new launch may replace the file.
            self._files.addPaths([str(self.path), str(Path(self.path).parent)])
            self._read()
            if WATCH_BY_TIME:
                self._look.start()
        else:
            self._look.stop()
        return self.path

    def _wake(self):
        if not self._settle.isActive():
            self._settle.start()

    def _read(self):
        if str(self.path) not in self._files.files() and Path(self.path).exists():
            self._files.addPath(str(self.path))
        data = self._tail.read()
        if data:
            self.raw.emit(data, self._tail.restarted)
        found = [event for line in self._tail.split(data) for event in self.parser.feed(line)]
        if found:
            self.events.emit(found)
        # A log that was emptied is worth telling once.
        if data or self._tail.restarted and not self._empty:
            self.grew.emit()
        self._empty = not data and (self._tail.restarted or self._empty)
