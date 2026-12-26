import gzip
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ducat.game import keeper
from ducat.game.log import LogTail, read_log

from .test_log import HEADER

FIRST = (HEADER + "\n1.0 Sys [Info]: one\n").encode()
OTHER = FIRST.replace(b"11:11:39", b"12:22:22")


class Jobs:
    """Runs jobs at once, or holds them back until told."""

    def __init__(self):
        self.held, self.hold = [], False

    def run(self, work, then):
        if self.hold:
            self.held.append((work, then))
        else:
            work()
            then(None, None)

    def release(self):
        self.hold = False
        while self.held:
            work, then = self.held.pop(0)
            work()
            then(None, None)


class KeeperTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "logs"
        self.jobs = Jobs()

    def make(self, limit=10 ** 9):
        return keeper.Keeper(self.jobs, self.folder, limit)

    def kept(self):
        return [read_log(k.path) for k in keeper.kept_logs(self.folder)]

    def test_a_session_in_pieces(self):
        made = self.make()
        made.feed(FIRST, True)
        made.feed(b"2.0 Sys [Info]: two\n", False)
        self.assertEqual(self.kept(), [FIRST])  # small pieces wait for a while
        made.stop()
        self.assertEqual(self.kept(), [FIRST + b"2.0 Sys [Info]: two\n"])
        self.assertRegex(made.path.name, r"^EE-2026-12-24_\d\d-11-38\.log\.gz$")
        if os.name != "nt":
            self.assertEqual(made.path.stat().st_mode & 0o777, 0o600)

    def test_starting_again_adds_only_what_is_new(self):
        for data in (FIRST, FIRST + b"2.0 more\n", FIRST + b"2.0 more\n"):
            made = self.make()
            made.feed(data, True)
            made.stop()
        self.assertEqual(self.kept(), [FIRST + b"2.0 more\n"])

    def test_a_new_launch_gets_its_own_file(self):
        made = self.make()
        made.feed(FIRST, True)
        made.feed(b"the last words before a crash\n", False)
        made.feed(OTHER, True)
        made.stop()
        self.assertEqual(self.kept(), [OTHER, FIRST + b"the last words before a crash\n"])

    def test_batches_stay_in_order(self):
        made, self.jobs.hold = self.make(), True
        made.feed(FIRST, True)
        for i in range(3):
            made.feed(b"%d" % i * keeper.BATCH, False)
        self.assertEqual(len(self.jobs.held), 1)
        self.jobs.release()
        self.assertEqual(self.kept(), [FIRST + b"".join(b"%d" % i * keeper.BATCH for i in range(3))])

    def test_a_damaged_copy_is_replaced(self):
        made = self.make()
        made.feed(FIRST * 50, True)
        whole = made.path.read_bytes()
        made.path.write_bytes(whole[:len(whole) // 2])
        self.assertTrue((FIRST * 50).startswith(read_log(made.path)))
        again = self.make()
        again.feed(FIRST * 50, True)
        self.assertEqual(self.kept(), [FIRST * 50])

    def test_a_shorter_log_never_replaces_a_longer_copy(self):
        for data in (FIRST * 3, FIRST):
            self.make().feed(data, True)
        self.assertEqual(self.kept(), [FIRST * 3])

    def test_without_a_start_nothing_is_kept(self):
        made = self.make()
        made.feed(b"somewhere in the middle\n", False)
        self.assertEqual(made._buffer, [])
        made.feed(b"no header\n" * 20_000, True)
        made.feed(b"more\n", False)
        self.assertEqual(made._buffer, [])
        made.stop()
        self.assertFalse(self.folder.exists())

    def test_the_header_may_come_later(self):
        made = self.make()
        made.feed(FIRST[:40], True)
        made.feed(FIRST[40:], False)
        self.assertEqual(self.kept(), [FIRST])

    def test_the_oldest_go_first(self):
        self.folder.mkdir()
        for day in (1, 2, 3):
            (self.folder / f"EE-2026-01-0{day}_10-00-00.log.gz").write_bytes(gzip.compress(os.urandom(1000)))
        (self.folder / "mine.log.gz").write_bytes(b"x" * 5000)
        keeper.prune(self.folder, 2500)
        self.assertEqual(sorted(p.name[:13] for p in self.folder.iterdir()),
                         ["EE-2026-01-02", "EE-2026-01-03", "mine.log.gz"])
        keeper.prune(self.folder, 1)  # the newest stays, whatever its size
        self.assertEqual([k.path.name[:13] for k in keeper.kept_logs(self.folder)], ["EE-2026-01-03"])

    def test_tail_reports_a_new_log(self):
        self.folder.mkdir()
        path = self.folder / "EE.log"
        path.write_bytes(FIRST)
        tail = LogTail(path)
        self.assertEqual((tail.read(), tail.restarted), (FIRST, True))
        path.write_bytes(b"short\n")
        self.assertEqual((tail.read(), tail.restarted), (b"short\n", True))
        self.assertEqual((tail.read(), tail.restarted), (b"", False))
        # At launch the log is empty for a moment. What comes next still begins a new one.
        path.write_bytes(b"")
        self.assertEqual((tail.read(), tail.restarted), (b"", True))
        path.write_bytes(b"new\n")
        self.assertEqual((tail.read(), tail.restarted), (b"new\n", True))
        with path.open("ab") as f:
            f.write(b"more\n")
        self.assertEqual((tail.read(), tail.restarted), (b"more\n", False))


if __name__ == "__main__":
    unittest.main()
