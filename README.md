# Ducat

A lightweight Warframe companion for Linux and Windows. It reads your inventory from the running game and tells you what to do with it: which relics to open, what you can build, and what you can sell without losing something you still need. It also keeps a mission history and the game's logs, shows where connections broke, and calculates damage.

There is no overlay, no account and no browser engine. It sits in the tray and wakes up when the game writes to its log.

- [Features](#features)
- [Requirements](#requirements)
- [Installing](#installing)
- [Using it](#using-it)
- [Is it safe?](#is-it-safe)
- [How it works](#how-it-works)
- [Compatibility and testing](#compatibility-and-testing)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## Features

- **Today.** A short list of what is worth doing now: the best relic for a fissure that is open, items waiting in the Foundry, gear you have every part for, spares worth selling, and Baro Ki'Teer. Each tip says why. Beside it are the open fissures and a checklist of daily, weekly and Nightwave tasks with the time left.
- **Goals.** Pick something you want to build. Ducat shows which parts are missing, which of your relics can hold them, which missions drop the other relics, and what buying the parts costs.
- **Collection.** Everything you own, searchable, with prices, trends, ducats and how many are sold a day. **Spare** shows only copies you can sell; parts still needed for something you have not mastered are held back. **Rivens** lists every Riven with its stats, and the challenge of those that are still veiled.
- **Relics.** Your relics ranked by the parts you still need and the platinum an average run brings.
- **Mastery.** What is missing, ready to build, not at max rank or mastered. Select an item to see its parts, what you have, and which of your relics contain the rest.
- **Baro.** What Baro Ki'Teer sells now, which of it you miss, what sells on for good platinum, and when he brought each thing before, back to his first visits.
- **Builds.** Every build on your Warframes, companions and weapons, searchable by the mods in it. For a Warframe you see what it adds up to: health, shields, armor, energy, ability strength, duration, range and efficiency, and which mod, arcane or Archon Shard each part comes from.
- **Missions.** A history of your missions: the enemies and their level, how long each stage took and how that compares with your other runs, kills, damage and accuracy of everyone in the squad, which enemies you killed, what downed you and when, visits of the Stalker or an Acolyte, relic rewards, the affinity your gear earned, and what was new in your inventory afterwards. The game erases its log at every launch; Ducat keeps this part.
- **Statistics.** Time, success and platinum per hour by mission type, week by week, plus your relic rewards and what downs you most.
- **Connection.** For every session: how often the host stopped answering, squadmates you lost as host, and host changes, with the time and the mission. It also counts them by host.
- **Damage.** Pick a weapon, its mods and an enemy, and see how long a kill takes on weak points and on the body, for every way the weapon can attack, Incarnon forms and melee stances included. Below that, the page takes the build apart: what multiplies what, which mod adds how much, what gets in the way of what, and where the damage comes from. The builds on your own weapons are loaded from your inventory.
- **Log.** The game's log with the important lines in plain words, as it is being written, from an earlier session or from a file. Search it, filter by topic, or show only warnings and errors. One button saves a copy to your downloads folder. The game erases its log at every launch, so Ducat keeps a compressed copy of each session, and saves one after every Arbitration.
- **Real prices.** Prices come from completed sales and are capped at what the item is generally offered for, so neither an absurd listing nor an absurd trade decides them. What hardly sells is not suggested for selling.
- **Notifications**, if you turn them on: a finished Foundry item, Baro Ki'Teer's arrival, or a fissure for a relic that can help one of your goals.
- **Updates itself** with one button, on Linux and Windows.
- **Light.** Nothing polls the game. Live missions are only fetched while the window is open, or for the notifications that need them.

## Requirements

**Windows:** Windows 10 (version 1809) or 11, 64-bit. Nothing else.

**Linux:**
- Warframe running through Steam and Proton
- Python 3.10 or later and PyQt6 (Arch: `sudo pacman -S python-pyqt6 qt6-svg`, Debian/Ubuntu: `sudo apt install python3-pyqt6 python3-pyqt6.qtsvg`, Fedora: `sudo dnf install python3-pyqt6`)

## Installing

### Windows

Download `Ducat-…-setup.exe` from the [latest release](https://github.com/CrimsonMac/ducat/releases/latest) and run it. It installs for your user only and needs no administrator. To use Ducat without installing it, take `Ducat-…-windows.zip` instead, unpack it and start `Ducat.exe`.

The files are not signed, so Windows may warn that it does not know the publisher. **More info → Run anyway** starts it. The release page lists the SHA-256 of each file, and the [build log](https://github.com/CrimsonMac/ducat/actions) shows how it was made from this source.

Remove it under **Settings → Apps**. Your settings and history stay.

### Linux

Download and unpack `ducat-…-linux.tar.gz` from the [latest release](https://github.com/CrimsonMac/ducat/releases/latest), or clone this repository, and run this in its folder:

```sh
./install.sh
```

This adds Ducat to the app menu and the `ducat` command to `~/.local/bin`. It needs no root, and the downloaded folder can be deleted afterwards. `./install.sh --uninstall` removes it and keeps your settings and history.

To try it without installing, run `bin/ducat`.

## Using it

Start Ducat and press **Connect inventory** on the Today page. Then start Warframe, or visit a relay if it is already running.

**When it updates.** The game downloads your inventory when you log in, when you go to or leave a relay, dojo or town, and sometimes after missions. Ducat follows within seconds. In between, it shows the last download, and the line at the bottom left says how old that is.

**Spares.** A prime part counts as spare once you have more than you need for the items you have not mastered or built. **Settings → Spare copies of each prime part to keep** holds back more.

**Closing the window** keeps Ducat in the tray, where it goes on recording missions. This can be turned off in Settings, which also has **Start when I log in**.

**Updates.** Ducat looks for a new version once a day and shows an **Update** button at the bottom right when there is one. It closes, updates and starts again. **Help → Check for updates** looks right away, and Settings can turn the daily look off. The download has to match the checksum GitHub publishes for it. Copies that were not installed with the setup or `install.sh` get a link to the download page instead.

**Older logs.** If you kept copies of EE.log, add their missions with **File → Import missions from logs**, or with `ducat --import-logs EE-1.log EE-2.log`. `ducat --quit` closes the running copy.

**Checklist.** Sortie, Archon Hunt, Netracells, Steel Path incursions, the Ayatan hunt, Clem and Kahl are ticked off by themselves once your inventory shows they are done. Tick the others yourself; ticks go away when the task comes back. Right-click a task to hide it.

**Goals.** The chances for missions are for one reward and count every relic that can hold a missing part. Relics from bounties are not included. If you already own the item, the goal is one more of it.

**Baro.** "Why buy it" puts gear you need for mastery first, then mods you do not have, then things that sell on for at least 12 platinum per 100 ducats and find buyers. Whether you own a cosmetic is known after the game's next inventory download. The list of his earlier visits is updated from time to time; what he sells now always comes from the game itself.

**Connection.** "Host lost" means the host stopped answering for 20 seconds. "Host changes" also counts hosts who simply left, but not the end of a bounty, when the game sends everyone to a hub of their own. Sessions show up from the first log Ducat has read; import older logs to add theirs.

**Rivens.** Choose **Rivens** in the list of types on the Collection page. The table shows the stats a Riven has at rank 8, so that you can compare them; select one to see its card with the exact numbers, what each stat could have rolled, and the builds that use it. The search finds stats too: `burston multishot`. Prices are not shown, because no two Rivens are the same.

**Kept logs.** They are kept while Ducat runs, up to 500 MB, and the oldest are deleted first. Change that under **Settings → Game log**. Logs contain the names and internet addresses of people you played with, so think twice before you share one.

**Arbitrations.** When one is over, Ducat saves the log as it is then, whether or not you keep the logs of whole sessions. These copies are compressed too, are never deleted by Ducat, and can be opened from the list on the Log page. A mission of over an hour can take more than 15 MB. **Save a copy** turns one back into a plain `.log` for other programs. To stop this, untick **Save the log after every Arbitration** in Settings.

**Finding the log.** **Open folder** on the Log page shows the log you are looking at in your file manager, whether it is the game's own or a saved one.

**Saving the log.** **Save a copy** on the Log page, in the File menu or in the tray menu puts the current log in your downloads folder as `EE-2026-12-24_21-35-10.log`, with the date and time of saving. Kept logs are saved under the time their session began.

**Reading the log.** **Highlights** shows the lines Ducat can explain. Select one and press **Show the lines around it** to see what else happened at that moment.

**Damage.** The game does not log or show other programs the damage you deal, so this page calculates it.

- **Your builds** loads what is on the weapon in the game, with exilus mod, arcane and stance. Evolutions are filled in by themselves, and follow the game when you change them there. Put mods in the same order as in the game when you try something else, because the order decides how elements combine. For a Riven, choose **Riven** in a mod slot and enter the numbers from its card. Weapons built from parts (Kitguns and Zaws) are not in the list.
- **TTK** is the time to kill, from the first shot. Ducat plays the fight out up to 200 times with random crits and status effects, and shows the one in the middle. Point at a time to see how much it varies. It assumes that every shot hits. **DPS** is the damage a second to the enemy's health once status effects have built up, with the time for reloading.
- **How it adds up** lists the steps from the weapon's own damage to the damage a second. Everything within a step is added up; the steps multiply each other. Click one to see which mods are in it.
- **Mods** shows how much damage goes when you take a mod out, and what more of a bonus would still add.
- **New weapons** show up as soon as the game has them. At first Ducat may only know what is on their card; Notes says so.
- **Notes** says when bonuses count that you do not have all the time, and lists what Ducat leaves out. Mods it cannot count are always listed there. **Count temporary bonuses** turns the first kind off.
- Set bonuses count the pieces on this weapon only. Enter Warframe abilities under **Buffs from Warframes and others**.

**Missions.** Everything comes from the game's log and from comparing your inventory before and after, so some of it is not always there. The number of enemies is only in the log of the host. Your Warframe is only named when you play alone or use the Parazon's grapple; the list of affinity shows your gear in any case. If the game sends no inventory between two missions, what they brought is shown together with the last one. The names of your squadmates are stored on your computer only.

**Kills and damage.** The log does not have them, so Ducat reads the score screen while it is open after a mission. That needs the inventory to be connected, and can be turned off in Settings. When it did not work, for example because the screen was closed at once, open **View last mission stats** in the game's menu, and Ducat adds them to your last mission. Older missions stay without. What someone did before they left the squad is missing, as it is in the game. Names, gear and figures of others stay on your computer.

**Builds.** The stats of a Warframe are the ones it has all the time, at rank 30. Mods and arcanes that need something to happen first, like Molt Augmented or Growing Power, are named below the stats instead. So is a Helminth Invigoration. The energy next to an ability is what casting it costs with this build. Companions, archwings and Necramechs are listed with their mods, without stats.

**Keys.** Ctrl+1 to Ctrl+9 and Ctrl+0 open the first ten pages, Ctrl+F searches, Ctrl+S saves a copy of the log.

Files:

| What | Linux | Windows |
|---|---|---|
| Settings | `~/.config/ducat` | `%APPDATA%\Ducat` |
| Last inventory and mission history | `~/.local/share/ducat` | `%LOCALAPPDATA%\Ducat` |
| Kept logs | `~/.local/share/ducat/logs` | `%LOCALAPPDATA%\Ducat\logs` |
| Logs of Arbitrations | `~/.local/share/ducat/logs/arbitrations` | `%LOCALAPPDATA%\Ducat\logs\arbitrations` |
| Downloaded item data and prices | `~/.cache/ducat` | `%LOCALAPPDATA%\Ducat\cache` |

## Is it safe?

Digital Extremes does not approve third-party tools. Its position is that you use them at your own risk, and reading the game's memory is the part most likely to matter. Ducat keeps that part small, but nobody can promise you there is no risk. That is why it asks first, and why everything that does not need your inventory works without it.

What it does:
- opens the game's memory **read-only**, for a moment, after the log says a new inventory has arrived or the score screen has opened;
- keeps item names, counts, ranks, experience, mastery rank, currencies, Foundry timers, the mods and evolutions on your weapons, your Rivens, which cosmetics you own and which daily and weekly missions are done, and drops the rest of the data;
- keeps what the score screen shows about each player: name, gear, kills and the other figures.

What it does not do:
- write to the game, inject anything into it, or send it input;
- look for or store your login, session or account ID;
- contact Digital Extremes' inventory servers, or send your inventory anywhere.

It downloads public data from these addresses, and sends nothing about you:

| Address | For |
|---|---|
| `raw.githubusercontent.com` | item, recipe, relic and weapon data; Baro Ki'Teer's earlier visits, when his page is opened; charge times, stances, Incarnon evolutions and what Warframes gain with their rank, when the Damage or Builds page is opened |
| `api.warframe.market` | names of tradable items |
| `relics.run` | daily sales and asking prices |
| `origin.warframe.com`, `content.warframe.com` | names, recipes and relics that are newer than the item data above; Warframes, new weapons and mod descriptions when the Damage or Builds page is opened |
| `api.github.com`, `github.com` | new versions of Ducat, once a day unless you turn it off |
| `api.warframe.com` | fissures, Baro Ki'Teer and the checklist, while the window is open; also every five minutes in the background if you turn on notifications for fissures or Baro |

## How it works

The game writes `EE.log` as it runs. Ducat watches the file for changes (on Windows it looks every two seconds, because Windows does not report changes to a file that stays open) and picks out missions, relic rewards, lost connections and the line that says an inventory was downloaded, with its size. It then starts a separate process that searches the game's memory for that document, checks it against the size from the log, and exits. If it is not there yet, it tries twice more and then waits for the next download. For the score screen, another such process looks for the table of figures the screen is drawn from.

**Prices.** A price is the middle of the latest completed sales. Ducat looks back until it has 20 of them, at most a week, and lets no single day count for more than five, so one large trade cannot decide it. The result is never more than the middle asking price of the last day: a mod with thousands of copies on offer for 4 platinum is not worth 70 because someone paid that once.

A price also needs buyers. Only things with at least three sales a day are suggested for selling, and the worth of your copies counts no more of them than everyone together sells in a day. A grey price in the Collection means less than one is sold a day.

This was chosen by predicting the sales of one day from the days before it, over two weeks. For things that sell ten times a day or more, the price is typically within 1%, for those with two to ten within 7%, and for the rest within about 15%.

| Folder | What is in it |
|---|---|
| `ducat/game` | the log, kept logs, finding the game, reading the inventory and the score screen |
| `ducat/data` | item data, prices, fissures, weapons, Warframes and mods |
| `ducat/core` | what you own and need, tips, goals, the checklist, mission history, damage, Warframe stats |
| `ducat/system` | what differs between Linux and Windows |
| `ducat/ui` | the window; one file per page in `ducat/ui/pages` |
| `ducat/controller.py` | holds the data and tells the pages what changed |

**Adding a page.** Write a file in `ducat/ui/pages` with a class based on `Page`, draw an icon with the same name in `ducat/resources/icons`, and add the class to the list in `ducat/ui/pages/__init__.py`. The sidebar, menu and shortcut follow from that. `base.py` explains what a page can do.

**Explaining another log line.** Add a `Rule` to the list in `ducat/game/logbook.py`.

**Adding an enemy.** Add a line to `ENEMIES` in `ducat/core/enemies.py`.

Run the tests with `python3 -m unittest discover -s tests -t .`

## Compatibility and testing

Version 0.10.0 is an early version. It is developed on CachyOS with KDE Plasma 6 and Steam from the distribution's packages. Every change is tested automatically on Ubuntu and Windows.

- The log reader was tested on logs from real sessions.
- The inventory reader works with the game itself, on the system above. Sorting out which tasks are done and which mods are on your weapons was checked with that inventory too.
- The score screen was read from the game itself, at the end of missions and opened from the menu, on the system above.
- The stats and names of Rivens were checked against three cards from the game. They have not been compared with a whole collection yet.
- The damage calculator follows the formulas of the Warframe wiki and reproduces its examples, and hits that players measured with Incarnon weapons. **Whole builds have not been compared with the game yet**, and neither have kill times.
- The stats of Warframes follow the formulas of the Warframe wiki too and reproduce its examples. They have not been compared with the Arsenal in the game yet.
- Not documented, so assumed: how fast beams reach full damage (evenly over 0.6 s), how long heavy attacks take after the wind-up (half a second), and that crits and weak points count on Overguard. Bosses that limit the damage they take are not in the list of enemies.
- On Windows, reading an inventory was tested with a stand-in for the game, **not with Warframe itself yet**, and reading the score screen has not been tried.
- Steam as a Flatpak or Snap, other desktops and the Steam Deck have not been tested.

## Troubleshooting

**"Warframe's log was not found."** Start the game once. If it is installed somewhere unusual, choose the file in **Settings → Game log**. On Windows it is `%LOCALAPPDATA%\Warframe\EE.log`. On Linux it is in the game's Proton folder, under `pfx/drive_c/users/steamuser/AppData/Local/Warframe/EE.log`.

**Windows says the publisher is unknown.** See [Installing](#windows).

**"The inventory was not in the game's memory."** The game had already discarded its copy. Go to a relay or your dojo and back.

**"This system does not allow reading the game's memory."** On Windows, start Warframe without administrator rights. On Linux, most distributions only let a program read processes it started itself. Steam's container normally makes the game an exception. If you start Warframe outside Steam, or with the container turned off, it is not.

**A new item has an odd name or no price.** Item data follows the game with some delay after an update. **Settings → Update item data** checks again.

**No tray icon on GNOME.** GNOME needs the AppIndicator extension for tray icons. Without a tray, closing the window quits Ducat.

## License

[GPL-3.0](LICENSE). See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) for the software and data it uses.

Warframe is a trademark of Digital Extremes Ltd. Ducat is not affiliated with or endorsed by Digital Extremes.
