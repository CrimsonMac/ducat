"""Item, recipe and relic data, condensed from the public game export.

The export is 10 MB of JSON, most of it unused here. It is boiled down once per
game update to one small file, which is all that is loaded afterwards. It can be
weeks behind the game, so what it lacks is filled in from Warframe's own export,
which is always current but says less.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor

from ..paths import CACHE_DIR, write_file
from .fetch import Offline, cached
from .official import parts, published

EXPORT = "https://raw.githubusercontent.com/calamity-inc/warframe-public-export-plus/senpai/"
MARKET_ITEMS = "https://api.warframe.market/v2/items"
FILES = ("dict.en", "ExportRecipes", "ExportWeapons", "ExportWarframes", "ExportSentinels",
         "ExportResources", "ExportRelics", "ExportRewards", "ExportUpgrades", "ExportArcanes",
         "ExportRegions", "ExportNightwave", "ExportCustoms", "ExportFlavour", "ExportGear", "ExportKeys")
# Only their names are used, for things that are neither gear nor resources.
NAMED = ("ExportResources", "ExportCustoms", "ExportFlavour", "ExportGear", "ExportKeys")
# The same in Warframe's own export
OWN = ("ExportResources", "ExportWeapons", "ExportWarframes", "ExportSentinels", "ExportUpgrades", "ExportRelicArcane",
       "ExportRecipes", "ExportCustoms", "ExportFlavour", "ExportGear", "ExportKeys", "ExportDrones", "ExportSortieRewards")
OWN_NAMED = ("ExportCustoms", "ExportFlavour", "ExportGear", "ExportKeys", "ExportDrones", "ExportOther", "ExportAvionics",
             "ExportRailjackWeapons", "ExportFocusUpgrades")
# Sold by Baro, and named nowhere.
NAMES = {"/Lotus/Types/BoosterPacks/BaroTreasureBox": "Void Surplus",
         "/Lotus/Types/Keys/MummyQuestKeyBlueprint": "Sands of Inaros Blueprint"}
DAY = 86400
FORMAT = 6

QUALITY = {"VPQ_BRONZE": "Intact", "VPQ_SILVER": "Exceptional", "VPQ_GOLD": "Flawless", "VPQ_PLATINUM": "Radiant"}
QUALITIES = {"Bronze": "VPQ_BRONZE", "Silver": "VPQ_SILVER", "Gold": "VPQ_GOLD", "Platinum": "VPQ_PLATINUM"}
MASTERABLE = {
    "Suits": "Warframe", "LongGuns": "Primary", "Pistols": "Secondary", "Melee": "Melee",
    "SpaceSuits": "Archwing", "SpaceGuns": "Archgun", "SpaceMelee": "Archmelee",
    "Sentinels": "Companion", "SentinelWeapons": "Companion weapon", "KubrowPets": "Companion",
    "MoaPets": "Companion", "MechSuits": "Necramech",
}
# Only one part of a modular weapon carries its mastery.
MASTERY_PARTS = {"LWPT_BLADE", "LWPT_GUN_BARREL", "LWPT_AMP_OCULUS", "LWPT_MOA_HEAD", "LWPT_ZANUKA_HEAD",
                 "LWPT_HB_DECK"}
# Warframe's own export does not say what is a part of a modular weapon, except by its folder.
MODULAR = re.compile(r"/(OperatorAmplifiers|InfKitGun|SUModular\w+|ModularMelee\w*)/")


def tidy(name, shortest=5):
    """Some names arrive in capitals; leave the others and short ones like AX-52 alone."""
    name = name.replace("<ARCHWING> ", "").strip()
    return name.title() if name.isupper() and len(name) >= shortest else name


def spelled(path):
    """A readable stand-in for an item the export does not know yet."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", path.rpartition("/")[2])


def fill_in(raw, own):
    """Add what only Warframe's own export has. Its entries hold their name itself instead of a key for it."""
    text = raw["dict.en"]

    def add(source, entry, **more):
        path = entry["uniqueName"]
        if path not in raw[source]:
            if entry.get("name"):
                text[entry["name"]] = entry["name"]
            raw[source][path] = {**entry, **more}

    for source in ("ExportResources", "ExportSentinels", "ExportUpgrades", "ExportWarframes"):
        for entry in own.get(source, ()):
            add(source, entry)
    for entry in own.get("ExportWeapons", ()):
        add("ExportWeapons", entry, **({"partType": "?"} if MODULAR.search(entry["uniqueName"]) else {}))
    for entry in own.get("ExportRecipes", ()):
        add("ExportRecipes", entry)
    for source in OWN_NAMED:
        for entry in own.get(source, ()):
            add(source if source in NAMED else "ExportGear", entry)
    vaulted = {entry["i18n"]["en"]["name"]: entry.get("vaulted") for entry in raw["market"]["data"]}
    for entry in own.get("ExportRelicArcane", ()):
        path, rewards = entry["uniqueName"], entry.get("relicRewards")
        if not rewards:
            add("ExportArcanes", entry)
            continue
        quality = next((code for end, code in QUALITIES.items() if path.endswith(end)), None)
        era, _, name = entry["name"].removesuffix(" Relic").partition(" ")
        if quality and name and path not in raw["ExportRelics"]:
            raw["ExportRelics"][path] = {"era": era, "category": name, "quality": quality, "rewardManifest": path,
                                         "vaultedAt": vaulted.get(entry["name"])}
            raw["ExportRewards"][path] = [[{"type": r["rewardName"], "itemCount": r.get("itemCount", 1), "rarity": r["rarity"]}
                                           for r in rewards]]


def without_codes(text):
    return " ".join(re.sub(r"<\w+>", "", text).split())


def read_rivens(upgrades, text):
    """({kind of Riven: {stat: [base value, its line on the card, start of a name, end of a name]}},
    {challenge or condition: [its text, its text when once is enough]})"""
    stats, tasks = {}, {}
    for path, r in upgrades.items():
        if not r.get("availableChallenges"):
            continue  # the random bonus of a Kuva or Tenet weapon is stored in the same way
        for entry in r.get("upgradeEntries") or ():
            values = entry.get("upgradeValues")
            if values:
                line = without_codes(text.get(values[0].get("locTag"), "")).replace("|STAT1|", "|val|")
                base = values[0]["value"] * (-1 if values[0].get("reverseValueSymbol") else 1)
                stats.setdefault(path, {})[entry["tag"]] = [
                    base, line, text.get(entry.get("prefixTag"), ""), text.get(entry.get("suffixTag"), "")]
        for task in r.get("availableChallenges") or ():
            for e in (task, *task.get("complications", ())):
                many = without_codes(text.get(e.get("description"), ""))
                tasks[e["fullName"]] = [many, without_codes(text.get(e.get("singleDescription"), "")) or many]
    return stats, tasks


def condense(raw, own=None):
    if own:
        fill_in(raw, own)
    text = raw["dict.en"]
    items, recipes, relics = {}, {}, {}

    def add(path, name_key, kind, **more):
        name = tidy(text.get(name_key, ""))
        if name:
            items[path] = {"n": name, "k": kind, **{k: v for k, v in more.items() if v}}

    for path, r in raw["ExportResources"].items():
        if r.get("productCategory") == "ShipDecorations":
            continue
        add(path, r.get("name"), "Resource", d=r.get("primeSellingPrice"))
    for path, r in raw["ExportUpgrades"].items():
        add(path, r.get("name"), "Mod", top=r.get("fusionLimit"))
    for path, r in raw["ExportArcanes"].items():
        add(path, r.get("name"), "Arcane", top=len(r.get("levelStats") or [0]) - 1)
    for source in ("ExportWeapons", "ExportWarframes", "ExportSentinels"):
        for path, r in raw[source].items():
            category, part = r.get("productCategory"), r.get("partType")
            kind = MASTERABLE.get(category)
            counts = kind and (part in MASTERY_PARTS if part else not r.get("excludeFromCodex"))
            if part:
                kind = "Weapon part"
            add(path, r.get("name"), kind or "Other", m=1 if counts else 0,
                cap=r.get("maxLevelCap"), mr=r.get("masteryReq"), d=r.get("primeSellingPrice"),
                frame=1 if source != "ExportWeapons" else 0, om=r.get("omegaAttenuation"))

    names = dict(NAMES)
    # Some Rivens name a weapon that is not in the game itself, only versions of it.
    wanted = {path for r in raw["ExportUpgrades"].values() for path in r.get("compatibleItems", ()) if path not in items}
    for path, r in raw["ExportWeapons"].items():
        base = r.get("parentName")
        if base in wanted and path in items:
            names[base] = min(names.get(base) or items[path]["n"], items[path]["n"], key=len)
    for source in NAMED:
        for path, r in raw[source].items():
            if path not in items and (name := tidy(text.get(r.get("name"), ""))):
                names[path] = name

    for path, r in raw["ExportRecipes"].items():
        recipes[path] = {
            "r": r["resultType"], "num": r.get("num", 1), "cr": r.get("buildPrice", 0),
            "t": r.get("buildTime", 0),
            "in": [[i["ItemType"], i["ItemCount"]] for i in r.get("ingredients", ())],
        }
        made = items[r["resultType"]]["n"] if r["resultType"] in items else names.get(r["resultType"])
        name = tidy(text.get(r.get("name"), "")) or (made and made + " Blueprint")
        if name:
            items[path] = {"n": name, "k": "Blueprint"}
            if r.get("primeSellingPrice"):
                items[path]["d"] = r["primeSellingPrice"]

    for path, r in raw["ExportRelics"].items():
        rewards = [[x["type"].replace("/Lotus/StoreItems/", "/Lotus/", 1), x.get("itemCount", 1), x["rarity"]]
                   for x in (raw["ExportRewards"].get(r["rewardManifest"]) or [[]])[0]]
        if not {x[2] for x in rewards} >= {"COMMON", "UNCOMMON", "RARE"}:
            continue
        name = f"{r['era']} {r['category']}"
        relics[path] = {"n": name, "era": r["era"], "q": QUALITY[r["quality"]],
                        "v": 1 if r.get("vaultedAt") else 0, "rw": rewards}
        items[path] = {"n": f"{name} Relic", "k": "Relic"}

    # warframe.market decides what can be traded, and its names are the price keys.
    sets = {}
    for entry in raw["market"]["data"]:
        path, name = entry["gameRef"], entry["i18n"]["en"]["name"]
        if "set" in entry.get("tags", ()):
            sets[path] = name
            continue
        item = items.setdefault(path, {"n": name, "k": "Other"})
        item["p"] = name
        if entry.get("ducats"):
            item["d"] = entry["ducats"]
        if "prime" in entry["tags"] and ("component" in entry["tags"] or "blueprint" in entry["tags"]):
            item["n"], item["k"] = name, "Prime part"
    for path, relic in relics.items():
        items[path]["p"] = f"{relic['n']} Relic"

    nodes = {}
    for node, r in raw["ExportRegions"].items():
        nodes[node] = [tidy(text.get(r.get("name"), node)), tidy(text.get(r.get("systemName"), "")),
                       tidy(text.get(r.get("missionName"), ""), 1)]
    drops = {}  # {relic: [[node, rotation, chance], ...]}
    for node, r in raw["ExportRegions"].items():
        for manifest in r.get("rewardManifests") or ():
            rotations = raw["ExportRewards"].get(manifest) or []
            for i, rotation in enumerate(rotations):
                for x in rotation:
                    path = x["type"].replace("/Lotus/StoreItems/", "/Lotus/", 1)
                    if path in relics and x.get("probability"):
                        drops.setdefault(path, []).append(
                            [node, "ABC"[i] if len(rotations) == 3 else "", round(x["probability"], 4)])
    acts = {}
    for path, r in raw["ExportNightwave"]["challenges"].items():
        about = re.sub(r"<\w+>", "", text.get(r.get("description"), "")).replace("|COUNT|", f"{r.get('required', 1):,}")
        acts[path] = [tidy(text.get(r.get("name"), "")) or spelled(path), about, r.get("standing", 0)]
    kinds = {r["missionType"]: tidy(text.get(r.get("missionName"), ""), 1)
             for r in raw["ExportRegions"].values() if r.get("missionType")}
    rivens, tasks = read_rivens(raw["ExportUpgrades"], text)
    return {"format": FORMAT, "rivens": rivens, "riven_tasks": tasks, "items": items, "recipes": recipes, "relics": relics, "sets": sets,
            "nodes": nodes, "kinds": kinds, "names": names, "drops": drops, "acts": acts}


class Catalog:
    def __init__(self, data):
        self.items = data["items"]
        self.recipes = data["recipes"]
        self.relics = data["relics"]
        self.sets = data["sets"]
        self.nodes = data["nodes"]
        self.kinds = data["kinds"]
        self.drops = data.get("drops", {})
        self.names = data.get("names", {})  # of things that are not in items
        self.acts = data.get("acts", {})
        self.rivens = data.get("rivens", {})
        self.riven_tasks = data.get("riven_tasks", {})
        self.made_by = {}
        self._spelling = {}
        for blueprint, recipe in self.recipes.items():
            self.made_by.setdefault(recipe["r"], blueprint)

    def name(self, path):
        item = self.items.get(path)
        return item["n"] if item else self.names.get(path) or spelled(path)

    def warframe(self, end):
        """The name of a Warframe from the last part of its path, which is all the log has."""
        return next((item["n"] for path, item in self.items.items() if item["k"] == "Warframe" and path.endswith("/" + end)),
                    spelled(end))

    def spell(self, name):
        """The usual spelling of gear the game wrote in capitals."""
        if not self._spelling:
            self._spelling = {item["n"].casefold(): item["n"] for item in self.items.values()
                              if item["k"] in MASTERABLE.values()}
        return self._spelling.get(name.casefold()) or tidy(name)

    def price_name(self, path):
        return self.items.get(path, {}).get("p")

    def ducats(self, path):
        return self.items.get(path, {}).get("d", 0)

    def node(self, node, fallback_kind=""):
        """(place, planet, mission type)"""
        if node in self.nodes:
            return tuple(self.nodes[node])
        planet = "Tau" if node.startswith("Tau") else ""
        # New mission types show up as MT_CONVOY_DEFENSE until the export has a name for them.
        kind = self.kinds.get(fallback_kind) or fallback_kind.removeprefix("MT_").replace("_", " ").title()
        return ("", planet, kind)


def load(max_age=DAY):
    """The catalog, rebuilt when the game export or the market list changed."""
    condensed, old = CACHE_DIR / "catalog.json", None
    jobs = {name: (EXPORT + name + ".json", f"export/{name}.json", max_age) for name in FILES}
    jobs["market"] = (MARKET_ITEMS, "export/market.json", max_age)
    with ThreadPoolExecutor(6) as pool:
        found = dict(zip(jobs, pool.map(lambda job: cached(*job), jobs.values())))
    try:
        old = json.loads(condensed.read_bytes())
        if old.get("format") != FORMAT:
            old = None
    except (OSError, ValueError, AttributeError):
        pass
    try:
        own = published([name + "_en" for name in OWN], max_age)
    except Offline:
        own = old["own"] if old else []
    if old and old["own"] == own and not any(changed for _, changed in found.values()):
        return Catalog(old)
    raw = {name: json.loads(path.read_bytes()) for name, (path, _) in found.items()}
    try:
        data = condense(raw, parts(own))
    except Offline:
        # New items go by their internal names until the next try.
        if old:
            return Catalog(old)
        data, own = condense(raw), []
    data["own"] = own
    write_file(condensed, json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode())
    return Catalog(data)
