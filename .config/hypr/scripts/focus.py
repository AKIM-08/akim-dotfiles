#!/usr/bin/env python3
"""focus.py - a focus timer (rounds of work with breaks), shown on the bar next to the workspaces.

    focus.py start [MIN] [BREAK] [ROUNDS]   start (default 25 min, 5 min breaks, 4 rounds)
    focus.py pause                          pause / go on
    focus.py add [MIN]                      a few more minutes (default 5)
    focus.py skip                           end this part now (focus -> break -> focus)
    focus.py stop                           stop
    focus.py panel                          the big timer (click on the bar); presets when stopped
    focus.py watch                          for Waybar: the time left, once a second

During focus Do Not Disturb is on (notifications wait in the list); it goes back to how it was
for the breaks and at the end. A soft sound and a notification mark each change. The state is a
small file (~/.cache/akim-dotfiles/focus.json), so the bar, the panel and the commands agree.
"""

import fcntl
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".cache" / "akim-dotfiles" / "focus.json"
LOCK = STATE.with_suffix(".lock")
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
PID_FILE = RUN / "overlay-menu.pid"          # shared with the other overlay menus: one at a time
SOUNDS = ("/usr/share/sounds/freedesktop/stereo/complete.oga", "/usr/share/sounds/freedesktop/stereo/bell.oga")
PRESETS = ((25, 5, 4, "25 / 5"), (50, 10, 2, "50 / 10"), (90, 0, 1, "90"))


# ------------------------------------------------------------------------------ state
def load():
    try:
        st = json.loads(STATE.read_text())
        if st.get("state") in ("focus", "break"):
            return st
    except (OSError, ValueError):
        pass
    return {"state": "idle"}


def save(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(STATE)


class locked:
    """One change at a time (several bars may watch the same timer)."""

    def __enter__(self):
        STATE.parent.mkdir(parents=True, exist_ok=True)
        self.fh = open(LOCK, "w")
        fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_a):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def left(st):
    if st["state"] == "idle":
        return 0
    if st.get("paused") is not None:
        return max(0, int(st["paused"]))
    return max(0, int(math.ceil(st["ends"] - time.time())))


def fmt(secs):
    h, rest = divmod(secs, 3600)
    return f"{h}:{rest // 60:02d}:{rest % 60:02d}" if h else f"{rest // 60:02d}:{rest % 60:02d}"


# ------------------------------------------------------------------------------ side effects
def quiet(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def dnd_get():
    return quiet(["swaync-client", "-D"]) == "true"


def dnd_set(on):
    if shutil.which("swaync-client"):
        quiet(["swaync-client", "-dn" if on else "-df"])


def notify(title, body=""):
    # sent while Do Not Disturb may be on: "critical" shows anyway, but only for the change itself
    subprocess.Popen(["notify-send", "-a", "Focus", "-i", "alarm-symbolic", "-h",
                      "string:x-canonical-private-synchronous:focus", title, body],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def chime():
    snd = next((s for s in SOUNDS if Path(s).exists()), None)
    for player in (["pw-play"], ["paplay"]):
        if snd and shutil.which(player[0]):
            subprocess.Popen(player + [snd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    if shutil.which("canberra-gtk-play"):
        subprocess.Popen(["canberra-gtk-play", "-i", "complete"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ------------------------------------------------------------------------------ actions
def start(focus=25, brk=5, rounds=4):
    with locked():
        st = load()
        dnd_before = st.get("dnd_before", dnd_get()) if st["state"] != "idle" else dnd_get()
        save({"state": "focus", "ends": time.time() + focus * 60, "paused": None, "round": 1,
              "rounds": max(1, rounds), "focus": focus, "brk": brk, "dnd_before": dnd_before})
    notify(f"Focus · {focus} min", f"Round 1 of {rounds}" if rounds > 1 else "Notifications wait until the end")
    time.sleep(0.3)                     # let it show before Do Not Disturb hides the next ones
    dnd_set(True)


def stop(done=False):
    with locked():
        st = load()
        if st["state"] == "idle":
            return
        save({"state": "idle"})
    dnd_set(bool(st.get("dnd_before")))
    if not done:
        notify("Focus stopped")


def pause():
    with locked():
        st = load()
        if st["state"] == "idle":
            return
        if st.get("paused") is None:
            st["paused"] = left(st)
        else:
            st["ends"] = time.time() + st["paused"]
            st["paused"] = None
        save(st)


def add(minutes=5):
    with locked():
        st = load()
        if st["state"] == "idle":
            return
        if st.get("paused") is not None:
            st["paused"] += minutes * 60
        else:
            st["ends"] += minutes * 60
        save(st)


def advance(force=False):
    """Move on when the time is up (or now, with force): focus -> break -> next focus -> done."""
    with locked():
        st = load()
        if st["state"] == "idle" or (not force and (st.get("paused") is not None or left(st) > 0)):
            return st
        now = time.time()
        if st["state"] == "focus":
            if st["round"] >= st["rounds"]:
                save({"state": "idle"})
                dnd_set(bool(st.get("dnd_before")))
                chime()
                notify("Focus done", f"{st['rounds']} round{'s' if st['rounds'] > 1 else ''} of {st['focus']} min. Well done.")
                return {"state": "idle"}
            if st["brk"] <= 0:
                st.update(round=st["round"] + 1, ends=now + st["focus"] * 60, paused=None)
                save(st)
                chime()
                notify(f"Round {st['round']} of {st['rounds']}")
                return st
            st.update(state="break", ends=now + st["brk"] * 60, paused=None)
            save(st)
            dnd_set(bool(st.get("dnd_before")))
            chime()
            notify(f"Break · {st['brk']} min", "Stand up, look away from the screen")
        else:
            st.update(state="focus", round=st["round"] + 1, ends=now + st["focus"] * 60, paused=None)
            save(st)
            chime()
            notify(f"Back to focus · {st['focus']} min", f"Round {st['round']} of {st['rounds']}")
            time.sleep(0.3)
            dnd_set(True)
        return st


# ------------------------------------------------------------------------------ the bar
def bar_line(st):
    if st["state"] == "idle":
        return {"text": "", "tooltip": "", "class": "idle"}
    paused = st.get("paused") is not None
    icon = "\U000f03e4" if paused else ("\U000f0176" if st["state"] == "break" else "\U000f051b")
    what = "Break" if st["state"] == "break" else "Focus"
    tip = f"{what} · round {st['round']} of {st['rounds']}" + (" · paused" if paused else "")
    tip += "\nClick: the timer · right click: pause"
    return {"text": f"{icon} {fmt(left(st))}", "tooltip": tip,
            "class": ["paused" if paused else st["state"]], "alt": st["state"]}


def watch():
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    last = None
    while True:
        st = load()
        if st["state"] != "idle" and st.get("paused") is None and left(st) <= 0:
            st = advance()
        line = json.dumps(bar_line(st), ensure_ascii=False)
        if line != last:
            print(line, flush=True)
            last = line
        time.sleep(1)                   # a tiny file read: a start shows within a second


# ------------------------------------------------------------------------------ the panel
def panel():
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    try:
        gi.require_version("GtkLayerShell", "0.1")
        from gi.repository import GtkLayerShell
    except (ImportError, ValueError):
        GtkLayerShell = None

    def wal():
        c = {"bg": "#141824", "fg": "#eef1f7", "accent": "#7aa2f7"}
        try:
            d = json.loads((HOME / ".cache" / "wal" / "colors.json").read_text())
            c = {"bg": d["special"]["background"], "fg": d["special"]["foreground"], "accent": d["colors"]["color1"]}
        except Exception:                  # noqa: BLE001
            pass
        return c

    def rgba(h, a):
        h = h.lstrip("#")
        return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"

    def rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def ink(h):
        r, g, b = rgb(h)
        lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        return "#16110f" if 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] > 0.32 else "#ffffff"

    p = wal()
    a, b, f, k = p["accent"], p["bg"], p["fg"], ink(p["accent"])
    prov = Gtk.CssProvider()
    prov.load_from_data(f"""
    * {{ font-family: "JetBrains Mono", "JetBrainsMono Nerd Font", monospace; color: {f}; text-shadow: none; outline-style: none; }}
    window, .backdrop {{ background: transparent; }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; min-height: 0; min-width: 0; }}
    .panel {{ background: {rgba(b, .93)}; border: 1px solid {rgba(f, .13)}; border-radius: 28px; padding: 22px; }}
    .title {{ font-size: 16px; font-weight: 700; }}
    .dim {{ color: {rgba(f, .62)}; font-size: 12px; }}
    .btn {{ background: {rgba(f, .10)}; border-radius: 99px; padding: 8px 14px; font-size: 13px; }}
    .btn:hover {{ background: {rgba(f, .18)}; }}
    .btn.main {{ background: {a}; }}
    .btn.main label {{ color: {k}; font-weight: 700; }}
    .btn.main:hover {{ background: {rgba(a, .85)}; }}
    spinbutton {{ background: {rgba(f, .08)}; border: none; border-radius: 12px; box-shadow: none; }}
    spinbutton entry, spinbutton button {{ background: none; border: none; box-shadow: none; }}
    """.encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def lab(text="", cls=None, xalign=0.0):
        lb = Gtk.Label(label=text, xalign=xalign)
        lb.set_line_wrap(True)
        for c in (cls or "").split():
            lb.get_style_context().add_class(c)
        return lb

    def btn(text, action, cls="btn"):
        bt = Gtk.Button()
        bt.add(Gtk.Label(label=text))
        for c in cls.split():
            bt.get_style_context().add_class(c)
        bt.connect("clicked", lambda *_: (action(), show())[1])
        return bt

    win = Gtk.Window(title="Focus")
    win.set_app_paintable(True)
    if win.get_screen().get_rgba_visual():
        win.set_visual(win.get_screen().get_rgba_visual())
    if GtkLayerShell:
        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, "overlay-menu")
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
        for e in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(win, e, True)
    back = Gtk.EventBox()
    back.get_style_context().add_class("backdrop")
    back.connect("button-press-event", lambda *_: (Gtk.main_quit(), True)[1])
    hold = Gtk.EventBox()
    hold.connect("button-press-event", lambda *_: True)
    hold.set_halign(Gtk.Align.CENTER)
    hold.set_valign(Gtk.Align.START)
    hold.set_margin_top(8)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.get_style_context().add_class("panel")
    box.set_size_request(460, -1)
    hold.add(box)
    back.add(hold)
    win.add(back)
    win.connect("key-press-event", lambda _w, e: (Gtk.main_quit(), True)[1] if e.keyval == Gdk.KEY_Escape else False)

    # running: the ring and the controls
    running = Gtk.Box(spacing=22)
    ring = Gtk.DrawingArea()
    ring.set_size_request(132, 132)
    info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    info.set_valign(Gtk.Align.CENTER)
    r_title = lab("", "title")
    r_sub = lab("", "dim")
    r_sub.set_max_width_chars(28)
    ctl = Gtk.Box(spacing=6)
    pause_btn = btn("Pause", pause, "btn main")
    ctl.pack_start(pause_btn, False, False, 0)
    ctl.pack_start(btn("+5 min", lambda: add(5)), False, False, 0)
    ctl.pack_start(btn("Skip", lambda: advance(force=True)), False, False, 0)
    ctl.pack_start(btn("Stop", stop), False, False, 0)
    for w_ in (r_title, r_sub, ctl):
        info.pack_start(w_, False, False, 0)
    running.pack_start(ring, False, False, 0)
    running.pack_start(info, True, True, 0)

    # stopped: presets
    idle = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    idle.pack_start(lab("Focus timer", "title"), False, False, 0)
    idle.pack_start(lab("Do Not Disturb during focus, a soft sound at each break.", "dim"), False, False, 0)
    pre = Gtk.Box(spacing=6)
    for fm, bm, rounds, name in PRESETS:
        pre.pack_start(btn(name, lambda fm=fm, bm=bm, r=rounds: start(fm, bm, r), "btn main" if fm == 25 else "btn"),
                       False, False, 0)
    idle.pack_start(pre, False, False, 0)
    custom = Gtk.Box(spacing=8)
    custom.pack_start(lab("Or", "dim"), False, False, 0)
    spin = Gtk.SpinButton.new_with_range(5, 240, 5)
    spin.set_value(40)
    custom.pack_start(spin, False, False, 0)
    custom.pack_start(lab("min, no break", "dim"), False, False, 0)
    custom.pack_start(btn("Start", lambda: start(int(spin.get_value()), 0, 1)), False, False, 0)
    idle.pack_start(custom, False, False, 0)

    box.pack_start(running, False, False, 0)
    box.pack_start(idle, False, False, 0)
    state = {"st": load()}

    def draw(w, cr):
        st = state["st"]
        W, H = w.get_allocated_width(), w.get_allocated_height()
        cx, cy, r = W / 2, H / 2, min(W, H) / 2 - 7
        total = (st.get("brk") if st["state"] == "break" else st.get("focus", 25)) * 60 or 1
        frac = max(0.0, min(1.0, left(st) / total))
        cr.set_line_width(10)
        cr.set_source_rgba(*rgb(f), 0.12)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        cr.set_source_rgba(*rgb(a), 1)
        cr.set_line_cap(1)
        if frac > 0:
            cr.arc(cx, cy, r, -math.pi / 2, -math.pi / 2 + 2 * math.pi * frac)
            cr.stroke()
        txt = fmt(left(st))
        cr.set_source_rgba(*rgb(f), 1)
        cr.select_font_face("JetBrains Mono", 0, 1)
        cr.set_font_size(24 if len(txt) <= 5 else 19)
        ext = cr.text_extents(txt)
        cr.move_to(cx - ext.width / 2 - ext.x_bearing, cy - ext.height / 2 - ext.y_bearing)
        cr.show_text(txt)
        return False
    ring.connect("draw", draw)

    def show():
        st = state["st"] = load()
        active = st["state"] != "idle"
        running.set_visible(active)
        idle.set_visible(not active)
        if active:
            what = "Break" if st["state"] == "break" else "Focus"
            r_title.set_text(f"{what} · {st['round']} of {st['rounds']}" if st["rounds"] > 1 else what)
            if st.get("paused") is not None:
                r_sub.set_text("Paused.")
            elif st["state"] == "break":
                r_sub.set_text("Notifications are back. Stand up, look away from the screen.")
            else:
                nxt = "A break after this one." if st["round"] < st["rounds"] and st.get("brk") else "The last round."
                r_sub.set_text("Notifications wait until the break. " + nxt if st.get("brk") else "Notifications wait until the end.")
            pause_btn.get_child().set_text("Go on" if st.get("paused") is not None else "Pause")
            ring.queue_draw()
        return True

    def tick():
        st = load()
        if st["state"] != "idle" and st.get("paused") is None and left(st) <= 0:
            advance()
        return show()

    win.show_all()
    show()
    GLib.timeout_add(1000, tick)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
    Gtk.main()


def open_panel():
    # the same click again closes it (one overlay menu at a time)
    if PID_FILE.exists():
        try:
            other = int(PID_FILE.read_text().strip())
            mine = b"focus.py" in Path(f"/proc/{other}/cmdline").read_bytes()
            os.kill(other, signal.SIGTERM)
            PID_FILE.unlink(missing_ok=True)
            if mine:
                return
        except (OSError, ValueError):
            PID_FILE.unlink(missing_ok=True)
    PID_FILE.write_text(str(os.getpid()))
    try:
        panel()
    finally:
        try:
            if PID_FILE.read_text().strip() == str(os.getpid()):
                PID_FILE.unlink()
        except OSError:
            pass


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else "panel"
    nums = [int(x) for x in args[1:] if x.isdigit()]
    if cmd == "start":
        fm = nums[0] if nums else 25
        bm = nums[1] if len(nums) > 1 else (5 if fm <= 30 else 10 if fm <= 60 else 0)
        rounds = nums[2] if len(nums) > 2 else (4 if fm <= 30 else 2 if fm <= 60 else 1)
        start(fm, bm, rounds if bm else (nums[2] if len(nums) > 2 else 1))
    elif cmd == "stop":
        stop()
    elif cmd == "pause":
        pause()
    elif cmd == "add":
        add(nums[0] if nums else 5)
    elif cmd == "skip":
        advance(force=True)
    elif cmd == "watch":
        watch()
    elif cmd == "status":
        st = load()
        print("idle" if st["state"] == "idle" else f"{st['state']} {fmt(left(st))}")
    else:
        open_panel()
    return 0


if __name__ == "__main__":
    sys.exit(main())
