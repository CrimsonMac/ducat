"""Keeps compressed copies of the game's logs, which the game erases at every launch.

It is handed the bytes Ducat reads anyway, so the last lines before a crash or a
relaunch are kept too. Each batch is added to the file as a gzip member of its own.

The log as it was after an Arbitration is saved apart from these, and never deleted.
"""

import gzip
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .log import LogParser, read_log

NAME = "EE-%Y-%m-%d_%H-%M-%S"
KEPT = re.compile(r"(EE-\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)\.log\.gz")
ARBITRATION = re.compile(r"(EE-\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)_Arbitration_(.+)\.log\.gz")
BATCH = 1 << 20
BINARY = getattr(os, "O_BINARY", 0)  # Windows would change the line endings
WAIT = 60_000
HEAD = 1 << 16  # bytes in which the start of the session is written


@dataclass
class KeptLog:
    path: Path
    started: float  # the session, or the Arbitration
    size: int
    place: str = ""  # of the Arbitration


def kept_logs(folder, names=KEPT):
    """Newest first."""
    found = []
    for path in Path(folder).glob("EE-*.log.gz"):
        name = names.fullmatch(path.name)
        if name:
            found.append(KeptLog(path, time.mktime(time.strptime(name[1], NAME)), path.stat().st_size, *name.groups()[1:]))
    return sorted(found, key=lambda k: -k.started)


def create(path):
    """Open a file for writing that only the user can read: logs name other players."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return os.open(path, os.O_WRONLY | os.O_CREAT | BINARY, 0o600)


def compress(source, target):
    """Write a compressed copy of a log, which can be too large to hold in memory."""
    part = target.with_name(target.name + ".part")
    try:
        with open(source, "rb") as log, open(create(part), "wb") as f:
            f.truncate()
            with gzip.GzipFile(target.name[:-3], "wb", 6, f) as packed:
                shutil.copyfileobj(log, packed, BATCH)
        os.replace(part, target)
    finally:
        part.unlink(missing_ok=True)


def store(path, data, whole):
    """Add data to a kept log. `whole`: it is the log from its first byte, of which some may be kept already."""
    mode = "ab"
    if whole:
        kept = read_log(path) if path.exists() else b""
        if len(kept) > len(data) and kept.startswith(data):
            return
        # Not the same log, or not readable to the end: start over.
        if kept and data.startswith(kept) and sound(path):
            data = data[len(kept):]
        else:
            mode = "wb"
    if data:
        with open(create(path), mode) as f:
            if mode == "wb":
                f.truncate()
            f.write(gzip.compress(data, 6))


def sound(path):
    try:
        with gzip.open(path) as f:
            while f.read(1 << 20):
                pass
        return True
    except (OSError, EOFError):
        return False


def prune(folder, limit):
    """Delete the oldest logs over the size limit, but never the newest one."""
    total = 0
    for i, kept in enumerate(kept_logs(folder)):
        total += kept.size
        if i and total > limit:
            kept.path.unlink(missing_ok=True)


class Keeper(QObject):
    changed = pyqtSignal()

    def __init__(self, jobs, folder, limit, parent=None):
        super().__init__(parent)
        self.jobs, self.folder, self.limit = jobs, Path(folder), limit
        self.path = None  # of the log being written now; None before one begins
        self._whole = False
        self._buffer = []
        self._waiting = []  # finished batches: (path, bytes, whole)
        self._busy = False
        self._saving = set()  # Arbitrations being saved
        self._timer = QTimer(self, singleShot=True, interval=WAIT)
        self._timer.timeout.connect(self._flush)

    def feed(self, data, restarted):
        if restarted:
            self.finish()
            self._whole = True
        if self.path is None and not self._whole:
            return  # neither the start of a log nor the rest of a known one
        self._buffer.append(data)
        if self.path is None:
            start = b"".join(self._buffer)
            self.path = self._name(start)
            if self.path is None:
                if len(start) > HEAD:  # not a log that says when it began
                    self._buffer, self._whole = [], False
                return
        if self._whole or sum(map(len, self._buffer)) >= BATCH:
            self._flush()
        elif not self._timer.isActive():
            self._timer.start()

    def finish(self):
        """Nothing more is coming for this log."""
        self._flush()
        self.path, self._buffer, self._whole = None, [], False

    def _name(self, data):
        """Named after the start of the session, which is in the first lines."""
        parser = LogParser()
        for line in data[:HEAD].split(b"\n")[:-1]:
            parser.feed(line)
        return self.folder / (time.strftime(NAME, time.localtime(parser.epoch)) + ".log.gz") if parser.epoch else None

    def _flush(self):
        self._timer.stop()
        if self.path is None or not self._buffer:
            return
        self._waiting.append((self.path, b"".join(self._buffer), self._whole))
        self._buffer, self._whole = [], False
        self._next()

    def _next(self):
        if self._busy or not self._waiting:
            return
        self._busy = True
        batch = self._waiting.pop(0)

        def work():
            store(*batch)
            prune(self.folder, self.limit)

        def done(_, error):
            self._busy = False
            self.changed.emit()
            self._next()

        self.jobs.run(work, done)

    @property
    def arbitrations(self):
        return self.folder / "arbitrations"

    def save_arbitration(self, log, name, started):
        """Keep the log as it is now, unless that was done for this mission already."""
        place = re.sub(r"[^\w-]+", "-", name.partition(" (")[0]).strip("-")
        target = self.arbitrations / f"{time.strftime(NAME, time.localtime(started))}_Arbitration_{place}.log.gz"
        if target in self._saving or target.exists():
            return

        def done(_, error):
            self._saving.discard(target)
            self.changed.emit()

        self._saving.add(target)
        self.jobs.run(lambda: compress(log, target), done)

    def stop(self):
        """Write what is left, right now. The job threads have finished by then."""
        self._busy = True  # keeps _flush from starting a job
        self._flush()
        for batch in self._waiting:
            store(*batch)
        self._waiting = []
