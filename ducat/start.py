"""Where Ducat starts: the window, or the short process that reads the inventory."""

import sys

from .game import memory


def main():
    if sys.argv[1:2] == [memory.READ]:
        # Without Qt, so it starts fast and stays small.
        memory.main(sys.argv[2:])
        return 0
    from .app import main as window
    return window()
