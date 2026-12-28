"""What a Warframe's build adds up to. The expected numbers are the examples of the Warframe wiki."""

import unittest

from ducat.core import frames
from ducat.core.frames import Card, calculate, cost, effective_health, shard
from ducat.data.frames import Frames, read_cards, read_frames, read_sets

VOLT_PRIME = (370, 555, 135, 300)
INAROS_PRIME = (2415, 0, 200, 190)
EQUINOX = (370, 370, 135, 225)
UMBRA = "/Lotus/Upgrades/Mods/Sets/Umbra/UmbraSetMod"
FLOW = Card("Primed Flow", ["+185% Energy Max"])
STRENGTH = Card("Transient Fortitude", ["+55% Ability Strength", "-27.5% Ability Duration"])


def values(base, *cards, shards=()):
    totals, sometimes = calculate(base, 1, cards, [shard(frames.SHARD + end) for end in shards])
    return {stat: round(total.value, 4) for stat, total in totals.items()}, sometimes


class FramesTest(unittest.TestCase):
    def test_mods_add_up_and_flat_bonuses_come_last(self):
        self.assertEqual(values(VOLT_PRIME, Card("Flow", ["+100% Energy Max"]))[0]["energy"], 600)
        self.assertEqual(values(VOLT_PRIME, FLOW)[0]["energy"], 855)
        self.assertEqual(values(VOLT_PRIME, FLOW, shards=["WarframeEnergyMaxMythic"])[0]["energy"], 930)
        found, _ = values(EQUINOX, Card("Redirection", ["+100% Shield Capacity"]), Card("Steel Fiber", ["+100% Armor"]))
        self.assertEqual((found["shield"], found["armor"]), (740, 270))

    def test_abilities(self):
        found, _ = values(VOLT_PRIME, STRENGTH, Card("Precision Intensify", ["+90% Ability Strength for your 4th Ability"]),
                          shards=["WarframeAbilityStrength", "WarframeAbilityStrengthMythic"])
        self.assertEqual((found["strength"], found["duration"], found["strength 4"]), (1.8, 0.725, 2.7))
        self.assertEqual(values(VOLT_PRIME)[0]["strength 4"], 0)
        self.assertEqual((cost(100, 1.3), cost(100, 1.9), cost(100, 0.45)), (70, 25, 155))

    def test_umbral_mods_make_each_other_stronger(self):
        cards = [Card("Umbral Vitality", ["+100% Health", "+11% Tau Resistance"], UMBRA),
                 Card("Umbral Intensify", ["+44% Ability Strength"], UMBRA), Card("Umbral Fiber", ["+100% Armor"], UMBRA)]
        found, _ = values(VOLT_PRIME, *cards)
        self.assertEqual((found["health"], found["armor"], found["strength"]), (1036, 378, 1.77))
        self.assertEqual(values(VOLT_PRIME, *cards[:2])[0]["strength"], 1.55)
        self.assertEqual(values(VOLT_PRIME, cards[0])[0]["health"], 740)

    def test_auras(self):
        physique = Card("Physique", ["Squad gains +20% Maximum Health"])
        drift = Card("Coaction Drift", ["Squad benefits +15% more from Auras", "You benefit an additional +15% from Auras"])
        self.assertAlmostEqual(values(INAROS_PRIME, physique)[0]["health"], 2415 + 483)
        self.assertAlmostEqual(values(INAROS_PRIME, drift, physique)[0]["health"], 2415 + 638.7675)
        found, _ = values(VOLT_PRIME, Card("Dreamer's Bond", ["Squad receives +0.3 Energy Regen/s and +1.5 Health Regen/s"]))
        self.assertEqual((found["energy regen"], found["health regen"]), (0.3, 1.5))
        donation = Card("Power Donation", ["You lose 30% Ability Strength", "Squadmates gain 30% Ability Strength"])
        self.assertEqual(values(VOLT_PRIME, donation)[0]["strength"], 0.7)

    def test_arcanes_that_turn_one_stat_into_another(self):
        bellicose = Card("Arcane Bellicose", ["Gain 6% Ability Strength for every 250 Max Health up to 72%."])
        self.assertEqual(values((2980, 0, 0, 0), bellicose)[0]["strength"], 1.72)
        self.assertEqual(values((9000, 0, 0, 0), bellicose)[0]["strength"], 1.72)
        self.assertEqual(values((1000, 0, 0, 0), bellicose)[0]["strength"], 1.24)
        expertise = Card("Arcane Expertise", ["100% of Ability Strength modifiers are also applied to Max Shields."])
        found, sometimes = values((370, 100, 0, 0), expertise, STRENGTH, Card("Redirection", ["+100% Shield Capacity"]))
        self.assertEqual((found["shield"], sometimes), (255, []))
        battery = Card("Arcane Battery", ["Gain 0.30 maximum Energy per Armor point, up to 1000 Energy."])
        self.assertEqual(values((1, 1, 1000, 100), battery)[0]["energy"], 400)
        self.assertEqual(values((1, 1, 9000, 100), battery)[0]["energy"], 1100)

    def test_shields_can_be_taken_away(self):
        self.assertEqual(values(VOLT_PRIME, Card("Catalyzing Shields", ["x0.20 Max Shield Capacity"]))[0]["shield"], 111)
        persistence = Card("Arcane Persistence", ["Remove all Shields. If Armor is above 700: Cannot be hit"])
        self.assertEqual(values(VOLT_PRIME, persistence)[0]["shield"], 0)
        # Without shields or energy, nothing gives any.
        found, _ = values((2415, 0, 200, 0), FLOW, shards=["WarframeShieldMax", "WarframeEnergyMax"])
        self.assertEqual((found["shield"], found["energy"]), (0, 0))

    def test_what_depends_on_the_mission_is_named(self):
        cards = [Card("Molt Augmented", ["On Kill:\n+0.24% Ability Strength. Stacks up to 250x."]),
                 Card("Growing Power", ["On Status Effect with Weapon:\nSquad increases personal Ability Strength by 25% for 6s."]),
                 Card("Razorwing", ["Gains 50% Ability Range"], own=True), Card("Shepherd", ["Squad's Companions receive +180 Armor"]),
                 Card("Corrosive Projection", ["Enemies lose -18% Armor"])]
        found, sometimes = values(VOLT_PRIME, *cards)
        self.assertEqual((found["strength"], sometimes), (1, ["Molt Augmented", "Growing Power"]))

    def test_sources(self):
        shards = [shard(frames.SHARD + "WarframeEnergyMax")] * 2
        totals, _ = calculate(VOLT_PRIME, 1, [FLOW], shards)
        self.assertEqual(totals["energy"].sources(), ["Primed Flow +185%", "2 × Azure shard +50"])
        self.assertAlmostEqual(effective_health(totals), 370 * 1.45 + 555 * 2)

    def test_shards(self):
        self.assertEqual(shard(frames.SHARD + "MeleeCritDamageMythic").text, "+37.5% Melee Critical Damage")
        blast = shard(frames.SHARD + "WarframeHPBoostFromImpactMythic")
        self.assertEqual((blast.name, blast.text), ("Tauforged Topaz", "+2 Max Health for each kill with Blast, up to 450"))
        self.assertEqual(shard("/Lotus/New").name, "Archon")
        for end in frames.SHARDS:
            self.assertNotIn("{", shard(frames.SHARD + end).text + shard(frames.SHARD + end + "Mythic").text)

    def test_reading_the_export(self):
        cards = read_cards(
            [{"uniqueName": "/m", "name": "Vitality", "type": "WARFRAME", "compatName": "WARFRAME", "fusionLimit": 1, "modSet": "/s",
              "levelStats": [{"stats": ["+50% <DT_X>Health"]}, {"stats": ["+100% <DT_X>Health"]}]},
             {"uniqueName": "/a", "name": "Fused", "type": "WARFRAME", "compatName": "Volt", "description": ["Same\r\nalways"]},
             {"uniqueName": "/t", "name": "Stance", "type": "STANCE", "levelStats": [{"stats": ["Moves"]}]}],
            [{"uniqueName": "/x", "name": "Molt", "levelStats": [{"stats": ["On Kill:\r\n+1 Arcane Revive", "+1 Arcane Revive"]}]}])
        self.assertEqual(cards["/a"], {"n": "Fused", "k": "WARFRAME", "top": 0, "at": [["Same\nalways"]], "for": "Volt"})
        self.assertEqual((cards["/t"]["at"], cards["/x"]["at"]), ([], [["On Kill:"]]))
        warframes, abilities = read_frames(
            [{"uniqueName": "/volt", "name": "VOLT PRIME", "productCategory": "Suits", "health": 270, "shield": 455, "armor": 135,
              "power": 200, "abilities": [{"abilityUniqueName": "/shock", "abilityName": "Shock"}]},
             {"uniqueName": "/bird", "name": "Odonata", "productCategory": "SpaceSuits"}],
            [{"uniqueName": "/hack", "abilityName": "Ballistic"}],
            {"/volt": {"abilities": [{"uniqueName": "/shock", "energyRequiredToActivate": 15}]}}, {})
        self.assertEqual(abilities, {"/hack": ["Ballistic", None], "/shock": ["Shock", 15]})
        data = Frames({"cards": cards, "sets": read_sets([{"uniqueName": "/s", "numUpgradesInSet": 3, "stats": ["1", "2"]}]),
                       "frames": warframes, "abilities": abilities}, {"/volt": [100, 100, 0, 100]})
        self.assertEqual((list(warframes), warframes["/volt"]["n"], data.sets), (["/volt"], "Volt Prime", {"/s": [3, ["1", "2"]]}))
        self.assertEqual(data.at_30("/volt"), [370, 555, 135, 300])
        data.gains = {}
        self.assertEqual(data.at_30("/volt")[3], 250)
        self.assertEqual((data.lines("/m", 0), data.lines("/m", 9), data.lines("/no", 1)), (["+50% Health"], ["+100% Health"], []))


if __name__ == "__main__":
    unittest.main()
