"""The ways a weapon can attack, ready for the damage calculator."""

from dataclasses import dataclass, field

from .damage import Bonus, Part, Timing

# {tag of a weapon: the moves it has without a stance}
CLASSES = {
    "DUAL_SWORDS": "Dual Swords", "SWORDS": "Sword", "HEAVY_BLADE": "Heavy Blade", "HAMMERS": "Hammer",
    "POLEARMS": "Polearm", "GLAIVES": "Glaive", "SCYTHES": "Scythe", "MACHETES": "Machete",
    "SWORDS_AND_SHIELD": "Sword and Shield", "DAGGERS": "Dagger", "TONFA": "Tonfa", "STAVES": "Staff", "FIST": "Fist",
    "WHIPS": "Whip", "SPARRING": "Sparring", "WARFAN": "Warfan", "NIKANAS": "Nikana", "HEAVY SCYTHE": "Heavy Scythe",
    "DUAL_DAGGERS": "Dual Daggers", "LONG_KATANA": "Two-Handed Nikana", "GUNBLADE": "Gunblade",
    "BLADE_AND_WHIP": "Blade and Whip", "NUNCHAKU": "Nunchaku", "CLAWS_STANCE": "Claws", "RAPIER": "Rapier",
    "BLADESAW": "Assault Saw", "DUAL_KATANAS": "Dual Nikanas", "BAYONET": "Bayonet",
}
# What stances have in common: (multiplier of a hit, hits a second)
TYPICAL = {"Neutral": (2.38, 2.22), "Forward": (1.38, 2.56), "Forward Block": (2.0, 2.29), "Block": (2.43, 2.14)}
SPOKEN = {"Neutral": "Combo standing still", "Forward": "Combo moving forward", "Forward Block": "Combo forward, blocking",
          "Block": "Combo while blocking"}
SWING = 0.5  # seconds a heavy attack takes after its wind-up, roughly
KINDS = {"Heavy attack": "heavy", "Slide attack": "slide", "Slam": "slam", "Heavy slam": "heavy slam"}


@dataclass
class Mode:
    name: str
    parts: list
    timing: Timing
    kind: str = "shot"
    incarnon: bool = False
    stance: float = 1.0
    notes: list = field(default_factory=list)


def per_status(rows, incarnon, alternate):
    """(own multiplier, share) for the hit and its explosion; None where the usual rule applies."""
    found = {}
    for name, own, share, area in rows:
        form = "incarnon" in name.casefold()
        alt = name.casefold().startswith(("alt", "secondary"))
        if form == incarnon and (form or alt == alternate) and area not in found:
            found[area] = own, share
    return found.get(False), found.get(True)


def part(damage, projectiles, area, status, crit, crit_damage, rule, beam=False, name=""):
    own, share = rule or (False, 0 if area else 1)
    return Part(damage, crit, crit_damage, projectiles, status, area, beam, {}, share, own, name=name)


def gun_timing(weapon, extra):
    trigger, magazine = weapon.get("trigger", ""), extra.get("magazine", weapon.get("mag", 0))
    burst = extra.get("burst") or weapon.get("burst") or ()
    return Timing(
        weapon["rate"], magazine, extra.get("reload", weapon.get("reload", 0)),
        extra.get("ammo", 1), extra.get("charge", 0), tuple(burst) if trigger == "BURST" else (), trigger == "SEMI",
        bool(extra.get("bow")), extra.get("waits", magazine != 1), extra.get("ramp", 1))


def exported(weapon, armory):
    """Modes of a gun from the game's export."""
    extra, rows = armory.gun(weapon["n"]), armory.rules(weapon["n"])
    modes = []
    for name, damage, projectiles, area, status in weapon["at"]:
        if area and modes and name.startswith(modes[-1].name + ","):
            alternate = len(modes) > 1
            modes[-1].parts.append(part(damage, projectiles, True, status, weapon["cc"], weapon["cd"],
                                        per_status(rows, False, alternate)[1], name="Explosion"))
            modes[-1].parts[0].name = "Direct hit"
            continue
        alternate = name.startswith("Mode")
        timing = gun_timing(weapon, extra)
        if alternate:
            alt = extra.get("alt")
            timing = Timing(alt) if alt else Timing()  # how much ammo it takes is not known
        beam = not area and weapon["trigger"] == "HELD" and not alternate
        modes.append(Mode(name.removesuffix(", explosion"),
                          [part(damage, projectiles, area, status, weapon["cc"], weapon["cd"],
                                per_status(rows, False, alternate)[int(area)], beam)], timing))
    for mode in modes:
        if mode.name.startswith("Mode"):
            mode.name = "Alternate fire" + (", " + mode.name.split(", ")[1] if ", " in mode.name else "")
    return modes


def from_attacks(attacks, weapon, extra, rows, form):
    """Modes from the attacks of an Incarnon weapon, in either form. Explosions belong to the attack before."""
    modes = []
    for a in attacks:
        area = bool(a.get("area"))
        beam = not area and (a.get("beam") or a.get("trigger", "").casefold() == "held")
        made = part(a["damage"], a.get("multishot") or 1, area, a.get("status") or 0, a.get("crit") or 0,
                    a.get("crit_damage") or 1, per_status(rows, bool(form), False)[int(area)], beam)
        made.forced = {kind: 1 for kind in a.get("forced") or ()}
        made.single, made.head = bool(a.get("one_per_shot")), a.get("head", 0)
        made.lasts, made.delay = int(a.get("lasts", 0)), a.get("delay", 0)
        if area and modes:
            made.name, modes[-1].parts[0].name = "Explosion", "Direct hit"
            modes[-1].parts.append(made)
            continue
        timing = gun_timing(weapon, extra)
        timing.rate = a.get("listed_rate") if a.get("charge_time") else a.get("rate") or 0
        timing.charge, timing.burst = a.get("charge_time") or 0, ()
        burst = a.get("burst")
        if burst:
            timing.burst = burst["count"], burst["delay"]
        timing.semi = "semi" in a.get("trigger", "").casefold()
        if not a.get("charge_time"):
            timing.bow = timing.bow and not form
        name = a["name"].replace("Normal Attack", "Normal fire").replace("Attack", "attack").capitalize()
        if form:
            name = "Incarnon form" if not any(m.incarnon for m in modes) else name
            timing.magazine, timing.reload, timing.once = form.get("charges") or 0, 0, True
            timing.ramp, timing.ammo, timing.bow = 1, a.get("cost", 1), False
        modes.append(Mode(name, [made], timing, incarnon=bool(form)))
    return modes


def melee(weapon, armory, stance):
    """Modes of a melee weapon with a stance ("" when it has none)."""
    _, damage, projectiles, _, status = weapon["at"][0]
    known = armory.stance(stance) if stance else {}
    plain = next((armory.stance(CLASSES[tag.removesuffix("_STANCE")]) for tag in weapon.get("stance", ())
                  if tag.removesuffix("_STANCE") in CLASSES), {})
    modes = []
    for combo, (usual, pace) in TYPICAL.items():
        times, hits, seconds, forced = known.get(combo) or plain.get(combo) or (usual, 1, 0, {})
        made = Part(damage, weapon["cc"], weapon["cd"], projectiles, status, forced=dict(forced))
        speed = hits / seconds if seconds else pace
        mode = Mode(SPOKEN[combo], [made], Timing(speed * weapon["rate"]), "melee", stance=times / hits)
        if not seconds:
            mode.notes.append("How long this combo takes is not known, so it uses what is usual for stances.")
        modes.append(mode)
    for name, damage, projectiles, area, status in weapon["at"][1:]:
        if name not in KINDS:
            continue
        kind = KINDS[name]
        if area:  # slams have a type of their own, whatever the weapon deals
            damage = {"Blast" if kind == "heavy slam" else "Impact": sum(damage.values())}
        timing, notes = Timing(), []
        if kind == "heavy" and weapon.get("windup"):
            timing = Timing(1 / SWING * weapon["rate"], charge=weapon["windup"])
            notes.append("Every heavy attack is counted at the full combo. The time for one is its wind-up and about "
                         "half a second.")
        modes.append(Mode(name, [part(damage, projectiles, area, status, weapon["cc"], weapon["cd"], None)], timing, kind,
                          notes=notes))
    return modes


def modes_of(weapon, armory, stance=""):
    modes = known_modes(weapon, armory, stance)
    for mode in modes:
        mode.notes += [weapon["note"]] if weapon.get("note") else []
    return modes


def known_modes(weapon, armory, stance):
    incarnon = armory.incarnon(weapon["n"])
    if weapon["slot"] == "Melee":
        return melee(weapon, armory, stance)  # an Incarnon form changes the weapon's bonuses, not its moves
    if not incarnon or not incarnon.get("normal"):
        return exported(weapon, armory)
    extra, rows = armory.gun(weapon["n"]), armory.rules(weapon["n"])
    normal = sorted(incarnon["normal"], key=lambda a: a["name"] == "Uncharged Shot")  # nobody shoots a bow like that
    return (from_attacks(normal, weapon, extra, rows, None)
            + from_attacks(incarnon["form"]["attacks"], weapon, extra, rows, incarnon["form"]))


def stances_for(weapon, stances):
    """{path: name} of the stances that fit a weapon."""
    kinds = {CLASSES[tag.removesuffix("_STANCE")].casefold().rstrip("s") for tag in weapon.get("stance", ())
             if tag.removesuffix("_STANCE") in CLASSES}
    return {path: name for path, (name, fits) in stances.items()
            if fits.casefold().replace("staves", "staff").rstrip("s") in kinds}


def perk_bonuses(tiers, chosen, incarnon, charge=False):
    """Bonuses of the evolutions in use. `chosen`: number of the perk in each tier, from 1; 0 for none."""
    found = []
    for perks, number in zip(tiers, chosen):
        if 0 < number <= len(perks):
            perk = perks[number - 1]
            found += [Bonus(stat, amount, sometimes, perk["n"]) for stat, amount, sometimes, form in perk["fx"]
                      if form == "both" or form == ("incarnon" if incarnon else "normal") or charge and form == "charge"]
    return found
