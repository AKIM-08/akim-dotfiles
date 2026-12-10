#!/usr/bin/env python3
"""datepanel.py - click the clock on the bar: the month, the weather and today's sun times.

    ‹ ›, scroll, ← →   another month        Home, click the title   back to today
    Esc, click outside close it               a second click on the clock closes it too

The weather comes from Open-Meteo (free, no account), for the city your timezone is named after
(the same place the sunrise / sunset dark mode uses), kept for 30 minutes in
~/.cache/akim-dotfiles/weather.json. Without internet the rest still shows. Colours follow the
wallpaper; day and month names are in your language.
"""

import calendar as cal
import json
import locale
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date, datetime
from pathlib import Path

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk   # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell           # noqa: E402
except (ImportError, ValueError):
    GtkLayerShell = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
import suntimes                                      # noqa: E402

HOME = Path.home()
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
PID_FILE = RUN / "overlay-menu.pid"          # shared with the other overlay menus: one at a time
CACHE = HOME / ".cache" / "akim-dotfiles" / "weather.json"
NERD = '"JetBrainsMono Nerd Font"'

# WMO weather codes -> (words, icon)
WEATHER = {
    0: ("Clear", "\U000f0599"), 1: ("Mostly clear", "\U000f0599"), 2: ("Partly cloudy", "\U000f0595"),
    3: ("Cloudy", "\U000f0590"), 45: ("Fog", "\U000f0591"), 48: ("Fog", "\U000f0591"),
    51: ("Drizzle", "\U000f0597"), 53: ("Drizzle", "\U000f0597"), 55: ("Drizzle", "\U000f0597"),
    56: ("Freezing drizzle", "\U000f0597"), 57: ("Freezing drizzle", "\U000f0597"),
    61: ("Light rain", "\U000f0597"), 63: ("Rain", "\U000f0596"), 65: ("Heavy rain", "\U000f0596"),
    66: ("Freezing rain", "\U000f0596"), 67: ("Freezing rain", "\U000f0596"),
    71: ("Light snow", "\U000f0598"), 73: ("Snow", "\U000f0598"), 75: ("Heavy snow", "\U000f0598"),
    77: ("Snow grains", "\U000f0598"), 80: ("Showers", "\U000f0596"), 81: ("Showers", "\U000f0596"),
    82: ("Heavy showers", "\U000f0596"), 85: ("Snow showers", "\U000f0598"), 86: ("Snow showers", "\U000f0598"),
    95: ("Thunderstorm", "\U000f0593"), 96: ("Thunderstorm", "\U000f0593"), 99: ("Thunderstorm", "\U000f0593"),
}


def wal():
    c = {"bg": "#141824", "fg": "#eef1f7", "accent": "#7aa2f7"}
    try:
        d = json.loads((HOME / ".cache" / "wal" / "colors.json").read_text())
        c = {"bg": d["special"]["background"], "fg": d["special"]["foreground"], "accent": d["colors"]["color1"]}
    except Exception:                      # noqa: BLE001
        pass
    return c


def rgba(h, a):
    h = h.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"


def ink(h):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return "#16110f" if 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] > 0.32 else "#ffffff"


def css():
    p = wal()
    a, b, f, k = p["accent"], p["bg"], p["fg"], ink(p["accent"])
    prov = Gtk.CssProvider()
    prov.load_from_data(f"""
    * {{ font-family: "JetBrains Mono", {NERD}, monospace; color: {f}; text-shadow: none; outline-style: none; }}
    window, .backdrop {{ background: transparent; }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; padding: 0; min-height: 0; min-width: 0; }}
    .panel {{ background: {rgba(b, .92)}; border: 1px solid {rgba(f, .13)}; border-radius: 22px; padding: 18px; }}
    .title {{ font-size: 17px; font-weight: 700; }}
    .title:hover {{ color: {a}; }}
    .nav {{ background: {rgba(f, .10)}; border-radius: 99px; min-width: 30px; min-height: 30px; }}
    .nav:hover {{ background: {rgba(f, .18)}; }}
    .head {{ color: {rgba(f, .55)}; font-size: 12px; }}
    .day {{ font-size: 13px; border-radius: 99px; min-width: 34px; min-height: 30px; }}
    .out {{ color: {rgba(f, .32)}; }}
    .today {{ background: {a}; color: {k}; font-weight: 700; }}
    .card {{ background: {rgba(f, .06)}; border-radius: 16px; padding: 12px 14px; }}
    .dim {{ color: {rgba(f, .62)}; font-size: 12px; }}
    .temp {{ font-size: 30px; font-weight: 700; }}
    .wicon {{ font-family: {NERD}; font-size: 30px; color: {a}; }}
    .sicon {{ font-family: {NERD}; font-size: 15px; color: {a}; }}
    .row {{ font-size: 13px; }}
    """.encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def lab(text="", cls=None, xalign=0.0):
    lb = Gtk.Label(label=text, xalign=xalign)
    for c in (cls or "").split():
        lb.get_style_context().add_class(c)
    return lb


def hyprctl_json(what):
    try:
        return json.loads(subprocess.run(["hyprctl", what, "-j"], capture_output=True, text=True, timeout=1).stdout)
    except Exception:                      # noqa: BLE001
        return None


def place():
    """Where the click was: x from the screen's left edge, and whether the bar is at the bottom."""
    cur = hyprctl_json("cursorpos") or {}
    mons = hyprctl_json("monitors") or []
    mon = next((m for m in mons if m.get("focused")), mons[0] if mons else {})
    x = int(cur.get("x", 0)) - int(mon.get("x", 0))
    y = int(cur.get("y", 0)) - int(mon.get("y", 0))
    w = int(mon.get("width", 1920) / (mon.get("scale") or 1))
    h = int(mon.get("height", 1080) / (mon.get("scale") or 1))
    return x, y > h / 2, w


def weather(lat, lon):
    """Open-Meteo, kept 30 minutes. None without internet."""
    try:
        c = json.loads(CACHE.read_text())
        if time.time() - c["t"] < 1800 and abs(c["lat"] - lat) < 0.01 and abs(c["lon"] - lon) < 0.01:
            return c["data"]
    except (OSError, ValueError, KeyError):
        pass
    url = ("https://api.open-meteo.com/v1/forecast?latitude=%.2f&longitude=%.2f"
           "&current=temperature_2m,apparent_temperature,weather_code,precipitation_probability"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=5" % (lat, lon))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "dotfiles-calendar"})
        with urllib.request.urlopen(req, timeout=6) as r:
            data = json.loads(r.read().decode())
    except Exception:                      # noqa: BLE001
        return None
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({"t": time.time(), "lat": lat, "lon": lon, "data": data}))
    except OSError:
        pass
    return data


class Calendar(Gtk.Window):
    def __init__(self):
        super().__init__(title="Calendar")
        self.set_app_paintable(True)
        if self.get_screen().get_rgba_visual():
            self.set_visual(self.get_screen().get_rgba_visual())
        x, bottom, sw = place()
        if GtkLayerShell:
            GtkLayerShell.init_for_window(self)
            GtkLayerShell.set_namespace(self, "overlay-menu")
            GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            for e in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT,
                      GtkLayerShell.Edge.RIGHT):
                GtkLayerShell.set_anchor(self, e, True)
        today = date.today()
        self.year, self.month = today.year, today.month
        back = Gtk.EventBox()
        back.get_style_context().add_class("backdrop")
        back.connect("button-press-event", lambda *_: (Gtk.main_quit(), True)[1])
        panel_box = Gtk.EventBox()
        panel_box.connect("button-press-event", lambda *_: True)
        panel_box.add_events(Gdk.EventMask.SCROLL_MASK)
        panel_box.connect("scroll-event", self.on_scroll)
        width = 600
        panel_box.set_halign(Gtk.Align.START)
        panel_box.set_valign(Gtk.Align.END if bottom else Gtk.Align.START)
        panel_box.set_margin_start(max(8, min(x - 40, sw - width - 8)))
        panel_box.set_margin_top(6)
        panel_box.set_margin_bottom(6)
        panel = Gtk.Box(spacing=16)
        panel.get_style_context().add_class("panel")
        panel.pack_start(self.build_month(), True, True, 0)
        panel.pack_start(self.build_side(), False, False, 0)
        panel_box.add(panel)
        back.add(panel_box)
        self.add(back)
        self.connect("key-press-event", self.on_key)
        self.fill_month()
        threading.Thread(target=self.load_weather, daemon=True).start()

    # -------------------------------------------------------------- the month
    def build_month(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        top = Gtk.Box(spacing=6)
        self.title_btn = Gtk.Button()
        self.title = lab("", "title")
        self.title_btn.add(self.title)
        self.title_btn.get_style_context().add_class("title")
        self.title_btn.set_tooltip_text("Back to today")
        self.title_btn.connect("clicked", lambda *_: self.go_today())
        top.pack_start(self.title_btn, False, False, 0)
        for text, d, tip in (("›", 1, "Next month"), ("‹", -1, "Previous month")):
            b = Gtk.Button(label=text)
            b.get_style_context().add_class("nav")
            b.set_tooltip_text(tip)
            b.connect("clicked", lambda _b, d=d: self.shift(d))
            top.pack_end(b, False, False, 0)
        box.pack_start(top, False, False, 0)
        self.grid = Gtk.Grid(column_homogeneous=True, row_spacing=3, column_spacing=3)
        box.pack_start(self.grid, False, False, 0)
        self.foot = lab("", "dim")
        box.pack_start(self.foot, False, False, 0)
        box.set_size_request(300, -1)
        return box

    def fill_month(self):
        for c in self.grid.get_children():
            c.destroy()
        first = cal.firstweekday()
        names = [cal.day_abbr[(first + i) % 7][:2].capitalize() for i in range(7)]
        for i, n in enumerate(names):
            self.grid.attach(lab(n, "head", 0.5), i, 0, 1, 1)
        today = date.today()
        weeks = cal.Calendar(first).monthdatescalendar(self.year, self.month)
        for r, week in enumerate(weeks, start=1):
            for c, d in enumerate(week):
                cls = "day"
                if d.month != self.month:
                    cls += " out"
                if d == today:
                    cls += " today"
                self.grid.attach(lab(str(d.day), cls, 0.5), c, r, 1, 1)
        month = datetime(self.year, self.month, 1).strftime("%B %Y")
        self.title.set_text(month[:1].upper() + month[1:])
        if (self.year, self.month) == (today.year, today.month):
            week_no = today.isocalendar()[1]
            left = (date(today.year, 12, 31) - today).days
            self.foot.set_text(f"Week {week_no} · {left} days until the end of the year")
        else:
            months = (self.year - today.year) * 12 + self.month - today.month
            self.foot.set_text(f"{abs(months)} month{'s' if abs(months) > 1 else ''} {'ahead' if months > 0 else 'ago'}")
        self.grid.show_all()

    def shift(self, d):
        m = self.month - 1 + d
        self.year += m // 12
        self.month = m % 12 + 1
        self.fill_month()

    def go_today(self):
        t = date.today()
        self.year, self.month = t.year, t.month
        self.fill_month()

    def on_scroll(self, _w, e):
        if e.direction == Gdk.ScrollDirection.UP:
            self.shift(-1)
        elif e.direction == Gdk.ScrollDirection.DOWN:
            self.shift(1)
        elif e.direction == Gdk.ScrollDirection.SMOOTH and abs(e.delta_y) > 0.3:
            self.shift(1 if e.delta_y > 0 else -1)
        return True

    # -------------------------------------------------------------- weather and sun
    def build_side(self):
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        side.set_size_request(230, -1)
        self.lat, self.lon = suntimes.location()
        city = (suntimes.tz_name() or "").split("/")[-1].replace("_", " ") or "Here"
        now = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        now.get_style_context().add_class("card")
        now.pack_start(lab(f"{city}, now", "dim"), False, False, 0)
        row = Gtk.Box(spacing=10)
        self.w_icon = lab("", "wicon")
        self.w_temp = lab("…", "temp")
        row.pack_start(self.w_icon, False, False, 0)
        row.pack_start(self.w_temp, False, False, 0)
        now.pack_start(row, False, False, 0)
        self.w_words = lab("Getting the weather", "row")
        self.w_more = lab("", "dim")
        now.pack_start(self.w_words, False, False, 0)
        now.pack_start(self.w_more, False, False, 0)
        side.pack_start(now, False, False, 0)
        self.days = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.days.get_style_context().add_class("card")
        self.days.set_no_show_all(True)
        side.pack_start(self.days, False, False, 0)
        sun = Gtk.Box(spacing=8)
        sun.get_style_context().add_class("card")
        s = suntimes.sun(date.today(), self.lat, self.lon)
        if s:
            rise, sett = (t.astimezone().strftime("%H:%M") for t in s)
            for icon, name, t, end in (("\U000f059c", "Sunrise", rise, False), ("\U000f059b", "Dark at", sett, True)):
                b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                h = Gtk.Box(spacing=6)
                h.pack_start(lab(icon, "sicon"), False, False, 0)
                h.pack_start(lab(name, "dim"), False, False, 0)
                b.pack_start(h, False, False, 0)
                b.pack_start(lab(t, "row"), False, False, 0)
                (sun.pack_end if end else sun.pack_start)(b, False, False, 0)
            side.pack_start(sun, False, False, 0)
        return side

    def load_weather(self):
        data = weather(self.lat, self.lon)
        GLib.idle_add(self.show_weather, data)

    def show_weather(self, data):
        if not data:
            self.w_temp.set_text("")
            self.w_words.set_text("No weather right now")
            self.w_more.set_text("needs the internet")
            return False
        try:
            cur = data["current"]
            words, icon = WEATHER.get(int(cur["weather_code"]), ("", "\U000f0590"))
            self.w_icon.set_text(icon)
            self.w_temp.set_text(f"{round(cur['temperature_2m'])}°")
            self.w_words.set_text(words)
            rain = cur.get("precipitation_probability")
            self.w_more.set_text(f"Feels {round(cur['apparent_temperature'])}°" + (f" · rain {rain}%" if rain is not None else ""))
            d = data["daily"]
            for i in range(1, min(5, len(d["time"]))):
                day = datetime.strptime(d["time"][i], "%Y-%m-%d").strftime("%a")
                _w, ic = WEATHER.get(int(d["weather_code"][i]), ("", "\U000f0590"))
                row = Gtk.Box(spacing=8)
                row.pack_start(lab(day.capitalize(), "row"), False, False, 0)
                row.pack_start(lab(ic, "sicon", 0.5), True, True, 0)
                row.pack_end(lab(f"{round(d['temperature_2m_max'][i])}° / {round(d['temperature_2m_min'][i])}°", "row"),
                             False, False, 0)
                self.days.pack_start(row, False, False, 0)
            self.days.set_no_show_all(False)
            self.days.show_all()
        except (KeyError, ValueError, TypeError, IndexError):
            self.w_words.set_text("No weather right now")
        return False

    def on_key(self, _w, e):
        k = e.keyval
        if k == Gdk.KEY_Escape:
            Gtk.main_quit()
        elif k == Gdk.KEY_Left:
            self.shift(-1)
        elif k == Gdk.KEY_Right:
            self.shift(1)
        elif k == Gdk.KEY_Home:
            self.go_today()
        else:
            return False
        return True


def main():
    try:
        locale.setlocale(locale.LC_ALL, "")          # day and month names in your language
    except locale.Error:
        pass
    # a second click on the clock closes it (one overlay menu at a time)
    if PID_FILE.exists():
        try:
            other = int(PID_FILE.read_text().strip())
            mine = b"datepanel.py" in Path(f"/proc/{other}/cmdline").read_bytes()
            os.kill(other, signal.SIGTERM)
            PID_FILE.unlink(missing_ok=True)
            if mine:
                return 0
        except (OSError, ValueError):
            PID_FILE.unlink(missing_ok=True)
    PID_FILE.write_text(str(os.getpid()))
    try:
        GLib.set_prgname("overlay-menu")
        css()
        win = Calendar()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
        win.show_all()
        Gtk.main()
    finally:
        try:
            if PID_FILE.read_text().strip() == str(os.getpid()):
                PID_FILE.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
