import json
import subprocess
import sys
import unittest

from ducat.game import memory

# A stand-in for the game: holds inventories in memory and waits. The prctl call lets any
# process of this user read it, as Steam's container does for the real game.
HOLDER = """
import ctypes, sys
ctypes.CDLL(None).prctl(0x59616d61, ctypes.c_ulong(-1), 0, 0, 0)
blobs = [bytearray(b) for b in sys.stdin.buffer.read().split(b"\\0SPLIT\\0")]
keep = [bytearray(3 << 20) + b + bytearray(3 << 20) for b in blobs]
print("ready", flush=True)
sys.stdin.close()
import time; time.sleep(30)
"""


def document(sync, relics, **more):
    return json.dumps({
        "SubscribedToEmails": 0, "LastInventorySync": {"$oid": f"{sync:08x}" + "0" * 16},
        "Suits": [{"ItemType": "/Lotus/Powersuits/Volt/VoltPrime", "XP": 900000}],
        "MiscItems": [{"ItemType": "/Lotus/Relic", "ItemCount": relics}],
        "XPInfo": [{"ItemType": "/Lotus/Powersuits/Volt/VoltPrime", "XP": 900000}],
        "Recipes": [{"ItemType": "/Lotus/Print", "ItemCount": 1}],
        "Upgrades": [{"ItemType": "/Lotus/Mod", "UpgradeFingerprint": "{\"lvl\":5}"}],
        "Note": "braces } in { text é", **more}, ensure_ascii=False).encode()


class MemoryTest(unittest.TestCase):
    def hold(self, *blobs):
        process = subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        process.stdin.write(b"\0SPLIT\0".join(blobs))
        process.stdin.close()
        process.stdout.readline()
        return process.pid

    def test_exact_size_wins(self):
        old, new = document(1000, 3), document(2000, 44)
        found = memory.read_inventory(self.hold(old, new), len(new))
        self.assertEqual((found["stacks"]["/Lotus/Relic"], found["exact"], found["synced"]), (44, True, 2000))
        self.assertEqual(found["upgrades"], {"/Lotus/Mod": {"5": 1}})

    def test_newest_without_a_size(self):
        found = memory.read_inventory(self.hold(document(2000, 4), document(1000, 3)))
        self.assertEqual((found["stacks"]["/Lotus/Relic"], found["exact"]), (4, False))

    def test_damaged_copies_are_skipped(self):
        whole = document(1000, 3)
        with self.assertRaises(memory.ReadError) as caught:
            memory.read_inventory(self.hold(whole[:len(whole) // 2]))
        self.assertEqual(caught.exception.args[0], "not-found")

    def test_overwritten_first_bytes(self):
        found = memory.read_inventory(self.hold(b"\x01" + document(1000, 7)[1:]))
        self.assertEqual(found["stacks"]["/Lotus/Relic"], 7)

    def test_marker_across_a_chunk_border(self):
        chunk = memory.CHUNK
        self.addCleanup(setattr, memory, "CHUNK", chunk)
        memory.CHUNK = 4099
        found = memory.read_inventory(self.hold(document(1000, 9)))
        self.assertEqual(found["stacks"]["/Lotus/Relic"], 9)

    def test_nothing_private_is_kept(self):
        blob = document(1000, 3, Email="someone@example.org", Nonce=12345, AccountId="abc")
        text = json.dumps(memory.read_inventory(self.hold(blob), len(blob)))
        for word in ("someone", "Nonce", "12345", "abc"):
            self.assertNotIn(word, text)

    def test_closed_game(self):
        with self.assertRaises(memory.ReadError):
            memory.read_inventory(2 ** 22 + 1)


if __name__ == "__main__":
    unittest.main()
