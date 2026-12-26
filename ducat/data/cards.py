"""What the texts on cards leave out or put in words that cannot be read by rule.

For these mods and arcanes the effects are listed here, at the highest rank:
(stat, amount, only sometimes). The rest come from the cards themselves.
"""

EFFECTS = {
    # Multiplied with everything else
    "Lasting Purity": [("times", 0.6, True)],
    "Longbow Sharpshot": [("times", 3, True)],
    "Secondary Surge": [("times", 7, True)],
    "Melee Careen": [("times", 1.5, True)],
    "Charged Chamber": [("first_shot", 0.4, False)],
    "Primed Chamber": [("first_shot", 1, False)],
    "Primed Charged Chamber": [("first_shot", 1.1, False)],
    "Synth Charge": [("last_shot", 2, False)],
    "Secondary Fortifier": [("overguard", 7, False)],
    "Burning Hate": [("status_damage_times", 1.2, True)],
    "Seismic Wave": [("slam", 2, False)],
    "Power Throw": [("throw", 3, True)],
    "Finishing Touch": [("finisher", 0.6, False)],
    "Covert Lethality": [("finisher", 1, False)],
    "Hunter's Bonesaw": [("finisher", 1.2, True)],
    # More status effects
    "Hunter Munitions": [("slash_on_crit", 0.3, False)],
    "Internal Bleeding": [("slash_on_impact", 0.35, False)],
    "Hemorrhage": [("slash_on_impact", 0.35, False)],
    "Magnetic Welt": [("magnetic_on_impact", 0.35, False)],
    "Magnetic Strike": [("magnetic_on_impact", 1, False)],
    "Secondary Encumber": [("extra_status", 0.24, False)],
    "Cascadia Empowered": [("empowered", 750, False)],
    "Entropy Burst": [("status_flat", 0.2, False)],
    "Proton Snap": [("Toxin", 1, True), ("status_flat", 0.5, True)],
    "Flux Overdrive": [("status_chance", 1.5, False), ("status_times", 0.504, False)],
    "Clip Delegation": [("status_chance", 2.25, True), ("multishot", 2.25, True)],
    "Dizzying Rounds": [("status_chance", 2, False)],
    "Enduring Affliction": [("status_chance", 1, True)],
    "Primary Crux": [("status_chance", 3, True), ("ammo_efficiency", 0.6, True)],
    # Crits
    "Melee Doughty": [("puncture_crit", 1, False)],
    "Melee Duplicate": [("duplicate", 1, False)],
    "Secondary Enervate": [("enervate", 1, False)],
    "Maiming Strike": [("slide_crit", 1.5, False)],
    "Melee Animosity": [("crit_chance_heavy", 4.2, True)],
    "Hata-Satya": [("crit_chance", 5, True)],
    "Critical Precision": [("crit_chance", 5, True)],
    "Necrophagic Vigor": [("crit_chance", 3.6, True), ("crit_damage", 3.6, True)],
    "Exposing Harpoon": [("crit_chance", 3, True)],
    "Critical Mutation": [("crit_chance", 3, True), ("crit_damage", 3, True)],
    "Unseen Dread": [("crit_damage", 1.75, True)],
    "Strain Infection": [("crit_damage", 1.6, True)],
    "Primary Darkshot": [("crit_chance", 3, True)],
    "Secondary Outburst": [("crit_chance", 2.4, True), ("crit_damage", 2.4, True)],
    "Secondary Kinship": [("crit_chance", 0.2, True)],
    "Shotgun Chipflip": [("crit_chance", 1.5, True), ("crit_damage", 1.5, True)],
    "Proton Jet": [("status_chance", 1.2, True), ("crit_chance", 1.2, True)],
    "Motus Setup": [("status_chance", 1, True), ("crit_chance", 1, True)],
    "Sentient Surge": [("status_chance", 2.4, True), ("crit_chance", 2.4, True)],
    # Damage, multishot and the like
    "Spectral Serration": [("damage", 3.3, True)],
    "Dreadful Killshot": [("damage", 3.6, True), ("status_chance", 3.6, True)],
    "Spontaneous Singularity": [("damage", 0.9, False)],
    "Primary Bulwark": [("damage", 5, True)],
    "Primary Plated Round": [("damage_per_round", 0.15, True)],
    "Melee Retaliation": [("damage", 4.2, True)],
    "Melee Assimilation": [("heavy", 1.5, True)],
    "Secondary Dauntless": [("base_damage", 36, True)],
    "Secondary Shiver": [("per_cold", 0.45, False)],
    "Split Flights": [("multishot", 4, True)],
    "Primary Overcharge": [("multishot", 3.5, True)],
    "Conjunction Voltage": [("multishot", 1.2, True), ("reload_speed", 0.6, True)],
    "Shotgun Vendetta": [("multishot", 1.8, True), ("reload_speed", 0.75, True)],
    "Death Sender": [("weak_point", 3, True)],
    "Exploitation": [("weak_point", 3, True)],
    "Final Mercy": [("weak_point", 3, True)],
    "Meticulous Aim": [("headshot", 1.05, False), ("body", -0.45, False)],
    "Sentient Incision": [("best_type", 1.2, False)],
    "Shattering Impact": [("armor_per_hit", 6, False)],
}

# When the bonuses above count, for the ones that do not always
NEEDS = {
    "Lasting Purity": "while aiming", "Longbow Sharpshot": "the shot after a weak point hit",
    "Secondary Surge": "the shot after an ability, at 1,400 energy", "Melee Careen": "against frozen enemies",
    "Burning Hate": "against enemies with Heat on them", "Power Throw": "after three throws in a row",
    "Hunter's Bonesaw": "against enemies on the ground", "Proton Snap": "after a wall latch",
    "Clip Delegation": "after 15 hits with the last magazine", "Enduring Affliction": "against lifted enemies",
    "Primary Crux": "after 10 weak point hits", "Melee Animosity": "after 10 hits",
    "Hata-Satya": "after 417 hits without reloading", "Critical Precision": "after 50 headshots in burst mode",
    "Necrophagic Vigor": "after a reload that costs 360 health", "Exposing Harpoon": "after an alternate fire hit",
    "Critical Mutation": "after 10 kills", "Unseen Dread": "while invisible", "Strain Infection": "with 8 cysts",
    "Primary Darkshot": "after hitting Overguard while invisible", "Secondary Outburst": "after swapping with 12× combo",
    "Secondary Kinship": "with one ally buffed", "Shotgun Chipflip": "after 3 pellets hit",
    "Proton Jet": "on a wall latch", "Motus Setup": "after landing from a jump", "Sentient Surge": "with 4 tendrils",
    "Spectral Serration": "while invisible", "Dreadful Killshot": "at 1,350 health", "Primary Bulwark": "at 1,500 armor",
    "Primary Plated Round": "after reloading an empty magazine", "Melee Retaliation": "at 2,800 shields",
    "Melee Assimilation": "after your shields break", "Secondary Dauntless": "while you have Overguard",
    "Split Flights": "after 4 hits", "Primary Overcharge": "with 1,000 energy", "Conjunction Voltage": "after 40 Electricity effects",
    "Shotgun Vendetta": "after a kill close by", "Death Sender": "against enemies open to Mercy Kills",
    "Exploitation": "against enemies open to Mercy Kills", "Final Mercy": "against enemies open to Mercy Kills",
}

# Why some are left out
LEFT_OUT = {
    "Avenging Truth": "depends on the damage you blocked",
    "Entropy Detonation": "only after a finisher kill", "Acid Shells": "only after the kill",
    "Combustion Beam": "only after the kill", "Thermagnetic Shells": "only after the kill",
    "Vulcan Blitz": "only after the kill", "Vile Discharge": "a separate attack with stored damage",
    "Bursting Mass": "a separate attack with stored damage", "Relentless Combination": "builds combo, no damage of its own",
    "Electromagnetic Shielding": "defensive", "Static Discharge": "hits enemies around you",
    "Secondary Irradiate": "hits the enemies around the target", "Exodia Force": "a blast around you",
    "Nightwatch Napalm": "fire on the ground", "Primary Compression": "depends on the size of the explosion",
    "Mark of the Beast": "for the secondary weapon", "Deadly Maneuvers": "only two shots after a dodge",
    "Energy Channel": "only one hit after spending energy", "Condition's Perfection": "only for Tennokai attacks",
    "Master's Edge": "only for Tennokai attacks", "Dreamer's Wrath": "only for Tennokai attacks",
    "Truth's Flame": "only for Tennokai attacks", "Melee Scourge": "depends on a low combo",
    "Sentient Barrage": "only for the alternate fire after a full recharge",
    "Volatile Variant": "only for barbs that hit an enemy directly",
    "Amalgam Argonak Metal Auger": "for the dagger", "Amalgam Furax Body Count": "for the secondary weapon",
}

# {set: what its pieces do}, from the number of them on this weapon
SETS = {
    "Vigilante": lambda n: [("crit_up", 0.05 * n, False)],
    "Gladiator": lambda n: [("crit_per_combo", 0.1 * n, False)],
    "Nira": lambda n: [("slam", 1.5 * n, False)],
}
# Sets of two that make each other a quarter stronger
STRONGER = {"Sacrifice": "Sacrificial", "Alliance": "Kinbound"}
STRONGER_BY = 0.25


def set_bonuses(cards):
    """[(stat, amount, only sometimes, name of the set)] for the cards fitted together."""
    pieces, found = {}, []
    for card in cards:
        if card.get("set"):
            pieces.setdefault(card["set"], []).append(card)
    for name, members in pieces.items():
        if name in SETS:
            found += [(*effect, f"{name} set") for effect in SETS[name](len(members))]
        elif name in STRONGER and len(members) > 1:
            found += [(stat, amount * STRONGER_BY, sometimes, f"{STRONGER[name]} set")
                      for card in members for stat, amount, sometimes in card["fx"]]
    return found
