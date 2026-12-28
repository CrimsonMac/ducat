"""Questions about what is owned, needed and spare."""

DEFAULT_CAP = 30
# Sold once, in 2013, and never again.
FOUNDERS = ("Excalibur Prime", "Lato Prime", "Skana Prime")
ARCANE_COPIES = (1, 3, 6, 10, 15, 21)  # copies that go into an arcane of each rank


class Inventory:
    def __init__(self, snapshot, catalog, keep=0, goals=None):
        self.raw = snapshot
        self.catalog = catalog
        self.keep = keep
        self.goals = goals or {}
        self.stacks = snapshot.get("stacks", {})
        self.upgrades = snapshot.get("upgrades", {})
        self.affinity = snapshot.get("affinity", {})
        self.owned = {}
        for entries in snapshot.get("equipment", {}).values():
            for path, _, parts in entries:
                for owned in [path, *parts]:
                    self.owned[owned] = self.owned.get(owned, 0) + 1
        self.building = {}
        for blueprint, done in snapshot.get("building", ()):
            result = catalog.recipes.get(blueprint, {}).get("r", blueprint)
            self.building[result] = min(done, self.building.get(result, done))
        self.needed = self._needed()

    def count(self, path):
        return (self.stacks.get(path, 0) or self.owned.get(path, 0)
                or sum(self.upgrades.get(path, {}).values()))

    def owns(self, path):
        """How many there are, or None when the inventory was read before Ducat kept such things."""
        count = self.count(path)
        if not count and path not in self.catalog.items:
            return self.raw["cosmetics"].count(path) if "cosmetics" in self.raw else None
        return count

    def to_master(self):
        """Everything that gives mastery and can still be had, or is owned already."""
        return [path for path, item in self.catalog.items.items()
                if item.get("m") and (item["n"] not in FOUNDERS or self.owned.get(path) or self.affinity.get(path))]

    # Mastery

    def rank(self, path):
        item = self.catalog.items[path]
        cap = item.get("cap") or (40 if item["k"] == "Necramech" else DEFAULT_CAP)
        per_rank = 1000 if item.get("frame") else 500
        return min(cap, int((self.affinity.get(path, 0) / per_rank) ** 0.5)), cap

    def mastered(self, path):
        rank, cap = self.rank(path)
        return rank >= cap

    def state(self, path):
        """mastered, ranking, building or missing"""
        if self.mastered(path):
            return "mastered"
        if self.owned.get(path):
            return "ranking"
        if path in self.building:
            return "building"
        return "missing"

    # Prime parts

    def parts_of(self, result):
        """[(tradable part, count, built form or None)] for something craftable."""
        blueprint = self.catalog.made_by.get(result)
        if not blueprint:
            return []
        items = self.catalog.items
        parts = [(blueprint, 1, None)]
        for path, count in self.catalog.recipes[blueprint]["in"]:
            source = self.catalog.made_by.get(path)
            if items.get(path, {}).get("k") == "Prime part":
                parts.append((path, count, None))
            elif source and items.get(source, {}).get("k") == "Prime part" and not items.get(path, {}).get("m"):
                parts.append((source, count, path))
        return parts

    def reached(self, goal):
        """A goal is reached with one more than there was when it was set."""
        return self.owned.get(goal, 0) > self.goals.get(goal, 0) or goal in self.building

    def to_build(self, result):
        """[(what to get, how many, how many there are, is it a prime part)], or [] for things not built."""
        blueprint = self.catalog.made_by.get(result)
        if not blueprint:
            return []
        parts = self.parts_of(result) if result in self.catalog.sets else []
        prime = {part for part, _, _ in parts}
        built_from = {built: part for part, _, built in parts if built}
        needs, counts = [], {blueprint: 1}
        for path, count in self.catalog.recipes[blueprint]["in"]:
            counts[path] = counts.get(path, 0) + count  # two of the same weapon are listed one by one
        for path, count in counts.items():
            part = built_from.get(path, path)
            have = self.have(part, path if part != path else None) + self.owned.get(path, 0)
            needs.append((part, count, have, part in prime))
        return needs

    def have(self, part, built=None):
        return self.stacks.get(part, 0) + (self.stacks.get(built, 0) if built else 0)

    def _needed(self):
        """Prime parts still to be used, by part, for everything not yet mastered."""
        needed = {}

        def want(result, count):
            for part, each, built in self.parts_of(result):
                have_built = self.stacks.get(built, 0) if built else 0
                needed[part] = needed.get(part, 0) + max(0, each * count - have_built)
            blueprint = self.catalog.made_by.get(result)
            for path, each in self.catalog.recipes[blueprint]["in"]:
                # Some primes are built from other primes, like the Akbronco from two Broncos.
                if self.catalog.items.get(path, {}).get("m") and path in self.catalog.sets:
                    short = each * count - self.owned.get(path, 0)
                    if short > 0:
                        want(path, short)

        for result in self.catalog.sets:
            item = self.catalog.items.get(result)
            if item and item.get("m") and result in self.catalog.made_by and self.state(result) == "missing":
                want(result, 1)
        for goal in self.goals:
            # Items never owned are in there already.
            if goal in self.catalog.sets and goal in self.catalog.made_by and not self.reached(goal) \
                    and self.state(goal) != "missing":
                want(goal, 1)
        return needed

    def missing(self, part):
        return max(0, self.needed.get(part, 0) - self.stacks.get(part, 0))

    # Spares

    def spare(self, path):
        """[(variant, copies)] that can go without losing anything."""
        kind = self.catalog.items.get(path, {}).get("k")
        if kind == "Prime part":
            left = self.stacks.get(path, 0) - self.needed.get(path, 0) - self.keep
            return [("", left)] if left > 0 else []
        if kind in ("Mod", "Arcane") and path in self.upgrades:
            ranks = {int(rank): count for rank, count in self.upgrades[path].items()}
            loose = ranks.get(0, 0)
            best = max(ranks)
            if kind == "Arcane":
                top = min(self.catalog.items[path].get("top", 5), 5)
                in_ranked = max((ARCANE_COPIES[min(r, 5)] for r in ranks if r), default=0)
                loose -= max(0, ARCANE_COPIES[top] - in_ranked)
            elif best == 0:
                loose -= 1
            return [("0", loose)] if loose > 0 else []
        return []

    # Crafting

    def can_build(self, result):
        blueprint = self.catalog.made_by.get(result)
        if not blueprint or not self.stacks.get(blueprint):
            return False
        recipe = self.catalog.recipes[blueprint]
        if self.raw.get("credits", 0) < recipe["cr"]:
            return False
        return all(self.stacks.get(path, 0) + self.owned.get(path, 0) >= count for path, count in recipe["in"])


def earned(before, after):
    """Affinity by item, as [[path, parts, affinity], ...] with most first, and how credits and endo changed."""
    def totals(snapshot):
        found = {}
        for entries in snapshot.get("equipment", {}).values():
            for path, affinity, parts in entries:
                key = (path, tuple(parts))
                found[key] = found.get(key, 0) + affinity
        return found

    had = totals(before)
    more = [[path, list(parts), now - had[path, parts]] for (path, parts), now in totals(after).items()
            if now > had.get((path, parts), now)]
    return {"affinity": sorted(more, key=lambda entry: -entry[2]),
            **{key: after.get(key, 0) - before.get(key, 0) for key in ("credits", "endo")}}


def gained(before, after):
    """{path: count} that is in one snapshot and not yet in the other."""
    out = {}
    for path, count in after.get("stacks", {}).items():
        more = count - before.get("stacks", {}).get(path, 0)
        if more > 0:
            out[path] = more
    for path, ranks in after.get("upgrades", {}).items():
        more = sum(ranks.values()) - sum(before.get("upgrades", {}).get(path, {}).values())
        if more > 0:
            out[path] = more
    return out
