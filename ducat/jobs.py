"""Work that would hold up the window, done on another thread."""

import sys

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class _Job(QRunnable):
    class Signals(QObject):
        done = pyqtSignal(object, object)

    def __init__(self, work):
        super().__init__()
        self.setAutoDelete(False)
        self.work = work
        self.signals = _Job.Signals()

    def run(self):
        try:
            result, error = self.work(), None
        except Exception as caught:  # handed to `then`, whatever it was
            result, error = None, caught
            print(f"ducat: {caught!r}", file=sys.stderr)
        self.signals.done.emit(result, error)


class Jobs(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        self._running = set()

    def run(self, work, then):
        """Call work() on a thread, then then(result, error) on this one."""
        job = _Job(work)

        def finished(result, error):
            self._running.discard(job)
            then(result, error)

        job.signals.done.connect(finished)
        self._running.add(job)
        self._pool.start(job)

    def stop(self):
        for job in self._running:
            job.signals.done.disconnect()
        self._pool.waitForDone(3000)
