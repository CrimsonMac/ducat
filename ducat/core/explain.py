"""Takes a build apart: what multiplies what, what each mod is worth, and what gets in the way."""

from dataclasses import dataclass, field, replace

from .damage import (
    BASIC, OTHER_KINDS, PHYSICAL, Bonus, State, calculate, finishing, one_shot, per_second, special_shots, worn_down)
from .enemies import BANES

ELEMENTS = (*PHYSICAL, *BASIC, *sorted(OTHER_KINDS))
WORDS = {
    "damage": "damage", "heavy": "heavy attack damage", "multishot": "multishot", "crit_chance": "critical chance",
    "crit_chance_heavy": "critical chance on heavy attacks", "crit_damage": "critical damage",
    "crit_flat": "critical chance, added last", "crit_damage_flat": "critical damage, added last",
    "weak_crit": "critical chance on weak points", "crit_per_combo": "critical chance for each combo level",
    "slide_crit": "critical chance on slides", "crit_up": "chance of a higher crit", "crit_times": "critical chance, multiplied",
    "enervate": "critical chance", "puncture_crit": "critical damage from Puncture",
    "duplicate": "chance to hit twice on yellow crits",
    "weak_point": "weak point damage", "headshot": "headshot multiplier", "body": "damage to the body",
    "status_chance": "status chance", "status_flat": "status chance, added last",
    "status_per_combo": "status chance for each combo level", "status_times": "status chance, multiplied",
    "status_time": "status duration", "status_damage": "status damage", "status_damage_times": "status damage, multiplied",
    "extra_status": "chance of one more status effect", "slash_on_crit": "chance to bleed on a crit",
    "slash_on_impact": "chance to bleed on Impact", "magnetic_on_impact": "chance of Magnetic on Impact",
    "empowered": "extra damage for each status effect",
    "fire_rate": "fire rate", "fire_rate_bow": "fire rate, again for bows", "reload_speed": "reload speed",
    "magazine": "magazine", "magazine_flat": "rounds", "ammo_efficiency": "ammo efficiency",
    "per_status": "damage for each status type", "per_cold": "damage for each stack of Cold",
    "first_shot": "damage on the first shot", "last_shot": "damage on the last shot", "times": "damage, multiplied",
    "slam": "slam damage", "throw": "throw damage", "finisher": "finisher damage", "overguard": "damage to Overguard",
    "best_type": "damage of the type it is weak to", "base_damage": "base damage",
    "base_crit_chance": "base critical chance", "base_crit_damage": "base critical damage",
    "base_status": "base status chance", "base_multishot": "projectiles", "armor_per_hit": "armor for each hit",
    "one_shot": "multishot locked", "fixed_rate": "fire rate locked",
    "multishot_flat": "multishot, added last", "base_magazine": "rounds before mods", "wind_up": "wind-up speed",
    "damage_per_round": "damage, more with a bigger magazine", "non_crit": "damage on hits that do not crit, on average",
    "crit_from_status": "of the status chance as base critical chance", "status_from_crit": "of the critical chance as base "
    "status chance", "low_crit_damage": "base critical damage while the chance is low", "no_body_crits": "no crits on the body",
    "crit_damage_times": "critical damage, multiplied", "fire_rate_times": "fire rate, multiplied",
    "low_health": "damage below half health", "low_health_own": "damage below half health",
    "low_health_times": "damage below half health", "few_statuses_crit": "critical damage below 3 status types",
    "slide_base_crit": "base critical damage on slides", "extra_shots_flat": "base damage for the shots multishot adds",
    "extra_shots": "damage of the shots multishot adds", "last_burst": "multishot on the last burst",
    "last_shot_multishot": "multishot on the last shot", "slash_always_on_impact": "chance to bleed on Impact",
    "strip_per_puncture": "armor for each stack of Puncture", "impact_to_puncture": "Impact turned into Puncture",
}
FLAT = ("base_damage", "base_multishot", "magazine_flat", "empowered", "armor_per_hit", "base_crit_damage", "crit_damage_flat",
        "multishot_flat", "few_statuses_crit", "slide_base_crit", "extra_shots_flat", "base_magazine", "low_crit_damage", "last_burst", "last_shot_multishot")
SWITCHES = ("one_shot", "fixed_rate", "no_body_crits", "impact_to_puncture")


def worded(bonus):
    """"+165% damage", or how a flat bonus reads."""
    word = WORDS.get(bonus.stat, bonus.stat)
    if bonus.stat.startswith("vs "):
        return f"×{1 + bonus.amount:.2f} to {bonus.stat[3:]}"
    if bonus.stat in SWITCHES:
        return word
    if bonus.stat == "enervate":
        return "+10 points of critical chance with every hit"
    if bonus.stat in FLAT:
        return f"{round(bonus.amount, 2):+,g} {word}"
    if bonus.stat in ("times", "crit_times", "status_times", "status_damage_times", "crit_damage_times", "fire_rate_times"):
        return f"×{round(1 + bonus.amount, 2):g} {word.split(',')[0]}"
    return f"{round(bonus.amount * 100, 1):+,g}% {word}"


@dataclass
class Factor:
    """One step on the way from the weapon's own damage to damage a second."""

    name: str
    body: float
    weak: float = 0.0  # 0: no weak point hits
    lines: list = field(default_factory=list)  # [(where from, what it says)]
    note: str = ""


def shares(types, most=5):
    """"Viral 62%, Heat 20%" for {type: damage}."""
    whole = sum(types.values()) or 1
    return ", ".join(f"{kind} {percent(value / whole)}" for kind, value in sorted(types.items(), key=lambda t: -t[1])[:most])


def notes(setup, enemy, result):
    """{step: what it comes to, in a few words}"""
    out, sheet, fire = {}, result.sheets[0], result.fire
    types = {}
    for s in result.sheets:
        for kind, value in s.types.items():
            types[kind] = types.get(kind, 0) + value * s.count
    out["Elements and physical"] = shares(types)
    chance = f"{percent(sheet.crit_chance)} chance"
    if sheet.spot and abs(sheet.weak_crit - sheet.crit_chance) > 0.005:
        chance += f" ({percent(sheet.weak_crit)} on weak points)"
    out["Critical hits"] = f"{chance}, ×{sheet.crit_damage:.2f} damage"
    if sheet.enemy.head_crit and sheet.spot:
        out["Critical hits"] += ", which counts double on its head"
    projectiles = sheet.count * sheet.merged
    out["Multishot"] = f"{round(projectiles, 2):g} projectiles a shot" if projectiles != 1 else ""
    strong = [kind for kind in types if sheet.weakness.get(kind, 1) > 1]
    poor = [kind for kind in types if sheet.weakness.get(kind, 1) < 1]
    out["Enemy weaknesses"] = ". ".join(filter(None, (f"Weak to {joined(strong)}" if strong else "",
                                                    f"Resists {joined(poor)}" if poor else "")))
    out["Enemy armor"] = f"{result.toughness.armor:,.0f} armor"
    out["Status damage"] = ", ".join(f"{e.kind} {e.per_shot:.2g} a shot" for e in result.effects[:4])
    worn = worn_down(result)
    out["Enemy weakened by status"] = ", ".join(filter(None, (
        f"Viral ×{worn.viral:.1f} to health" if worn.viral > 1.05 else "",
        f"armor lets {percent(worn.through)} through" if worn.through > result.through + 0.01 else "",
        f"Puncture +{worn.crit_chance * 100:.0f} points of critical chance" if worn.crit_chance > 0.01 else "",
        f"Cold +{worn.crit_damage:.1f} critical damage" if worn.crit_damage > 0.05 else "")))
    out["Bonus for status types"] = f"{worn.kinds:.1f} types on it on average"
    if not sheet.part.own_per_status and sheet.status_share < 0.99:
        out["Bonus for status types"] += f", counts for {percent(sheet.status_share)} of the base damage"
    out["Below half health"] = f"×{sheet.finishing:.2f} for the second half of its health"
    if fire.rate and fire.share < 1:
        out["Time lost reloading"] = f"{fire.reload:.1f} s after {fire.shots:,.0f} shots"
    return out


def lines(setup, *stats):
    if not setup.timing.bow:
        stats = [stat for stat in stats if stat != "fire_rate_bow"]
    return [(b.source or "Other", worded(b) + (", at full stacks" if b.sometimes else "")) for b in setup.active(*stats) if b.amount]


def factors(setup, enemy, result):
    """The steps in order. All of them multiplied come to the damage a second."""
    sheets, spots = result.sheets, (False, True) if result.weak_average else (False,)
    fresh = State(through=result.through)

    def plain(sheet):
        return sum(sheet.types.values()) / sheet.merged if sheet.merged else 0

    steps = [
        ("Weapon", lambda s, w: s.base * s.part.projectiles * s.repeats, ("base_damage",)),
        ("Damage mods", lambda s, w: s.damage, ("damage", "damage_per_round", "heavy" if setup.heavy else "")),
        ("Elements and physical", lambda s, w: plain(s) / s.base if s.base else 0, (*ELEMENTS, "best_type")),
        ("Multishot", lambda s, w: s.count * s.merged / s.part.projectiles, ("multishot", "one_shot", "base_multishot", "multishot_flat")),
        ("Critical hits", None, ("base_crit_chance", "crit_chance", "crit_chance_heavy" if setup.heavy else "",
                                 "crit_per_combo", "slide_crit" if setup.kind == "slide" else "", "weak_crit", "crit_flat",
                                 "crit_times", "enervate", "crit_up", "base_crit_damage", "crit_damage", "crit_damage_flat",
                                 "puncture_crit", "duplicate", "non_crit", "crit_from_status", "low_crit_damage",
                                 "crit_damage_times", "no_body_crits", "few_statuses_crit",
                                 "slide_base_crit" if setup.kind == "slide" else "")),
        ("Weak point", lambda s, w: s.place(w), ("weak_point", "headshot", "body")),
        ("Kind of attack", lambda s, w: s.slot, ("slam", "throw", "finisher")),
        ("Faction bonus", lambda s, w: s.faction, ("vs " + BANES.get(enemy.faction, "-"),)),
        ("Other multipliers", lambda s, w: s.other, ("times", "extra_shots", "extra_shots_flat")),
        ("Enemy weaknesses", lambda s, w: s.resisted() / sum(s.types.values()) if s.types else 0, ()),
        ("Enemy armor", lambda s, w: result.through, ()),
    ]
    found, before = [], {}
    running = {w: [1.0] * len(sheets) for w in spots}
    for name, step, stats in steps:
        values = []
        for w in spots:
            for i, sheet in enumerate(sheets):
                if step:
                    running[w][i] *= step(sheet, w)
                else:  # with everything else that comes on top of a hit
                    neutral = sheet.hit(0, fresh, w) * sheet.count * sheet.repeats
                    running[w][i] *= sheet.average(fresh, w) / neutral if neutral else 1
            now = sum(running[w])
            values.append(now if w not in before else now / before[w] if before[w] else 0)
            before[w] = now
        found.append(Factor(name, values[0], values[1] if len(values) > 1 else 0, lines(setup, *stats)))
    own = sum(sum(s.part.damage.values()) * s.part.projectiles * s.repeats for s in sheets)
    found[0].lines.insert(0, ("Its own", f"{round(own, 1):,g} damage"
                              + (f", ×{setup.stance:.2f} on average in this combo" if setup.stance != 1 else "")))

    more = {name: [] for name in ("status", "worn", "each", "special", "finish", "rate", "reload")}
    for w in spots:
        worn = worn_down(result, w)
        alone = replace(worn, kinds=0, cold=0)
        direct, shot, weakened, full = before[w], one_shot(result, fresh, w), one_shot(result, alone, w), one_shot(result, worn, w)
        more["status"].append(shot / direct if direct else 1)
        more["worn"].append(weakened / shot if shot else 1)
        more["each"].append(full / weakened if weakened else 1)
        more["special"].append(special_shots(result))
        more["finish"].append(finishing(result))
        more["rate"].append(result.fire.rate)
        more["reload"].append(result.fire.share)
    causes = ("status_chance", "status_per_combo", "status_flat", "status_times", "base_status", "status_time",
              "status_damage", "status_damage_times", "extra_status", "slash_on_crit", "slash_on_impact",
              "slash_always_on_impact", "magnetic_on_impact", "status_from_crit")
    # Whatever is caused gets the credit where it is worth something.
    for key, name, stats in (("status", "Status damage", causes), ("worn", "Enemy weakened by status", ()),
                             ("each", "Bonus for status types", ("per_status", "per_cold")),
                             ("special", "First and last shot", ("first_shot", "last_shot", "last_burst", "last_shot_multishot")),
                             ("finish", "Below half health", ("low_health", "low_health_own", "low_health_times")),
                             ("rate", "Shots a second", ("fire_rate", "fire_rate_bow", "fixed_rate", "fire_rate_times", "wind_up")),
                             ("reload", "Time lost reloading", ("reload_speed", "base_magazine", "magazine", "magazine_flat",
                                                       "ammo_efficiency"))):
        values = more[key]
        found.append(Factor(name, values[0], values[1] if len(values) > 1 else 0, lines(setup, *stats)))
    told = notes(setup, enemy, result)
    for factor in found:
        factor.note = told.get(factor.name, "")
    unknown = () if result.fire.rate else ("Shots a second", "Time lost reloading")
    if not result.fire.reload:
        unknown += ("Time lost reloading",)
    found = [f for f in found if f.name not in unknown]
    return [f for f in found if f.name == "Weapon" or f.lines or abs(f.body - 1) > 1e-6 or f.weak and abs(f.weak - 1) > 1e-6]


def output(setup, enemy, toughness, weak=False):
    """What builds are compared by: damage a second, or of one hit when the speed is not known."""
    result = calculate(setup, enemy, toughness)
    if result.fire.rate:
        return per_second(result, weak)
    return one_shot(result, State(through=result.through, kinds=setup.statuses), weak) * finishing(result)


def worth(setup, enemy, toughness, weak=False):
    """[(mod, share of the damage that goes when it is taken out)], best first."""
    whole = output(setup, enemy, toughness, weak)
    found = []
    for source in dict.fromkeys(b.source for b in setup.bonuses if b.source):
        rest = replace(setup, bonuses=[b for b in setup.bonuses if b.source != source])
        found.append((source, 1 - output(rest, enemy, toughness, weak) / whole if whole else 0))
    return sorted(found, key=lambda x: -x[1])


MORE = (("damage", "damage"), ("multishot", "multishot"), ("crit_chance", "critical chance"),
        ("crit_damage", "critical damage"), ("status_chance", "status chance"), ("fire_rate", "fire rate"))


def next_best(setup, enemy, toughness, weak=False):
    """[(stat, what another +100% of it would add)], best first. Shows which bonuses are crowded."""
    whole = output(setup, enemy, toughness, weak)
    if not whole:
        return []
    found = [(name, output(replace(setup, bonuses=[*setup.bonuses, Bonus(stat, 1.0)]), enemy, toughness, weak) / whole - 1)
             for stat, name in MORE]
    return sorted(found, key=lambda x: -x[1])


def remarks(setup, enemy, result, values):
    """What is worth knowing about how the build works, in sentences. `values`: from worth()."""
    out = []
    worn = worn_down(result)
    locked = {stat: next((b.source for b in setup.active(stat)), "") for stat in ("one_shot", "fixed_rate")}
    for stat, lock, word in (("multishot", "one_shot", "multishot"), ("fire_rate", "fixed_rate", "fire rate")):
        useless = [b.source for b in setup.active(stat) if b.source and b.source != locked[lock]]
        if locked[lock] and useless:
            out.append(f"{joined(useless)}: the {word} does nothing here, because {locked[lock]} locks it.")
    wrong = [b.source for b in setup.bonuses if b.stat.startswith("vs ") and b.source
             and b.stat != "vs " + BANES.get(enemy.faction, "-")]
    if wrong:
        out.append(f"{joined(wrong)} does nothing against this enemy.")
    if result.sheets:
        sheet = result.sheets[0]
        kinds = sorted(sheet.types.items(), key=lambda x: -x[1])
        if kinds:
            kind, amount = kinds[0]
            factor = sheet.weakness.get(kind, 1)
            if factor != 1 and amount > sum(sheet.types.values()) * 0.3:
                out.append(f"{kind}, most of the damage, counts {'half again as much' if factor > 1 else 'only half'} "
                           f"against {enemy.faction}.")
        chance = sheet.crit_chance
        if chance >= 1:
            out.append("Every hit is a crit." if chance < 2 else "Every hit is an orange crit or better.")
    attrition = [b.source for b in setup.active("non_crit")]
    if attrition:
        out.append(f"{joined(attrition)} only works on hits that do not crit, so critical chance can cost damage here.")
    if worn.viral > 1.2:
        out.append(f"Viral makes the enemy's health take ×{worn.viral:.1f} damage once it has built up.")
    if result.toughness.armor and worn.through > result.through * 1.2:
        strips = [kind for kind in ("Corrosive", "Heat") if any(kind in s.shares or kind in s.part.forced for s in result.sheets)]
        out.append(f"{joined(strips or ['Puncture'])} {'wear' if len(strips) > 1 else 'wears'} its armor down: "
                   f"{percent(worn.through)} of the damage gets through instead "
                   f"of {percent(result.through)}.")
    if result.fire.share < 0.75:
        out.append(f"Reloading takes {percent(1 - result.fire.share)} of the time.")
    idle = [source for source, share in values if abs(share) < 0.005 and source not in wrong
            and not any(source == s for s in locked.values())]
    if idle:
        out.append(f"{joined(idle)}: hardly any effect on damage to this enemy.")
    return out


def percent(share):
    return f"{share * 100:.0f}%"


def joined(names):
    names = list(dict.fromkeys(names))
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
