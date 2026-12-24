# Ducat

A lightweight Warframe companion for Linux. It reads your inventory from the running game and tells you what to do with it: which relics to open, what you can build, and what you can sell without losing something you still need. It also keeps a mission history, makes the game's log readable and calculates damage.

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

- **Today.** A short list of what is worth doing now: the best relic for a fissure that is open, items waiting in the Foundry, gear you have every part for, spares worth selling, and Baro Ki'Teer. Each tip says why.
- **Collection.** Everything you own, searchable, with prices, trends and ducats. **Spare** shows only copies you can sell; parts still needed for something you have not mastered are held back.
- **Relics.** Your relics ranked by the parts you still need and the platinum an average run brings.
- **Mastery.** What is missing, ready to build, not at max rank or mastered. Select an item to see its parts, what you have, and which of your relics contain the rest.
- **Missions.** A history of your missions with the time, result, relic rewards, what was new in your inventory afterwards, and what downed you. The game erases its log at every launch; Ducat keeps this part.
- **Damage.** Pick a weapon, its mods and an enemy, and see what a hit does with and without a crit, to the body and to a weak point. It also says when a hit is too big for the game to display and shows up as a negative number.
- **Log.** The game's log with the important lines in plain words, as it is being written or from a saved file. Search it, filter by topic, or show only warnings and errors. One button saves a copy to your downloads folder.
- **Real prices.** Prices come from completed sales, not from asking prices, so one absurd listing does not change them.
- **Light.** Nothing polls the game. Live missions are only fetched while the window is open.

## Requirements

- Linux, with Warframe running through Steam and Proton
- Python 3.10 or later and PyQt6 (Arch: `sudo pacman -S python-pyqt6 qt6-svg`, Debian/Ubuntu: `sudo apt install python3-pyqt6 python3-pyqt6.qtsvg`, Fedora: `sudo dnf install python3-pyqt6`)

## Installing

Download or clone this repository and run this in its folder:

```sh
./install.sh
```

This adds Ducat to the app menu and the `ducat` command to `~/.local/bin`. It needs no root, and the downloaded folder can be deleted afterwards. Run it again from a newer copy to update. `./install.sh --uninstall` removes it and keeps your settings and history.

To try it without installing, run `bin/ducat`.

## Using it

Start Ducat and press **Connect inventory** on the Today page. Then start Warframe, or visit a relay if it is already running.

**When it updates.** The game downloads your inventory when you log in, when you go to or leave a relay, dojo or town, and sometimes after missions. Ducat follows within seconds. In between, it shows the last download, and the line at the bottom left says how old that is.

**Spares.** A prime part counts as spare once you have more than you need for the items you have not mastered or built. **Settings → Spare copies of each prime part to keep** holds back more.

**Closing the window** keeps Ducat in the tray, where it goes on recording missions. This can be turned off in Settings, which also has **Start when I log in**.

**Older logs.** If you kept copies of EE.log, add their missions with **File → Import missions from logs**, or with `ducat --import-logs EE-1.log EE-2.log`.

**Saving the log.** **Save a copy** on the Log page, in the File menu or in the tray menu puts the current log in your downloads folder as `EE-2026-12-24_21-35-10.log`, with the date and time of saving.

**Reading the log.** **Highlights** shows the lines Ducat can explain. Select one and press **Show the lines around it** to see what else happened at that moment.

**Damage.** Put the mods in the same order as in the game, because the order decides how elements combine. The game does not log or show other programs the damage you deal, so this page calculates it. Status effects over time, warframe abilities, set bonuses and Rivens are not included; **Other damage bonus** and **Other multiplier** are there to add them by hand. If a mod has an effect on damage that Ducat does not understand, it is listed under **Not counted**.

**Keys.** Ctrl+1 to Ctrl+7 switch pages, Ctrl+F searches, Ctrl+S saves a copy of the log.

Files:

| What | Where |
|---|---|
| Settings | `~/.config/ducat` |
| Last inventory and mission history | `~/.local/share/ducat` |
| Downloaded item data and prices | `~/.cache/ducat` |

## Is it safe?

Digital Extremes does not approve third-party tools. Its position is that you use them at your own risk, and reading the game's memory is the part most likely to matter. Ducat keeps that part small, but nobody can promise you there is no risk. That is why it asks first, and why everything that does not need your inventory works without it.

What it does:
- opens the game's memory **read-only**, for a moment, after the log says a new inventory has arrived;
- keeps item names, counts, ranks, experience, mastery rank, currencies and Foundry timers, and drops the rest of the data.

What it does not do:
- write to the game, inject anything into it, or send it input;
- look for or store your login, session or account ID;
- contact Digital Extremes' inventory servers, or send your inventory anywhere.

It downloads public data from these addresses, and sends nothing about you:

| Address | For |
|---|---|
| `raw.githubusercontent.com` | item, recipe, relic and weapon data |
| `api.warframe.market` | names of tradable items |
| `relics.run` | daily sale prices |
| `origin.warframe.com`, `content.warframe.com` | mod descriptions, only when the Damage page is opened |
| `api.warframe.com` | fissures and Baro Ki'Teer, only while the window is open |

## How it works

The game writes `EE.log` as it runs. Ducat watches the file for changes and picks out missions, relic rewards and the line that says an inventory was downloaded, with its size. It then starts a separate process that searches the game's memory for that document, checks it against the size from the log, and exits. If it is not there yet, it tries twice more and then waits for the next download.

Prices are the middle price of the last day's completed sales. Items that hardly sell are treated with caution: they do not show up as tips.

| Folder | What is in it |
|---|---|
| `ducat/game` | the log, finding the game, reading the inventory |
| `ducat/data` | item data, prices, fissures, weapons and mods |
| `ducat/core` | what you own and need, tips, mission history, damage |
| `ducat/ui` | the window; one file per page in `ducat/ui/pages` |
| `ducat/controller.py` | holds the data and tells the pages what changed |

**Adding a page.** Write a file in `ducat/ui/pages` with a class based on `Page`, draw an icon with the same name in `ducat/resources/icons`, and add the class to the list in `ducat/ui/pages/__init__.py`. The sidebar, menu and shortcut follow from that. `base.py` explains what a page can do.

**Explaining another log line.** Add a `Rule` to the list in `ducat/game/logbook.py`.

**Adding an enemy.** Add a line to `ENEMIES` in `ducat/core/enemies.py`.

Run the tests with `python3 -m unittest discover -s tests -t .`

## Compatibility and testing

Version 0.2.0 is an early version. It is developed on CachyOS with KDE Plasma 6 and Steam from the distribution's packages.

- The log reader was tested on logs from real sessions.
- The inventory reader was tested against stand-in processes. It has **not been confirmed with the game itself yet**.
- The damage calculator follows the published formulas. It has **not been compared with hits in the game yet**.
- Steam as a Flatpak or Snap, other desktops and the Steam Deck have not been tested.

## Troubleshooting

**"Warframe's log was not found."** Start the game once. If it is installed somewhere unusual, choose the file in **Settings → Game log**. It is in the game's Proton folder, under `pfx/drive_c/users/steamuser/AppData/Local/Warframe/EE.log`.

**"The inventory was not in the game's memory."** The game had already discarded its copy. Go to a relay or your dojo and back.

**"This system does not allow reading the game's memory."** Most distributions only let a program read processes it started itself. Steam's container normally makes the game an exception. If you start Warframe outside Steam, or with the container turned off, it is not.

**A new item has an odd name or no price.** Item data follows the game with some delay after an update. **Settings → Update item data** checks again.

**No tray icon on GNOME.** GNOME needs the AppIndicator extension for tray icons. Without a tray, closing the window quits Ducat.

## License

[GPL-3.0](LICENSE). See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) for the software and data it uses.

Warframe is a trademark of Digital Extremes Ltd. Ducat is not affiliated with or endorsed by Digital Extremes.
