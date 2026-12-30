"""User settings, a small JSON file."""

import copy
import json

from .paths import CONFIG_DIR, write_file

DEFAULTS = {
    "read_inventory": None,  # None: not asked yet
    "read_scores": True,  # the score screen after a mission; only together with the inventory
    "log_path": "",
    "keep_in_tray": True,
    "check_updates": True,
    "keep_sets": 0,  # spare copies of each prime part to hold back from selling
    "window": {},  # size, dividers and page, as the window left them
    "keep_logs": True,
    "keep_logs_mb": 500,
    "save_arbitrations": True,  # the log as it was after each one
    "goals": {},  # items to build: {path: how many were owned when it was added}
    "notify_foundry": False,
    "notify_baro": False,
    "notify_fissures": False,
    "ticked": {},  # checklist entries ticked by hand: {name: when the tick expires}
    "hidden_tasks": [],
    "modded_weapons": False,  # the damage calculator lists only weapons with mods on them
    "builds": {},  # what was last entered in the damage calculator, by weapon
    "mission_details": 0,  # what the kept logs were last read again for; see DETAILS in controller.py
}


class Config:
    def __init__(self, path=None):
        self.path = path or CONFIG_DIR / "config.json"
        self.values = copy.deepcopy(DEFAULTS)
        try:
            stored = json.loads(self.path.read_text("utf-8"))
            self.values.update({k: v for k, v in stored.items() if k in DEFAULTS
                                and (DEFAULTS[k] is None or type(v) is type(DEFAULTS[k]))})
        except (OSError, ValueError, AttributeError):
            pass

    def __getitem__(self, key):
        return self.values[key]

    def __setitem__(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if self.values[key] != value:
            self.values[key] = value
            write_file(self.path, json.dumps(self.values, indent=2).encode())
