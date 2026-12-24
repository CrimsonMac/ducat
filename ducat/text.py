"""Numbers and times the way they are shown everywhere."""

import time

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def ago(then, now=None):
    seconds = max(0, (now or time.time()) - then)
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            return f"{counted(int(seconds // size), unit)} ago"
    return "just now"


def span(seconds):
    seconds = max(0, int(seconds))
    if seconds >= 86400:
        return f"{seconds // 86400}d {seconds % 86400 // 3600}h"
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"
    return f"{seconds // 60}m" if seconds >= 60 else "< 1m"


def plat(value):
    if not value:
        return "–"
    return f"{value:,.0f}p" if value >= 10 else f"{value:.1f}p".replace(".0p", "p")


def number(value):
    return f"{value:,}" if value else "–"


def counted(count, noun, plural=""):
    return f"{count:,} {noun if count == 1 else plural or noun + 's'}"


def percent(share):
    return f"{share * 100:.0f}%"


def listed(names, limit=3):
    names = list(names)
    text = ", ".join(names[:limit])
    return f"{text} and {len(names) - limit} more" if len(names) > limit else text


def date(stamp):
    # Not strftime: its month names follow the system language, the rest of Ducat is English.
    then = time.localtime(stamp)
    return f"{then.tm_mday} {MONTHS[then.tm_mon - 1]}"


def when(stamp):
    then, now = time.localtime(stamp), time.localtime()
    day = "Today" if then[:3] == now[:3] else date(stamp)
    return f"{day}, {time.strftime('%H:%M', then)}"
