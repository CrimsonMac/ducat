"""Wakes up when the game writes to its log, and reports what happened."""

from pathlib import Path

from PyQt6.QtCore import QFileSystemWatcher, QObject, QTimer, pyqtSignal

from .locate import find_log
from .log import LogParser, LogTail

SETTLE = 400  # the game writes in bursts


class LogWatcher(QObject):
    events = pyqtSignal(list)
    grew = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.path = None
        self._files = QFileSystemWatcher(self)
        self._files.fileChanged.connect(self._wake)
        self._files.directoryChanged.connect(self._wake)
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(SETTLE)
        self._settle.timeout.connect(self._read)

    def open(self, chosen=""):
        """Follow the chosen log, or the one the game used last."""
        watched = self._files.files() + self._files.directories()
        if watched:
            self._files.removePaths(watched)
        self._settle.stop()
        self.path = find_log(chosen)
        if self.path:
            self._parser, self._tail = LogParser(), LogTail(self.path)
            # The folder too: a new launch may replace the file.
            self._files.addPaths([str(self.path), str(Path(self.path).parent)])
            self._read()
        return self.path

    def _wake(self):
        if not self._settle.isActive():
            self._settle.start()

    def _read(self):
        if str(self.path) not in self._files.files() and Path(self.path).exists():
            self._files.addPath(str(self.path))
        found = [event for line in self._tail.lines() for event in self._parser.feed(line)]
        if found:
            self.events.emit(found)
        self.grew.emit()
