#!/usr/bin/env python3
"""sysmon.py - the system monitor: live graphs for CPU, memory, network, disk, battery and graphics,
and the programs using the most. Three views:

    sysmon.py              the view used last (Super + Shift + Esc)
    sysmon.py panel        a panel in the middle: every graph and the top programs
    sysmon.py side         a column on the right; windows make room and stay usable (Waybar CPU click)
    sysmon.py full         full screen, big dials
    sysmon.py --daemon     start hidden (at login): history is kept from then on

In the panel: 1 2 3 switch view, Tab Overview / Processes, Esc closes. Graphs show the last minute,
5 minutes or hour. "End" asks again, then closes that program (your own programs only).

It stays loaded after the first use (a few MB, one small read of /proc a second), so it opens at
once and the graphs already have their past; a second launch only signals the running one.
Colours follow the wallpaper.
"""

import os
import signal
import sys
from pathlib import Path

RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
DAEMON_PID = RUN / "sysmon-daemon.pid"
REQUEST = RUN / "sysmon-request"
VIEWS = ("panel", "side", "full")


def _signal_running():
    """Ask the running monitor to show / hide a view, before the slow GTK imports."""
    try:
        pid = int(DAEMON_PID.read_text().strip())
        if b"sysmon.py" not in Path(f"/proc/{pid}/cmdline").read_bytes():
            return False
        want = next((a for a in sys.argv[1:] if a in VIEWS), "")
        REQUEST.write_text(want)
        os.kill(pid, signal.SIGUSR1)
        return True
    except (OSError, ValueError):
        return False


if __name__ == "__main__" and "--daemon" not in sys.argv and _signal_running():
    sys.exit(0)

import json          # noqa: E402
import math          # noqa: E402
import re            # noqa: E402
import time          # noqa: E402
from collections import deque   # noqa: E402

import gi            # noqa: E402
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango   # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell           # noqa: E402
except (ImportError, ValueError):
    GtkLayerShell = None

HOME = Path.home()
VIEW_FILE = HOME / ".cache" / "akim-dotfiles" / "sysmon-view"
NERD = '"JetBrainsMono Nerd Font"'
HZ = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")
NCPU = os.cpu_count() or 1
UID = os.getuid()
HISTORY = 3600                                   # one hour, a sample a second
RANGES = [("1 min", 60), ("5 min", 300), ("1 h", 3600)]


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def human_rate(b):
    """bytes per second -> '1.2 MB/s'"""
    for unit, size in (("GB/s", 1e9), ("MB/s", 1e6), ("kB/s", 1e3)):
        if b >= size:
            return f"{b / size:.1f} {unit}"
    return f"{b:.0f} B/s"


def human_bytes(b):
    for unit, size in (("GB", 1e9), ("MB", 1e6), ("kB", 1e3)):
        if b >= size:
            return f"{b / size:.1f} {unit}" if b < 10 * size else f"{b / size:.0f} {unit}"
    return f"{b:.0f} B"


def duration(secs):
    secs = int(secs)
    h, m = secs // 3600, secs // 60 % 60
    return f"{h} h {m:02d} min" if h else f"{m} min"


# ------------------------------------------------------------------------------ what it measures
class Sampler:
    """Reads /proc and /sys once a second and keeps an hour of history. Programs are only looked
    at while a view is open (that read is the costly one)."""

    def __init__(self):
        self.h = {k: deque(maxlen=HISTORY) for k in ("cpu", "mem", "down", "up", "read", "write", "watts", "gpu", "temp")}
        self.cores = []
        self.last = {}
        self.procs = []                      # [(name, cpu %, rss bytes, pids, own)]
        self.proc_hist = {}                  # name -> deque of cpu %
        self.prev_proc = {}
        self.info = {}
        self.cpu_name = ""
        m = re.search(r"^model name\s*:\s*(.+)$", read("/proc/cpuinfo"), re.M)
        if m:       # "Intel(R) Core(TM) i5-7200U CPU @ 2.50GHz" -> "i5-7200U"
            self.cpu_name = " ".join(re.sub(r"\(R\)|\(TM\)|CPU|@.*$|Intel|Core", "", m.group(1)).split()) or m.group(1)
        self.gpu_name = "Graphics"
        self.bat = next((p for p in sorted(Path("/sys/class/power_supply").glob("BAT*"))), None)
        self.temp_file = self.find_temp()
        self.rc6 = next((p for p in (Path("/sys/class/drm/card0/gt/gt0/rc6_residency_ms"),
                                      Path("/sys/class/drm/card1/gt/gt0/rc6_residency_ms"),
                                      Path("/sys/class/drm/card0/power/rc6_residency_ms"),
                                      Path("/sys/class/drm/card1/power/rc6_residency_ms")) if p.exists()), None)
        self.disks = [d.name for d in Path("/sys/block").glob("*")
                      if not d.name.startswith(("loop", "ram", "zram", "dm-", "sr")) and (d / "device").exists()]
        self.sample(first=True)

    @staticmethod
    def find_temp():
        """The processor package temperature (coretemp / k10temp), else the hottest thermal zone."""
        for hw in Path("/sys/class/hwmon").glob("hwmon*"):
            if read(hw / "name").strip() in ("coretemp", "k10temp", "zenpower", "cpu_thermal"):
                for lab in sorted(hw.glob("temp*_label")):
                    if read(lab).strip().startswith(("Package", "Tctl", "Tdie")):
                        return lab.with_name(lab.name.replace("_label", "_input"))
                f = hw / "temp1_input"
                if f.exists():
                    return f
        zones = sorted(Path("/sys/class/thermal").glob("thermal_zone*/temp"))
        return zones[0] if zones else None

    def sample(self, first=False):
        now = time.monotonic()
        dt = max(0.2, now - self.last.get("t", now - 1))
        self.last["t"] = now

        # CPU, total and per thread
        lines = [ln.split() for ln in read("/proc/stat").splitlines() if ln.startswith("cpu")]
        stats = [(int(p[4]) + int(p[5]), sum(int(x) for x in p[1:8])) for p in lines]     # (idle, total)
        prev = self.last.get("cpu", stats)
        use = []
        for (idle, tot), (pi, pt) in zip(stats, prev):
            dtot = tot - pt
            use.append(0.0 if dtot <= 0 else max(0.0, min(100.0, 100.0 * (1 - (idle - pi) / dtot))))
        self.last["cpu"] = stats
        self.last["jiffies"] = stats[0][1] if stats else 0
        if not first and use:
            self.h["cpu"].append(use[0])
            self.cores = use[1:]

        # memory
        mi = {}
        for ln in read("/proc/meminfo").splitlines():
            k, _, v = ln.partition(":")
            if v.strip():
                mi[k] = int(v.split()[0]) * 1024
        total = mi.get("MemTotal", 1)
        avail = mi.get("MemAvailable", total)
        self.info["mem_total"] = total
        self.info["mem_used"] = total - avail
        self.info["mem_cache"] = mi.get("Cached", 0) + mi.get("Buffers", 0) + mi.get("SReclaimable", 0)
        self.info["swap"] = mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)
        if not first:
            self.h["mem"].append(100.0 * (total - avail) / total)

        # network (every interface but loopback)
        rx = tx = 0
        for ln in read("/proc/net/dev").splitlines()[2:]:
            name, _, rest = ln.partition(":")
            if name.strip() == "lo" or not rest:
                continue
            f = rest.split()
            rx += int(f[0])
            tx += int(f[8])
        pr, pt = self.last.get("net", (rx, tx))
        self.last["net"] = (rx, tx)
        if not first:
            self.h["down"].append(max(0, rx - pr) / dt)
            self.h["up"].append(max(0, tx - pt) / dt)
            self.info["net_total"] = self.info.get("net_total", 0) + max(0, rx - pr) + max(0, tx - pt)

        # disk
        rd = wr = 0
        for ln in read("/proc/diskstats").splitlines():
            f = ln.split()
            if len(f) > 9 and f[2] in self.disks:
                rd += int(f[5]) * 512
                wr += int(f[9]) * 512
        prd, pwr = self.last.get("disk", (rd, wr))
        self.last["disk"] = (rd, wr)
        if not first:
            self.h["read"].append(max(0, rd - prd) / dt)
            self.h["write"].append(max(0, wr - pwr) / dt)
        try:
            st = os.statvfs("/")
            self.info["disk_total"] = st.f_blocks * st.f_frsize
            self.info["disk_used"] = (st.f_blocks - st.f_bfree) * st.f_frsize
        except OSError:
            pass

        # battery
        if self.bat:
            b = self.bat
            watts = 0.0
            pw = read(b / "power_now").strip()
            if pw.isdigit():
                watts = int(pw) / 1e6
            else:
                cur, volt = read(b / "current_now").strip(), read(b / "voltage_now").strip()
                if cur.isdigit() and volt.isdigit():
                    watts = int(cur) * int(volt) / 1e12
            cap = read(b / "capacity").strip()
            self.info["bat"] = int(cap) if cap.isdigit() else None
            self.info["bat_status"] = read(b / "status").strip() or "Unknown"
            left = None
            energy = read(b / "energy_now").strip() or ""
            if self.info["bat_status"] == "Discharging" and watts > 0.5:
                if energy.isdigit():
                    left = int(energy) / 1e6 / watts * 3600
                else:
                    charge, cur = read(b / "charge_now").strip(), read(b / "current_now").strip()
                    if charge.isdigit() and cur.isdigit() and int(cur) > 0:
                        left = int(charge) / int(cur) * 3600
            self.info["bat_left"] = left
            if not first:
                self.h["watts"].append(watts)

        # graphics chip: the share of time it was awake (RC6 = asleep)
        if self.rc6:
            r = read(self.rc6).strip()
            if r.isdigit():
                r = int(r)
                pr6 = self.last.get("rc6", r)
                self.last["rc6"] = r
                if not first:
                    self.h["gpu"].append(max(0.0, min(100.0, 100.0 - (r - pr6) / (dt * 10))))

        # temperature
        if self.temp_file:
            t = read(self.temp_file).strip()
            if t.lstrip("-").isdigit() and not first:
                self.h["temp"].append(int(t) / 1000)

        freqs = [read(f).strip() for f in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq")]
        freqs = [int(f) for f in freqs if f.isdigit()]
        self.info["freq"] = sum(freqs) / len(freqs) / 1e6 if freqs else None
        self.info["uptime"] = float((read("/proc/uptime").split() or ["0"])[0])

    def sample_procs(self):
        """Programs grouped by name (Firefox's many processes count as one), with their CPU share."""
        jiff = self.last.get("jiffies", 0)
        groups = {}
        current = {}
        try:
            pids = [p for p in os.listdir("/proc") if p.isdigit()]
        except OSError:
            return
        for pid in pids:
            raw = read(f"/proc/{pid}/stat")
            if not raw:
                continue
            name = raw[raw.find("(") + 1:raw.rfind(")")]
            rest = raw[raw.rfind(")") + 2:].split()
            if len(rest) < 22:
                continue
            ticks = int(rest[11]) + int(rest[12])
            rss = int(rest[21]) * PAGE
            current[pid] = ticks
            d = ticks - self.prev_proc.get(pid, ticks)
            g = groups.setdefault(name, [0, 0, [], True])
            g[0] += d
            g[1] += rss
            g[2].append(int(pid))
            try:
                if os.stat(f"/proc/{pid}").st_uid != UID:
                    g[3] = False
            except OSError:
                pass
        dj = jiff - self.last.get("proc_jiffies", jiff)
        self.last["proc_jiffies"] = jiff
        self.prev_proc = current
        out = []
        for name, (d, rss, pl, own) in groups.items():
            pct = 100.0 * d / dj if dj > 0 else 0.0      # share of the whole processor
            hist = self.proc_hist.setdefault(name, deque(maxlen=30))
            hist.append(pct)
            out.append((name, pct, rss, pl, own))
        for name in list(self.proc_hist):
            if name not in groups:
                del self.proc_hist[name]
        self.procs = out


# ------------------------------------------------------------------------------ look
def wal():
    c = {"bg": "#1e1210", "fg": "#f6e7da", "accent": "#f08a3c"}
    try:
        data = json.loads((HOME / ".cache" / "wal" / "colors.json").read_text(encoding="utf-8"))
        c = {"bg": data["special"]["background"], "fg": data["special"]["foreground"], "accent": data["colors"]["color1"]}
    except (OSError, ValueError, KeyError):
        pass
    return c


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def rgba(h, a):
    r, g, b = hex_rgb(h)
    return f"rgba({int(r * 255)},{int(g * 255)},{int(b * 255)},{a})"


def ink(h):
    r, g, b = hex_rgb(h)
    return "#101010" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.5 else "#ffffff"


SERIES = {"mem": "#8fd0e6", "up": "#8fd0e6", "read": "#e7c36a", "write": "#d98ae0", "watts": "#9fd98a",
          "gpu": "#c9a3f0", "temp": "#e7c36a"}


def series_color(key, accent):
    return accent if key in ("cpu", "down") else SERIES.get(key, "#cccccc")


def css_text():
    p = wal()
    a, b, f, k = p["accent"], p["bg"], p["fg"], ink(p["accent"])
    return f"""
    * {{ font-family: "Inter", {NERD}, sans-serif; color: {f}; outline-style: none; text-shadow: none; }}
    window {{ background: transparent; }}
    .backdrop {{ background: rgba(0,0,0,.30); }}
    .fullbg {{ background: {rgba(b, .96)}; }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; }}
    .panel {{ background: {rgba(b, .90)}; border: 1px solid {rgba(f, .13)}; border-radius: 24px; padding: 18px; }}
    .card {{ background: {rgba(f, .05)}; border-radius: 16px; padding: 12px 14px; }}
    .title {{ font-size: 19px; font-weight: 800; }}
    .dim {{ font-size: 12px; color: {rgba(f, .68)}; }}
    .cardname {{ font-size: 13px; color: {rgba(f, .72)}; }}
    .big {{ font-size: 24px; font-weight: 700; }}
    .mid {{ font-size: 17px; font-weight: 700; }}
    .huge {{ font-size: 40px; font-weight: 800; }}
    .seg {{ border-radius: 10px; padding: 6px 12px; background: {rgba(f, .08)}; font-size: 13px; }}
    .seg:hover {{ background: {rgba(f, .14)}; }}
    .seg.on {{ background: {a}; }}
    .seg.on label {{ color: {k}; font-weight: 700; }}
    .x {{ border-radius: 99px; min-width: 32px; min-height: 32px; padding: 0; background: {rgba(f, .08)}; }}
    .x:hover {{ background: rgba(229,72,77,.8); }}
    .x label {{ font-family: {NERD}; font-size: 15px; }}
    .end {{ border-radius: 8px; padding: 3px 9px; background: {rgba(f, .08)}; font-size: 12px; }}
    .end:hover {{ background: rgba(229,72,77,.55); }}
    .end.sure {{ background: rgba(229,72,77,.85); }}
    .end:disabled {{ opacity: .35; }}
    .row {{ font-size: 13px; }}
    .num {{ font-size: 12.5px; color: {rgba(f, .78)}; }}
    .head {{ font-size: 12px; color: {rgba(f, .6)}; }}
    .head:hover {{ color: {f}; }}
    .head.on {{ color: {a}; font-weight: 700; }}
    .sep {{ background: {rgba(f, .1)}; min-height: 1px; }}
    levelbar trough {{ background: {rgba(f, .1)}; border: none; border-radius: 99px; min-height: 6px; padding: 0; }}
    levelbar block {{ border: none; border-radius: 99px; min-height: 6px; }}
    levelbar block.filled, levelbar block.low, levelbar block.high, levelbar block.full {{ background: {a}; }}
    levelbar block.empty {{ background: transparent; }}
    """


def lab(text="", *classes, xalign=0.0, ellipsize=False):
    w = Gtk.Label(label=text)
    w.set_xalign(xalign)
    if ellipsize:
        w.set_ellipsize(Pango.EllipsizeMode.END)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def cls(w, *names, on=True):
    ctx = w.get_style_context()
    for n in names:
        (ctx.add_class if on else ctx.remove_class)(n)
    return w


def btn(child, on_click, *classes):
    b = Gtk.Button()
    b.set_can_focus(False)
    b.add(child if isinstance(child, Gtk.Widget) else lab(child, xalign=0.5))
    cls(b, *classes)
    b.connect("clicked", lambda *_: on_click())
    return b


# ------------------------------------------------------------------------------ drawing
class Graph(Gtk.DrawingArea):
    """Lines (and a filled area under the first) for some of the sampler's histories."""

    def __init__(self, mon, keys, height, top=None, fill=True, grid=True):
        super().__init__()
        self.mon, self.keys, self.top, self.fill, self.grid = mon, keys, top, fill, grid
        self.set_size_request(60, height)
        self.connect("draw", self.on_draw)

    def points(self, key, n):
        """[(age in samples, value)] for the last n samples, averaged down to at most 300 points."""
        data = list(self.mon.s.h[key])[-n:]
        m = len(data)
        pts = [(m - 1 - j, v) for j, v in enumerate(data)]
        if m > 300:
            size = m / 300
            out = []
            for b in range(300):
                chunk = pts[int(b * size):int((b + 1) * size)] or pts[int(b * size):int(b * size) + 1]
                out.append((sum(a for a, _ in chunk) / len(chunk), sum(v for _, v in chunk) / len(chunk)))
            pts = out
        return pts

    def on_draw(self, w, cr):
        a = w.get_allocation()
        W, H = a.width, a.height
        n = self.mon.range_secs
        p = self.mon.colors
        fr, fg, fb = hex_rgb(p["fg"])
        if self.grid:
            cr.set_source_rgba(fr, fg, fb, 0.07)
            cr.set_line_width(1)
            for k in (1, 2, 3):
                y = round(H * k / 4) + 0.5
                cr.move_to(0, y)
                cr.line_to(W, y)
            cr.stroke()
        series = [(k, self.points(k, n)) for k in self.keys]
        top = self.top
        if top is None:                               # rates: scale to the highest value shown
            top = max([max(v for _a, v in d) if d else 0 for _k, d in series] + [1.0]) * 1.15
        for idx, (key, data) in enumerate(series):
            if len(data) < 2:
                continue
            r, g, b = hex_rgb(series_color(key, p["accent"]))
            # the newest sample at the right edge; history not kept yet stays empty on the left
            pts = [(W - age * W / max(1, n - 1), H - 1.5 - min(v, top) / top * (H - 4)) for age, v in data]
            if self.fill and idx == 0:
                cr.move_to(pts[0][0], H)
                for x, y in pts:
                    cr.line_to(x, y)
                cr.line_to(pts[-1][0], H)
                cr.close_path()
                cr.set_source_rgba(r, g, b, 0.22)
                cr.fill()
            cr.move_to(*pts[0])
            for x, y in pts[1:]:
                cr.line_to(x, y)
            cr.set_source_rgba(r, g, b, 1)
            cr.set_line_width(2)
            cr.set_line_join(1)
            cr.stroke()
        return False


class Spark(Gtk.DrawingArea):
    """A program's CPU over the last 30 seconds."""

    def __init__(self, mon):
        super().__init__()
        self.mon, self.data = mon, []
        self.set_size_request(110, 18)
        self.connect("draw", self.on_draw)

    def on_draw(self, w, cr):
        a = w.get_allocation()
        d = self.data
        if len(d) < 2:
            return False
        top = max(max(d), 5)
        r, g, b = hex_rgb(self.mon.colors["accent"])
        for j, v in enumerate(d):
            x = a.width * j / (len(d) - 1)
            y = a.height - 1 - v / top * (a.height - 3)
            (cr.move_to if j == 0 else cr.line_to)(x, y)
        cr.set_source_rgba(r, g, b, 1)
        cr.set_line_width(1.5)
        cr.stroke()
        return False


class Dial(Gtk.DrawingArea):
    def __init__(self, mon, size=210):
        super().__init__()
        self.mon, self.value, self.key = mon, 0.0, "cpu"
        self.set_size_request(size, size)
        self.connect("draw", self.on_draw)

    def on_draw(self, w, cr):
        a = w.get_allocation()
        s = min(a.width, a.height)
        cx, cy, rad = a.width / 2, a.height / 2, s / 2 - 12
        start, sweep = math.radians(135), math.radians(270)
        fr, fg, fb = hex_rgb(self.mon.colors["fg"])
        cr.set_line_width(15)
        cr.set_line_cap(1)
        cr.set_source_rgba(fr, fg, fb, 0.09)
        cr.arc(cx, cy, rad, start, start + sweep)
        cr.stroke()
        v = max(0.0, min(100.0, self.value))
        if v > 0.5:
            r, g, b = hex_rgb(series_color(self.key, self.mon.colors["accent"]))
            cr.set_source_rgba(r, g, b, 1)
            cr.arc(cx, cy, rad, start, start + sweep * v / 100)
            cr.stroke()
        return False


# ------------------------------------------------------------------------------ the window
class Monitor:
    def __init__(self):
        self.s = Sampler()
        self.win = None
        self.view = None
        self.tab = "overview"
        self.sort = "cpu"
        self.range_secs = 60
        self.colors = wal()
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.css.load_from_data(css_text().encode())
        self.colors_mtime = self.wal_mtime()
        self.sure = None                       # the program whose End was clicked once
        GLib.timeout_add(1000, self.tick)

    # -------------------------------------------------------------- data
    @staticmethod
    def wal_mtime():
        try:
            return (HOME / ".cache" / "wal" / "colors.json").stat().st_mtime
        except OSError:
            return 0

    def tick(self):
        self.s.sample()
        if self.win is not None:
            self.s.sample_procs()
            m = self.wal_mtime()
            if m != self.colors_mtime:
                self.colors_mtime = m
                self.colors = wal()
                self.css.load_from_data(css_text().encode())
            self.refresh()
        return True

    # -------------------------------------------------------------- show / hide
    def request(self, view=""):
        if view not in VIEWS:
            if self.win is not None:          # the shortcut again closes it
                self.close()
                return
            view = read(VIEW_FILE).strip()
            view = view if view in VIEWS else "panel"
        if self.win is not None and view == self.view:
            self.close()
            return
        self.open(view)

    def open(self, view):
        if self.win is not None:
            self.win.destroy()
        self.view = view
        try:
            VIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
            VIEW_FILE.write_text(view)
        except OSError:
            pass
        self.s.sample_procs()
        self.sort_btns = {}
        self.win = {"panel": self.build_panel, "side": self.build_side, "full": self.build_full}[view]()
        self.win.connect("key-press-event", self.on_key)
        self.win.show_all()
        self.refresh()                          # after show_all: it hides the unused rows
        self.after_show()

    def close(self):
        if self.win is not None:
            self.win.destroy()
        self.win = None
        self.sure = None
        self.s.prev_proc = {}
        self.s.proc_hist = {}

    def layer_window(self, namespace, layer, anchors, keyboard, zone=-1, margins=None):
        w = Gtk.Window(title="System monitor")
        w.set_app_paintable(True)
        if w.get_screen().get_rgba_visual():
            w.set_visual(w.get_screen().get_rgba_visual())
        if GtkLayerShell:
            GtkLayerShell.init_for_window(w)
            GtkLayerShell.set_namespace(w, namespace)
            GtkLayerShell.set_layer(w, layer)
            GtkLayerShell.set_keyboard_mode(w, keyboard)
            for e in anchors:
                GtkLayerShell.set_anchor(w, e, True)
            for e, px in (margins or {}).items():
                GtkLayerShell.set_margin(w, e, px)
            GtkLayerShell.set_exclusive_zone(w, zone)
        else:
            w.set_default_size(1200, 760)
        return w

    def screen_size(self):
        try:
            disp = Gdk.Display.get_default()
            mon = disp.get_primary_monitor() or disp.get_monitor(0)
            g = mon.get_geometry()
            return g.width, g.height
        except Exception:                      # noqa: BLE001
            return 1920, 1080

    def header(self, title, extra=None):
        h = Gtk.Box(spacing=10)
        h.pack_start(lab(title, "title"), False, False, 0)
        self.l_up = lab("", "dim")
        h.pack_start(self.l_up, False, False, 0)
        right = Gtk.Box(spacing=6)
        if extra is not None:
            right.pack_start(extra, False, False, 0)
        views = Gtk.Box(spacing=4)
        for v, name in (("panel", "Panel"), ("side", "Side"), ("full", "Full screen")):
            b = btn(name, lambda v=v: self.open(v), "seg")
            cls(b, "on", on=v == self.view)
            views.pack_start(b, False, False, 0)
        right.pack_start(views, False, False, 0)
        right.pack_start(btn(lab("\U000f0156", xalign=0.5), self.close, "x"), False, False, 0)
        h.pack_end(right, False, False, 0)
        return h

    def range_buttons(self):
        box = Gtk.Box(spacing=4)
        self.range_btns = {}
        for name, secs in RANGES:
            b = btn(name, lambda s=secs: self.set_range(s), "seg")
            cls(b, "on", on=secs == self.range_secs)
            self.range_btns[secs] = b
            box.pack_start(b, False, False, 0)
        return box

    def set_range(self, secs):
        self.range_secs = secs
        for s, b in self.range_btns.items():
            cls(b, "on", on=s == secs)
        self.redraw()

    # -------------------------------------------------------------- the three views
    def card(self, name, keys, height, top=None):
        c = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6), "card")
        head = Gtk.Box(spacing=8)
        head.pack_start(lab(name, "cardname"), False, False, 0)
        sub = lab("", "dim", ellipsize=True)
        head.pack_start(sub, True, True, 0)
        big = lab("", "big", xalign=1.0)
        head.pack_end(big, False, False, 0)
        c.pack_start(head, False, False, 0)
        g = Graph(self, keys, height, top=top)
        c.pack_start(g, False, False, 0)
        foot = lab("", "dim", ellipsize=True)
        c.pack_start(foot, False, False, 0)
        self.graphs.append(g)
        return c, sub, big, foot

    def build_panel(self):
        sw, sh = self.screen_size()
        w = self.layer_window("sysmon", GtkLayerShell.Layer.OVERLAY if GtkLayerShell else None,
                              [GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT,
                               GtkLayerShell.Edge.RIGHT] if GtkLayerShell else [],
                              GtkLayerShell.KeyboardMode.EXCLUSIVE if GtkLayerShell else None)
        self.graphs = []
        back = cls(Gtk.EventBox(), "backdrop")
        back.connect("button-press-event", lambda *_: (self.close(), True)[1])
        holder = Gtk.EventBox()
        holder.connect("button-press-event", lambda *_: True)
        holder.set_halign(Gtk.Align.CENTER)
        holder.set_valign(Gtk.Align.CENTER)
        panel = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12), "panel")
        panel.set_size_request(min(1160, sw - 80), min(720, sh - 80))
        tabs = Gtk.Box(spacing=4)
        self.tab_btns = {}
        for t, name in (("overview", "Overview"), ("processes", "Processes")):
            b = btn(name, lambda t=t: self.set_tab(t), "seg")
            self.tab_btns[t] = b
            tabs.pack_start(b, False, False, 0)
        tabs.pack_start(Gtk.Box(), False, False, 6)
        tabs.pack_start(self.range_buttons(), False, False, 0)
        panel.pack_start(self.header("System", tabs), False, False, 0)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(120)

        # overview: six cards, then the top programs
        ov = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        self.c_cpu = self.card("CPU", ["cpu"], 86, 100)
        self.cores_box = Gtk.Box(spacing=6, homogeneous=True)
        self.c_cpu[0].pack_start(self.cores_box, False, False, 0)
        self.core_bars = []
        for _ in range(min(NCPU, 8)):
            pb = Gtk.LevelBar()
            pb.set_min_value(0)
            pb.set_max_value(100)
            self.core_bars.append(pb)
            self.cores_box.pack_start(pb, True, True, 0)
        self.c_mem = self.card("Memory", ["mem"], 86, 100)
        self.c_net = self.card("Network", ["down", "up"], 86)
        self.c_disk = self.card("Disk", ["read", "write"], 56)
        self.c_bat = self.card("Battery" if self.s.bat else "Power", ["watts"], 56)
        self.c_gpu = self.card("Graphics" if self.s.rc6 else "Temperature", ["gpu"] if self.s.rc6 else ["temp"], 56, 100)
        for i, c in enumerate((self.c_cpu, self.c_mem, self.c_net, self.c_disk, self.c_bat, self.c_gpu)):
            grid.attach(c[0], i % 3, i // 3, 1, 1)
        ov.pack_start(grid, False, False, 0)
        procs_card = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "card")
        procs_card.pack_start(self.proc_header(), False, False, 0)
        self.proc_rows = [self.proc_row(spark=True) for _ in range(6)]
        for r in self.proc_rows:
            procs_card.pack_start(r, False, False, 0)
        ov.pack_start(procs_card, True, True, 0)
        self.stack.add_named(ov, "overview")

        # processes: a longer list
        pv = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "card")
        pv.pack_start(self.proc_header(), False, False, 0)
        self.proc_rows_all = [self.proc_row(spark=True) for _ in range(18)]
        for r in self.proc_rows_all:
            pv.pack_start(r, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(pv)
        self.stack.add_named(scroll, "processes")
        panel.pack_start(self.stack, True, True, 0)
        holder.add(panel)
        back.add(holder)
        w.add(back)
        return w

    def build_side(self):
        anchors = [GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.RIGHT] if GtkLayerShell else []
        m = {GtkLayerShell.Edge.TOP: 8, GtkLayerShell.Edge.BOTTOM: 12, GtkLayerShell.Edge.RIGHT: 12} if GtkLayerShell else {}
        # TOP layer with an exclusive zone: windows make room for it and stay usable
        w = self.layer_window("sysmon-side", GtkLayerShell.Layer.TOP if GtkLayerShell else None, anchors,
                              GtkLayerShell.KeyboardMode.ON_DEMAND if GtkLayerShell else None, zone=400, margins=m)
        self.graphs = []
        panel = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10), "panel")
        panel.set_size_request(388, -1)
        h = Gtk.Box(spacing=8)
        h.pack_start(lab("System", "title"), False, False, 0)
        self.l_up = lab("", "dim")
        h.pack_start(self.l_up, False, False, 0)
        h.pack_end(btn(lab("\U000f0156", xalign=0.5), self.close, "x"), False, False, 0)
        h.pack_end(btn("Panel", lambda: self.open("panel"), "seg"), False, False, 0)
        panel.pack_start(h, False, False, 0)
        self.side_rows = []
        defs = [("CPU", ["cpu"], 100), ("Memory", ["mem"], 100), ("Network", ["down", "up"], None),
                ("Disk", ["read", "write"], None)]
        defs.append(("Battery", ["watts"], None) if self.s.bat else ("Temperature", ["temp"], 100))
        for name, keys, top in defs:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            head = Gtk.Box(spacing=8)
            head.pack_start(lab(name, "cardname"), False, False, 0)
            sub = lab("", "dim", ellipsize=True)
            head.pack_start(sub, True, True, 0)
            val = lab("", "mid", xalign=1.0)
            head.pack_end(val, False, False, 0)
            box.pack_start(head, False, False, 0)
            g = Graph(self, keys, 46, top=top, grid=False)
            self.graphs.append(g)
            box.pack_start(g, False, False, 0)
            panel.pack_start(box, False, False, 0)
            self.side_rows.append((keys[0], sub, val))
        panel.pack_start(cls(Gtk.Box(), "sep"), False, False, 4)
        panel.pack_start(self.proc_header(compact=True), False, False, 0)
        self.proc_rows = [self.proc_row(spark=False) for _ in range(8)]
        for r in self.proc_rows:
            panel.pack_start(r, False, False, 0)
        panel.pack_end(lab("Esc closes · 1 2 3 switch view", "dim"), False, False, 0)
        w.add(panel)
        return w

    def build_full(self):
        w = self.layer_window("sysmon-full", GtkLayerShell.Layer.OVERLAY if GtkLayerShell else None,
                              [GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT,
                               GtkLayerShell.Edge.RIGHT] if GtkLayerShell else [],
                              GtkLayerShell.KeyboardMode.EXCLUSIVE if GtkLayerShell else None)
        self.graphs = []
        sw, sh = self.screen_size()
        bg = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24), "fullbg")
        bg.set_border_width(40)
        bg.pack_start(self.header("System", self.range_buttons()), False, False, 0)
        dials = Gtk.Box(spacing=24, homogeneous=True)
        size = max(150, min(230, (sw - 200) // 4 - 30, sh // 4))
        self.dials = []
        defs = [("cpu", "Processor"), ("mem", "Memory"), ("temp", "Temperature"),
                ("bat" if self.s.bat else "gpu", "Battery" if self.s.bat else "Graphics")]
        for key, name in defs:
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            ov = Gtk.Overlay()
            d = Dial(self, size)
            d.key = {"bat": "watts"}.get(key, key)
            ov.add(d)
            mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            mid.set_halign(Gtk.Align.CENTER)
            mid.set_valign(Gtk.Align.CENTER)
            v = lab("", "huge", xalign=0.5)
            u = lab("", "dim", xalign=0.5)
            mid.pack_start(v, False, False, 0)
            mid.pack_start(u, False, False, 0)
            ov.add_overlay(mid)
            col.pack_start(ov, False, False, 0)
            col.pack_start(lab(name, "mid", xalign=0.5), False, False, 0)
            sub = lab("", "dim", xalign=0.5)
            col.pack_start(sub, False, False, 0)
            dials.pack_start(col, True, True, 0)
            self.dials.append((key, d, v, u, sub))
        bg.pack_start(dials, False, False, 0)
        bottom = Gtk.Box(spacing=24)
        gcard = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6), "card")
        self.l_legend = lab("", "dim")
        gcard.pack_start(self.l_legend, False, False, 0)
        g = Graph(self, ["cpu", "mem"], 120, top=100, fill=False)
        self.graphs.append(g)
        gcard.pack_start(g, True, True, 0)
        bottom.pack_start(gcard, True, True, 0)
        pcard = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "card")
        pcard.set_size_request(380, -1)
        pcard.pack_start(self.proc_header(compact=True), False, False, 0)
        self.proc_rows = [self.proc_row(spark=False) for _ in range(7)]
        for r in self.proc_rows:
            pcard.pack_start(r, False, False, 0)
        bottom.pack_start(pcard, False, False, 0)
        bg.pack_start(bottom, True, True, 0)
        w.add(bg)
        return w

    # -------------------------------------------------------------- programs
    def proc_header(self, compact=False):
        h = Gtk.Box(spacing=10)
        h.pack_start(lab("Using the most", "cardname"), True, True, 0)
        for key, name, width in (("cpu", "CPU", 60), ("mem", "Memory", 80)):
            b = btn(lab(name, xalign=1.0), lambda k=key: self.set_sort(k), "head")
            b.set_size_request(width, -1)
            cls(b, "on", on=key == self.sort)
            self.sort_btns.setdefault(key, []).append(b)
            h.pack_start(b, False, False, 0)
        if not compact:
            h.pack_start(lab("", xalign=1.0), False, False, 28)
        return h

    def proc_row(self, spark=True):
        r = cls(Gtk.Box(spacing=10), "row")
        r.name = lab("", ellipsize=True)
        r.pack_start(r.name, True, True, 0)
        r.spark = None
        if spark:
            r.spark = Spark(self)
            r.pack_start(r.spark, False, False, 0)
        r.cpu = lab("", "num", xalign=1.0)
        r.cpu.set_size_request(60, -1)
        r.mem = lab("", "num", xalign=1.0)
        r.mem.set_size_request(80, -1)
        r.pack_start(r.cpu, False, False, 0)
        r.pack_start(r.mem, False, False, 0)
        r.proc = None
        if spark:
            r.end = btn("End", lambda r=r: self.end(r), "end")
            r.pack_start(r.end, False, False, 0)
        else:
            r.end = None
        return r

    def set_sort(self, key):
        self.sort = key
        for k, bl in self.sort_btns.items():
            for b in bl:
                cls(b, "on", on=k == key)
        self.refresh()

    def set_tab(self, tab):
        self.tab = tab
        self.stack.set_visible_child_name(tab)
        for t, b in self.tab_btns.items():
            cls(b, "on", on=t == tab)

    def end(self, row):
        p = row.proc
        if not p or not p[4]:
            return
        if self.sure != p[0]:
            self.sure = p[0]                  # first click: ask again
            self.refresh()
            return
        for pid in p[3]:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        self.sure = None
        self.refresh()

    def fill_procs(self, rows):
        key = (lambda p: p[1]) if self.sort == "cpu" else (lambda p: p[2])
        procs = sorted(self.s.procs, key=key, reverse=True)
        for r, p in zip(rows, procs + [None] * len(rows)):
            r.proc = p
            if p is None:
                r.set_visible(False)
                continue
            r.set_visible(True)
            count = len(p[3])
            r.name.set_text(p[0] + (f"  ×{count}" if count > 1 else ""))
            r.cpu.set_text(f"{p[1]:.1f}%")
            r.mem.set_text(human_bytes(p[2]))
            if r.spark is not None:
                r.spark.data = list(self.s.proc_hist.get(p[0], []))
                r.spark.queue_draw()
            if r.end is not None:
                r.end.set_sensitive(p[4])
                r.end.get_child().set_text("Sure?" if self.sure == p[0] else "End")
                cls(r.end, "sure", on=self.sure == p[0])

    # -------------------------------------------------------------- numbers
    def latest(self, key, default=0.0):
        h = self.s.h[key]
        return h[-1] if h else default

    def texts(self):
        s, i = self.s, self.s.info
        t = {}
        temp = self.latest("temp", None)
        freq = f"{i['freq']:.1f} GHz" if i.get("freq") else ""
        t["cpu_sub"] = " · ".join(x for x in (f"{NCPU} threads", freq, f"{temp:.0f} °C" if temp else "") if x)
        t["cpu"] = f"{self.latest('cpu'):.0f}%"
        t["mem"] = f"{i['mem_used'] / 2**30:.1f} GiB"
        t["mem_sub"] = f"of {i['mem_total'] / 2**30:.1f} GiB"
        t["mem_foot"] = f"Cache {i['mem_cache'] / 2**30:.1f} · swap {i['swap'] / 2**30:.1f} GiB"
        t["net"] = human_rate(self.latest("down"))
        t["net_sub"] = f"up {human_rate(self.latest('up'))}"
        t["net_foot"] = f"Down and up · {human_bytes(i.get('net_total', 0))} since it started"
        t["disk"] = human_rate(self.latest("read") + self.latest("write"))
        t["disk_sub"] = f"{human_bytes(i.get('disk_used', 0))} of {human_bytes(i.get('disk_total', 0))}"
        t["disk_foot"] = f"Read {human_rate(self.latest('read'))} · write {human_rate(self.latest('write'))}"
        if s.bat:
            st = i.get("bat_status", "")
            t["bat"] = f"{i['bat']}%" if i.get("bat") is not None else "?"
            t["bat_sub"] = {"Discharging": "on battery", "Charging": "charging", "Full": "full"}.get(st, st.lower())
            left = i.get("bat_left")
            t["bat_foot"] = f"{self.latest('watts'):.1f} W now" + (f" · about {duration(left)} left" if left else "")
        else:
            t["bat"], t["bat_sub"], t["bat_foot"] = "", "", ""
        t["gpu"] = f"{self.latest('gpu'):.0f}%" if s.rc6 else (f"{temp:.0f} °C" if temp else "")
        t["gpu_sub"] = "busy" if s.rc6 else ""
        t["gpu_foot"] = "Share of time the graphics chip was working" if s.rc6 else "Processor temperature"
        t["up"] = f"up {duration(i.get('uptime', 0))}" + (f" · {s.cpu_name}" if s.cpu_name else "")
        return t

    def refresh(self):
        if self.win is None:
            return
        t = self.texts()
        self.l_up.set_text(t["up"])
        if self.view == "panel":
            for c, k in ((self.c_cpu, "cpu"), (self.c_mem, "mem"), (self.c_net, "net"), (self.c_disk, "disk"),
                         (self.c_bat, "bat"), (self.c_gpu, "gpu")):
                c[1].set_text(t.get(k + "_sub", ""))
                c[2].set_text(t.get(k, ""))
                c[3].set_text(t.get(k + "_foot", ""))
            self.c_cpu[3].set_text(t["cpu_sub"])
            self.c_cpu[1].set_text("")
            for bar, v in zip(self.core_bars, self.s.cores):
                bar.set_value(v)
            self.fill_procs(self.proc_rows)
            self.fill_procs(self.proc_rows_all)
        elif self.view == "side":
            vals = {"cpu": (t["cpu_sub"], t["cpu"]), "mem": (t["mem_sub"], t["mem"]), "down": (t["net_sub"], t["net"]),
                    "read": (t["disk_sub"], t["disk"]), "watts": (t["bat_foot"], t["bat"]),
                    "temp": ("", t["gpu"])}
            for key, sub, val in self.side_rows:
                a, b = vals.get(key, ("", ""))
                sub.set_text(a)
                val.set_text(b)
            self.fill_procs(self.proc_rows)
        else:
            temp = self.latest("temp", 0)
            for key, d, v, u, sub in self.dials:
                if key == "cpu":
                    d.value, vt, ut, st = self.latest("cpu"), f"{self.latest('cpu'):.0f}", "percent", t["cpu_sub"]
                elif key == "mem":
                    d.value, vt, ut, st = self.latest("mem"), f"{self.s.info['mem_used'] / 2**30:.1f}", "GiB used", t["mem_sub"]
                elif key == "temp":
                    d.value, vt, ut, st = temp, f"{temp:.0f}", "°C", "fan quiet" if temp < 65 else "warm" if temp < 80 else "hot"
                elif key == "bat":
                    d.value = self.s.info.get("bat") or 0
                    vt, ut, st = f"{d.value}", "percent", t["bat_foot"]
                else:
                    d.value, vt, ut, st = self.latest("gpu"), f"{self.latest('gpu'):.0f}", "percent", "graphics chip"
                v.set_text(vt)
                u.set_text(ut)
                sub.set_text(st)
                d.queue_draw()
            label = next(n for s_, n in RANGES if s_ == self.range_secs)
            self.l_legend.set_markup(f"Last {label} · <span foreground='{self.colors['accent']}'>CPU</span> · "
                                     f"<span foreground='{SERIES['mem']}'>memory</span>")
            self.fill_procs(self.proc_rows)
        self.redraw()

    def redraw(self):
        for g in getattr(self, "graphs", []):
            g.queue_draw()

    def after_show(self):
        if self.view == "panel":
            self.set_tab(self.tab)

    def on_key(self, _w, e):
        k = e.keyval
        if k == Gdk.KEY_Escape:
            self.close()
        elif k in (Gdk.KEY_1, Gdk.KEY_ampersand, Gdk.KEY_KP_1):
            self.open("panel")
        elif k in (Gdk.KEY_2, Gdk.KEY_eacute, Gdk.KEY_KP_2):
            self.open("side")
        elif k in (Gdk.KEY_3, Gdk.KEY_quotedbl, Gdk.KEY_KP_3):
            self.open("full")
        elif k in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab) and self.view == "panel":
            self.set_tab("processes" if self.tab == "overview" else "overview")
        else:
            return False
        return True


def main():
    # here only when no monitor is running yet (see _signal_running): become the one that stays
    DAEMON_PID.write_text(str(os.getpid()))
    try:
        GLib.set_prgname("sysmon")
        mon = Monitor()

        def on_usr1():
            want = read(REQUEST).strip()
            mon.request(want)
            return True
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, on_usr1)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (Gtk.main_quit(), False)[1])
        if "--daemon" not in sys.argv:
            mon.request(next((a for a in sys.argv[1:] if a in VIEWS), ""))
        Gtk.main()
    finally:
        try:
            if DAEMON_PID.read_text().strip() == str(os.getpid()):
                DAEMON_PID.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
