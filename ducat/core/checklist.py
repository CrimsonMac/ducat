"""Daily and weekly missions, with the ones known to be done ticked off.

The inventory says which are done for some of them. That only ever adds a tick:
an old inventory leaves a task open, never the other way round.
"""

import time
from dataclasses import dataclass

DAY = 86400
WEEK = 7 * DAY
MONDAY = 4 * DAY  # 5 January 1970, 00:00 UTC
KAHL_WEEK_ZERO = 1391990400  # 10 February 2014, a Monday
INCURSIONS = 5
NETRACELLS = 5


@dataclass
class Task:
    key: str
    name: str
    detail: str = ""
    ends: float = 0.0
    done: bool = False
    known: bool = False  # done according to the inventory, so it cannot be unticked


def day_ends(now):
    return (now // DAY + 1) * DAY


def week_ends(now):
    return ((now - MONDAY) // WEEK + 1) * WEEK + MONDAY


def periodic(marks, tag, since):
    return sum(name.startswith(tag) and at >= since for name, at in marks.get("periodic", {}).items())


def checklist(world, catalog, snapshot=None, ticked=None, now=None):
    """[(title, [Task, ...])]"""
    now, ticked = now or time.time(), ticked or {}
    marks = (snapshot or {}).get("tasks", {})
    day, week = day_ends(now), week_ends(now)

    def task(key, name, detail="", ends=0.0, known=False):
        known = bool(known)
        return Task(key, name, detail, ends, known or ticked.get(key, 0) > now, known)

    def hunt(key, name, found):
        steps = "; ".join(" ".join(x for x in (kind, "on", place) if x) if place else kind
                          for place, _, kind in (catalog.node(node, kind) for node, kind in found.missions))
        return task(key, name, steps, found.ends, found.id in marks.get(key, ()))

    daily = []
    if world.sortie:
        daily.append(hunt("sortie", "Sortie", world.sortie))
    done = min(INCURSIONS, periodic(marks, "HardDaily", day - DAY))
    daily.append(task("incursions", "Steel Path incursions", f"{done} of {INCURSIONS} done" if done else "", day,
                      done == INCURSIONS))
    daily.append(task("standing", "Syndicate standing", "", day))
    daily.append(task("simaris", "Scan for Simaris", "", day))

    weekly = []
    if world.archon:
        weekly.append(hunt("archon", "Archon Hunt", world.archon))
    count, reset = marks.get("netracells", (0, 0))
    count = count if reset > now else 0
    weekly.append(task("netracells", "Netracells", f"{count} of {NETRACELLS} done" if count else "", week,
                       count >= NETRACELLS))
    for key, name in (("EXC_NORMAL", "The Circuit"), ("EXC_HARD", "The Circuit, Steel Path")):
        if world.circuit.get(key):
            weekly.append(task(key, name, ", ".join(world.circuit[key]), week))
    weekly += [task(name, name, "", week) for name in world.weekly]
    weekly.append(task("ayatan", "Ayatan treasure hunt for Maroo", "", week, periodic(marks, "TreasureHunt", week - WEEK)))
    weekly.append(task("clem", "Help Clem", "", week, periodic(marks, "GetClem", week - WEEK)))
    weekly.append(task("kahl", "Break Narmer with Kahl", "", week,
                       (now - KAHL_WEEK_ZERO) // WEEK in marks.get("kahl", ())))

    nightwave = []
    for act in sorted((a for a in world.acts if a.ends > now), key=lambda a: (not a.daily, a.ends)):
        name, about, standing = catalog.acts.get(act.path) or (catalog.name(act.path), "", 0)
        nightwave.append(task(act.id, name + (f", {standing:,} standing" if standing else ""), about.rstrip("."), act.ends))
    return [group for group in (("Today", daily), ("This week", weekly), ("Nightwave", nightwave)) if group[1]]
