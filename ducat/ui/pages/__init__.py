"""The pages, in the order of the sidebar.

To add one: write a module here with a class based on Page (see base.py), draw
an icon for it in resources/icons, and add the class to this list.
"""

from .baro import BaroPage
from .builds import BuildsPage
from .collection import CollectionPage
from .connection import ConnectionPage
from .damage import DamagePage
from .goals import GoalsPage
from .log import LogPage
from .mastery import MasteryPage
from .missions import MissionsPage
from .relics import RelicsPage
from .statistics import StatisticsPage
from .today import TodayPage

PAGES = (TodayPage, GoalsPage, CollectionPage, RelicsPage, MasteryPage, BaroPage, BuildsPage, DamagePage,
         MissionsPage, StatisticsPage, ConnectionPage, LogPage)
