"""What differs between Linux and Windows. Both modules offer the same names:

CONFIG_DIR, DATA_DIR, CACHE_DIR  where Ducat keeps its files
find_logs()                      every EE.log of an installed game
find_game()                      process number of the running game, or None
Memory(pid)                      its memory, for reading only
autostart_enabled(), set_autostart(on)
show_in_folder(path)             open the file manager with a file selected
lower_priority()                 for the process that searches the memory
UPDATE_FILE                      how the name of the release file for this system ends
installed()                      installed the usual way, so it can update itself
install_update(path)             install a release; True when Ducat has to start itself again
WATCH_BY_TIME                    file changes are not reported while a program keeps the file open
"""

import sys

if sys.platform == "win32":
    from .windows import *  # noqa: F401,F403
else:
    from .linux import *  # noqa: F401,F403
