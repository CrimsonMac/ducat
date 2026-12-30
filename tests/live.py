"""Downloads everything Ducat uses and checks that it still makes sense: python -m tests.live

Not a unit test, because it needs the network and depends on what others publish.
Digital Extremes turns away some servers, GitHub's among them. That is shown, but
does not count as broken.
"""

import tempfile
from pathlib import Path

from ducat.data import armory, arsenal, baro, catalog, fetch, frames, prices, world


def items():
    data = catalog.load()
    return {"items": len(data.items) > 5000, "relics": len(data.relics) > 1000, "relic drops": len(data.drops) > 20,
            "sets": len(data.sets) > 100, "mission nodes": len(data.nodes) > 200, "Nightwave tasks": len(data.acts) > 50,
            "Rivens": len(data.rivens) == 7 and all(line for tags in data.rivens.values() for _, line, _, _ in tags.values()),
            "Riven challenges": len(data.riven_tasks) > 40 and all(map(all, data.riven_tasks.values()))}


def sales():
    data = prices.load()
    return {"days of prices": len(data.days) >= 5, "a price": data.price("Serration", "0") > 0}


def weapons():
    data = arsenal.load()
    serration = [mod["fx"] for mod in data.mods.values() if mod["n"] == "Serration"]
    return {"weapons": len(data.weapons) > 400, "mods": len(data.mods) > 200, "Rivens": len(data.rivens) == 4,
            "new weapons": any(weapon["n"] == "Vondar" and "Shotgun" in weapon["fits"] for weapon in data.weapons.values()),
            "Serration": serration == [[["damage", 1.65, False]]]}


def warframes():
    data = frames.load()
    volt = next(path for path, frame in data.frames.items() if frame["n"] == "Volt Prime")
    vitality = [data.lines(path, 10) for path, card in data.cards.items() if card["n"] == "Vitality"]
    return {"Warframes": len(data.frames) > 110, "cards": len(data.cards) > 1500, "sets": len(data.sets) > 15,
            "Volt Prime": data.at_30(volt) == [370, 555, 135, 300], "Vitality": ["+100% Health"] in vitality,
            "abilities": sum(cost is not None for _, cost in data.abilities.values()) > 250}


def details():
    data = armory.load()
    burston = data.incarnon("Burston Prime")
    return {"guns": len(data.guns) > 300, "stances": len(data.stances) > 80, "Incarnon weapons": len(data.incarnons) > 90,
            "evolutions": [len(tier) for tier in burston["tiers"]] == [1, 2, 3, 3]}


def visits():
    data = baro.load()
    return {"Baro's visits": len(data.days) > 300, "his wares": len(data.items) > 400}


def missions():
    data = world.load()
    return {"fissures": len(data.fissures) > 5, "sortie": bool(data.sortie)}


def main():
    broken = False
    with tempfile.TemporaryDirectory() as folder:
        for module in (fetch, catalog, prices, arsenal, frames):
            module.CACHE_DIR = Path(folder)
        for source, theirs in ((items, False), (sales, False), (visits, False), (details, False), (weapons, True), (warframes, True), (missions, True)):
            try:
                results = source()
            except fetch.Offline as error:
                broken |= not theirs
                print("skipped" if theirs else "BROKEN ", source.__name__, "-", error)
                continue
            for name, fine in results.items():
                broken |= not fine
                print("ok     " if fine else "BROKEN ", name)
    raise SystemExit(broken)


if __name__ == "__main__":
    main()
