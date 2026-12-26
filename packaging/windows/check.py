"""Tries the finished Windows build: python packaging/windows/check.py dist/Ducat/Ducat.exe [screenshot.png]

It reads an inventory from a stand-in for the game, opens the window, and closes it from outside.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2]))

from ducat.game.memory import READ  # noqa: E402
from tests.test_memory import HOLDER, document  # noqa: E402

PICTURE = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$area = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$picture = New-Object System.Drawing.Bitmap $area.Width, $area.Height
[System.Drawing.Graphics]::FromImage($picture).CopyFromScreen(0, 0, 0, 0, $picture.Size)
$picture.Save('{}')
"""


def read(program):
    blob = document(1000, 7)
    game = subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        game.stdin.write(blob)
        game.stdin.close()
        game.stdout.readline()
        done = subprocess.run([program, READ, str(game.pid), "--size", str(len(blob))], capture_output=True, timeout=60)
    finally:
        game.kill()
    found = json.loads(done.stdout)
    assert found.get("exact") and found["stacks"]["/Lotus/Relic"] == 7, found
    print("inventory read in", found["took"], "s")


def window(program, picture):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        places = {name: str(Path(folder) / name) for name in ("APPDATA", "LOCALAPPDATA")}
        log = Path(places["LOCALAPPDATA"], "Warframe", "EE.log")
        log.parent.mkdir(parents=True)
        log.write_bytes(b"0.1 Sys [Diag]: Current time: Thu Dec 24 13:11:39 2026 [UTC: Thu Dec 24 11:11:39 2026]\r\n")
        began = time.monotonic()
        running = subprocess.Popen([program], env={**os.environ, **places})
        try:
            data = Path(places["LOCALAPPDATA"], "Ducat")
            while not list(data.glob("logs/*.gz")) and time.monotonic() - began < 60:
                time.sleep(0.1)
            assert list(data.glob("logs/*.gz")), "it did not pick up the log"
            print(f"started in {time.monotonic() - began:.1f} s")
            time.sleep(20)  # the first download of item data and prices
            assert running.poll() is None, f"it ended with code {running.returncode}"
            if picture:
                subprocess.run(["powershell", "-NoProfile", "-Command", PICTURE.replace("{}", picture)], check=True)
            subprocess.run([program, "--quit"], timeout=30, check=True)
            assert running.wait(10) == 0
            print("closed; files:", sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*")
                                           if p.is_file() and "export" not in p.parts))
        finally:
            running.kill()


if __name__ == "__main__":
    exe = str(Path(sys.argv[1]).resolve())
    read(exe)
    window(exe, sys.argv[2] if len(sys.argv) > 2 else "")
