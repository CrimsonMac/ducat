import json
import struct
import unittest

from ducat.game import scores
from ducat.game.memory import ReadError

BASE = 0x10000


class Heap:
    """Memory laid out the way the game's scripts do it, as far as Ducat relies on that."""

    def __init__(self):
        self.data, self.texts = bytearray(64), {}

    regions = property(lambda self: [[BASE, BASE + len(self.data)]])

    def read_into(self, view, address):
        found = self.data[max(0, address - BASE):address - BASE + len(view)] if address >= BASE else b""
        view[:len(found)] = found
        return len(found)

    def add(self, data):
        address = BASE + len(self.data)
        self.data += data + bytes(-len(data) % 16)
        return address

    def text(self, text):
        if text not in self.texts:
            data = text.encode()
            self.texts[text] = self.add(struct.pack("<BBHIQII", 6, 4, 0, 0x8000, 0, 77, len(data)) + data + b"\0")
        return self.texts[text]

    def cell(self, value):
        if value is None:
            return bytes(16)
        if isinstance(value, bool):
            return struct.pack("<QII", value, 0, 1)
        if isinstance(value, (int, float)):
            return struct.pack("<fIII", value, 0x3FFF, 0, 3)
        if isinstance(value, str):
            return struct.pack("<QII", self.text(value), 0, 6)
        if isinstance(value, bytes):  # one of the game's own objects, holding a name
            if len(value) > 15:
                name = struct.pack("<QI", self.add(value + b"\0"), len(value)) + b"\1\0\0\xff"
            else:
                name = value + bytes(15 - len(value)) + bytes([15 - len(value)])
            return struct.pack("<QII", self.add(bytes([9]) + bytes(23) + name), 0, 9)
        return struct.pack("<QII", self.table(value), 0, 7)

    def table(self, value):
        listed = value if isinstance(value, list) else []
        entries = {} if listed else dict(value)
        size = max(1, len(entries)).__sub__(1).bit_length()
        array = self.add(b"".join(map(self.cell, listed))) if listed else 0
        cells = [self.cell(v) + self.cell(k)[:12] + struct.pack("<I", 6 | 5 << 4) for k, v in entries.items()]
        cells += [bytes(32)] * ((1 << size) - len(cells))
        node = self.add(b"".join(cells))
        return self.add(struct.pack("<BBBBBBBBIIQQQ", 7, 4, 0, 0, 0, 0, size, 0, len(listed), 0, 0, array, node))


def row(label, *values, ratio=False):
    return {"IsRatio": ratio, "Label": label, "Value": list(values), "BestValue": max(values)}


def screen(kills, names=(b"Me\xee\x80\x80", b"SomebodyWithALongName\xee\x80\x81")):
    menu = "/Lotus/Language/Menu/"
    return {
        "mGameData": True,
        "mStatTable": [row(menu + "MissionStats_DamageDealt", .25, .75, ratio=True), row(menu + "Profile_TotalKills", *kills),
                       row(menu + "MissionStats_FireAccuracy", .5, .125, ratio=True), row(menu + "SomethingNew", 1, 2)],
        "mPlayersForStats": list(names),
        "mSquadLoadoutsInfo": [
            {"Name": "SomebodyWithALongName\ue001", "LoadoutDesc": "MAG PRIME [30]\n\rAX-52 [0]\n\rGROWING POWER"},
            {"Name": "Me\ue000", "LoadoutDesc": "VOLT [12]"}],
        "mLocalPlayerKillPerTypeTable": [row("Lancer", 3), row("Butcher", kills[0] - 3)]}


class ScoresTest(unittest.TestCase):
    def test_a_squad(self):
        heap = Heap()
        heap.table(screen((40, 1200)))
        found = scores.read_scores(heap)
        self.assertEqual(found["screens"], [{
            "players": [{"name": "Me", "gear": [["VOLT", 12]], "dealt": .25, "kills": 40, "accuracy": .5},
                        {"name": "SomebodyWithALongName", "gear": [["MAG PRIME", 30], ["AX-52", 0]], "dealt": .75,
                         "kills": 1200, "accuracy": .125}],
            "kinds": [["Butcher", 37], ["Lancer", 3]]}])
        json.dumps(found)
        self.assertEqual(scores.read_scores(heap, found["name"]), found)
        self.assertEqual(scores.read_scores(heap, BASE + 8), found)  # the text has moved

    def test_an_earlier_screen_that_lingers(self):
        heap = Heap()
        heap.table(screen((5, 6)))
        heap.add(bytes(scores.AROUND * scores.ENTRY))
        heap.table(screen((40, 1200)))
        self.assertEqual([s["players"][0]["kills"] for s in scores.read_scores(heap)["screens"]], [5, 40])

    def test_alone(self):
        heap, alone = Heap(), screen((40,), names=(b"Me",))
        del alone["mSquadLoadoutsInfo"], alone["mLocalPlayerKillPerTypeTable"]
        heap.table(alone)
        self.assertEqual(scores.read_scores(heap)["screens"],
                         [{"players": [{"name": "Me", "gear": [], "dealt": .25, "kills": 40, "accuracy": .5}], "kinds": []}])

    def test_nothing_there(self):
        empty, closed, damaged = Heap(), Heap(), Heap()
        closed.table({"mStatTable": True, "mPlayersForStats": None})
        damaged.table({**screen((1, 2)), "mPlayersForStats": True})
        for heap in (empty, closed, damaged):
            with self.assertRaises(ReadError) as caught:
                scores.read_scores(heap)
            self.assertEqual(caught.exception.args[0], "not-found")

    def test_nonsense_addresses(self):
        heap = Heap()
        scripts = scores.Scripts(heap)
        for address in (0, 5, BASE - 8, BASE + len(heap.data), 2 ** 63 + 1, 2 ** 64 - 8):
            self.assertIsNone(scripts.text(address))
            self.assertEqual(scripts.table(scores.Ref(scores.TABLE, address)), {})
            self.assertEqual(scripts.name_of(scores.Ref(scores.OBJECT, address)), "")


if __name__ == "__main__":
    unittest.main()
