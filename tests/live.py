"""Downloads everything Ducat uses and checks that it still makes sense: python -m tests.live

Not a unit test, because it needs the network and depends on what others publish.
"""

import tempfile
from pathlib import Path

from ducat import paths
from ducat.data import arsenal, catalog, fetch, prices, world


def main():
    with tempfile.TemporaryDirectory() as folder:
        for module in (paths, fetch, catalog, prices, arsenal):
            module.CACHE_DIR = Path(folder)
        items, sold, mods, now = catalog.load(), prices.load(), arsenal.load(), world.load()
        serration = next(path for path, mod in mods.mods.items() if mod["n"] == "Serration")
        checks = {
            "items": len(items.items) > 5000, "relics": len(items.relics) > 1000, "relic drops": len(items.drops) > 20,
            "sets": len(items.sets) > 100, "mission nodes": len(items.nodes) > 200, "Nightwave tasks": len(items.acts) > 50,
            "days of prices": len(sold.days) >= 5, "a price": sold.price("Serration", "0") > 0,
            "weapons": len(mods.weapons) > 400, "mods": len(mods.mods) > 200, "Rivens": len(mods.rivens) == 4,
            "Serration": mods.mods[serration]["fx"] == [["damage", 1.65, False]],
            "fissures": len(now.fissures) > 5, "sortie": bool(now.sortie),
        }
    for name, fine in checks.items():
        print("ok     " if fine else "BROKEN ", name)
    raise SystemExit(not all(checks.values()))


if __name__ == "__main__":
    main()
