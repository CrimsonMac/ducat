"""The part that differs between Linux and Windows, on whichever this runs."""

import ctypes
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ducat import system
from ducat.game import memory, watch

WINDOWS = sys.platform == "win32"


class SystemTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_newest_log_wins(self):
        logs = [self.folder / name for name in ("a.log", "b.log", "missing.log")]
        for age, log in enumerate(logs[:2]):
            log.write_bytes(b"x")
            os.utime(log, (1000 - age, 1000 - age))
        with mock.patch.object(watch, "find_logs", lambda: logs):
            self.assertEqual(watch.find_log(), logs[0])
            self.assertEqual(watch.find_log(str(logs[1])), logs[1])
            self.assertIsNone(watch.find_log(str(logs[2])))

    def test_own_memory(self):
        text = bytearray(b"found it: " + os.urandom(1 << 16))
        address = ctypes.addressof(ctypes.c_char.from_buffer(text))
        found = system.Memory(os.getpid())
        self.addCleanup(found.close)
        self.assertTrue(found.regions)
        self.assertTrue(all(start < end for start, end in found.regions))
        self.assertTrue(any(start <= address and address + len(text) <= end for start, end in found.regions))
        self.assertEqual(memory.read(found, address, len(text)), text)
        buffer = bytearray(8)
        with memoryview(buffer)[:] as view:
            self.assertEqual(found.read_into(view, 16), 0)  # never mapped

    def test_start_at_login(self):
        module = sys.modules[system.set_autostart.__module__]
        with mock.patch.object(module, "APP_NAME", "DucatTest"), \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.folder)}):
            self.assertFalse(system.autostart_enabled())
            system.set_autostart(True)
            self.addCleanup(system.set_autostart, False)
            self.assertTrue(system.autostart_enabled())
            for _ in range(2):
                system.set_autostart(False)
            self.assertFalse(system.autostart_enabled())

    def test_reader_process(self):
        start = Path(__file__).parents[1] / "bin" / "ducat"
        done = subprocess.run([sys.executable, start, memory.READ, str(2 ** 22 + 4)], capture_output=True, timeout=30)
        self.assertIn(b'"error":"closed"', done.stdout)
        # It has to stay light, so no Qt.
        code = "import sys, ducat.start; print(any(m.startswith('PyQt6') for m in sys.modules))"
        done = subprocess.run([sys.executable, "-c", code], capture_output=True,
                              timeout=30, cwd=start.parents[1])
        self.assertEqual(done.stdout.strip(), b"False")

    @unittest.skipUnless(WINDOWS, "Windows only")
    def test_process_list(self):
        self.assertIsNone(system.find_game("no such program.exe"))
        # The newest of the running ones, which is the one started here.
        name = Path(getattr(sys, "_base_executable", sys.executable)).name.lower()
        child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        self.addCleanup(child.communicate, b"\n")
        self.assertTrue(system.find_game(name))

    @unittest.skipIf(WINDOWS, "Linux only")
    def test_steam_libraries(self):
        from ducat.system import linux
        games = self.folder / "games"
        for path in (self.folder / "Steam/steamapps", games / "steamapps/compatdata/230410"):
            path.mkdir(parents=True)
        (self.folder / "Steam/steamapps/libraryfolders.vdf").write_text(f'"0" {{ "path"  "{games}" }}')
        self.assertEqual(linux.steam_libraries([str(self.folder / "Steam"), "/nowhere"]),
                         [(self.folder / "Steam/steamapps").resolve(), (games / "steamapps").resolve()])


if __name__ == "__main__":
    unittest.main()
