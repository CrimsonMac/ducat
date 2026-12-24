"""The pages, in the order of the sidebar.

To add one: write a module here with a class based on Page (see base.py), draw
an icon for it in resources/icons, and add the class to this list.
"""

from .collection import CollectionPage
from .damage import DamagePage
from .log import LogPage
from .mastery import MasteryPage
from .missions import MissionsPage
from .relics import RelicsPage
from .today import TodayPage

PAGES = (TodayPage, CollectionPage, RelicsPage, MasteryPage, MissionsPage, DamagePage, LogPage)
