#!/usr/bin/env python3
"""vkbd.py - the on-screen keyboard (Super + K, or the keyboard button in the quick panel).

Two ways to show it:
    dock    a full AZERTY keyboard across the bottom of the screen; windows make room for it
    float   a compact keyboard: drag the empty part of its bar to move it, or its corner button
            to send it to the next corner; - and + change its size; scroll on the bar to make
            it more or less see-through

    vkbd.py             show / hide (in the way it was last shown)
    vkbd.py dock|float  show it that way

It never takes the keyboard focus: what you click is typed into the window you were in (with
wtype). Shift once for one capital, twice to keep it; Ctrl, Alt and Super stay pressed for the
next key. The keys follow Hyprland's layout (AZERTY, QWERTY or QWERTZ). Word suggestions come from
the word list of your language (wfrench, wamerican, wngerman, wspanish...; the button at the end of
the bar switches between the installed ones) and the words you pick most. Colours follow the
wallpaper. Problems typing are written to ~/.cache/akim-dotfiles/vkbd.log.

It stays loaded in the background after the first use, so it shows and hides at once: a second
launch only signals the running one (SIGUSR1).
"""

import os
import signal
import sys
from pathlib import Path

RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
DAEMON_PID = RUN / "vkbd-daemon.pid"
REQUEST = RUN / "vkbd-request"
MODES = ("dock", "float")


def _signal_running():
    """Pass the request to the running keyboard, before the slow GTK imports. True when there is one."""
    try:
        pid = int(DAEMON_PID.read_text().strip())
        if b"vkbd.py" in Path(f"/proc/{pid}/cmdline").read_bytes():
            REQUEST.write_text(next((a for a in sys.argv[1:] if a in MODES), ""))
            os.kill(pid, signal.SIGUSR1)
            return True
    except (OSError, ValueError):
        pass
    return False


if __name__ == "__main__" and "--daemon" not in sys.argv and _signal_running():
    sys.exit(0)

import bisect        # noqa: E402
import json          # noqa: E402
import queue         # noqa: E402
import shutil        # noqa: E402
import subprocess    # noqa: E402
import threading     # noqa: E402
import time          # noqa: E402

import gi            # noqa: E402
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk   # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell           # noqa: E402
except (ImportError, ValueError):
    GtkLayerShell = None

HOME = Path.home()
SCRIPTS = Path(__file__).resolve().parent
CACHE = HOME / ".cache" / "akim-dotfiles"
STATE = CACHE / "vkbd.json"
LEARNED = CACHE / "vkbd-words.json"
WAL = HOME / ".cache" / "wal" / "colors.json"
DICT_DIR = Path("/usr/share/dict")
NERD = '"JetBrainsMono Nerd Font"'

# word suggestions: language -> (name shown, word lists in /usr/share/dict, Debian package)
LANGS = {
    "fr": ("FR", ("french",), "wfrench"),
    "en": ("EN", ("american-english", "british-english", "words"), "wamerican"),
    "de": ("DE", ("ngerman", "ogerman", "swiss"), "wngerman"),
    "es": ("ES", ("spanish",), "wspanish"),
    "it": ("IT", ("italian",), "witalian"),
    "pt": ("PT", ("brazilian", "portuguese"), "wbrazilian"),
    "nl": ("NL", ("dutch",), "wdutch"),
    "pl": ("PL", ("polish",), "wpolish"),
    "sv": ("SV", ("swedish",), "wswedish"),
    "da": ("DA", ("danish",), "wdanish"),
    "no": ("NO", ("bokmaal", "nynorsk", "norsk"), "wnorwegian"),
    "ca": ("CA", ("catalan",), "wcatalan"),
    "uk": ("UK", ("ukrainian",), "wukrainian"),
}

# the key layouts: number row, then the three letter rows, as typed and with Shift (letters get
# their capital by themselves); "float" is the compact keyboard's letters and its 7 extra signs
KEYMAPS = {
    "azerty": {
        "rows": ("²&é\"'(-è_çà)=", "azertyuiop^$", "qsdfghjklmù*", "<wxcvbn,;:!"),
        "pairs": "&1é2\"3'4(5-6è7_8ç9à0)°=+^¨$£ù%*µ<>,?;.:/!§",
        "caps_digits": True,            # Caps Lock on a French keyboard gives the digits
        "float": ("azertyuiop", "qsdfghjklm", "wxcvbn'", "éèàçê?!"),
    },
    "qwerty": {
        "rows": ("`1234567890-=", "qwertyuiop[]", "asdfghjkl;'\\", "zxcvbnm,./"),
        "pairs": "`~1!2@3#4$5%6^7&8*9(0)-_=+[{]};:'\"\\|,<.>/?",
        "float": ("qwertyuiop", "asdfghjkl'", "zxcvbnm", "?!;:-@\""),
    },
    "qwertz": {
        "rows": ("^1234567890ß´", "qwertzuiopü+", "asdfghjklöä#", "<yxcvbnm,.-"),
        "pairs": "^°1!2\"3§4$5%6&7/8(9)0=ß?´`+*#'<>,;.:-_",
        "float": ("qwertzuiop", "asdfghjklö", "yxcvbnm", "äüß?!'-"),
    },
}
LAYOUT_OF = {"fr": "azerty", "be": "azerty", "de": "qwertz", "at": "qwertz", "ch": "qwertz", "cz": "qwertz",
             "hu": "qwertz", "sk": "qwertz", "si": "qwertz", "hr": "qwertz", "rs": "qwertz", "pl": "qwerty"}


# ------------------------------------------------------------------------------ layouts
# a key: (kind, label, value, width in key units)
def C(chars):
    return [("ch", c, c, 1) for c in chars]


def K(label, keysym, units=1):
    return ("key", label, keysym, units)


def M(label, mod, units=1):
    return ("mod", label, mod, units)


def fill(row, total, last):
    """End the row with `last`, as wide as what is left of `total` key units."""
    used = sum(k[3] for k in row)
    return row + [(last[0], last[1], last[2], max(1, total - used))]


SHIFT = ("shift", "⇧", "", 1.5)
CAPS = ("caps", "⇪", "", 1.5)
REPEATS = {"BackSpace", "Left", "Right", "Up", "Down", "Delete"}


def shift_map(km):
    """What Shift gives on the keys that are not letters, listed two by two."""
    p = km["pairs"]
    return {p[i]: p[i + 1] for i in range(0, len(p) - 1, 2)}


def layout(mode, layer, km):
    space = ("ch", "espace" if km is KEYMAPS["azerty"] else "space", " ", 1)
    if mode == "dock":
        num, r1, r2, r3 = km["rows"]
        bottom = [K("Esc", "Escape"), M("Ctrl", "ctrl", 1.5), M("Super", "logo"), M("Alt", "alt"),
                  ("layer", "abc" if layer == "sym" else "&123", "", 1.5), space[:3] + (6,),
                  K("←", "Left"), K("↓", "Down"), K("→", "Right")]
        if layer == "sym":
            r1, r2, r3 = "@#€{}[]|\\~`%", "âêîôûëïüÿœæ…", "«»°§µ£¤©®™×"
        return [
            fill(C(num), 15, K("⌫", "BackSpace")),
            fill([K("⇥", "Tab", 1.5)] + C(r1), 15, K("Del", "Delete")),
            fill([CAPS] + C(r2), 15, K("↵", "Return")),
            fill([SHIFT] + C(r3) + [K("↑", "Up")], 15, SHIFT),
            bottom,
        ]
    f1, f2, f3, extra = km["float"]
    if layer == "sym":
        f1, f2, f3 = "1234567890", "@#€&-+()/\"", extra
    return [
        C(f1),
        C(f2),
        fill([SHIFT] + C(f3), 10, K("⌫", "BackSpace")),
        [("layer", "abc" if layer == "sym" else "?123", "", 1.5), ("ch", ",", ",", 1), space[:3] + (4.5,),
         ("ch", ".", ".", 1), ("key", "↵", "Return", 2)],
    ]


# ------------------------------------------------------------------------------ helpers
def wal():
    c = {"bg": "#141824", "fg": "#eef1f7", "accent": "#7aa2f7"}
    try:
        d = json.loads(WAL.read_text())
        c = {"bg": d["special"]["background"], "fg": d["special"]["foreground"], "accent": d["colors"]["color1"]}
    except Exception:                      # noqa: BLE001
        pass
    return c


def rgba(h, a):
    h = h.lstrip("#")
    return f"rgba({int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)},{a})"


def ink(h):
    """Dark or light text, whichever reads better on this colour."""
    h = h.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return "#16110f" if 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2] > 0.32 else "#ffffff"


def css_text():
    p = wal()
    a, b, f, k = p["accent"], p["bg"], p["fg"], ink(p["accent"])
    return f"""
    * {{ font-family: "Inter", {NERD}, sans-serif; color: {f}; outline-style: none; text-shadow: none; }}
    window {{ background: transparent; }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; padding: 0; min-height: 0; min-width: 0; }}
    .kb {{ background: {rgba(b, .90)}; border: 1px solid {rgba(f, .13)}; padding: 10px 12px 12px 12px; }}
    .kb.dock {{ border-radius: 22px 22px 0 0; border-bottom: none; }}
    .kb.float {{ border-radius: 22px; }}
    .key {{ background: {rgba(f, .10)}; border-radius: 12px; font-size: 18px; }}
    .key:hover {{ background: {rgba(f, .17)}; }}
    .key:active {{ background: {rgba(a, .55)}; }}
    .key.fn label {{ font-size: 13px; color: {rgba(f, .78)}; }}
    .key.on {{ background: {rgba(a, .45)}; }}
    .key.lock {{ background: {a}; }}
    .key.lock label {{ color: {k}; }}
    .key.enter {{ background: {a}; }}
    .key.enter label {{ color: {k}; font-weight: 700; }}
    .key.enter:hover {{ background: {rgba(a, .85)}; }}
    .tool {{ border-radius: 10px; padding: 5px 12px; font-size: 13px; color: {rgba(f, .80)}; }}
    .tool label {{ color: {rgba(f, .80)}; }}
    .tool:hover {{ background: {rgba(f, .12)}; }}
    .sugg {{ border-radius: 10px; padding: 5px 12px; font-size: 15px; }}
    .sugg:hover {{ background: {rgba(f, .12)}; }}
    .sugg.first label {{ color: {a}; font-weight: 700; }}
    .dim {{ color: {rgba(f, .55)}; font-size: 12px; }}
    .grip {{ color: {rgba(f, .45)}; font-size: 14px; }}
    """


def load_json(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def save_json(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(path)
    except OSError:
        pass


# ------------------------------------------------------------------------------ typing
LOG = CACHE / "vkbd.log"


def log(msg):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as fh:
            fh.write(time.strftime("%H:%M:%S ") + msg + "\n")
    except OSError:
        pass


class Sender(threading.Thread):
    """Runs wtype one call after the other, so fast taps arrive in order."""

    def __init__(self):
        super().__init__(daemon=True)
        self.q = queue.Queue()
        self.warned = set()
        self.start()

    def put(self, argv):
        # looked up each time: wtype may have been installed after the keyboard started
        if shutil.which("wtype") is None:
            self.warn("missing", "On-screen keyboard needs wtype", "Install it: sudo apt install wtype")
            return
        self.q.put(argv)

    def warn(self, key, title, body):
        if key in self.warned:
            return
        self.warned.add(key)
        log(f"{title}: {body}")
        subprocess.Popen(["notify-send", "-a", "Keyboard", title, body],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(self):
        while True:
            argv = self.q.get()
            try:
                r = subprocess.run(argv, capture_output=True, text=True, timeout=5)
                if r.returncode != 0:
                    err = (r.stderr or "").strip()
                    log(f"{argv!r} -> {r.returncode}: {err}")
                    self.warn("fail", "The on-screen keyboard couldn't type", err[:200] or "wtype failed")
            except Exception as e:         # noqa: BLE001
                log(f"{argv!r} -> {e}")


def text_args(text):
    """wtype arguments typing `text` (a leading "-" would be read as an option: send it as a key)."""
    args = []
    while text.startswith("-"):
        args += ["-k", "minus"]
        text = text[1:]
    if text:
        args.append(text)
    return args


def system_lang():
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        v = os.environ.get(var, "")
        if v and v not in ("C", "POSIX") and not v.startswith("C."):
            return v[:2].lower()
    return "en"


def dict_file(lang):
    for name in LANGS.get(lang, ("", ()))[1]:
        p = DICT_DIR / name
        if p.is_file():
            return p
    return None


def installed_langs():
    return [code for code in LANGS if dict_file(code)]


class Words:
    """Prefix suggestions: the word list of the chosen language, the words you picked before first."""

    def __init__(self):
        self.keys = []
        self.known = set()
        self.lang = None
        data = load_json(LEARNED, {})
        if data and all(isinstance(v, int) for v in data.values()):   # the first version kept French only
            data = {"fr": data}
        self.all_picked = data
        self.loading = None

    @property
    def picked(self):
        return self.all_picked.setdefault(self.lang or "", {})

    def load(self, lang):
        if lang == self.lang or lang == self.loading:
            return
        self.loading = lang
        path = dict_file(lang)

        def work():
            keys = []
            if path:
                try:
                    lines = path.read_text(encoding="utf-8", errors="ignore").split("\n")
                    keys = sorted({w.lower() for w in (x.strip() for x in lines) if w and "'" not in w})
                except OSError:
                    pass
            GLib.idle_add(done, keys)

        def done(keys):
            if self.loading == lang:
                self.keys, self.known, self.lang, self.loading = keys, set(keys), lang, None
            return False
        threading.Thread(target=work, daemon=True).start()

    def suggest(self, prefix, n=3):
        if not prefix:
            return []
        low = prefix.lower()
        cands = {}
        for w, count in self.picked.items():
            if w.startswith(low) and w != low:
                cands[w] = 1000 + count * 10 - len(w)
        i = bisect.bisect_left(self.keys, low)
        seen = 0
        while i < len(self.keys) and self.keys[i].startswith(low) and seen < 3000:
            w = self.keys[i]
            if w != low and w not in cands:
                cands[w] = -len(w)
            i += 1
            seen += 1
        best = sorted(cands, key=lambda w: (-cands[w], w))[:n]
        if prefix[:1].isupper():
            best = [w[:1].upper() + w[1:] for w in best]
        return best

    def learn(self, word):
        w = word.lower()
        if len(w) < 3 or w not in self.known:      # only real words, never passwords and the like
            return
        p = self.picked
        p[w] = p.get(w, 0) + 1
        if len(p) > 3000:                           # keep the most used
            self.all_picked[self.lang] = dict(sorted(p.items(), key=lambda kv: -kv[1])[:2000])
        save_json(LEARNED, self.all_picked)


def hypr(cmd):
    """Ask Hyprland directly on its socket (much faster than running hyprctl)."""
    import socket
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE", "")
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            s.connect(str(RUN / "hypr" / sig / ".socket.sock"))
            s.sendall(cmd.encode())
            out = b""
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                out += chunk
        return out.decode(errors="ignore")
    except OSError:
        return ""


def cursor():
    try:
        x, y = hypr("cursorpos").split(",")
        return int(float(x)), int(float(y))
    except ValueError:
        return None


def hypr_layout():
    """The keyboard layout set in Hyprland (the first one), as a key layout name."""
    try:
        code = json.loads(hypr("j/getoption input:kb_layout")).get("str", "")
    except ValueError:
        code = ""
    code = code.split(",")[0].strip().lower()[:2]
    return LAYOUT_OF.get(code, "qwerty"), code


# ------------------------------------------------------------------------------ the keyboard
class Keyboard:
    def __init__(self):
        st = load_json(STATE, {})
        self.mode = st.get("mode") if st.get("mode") in MODES else "dock"
        self.fx, self.fy = st.get("x"), st.get("y")
        self.fwidth = int(st.get("width") or 640)
        self.opacity = float(st.get("opacity") or 0.95)
        self.lang = st.get("lang") or ""
        self.kname, self.kcode = "azerty", "fr"
        self.built_km = None
        self.drag = None
        self.layer = "abc"
        self.shift = False
        self.shift_lock = False
        self.last_shift = 0.0
        self.caps = False
        self.mods = set()
        self.word = ""
        self.keys = []                  # (button, label widget, spec)
        self.sugg_btns = []
        self.win = None
        self.visible = False
        self.sender = Sender()
        self.words = Words()
        self.rep = None
        self.rep_fired = False
        self.found = []
        self.css = Gtk.CssProvider()
        self.css.load_from_data(css_text().encode())
        self.css_mtime = self.wal_mtime()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    @staticmethod
    def wal_mtime():
        try:
            return WAL.stat().st_mtime
        except OSError:
            return 0

    def save(self):
        save_json(STATE, {"mode": self.mode, "x": self.fx, "y": self.fy, "width": self.fwidth,
                          "opacity": round(self.opacity, 2), "lang": self.lang})

    def screen(self):
        try:
            disp = Gdk.Display.get_default()
            seat = disp.get_default_seat()
            _s, px, py = seat.get_pointer().get_position()
            mon = disp.get_monitor_at_point(px, py) or disp.get_monitor(0)
            g = mon.get_geometry()
            return g.width, g.height
        except Exception:                  # noqa: BLE001
            return 1920, 1080

    # -------------------------------------------------------------- show / hide
    def request(self, mode=""):
        if mode not in MODES:
            if self.visible:
                self.hide()
                return
            mode = self.mode
        if self.visible and mode == self.mode:
            self.hide()
            return
        self.show(mode)

    def show(self, mode):
        m = self.wal_mtime()
        if m != self.css_mtime:
            self.css_mtime = m
            self.css.load_from_data(css_text().encode())
        # the keys follow Hyprland's keyboard layout; suggestions the chosen language
        self.kname, self.kcode = hypr_layout()
        langs = installed_langs()
        if self.lang not in langs:
            sys_lang = system_lang()
            self.lang = next((c for c in (sys_lang, self.kcode) if c in langs), langs[0] if langs else sys_lang)
        if self.win is None or mode != self.mode or self.kname != self.built_km:
            if self.win is not None:
                self.win.destroy()
            self.mode = mode
            self.layer = "abc"
            self.built_km = self.kname
            self.win = self.build()
        self.words.load(self.lang)
        self.update_lang_btn()
        self.reset_word()
        self.win.show_all()
        self.refresh_labels()
        self.visible = True
        self.save()

    def hide(self):
        self.stop_repeat()
        if self.win is not None:
            self.win.hide()
        self.visible = False
        self.mods.clear()
        self.shift = self.shift_lock = False

    # -------------------------------------------------------------- building
    def build(self):
        w = Gtk.Window(title="Keyboard")
        w.set_app_paintable(True)
        w.set_accept_focus(False)
        if w.get_screen().get_rgba_visual():
            w.set_visual(w.get_screen().get_rgba_visual())
        sw, sh = self.screen()
        if GtkLayerShell:
            GtkLayerShell.init_for_window(w)
            GtkLayerShell.set_namespace(w, "vkbd")
            GtkLayerShell.set_layer(w, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_keyboard_mode(w, GtkLayerShell.KeyboardMode.NONE)   # typing goes to your window
            if self.mode == "dock":
                for e in (GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT, GtkLayerShell.Edge.BOTTOM):
                    GtkLayerShell.set_anchor(w, e, True)
                GtkLayerShell.auto_exclusive_zone_enable(w)                      # windows make room
            else:
                GtkLayerShell.set_anchor(w, GtkLayerShell.Edge.TOP, True)
                GtkLayerShell.set_anchor(w, GtkLayerShell.Edge.LEFT, True)
                self.fwidth = max(360, min(self.fwidth, sw - 20))
                if self.fx is None or self.fy is None:
                    self.fx = (sw - self.fwidth) // 2
                    self.fy = sh - int(self.fwidth * 0.48) - 70
                self.fx = max(0, min(self.fx, sw - 80))
                self.fy = max(0, min(self.fy, sh - 80))
                GtkLayerShell.set_exclusive_zone(w, -1)        # margins from the screen's edges
                GtkLayerShell.set_margin(w, GtkLayerShell.Edge.LEFT, self.fx)
                GtkLayerShell.set_margin(w, GtkLayerShell.Edge.TOP, self.fy)
        self.keys, self.sugg_btns = [], []
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.get_style_context().add_class("kb")
        root.get_style_context().add_class(self.mode)
        root.pack_start(self.build_bar(), False, False, 0)
        self.grid_holder = Gtk.Box()
        root.pack_start(self.grid_holder, True, True, 0)
        self.fill_grid()
        if self.mode == "float":
            root.set_size_request(self.fwidth, -1)
            root.set_opacity(self.opacity)
            self.root = root
            w.add(root)
        else:
            self.root = root
            w.add(root)
        return w

    @staticmethod
    def lab(text, cls=None):
        lb = Gtk.Label(label=text)
        if cls:
            lb.get_style_context().add_class(cls)
        return lb

    def tool(self, text, tip, action, cls="tool"):
        b = Gtk.Button()
        b.add(self.lab(text))
        b.set_can_focus(False)
        b.set_focus_on_click(False)
        b.set_tooltip_text(tip)
        b.get_style_context().add_class(cls)
        b.connect("clicked", lambda *_: action())
        return b

    def build_bar(self):
        bar = Gtk.Box(spacing=4)
        sugg = Gtk.Box(spacing=4, homogeneous=True)
        for i in range(3):
            b = self.tool("", "Use this word", lambda i=i: self.pick(i), "sugg")
            if i == 0:
                b.get_style_context().add_class("first")
            b.set_no_show_all(True)                       # shown only with a word in it
            self.sugg_btns.append(b)
            sugg.pack_start(b, True, True, 0)
        close = "\U000f0156"
        if self.mode == "dock":
            bar.pack_start(self.tool(f"{close}  Hide", "Hide the keyboard (Super + K)", self.hide), False, False, 0)
            bar.pack_start(self.tool("\U000f05af  Float", "A small keyboard you can move", lambda: self.show("float")),
                           False, False, 0)
            bar.pack_start(sugg, True, True, 12)
            bar.pack_start(self.tool("\U000f0785", "Emoji", self.emoji), False, False, 0)
            bar.pack_start(self.tool("\U000f0147", "Clipboard", self.clipboard), False, False, 0)
            self.lang_btn = self.tool("", "", self.next_lang)
            bar.pack_start(self.lang_btn, False, False, 4)
            return bar
        # floating: the bar is the handle
        handle = Gtk.EventBox()
        handle.set_tooltip_text("Drag here to move it · scroll to change how see-through it is")
        handle.add_events(DRAG_EVENTS)
        handle.connect("button-press-event", self.drag_start)
        handle.connect("motion-notify-event", self.on_move)
        handle.connect("button-release-event", self.drag_end)
        handle.connect("scroll-event", self.on_scroll)
        bar.pack_start(self.lab("\U000f01d8", "grip"), False, False, 4)
        sugg.set_homogeneous(False)
        bar.pack_start(sugg, False, False, 6)
        bar.pack_start(Gtk.Box(), True, True, 0)          # empty: grab here to move
        bar.pack_start(self.tool("\U000f01be", "Move it to the next corner", self.next_spot), False, False, 0)
        bar.pack_start(self.tool("\U000f0374", "Smaller", lambda: self.resize_by(-80)), False, False, 0)
        bar.pack_start(self.tool("\U000f0415", "Bigger", lambda: self.resize_by(80)), False, False, 0)
        bar.pack_start(self.tool("\U000f0785", "Emoji", self.emoji), False, False, 0)
        self.lang_btn = self.tool("", "", self.next_lang)
        bar.pack_start(self.lang_btn, False, False, 0)
        bar.pack_start(self.tool("\U000f05b0  Dock", "Across the bottom of the screen", lambda: self.show("dock")),
                       False, False, 0)
        bar.pack_start(self.tool(close, "Hide the keyboard (Super + K)", self.hide), False, False, 0)
        handle.add(bar)
        return handle

    def key_height(self):
        if self.mode == "dock":
            _sw, sh = self.screen()
            return max(40, min(64, int(sh * 0.047)))
        return max(34, int(self.fwidth * 0.075))

    def fill_grid(self):
        for c in self.grid_holder.get_children():
            c.destroy()
        self.keys = []
        grid = Gtk.Grid(column_homogeneous=True, row_spacing=6, column_spacing=6)
        kh = self.key_height()
        km = KEYMAPS[self.kname]
        self.shifted = shift_map(km)
        self.num_row = set(km["rows"][0]) if km.get("caps_digits") else set()
        for r, row in enumerate(layout(self.mode, self.layer, km)):
            col = 0
            for spec in row:
                span = int(spec[3] * 2)
                b = Gtk.Button()
                lb = Gtk.Label()
                b.add(lb)
                b.set_can_focus(False)
                b.set_focus_on_click(False)
                b.set_size_request(-1, kh)
                ctx = b.get_style_context()
                ctx.add_class("key")
                kind, label, value = spec[0], spec[1], spec[2]
                if kind != "ch" or len(label) > 1:
                    ctx.add_class("fn")
                if value == "Return":
                    ctx.add_class("enter")
                b.connect("clicked", self.on_click, spec)
                if kind == "key" and value in REPEATS:
                    b.connect("button-press-event", self.repeat_start, spec)
                    b.connect("button-release-event", lambda *_: self.stop_repeat())
                grid.attach(b, col, r, span, 1)
                self.keys.append((b, lb, spec))
                col += span
        self.grid_holder.pack_start(grid, True, True, 0)
        grid.show_all()
        self.refresh_labels()

    # -------------------------------------------------------------- labels
    def upper(self):
        return self.shift != self.caps          # Shift with Caps Lock on gives small letters

    def char_for(self, c):
        if len(c) != 1:
            return c
        if self.mode == "dock" and c in self.shifted:      # the keys with a second sign
            return self.shifted[c] if self.shift or (self.caps and c in self.num_row) else c
        if c.lower() != c.upper():
            return c.upper() if self.upper() else c
        return c

    def refresh_labels(self):
        for b, lb, (kind, label, value, _u) in self.keys:
            ctx = b.get_style_context()
            if kind == "ch" and len(label) == 1:
                shown = self.char_for(label)
                if self.mode == "dock" and label in self.shifted and shown == label:
                    alt = GLib.markup_escape_text(self.shifted[label])
                    lb.set_markup(f'<span size="small" alpha="55%">{alt}</span>  {GLib.markup_escape_text(label)}')
                else:
                    lb.set_text(shown)
            else:
                lb.set_text(label)
            if kind == "shift":
                ctx.remove_class("on")
                ctx.remove_class("lock")
                if self.shift_lock:
                    ctx.add_class("lock")
                elif self.shift:
                    ctx.add_class("on")
            elif kind == "caps":
                (ctx.add_class if self.caps else ctx.remove_class)("lock")
            elif kind == "mod":
                (ctx.add_class if value in self.mods else ctx.remove_class)("on")

    # -------------------------------------------------------------- keys
    def on_click(self, _b, spec):
        if self.rep_fired:              # a held key already typed while it was down
            self.rep_fired = False
            return
        self.press(spec)

    def press(self, spec):
        kind, label, value, _u = spec
        if kind == "shift":
            now = time.monotonic()
            if self.shift_lock:
                self.shift = self.shift_lock = False
            elif self.shift and now - self.last_shift < 0.45:
                self.shift_lock = True
            else:
                self.shift = not self.shift
            self.last_shift = now
        elif kind == "caps":
            self.caps = not self.caps
        elif kind == "mod":
            self.mods ^= {value}
        elif kind == "layer":
            self.layer = "sym" if self.layer == "abc" else "abc"
            self.fill_grid()
            return
        elif kind == "ch":
            self.type_char(self.char_for(value) if value != " " else " ")
            self.after_key()
        elif kind == "key":
            self.send_key(value)
            self.after_key()
        self.refresh_labels()

    def after_key(self):
        """One-shot Shift and Ctrl / Alt / Super let go after one key."""
        if self.shift and not self.shift_lock:
            self.shift = False
        self.mods.clear()
        self.refresh_labels()

    def mod_args(self, extra=()):
        mods = sorted(self.mods) + list(extra)
        down = [a for m in mods for a in ("-M", m)]
        up = [a for m in reversed(mods) for a in ("-m", m)]
        return down, up

    def type_char(self, ch):
        if self.mods:                   # a shortcut such as Ctrl + C
            down, up = self.mod_args(("shift",) if self.shift else ())
            name = ch.lower() if ch.isalpha() else ch
            self.sender.put(["wtype", *down, "-k", KEYSYMS.get(name, name), *up])
            self.reset_word()
            return
        self.sender.put(["wtype", *text_args(ch)])
        if ch.isalpha():
            self.word += ch
        else:
            self.end_word()
        self.update_suggestions()

    def send_key(self, keysym):
        down, up = self.mod_args(("shift",) if self.shift and keysym != "Return" else ())
        self.sender.put(["wtype", *down, "-k", keysym, *up])
        if keysym == "BackSpace" and not self.mods:
            self.word = self.word[:-1]
            self.update_suggestions()
        elif keysym in ("Return", "Tab"):
            self.end_word()
        else:
            self.reset_word()

    # -------------------------------------------------------------- held keys repeat
    def repeat_start(self, _b, e, spec):
        if e.button != 1:
            return False
        self.stop_repeat()
        self.rep_fired = False

        def tick():
            self.rep_fired = True
            self.press(spec)
            self.rep = GLib.timeout_add(55, tick)
            return False
        self.rep = GLib.timeout_add(420, tick)
        return False

    def stop_repeat(self):
        if self.rep:
            GLib.source_remove(self.rep)
            self.rep = None

    # -------------------------------------------------------------- words
    def end_word(self):
        if self.word:
            self.words.learn(self.word)
        self.reset_word()

    def reset_word(self):
        self.word = ""
        self.update_suggestions()

    def update_suggestions(self):
        found = self.words.suggest(self.word) if self.word else []
        for i, b in enumerate(self.sugg_btns):
            b.get_child().set_text(found[i] if i < len(found) else "")
            b.get_child().show()
            b.set_visible(i < len(found))
        self.found = found

    def pick(self, i):
        found = self.found
        if i >= len(found):
            return
        word = found[i]
        backs = [a for _ in range(len(self.word)) for a in ("-k", "BackSpace")]
        self.sender.put(["wtype", *backs, *text_args(word + " ")])
        self.words.learn(word)
        if self.shift and not self.shift_lock:
            self.shift = False
        self.reset_word()
        self.refresh_labels()

    # -------------------------------------------------------------- language
    def update_lang_btn(self):
        b = getattr(self, "lang_btn", None)
        if b is None:
            return
        name = LANGS.get(self.lang, (self.lang.upper(),))[0]
        b.get_child().set_text(f"{name} · {self.kname.upper()}" if self.mode == "dock" else name)
        others = [c for c in installed_langs() if c != self.lang]
        b.set_tooltip_text("Word suggestions in " + name + (
            ". Click for " + ", ".join(LANGS[c][0] for c in others) if others else
            ". For another language install its word list, e.g. sudo apt install wamerican"))

    def next_lang(self):
        langs = installed_langs()
        if not langs:
            return
        i = langs.index(self.lang) if self.lang in langs else -1
        self.lang = langs[(i + 1) % len(langs)]
        self.words.load(self.lang)
        self.reset_word()
        self.update_lang_btn()
        self.save()

    # -------------------------------------------------------------- extras
    def emoji(self):
        self.open_over(["python3", str(SCRIPTS / "palette.py"), "--query", ":"])

    def clipboard(self):
        self.open_over(["python3", str(SCRIPTS / "clipboard.py")])

    def open_over(self, argv):
        """Open another panel, then come back on top of it so you can still type into it."""
        subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def raise_again():
            if self.visible and self.win is not None:
                self.win.hide()
                self.win.show_all()
                self.refresh_labels()
            return False
        GLib.timeout_add(650, raise_again)

    # -------------------------------------------------------------- moving / resizing (floating)
    # The pointer is read from Hyprland (screen coordinates): positions inside the keyboard change
    # as it moves, which made it jump or not move at all.
    def drag_start(self, _w, e):
        if e.button == 1:
            self.drag = (cursor(), self.fx, self.fy, self.fwidth, e.x, e.y)
            log(f"move start: pointer {self.drag[0]}, at {self.fx},{self.fy}")
        return False

    def drag_delta(self, e):
        start = self.drag[0]
        now = cursor() if start else None
        if start and now:
            return now[0] - start[0], now[1] - start[1]
        return e.x - self.drag[4], e.y - self.drag[5]      # no Hyprland: good enough

    def on_move(self, _w, e):
        if not self.drag or not (e.state & Gdk.ModifierType.BUTTON1_MASK) or not GtkLayerShell:
            return False
        dx, dy = self.drag_delta(e)
        sw, sh = self.screen()
        self.moved = getattr(self, "moved", 0) + 1
        if self.moved in (1, 30):
            log(f"moving: {dx},{dy}")
        self.fx = max(0, min(sw - 120, int(self.drag[1] + dx)))
        self.fy = max(0, min(sh - 60, int(self.drag[2] + dy)))
        if not self.drag[0]:
            self.drag = (None, self.fx, self.fy, self.fwidth, self.drag[4], self.drag[5])
        GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.LEFT, self.fx)
        GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.TOP, self.fy)
        return True

    def drag_end(self, *_a):
        if self.drag:
            log(f"move end: at {self.fx},{self.fy} after {getattr(self, 'moved', 0)} steps")
        self.drag = None
        self.moved = 0
        self.save()
        return False

    def apply_place(self):
        sw, sh = self.screen()
        h = self.win.get_allocated_height() if self.win else 300
        self.fx = max(0, min(int(self.fx), sw - 120))
        self.fy = max(0, min(int(self.fy), sh - min(h, sh) if h > 1 else sh - 60))
        if GtkLayerShell and self.win is not None:
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.LEFT, self.fx)
            GtkLayerShell.set_margin(self.win, GtkLayerShell.Edge.TOP, self.fy)
        self.save()

    def next_spot(self):
        """Bottom middle, bottom right, top right, top left, bottom left, and round again."""
        sw, sh = self.screen()
        w, h = self.win.get_allocated_width(), self.win.get_allocated_height()
        pad = 16
        spots = [((sw - w) // 2, sh - h - pad), (sw - w - pad, sh - h - pad), (sw - w - pad, 50),
                 (pad, 50), (pad, sh - h - pad)]
        here = min(range(len(spots)), key=lambda i: abs(spots[i][0] - self.fx) + abs(spots[i][1] - self.fy))
        near = abs(spots[here][0] - self.fx) + abs(spots[here][1] - self.fy) < 40
        self.fx, self.fy = spots[(here + 1) % len(spots)] if near else spots[0]
        self.apply_place()

    def resize_by(self, d):
        sw, _sh = self.screen()
        new = max(420, min(sw - 20, self.fwidth + d))
        if new == self.fwidth:
            return
        old_w, old_h = self.win.get_allocated_width(), self.win.get_allocated_height()
        self.fwidth = new
        self.root.set_size_request(new, -1)
        kh = self.key_height()
        for b, _lb, _s in self.keys:
            b.set_size_request(-1, kh)
        self.win.resize(1, 1)           # let it shrink as well as grow
        # keep it where it is: grow from the middle of its bottom edge
        self.fx -= (new - old_w) // 2
        self.fy -= int((new - old_w) * old_h / max(old_w, 1))
        self.apply_place()

    def on_scroll(self, _w, e):
        d = 0
        if e.direction == Gdk.ScrollDirection.UP:
            d = 0.05
        elif e.direction == Gdk.ScrollDirection.DOWN:
            d = -0.05
        elif e.direction == Gdk.ScrollDirection.SMOOTH:
            d = -0.05 if e.delta_y > 0 else (0.05 if e.delta_y < 0 else 0)
        self.opacity = max(0.35, min(1.0, self.opacity + d))
        self.root.set_opacity(self.opacity)
        self.save()
        return True


DRAG_EVENTS = (Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK | Gdk.EventMask.BUTTON_MOTION_MASK
               | Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
# wtype -k takes key names: the ones a shortcut on a punctuation key needs
KEYSYMS = {" ": "space", ",": "comma", ".": "period", ";": "semicolon", ":": "colon", "!": "exclam",
           "-": "minus", "+": "plus", "=": "equal", "/": "slash", "*": "asterisk", "'": "apostrophe",
           "&": "ampersand", "(": "parenleft", ")": "parenright", "<": "less", ">": "greater",
           "$": "dollar", "_": "underscore", '"': "quotedbl", "@": "at", "#": "numbersign"}


def main():
    # here only when no keyboard is running yet (see _signal_running): become the one that stays
    DAEMON_PID.write_text(str(os.getpid()))
    try:
        GLib.set_prgname("vkbd")
        kb = Keyboard()

        def on_usr1():
            try:
                want = REQUEST.read_text().strip()
            except OSError:
                want = ""
            kb.request(want)
            return True
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, on_usr1)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (Gtk.main_quit(), False)[1])
        if "--daemon" not in sys.argv:
            kb.request(next((a for a in sys.argv[1:] if a in MODES), ""))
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
