#!/usr/bin/env python3
"""suntimes.py - sunrise and sunset where you are, from your timezone (no internet, no GPS).

    suntimes.py times   "07:58 17:12": today's sunrise and sunset, local time
    suntimes.py night   exit 0 between sunset and sunrise, 1 during the day
    suntimes.py next    seconds until the next sunrise or sunset

The place is the city your timezone is named after (/usr/share/zoneinfo/zone1970.tab): close
enough for a light/dark switch, a few minutes off at most within a country.
"""
import math
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PARIS = (48.86, 2.35)


def tz_name():
    tz = os.environ.get("TZ", "").lstrip(":")
    if tz and "/" in tz:
        return tz
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "Timezone", "--value"], capture_output=True,
                             text=True, timeout=3).stdout.strip()
        if out:
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        return Path("/etc/timezone").read_text().strip()
    except OSError:
        pass
    try:
        return os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
    except IndexError:
        return ""


def coords(text):
    """'+4852+00220' or '+404251-0740023' -> (lat, lon) in degrees."""
    i = max(text.rfind("+"), text.rfind("-"))
    lat_s, lon_s = text[:i], text[i:]

    def deg(s, d):
        sign = -1 if s[0] == "-" else 1
        s = s[1:]
        v = int(s[:d]) + int(s[d:d + 2]) / 60 + (int(s[d + 2:d + 4]) / 3600 if len(s) > d + 2 else 0)
        return sign * v
    return deg(lat_s, 2), deg(lon_s, 3)


def location():
    name = tz_name()
    for tab in ("/usr/share/zoneinfo/zone1970.tab", "/usr/share/zoneinfo/zone.tab"):
        try:
            for line in Path(tab).read_text().splitlines():
                if line.startswith("#"):
                    continue
                parts = line.split("\t")
                if len(parts) >= 3 and parts[2] == name:
                    return coords(parts[1])
        except (OSError, ValueError, IndexError):
            continue
    return PARIS


def sun(day, lat, lon):
    """(sunrise, sunset) as UTC datetimes for a date (NOAA's simple formula); None in polar day/night."""
    n = day.timetuple().tm_yday
    g = 2 * math.pi / 365 * (n - 1)
    eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                   - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(lat)
    c = math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(decl)) - math.tan(la) * math.tan(decl)
    if not -1 <= c <= 1:
        return None
    ha = math.degrees(math.acos(c))
    midnight = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    rise = midnight + timedelta(minutes=720 - 4 * (lon + ha) - eq)
    sett = midnight + timedelta(minutes=720 - 4 * (lon - ha) - eq)
    return rise, sett


def events(lat, lon):
    """Sunrises and sunsets from yesterday to tomorrow, as (utc datetime, 'rise'|'set')."""
    out = []
    today = date.today()
    for d in (today - timedelta(days=1), today, today + timedelta(days=1)):
        s = sun(d, lat, lon)
        if s:
            out += [(s[0], "rise"), (s[1], "set")]
    return sorted(out)


def is_night(lat, lon):
    now = datetime.now(timezone.utc)
    past = [e for e in events(lat, lon) if e[0] <= now]
    if not past:                                   # polar: dark in winter, light in summer
        return date.today().month in (10, 11, 12, 1, 2, 3) if lat > 0 else date.today().month in range(4, 10)
    return past[-1][1] == "set"


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "times"
    lat, lon = location()
    if cmd == "night":
        return 0 if is_night(lat, lon) else 1
    if cmd == "next":
        now = datetime.now(timezone.utc)
        nxt = [e for e in events(lat, lon) if e[0] > now]
        print(int((nxt[0][0] - now).total_seconds()) + 1 if nxt else 3600)
        return 0
    s = sun(date.today(), lat, lon)
    if not s:
        print("-- --")
        return 0
    loc = lambda t: time.strftime("%H:%M", time.localtime(t.timestamp()))  # noqa: E731
    print(loc(s[0]), loc(s[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
