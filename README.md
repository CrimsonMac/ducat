# Data for Ducat

Lists that [Ducat](https://github.com/CrimsonMac/ducat) downloads when one of its pages needs them.

## baro.json

What the Void Trader in Warframe sold on every visit, for the Baro page.

- `days`: the dates of his visits, oldest first
- `items`: for each item its name `n`, type `k`, price in ducats `d` and credits `c`, and the visits `v` he brought it, as positions in `days`. `a` means he always has it.

The visits up to September 2026 come from the [WARFRAME Wiki](https://wiki.warframe.com/w/Module:Baro/data) and its contributors, turned into this shorter form; newer ones were recorded from the game's public data.

## armory.json

What the game's own exports leave out about weapons and Warframes, for the Damage and Builds pages.

- `guns`: charge times, ammo for each shot, beams, the fire rate of alternate fire
- `stances`: for each combo the multiplier of all its hits together, the number of hits, how long it takes and which status effects it always causes
- `per_status`: how bonuses for each status type on the enemy count for an attack
- `incarnon`: attacks in both forms and the evolutions, with what they do in the terms of Ducat's calculator
- `frames`: health, shields, armor and energy a Warframe gains until rank 30, for those that differ from the usual 100, 100, 0 and 50
- `new`: which kind of weapon the newest ones are, until the export Ducat uses has them

It comes from the [WARFRAME Wiki](https://wiki.warframe.com/) and its contributors: the pages of the weapons, stances and Incarnon Genesis adapters, the page about Condition Overload, and the wiki's weapon, stance and Warframe modules, as of 29 December 2026. It was turned into this shorter form.

## License

Like the wiki's text, these files are available under [CC BY-NC-SA 3.0](https://creativecommons.org/licenses/by-nc-sa/3.0/). That applies to this branch only, not to Ducat itself.
