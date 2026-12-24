"""User settings, a small JSON file."""

import copy
import json

from .paths import CONFIG_DIR, write_file

DEFAULTS = {
    "read_inventory": None,  # None: not asked yet
    "log_path": "",
    "keep_in_tray": True,
    "keep_sets": 0,  # spare copies of each prime part to hold back from selling
    "window": {},  # size, dividers and page, as the window left them
    "builds": {},  # what was last entered in the damage calculator, by weapon
}


class Config:
    def __init__(self, path=None):
        self.path = path or CONFIG_DIR / "config.json"
        self.values = copy.deepcopy(DEFAULTS)
        try:
            stored = json.loads(self.path.read_text())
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
