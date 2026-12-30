import lzma
import math
import unittest

from ducat.core import explain, riven
from ducat.core.damage import (
    SCREEN_LIMIT, Bonus, Part, Setup, State, Timing, calculate, combine, fire, modded_types, per_second, worn_down)
from ducat.core.enemies import ENEMIES, FACTIONS, Enemy, Toughness, armor_lets_through, at_level
from ducat.core.kill import shots, simulate
from ducat.core.modes import modes_of, perk_bonuses, stances_for
from ducat.data.armory import Armory
from ducat.data.arsenal import (
    CARD_ONLY, Arsenal, effects_at, fill_in, read_arcanes, read_attacks, read_effects, read_mods, read_weapons)
from ducat.data.catalog import Catalog
from ducat.data.official import unpack
from ducat.data.cards import EFFECTS, LEFT_OUT, NEEDS, set_bonuses

DUMMY = Enemy("Dummy", "None", 1, 1000)
ENDLESS = Toughness(1e12)
ENEMY = {e.name: e for e in ENEMIES}
GUNNER = ENEMY["Heavy Gunner"]
BRATON = {"Impact": 1.75, "Puncture": 12.25, "Slash": 21.0}


def bonuses(*lines):
    return [Bonus(*line) for line in lines]


def setup(damage, *lines, timing=None, crit=0.0, times=1.0, status=0.0, projectiles=1, area=False, beam=False, part=None,
          **more):
    return Setup([Part(damage, crit, times, projectiles, status, area, beam, **(part or {}))], bonuses(*lines),
                 timing or Timing(), **more)


def against(built, enemy=DUMMY, toughness=ENDLESS):
    return calculate(built, enemy, toughness)


class HitTest(unittest.TestCase):
    def test_a_modded_rifle(self):
        # Serration, Hellfire, Cryo Rounds, Point Strike, Vital Sense, Split Chamber, Primed Bane of Grineer.
        built = setup(BRATON, ("damage", 1.65), ("Heat", 0.9), ("Cold", 0.9), ("crit_chance", 1.5), ("crit_damage", 1.2),
                      ("multishot", 0.9), ("vs Grineer", 0.55), crit=0.12, times=2)
        result = against(built, GUNNER, at_level(GUNNER, 100))
        sheet, = result.sheets
        self.assertAlmostEqual(sheet.crit_chance, 0.30)
        self.assertAlmostEqual(sheet.crit_damage, 4.4, places=2)
        self.assertAlmostEqual(sheet.count, 1.9)
        # In steps of 1/32 of 35: 2 impact, 11 puncture, 19 slash, 58 blast.
        self.assertEqual({k: round(v / (35 / 32)) for k, v in sheet.types.items()},
                         {"Impact": 2, "Puncture": 11, "Slash": 19, "Blast": 58})
        plain, crit = result.hits
        self.assertAlmostEqual(plain.body, 92.75 / 32 * (2 * 1.5 + 11 + 19 + 58) * 0.1 * 1.55, places=6)
        self.assertAlmostEqual(crit.body, plain.body * sheet.crit_damage)
        self.assertAlmostEqual(plain.weak_point, plain.body * 3)
        self.assertAlmostEqual(crit.weak_point, plain.body * 3 * 2 * sheet.crit_damage)

    def test_the_example_of_the_wiki(self):
        # Nagantaka Prime with Cold, Toxin, Heat, Puncture and Gas.
        types = modded_types({"Impact": 1.73, "Puncture": 15.57, "Slash": 155.7}, bonuses(
            ("Cold", 0.9), ("Toxin", 0.6), ("Heat", 0.9), ("Puncture", 1.2), ("Gas", 2)))
        self.assertEqual({k: round(v, 5) for k, v in types.items()},
                         {"Puncture": 32.4375, "Slash": 156.78125, "Viral": 259.5, "Heat": 156.78125, "Gas": 346})

    def test_elements_combine_in_order(self):
        self.assertEqual(combine([("Heat", 1), ("Cold", 2), ("Toxin", 3)]), {"Blast": 3, "Toxin": 3})
        self.assertEqual(combine([("Cold", 2), ("Toxin", 3), ("Heat", 1)]), {"Viral": 5, "Heat": 1})
        # A weapon's own element goes last, also when a mod adds to another one.
        self.assertEqual(set(modded_types({"Toxin": 100}, bonuses(("Heat", 0.9), ("Cold", 0.9)))), {"Blast", "Toxin"})
        self.assertEqual(set(modded_types({"Toxin": 100}, bonuses(("Cold", 0.9)))), {"Viral"})
        # Tau joins a physical type, but only one that a mod changes.
        self.assertEqual(set(modded_types({"Slash": 50, "Tau": 50}, [])), {"Slash", "Tau"})
        self.assertEqual(set(modded_types({"Slash": 50, "Tau": 50}, bonuses(("Slash", 0.9)))), {"Rend"})

    def test_crit_tiers(self):
        result = against(setup({"Void": 100}, crit=2.4, times=2))
        self.assertEqual([h.name for h in result.hits], ["Orange crit", "Red crit"])
        self.assertAlmostEqual(result.hits[0].chance, 0.6)
        self.assertAlmostEqual(result.hits[0].body, 300, places=0)
        self.assertEqual(len(against(setup({"Void": 100}, crit=1.0, times=2)).hits), 1)

    def test_bonuses_that_come_and_go(self):
        lines = ("multishot", 0.8), ("multishot", 1.5, True)
        self.assertAlmostEqual(against(setup({"Void": 32}, *lines)).sheets[0].count, 3.3)
        self.assertAlmostEqual(against(setup({"Void": 32}, *lines, all_bonuses=False)).sheets[0].count, 1.8)

    def test_bonus_for_each_status_type(self):
        lines = ("damage", 1.65), ("per_status", 0.8)
        for part, expected in (({}, 425), ({"own_per_status": True}, 689), ({"per_status": 0.5}, 345)):
            self.assertAlmostEqual(against(setup({"Void": 100}, *lines, part=part, statuses=2)).average, expected)
        # Explosions get nothing, and what evolutions add to the base damage does not count.
        self.assertAlmostEqual(against(setup({"Void": 100}, *lines, area=True, statuses=2)).average, 265)
        self.assertAlmostEqual(against(setup({"Void": 100}, *lines, ("base_damage", 100), statuses=2)).average, 690)

    def test_burston_with_fatal_affliction(self):
        # Measured in the game: 181, 196 and 227 with 1, 2 and 4 status types on the enemy.
        for types, measured in ((1, 181), (2, 196), (4, 227)):
            built = setup({"Heat": 13}, ("base_damage", 42), ("per_status", 0.4), crit=1, times=3, statuses=types)
            self.assertAlmostEqual(against(built).average, measured, delta=1)

    def test_bonuses_with_conditions(self):
        low = ("low_crit_damage", 3.4), ("low_crit_below", 0.5)
        for chance, times in ((0.4, 5.4), (0.6, 2)):
            self.assertAlmostEqual(against(setup({"Void": 1}, *low, crit=chance, times=2)).sheets[0].crit_damage, times, places=2)
        few = against(setup({"Void": 100}, ("few_statuses_crit", 1), crit=1, times=2)).sheets[0]
        self.assertAlmostEqual(few.hit(1, State(kinds=3)), 200, places=0)
        self.assertAlmostEqual(few.hit(1, State(kinds=2)), 300, places=0)
        slide = ("slide_base_crit", 4)
        self.assertAlmostEqual(against(setup({"Void": 1}, slide, times=2, kind="slide")).sheets[0].crit_damage, 4, places=2)
        self.assertAlmostEqual(against(setup({"Void": 1}, slide, times=2, kind="melee")).sheets[0].crit_damage, 2, places=2)
        extra = against(setup({"Void": 60}, ("multishot", 1), ("extra_shots_flat", 20)))
        self.assertAlmostEqual(extra.average, 60 + 80)

    def test_weak_points(self):
        acuity = ("weak_point", 3.5), ("weak_crit", 3.5), ("one_shot", 1)
        spot = Enemy("Spot", "None", 1, 1, weak_point=3, head=False, head_crit=False)
        mouth = Enemy("Mouth", "None", 1, 1, weak_point=1, head=False, head_crit=False)
        for enemy, lines, times in ((GUNNER, (), 3), (GUNNER, acuity, 8.25), (GUNNER, (*acuity, ("headshot", 0.3)), 10.725),
                                    (ENEMY["Crewman"], acuity, 8.25), (spot, (*acuity, ("headshot", 0.3)), 6.5),
                                    (mouth, acuity, 4.5)):
            plain = against(setup({"Void": 100}, *lines), enemy).hits[0]
            self.assertAlmostEqual(plain.weak_point / plain.body, times)
        # Corpus heads do not double critical damage.
        crit = against(setup({"Void": 100}, crit=1, times=2), ENEMY["Crewman"]).hits[0]
        self.assertAlmostEqual(crit.weak_point / crit.body, 3)
        # Only weak points get the extra critical chance, and it adds to that of other mods.
        result = against(setup({"Void": 100}, *acuity, ("crit_chance", 1.0), ("multishot", 2.0), crit=0.2, times=2), GUNNER)
        sheet, = result.sheets
        self.assertAlmostEqual(sheet.crit_chance, 0.4)
        self.assertAlmostEqual(sheet.weak_crit, 0.2 * 5.5)
        self.assertEqual(sheet.count, 1)
        self.assertEqual([(h.name, round(h.chance, 3), round(h.weak_chance, 3)) for h in result.hits],
                         [("No crit", 0.6, 0), ("Yellow crit", 0.4, 0.9), ("Orange crit", 0, 0.1)])
        self.assertAlmostEqual(result.weak_average, sum(h.weak_point * h.weak_chance for h in result.hits))
        self.assertEqual(against(setup({"Blast": 32}, area=True)).hits[0].weak_point, 0)

    def test_heavy_attacks(self):
        lines = ("damage", 1.0), ("heavy", 1.0)
        self.assertAlmostEqual(against(setup({"Void": 32}, *lines, kind="melee")).average, 64)
        self.assertAlmostEqual(against(setup({"Void": 32}, *lines, kind="heavy")).average, 96)
        # True Steel counts twice, Blood Rush does not.
        lines = ("crit_chance", 1.2), ("crit_chance_heavy", 1.2), ("crit_per_combo", 0.4)
        for kind, chance, damage in (("heavy", 0.87, 32 * 7), ("melee", 0.69, 32)):
            result = against(setup({"Void": 32}, *lines, crit=0.15, combo=7, kind=kind))
            self.assertAlmostEqual(result.sheets[0].crit_chance, chance)
            self.assertAlmostEqual(result.hits[0].body, damage)

    def test_base_damage_in_a_combo(self):
        # The moves of a stance multiply the weapon's damage, but not what evolutions add. Measured: 1378.
        slam = against(setup({"Impact": 420}, ("damage", 1.65), ("base_damage", 100), kind="slam"))
        self.assertAlmostEqual(slam.average, 1378)
        self.assertAlmostEqual(against(setup({"Void": 100}, ("base_damage", 50), stance=3)).average, 350)

    def test_rarer_bonuses(self):
        self.assertAlmostEqual(against(setup({"Void": 100}, ("non_crit", 10), crit=0.22, times=2.2)).average, 906.5, places=0)
        self.assertAlmostEqual(against(setup({"Void": 100}, ("duplicate", 1), crit=1, times=4)).average, 800, places=0)
        self.assertAlmostEqual(against(setup({"Void": 100}, ("crit_up", 0.3), crit=0.3, times=3)).average, 178, places=0)
        self.assertAlmostEqual(against(setup({"Void": 100}, ("times", 3), ("times", 0.6))).average, 640)
        sheet, = against(setup({"Void": 100}, ("crit_from_status", 0.25), ("crit_from_status_top", 0.35),
                               ("status_chance", 1), crit=0.08, status=0.3)).sheets
        self.assertAlmostEqual(sheet.crit_chance, 0.23)
        sheet, = against(setup({"Void": 100}, ("status_chance", 0.9), ("status_flat", 0.2), status=0.1)).sheets
        self.assertAlmostEqual(sheet.status, 0.39)
        sheet, = against(setup({"Puncture": 100}, ("puncture_crit", 1), ("status_chance", 1), status=0.2)).sheets
        self.assertAlmostEqual(sheet.crit_damage, 5, places=1)

    def test_more_than_the_game_can_show(self):
        self.assertFalse(against(setup({"Void": 32})).off_screen)
        self.assertTrue(against(setup({"Void": 32}, multiplier=SCREEN_LIMIT / 32 + 1)).off_screen)

    def test_nothing_at_all(self):
        built = setup({}, timing=Timing(5))
        result = against(built)
        self.assertEqual((result.average, result.effects, per_second(result)), (0, [], 0))
        self.assertTrue(simulate(built, result).failed)
        self.assertEqual(explain.worth(built, DUMMY, ENDLESS), [])


class StatusTest(unittest.TestCase):
    def tick(self, built, enemy=DUMMY, kind="Slash", toughness=ENDLESS):
        return next(e for e in against(built, enemy, toughness).effects if e.kind == kind)

    def test_ticks(self):
        # 100 Slash with +100% damage, twice the status chance and a bonus against the faction.
        built = setup({"Slash": 100}, ("damage", 1.0), ("status_chance", 1.0), ("multishot", 1.0), ("vs Grineer", 0.5),
                      ("status_damage", 0.5), ("status_time", 0.5), crit=0.5, times=2, status=0.2, multiplier=2)
        result = against(built, GUNNER, at_level(GUNNER, 100))
        effect, = result.effects
        self.assertAlmostEqual(result.sheets[0].status, 0.4)
        self.assertAlmostEqual(effect.per_shot, 0.8)
        # Armor does not matter; the faction bonus counts twice, the multiplier once; crits as an average.
        self.assertAlmostEqual(effect.tick, 0.35 * 200 * 1.5 ** 2 * 2 * 1.5 * 1.5, delta=0.2)
        self.assertEqual(effect.ticks, 9)
        self.assertAlmostEqual(result.from_status, 0.8 * 9 * effect.tick)
        # Hits on a weak point cause stronger effects.
        self.assertGreater(result.weak_effects[0].tick, effect.tick * 3)

    def test_roar_adds_to_mods_against_a_faction(self):
        built = setup({"Slash": 100}, ("damage", 1.65), ("vs Grineer", 0.3), status=1, roar=0.5)
        self.assertAlmostEqual(self.tick(built, GUNNER).tick, 300.51)
        self.assertAlmostEqual(against(built, GUNNER).hits[0].body, 477)

    def test_the_examples_of_the_wiki(self):
        fire_ = setup({"Void": 100}, ("damage", 1.65), ("Heat", 0.9), ("vs Grineer", 0.3), ("status_damage", 0.9), status=1)
        self.assertAlmostEqual(self.tick(fire_, GUNNER, "Heat").tick, 808.37, places=1)
        reaper = setup({"Slash": 1200}, ("damage", 1.2), ("vs Grineer", 0.3), status=1, kind="heavy", combo=5)
        self.assertAlmostEqual(self.tick(reaper, GUNNER).tick, 7807.8, places=1)

    def test_extra_bleeds(self):
        built = setup({"Void": 100}, ("damage", 1.65), ("slash_on_crit", 0.3), crit=0.5, times=3)
        effect = self.tick(built)
        self.assertAlmostEqual(effect.per_shot * effect.total, 250.4, places=0)
        # At most one a hit together with Internal Bleeding, which works twice as often on slow weapons.
        for rate, chance in ((5, 0.545), (2, 0.79)):
            built = setup({"Impact": 100}, ("slash_on_crit", 0.3), ("slash_on_impact", 0.35), crit=1, status=1,
                          timing=Timing(rate))
            self.assertAlmostEqual(self.tick(built).per_shot, chance)

    def test_beams_hit_as_one(self):
        lines = ("multishot", 0.9), ("fire_rate", 0.5)
        one = against(setup({"Slash": 100}, *lines, status=0.3, timing=Timing(10)))
        beam = against(setup({"Slash": 100}, *lines, status=0.3, timing=Timing(10), beam=True))
        self.assertAlmostEqual(beam.hits[0].body, 1.9 * one.hits[0].body)
        self.assertAlmostEqual(beam.average, one.average)
        self.assertAlmostEqual(beam.from_status / one.from_status * 1.9, 3.7)  # more of them, and each one stronger

    def test_worn_down(self):
        built = setup({"Slash": 1}, ("Cold", 45), ("Toxin", 45), status=1, timing=Timing(20))
        state = worn_down(against(built))
        self.assertAlmostEqual(state.viral, 4.25, places=2)
        built = setup({"Slash": 1}, ("Electricity", 45), ("Toxin", 45), ("Heat", 90), status=1, timing=Timing(20))
        state = worn_down(against(built, GUNNER, Toughness(1e9, 0, 2700)))
        self.assertAlmostEqual(state.through, 0.7154, places=3)  # 10 stacks of Corrosive and Heat leave 270 armor


class SpeedTest(unittest.TestCase):
    def test_the_numbers_of_the_wiki(self):
        for damage, crit, times, timing, burst, sustained in (
                (24, 0.12, 1.6, Timing(8.75, 45, 2), 225.12, 162.08),
                (360, 0.45, 2, Timing(1, 1, 0.7, charge=0.5, bow=True), 435, 435),
                (1000, 0.2, 2.5, Timing(1, 5, 2, charge=2), 433.33, 382.35),
                (22, 0.1, 2, Timing(12, 50, 2.25, 0.5), 290.4, 228.66),
                (350, 0.3, 2, Timing(2.667, 2, 0.85, waits=False), None, 743.14),
                (46, 0.18, 1.8, Timing(9.375, 45, 2, burst=(3, 0.04)), 493.35, 348.25)):
            result = against(setup({"Void": damage}, crit=crit, times=times, timing=timing))
            self.assertLess(abs(per_second(result) / sustained - 1), 0.001)
            if burst:
                self.assertLess(abs(per_second(result, reloading=False) / burst - 1), 0.001)

    def test_fire_rate(self):
        faster = ("fire_rate", 0.6), ("fire_rate_bow", 0.6), ("reload_speed", 0.3)
        self.assertAlmostEqual(fire(setup({}, *faster, timing=Timing(1, 1, 0.65, charge=1.1, bow=True))).rate, 1)
        self.assertAlmostEqual(fire(setup({}, *faster, timing=Timing(8))).rate, 12.8)
        self.assertEqual(fire(setup({}, *faster, timing=Timing(8, semi=True))).rate, 10)
        self.assertEqual(fire(setup({}, *faster, ("fixed_rate", 1), timing=Timing(8))).rate, 8)
        ammo = fire(setup({}, ("magazine", 0.3), ("ammo_efficiency", 0.9), timing=Timing(8, 45, 2)))
        self.assertEqual((ammo.shots, ammo.reload), (59 / 0.25, 2))

    def test_when_shots_are_fired(self):
        def times(count, timing, **more):
            clock = shots(fire(setup({}, timing=timing)), **more)
            return [(round(t, 3), round(x, 3)) for t, x in (next(clock) for _ in range(count))]

        self.assertEqual([t for t, _ in times(4, Timing(2, 2, 1))], [0, 0.5, 2, 2.5])
        self.assertEqual([t for t, _ in times(3, Timing(2, 2, 1, waits=False))], [0, 0.5, 1.5])
        self.assertEqual([t for t, _ in times(4, Timing(9.375, 45, 2, burst=(3, 0.04)))], [0, 0.04, 0.08, 0.32])
        self.assertEqual([x for _, x in times(3, Timing(1, 3, 1), first=0.4, last=2)], [1.4, 1, 3])
        self.assertEqual(len(list(shots(fire(setup({}, timing=Timing(10, 20, once=True)))))), 20)
        ramp = [x for _, x in times(8, Timing(10, ramp=0.2))]
        self.assertEqual((ramp[0], ramp[3], ramp[7]), (0.2, 0.6, 1))


class KillTest(unittest.TestCase):
    def kill(self, built, health, enemy=DUMMY, weak=False, **more):
        return simulate(built, against(built, enemy, Toughness(health, **more)), weak)

    def test_counting_shots(self):
        built = setup({"Void": 100}, timing=Timing(4, 10, 2))
        kill = self.kill(built, 950)
        self.assertEqual((kill.shots, kill.seconds, kill.sources), (10, 2.25, {"Hits": 1.0}))
        self.assertAlmostEqual(self.kill(built, 1050).seconds, 4.5)
        self.assertEqual((self.kill(built, 290, weak=True).shots, self.kill(built, 100).seconds), (1, 0))
        self.assertEqual(self.kill(built, 1e9).failed, "time")
        self.assertEqual(self.kill(setup({"Void": 100}, timing=Timing(4, 5, once=True)), 600).failed, "ammo")
        self.assertFalse(self.kill(setup({"Void": 100}), 250).timed)
        self.assertEqual(self.kill(setup({"Void": 100}), 250).shots, 3)

    def test_bonuses_for_part_of_the_fight(self):
        timing = Timing(1)
        self.assertEqual(self.kill(setup({"Void": 100}, timing=timing), 1000).shots, 10)
        # Twice the damage below half health: 6 shots to get there, 2 more for the rest.
        low = setup({"Void": 100}, ("low_health", 1), timing=timing)
        self.assertEqual(self.kill(low, 1000).shots, 8)
        self.assertAlmostEqual(per_second(against(low)), 400 / 3)
        # Only the first hit finds the enemy undamaged.
        fresh = setup({"Void": 100}, ("undamaged_crit_chance", 1), ("undamaged_crit_damage", 2), times=3, timing=timing)
        self.assertEqual(self.kill(fresh, 1000).shots, 6)
        self.assertAlmostEqual(per_second(against(fresh)), 100)

    def test_the_same_build_gives_the_same_answer(self):
        built = setup({"Slash": 100}, crit=0.4, times=3, status=0.3, timing=Timing(5))
        self.assertEqual(self.kill(built, 5000), self.kill(built, 5000))

    def test_layers(self):
        built = setup({"Slash": 100}, timing=Timing(10))
        self.assertEqual(self.kill(built, 100, armor=2700).shots, 10)
        self.assertEqual(self.kill(built, 100, armor=2700, overguard=1000).shots, 20)  # armor does not cover Overguard
        # When shields break, hardly anything gets through for a moment, unless it hits a weak point.
        self.assertEqual(self.kill(built, 150, shields=250).shots, 5)
        self.assertEqual(self.kill(built, 100, shields=250, weak=True).shots, 1 + 1)
        toxin = setup({"Toxin": 100}, timing=Timing(10))
        self.assertEqual(self.kill(toxin, 100, shields=1e6).shots, 1)

    def test_status_effects_in_a_fight(self):
        bleed = setup({"Slash": 100}, status=1, timing=Timing(0.05))
        kill = self.kill(bleed, 100 + 6 * 35)
        self.assertEqual((kill.seconds, kill.shots), (6, 1))
        self.assertAlmostEqual(kill.sources["Slash"], 210 / 310)
        # Every stack of Viral makes later hits stronger: 100, 200, 225, 250.
        viral = setup({"Viral": 100}, status=1, timing=Timing(4))
        self.assertEqual((self.kill(viral, 525).shots, self.kill(viral, 526).shots), (3, 4))
        strip = setup({"Corrosive": 100}, status=1, timing=Timing(4))
        self.assertLess(self.kill(strip, 1000, armor=2700).shots, 30)
        cloud = setup({"Void": 100}, area=True, part={"lasts": 10}, timing=Timing(0.05))
        self.assertEqual(self.kill(cloud, 500).seconds, 4)

    def test_agrees_with_the_average(self):
        # Over a long fight the damage a second has to come out the same both ways.
        for kinds in ({"Slash": 100}, {"Toxin": 60, "Impact": 40}, {"Viral": 50, "Slash": 50}, {"Corrosive": 100}, {"Cold": 50, "Puncture": 50}):
            built = setup(kinds, ("multishot", 0.8), crit=0.5, times=3, status=0.3, timing=Timing(8, 40, 2))
            tough = Toughness(per_second(against(built, DUMMY, Toughness(1, 0, 900))) * 60, 0, 900)
            kill = simulate(built, against(built, DUMMY, tough), projectiles=8000)
            self.assertLess(abs(kill.seconds / 60 - 1), 0.12, kinds)
        # Except for Heat: every new effect renews the ones before, so it keeps growing.
        built = setup({"Heat": 100}, status=0.5, timing=Timing(8))
        tough = Toughness(per_second(against(built)) * 30)
        self.assertLess(self.kill(built, tough.health).seconds, 25)


class ExplainTest(unittest.TestCase):
    BUILD = (("damage", 1.65, False, "Serration"), ("Heat", 0.9, False, "Hellfire"), ("multishot", 0.9, False, "Split Chamber"),
             ("crit_chance", 1.5, False, "Point Strike"), ("vs Corpus", 0.3, False, "Bane of Corpus"))

    def test_the_steps_multiply_to_the_result(self):
        parts = [Part({"Slash": 20}, 0.2, 2, 1, 0.3), Part({"Heat": 50}, 0.2, 2, 1, 0.3, True)]
        for built in (Setup(parts, bonuses(*self.BUILD), Timing(8, 40, 2)), Setup(parts[:1], [], Timing(8))):
            result = against(built, GUNNER, at_level(GUNNER, 80))
            steps = explain.factors(built, GUNNER, result)
            self.assertAlmostEqual(math.prod(s.body for s in steps) / per_second(result), 1)
            self.assertAlmostEqual(math.prod(s.weak for s in steps) / per_second(result, True), 1)
        self.assertEqual(steps[0].lines, [("Its own", "20 damage")])
        # Status types from others belong to the bonus for them, not to status damage.
        built = setup({"Impact": 100}, ("per_status", 0.5, False, "Overload"), status=0.5, timing=Timing(5), statuses=4)
        step, = (s for s in explain.factors(built, DUMMY, against(built)) if s.name == "Bonus for status types")
        self.assertAlmostEqual(step.body, 3.5, places=1)
        # What counts twice on bows is not listed for others.
        rate = ("fire_rate", 0.55, False, "Shred"), ("fire_rate_bow", 0.55, False, "Shred")
        for bow, count in ((False, 1), (True, 2)):
            built = setup({"Void": 1}, *rate, timing=Timing(1, 1, 0.5, charge=0.5, bow=bow))
            step, = (s for s in explain.factors(built, DUMMY, against(built)) if s.name == "Shots a second")
            self.assertEqual(len(step.lines), count)

    def test_what_mods_are_worth(self):
        built = setup({"Slash": 100}, *self.BUILD, ("one_shot", 1, False, "Acuity"), crit=0.2, times=2, timing=Timing(5))
        worth = dict(explain.worth(built, GUNNER, Toughness(1e6)))
        self.assertAlmostEqual(worth["Serration"], 1 - 1 / 2.65)
        self.assertEqual((worth["Split Chamber"], worth["Bane of Corpus"]), (0, 0))
        said = explain.remarks(built, GUNNER, against(built, GUNNER), list(worth.items()))
        self.assertIn("Split Chamber: the multishot does nothing here, because Acuity locks it.", said)
        self.assertIn("Bane of Corpus does nothing against this enemy.", said)
        best = dict(explain.next_best(built, GUNNER, Toughness(1e6)))
        self.assertAlmostEqual(best["damage"], 1 / 2.65)

    def test_crits_against_attrition(self):
        built = setup({"Slash": 100}, ("non_crit", 10, False, "Devouring Attrition"), crit=0.3, times=2, timing=Timing(5))
        self.assertLess(dict(explain.next_best(built, DUMMY, ENDLESS))["critical chance"], 0)
        self.assertIn("only works on hits that do not crit", explain.remarks(built, DUMMY, against(built), [])[0])

    def test_every_stat_has_words(self):
        stats = {effect[0] for effects in EFFECTS.values() for effect in effects}
        self.assertEqual(stats - set(explain.WORDS) - {"Toxin"}, set())
        self.assertEqual(set(NEEDS) - set(EFFECTS), set())
        self.assertFalse(set(EFFECTS) & set(LEFT_OUT))
        self.assertEqual(explain.worded(Bonus("vs Grineer", 0.3)), "×1.30 to Grineer")
        self.assertEqual(explain.worded(Bonus("crit_chance", 1.636363)), "+163.6% critical chance")


class EnemyTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(at_level(GUNNER, 1), Toughness(300, 0, 500, 0))
        normal, eximus = at_level(GUNNER, 100), at_level(GUNNER, 100, True, True)
        self.assertEqual((round(normal.health, 1), normal.armor), (83817.5, 2700))
        self.assertEqual((round(eximus.health, 1), round(eximus.overguard, 1)), (1257263.2, 195098.1))
        self.assertAlmostEqual(at_level(GUNNER, 100, True).health, normal.health * 2.5)
        self.assertEqual(at_level(ENEMY["Lancer"], 1).armor, 200)  # never less, if it has any
        self.assertAlmostEqual(armor_lets_through(2700), 0.1)
        self.assertEqual(armor_lets_through(0), 1)
        for enemy in ENEMIES:
            self.assertIn(enemy.faction, FACTIONS)
            for eximus in (False, True):
                health = [at_level(enemy, level, eximus=eximus).health for level in range(1, 300)]
                self.assertEqual(health, sorted(health), enemy.name)


ARMORY = Armory({
    "guns": {"dread": {"charge": 0.5, "reload": 0.7, "magazine": 1, "bow": True}, "zarr": {"alt": 3}},
    "per_status": {"dread": [["Charged Attack", False, 0.5, False], ["Incarnon Form", True, 1, False]]},
    "stances": {"crimsondervish": {"Neutral": [14, 5, 2, {}], "Forward": [8, 4, 0, {"Slash": 0.25}]}},
    "incarnon": {"dread": {
        "normal": [{"name": "Charged Shot", "damage": {"Slash": 336}, "crit": 0.5, "crit_damage": 2, "status": 0.2,
                    "charge_time": 0.5, "rate": 0.83, "listed_rate": 1, "trigger": "Charge"}],
        "form": {"charges": 20, "attacks": [
            {"name": "Incarnon Form", "damage": {"Heat": 400}, "crit": 0.5, "crit_damage": 3, "status": 0.3, "head": 1,
             "charge_time": 0.6, "rate": 0.77, "listed_rate": 1.5, "trigger": "Charge"},
            {"name": "Blast", "damage": {"Heat": 50}, "area": True, "one_per_shot": True}]},
        "tiers": [[{"n": "Incarnon Form", "text": "", "fx": []}],
                  [{"n": "A", "text": "", "fx": [["base_damage", 70, False, "both"]]},
                   {"n": "B", "text": "", "fx": [["base_magazine", 21, False, "normal"], ["damage", 1, True, "incarnon"]]}]]}}})


class ModesTest(unittest.TestCase):
    def test_incarnon_forms(self):
        bow = {"n": "Dread", "slot": "Primary", "fits": ["Bow"], "cc": 0.5, "cd": 2, "rate": 1, "trigger": "CHARGE",
               "at": [["Charge", {"Slash": 336}, 1, False, 0.2]]}
        normal, form = modes_of(bow, ARMORY)
        self.assertEqual([(m.name, m.incarnon, len(m.parts)) for m in (normal, form)],
                         [("Charged shot", False, 1), ("Incarnon form", True, 2)])
        self.assertEqual((normal.parts[0].per_status, normal.parts[0].own_per_status), (0.5, False))
        self.assertTrue(form.parts[0].own_per_status and form.parts[1].single and form.timing.once)
        self.assertEqual((form.parts[0].name, form.parts[1].name), ("Direct hit", "Explosion"))
        self.assertAlmostEqual(fire(Setup(normal.parts, [], normal.timing)).rate, 1 / 1.2)
        result = against(Setup(form.parts, bonuses(("multishot", 1)), form.timing), GUNNER)
        self.assertEqual([s.count for s in result.sheets], [2, 1])
        tiers = ARMORY.incarnon("DREAD")["tiers"]
        self.assertEqual(perk_bonuses(tiers, [1, 1], True), bonuses(("base_damage", 70, False, "A")))
        self.assertEqual([b.stat for b in perk_bonuses(tiers, [1, 2], True)], ["damage"])
        self.assertEqual([b.stat for b in perk_bonuses(tiers, [1, 2], False)], ["base_magazine"])
        self.assertEqual(perk_bonuses(tiers, [0, 0], False), [])
        blast = [[{"n": "C", "text": "", "fx": [["crit_chance", 2.5, True, "charge"]]}]]
        self.assertEqual([len(perk_bonuses(blast, [1], True, charge)) for charge in (False, True)], [0, 1])

    def test_guns_without_more_data(self):
        gun = {"n": "Zarr", "slot": "Primary", "fits": ["Rifle"], "cc": 0.2, "cd": 2, "rate": 1.7, "trigger": "SEMI", "mag": 3,
               "reload": 2.5, "at": [["Semi", {"Blast": 20}, 1, False, 0.2], ["Semi, explosion", {"Blast": 600}, 1, True, 0.2],
                                     ["Mode 2, semi", {"Impact": 40}, 10, False, 0.1]]}
        first, second = modes_of(gun, Armory())
        self.assertEqual((len(first.parts), first.timing.magazine, first.parts[1].per_status), (2, 3, 0))
        self.assertEqual((second.name, second.timing.rate), ("Alternate fire, semi", 0))
        self.assertEqual(modes_of(gun, ARMORY)[1].timing.rate, 3)

    def test_melee(self):
        sword = {"n": "Skana", "slot": "Melee", "fits": ["Melee"], "cc": 0.05, "cd": 1.5, "rate": 0.8, "trigger": "",
                 "windup": 0.6, "stance": ["SWORDS_STANCE"],
                 "at": [["Normal attack", {"Slash": 100, "Impact": 20}, 1, False, 0.16],
                        ["Heavy attack", {"Slash": 600}, 1, False, 0.16], ["Slam", {"Slash": 200, "Impact": 40}, 1, True, 0.16],
                        ["Heavy slam", {"Slash": 360}, 1, True, 0.16]]}
        modes = modes_of(sword, ARMORY, "Crimson Dervish")
        self.assertEqual([m.kind for m in modes], ["melee"] * 4 + ["heavy", "slam", "heavy slam"])
        self.assertAlmostEqual(modes[0].stance, 2.8)
        self.assertAlmostEqual(modes[0].timing.rate, 2.5 * 0.8)
        self.assertEqual(modes[1].parts[0].forced, {"Slash": 0.25})
        self.assertTrue(modes[1].notes and not modes[0].notes)
        # Slams have a type of their own.
        self.assertEqual([m.parts[0].damage for m in modes[5:]], [{"Impact": 240}, {"Blast": 360}])
        stances = {"/a": ["Crimson Dervish", "Swords"], "/b": ["Carving Mantis", "Dual Swords"]}
        self.assertEqual(stances_for(sword, stances), {"/a": "Crimson Dervish"})
        self.assertEqual(stances_for({"stance": ["STAVES_STANCE"]}, {"/c": ["Clashing Forest", "Staves"]}),
                         {"/c": "Clashing Forest"})


class RivenTest(unittest.TestCase):
    def test_rolls(self):
        values, middle = {"WeaponDamageAmountMod": 0.018333, "WeaponCritChanceMod": 0.016666,
                          "WeaponAmmoEfficiency": -0.005}, riven.FULL / 2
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
        self.assertGreater(riven.stats([[["WeaponAmmoEfficiency", middle], zoom], []], 8, values, 1)[0][1], 0)
        self.assertEqual(riven.family({"slot": "Primary", "fits": ["PRIMARY", "Shotgun"]}), "Shotgun")

    def test_cards(self):
        """Three Rivens whose cards in the game are known."""
        shown = {
            "Croni-visitio": (
                1.1, [["Damage", 0.0183, "visi", "ata", 40881867, "+154.2%"], ["Shock", 0.01, "vexi", "tio", 176959, "+83.5%"],
                      ["Speed", 0.0061, "croni", "dra", 257573658, "+53.7%"]],
                [["Puncture", 0.0133, "insi", "cak", 400514956, "-96.2%"]]),
            "Feva-concido": (
                1, [["Reload", 0.005555, "feva", "tak", 1031084030, "+40.9%"], ["Flight", 0.01, "conci", "nak", 979115818, "+73.1%"],
                    ["Cold", 0.01, "geli", "do", 287446961, "+64.4%"]], []),
            "Hexa-vexitin": (
                1.3, [["Shock", 0.01, "vexi", "tio", 258268665, "+104%"], ["Magazine", 0.005555, "arma", "tin", 57385833, "+55.5%"],
                      ["Status", 0.01, "hexa", "dex", 590970762, "+110.8%"]],
                [["Ammo", 0.00555, "ampi", "bin", 462255655, "-48%"]])}
        for name, (disposition, bonuses, drawbacks) in shown.items():
            catalog = Catalog({"items": {"/Gun": {"n": "Gun", "om": disposition}, "/Kind": {"n": "Rifle Riven Mod"}}, "recipes": {},
                               "relics": {}, "sets": {}, "nodes": {}, "kinds": {}, "rivens": {"/Kind": {
                                   tag: [base, f"|val|% {tag}", start, end] for tag, base, start, end, _, _ in bonuses + drawbacks}}})
            entry = {"type": "/Kind", "weapon": "/Gun", "rank": 8, "cycled": 0, "mastery": 8, "polarity": "AP_TACTIC",
                     "rolls": [[[stat[0], stat[4]] for stat in side] for side in (bonuses, drawbacks)]}
            card = riven.read(0, entry, catalog, [("/Gun", "A"), ("/Modular", "B")])
            self.assertEqual((card.title, card.polarity, card.used), (f"Gun {name}", "Naramon", [("Gun", "A"), ("Gun", "B")]))
            self.assertEqual([(s.text, s.drawback) for s in card.stats],
                             [(f"{s[5]} {s[0]}", s in drawbacks) for s in bonuses + drawbacks])
            unranked = riven.read(0, {**entry, "rank": 0}, catalog)
            self.assertEqual([s.best for s in unranked.stats], [s.text for s in card.stats])
            self.assertNotEqual(unranked.stats[0].text, card.stats[0].text)
        self.assertEqual((card.stats[0].low, card.stats[0].high), ("+98.7%", "+120.7%"))
        self.assertEqual(card.summary, "+104% Shock, +55% Magazine, +111% Status, -48% Ammo")
        entry["rolls"][0][0] = ["WeaponBrandNewMod", 5]
        card = riven.read(0, entry, catalog)
        self.assertEqual((card.title, card.stats[0].text), ("Gun", "Brand New"))

    def test_other_units(self):
        for line, amount, text in (("|val| Damage to Corpus", 0.483, "×1.48 Damage to Corpus"), ("|val| Range", 2.21, "+2.2 Range"),
                                   ("|val| Damage to Corpus", -0.39, "×0.61 Damage to Corpus"), ("|val|s Combo", -4, "-4s Combo"),
                                   ("|val|% Weapon Recoil", -0.85, "-85% Weapon Recoil")):
            self.assertEqual(riven.written(line, amount), text)

    def test_effects(self):
        # Elements combine from the last line up.
        rolled = [["Heat", 0.9], ["fire_rate", 0.5], ["Cold", 0.8]]
        self.assertEqual([stat for stat, *_ in riven.effects(rolled, {"slot": "Primary", "fits": ["Rifle"]})],
                         ["fire_rate", "Cold", "Heat"])
        self.assertIn(["fire_rate_bow", 0.5, False], riven.effects(rolled, {"slot": "Primary", "fits": ["Bow"]}))
        self.assertIn(["crit_chance_heavy", 1, False], riven.effects([["crit_chance", 1]], {"slot": "Melee", "fits": []}))


class ArsenalTest(unittest.TestCase):
    def test_mod_lines(self):
        for line, effects in {
            "+165% Damage": [["damage", 1.65, False]],
            "+120% Melee Damage": [["damage", 1.2, False]],
            "+90% <DT_FIRE_COLOR>Heat": [["Heat", 0.9, False]],
            "x1.55 Damage to Grineer": [["vs Grineer", 0.55, False]],
            "x1.3 Damage to the Murmur": [["vs Murmur", 0.3, False]],
            "+200% Critical Chance (x2 for Heavy Attacks)": [["crit_chance", 2.0, False],
                                                               ["crit_chance_heavy", 2.0, False]],
            "+55% Fire Rate (x2 for Bows)": [["fire_rate", 0.55, False], ["fire_rate_bow", 0.55, False]],
            "+30% Reload Speed": [["reload_speed", 0.3, False]], "+60% Magazine Capacity": [["magazine", 0.6, False]],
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
        arcanes = read_arcanes([{"uniqueName": "/a", "name": "Primary Deadhead", "levelStats": [{"stats": []}] * 5 + [{"stats": lines}]},
                                {"uniqueName": "/b", "name": "Arcane Grace", "levelStats": [{"stats": []}]}])
        self.assertEqual(list(arcanes), ["/a"])
        card = arcanes["/a"]
        self.assertEqual((card["top"], card["for"], card["no"]), (5, "PRIMARY", []))
        # Its permanent effects are listed twice, but count once.
        self.assertEqual([[stat, round(x, 6), when] for stat, x, when in card["fx"]],
                         [["damage", 3.6, True], ["headshot", 0.3, False]])

        # The first part of it grows with the rank.
        self.assertEqual(effects_at({"top": 5, "fx": [["damage", 3.6, True], ["one_shot", 1, False]]}, 2),
                         [["damage", 1.8, True], ["one_shot", 1, False]])

    def test_uneven_ranks(self):
        levels = [{"stats": ["+40% Damage"]}, {"stats": ["+50% Damage", "+30% to Headshot Multiplier"]}]
        card = read_arcanes([{"uniqueName": "/a", "name": "Primary Deadhead", "levelStats": levels}])["/a"]
        self.assertEqual(effects_at(card, 0), [["damage", 0.4, False]])
        self.assertEqual(len(effects_at(card, 1)), 2)

    def test_cards_that_cannot_be_read(self):
        def card(name, line, about=()):
            return {"uniqueName": "/" + name, "name": name, "type": "PRIMARY", "compatName": "Rifle",
                    "levelStats": [{"stats": [line]}], "description": list(about), "modSet": "/Sets/VigilanteSetMod"}

        mods = read_mods([card("Hunter Munitions", "+30% chance to apply <DT_SLASH_COLOR> on Critical"),
                          card("Acid Shells", "Enemies explode on death, dealing 450 Damage"),
                          card("Semi-Rifle Cannonade", "+240% Damage", ["Fire Rate cannot be modified."])])
        self.assertEqual([mods[f"/{name}"]["fx"] for name in ("Hunter Munitions", "Acid Shells", "Semi-Rifle Cannonade")],
                         [[["slash_on_crit", 0.3, False]], [], [["damage", 2.4, False], ["fixed_rate", 1, False]]])
        self.assertEqual((mods["/Hunter Munitions"]["no"], mods["/Acid Shells"]["no"]), ([], ["only after the kill"]))
        self.assertEqual(set_bonuses(mods.values()), [("crit_up", 0.05 * 3, False, "Vigilante set")])
        pair = [{"set": "Sacrifice", "fx": [["crit_chance", 2.2, False]]}, {"set": "Sacrifice", "fx": [["damage", 1.1, False]]}]
        self.assertEqual([round(x[1], 3) for x in set_bonuses(pair)], [0.55, 0.275])
        self.assertEqual(set_bonuses(pair[:1]), [])

    def test_damage_on_the_card(self):
        def attacks(impact, tags=()):
            return read_attacks({"productCategory": "LongGuns", "totalDamage": 1000, "multishot": 1, "procChance": 0.2,
                                 "damagePerShot": [100, 850, 50, 0], "compatibilityTags": tags,
                                 "behaviours": [{"impact": impact}]}, {})

        full = {"Impact": 100, "Puncture": 850, "Slash": 50}
        half = {"DT_IMPACT": 50, "DT_PUNCTURE": 425, "DT_SLASH": 25}
        self.assertEqual(attacks(half, ["AOE"]), [["Attack", full, 1, False, 0.2]])
        self.assertEqual(attacks({}, ["AOE"]), [["Attack", full, 1, True, 0.2]])
        self.assertEqual(attacks({"DT_IMPACT": 300})[0][1], {"Impact": 300})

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
        self.assertEqual(mods["/Mods/Reload"]["fx"], [["reload_speed", 0.3, False]])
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


class NewWeaponsTest(unittest.TestCase):
    """Weapons only Warframe's own export has."""

    def weapon(self, name, group="LongGuns", **more):
        return {"uniqueName": "/New/" + name, "name": name, "productCategory": group, "damagePerShot": [10, 20, 30] + [0] * 20,
                "totalDamage": 60, "criticalChance": .2, "criticalMultiplier": 2, "procChance": .3, "fireRate": 2, "trigger": "SEMI",
                "magazineSize": 8, "reloadTime": 1, "multishot": 5, **more}

    def read(self, own, new=None):
        text = {"/Rauta": "RAUTA", "/Semi": "SEMI", "/Lotus/Language/Menu/Loadout_TriggerSemiAuto": "SEMI"}
        raw = {"/Rauta": {**self.weapon("/Rauta"), "holsterCategory": "SHOTGUN", "compatibilityTags": ["SEMI_AUTO"], "multishot": 8,
                          "behaviours": [{"stateName": "/Semi", "fireIterations": 8, "impact": {"DT_IMPACT": 1}}]}}
        before = read_weapons(dict(raw), text)
        fill_in(raw, text, own, new or {})
        found = read_weapons(raw, text)
        self.assertEqual(found["/Rauta"], before["/Rauta"])
        return found

    def test_a_version_of_a_known_weapon(self):
        found = self.read([self.weapon("Rauta Prime")])["/New/Rauta Prime"]
        self.assertEqual((found["fits"], found["note"]), (["PRIMARY", "Shotgun"], CARD_ONLY))
        self.assertEqual(found["at"], [["Semi", {"Impact": 10, "Puncture": 20, "Slash": 30}, 5, False, .3]])
        self.assertEqual(modes_of(found, Armory())[0].notes, [CARD_ONLY])

    def test_what_the_armory_says(self):
        new = {"vondar": {"holster": "SHOTGUN", "tags": [], "note": "No alternate fire."}, "dabormu": {"tags": ["TONFA_STANCE"]}}
        found = self.read([self.weapon("Vondar"), self.weapon("Dabormu", "Melee", heavyAttackDamage=600, windUp=.7, multishot=1)], new)
        self.assertEqual((found["/New/Vondar"]["fits"], found["/New/Vondar"]["note"]), (["PRIMARY", "Shotgun"], "No alternate fire."))
        dabormu = found["/New/Dabormu"]
        self.assertEqual((dabormu["stance"], [a[0] for a in dabormu["at"]]), (["TONFA_STANCE"], ["Normal attack", "Heavy attack"]))
        self.assertNotIn("note", dabormu)

    def test_what_is_left_out(self):
        own = [self.weapon("Unheard Of"), self.weapon("Pet Gun", "SentinelWeapons"), self.weapon("Exalted", excludeFromCodex=True, criticalChance=1),
               {**self.weapon("Chamber", "Pistols"), "uniqueName": "/Lotus/SUModularSecondarySet1/Barrel"}, self.weapon("Sidearm", "Pistols")]
        self.assertEqual(set(self.read(own)), {"/Rauta", "/New/Sidearm"})


if __name__ == "__main__":
    unittest.main()
