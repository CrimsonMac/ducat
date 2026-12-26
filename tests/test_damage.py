import lzma
import unittest

from ducat.core import riven
from ducat.core.damage import SCREEN_LIMIT, Setup, calculate, combine, modded_types
from ducat.core.enemies import ENEMIES, FACTIONS, Enemy, armor_lets_through, at_level
from ducat.data.arsenal import Arsenal, read_arcanes, read_effects, read_mods, unpack

DUMMY = Enemy("Dummy", "None", 1, 1000)
GUNNER = next(e for e in ENEMIES if e.name == "Heavy Gunner")
BRATON = {"Impact": 1.75, "Puncture": 12.25, "Slash": 21.0}


class DamageTest(unittest.TestCase):
    def test_a_modded_rifle(self):
        # Serration, Hellfire, Cryo Rounds, Point Strike, Vital Sense, Split Chamber, Primed Bane of Grineer.
        mods = [["damage", 1.65, False], ["Heat", 0.9, False], ["Cold", 0.9, False], ["crit_chance", 1.5, False],
                ["crit_damage", 1.2, False], ["multishot", 0.9, False], ["vs Grineer", 0.55, False]]
        result = calculate(Setup(BRATON, 0.12, 2, mods=mods), GUNNER, 100)
        self.assertAlmostEqual(result.crit_chance, 0.30)
        self.assertAlmostEqual(result.crit_damage, 4.4)
        self.assertAlmostEqual(result.projectiles, 1.9)
        # In steps of 1/32 of 92.75: 2 impact, 11 puncture, 19 slash, 58 blast.
        self.assertEqual({k: round(v / (92.75 / 32)) for k, v in result.types.items()},
                         {"Impact": 2, "Puncture": 11, "Slash": 19, "Blast": 58})
        self.assertEqual(result.armor, 2700)
        plain, crit = result.hits
        self.assertAlmostEqual(plain.body, 92.75 / 32 * (2 * 1.5 + 11 + 19 + 58) * 0.1 * 1.55, places=6)
        self.assertAlmostEqual(crit.body, plain.body * 4.4)
        self.assertAlmostEqual(plain.weak_point, plain.body * 3)
        self.assertAlmostEqual(crit.weak_point, plain.body * 3 * 8.8)

    def test_elements_combine_in_order(self):
        self.assertEqual(combine([("Heat", 1), ("Cold", 2), ("Toxin", 3)]), {"Blast": 3, "Toxin": 3})
        self.assertEqual(combine([("Cold", 2), ("Toxin", 3), ("Heat", 1)]), {"Viral": 5, "Heat": 1})
        # A weapon's own element goes last, also when a mod adds to another one.
        setup = Setup({"Toxin": 100}, mods=[["Heat", 0.9, False], ["Cold", 0.9, False]])
        self.assertEqual(set(modded_types(setup)), {"Blast", "Toxin"})
        self.assertEqual(set(modded_types(Setup({"Toxin": 100}, mods=[["Cold", 0.9, False]]))), {"Viral"})

    def test_crit_tiers(self):
        result = calculate(Setup({"Void": 100}, crit_chance=2.4, crit_damage=3), DUMMY, 1)
        self.assertEqual([h.name for h in result.hits], ["Orange crit", "Red crit"])
        self.assertAlmostEqual(result.hits[0].chance, 0.6)
        self.assertAlmostEqual(result.hits[0].body, 500)
        self.assertAlmostEqual(result.hits[1].body, 700)
        self.assertEqual(len(calculate(Setup({"Void": 100}, crit_chance=1.0, crit_damage=2), DUMMY, 1).hits), 1)

    def test_bonuses_that_come_and_go(self):
        mods = [["multishot", 0.8, False], ["multishot", 1.5, True], ["per_status", 0.8, False]]
        self.assertAlmostEqual(calculate(Setup({"Void": 32}, mods=mods), DUMMY, 1).projectiles, 3.3)
        off = Setup({"Void": 32}, mods=mods, all_bonuses=False, statuses=2)
        result = calculate(off, DUMMY, 1)
        self.assertAlmostEqual(result.projectiles, 1.8)
        self.assertAlmostEqual(result.hits[0].body, 32 * 2.6)

    def test_status_effects(self):
        # 100 Slash with +100% damage, twice the status chance and a bonus against the faction.
        mods = [["damage", 1.0, False], ["status_chance", 1.0, False], ["multishot", 1.0, False],
                ["vs Grineer", 0.5, False], ["status_damage", 0.5, False], ["status_time", 0.5, False]]
        result = calculate(Setup({"Slash": 100}, 0.5, 3, 1, 0.2, mods=mods, multiplier=2), GUNNER, 100)
        effect, = result.effects
        self.assertAlmostEqual(result.status_chance, 0.4)
        self.assertAlmostEqual(effect.per_shot, 0.8)
        # Armor does not matter; the faction bonus and the multiplier count twice; crits as an average.
        self.assertAlmostEqual(effect.tick, 0.35 * 200 * 1.5 ** 2 * 2 ** 2 * 1.5 * 2)
        self.assertEqual(effect.ticks, 9)
        self.assertAlmostEqual(result.from_status, 0.8 * 9 * effect.tick)

    def test_elements_and_status(self):
        heat = [["Heat", 1.0, False]]
        for damage, kind, share in (({"Slash": 100}, "Heat", 0.5), ({"Cold": 100}, "Blast", 0.3)):
            effects = {e.kind: e for e in calculate(Setup(damage, status=1, mods=heat), DUMMY, 1).effects}
            self.assertAlmostEqual(effects[kind].tick, 100 * share * (2 if kind == "Heat" else 1))
        self.assertAlmostEqual(sum(e.per_shot for e in calculate(Setup({"Slash": 100}, status=1, mods=heat), DUMMY,
                                                                1).effects), 1)
        self.assertEqual(calculate(Setup({"Slash": 100}, status=1, mods=heat), DUMMY, 1).effects[1].ticks, 6)
        armored = calculate(Setup({"Heat": 100}, status=1), GUNNER, 100)
        self.assertAlmostEqual(armored.effects[0].tick, 50 * armored.lets_through)

    def test_rivens(self):
        values, middle = {"WeaponDamageAmountMod": 0.018333, "WeaponCritChanceMod": 0.016666}, riven.FULL / 2
        damage, crit, zoom = (["WeaponDamageAmountMod", middle], ["WeaponCritChanceMod", middle],
                              ["WeaponZoomFovMod", middle])
        # A rifle Riven with one bonus stat has +165% damage before the factors for 2 or 3 stats; the card rounds.
        for rolls, expected in (([[damage, zoom, zoom], []], 1.65 * 0.75), ([[damage, zoom], []], 1.65 * 0.99),
                                ([[damage, zoom, zoom], [zoom]], 1.65 * 0.9375)):
            (stat, share), = riven.stats(rolls, 8, values, 1)
            self.assertEqual(stat, "damage")
            self.assertAlmostEqual(share, expected, places=3)
        self.assertLess(riven.stats([[damage, zoom], [crit]], 8, values, 1)[1][1], 0)
        self.assertAlmostEqual(riven.stats([[damage, zoom], []], 8, values, 0.5)[0][1], 1.65 * 0.99 / 2, places=3)
        self.assertEqual(riven.family({"slot": "Primary", "fits": ["PRIMARY", "Shotgun"]}), "Shotgun")

    def test_weak_points(self):
        acuity = [["weak_point", 3.5, False], ["weak_crit", 3.5, False], ["one_shot", 1, False]]
        for mods, times in (([], 3), (acuity, 8.25), ([*acuity, ["headshot", 0.3, False]], 10.725)):
            plain, = calculate(Setup({"Void": 100}, mods=mods), GUNNER, 1).hits
            self.assertAlmostEqual(plain.weak_point / plain.body, times)
        # Only weak points get the extra critical chance, and it adds to that of other mods.
        result = calculate(Setup({"Void": 100}, 0.2, 2, 1, mods=[*acuity, ["crit_chance", 1.0, False],
                                                                 ["multishot", 2.0, False]]), GUNNER, 1)
        self.assertAlmostEqual(result.crit_chance, 0.4)
        self.assertAlmostEqual(result.weak_crit, 0.2 * 5.5)
        self.assertEqual(result.projectiles, 1)
        self.assertEqual([(h.name, round(h.chance, 3), round(h.weak_chance, 3)) for h in result.hits],
                         [("No crit", 0.6, 0), ("Yellow crit", 0.4, 0.9), ("Orange crit", 0, 0.1)])
        self.assertAlmostEqual(result.weak_average, sum(h.weak_point * h.weak_chance for h in result.hits))

    def test_beams_hit_as_one(self):
        mods = [["multishot", 1.0, False], ["fire_rate", 0.5, False]]
        one = calculate(Setup({"Slash": 100}, status=0.3, mods=mods, rate=10), DUMMY, 1)
        beam = calculate(Setup({"Slash": 100}, status=0.3, mods=mods, rate=10, beam=True), DUMMY, 1)
        self.assertAlmostEqual(beam.hits[0].body, 2 * one.hits[0].body)
        self.assertAlmostEqual(beam.average, one.average)
        self.assertAlmostEqual(beam.status_chance, 0.6)
        self.assertAlmostEqual(beam.from_status, 2 * one.from_status)  # more of them, and each one stronger
        self.assertAlmostEqual(one.per_second, (one.average + one.from_status) * 15)

    def test_heavy_attacks(self):
        mods = [["damage", 1.0, False], ["heavy", 1.0, False]]
        self.assertAlmostEqual(calculate(Setup({"Void": 32}, mods=mods), DUMMY, 1).average, 64)
        self.assertAlmostEqual(calculate(Setup({"Void": 32}, mods=mods, heavy=True), DUMMY, 1).average, 96)

    def test_combo(self):
        heavy = calculate(Setup({"Slash": 32}, crit_chance=0.2, crit_damage=2, combo=12, heavy=True,
                                mods=[["crit_per_combo", 0.4, False]]), DUMMY, 1)
        self.assertAlmostEqual(heavy.crit_chance, 0.2 * (1 + 0.4 * 11))
        self.assertAlmostEqual(heavy.hits[0].body, 32 * 12 * 2)

    def test_explosions_have_no_weak_point(self):
        self.assertEqual(calculate(Setup({"Blast": 32}, area=True), DUMMY, 1).hits[0].weak_point, 0)

    def test_more_than_the_game_can_show(self):
        self.assertFalse(calculate(Setup({"Void": 32}), DUMMY, 1).off_screen)
        self.assertTrue(calculate(Setup({"Void": 32}, multiplier=SCREEN_LIMIT / 32 + 1), DUMMY, 1).off_screen)

    def test_nothing_at_all(self):
        result = calculate(Setup({}), DUMMY, 1)
        self.assertEqual((result.average, result.shots_to_kill), (0, 0))

    def test_enemy_levels(self):
        self.assertEqual(at_level(GUNNER, GUNNER.base_level), (300, 0, 500))
        self.assertEqual(at_level(GUNNER, 1), (300, 0, 500))
        self.assertAlmostEqual(at_level(GUNNER, 100, True)[0], at_level(GUNNER, 100)[0] * 2.5)
        self.assertAlmostEqual(armor_lets_through(2700), 0.1)
        self.assertEqual(armor_lets_through(0), 1)
        for enemy in ENEMIES:
            self.assertIn(enemy.faction, FACTIONS)
            health = [at_level(enemy, level)[0] for level in range(1, 300)]
            self.assertEqual(health, sorted(health), enemy.name)


class ArsenalTest(unittest.TestCase):
    def test_mod_lines(self):
        for line, effects in {
            "+165% Damage": [["damage", 1.65, False]],
            "+120% Melee Damage": [["damage", 1.2, False]],
            "+90% <DT_FIRE_COLOR>Heat": [["Heat", 0.9, False]],
            "x1.55 Damage to Grineer": [["vs Grineer", 0.55, False]],
            "x1.3 Damage to the Murmur": [["vs Murmur", 0.3, False]],
            "+200% Critical Chance (x2 for Heavy Attacks)": [["crit_chance", 2.0, False]],
            "+55% Fire Rate (x2 for Bows)": [["fire_rate", 0.55, False]],
            "+40% Critical Chance stacks with Combo Multiplier": [["crit_per_combo", 0.4, False]],
            "+120% Melee Damage on Heavy Attack": [["heavy", 1.2, False]],
            "+120% Status Chance and Critical Chance": [["status_chance", 1.2, False], ["crit_chance", 1.2, False]],
            "+350% Weak Point Critical Chance. Multishot cannot be modified.": [
                ["weak_crit", 3.5, False], ["one_shot", 1, False]],
            "On Kill:\r\n+30% Multishot for 20s. Stacks up to 5x": [["multishot", 1.5, True]],
            "On Weak Point Kill:\r\n+135% Critical Chance when Aiming for 9s": [["crit_chance", 1.35, True]],
            "On Melee Kill:\r\n+30% Status Chance for 20s. Stacks up to 4x.": [["status_chance", 1.2, True]],
            "On <DT_FIRE_COLOR>Heat Status Effect:\r\n+12% Damage for 10s. Stacks up to 480%.": [["damage", 4.8, True]],
            "On Ability Cast: Gain 60% Corrosive Damage on Melee strikes for 25s. Stacks up to 240%.": [
                ["Corrosive", 2.4, True]],
            "On <DT_FREEZE_COLOR>Cold Status Effect:\r\n+3% Critical Damage and +2.25% Multishot for 12s. "
            "Stacks up to 40x.": [["crit_damage", 1.2, True], ["multishot", 0.9, True]],
            "+30% to Headshot Multiplier": [["headshot", 0.3, False]],
            "+30% chance to apply <DT_SLASH_COLOR> on Critical": [], "Gain +1% damage for each unit of armor": [],
            "+2.2 Punch Through": [], "On Hit: Increase Critical Chance by 10%. Resets after 6 Big Critical Hit.": [],
        }.items():
            with self.subTest(line):
                found, unread = read_effects(line)
                self.assertEqual([[stat, round(amount, 6), sometimes] for stat, amount, sometimes in found], effects)
                self.assertEqual(bool(unread), not effects)

    def test_an_arcane(self):
        lines = ["On Weak Point Kill:\r\n+120% Damage for 24s. Stacks up to 3x.\r\n+30% to Headshot Multiplier\r\n"
                 "-50% Weapon Recoil", "+30% to Headshot Multiplier", "-50% Weapon Recoil"]
        arcanes = read_arcanes([{"uniqueName": "/a", "name": "Primary Deadhead", "levelStats": [{"stats": lines}] * 6},
                                {"uniqueName": "/b", "name": "Arcane Grace", "levelStats": [{"stats": []}]}])
        self.assertEqual(list(arcanes), ["/a"])
        card = arcanes["/a"]
        self.assertEqual((card["top"], card["for"], card["no"]), (5, "PRIMARY", []))
        # Its permanent effects are listed twice, but count once.
        self.assertEqual([[stat, round(x, 6), when] for stat, x, when in card["fx"]],
                         [["damage", 3.6, True], ["headshot", 0.3, False]])

    def test_index_with_size_and_end_marker(self):
        text = b"ExportUpgrades_en.json!00_x\r\n" * 30
        packed = lzma.compress(text, format=lzma.FORMAT_ALONE)
        self.assertEqual(unpack(packed[:5] + len(text).to_bytes(8, "little") + packed[13:]), text)

    def test_copies_are_left_out(self):
        def card(path, name, *stats):
            return {"uniqueName": path, "name": name, "type": "PRIMARY", "compatName": "Rifle",
                    "levelStats": [{"stats": []}, {"stats": list(stats)}]}

        mods = read_mods([card("/Mods/Damage", "SERRATION", "+165% Damage", "Cull: +50% Damage when bored"),
                          card("/Mods/Beginner/Damage", "SERRATION", "+100% Damage"),
                          card("/Mods/Expert/Damage", "Primed Shot", "+200% Damage"),
                          card("/Mods/Expert/Crit", "GALVANIZED STEEL", "+110% Critical Chance"),
                          card("/Mods/Reload", "Fast Hands", "+30% Reload Speed")])
        self.assertEqual(set(mods), {"/Mods/Damage", "/Mods/Expert/Damage", "/Mods/Expert/Crit", "/Mods/Reload"})
        self.assertEqual((mods["/Mods/Reload"]["fx"], mods["/Mods/Reload"]["no"]), ([], []))
        self.assertEqual(mods["/Mods/Damage"]["top"], 1)
        self.assertEqual(mods["/Mods/Damage"]["no"], ["Cull: +50% Damage when bored"])

    def test_which_mods_fit(self):
        def mod(name, slot, fits):
            return {"n": name, "slot": slot, "for": fits, "top": 5, "fx": [], "no": []}

        arsenal = Arsenal({"weapons": {}, "mods": {
            "a": mod("Serration", "Primary", "Rifle"), "b": mod("Point Blank", "Primary", "Shotgun"),
            "c": mod("Scattered Justice", "Primary", "Hek"), "d": mod("Any", "Primary", "PRIMARY"),
            "e": mod("Barrel Diffusion", "Secondary", "Pistol"), "f": mod("Unknown", "Primary", "")}})
        hek = {"n": "Vaykor Hek", "slot": "Primary", "fits": ["PRIMARY", "Shotgun"]}
        self.assertEqual(arsenal.mods_for(hek), ["d", "b", "c"])


if __name__ == "__main__":
    unittest.main()
