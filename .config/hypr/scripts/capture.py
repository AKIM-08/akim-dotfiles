#!/usr/bin/env python3
"""capture.py - the screenshot / recording interface (screenshot.sh does the capturing).

    capture.py bar                 Print, Super + P   the capture bar at the bottom of the screen:
                                   area, window, screen, draw, copy text, colour | record area,
                                   record screen | delay, sound | Capture
    capture.py countdown N [TEXT]  a ring counting down N seconds; exits 1 when Esc cancels
    capture.py preview FILE [LABEL]  the card after a shot: Edit, Pin, Folder, Text, Delete, × closes
    capture.py pin FILE            the shot in a small floating window above everything

Colours follow the wallpaper (pywal). The bar remembers the last mode, delay and sound in
~/.cache/akim-dotfiles/capture.json. Nothing of this is ever in a shot or a recording: the bar
and the countdown are gone before the capture starts, the preview card is closed before the next
one, and the recording pill sits outside the recorded area (record-border.py).
"""

import json
import os
import shlex
import signal
import subprocess
import sys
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
SHOT = SCRIPTS / "screenshot.sh"
STATE = HOME / ".cache" / "akim-dotfiles" / "capture.json"
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
NERD = '"JetBrainsMono Nerd Font"'

MODES = [  # key, nerd icon, name, screenshot.sh mode
    ("region", "\U000f0100", "Area", "region"),
    ("pick", "\U000f05b0", "Window", "window-select"),
    ("screen", "\U000f0379", "Screen", "full"),
    ("draw", "\U000f03eb", "Draw", "swappy"),
    ("text", "\U000f0284", "Copy text", "text"),
    ("color", "\U000f0236", "Colour", "color"),
    ("rec-area", "\U000f0a1a", "Record area", "record-area"),
    ("rec-screen", "\U000f044a", "Record screen", "record-screen"),
]
RECORD = {"rec-area", "rec-screen"}
DELAYS = [0, 3, 5, 10]
SOUNDS = [("sys", "\U000f057e", "System sound"), ("both", "\U000f036c", "Sound + mic"), ("none", "\U000f075f", "No sound")]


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
    * {{ font-family: "Inter", {NERD}, sans-serif; color: {f}; outline-style: none; text-shadow: none;
         -gtk-icon-shadow: none; }}
    window {{ background: transparent; }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; }}
    .glass {{ background: {rgba(b, .86)}; border: 1px solid {rgba(f, .14)}; }}
    .bar {{ border-radius: 22px; padding: 7px; }}
    .mode {{ border-radius: 15px; padding: 7px 10px 6px; min-width: 64px; }}
    .mode:hover {{ background: {rgba(f, .08)}; }}
    .mode .ic {{ font-family: {NERD}; font-size: 22px; }}
    .mode .nm {{ font-size: 11.5px; }}
    .mode.on {{ background: {a}; }}
    .mode.on label {{ color: {k}; }}
    .mode.rec .ic {{ color: #e5484d; }}
    .mode.rec.on {{ background: #e5484d; }}
    .mode.rec.on label {{ color: #ffffff; }}
    .sep {{ background: {rgba(f, .16)}; min-width: 1px; margin: 8px 5px; }}
    .opt {{ border-radius: 99px; padding: 6px 12px; background: {rgba(f, .08)}; font-size: 12.5px; }}
    .opt:hover {{ background: {rgba(f, .15)}; }}
    .opt.off {{ opacity: .4; }}
    .opt .ic {{ font-family: {NERD}; font-size: 14px; }}
    .go {{ border-radius: 15px; padding: 10px 18px; background: {a}; font-weight: 700; font-size: 13.5px; margin-left: 4px; }}
    .go label {{ color: {k}; }}
    .go.rec {{ background: #e5484d; }}
    .go.rec label {{ color: #ffffff; }}
    .keys {{ background: rgba(0,0,0,.45); border-radius: 99px; padding: 3px 12px; font-size: 11.5px; color: #f0f0f0; }}
    .ring {{ font-size: 64px; font-weight: 700; }}
    .sub {{ font-size: 13px; color: #f4f4f4; background: rgba(0,0,0,.45); border-radius: 99px; padding: 4px 14px; }}
    .card {{ border-radius: 20px; padding: 8px; }}
    .thumb {{ border-radius: 12px; }}
    .meta {{ font-size: 12px; }}
    .meta.dim {{ color: {rgba(f, .6)}; }}
    .act {{ border-radius: 12px; padding: 6px 0 5px; background: {rgba(f, .08)}; min-width: 56px; }}
    .act:hover {{ background: {rgba(f, .16)}; }}
    .act .ic {{ font-family: {NERD}; font-size: 16px; }}
    .act .nm {{ font-size: 11px; }}
    .act.main {{ background: {a}; }}
    .act.main label {{ color: {k}; }}
    .act.danger:hover {{ background: rgba(229,72,77,.35); }}
    .x {{ border-radius: 99px; min-width: 30px; min-height: 30px; padding: 0; background: rgba(0,0,0,.62);
           border: 1px solid rgba(255,255,255,.25); }}
    .x:hover {{ background: rgba(229,72,77,.9); }}
    .x label {{ font-family: {NERD}; font-size: 16px; color: #ffffff; }}
    progressbar trough {{ min-height: 3px; border-radius: 99px; background: {rgba(f, .12)}; border: none; }}
    progressbar progress {{ min-height: 3px; border-radius: 99px; background: {a}; border: none; }}
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(style.encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def lab(text="", *classes, xalign=0.5):
    w = Gtk.Label(label=text)
    w.set_xalign(xalign)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def cls(w, *names, on=True):
    ctx = w.get_style_context()
    for n in names:
        (ctx.add_class if on else ctx.remove_class)(n)


def layer(win, namespace, keyboard, anchors, margins=None):
    """Make win a layer-shell overlay (or a plain fullscreen-ish window without layer-shell)."""
    win.set_app_paintable(True)
    screen = win.get_screen()
    if screen.get_rgba_visual():
        win.set_visual(screen.get_rgba_visual())
    if not GtkLayerShell:
        return False
    GtkLayerShell.init_for_window(win)
    GtkLayerShell.set_namespace(win, namespace)
    GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
    GtkLayerShell.set_keyboard_mode(win, keyboard)
    GtkLayerShell.set_exclusive_zone(win, -1)
    edges = {"t": GtkLayerShell.Edge.TOP, "b": GtkLayerShell.Edge.BOTTOM,
             "l": GtkLayerShell.Edge.LEFT, "r": GtkLayerShell.Edge.RIGHT}
    for e in anchors:
        GtkLayerShell.set_anchor(win, edges[e], True)
    for e, m in (margins or {}).items():
        GtkLayerShell.set_margin(win, edges[e], m)
    return True


def run_later(cmd, delay=0.25, env=None):
    """Start a command once our surface is gone, so it never shows in the capture."""
    subprocess.Popen(["sh", "-c", f"sleep {delay}; exec {cmd}"], start_new_session=True, env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def single(name):
    """One window of this kind at a time: a running one is closed (returns True if there was one)."""
    pid_file = RUN / f"capture-{name}.pid"
    try:
        pid = int(pid_file.read_text().strip())
        # a pid left from a crash may belong to another program by now: only ours is closed
        if b"capture.py" not in Path(f"/proc/{pid}/cmdline").read_bytes():
            raise ValueError
        os.kill(pid, signal.SIGTERM)
        pid_file.unlink(missing_ok=True)
        return True
    except (OSError, ValueError):
        pass
    pid_file.write_text(str(os.getpid()))
    return False


def close_preview():
    try:
        os.kill(int((RUN / "capture-preview.pid").read_text().strip()), signal.SIGTERM)
    except (OSError, ValueError):
        pass


def load_state():
    s = {"mode": "region", "delay": 0, "sound": "sys"}
    try:
        s.update(json.loads(STATE.read_text()))
    except (OSError, ValueError):
        pass
    return s


def save_state(s):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(s))
    except OSError:
        pass


# ------------------------------------------------------------------------------ the bar
class Bar(Gtk.Window):
    def __init__(self):
        super().__init__()
        self.state = load_state()
        keys = [m[0] for m in MODES]
        self.sel = keys.index(self.state["mode"]) if self.state["mode"] in keys else 0
        layer(self, "capture-bar", GtkLayerShell.KeyboardMode.EXCLUSIVE if GtkLayerShell else None, "tblr")
        if not GtkLayerShell:
            self.fullscreen()
        back = Gtk.EventBox()                         # a click outside the bar closes it
        back.connect("button-press-event", lambda *_: (Gtk.main_quit(), True)[1])
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        col.set_halign(Gtk.Align.CENTER)
        col.set_valign(Gtk.Align.END)
        col.set_margin_bottom(28)
        inner = Gtk.EventBox()
        inner.connect("button-press-event", lambda *_: True)
        bar = Gtk.Box(spacing=3)
        cls(bar, "glass", "bar")
        self.mode_btns = []
        for i, (key, icon, name, _m) in enumerate(MODES):
            if i == 6:
                sep = Gtk.Box()
                cls(sep, "sep")
                bar.pack_start(sep, False, False, 0)
            b = Gtk.Button()
            b.set_can_focus(False)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            v.pack_start(lab(icon, "ic"), False, False, 0)
            v.pack_start(lab(name, "nm"), False, False, 0)
            b.add(v)
            cls(b, "mode")
            cls(b, "rec", on=key in RECORD)
            b.set_tooltip_text(f"{i + 1}")
            b.connect("clicked", lambda _b, i=i: self.pick(i))
            bar.pack_start(b, False, False, 0)
            self.mode_btns.append(b)
        sep = Gtk.Box()
        cls(sep, "sep")
        bar.pack_start(sep, False, False, 0)
        self.delay_btn = self.option(bar, self.cycle_delay)
        self.sound_btn = self.option(bar, self.cycle_sound)
        self.go = Gtk.Button()
        self.go.set_can_focus(False)
        self.go_lab = lab("Capture")
        self.go.add(self.go_lab)
        cls(self.go, "go")
        self.go.connect("clicked", lambda *_: self.capture())
        bar.pack_start(self.go, False, False, 0)
        inner.add(bar)
        col.pack_start(inner, False, False, 0)
        col.pack_start(lab("1–8 picks · D delay · S sound · Enter captures · Esc closes", "keys"), False, False, 0)
        back.add(col)
        self.add(back)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)
        self.refresh()

    def option(self, bar, action):
        b = Gtk.Button()
        b.set_can_focus(False)
        h = Gtk.Box(spacing=6)
        b.ic, b.nm = lab("", "ic"), lab("")
        h.pack_start(b.ic, False, False, 0)
        h.pack_start(b.nm, False, False, 0)
        b.add(h)
        cls(b, "opt")
        b.set_valign(Gtk.Align.CENTER)
        b.connect("clicked", lambda *_: action())
        bar.pack_start(b, False, False, 2)
        return b

    def refresh(self):
        key = MODES[self.sel][0]
        for i, b in enumerate(self.mode_btns):
            cls(b, "on", on=i == self.sel)
        d = self.state["delay"]
        self.delay_btn.ic.set_text("\U000f13ab")
        self.delay_btn.nm.set_text(f"{d} s delay" if d else "No delay")
        s = next((x for x in SOUNDS if x[0] == self.state["sound"]), SOUNDS[0])
        self.sound_btn.ic.set_text(s[1])
        self.sound_btn.nm.set_text(s[2])
        cls(self.sound_btn, "off", on=key not in RECORD)
        self.sound_btn.set_tooltip_text("For recordings" if key not in RECORD else None)
        cls(self.delay_btn, "off", on=key == "color")
        rec = key in RECORD
        self.go_lab.set_text("Record" if rec else "Pick" if key == "color" else "Copy text" if key == "text" else "Capture")
        cls(self.go, "rec", on=rec)

    def pick(self, i):
        self.sel = i
        self.refresh()

    def cycle_delay(self):
        d = self.state["delay"]
        self.state["delay"] = DELAYS[(DELAYS.index(d) + 1) % len(DELAYS)] if d in DELAYS else 0
        self.refresh()

    def cycle_sound(self):
        keys = [s[0] for s in SOUNDS]
        cur = self.state["sound"]
        self.state["sound"] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else "sys"
        self.refresh()

    def capture(self):
        key, _i, _n, mode = MODES[self.sel]
        self.state["mode"] = key
        save_state(self.state)
        env = dict(os.environ, CAPTURE_DELAY=str(0 if key == "color" else self.state["delay"]),
                   CAPTURE_SOUND=self.state["sound"])
        Gtk.main_quit()
        run_later(f"{shlex.quote(str(SHOT))} {mode}", 0.3, env)

    def on_key(self, _w, e):
        k = e.keyval
        if k == Gdk.KEY_Escape:
            Gtk.main_quit()
        elif Gdk.KEY_1 <= k < Gdk.KEY_1 + len(MODES):
            self.pick(k - Gdk.KEY_1)
        elif k in (Gdk.KEY_Left, Gdk.KEY_h, Gdk.KEY_ISO_Left_Tab):
            self.pick((self.sel - 1) % len(MODES))
        elif k in (Gdk.KEY_Right, Gdk.KEY_l, Gdk.KEY_Tab):
            self.pick((self.sel + 1) % len(MODES))
        elif k in (Gdk.KEY_d, Gdk.KEY_D):
            self.cycle_delay()
        elif k in (Gdk.KEY_s, Gdk.KEY_S):
            self.cycle_sound()
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_space):
            self.capture()
        else:
            return False
        return True


# ------------------------------------------------------------------------------ countdown
def countdown(seconds, text):
    import cairo
    win = Gtk.Window()
    layer(win, "capture-count", GtkLayerShell.KeyboardMode.EXCLUSIVE if GtkLayerShell else None, "tblr")
    p = palette()
    acc = tuple(int(p["accent"].lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    bg = tuple(int(p["bg"].lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    total = max(1, seconds) * 1000
    left = [total]
    result = [0]
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    box.set_halign(Gtk.Align.CENTER)
    box.set_valign(Gtk.Align.CENTER)
    area = Gtk.DrawingArea()
    area.set_size_request(170, 170)

    def draw(_w, cr):
        import math
        w, h = area.get_allocated_width(), area.get_allocated_height()
        r = min(w, h) / 2 - 6
        cr.set_source_rgba(*bg, .86)
        cr.arc(w / 2, h / 2, r, 0, 2 * math.pi)
        cr.fill()
        cr.set_line_width(5)
        cr.set_source_rgba(1, 1, 1, .15)
        cr.arc(w / 2, h / 2, r - 4, 0, 2 * math.pi)
        cr.stroke()
        cr.set_source_rgba(*acc, 1)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        frac = left[0] / total
        cr.arc(w / 2, h / 2, r - 4, -math.pi / 2, -math.pi / 2 + 2 * math.pi * frac)
        cr.stroke()
        n = str(max(1, math.ceil(left[0] / 1000)))
        cr.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(64)
        ext = cr.text_extents(n)
        cr.set_source_rgba(1, 1, 1, .95)
        cr.move_to(w / 2 - ext.width / 2 - ext.x_bearing, h / 2 - ext.height / 2 - ext.y_bearing)
        cr.show_text(n)

    area.connect("draw", draw)
    box.pack_start(area, False, False, 0)
    box.pack_start(lab(text or "Esc cancels", "sub"), False, False, 0)
    win.add(box)

    def tick():
        left[0] -= 50
        if left[0] <= 0:
            Gtk.main_quit()
            return False
        area.queue_draw()
        return True

    def key(_w, e):
        if e.keyval == Gdk.KEY_Escape:
            result[0] = 1
            Gtk.main_quit()
        return True

    win.connect("key-press-event", key)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    GLib.timeout_add(50, tick)
    Gtk.main()
    win.destroy()
    # let the compositor take the ring off the screen before the shot
    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)
    return result[0]


# ------------------------------------------------------------------------------ preview card
class Preview(Gtk.Window):
    SHOW_MS = 6000

    def __init__(self, path, label):
        super().__init__()
        self.path = Path(path)
        layer(self, "capture-preview", GtkLayerShell.KeyboardMode.NONE if GtkLayerShell else None, "br",
              {"b": 22, "r": 22})
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        cls(card, "glass", "card")
        card.set_size_request(312, -1)
        try:
            pix = GdkPixbuf.Pixbuf.new_from_file(str(self.path))
            w, h = pix.get_width(), pix.get_height()
            f = min(296 / w, 180 / h)                # fit a 296 × 180 box, keep the shape
            img = Gtk.Image.new_from_pixbuf(pix.scale_simple(max(1, int(w * f)), max(1, int(h * f)),
                                                             GdkPixbuf.InterpType.BILINEAR))
            size = f"{w} × {h}"
        except GLib.Error:
            img, size = lab("\U000f02e9", "ic"), ""
        open_img = Gtk.EventBox()
        open_img.add(img)
        open_img.set_tooltip_text("Open")
        open_img.connect("button-press-event", lambda *_: self.act("open"))
        # × in the top right corner, on the picture
        x = Gtk.Button()
        x.set_can_focus(False)
        x.set_tooltip_text("Close (the file stays)")
        x.add(lab("\U000f0156", "ic"))
        cls(x, "x")
        x.set_halign(Gtk.Align.END)
        x.set_valign(Gtk.Align.START)
        x.set_margin_top(6)
        x.set_margin_end(6)
        x.connect("clicked", lambda *_: self.act("close"))
        pic = Gtk.Overlay()
        pic.add(open_img)
        pic.add_overlay(x)
        card.pack_start(pic, False, False, 0)
        meta = Gtk.Box(spacing=6)
        meta.pack_start(lab(f"{label}{' · ' + size if size else ''}", "meta", xalign=0), True, True, 4)
        meta.pack_start(lab("Copied", "meta", "dim"), False, False, 4)
        card.pack_start(meta, False, False, 0)
        acts = Gtk.Box(spacing=5, homogeneous=True)
        for key, icon, name, extra in (("edit", "\U000f03eb", "Edit", "main"), ("pin", "\U000f0403", "Pin", ""),
                                       ("folder", "\U000f024b", "Folder", ""), ("text", "\U000f0284", "Text", ""),
                                       ("delete", "\U000f0a7a", "Delete", "danger")):
            b = Gtk.Button()
            b.set_can_focus(False)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            v.pack_start(lab(icon, "ic"), False, False, 0)
            v.pack_start(lab(name, "nm"), False, False, 0)
            b.add(v)
            cls(b, "act", *([extra] if extra else []))
            b.connect("clicked", lambda _b, k=key: self.act(k))
            acts.pack_start(b, True, True, 0)
        card.pack_start(acts, False, False, 0)
        self.bar = Gtk.ProgressBar()
        self.bar.set_fraction(1.0)
        card.pack_start(self.bar, False, False, 0)
        hover = Gtk.EventBox()
        hover.add(card)
        hover.add_events(Gdk.EventMask.ENTER_NOTIFY_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.held = False
        hover.connect("enter-notify-event", lambda *_: setattr(self, "held", True))
        hover.connect("leave-notify-event", lambda _w, e: setattr(self, "held", False)
                      if e.detail != Gdk.NotifyType.INFERIOR else None)
        self.add(hover)
        self.left = self.SHOW_MS
        self.connect("destroy", Gtk.main_quit)
        GLib.timeout_add(50, self.tick)

    def tick(self):
        if self.held:
            self.left = self.SHOW_MS
        else:
            self.left -= 50
        self.bar.set_fraction(max(0, self.left / self.SHOW_MS))
        if self.left <= 0:
            Gtk.main_quit()
            return False
        return True

    def act(self, key):
        p = shlex.quote(str(self.path))
        if key == "open":
            run_later(f"xdg-open {p}", 0)
        elif key == "edit":
            run_later(f"env GTK_THEME=Adwaita:dark swappy -f {p} -o {p}", 0)
        elif key == "pin":
            run_later(f"python3 {shlex.quote(__file__)} pin {p}", 0)
        elif key == "folder":
            run_later(f"nautilus --select {p} 2>/dev/null || xdg-open {shlex.quote(str(self.path.parent))}", 0)
        elif key == "text":
            run_later(f"{shlex.quote(str(SHOT))} text-file {p}", 0.3)
        elif key == "delete":
            try:
                self.path.unlink()
            except OSError:
                pass
            run_later("wl-copy --clear; notify-send -e -a Screenshot -u low -t 2000 "
                      "-h string:x-canonical-private-synchronous:screenshot 'Screenshot deleted'", 0)
        Gtk.main_quit()
        return True


# ------------------------------------------------------------------------------ pinned shot
def pin(path):
    """A normal window (class capture-pin: floating and pinned by hyprland.hl), drag it anywhere,
    scroll to resize, Esc / double click / right click closes."""
    GLib.set_prgname("capture-pin")
    win = Gtk.Window(title="Pinned screenshot")
    win.set_wmclass("capture-pin", "capture-pin")
    win.set_decorated(False)
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(path)
    except GLib.Error:
        return 1
    scale = [min(1.0, 520 / pix.get_width(), 420 / pix.get_height())]
    img = Gtk.Image()

    def show():
        w, h = max(80, int(pix.get_width() * scale[0])), max(60, int(pix.get_height() * scale[0]))
        img.set_from_pixbuf(pix.scale_simple(w, h, GdkPixbuf.InterpType.BILINEAR))
        win.resize(w, h)

    box = Gtk.EventBox()
    box.add(img)
    box.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)

    def press(_w, e):
        if e.type == Gdk.EventType._2BUTTON_PRESS or e.button == 3:
            Gtk.main_quit()
        elif e.button == 1:
            win.begin_move_drag(e.button, int(e.x_root), int(e.y_root), e.time)
        return True

    def scroll(_w, e):
        up = e.direction == Gdk.ScrollDirection.UP or (e.direction == Gdk.ScrollDirection.SMOOTH and e.delta_y < 0)
        scale[0] = max(0.1, min(2.0, scale[0] * (1.1 if up else 0.9)))
        show()
        return True

    box.connect("button-press-event", press)
    box.connect("scroll-event", scroll)
    win.add(box)
    win.connect("key-press-event", lambda _w, e: Gtk.main_quit() if e.keyval == Gdk.KEY_Escape else None)
    win.connect("destroy", Gtk.main_quit)
    show()
    win.show_all()
    Gtk.main()
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "bar"
    if cmd in ("bar", "preview"):
        css()
    if cmd == "bar":
        close_preview()                       # the last shot's card must not be in this one
        if single("bar"):
            return 0
        win = Bar()
    elif cmd == "countdown":
        css()
        try:
            n = int(sys.argv[2])
        except (IndexError, ValueError):
            n = 3
        return countdown(n, sys.argv[3] if len(sys.argv) > 3 else "")
    elif cmd == "preview" and len(sys.argv) > 2:
        close_preview()
        (RUN / "capture-preview.pid").write_text(str(os.getpid()))
        win = Preview(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "Screenshot")
    elif cmd == "pin" and len(sys.argv) > 2:
        return pin(sys.argv[2])
    else:
        print(__doc__, file=sys.stderr)
        return 2
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
    win.show_all()
    try:
        Gtk.main()
    finally:
        for name in ("bar", "preview"):
            f = RUN / f"capture-{name}.pid"
            try:
                if f.read_text().strip() == str(os.getpid()):
                    f.unlink()
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
