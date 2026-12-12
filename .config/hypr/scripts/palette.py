#!/usr/bin/env python3
"""palette.py - the command palette (Super + Space): one search for everything.

    apps          open them (the ones you use most come first)
    settings      every page and every setting, opens Settings right on it
    actions       lock, shut down, screenshot, dark mode, night light, Wi-Fi ...
    shortcuts     every key combination; Enter runs it
    files         recent files, and files in your home folder (3 letters or more)
    2+3*4         calculator: Enter copies the result (a comma works as the decimal point)
    :smile        emoji: Enter copies it
    > command     runs a command in the terminal

    ↑ ↓  move     Enter  open     Esc  close     Tab  next section

Colours follow the wallpaper. Uses shared with the other overlay menus: one at a time.
"""

import ast
import json
import math
import operator
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlparse

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk   # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell     # noqa: E402
except (ImportError, ValueError):
    GtkLayerShell = None

HOME = Path.home()
SCRIPTS = Path(__file__).resolve().parent
S = str(SCRIPTS)
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
PID_FILE = RUN / "overlay-menu.pid"            # shared with the other overlay menus
USAGE = HOME / ".cache" / "akim-dotfiles" / "palette-usage.json"
NERD = '"JetBrainsMono Nerd Font"'

# section key: (title, how many rows at most)
SECTIONS = [("calc", "Calculator", 1), ("top", "Top hit", 1), ("recent", "Recent", 6), ("app", "Apps", 6),
            ("setting", "Settings", 6), ("action", "Actions", 6), ("shortcut", "Shortcuts", 5),
            ("file", "Files", 6), ("emoji", "Emoji", 8), ("run", "Run", 1), ("hint", "Try", 4)]
LIMITS = {k: n for k, _t, n in SECTIONS}
ORDER = {k: i for i, (k, _t, _n) in enumerate(SECTIONS)}

I_SET, I_ACT, I_KEY, I_FILE, I_DIR, I_CALC, I_TERM = ("\U000f0493", "\U000f0241", "\U000f030c", "\U000f0214",
                                                      "\U000f024b", "\U000f00ec", "\U000f018d")

# title, keywords, icon, shell command, ask before running
ACTIONS = [
    ("Lock the screen", "lock hyprlock away", "\U000f033e", "pidof hyprlock || hyprlock", False),
    ("Sleep", "suspend standby", "\U000f04b2", "systemctl suspend", False),
    ("Log out", "logout exit leave session quit hyprland", "\U000f0343", "hyprctl dispatch exit", True),
    ("Restart", "reboot restart", "\U000f0709", "systemctl reboot", True),
    ("Shut down", "poweroff shutdown turn off", "\U000f0425", "systemctl poweroff", True),
    ("Power menu", "shutdown reboot logout", "\U000f0425", f"{S}/snmenu-toggle.sh", False),
    ("Capture bar", "screenshot screen shot print capture", "\U000f0100", f"{S}/screenshot.sh", False),
    ("Screenshot of an area", "screenshot region capture", "\U000f0100", f"{S}/screenshot.sh region", False),
    ("Screenshot of the screen", "screenshot full capture", "\U000f0100", f"{S}/screenshot.sh full", False),
    ("Record the screen", "video record capture", "\U000f044a", f"{S}/screenshot.sh record-screen", False),
    ("Record an area", "video record capture region", "\U000f044a", f"{S}/screenshot.sh record-area", False),
    ("Copy text from the screen", "ocr text read capture", "\U000f0284", f"{S}/screenshot.sh text", False),
    ("Pick a colour", "color colour picker eyedropper hex", "\U000f0266", f"{S}/screenshot.sh color", False),
    ("Light or dark desktop", "dark mode light theme toggle night", "\U000f050e", f"{S}/theme-mode.sh toggle", False),
    ("Night light", "warm blue light eyes toggle", "\U000f0594", f"{S}/nightlight.sh toggle", False),
    ("Do not disturb", "notifications silence dnd quiet", "\U000f009b", "swaync-client -d", False),
    ("Caffeine", "keep awake no sleep coffee", "\U000f0176", f"{S}/caffeine-toggle.sh", False),
    ("Next wallpaper", "wallpaper background change", "\U000f02e9", f"{S}/switch-wallpaper.sh next", False),
    ("Choose a wallpaper", "wallpaper background picker", "\U000f02e9", f"{S}/rofi-wallpaper.sh", False),
    ("Bar style", "waybar theme bar", "\U000f0b28", f"python3 {S}/overlay_menu.py bartheme", False),
    ("Clipboard", "history copy paste", "\U000f0147", f"python3 {S}/clipboard.py", False),
    ("On-screen keyboard", "virtual keyboard type touch osk", "\U000f030c", f"python3 {S}/vkbd.py", False),
    ("Focus for 25 minutes", "focus 25 pomodoro timer work concentrate", "\U000f051b", f"python3 {S}/focus.py start 25", False),
    ("Focus for 50 minutes", "focus 50 pomodoro timer work concentrate", "\U000f051b", f"python3 {S}/focus.py start 50", False),
    ("Focus timer", "focus pomodoro timer pause stop", "\U000f051b", f"python3 {S}/focus.py panel", False),
    ("Stop focusing", "focus stop timer pomodoro", "\U000f051b", f"python3 {S}/focus.py stop", False),
    ("Share Wi-Fi", "wifi share qr code password phone network", "\U000f0432", f"python3 {S}/netmenu.py wifi-share", False),
    ("Calendar and weather", "calendar date weather month sun", "\U000f00ed", f"python3 {S}/datepanel.py", False),
    ("Check my setup", "doctor help broken problem missing fix health", "\U000f04d9",
     f"python3 {S}/settings.py --find doctor", False),
    ("Send a report", "report logs help problem bug copy", "\U000f0219",
     f"sh -c 'notify-send \"Report\" \"$(python3 {S}/doctor.py report)\"'", False),
    ("Quick panel", "wifi bluetooth volume brightness", "\U000f0493", f"python3 {S}/quickpanel.py", False),
    ("Notifications", "notification center swaync", "\U000f009a", "swaync-client -t -sw", False),
    ("Wi-Fi", "wifi network internet wireless", "\U000f05a9", f"python3 {S}/netmenu.py wifi", False),
    ("Bluetooth", "bluetooth headphones devices", "\U000f00af", f"python3 {S}/netmenu.py bt", False),
    ("Screens", "display monitor hdmi projector mirror extend", "\U000f0379", f"python3 {S}/overlay_menu.py screens", False),
    ("System monitor", "task manager cpu memory processes btop graphs usage kill", "\U000f04c5",
     f"python3 {S}/sysmon.py", False),
    ("Power profile", "battery performance saver balanced", "\U000f0079", f"{S}/power-mode.sh menu", False),
    ("Mute the sound", "volume mute audio", "\U000f075f", f"{S}/volume-control.sh mute", False),
    ("Mute the microphone", "mic microphone mute", "\U000f036d", f"{S}/volume-control.sh mic-mute", False),
    ("Emoji and characters", "emoji symbols characters", "\U000f0785", "gnome-characters || flatpak run org.gnome.Characters", False),
    ("All shortcuts", "keys keybinds cheatsheet help", I_KEY, f"python3 {S}/overlay_menu.py shortcuts", False),
    ("Settings", "preferences options configure", I_SET, f"python3 {S}/settings.py", False),
    ("Check for updates", "update upgrade new version what's new changes", "\U000f06b0",
     f"python3 {S}/settings.py --find update", False),
    ("Welcome tour", "tour help start intro welcome", "\U000f02fd", f"python3 {S}/welcome.py", False),
    ("Update the dotfiles", "update upgrade akim-update new version", "\U000f06b0",
     "kitty --hold sh -c 'akim-update || ~/.local/bin/akim-update'", False),
    ("Close the window", "close kill quit window", "\U000f05ad", "hyprctl dispatch killactive", False),
    ("Float the window", "floating tile window", "\U000f05b0", f"{S}/toggle-float-center.sh", False),
    ("Fullscreen", "fullscreen window maximize", "\U000f0293", "hyprctl dispatch fullscreen", False),
]


# ------------------------------------------------------------------------------ look
def palette():
    c = {"bg": "#141824", "fg": "#eef1f7", "accent": "#7aa2f7"}
    try:
        data = json.loads((HOME / ".cache" / "wal" / "colors.json").read_text(encoding="utf-8"))
        c = {"bg": data["special"]["background"], "fg": data["special"]["foreground"], "accent": data["colors"]["color1"]}
    except (OSError, ValueError, KeyError):
        pass
    return c


def rgba(h, a):
    h = h.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"


def ink(h):
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return "#101010" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.5 else "#ffffff"


def css():
    p = palette()
    a, b, f, k = p["accent"], p["bg"], p["fg"], ink(p["accent"])
    style = f"""
    * {{ font-family: "Inter", {NERD}, sans-serif; color: {f}; outline-style: none; text-shadow: none; }}
    window {{ background: transparent; }}
    .backdrop {{ background: rgba(0,0,0,.25); }}
    .panel {{ background: {rgba(b, .90)}; border: 1px solid {rgba(f, .14)}; border-radius: 22px; padding: 14px; }}
    entry {{ background: {rgba(f, .07)}; border: none; box-shadow: none; border-radius: 14px; padding: 10px 14px;
             caret-color: {a}; font-size: 17px; min-height: 26px; }}
    entry selection {{ background: {rgba(a, .45)}; }}
    entry image {{ color: {rgba(f, .55)}; }}
    list, viewport, scrolledwindow {{ background: transparent; border: none; }}
    scrolledwindow undershoot, scrolledwindow overshoot {{ background: none; }}
    row {{ background: transparent; border-radius: 12px; padding: 6px 10px; margin: 1px 2px; }}
    row:hover {{ background: {rgba(f, .06)}; }}
    row:selected {{ background: {a}; }}
    row:selected label {{ color: {k}; }}
    .section {{ font-size: 11px; color: {rgba(f, .5)}; margin: 10px 12px 3px; font-weight: 700; }}
    .glyph {{ font-family: {NERD}; font-size: 17px; min-width: 32px; min-height: 32px; border-radius: 9px;
              background: {rgba(f, .08)}; }}
    row:selected .glyph {{ background: rgba(0,0,0,.14); }}
    .emoji {{ font-size: 21px; min-width: 32px; }}
    .t {{ font-size: 14px; }}
    .sub {{ font-size: 11.5px; color: {rgba(f, .6)}; }}
    row:selected .sub {{ color: {rgba(k, .75)}; }}
    .hint {{ font-size: 11.5px; color: {rgba(f, .5)}; }}
    .cap {{ font-family: {NERD}; font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 6px;
            background: {rgba(f, .09)}; color: {rgba(f, .8)}; }}
    row:selected .cap {{ background: rgba(0,0,0,.15); }}
    .big {{ font-size: 20px; font-weight: 700; }}
    .keys {{ font-size: 11px; color: {rgba(f, .45)}; margin: 8px 6px 0; }}
    .empty {{ color: {rgba(f, .5)}; font-size: 13px; margin: 18px; }}
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(style.encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def lab(text="", *classes, xalign=0.0, ellipsize=False):
    w = Gtk.Label(label=text)
    w.set_xalign(xalign)
    if ellipsize:
        w.set_ellipsize(3)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


# ------------------------------------------------------------------------------ the things it finds
class Item:
    def __init__(self, kind, ident, title, sub="", icon=I_ACT, keys="", run=None, gicon=None, confirm=False):
        self.kind, self.ident, self.title, self.sub, self.icon = kind, ident, title, sub, icon
        self.keys, self.run, self.gicon, self.confirm = keys, run, gicon, confirm
        self.hay = ""
        self.score = 0
        self.section = kind

    def match(self, words, q):
        t = self.title.lower()
        if t == q:
            return 120
        if t.startswith(q):
            return 100
        tw = re.split(r"[\s\-_.›/]+", t)
        if all(any(x.startswith(w) for x in tw) for w in words):
            return 80
        if q in t:
            return 60
        if all(w in self.hay for w in words):
            return 35
        return 0


def read_usage():
    try:
        return json.loads(USAGE.read_text())
    except (OSError, ValueError):
        return {}


def note_use(item):
    use = read_usage()
    old = use.get(item.ident, [0, 0])
    use[item.ident] = [old[0] + 1, int(time.time())]
    if len(use) > 400:                       # forget the oldest
        use = dict(sorted(use.items(), key=lambda kv: -kv[1][1])[:300])
    try:
        USAGE.parent.mkdir(parents=True, exist_ok=True)
        USAGE.write_text(json.dumps(use))
    except OSError:
        pass


def shell(cmd):
    """Run a shell command through Hyprland, so it outlives the palette."""
    def go():
        if subprocess.run(["hyprctl", "dispatch", "exec", cmd], capture_output=True).returncode != 0:
            subprocess.Popen(["sh", "-c", cmd], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return go


def copy(text, what):
    def go():
        subprocess.run(["wl-copy", "--", text])
        subprocess.Popen(["notify-send", "-e", "-a", "Palette", "-u", "low", f"Copied {what}", text],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return go


def load_apps():
    items = []
    for app in Gio.AppInfo.get_all():
        try:
            if not app.should_show():
                continue
            ident = app.get_id() or app.get_name()
            name = app.get_display_name() or app.get_name()
            path = app.get_filename() if isinstance(app, Gio.DesktopAppInfo) else None
            # gio launch through Hyprland: the app is Hyprland's child, not this script's
            run = shell(f"gio launch {shlex.quote(path)}") if path else (lambda a=app: a.launch([], None))
            it = Item("app", f"app:{ident}", name, app.get_description() or "", gicon=app.get_icon(), run=run)
            kw = []
            if isinstance(app, Gio.DesktopAppInfo):
                kw = app.get_keywords() or []
                gen = app.get_generic_name()
                if gen:
                    kw.append(gen)
            it.hay = " ".join([name, ident, it.sub, *kw]).lower()
            items.append(it)
        except (TypeError, GLib.Error):
            continue
    return items


def load_settings():
    """Every Settings page and the titles of the settings on it, from settings.py."""
    sys.path.insert(0, S)
    try:
        import settings as st
    except Exception:                                     # noqa: BLE001 - a broken Settings must not break this
        return [], []
    finally:
        GLib.set_prgname("overlay-menu")                  # importing it renamed this program

    class Pages:                                          # define() only needs the page methods' names
        def __getattr__(self, name):
            f = (lambda: None)
            f.__name__ = name
            return f

    items = []
    try:
        cats = st.Settings.define(Pages())
        src = Path(st.__file__).read_text(encoding="utf-8")
    except Exception:                                     # noqa: BLE001
        return [], st
    bodies = {m.group(1): m.group(2) for m in re.finditer(
        r"^    def (\w+)\(self[^)]*\):\n(.*?)(?=^    def |^class |^def |\Z)", src, re.M | re.S)}

    def titles(name, seen):
        if name in seen or name not in bodies:
            return []
        seen.add(name)
        out = re.findall(r'(?:row|section)\(\s*f?"([^"{}]{3,})"', bodies[name])
        for c in re.findall(r"self\.(\w+)\(", bodies[name]):
            out += titles(c, seen)
        return out

    seen_titles = set()
    for cat in cats:
        for tab in cat["tabs"]:
            name, method, help_text = tab[0], tab[1].__name__, tab[2]
            kw = tab[3] if len(tab) > 3 else ""
            where = cat["name"] if name == cat["name"] else f"{cat['name']} › {name}"
            page = Item("setting", f"set:{method}", where, help_text, I_SET, run=settings_at(name))
            page.hay = " ".join([where, cat["sub"], cat["keywords"], kw, help_text]).lower()
            items.append(page)
            for t in titles(method, set()):
                key = (t.lower(), where)
                if key in seen_titles or t.lower() == name.lower() or t in NOT_SETTINGS                         or t.startswith(("Could not", "No ")):
                    continue
                seen_titles.add(key)
                it = Item("setting", f"set:{method}:{t}", t, f"Settings › {where}", I_SET, run=settings_at(t))
                it.hay = f"{t} {where} {kw}".lower()
                items.append(it)
    return items, st


NOT_SETTINGS = {"How to add one", "Preview", "Status", "Loading…"}


def settings_at(term):
    return shell(f"python3 {S}/settings.py --find {shlex.quote(term.lower())}")


def load_shortcuts(st):
    if not st:
        return []
    try:
        binds = st.parse_binds((HOME / ".config" / "hypr" / "hyprland.hl").read_text(encoding="utf-8", errors="replace"))
        overrides, names = st.read_overrides(), st.cheatsheet_descriptions()
    except Exception:                                     # noqa: BLE001
        return []
    items, seen = [], set()
    for b in binds:
        if st.bind_group(b) == "Workspaces" or b["key"].lower().startswith("xf86"):
            continue
        mods, key = overrides.get(st.combo_id(b["mods"], b["key"]), (b["mods"], b["key"]))
        combo = st.combo_label(mods, key)
        if combo in seen:
            continue
        seen.add(combo)
        text = st.describe(b, names)
        cmd = ["hyprctl", "dispatch", b["dispatcher"]] + ([b["args"]] if b.get("args") else [])
        it = Item("shortcut", f"key:{combo}", text, "", I_KEY, keys=combo,
                  run=(lambda c=cmd: subprocess.Popen(c, start_new_session=True, stdout=subprocess.DEVNULL,
                                                      stderr=subprocess.DEVNULL)))
        it.hay = f"{text} {combo} {b['args']}".lower()
        items.append(it)
    return items


def load_actions():
    items = []
    for title, kw, icon, cmd, ask in ACTIONS:
        it = Item("action", f"act:{title}", title, "", icon, run=shell(cmd), confirm=ask)
        it.hay = f"{title} {kw}".lower()
        items.append(it)
    return items


def recent_files():
    out = []
    try:
        xbel = (HOME / ".local" / "share" / "recently-used.xbel").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for m in re.finditer(r'<bookmark href="(file://[^"]+)"[^>]*modified="([^"]+)"', xbel):
        p = unquote(urlparse(m.group(1)).path)
        out.append((m.group(2), p))
    out.sort(reverse=True)
    return [p for _t, p in out if os.path.exists(p)][:200]


def file_item(path):
    p = Path(path)
    home = str(HOME)
    where = str(p.parent).replace(home, "~", 1) if str(p.parent).startswith(home) else str(p.parent)
    it = Item("file", f"file:{path}", p.name, where, I_DIR if p.is_dir() else I_FILE,
              run=shell(f"xdg-open {shlex.quote(str(p))}"))
    it.hay = f"{p.name} {where}".lower()
    return it


def emoji_table():
    out = []
    for lo, hi in ((0x1F300, 0x1F5FF), (0x1F600, 0x1F64F), (0x1F680, 0x1F6FF), (0x1F900, 0x1F9FF),
                   (0x1FA70, 0x1FAFF), (0x2600, 0x26FF), (0x2700, 0x27BF)):
        for cp in range(lo, hi + 1):
            try:
                out.append((chr(cp), unicodedata.name(chr(cp)).lower()))
            except ValueError:
                continue
    return out


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
       ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log10,
         "ln": math.log, "abs": abs, "round": round}
CONSTS = {"pi": math.pi, "e": math.e}


def calc(q):
    """The value of a sum like 2+3*4, 2^10, 15% of 80 is written 0.15*80; None when it isn't one."""
    s = q.strip().lstrip("=").strip()
    if not s or not re.search(r"\d", s) or not re.fullmatch(r"[\d\s+\-*/^().,%a-z]+", s):
        return None
    if not re.search(r"[+\-*/^%(]", s) and not q.strip().startswith("="):
        return None
    s = re.sub(r"(\d),(\d)", r"\1.\2", s).replace("^", "**")

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return n.value
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            left, right = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(right) > 1000:
                raise ValueError("too big")
            return OPS[type(n.op)](left, right)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -ev(n.operand) if isinstance(n.op, ast.USub) else ev(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and len(n.args) == 1:
            return FUNCS[n.func.id](ev(n.args[0]))
        if isinstance(n, ast.Name) and n.id in CONSTS:
            return CONSTS[n.id]
        raise ValueError("not a sum")
    try:
        v = ev(ast.parse(s, mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return None
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.10g}"
    return str(v)


# ------------------------------------------------------------------------------ the window
class Palette(Gtk.Window):
    def __init__(self):
        super().__init__()
        self.set_app_paintable(True)
        if self.get_screen().get_rgba_visual():
            self.set_visual(self.get_screen().get_rgba_visual())
        if GtkLayerShell:
            GtkLayerShell.init_for_window(self)
            GtkLayerShell.set_namespace(self, "overlay-menu")
            GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            GtkLayerShell.set_exclusive_zone(self, -1)
            for e in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
                GtkLayerShell.set_anchor(self, e, True)
        else:
            self.fullscreen()
        self.armed = None
        self.files = []                  # (query, items) found by the file search
        self.file_job = None
        self.emoji = None

        back = Gtk.EventBox()
        back.get_style_context().add_class("backdrop")
        back.connect("button-press-event", lambda *_: (Gtk.main_quit(), True)[1])
        holder = Gtk.EventBox()
        holder.connect("button-press-event", lambda *_: True)
        holder.set_halign(Gtk.Align.CENTER)
        holder.set_valign(Gtk.Align.START)
        holder.set_margin_top(150)
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.get_style_context().add_class("panel")
        panel.set_size_request(720, -1)
        self.entry = Gtk.SearchEntry()
        self.entry.set_placeholder_text("Search apps, settings, files, actions…   = sum   : emoji   > command")
        self.entry.connect("changed", lambda *_: self.update())
        panel.pack_start(self.entry, False, False, 0)
        self.listbox = Gtk.ListBox()
        self.listbox.set_header_func(self.header)
        self.listbox.connect("row-activated", lambda _l, r: self.activate(r.item))
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_max_content_height(520)
        self.scroll.set_propagate_natural_height(True)
        self.scroll.add(self.listbox)
        panel.pack_start(self.scroll, False, False, 0)
        self.empty = lab("Nothing found", "empty", xalign=0.5)
        self.empty.set_no_show_all(True)
        panel.pack_start(self.empty, False, False, 0)
        panel.pack_start(lab("↑ ↓ move   ·   Enter open   ·   Tab next section   ·   Esc close", "keys", xalign=0.5),
                         False, False, 0)
        holder.add(panel)
        back.add(holder)
        self.add(back)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)

        settings_items, st = load_settings()
        self.items = load_apps() + settings_items + load_actions() + load_shortcuts(st)
        self.recent = recent_files()
        self.update()

    # -------------------------------------------------------------- results
    def results(self, q):
        q = q.strip()
        ql = q.lower()
        out = []
        if q.startswith(">"):
            cmd = q[1:].strip()
            if cmd:
                out.append(Item("run", "run", cmd, "Run in the terminal", I_TERM,
                                run=shell(f"kitty --hold sh -c {shlex.quote(cmd)}")))
            return out
        if q.startswith(":"):
            return self.emoji_results(ql[1:].strip(), 60)
        value = calc(q)
        if value is not None:
            out.append(Item("calc", "calc", f"= {value}", "Enter copies the result", I_CALC,
                            run=copy(value, "the result")))
        use = read_usage()
        if not ql:
            known = {i.ident: i for i in self.items}
            for ident, _ in sorted(use.items(), key=lambda kv: -kv[1][1])[:LIMITS["recent"]]:
                if ident in known:
                    it = known[ident]
                    it.section = "recent"
                    out.append(it)
            for text, sub in (("firefox", "type an app's name"), ("dark", "a setting or an action"),
                              ("12*7", "a sum"), (":heart", "an emoji")):
                hint = Item("hint", "hint", text, sub, "\U000f0349", run=(lambda t=text: self.fill(t)))
                out.append(hint)
            return out
        words = ql.split()
        found = []
        now = time.time()
        for it in self.items:
            s = it.match(words, ql)
            if s:
                count, last = use.get(it.ident, [0, 0])
                s += min(count, 15) * 2 + (6 if now - last < 3 * 86400 else 0)
                it.score, it.section = s, it.kind
                found.append(it)
        if len(ql) >= 2:
            for path in self.recent:
                name = os.path.basename(path).lower()
                if all(w in name for w in words):
                    it = file_item(path)
                    it.score = 30
                    found.append(it)
        if self.files and self.files[0] == ql:
            have = {i.ident for i in found}
            found += [f for f in self.files[1] if f.ident not in have]
        if len(ql) >= 3:
            found += self.emoji_results(ql, 4, low=True)
        found.sort(key=lambda i: (-i.score, ORDER[i.kind], i.title.lower()))
        if found and found[0].score >= 60:
            top = found.pop(0)
            top.section = "top"
            out.append(top)
        counts = {}
        for it in sorted(found, key=lambda i: ORDER[i.kind]):
            it.section = it.kind
            if counts.get(it.kind, 0) < LIMITS[it.kind]:
                counts[it.kind] = counts.get(it.kind, 0) + 1
                out.append(it)
        return out

    def emoji_results(self, q, limit, low=False):
        if self.emoji is None:
            self.emoji = emoji_table()
        words = q.split()
        out = []
        for ch, name in self.emoji:
            if (not words and len(out) < limit) or (words and all(w in name for w in words)):
                it = Item("emoji", f"emoji:{ch}", name.capitalize(), "Enter copies it", ch, run=copy(ch, "the emoji"))
                it.score = 20 if low else (100 if name.startswith(q) else 50)
                out.append(it)
        out.sort(key=lambda i: -i.score)
        return out[:limit]

    def fill(self, text):
        self.entry.set_text(text)
        self.entry.set_position(-1)

    def update(self):
        self.armed = None
        q = self.entry.get_text()
        for r in self.listbox.get_children():
            self.listbox.remove(r)
        rows = self.results(q)
        for it in rows:
            self.listbox.add(self.make_row(it))
        self.listbox.show_all()
        self.empty.set_visible(not rows)
        self.scroll.set_visible(bool(rows))
        first = self.listbox.get_row_at_index(0)
        if first:
            self.listbox.select_row(first)
        self.scroll.get_vadjustment().set_value(0)
        ql = q.strip().lower()
        if len(ql) >= 3 and ql[0] not in ":>=" and not (self.files and self.files[0] == ql):
            if self.file_job:
                GLib.source_remove(self.file_job)
            self.file_job = GLib.timeout_add(250, self.search_files, ql)

    def make_row(self, it):
        row = Gtk.ListBoxRow()
        row.item = it
        box = Gtk.Box(spacing=12)
        if it.gicon is not None:
            img = Gtk.Image.new_from_gicon(it.gicon, Gtk.IconSize.DND)
            img.set_pixel_size(32)
            img.set_size_request(32, 32)
            box.pack_start(img, False, False, 0)
        elif it.kind == "emoji":
            box.pack_start(lab(it.icon, "emoji", xalign=0.5), False, False, 0)
        else:
            box.pack_start(lab(it.icon, "glyph", xalign=0.5), False, False, 0)
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        texts.set_valign(Gtk.Align.CENTER)
        title = lab(it.title, "big" if it.kind == "calc" else "t", ellipsize=True)
        texts.pack_start(title, False, False, 0)
        row.sub = lab(it.sub, "sub", ellipsize=True)
        if it.sub:
            texts.pack_start(row.sub, False, False, 0)
        box.pack_start(texts, True, True, 0)
        if it.keys:
            caps = Gtk.Box(spacing=3)
            caps.set_valign(Gtk.Align.CENTER)
            for k in it.keys.split(" + "):
                caps.pack_start(lab(k, "cap", xalign=0.5), False, False, 0)
            box.pack_end(caps, False, False, 0)
        else:
            hint = {"app": "App", "setting": "Settings", "action": "Action", "file": "Open",
                    "emoji": "Copy", "calc": "Copy", "run": "Run"}.get(it.kind, "")
            if hint:
                h = lab(hint, "hint")
                h.set_valign(Gtk.Align.CENTER)
                box.pack_end(h, False, False, 0)
        row.add(box)
        return row

    def header(self, row, before):
        sec = row.item.section
        if before is None or before.item.section != sec:
            title = next((t for k, t, _n in SECTIONS if k == sec), "")
            row.set_header(lab(title.upper(), "section"))
        else:
            row.set_header(None)

    def search_files(self, q):
        self.file_job = None

        def work():
            found = []
            try:
                tool = shutil.which("fdfind") or shutil.which("fd")
                if tool:
                    cmd = [tool, "--max-depth", "6", "--max-results", "40", "-i", "-F", q.split()[0], str(HOME)]
                else:
                    cmd = ["find", str(HOME), "-maxdepth", "5", "(", "-path", "*/.*", "-o", "-name", "node_modules",
                           ")", "-prune", "-o", "-iname", f"*{q.split()[0]}*", "-print"]
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=2.5)
                lines = p.stdout.splitlines()
            except (OSError, subprocess.TimeoutExpired) as e:
                lines = getattr(e, "stdout", None) or []
                if isinstance(lines, bytes):
                    lines = lines.decode(errors="replace").splitlines()
            words = q.split()
            for line in lines[:400]:
                path = line.rstrip("/")
                if path == str(HOME) or not all(w in os.path.basename(path).lower() for w in words):
                    continue
                found.append(path)
                if len(found) >= 40:
                    break
            GLib.idle_add(self.files_done, q, found)
        threading.Thread(target=work, daemon=True).start()
        return False

    def files_done(self, q, paths):
        if self.entry.get_text().strip().lower() != q:
            return False
        items = []
        for p in sorted(paths, key=lambda x: (x.count("/"), len(x))):
            it = file_item(p)
            it.score = 25 if q in os.path.basename(p).lower() else 15
            items.append(it)
        self.files = (q, items)
        sel = self.listbox.get_selected_row()
        sel_id = sel.item.ident if sel else None
        self.update()
        if sel_id:                       # keep the selection where it was
            for r in self.listbox.get_children():
                if r.item.ident == sel_id:
                    self.listbox.select_row(r)
                    break
        return False

    # -------------------------------------------------------------- doing it
    def activate(self, it):
        if it is None or it.run is None:
            return
        if it.kind == "hint":
            it.run()
            return
        if it.confirm and self.armed is not it:
            self.armed = it
            row = self.listbox.get_selected_row()
            if row is not None:
                row.sub.set_text(f"Press Enter again to {it.title.lower()}")
                row.sub.show()
                if row.sub.get_parent() is None:
                    row.get_child().get_children()[1].pack_start(row.sub, False, False, 0)
            return
        if it.kind not in ("calc", "run", "hint"):
            note_use(it)
        self.hide()
        release_pid()                    # what it opens may be another overlay menu
        run = it.run
        GLib.timeout_add(120, lambda: (run(), Gtk.main_quit(), False)[2])

    def move(self, step):
        rows = [r for r in self.listbox.get_children() if r.get_visible()]
        if not rows:
            return
        cur = self.listbox.get_selected_row()
        i = rows.index(cur) if cur in rows else -1
        i = max(0, min(len(rows) - 1, i + step))
        self.listbox.select_row(rows[i])
        a = rows[i].get_allocation()
        adj = self.scroll.get_vadjustment()
        top = a.y - (30 if rows[i].get_header() else 0)
        if top < adj.get_value():
            adj.set_value(max(0, top))
        elif a.y + a.height > adj.get_value() + adj.get_page_size():
            adj.set_value(a.y + a.height - adj.get_page_size())

    def next_section(self, step):
        rows = self.listbox.get_children()
        cur = self.listbox.get_selected_row()
        if not rows or cur is None:
            return
        i = rows.index(cur)
        sec = cur.item.section
        j = i
        while 0 <= j + step < len(rows):
            j += step
            if rows[j].item.section != sec:
                if step < 0:                     # the start of that section
                    while j > 0 and rows[j - 1].item.section == rows[j].item.section:
                        j -= 1
                break
        else:
            j = 0 if step > 0 else len(rows) - 1
        self.move(j - i)

    def on_key(self, _w, e):
        k = e.keyval
        if k == Gdk.KEY_Escape:
            if self.entry.get_text():
                self.entry.set_text("")
            else:
                Gtk.main_quit()
        elif k in (Gdk.KEY_Down, Gdk.KEY_Up, Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.move({Gdk.KEY_Down: 1, Gdk.KEY_Up: -1, Gdk.KEY_Page_Down: 6, Gdk.KEY_Page_Up: -6}[k])
        elif k in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            self.next_section(-1 if k == Gdk.KEY_ISO_Left_Tab else 1)
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            row = self.listbox.get_selected_row()
            self.activate(row.item if row else None)
        else:
            return False
        return True


def release_pid():
    try:
        if PID_FILE.read_text().strip() == str(os.getpid()):
            PID_FILE.unlink()
    except OSError:
        pass


def main():
    if "--test" in sys.argv:             # quick check without a window: palette.py --test "2+2"
        q = sys.argv[sys.argv.index("--test") + 1] if len(sys.argv) > sys.argv.index("--test") + 1 else ""
        print("calc:", calc(q))
        return 0
    # the same shortcut again closes it (one overlay menu at a time)
    if PID_FILE.exists():
        try:
            os.kill(int(PID_FILE.read_text().strip()), signal.SIGTERM)
            PID_FILE.unlink(missing_ok=True)
            return 0
        except (OSError, ValueError):
            PID_FILE.unlink(missing_ok=True)
    PID_FILE.write_text(str(os.getpid()))
    try:
        GLib.set_prgname("overlay-menu")
        css()
        win = Palette()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
        win.show_all()
        win.entry.grab_focus()
        if "--query" in sys.argv[:-1]:        # palette.py --query ":"  opens on the emoji, for example
            win.fill(sys.argv[sys.argv.index("--query") + 1])
        Gtk.main()
    finally:
        release_pid()
    return 0


if __name__ == "__main__":
    sys.exit(main())
