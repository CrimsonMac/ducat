"""Notifications for things that happen while nobody is looking at the window."""

import time

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .core import advice
from .text import listed

LONGEST = 10 * 60  # seconds; the computer may have slept in between
QUIET = 15 * 60  # between two messages about fissures


def finished_items(inventory, since, now):
    return [inventory.catalog.name(path) for path, done in inventory.building.items() if since < done <= now]


def goal_eras(inventory):
    """{era: relic} for owned relics that can hold something still missing for a goal."""
    missing = {part for goal in inventory.goals if not inventory.reached(goal)
               for part, count, have, _ in inventory.to_build(goal) if have < count}
    eras = {}
    for path in inventory.stacks:
        relic = inventory.catalog.relics.get(path)
        if relic and missing.intersection(reward for reward, _, _ in relic["rw"]):
            eras.setdefault(relic["era"], relic["n"])
    return eras


class Notifier(QObject):
    message = pyqtSignal(str, str, str)  # title, text, page to open

    def __init__(self, controller):
        super().__init__(controller)
        self.controller = controller
        self.checked = time.time()
        self.seen = None  # fissures already looked at
        self.spoke = 0.0
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.check)
        controller.inventory_changed.connect(self.plan)
        controller.world_changed.connect(self._world_changed)

    @property
    def wants_world(self):
        """Fissures and Baro come from the network, so the window's state is not enough."""
        return self.controller.config["notify_fissures"] or self.controller.config["notify_baro"]

    def plan(self):
        """Sleep until the next thing that is known to happen."""
        c, now, times = self.controller, time.time(), []
        if c.config["notify_foundry"] and c.inventory:
            times += [t for t in c.inventory.building.values() if t > self.checked]
        if c.config["notify_baro"] and c.world and c.world.baro:
            times.append(c.world.baro[0])
        times = [t for t in times if t > self.checked]
        self.timer.stop()
        if times:
            self.timer.start(int(max(1, min(LONGEST, min(times) - now + 1)) * 1000))

    def check(self):
        c, now, since = self.controller, time.time(), self.checked
        self.checked = now
        if c.config["notify_foundry"] and c.inventory:
            done = finished_items(c.inventory, since, now)
            if done:
                self.message.emit("Foundry", f"{listed(done)} {'is' if len(done) == 1 else 'are'} ready to claim.", "today")
        if c.config["notify_baro"] and c.world and c.world.baro and c.catalog and since < c.world.baro[0] <= now:
            name, planet, _ = c.catalog.node(c.world.baro[2])
            where = ", ".join(x for x in (name, planet) if x) or "a relay"
            self.message.emit("Baro Ki'Teer has arrived", f"He is at {where}.", "today")
        self.plan()

    def _world_changed(self):
        c = self.controller
        if c.world:
            self._fissures(time.time())
        self.check()

    def _fissures(self, now):
        c = self.controller
        current = {(f.node, f.opens): f for f in c.world.open_fissures(now) if not f.storm}
        new = [f for key, f in current.items() if self.seen is not None and key not in self.seen]
        if not c.config["notify_fissures"] or not c.inventory or c.window_open:
            self.seen = set(current)
            return
        if now - self.spoke < QUIET:
            return  # not forgotten: they stay new until the quiet time is over
        self.seen = set(current)
        eras = goal_eras(c.inventory)
        lines = []
        for f in new:
            relic = next((relic for era, relic in eras.items() if f.takes(era)), None)
            if relic and f.closes - now > advice.SOON:
                steel = " (Steel Path)" if f.steel_path else ""
                lines.append(f"{f.era}: {advice.place(c.catalog, f)}{steel}, for {relic}")
        if lines:
            self.spoke = now
            self.message.emit("Fissure for one of your goals" if len(lines) == 1 else "Fissures for your goals",
                              "\n".join(lines[:4]), "today")
