import os
import tempfile
import threading
import unittest
from pathlib import Path

from ducat.paths import write_file


class WriteTest(unittest.TestCase):
    def test_writers_at_the_same_time(self):
        with tempfile.TemporaryDirectory() as folder:
            path, errors = Path(folder) / "a" / "data.json", []

            def write(letter):
                try:
                    for _ in range(50):
                        write_file(path, letter * 5000)
                except OSError as error:
                    errors.append(error)

            threads = [threading.Thread(target=write, args=(x,)) for x in (b"a", b"b", b"c")]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            self.assertEqual(len(set(path.read_bytes())), 1)
            self.assertEqual(len(list(path.parent.iterdir())), 1)
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
