"""Builds the list of what Baro Ki'Teer brought on every visit: BARO_SOURCE=https://… python -m tools.baro_history baro.json

The source is an Orbiter server, which records his visits and knows the older ones from the
Warframe wiki. The result is published on the `data` branch, so Ducat only talks to GitHub.
"""

import csv
import io
import json
import os
import sys
import time

from ducat.data import catalog
from ducat.data.baro import FORMAT, STORE, key
from ducat.data.fetch import download


def table(name):
    status, body, _ = download(f"{os.environ['BARO_SOURCE'].rstrip('/')}/api/history/export/{name}")
    if status != 200:
        raise SystemExit(f"{name}: HTTP {status}")
    return list(csv.DictReader(io.StringIO(body.decode())))


def build(visits, offers, kinds, name):
    """`name` turns the path of an item into the name it has in the game."""
    day = {v["id"]: time.strftime("%Y-%m-%d", time.gmtime(int(v["activation"]))) for v in visits
           if int(v["activation"]) <= time.time()}
    days = sorted(set(day.values()))
    number = {d: i for i, d in enumerate(days)}
    items = {}
    for offer in offers:
        if offer["visit_id"] not in day:
            continue
        path = offer["unique_name"]
        shown = offer["item"] if path.startswith("wiki:") else name(path.replace(STORE, "/Lotus/", 1))
        entry = items.setdefault(key(shown), {"n": shown, "v": set()})
        entry["v"].add(number[day[offer["visit_id"]]])
        for field, column in (("d", "ducats"), ("c", "credits")):
            if offer[column]:
                entry[field] = int(float(offer[column]))
    for kind in kinds:
        entry = items.get(key(kind["name"]))
        if entry:
            entry["k"] = (kind["type"] or "Other").partition(" (")[0]
            if kind["evergreen"] == "1":
                entry["a"] = 1  # always in stock
    return {"format": FORMAT, "days": days,
            "items": {k: {**e, "v": sorted(e["v"])} for k, e in sorted(items.items())}}


def main():
    names = catalog.load()
    data = build(table("baro_visits"), table("baro_items"), table("baro_catalog"), names.name)
    if len(data["days"]) < 300 or len(data["items"]) < 400:
        raise SystemExit(f"too little to be right: {len(data['days'])} visits, {len(data['items'])} items")
    with open(sys.argv[1], "w", encoding="utf-8") as out:
        json.dump(data, out, separators=(",", ":"), ensure_ascii=False)
    print(len(data["days"]), "visits,", len(data["items"]), "items, last on", data["days"][-1])


if __name__ == "__main__":
    main()
