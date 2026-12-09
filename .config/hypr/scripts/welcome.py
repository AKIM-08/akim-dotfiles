#!/usr/bin/env python3
"""welcome.py - the welcome tour: six short steps on top of the desktop.

    welcome.py           show the tour (Settings -> About -> Show the tour again)
    welcome.py --first   show it only if it was never finished or skipped (login, exec-once)

1 Hello  2 Wallpaper  3 Light or dark  4 Bar  5 Five shortcuts (each turns green when you press it)
6 Done. Every choice applies at once, so what is behind the card is already your choice.
Enter / → next, ← back, Esc closes. Closing it any way counts as seen (~/.config/hypr/tour-done).
"""

import json
import os
import pwd
import re
import subprocess
import sys
import threading
from pathlib import Path

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk   # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell           # noqa: E402
except (ImportError, ValueError):
    GtkLayerShell = None

HOME = Path.home()
SCRIPTS = Path(__file__).resolve().parent
WAYBAR = HOME / ".config" / "waybar" / "scripts"
DONE = HOME / ".config" / "hypr" / "tour-done"
NERD = '"JetBrainsMono Nerd Font"'
STEPS = 6
BARS = [("default", "Default"), ("island", "Island"), ("capsule", "Capsule"), ("dock", "Dock")]
# key caps, what it does, what shows up when it is pressed (in a process's command line)
KEYS = [(("Super", "Space"), "Search anything", [b"palette.py"]),
        (("Super", "Q"), "Open an app", [b"rofi"]),
        (("Super", "N"), "Quick panel", [b"quickpanel.py"]),
        (("Print",), "Screenshot or record", [b"capture.py\0bar", b"screenshot.sh"]),
        (("Super", "G"), "Every shortcut", [b"overlay_menu.py\0shortcuts"])]


def run(cmd, timeout=4):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def spawn(cmd):
    try:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def first_name():
    """The first name on the account (its full name), else the login name."""
    try:
        p = pwd.getpwuid(os.getuid())
        full = p.pw_gecos.split(",")[0].strip()
        return full.split()[0] if full else p.pw_name.capitalize()
    except (KeyError, IndexError):
        return os.environ.get("USER", "").capitalize()


def wallpaper_dir():
    pics = run(["xdg-user-dir", "PICTURES"])
    base = Path(pics) if pics and pics != str(HOME) else HOME / "Pictures"
    return base / "wallpapers"


def wallpapers(n=8):
    d = wallpaper_dir()
    try:
        files = [p for p in d.iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")
                 and p.name != "current.jpg" and p.is_file()]
    except OSError:
        return []
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files[:n]


# ------------------------------------------------------------------------------ look
def colors():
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


def style_text():
    p = colors()
    a, b, f, k = p["accent"], p["bg"], p["fg"], ink(p["accent"])
    return f"""
    * {{ font-family: "Inter", {NERD}, sans-serif; color: {f}; outline-style: none; text-shadow: none; }}
    window {{ background: transparent; }}
    .backdrop {{ background: rgba(0,0,0,.30); }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; }}
    .card {{ background: {rgba(b, .90)}; border: 1px solid {rgba(f, .14)}; border-radius: 26px; padding: 30px 32px 24px; }}
    .h {{ font-size: 30px; font-weight: 800; }}
    .p {{ font-size: 14px; color: {rgba(f, .78)}; }}
    .dot {{ min-width: 8px; min-height: 8px; border-radius: 99px; background: {rgba(f, .22)}; }}
    .dot.on {{ min-width: 24px; background: {a}; }}
    .go {{ background: {a}; border-radius: 13px; padding: 9px 22px; }}
    .go label {{ color: {k}; font-weight: 700; font-size: 14px; }}
    .ghost {{ border-radius: 13px; padding: 9px 16px; }}
    .ghost:hover {{ background: {rgba(f, .08)}; }}
    .ghost label {{ color: {rgba(f, .65)}; font-size: 13.5px; }}
    .tile {{ border-radius: 14px; padding: 4px; background: {rgba(f, .05)}; }}
    .tile:hover {{ background: {rgba(f, .12)}; }}
    .tile.on {{ background: {a}; }}
    .tile.on label {{ color: {k}; font-weight: 700; }}
    .tname {{ font-size: 12.5px; margin: 4px 0 2px; }}
    .thumb {{ border-radius: 10px; }}
    .more {{ border-radius: 12px; padding: 7px 14px; background: {rgba(f, .08)}; font-size: 13px; }}
    .more:hover {{ background: {rgba(f, .15)}; }}
    .opt {{ font-size: 13.5px; }}
    switch {{ background: {rgba(f, .18)}; border: none; border-radius: 99px; min-height: 24px; }}
    switch:checked {{ background: {a}; }}
    switch slider {{ background: #ffffff; border: none; border-radius: 99px; min-width: 20px; min-height: 20px; margin: 2px; box-shadow: none; }}
    .key {{ border-radius: 12px; padding: 9px 14px; background: {rgba(f, .05)}; }}
    .key.live {{ box-shadow: inset 0 0 0 2px {a}; }}
    .key.done {{ background: rgba(80,200,110,.14); }}
    .cap {{ font-family: {NERD}; font-size: 12px; font-weight: 700; padding: 3px 9px; border-radius: 7px;
            background: {rgba(f, .12)}; border: 1px solid {rgba(f, .2)}; border-bottom-width: 3px; }}
    .kname {{ font-size: 14px; }}
    .try {{ font-size: 12.5px; color: {rgba(f, .5)}; }}
    .ok {{ font-size: 12.5px; color: #6fd48a; font-weight: 700; }}
    .tip {{ border-radius: 14px; padding: 14px; background: {rgba(f, .06)}; }}
    .tipt {{ font-size: 14px; font-weight: 700; }}
    .tips {{ font-size: 12.5px; color: {rgba(f, .7)}; }}
    """


def lab(text, *classes, xalign=0.0, wrap=False):
    w = Gtk.Label(label=text)
    w.set_xalign(xalign)
    if wrap:
        w.set_line_wrap(True)
        w.set_max_width_chars(60)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def cls(w, *names, on=True):
    ctx = w.get_style_context()
    for n in names:
        (ctx.add_class if on else ctx.remove_class)(n)
    return w


def clickable(child, on_click, *classes):
    b = Gtk.Button()
    b.set_can_focus(False)
    b.add(child)
    cls(b, *classes)
    b.connect("clicked", lambda *_: on_click())
    return b


# ------------------------------------------------------------------------------ the tour
class Tour(Gtk.Window):
    def __init__(self):
        super().__init__(title="Welcome")
        self.set_app_paintable(True)
        if self.get_screen().get_rgba_visual():
            self.set_visual(self.get_screen().get_rgba_visual())
        if GtkLayerShell:
            GtkLayerShell.init_for_window(self)
            GtkLayerShell.set_namespace(self, "welcome-tour")
            # TOP: what the shortcuts open (launcher, menus) shows above the tour
            GtkLayerShell.set_layer(self, GtkLayerShell.Layer.TOP)
            GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
            GtkLayerShell.set_exclusive_zone(self, 0)          # leave the bar uncovered (step 4)
            for e in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
                GtkLayerShell.set_anchor(self, e, True)
        else:
            self.set_default_size(1000, 700)
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.recolor()
        self.colors_mtime = self.wal_mtime()
        GLib.timeout_add(700, self.watch_colors)       # a new wallpaper recolors the card too

        self.step = 0
        self.pressed = set()
        self.key_rows = []
        self.before = None
        back = Gtk.EventBox()
        cls(back, "backdrop")
        holder = Gtk.Box()
        holder.set_halign(Gtk.Align.CENTER)
        holder.set_valign(Gtk.Align.CENTER)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        cls(self.card, "card")
        self.card.set_size_request(640, -1)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.card.pack_start(self.body, True, True, 0)
        foot = Gtk.Box(spacing=8)
        foot.set_margin_top(18)
        self.dots = []
        for _ in range(STEPS):
            d = cls(Gtk.Box(), "dot")
            d.set_valign(Gtk.Align.CENTER)
            self.dots.append(d)
            foot.pack_start(d, False, False, 0)
        self.next_btn = clickable(lab("Start", xalign=0.5), self.next, "go")
        foot.pack_end(self.next_btn, False, False, 0)
        self.back_btn = clickable(lab("Back", xalign=0.5), self.back, "ghost")
        foot.pack_end(self.back_btn, False, False, 0)
        self.skip_btn = clickable(lab("Skip", xalign=0.5), self.finish, "ghost")
        foot.pack_end(self.skip_btn, False, False, 0)
        self.card.pack_start(foot, False, False, 0)
        holder.pack_start(self.card, False, False, 0)
        back.add(holder)
        self.add(back)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)
        GLib.timeout_add(300, self.watch_keys)
        self.show_step()

    # -------------------------------------------------------------- colours
    def wal_mtime(self):
        try:
            return (HOME / ".cache" / "wal" / "colors.json").stat().st_mtime
        except OSError:
            return 0

    def recolor(self):
        self.css.load_from_data(style_text().encode())

    def watch_colors(self):
        m = self.wal_mtime()
        if m != self.colors_mtime:
            self.colors_mtime = m
            self.recolor()
        return True

    # -------------------------------------------------------------- steps
    def show_step(self):
        for c in self.body.get_children():
            self.body.remove(c)
        build = [self.hello, self.wallpaper, self.theme, self.bar, self.keys, self.done][self.step]
        build()
        for i, d in enumerate(self.dots):
            cls(d, "on", on=i == self.step)
        self.next_btn.get_child().set_text({0: "Start", STEPS - 1: "Finish"}.get(self.step, "Next"))
        self.back_btn.set_visible(0 < self.step)
        self.skip_btn.set_visible(self.step < STEPS - 1)
        self.body.show_all()

    def head(self, title, text):
        self.body.pack_start(lab(title, "h"), False, False, 0)
        self.body.pack_start(lab(text, "p", wrap=True), False, False, 4)

    def hello(self):
        name = first_name()
        self.head(f"Welcome, {name}" if name else "Welcome",
                  "Your desktop takes its colours from your wallpaper. Four quick choices and five "
                  "shortcuts, then you're set. About a minute.")

    def wallpaper(self):
        self.head("Pick a wallpaper", "Everything follows it: bar, terminal, menus, lock screen. "
                                      "Super + W changes it later.")
        files = wallpapers()
        if not files:
            self.body.pack_start(lab(f"No pictures in {wallpaper_dir()} yet: put some there, then "
                                     "Super + W picks one.", "p", wrap=True), False, False, 8)
            return
        grid = Gtk.FlowBox()
        grid.set_selection_mode(Gtk.SelectionMode.NONE)
        grid.set_max_children_per_line(4)
        grid.set_min_children_per_line(4)
        grid.set_column_spacing(8)
        grid.set_row_spacing(8)
        grid.set_homogeneous(True)
        self.wall_tiles = []
        for f in files:
            img = Gtk.Image()
            img.set_size_request(136, 84)
            tile = clickable(img, lambda f=f: self.set_wall(f), "tile")
            tile.path = f
            self.wall_tiles.append(tile)
            grid.add(tile)
        self.body.pack_start(grid, False, False, 8)
        threading.Thread(target=self.load_thumbs, args=(list(self.wall_tiles),), daemon=True).start()
        more = Gtk.Box()
        more.pack_end(clickable(lab("More wallpapers", xalign=0.5), lambda: spawn([str(SCRIPTS / "rofi-wallpaper.sh")]),
                                "more"), False, False, 0)
        self.body.pack_start(more, False, False, 0)

    def load_thumbs(self, tiles):
        for t in tiles:
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(t.path), 272, 168, False)
                pix = pix.scale_simple(136, 84, GdkPixbuf.InterpType.BILINEAR)
            except GLib.Error:
                continue
            GLib.idle_add(lambda t=t, p=pix: (t.get_child().set_from_pixbuf(p), False)[1])

    def set_wall(self, f):
        for t in self.wall_tiles:
            cls(t, "on", on=t.path == f)
        spawn([str(SCRIPTS / "set-wallpaper.sh"), str(f)])

    def theme(self):
        self.head("Light or dark", "Auto follows the wallpaper: bright pictures give a light desktop. "
                                   "Super + Shift + L switches any time.")
        st = run(["bash", str(SCRIPTS / "theme-mode.sh"), "status"]).split()
        choice = st[0] if st else "auto"
        sched = len(st) > 2 and st[2] == "on"
        seg = Gtk.Box(spacing=8, homogeneous=True)
        tiles = {}

        def pick(v):
            for k, t in tiles.items():
                cls(t, "on", on=k == v)
            spawn(["bash", str(SCRIPTS / "theme-mode.sh"), v])
        for v, name, swatch in (("auto", "Auto", None), ("light", "Light", "#f4efe9"), ("dark", "Dark", "#221816")):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            pic = Gtk.DrawingArea()
            pic.set_size_request(-1, 64)
            pic.connect("draw", self.draw_swatch, swatch)
            box.pack_start(pic, False, False, 0)
            box.pack_start(lab(name, "tname", xalign=0.5), False, False, 0)
            t = clickable(box, lambda v=v: pick(v), "tile")
            cls(t, "on", on=v == choice)
            tiles[v] = t
            seg.pack_start(t, True, True, 0)
        self.body.pack_start(seg, False, False, 8)
        times = run(["python3", str(SCRIPTS / "suntimes.py"), "times"]).split()
        when = f" ({times[1]} today)" if len(times) == 2 else ""
        line = Gtk.Box(spacing=12)
        sw = Gtk.Switch()
        sw.set_active(sched)
        sw.set_valign(Gtk.Align.CENTER)
        sw.connect("notify::active", lambda w, _p: spawn(["bash", str(SCRIPTS / "theme-mode.sh"), "schedule",
                                                          "on" if w.get_active() else "off"]))
        line.pack_start(sw, False, False, 0)
        line.pack_start(lab(f"Dark from sunset{when} to sunrise", "opt"), False, False, 0)
        self.body.pack_start(line, False, False, 4)

    @staticmethod
    def draw_swatch(w, cr, swatch):
        a = w.get_allocation()
        r = 9

        def rounded(x, y, wd, h):
            cr.new_sub_path()
            cr.arc(x + wd - r, y + r, r, -1.5708, 0)
            cr.arc(x + wd - r, y + h - r, r, 0, 1.5708)
            cr.arc(x + r, y + h - r, r, 1.5708, 3.1416)
            cr.arc(x + r, y + r, r, 3.1416, 4.7124)
            cr.close_path()
        rounded(0, 0, a.width, a.height)
        cr.clip()
        if swatch is None:                      # auto: half light, half dark
            cr.set_source_rgb(0.96, 0.94, 0.91)
            cr.rectangle(0, 0, a.width / 2, a.height)
            cr.fill()
            cr.set_source_rgb(0.13, 0.09, 0.09)
            cr.rectangle(a.width / 2, 0, a.width / 2, a.height)
            cr.fill()
        else:
            c = Gdk.RGBA()
            c.parse(swatch)
            cr.set_source_rgb(c.red, c.green, c.blue)
            cr.paint()
        return False

    def bar(self):
        self.head("Choose your bar", "It changes as you click. Super + Shift + T shows all eight styles later.")
        cur = (run(["python3", str(WAYBAR / "layout.py"), "--get"]).split() or ["capsule"])[0]
        row = Gtk.Box(spacing=8, homogeneous=True)
        tiles = {}

        def pick(v):
            for k, t in tiles.items():
                cls(t, "on", on=k == v)
            spawn([str(WAYBAR / "select.sh"), v])
        for v, name in BARS:
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            pic = Gtk.DrawingArea()
            pic.set_size_request(-1, 60)
            pic.connect("draw", self.draw_bar, v)
            box.pack_start(pic, False, False, 0)
            box.pack_start(lab(name, "tname", xalign=0.5), False, False, 0)
            t = clickable(box, lambda v=v: pick(v), "tile")
            cls(t, "on", on=v == cur)
            tiles[v] = t
            row.pack_start(t, True, True, 0)
        self.body.pack_start(row, False, False, 8)

    def draw_bar(self, w, cr, kind):
        a = w.get_allocation()
        W, H = a.width, a.height
        p = colors()
        bg, fg = Gdk.RGBA(), Gdk.RGBA()
        bg.parse(p["accent"])
        fg.parse(p["bg"])
        cr.set_source_rgba(bg.red, bg.green, bg.blue, 0.35)
        cr.rectangle(0, 0, W, H)
        cr.fill()
        cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.95)

        def pill(x, y, wd, h):
            r = h / 2
            cr.new_sub_path()
            cr.arc(x + wd - r, y + r, r, -1.5708, 1.5708)
            cr.arc(x + r, y + r, r, 1.5708, 4.7124)
            cr.close_path()
            cr.fill()
        if kind == "default":
            cr.rectangle(0, 0, W, 11)
            cr.fill()
        elif kind == "island":
            pill(W * 0.3, 5, W * 0.4, 11)
        elif kind == "capsule":
            pill(5, 5, W * 0.22, 10)
            pill(W * 0.36, 5, W * 0.28, 10)
            pill(W * 0.78 - 5, 5, W * 0.22, 10)
        else:                                   # dock
            pill(W * 0.28, H - 16, W * 0.44, 11)
        return False

    def keys(self):
        self.head("Five keys worth knowing", "Press them now: each one turns green. Esc closes what opens.")
        self.key_rows = []
        for i, (caps, what, _marks) in enumerate(KEYS):
            r = cls(Gtk.Box(spacing=10), "key")
            capbox = Gtk.Box(spacing=4)
            capbox.set_size_request(150, -1)
            for c in caps:
                capbox.pack_start(lab(c, "cap", xalign=0.5), False, False, 0)
            r.pack_start(capbox, False, False, 0)
            r.pack_start(lab(what, "kname"), True, True, 0)
            r.state = lab("", "try")
            r.pack_end(r.state, False, False, 0)
            self.key_rows.append(r)
            self.body.pack_start(r, False, False, 2)
        self.mark_keys()

    def mark_keys(self):
        live = next((i for i in range(len(KEYS)) if i not in self.pressed), None)
        for i, r in enumerate(self.key_rows):
            done = i in self.pressed
            r.state.set_text("done" if done else "try it")
            cls(r.state, "ok", on=done)
            cls(r.state, "try", on=not done)
            cls(r, "done", on=done)
            cls(r, "live", on=i == live)

    @staticmethod
    def matching():
        """{shortcut index: pids of what it opens} from /proc."""
        found = {}
        try:
            pids = [d for d in os.listdir("/proc") if d.isdigit()]
        except OSError:
            return found
        for pid in pids:
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as fh:
                    c = fh.read()
            except OSError:
                continue
            if b"welcome.py" in c or b"keybinds.rasi" in c:
                continue
            for i, (_caps, _what, marks) in enumerate(KEYS):
                if any(m in c for m in marks):
                    found.setdefault(i, set()).add(pid)
        return found

    def watch_keys(self):
        """While on the shortcuts step: did one of the five open its window since the step began?"""
        if self.step != 4:
            self.before = None
            return True
        now = self.matching()
        if self.before is None:             # what was already running doesn't count
            self.before = now
            return True
        changed = False
        for i, pids in now.items():
            if i not in self.pressed and pids - self.before.get(i, set()):
                self.pressed.add(i)
                changed = True
        if changed and self.key_rows:
            self.mark_keys()
        return True

    def done(self):
        self.head("You're set", "Change anything later in Settings (Super + H).")
        grid = Gtk.Box(spacing=8, homogeneous=True)
        for title, text in (("Search", "Super + Space finds apps, settings, files and actions"),
                            ("Updates", "Settings → About shows what's new and updates in one click"),
                            ("This tour", "Settings → About → Show the tour again")):
            t = cls(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4), "tip")
            t.pack_start(lab(title, "tipt"), False, False, 0)
            t.pack_start(lab(text, "tips", wrap=True), False, False, 0)
            grid.pack_start(t, True, True, 0)
        self.body.pack_start(grid, False, False, 8)

    # -------------------------------------------------------------- moving
    def next(self):
        if self.step >= STEPS - 1:
            self.finish()
            return
        self.step += 1
        self.show_step()

    def back(self):
        if self.step > 0:
            self.step -= 1
            self.show_step()

    def finish(self):
        try:
            DONE.parent.mkdir(parents=True, exist_ok=True)
            DONE.write_text("seen\n")
        except OSError:
            pass
        Gtk.main_quit()

    def on_key(self, _w, e):
        k = e.keyval
        if k == Gdk.KEY_Escape:
            self.finish()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Right):
            self.next()
        elif k == Gdk.KEY_Left:
            self.back()
        else:
            return False
        return True


def main():
    if "--first" in sys.argv and DONE.exists():
        return 0
    # one tour at a time
    lock = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "welcome-tour.pid"
    try:
        pid = int(lock.read_text().strip())
        if b"welcome.py" in Path(f"/proc/{pid}/cmdline").read_bytes():
            return 0
    except (OSError, ValueError):
        pass
    lock.write_text(str(os.getpid()))
    try:
        GLib.set_prgname("welcome-tour")
        win = Tour()
        win.show_all()
        win.show_step()
        Gtk.main()
    finally:
        try:
            lock.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
