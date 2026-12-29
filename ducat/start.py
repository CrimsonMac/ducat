"""Where Ducat starts: the window, or one of the short processes that read the game's memory."""

import sys

from .game import memory, scores

READERS = {memory.READ: memory.main, scores.READ: scores.main}


def main():
    reader = READERS.get(sys.argv[1]) if len(sys.argv) > 1 else None
    if reader:
        # Without Qt, so it starts fast and stays small.
        reader(sys.argv[2:])
        return 0
    from .app import main as window
    return window()
