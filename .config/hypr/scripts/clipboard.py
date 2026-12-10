#!/usr/bin/env python3
"""clipboard.py - the clipboard history (Super + V): a list on the left, the chosen item large on
the right.

    Type        search
    Tab         next filter: All, Images, Text, Links, Pinned
    ↑ ↓         move              Enter          copy
    Ctrl+Enter  copy and paste into the window you were in
    Ctrl+P      pin / unpin       Ctrl+O         open (image, link)
    Del         remove            Esc            close

History from cliphist; pinned items are kept apart (~/.local/share/akim-dotfiles/clip-pins), so
they stay when the history is cleared. Copy times come from clip-store.sh. Colours follow the
wallpaper.

It stays loaded in the background after the first use (about 40 MB), so Super + V shows and hides
it at once: a second launch only signals the running one (SIGUSR1).
"""

import os
import signal
import sys
from pathlib import Path


def _signal_running():
    """Show / hide the running clipboard, before the slow GTK imports. True when there is one.

    The running one answers by touching clipboard-ack; one that doesn't answer within a second is
    stuck: it is killed and this launch becomes the new one."""
    import time as _t
    run = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
    ack = run / "clipboard-ack"
    try:
        pid = int((run / "clipboard-daemon.pid").read_text().strip())
        if b"clipboard.py" not in Path(f"/proc/{pid}/cmdline").read_bytes():
            return False
        before = ack.stat().st_mtime_ns if ack.exists() else 0
        os.kill(pid, signal.SIGUSR1)
        for _ in range(20):
            _t.sleep(0.05)
            if ack.exists() and ack.stat().st_mtime_ns != before:
                return True
        os.kill(pid, signal.SIGKILL)
    except (OSError, ValueError):
        pass
    return False


def _log_errors():
    """Errors go to ~/.cache/akim-dotfiles/clipboard.log (a key binding has no terminal)."""
    if sys.stderr is None or not sys.stderr.isatty():
        try:
            log = Path.home() / ".cache" / "akim-dotfiles" / "clipboard.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            if log.exists() and log.stat().st_size > 200_000:
                log.unlink()
            sys.stderr = open(log, "a", buffering=1, encoding="utf-8")
        except OSError:
            pass


if __name__ == "__main__" and "--daemon" not in sys.argv and _signal_running():
    sys.exit(0)

import hashlib
import json
import subprocess
import threading
import time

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
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
THUMBS = RUN / "cliphist-thumbs"
PINS = HOME / ".local" / "share" / "akim-dotfiles" / "clip-pins"
TIMES = HOME / ".cache" / "akim-dotfiles" / "clip-times"
PID_FILE = RUN / "overlay-menu.pid"          # shared with the other overlay menus: one at a time
DAEMON_PID = RUN / "clipboard-daemon.pid"   # the clipboard that stays loaded
NERD = '"JetBrainsMono Nerd Font"'
FILTERS = [("all", "All"), ("image", "Images"), ("text", "Text"), ("link", "Links"), ("pin", "Pinned")]
COMMANDS = ("sudo ", "apt ", "git ", "cd ", "ls ", "cat ", "grep ", "tail ", "python3 ", "bash ", "sh ",
            "./", "~/", "systemctl ", "journalctl ", "curl ", "wget ", "pip ", "pipx ", "flatpak ", "hyprctl ",
            "akim-", "rm ", "mv ", "cp ", "mkdir ", "chmod ", "echo ", "export ", "ssh ", "nano ", "vim ")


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
    .backdrop {{ background: rgba(0,0,0,.30); }}
    button {{ background: none; background-image: none; border: none; box-shadow: none; }}
    .panel {{ background: {rgba(b, .88)}; border: 1px solid {rgba(f, .14)}; border-radius: 24px; }}
    .side {{ padding: 16px 10px 12px 16px; border-right: 1px solid {rgba(f, .10)}; }}
    .viewer {{ padding: 18px; }}
    entry {{ background: {rgba(f, .08)}; border: none; box-shadow: none; border-radius: 12px; padding: 7px 12px;
             caret-color: {a}; font-size: 14px; min-height: 22px; }}
    entry selection {{ background: {rgba(a, .45)}; }}
    .chip {{ border-radius: 99px; padding: 3px 11px; background: {rgba(f, .08)}; font-size: 12px; }}
    .chip:hover {{ background: {rgba(f, .15)}; }}
    .chip.on {{ background: {a}; }}
    .chip.on label {{ color: {k}; font-weight: 600; }}
    list, viewport, scrolledwindow {{ background: transparent; border: none; }}
    scrolledwindow undershoot, scrolledwindow overshoot {{ background: none; }}
    row {{ background: transparent; border-radius: 12px; padding: 5px 8px; margin: 1px 4px 1px 0; }}
    row:hover {{ background: {rgba(f, .06)}; }}
    row:selected {{ background: {a}; }}
    row:selected label {{ color: {k}; }}
    .when {{ font-size: 11px; color: {rgba(f, .5)}; margin: 10px 8px 3px; font-weight: 600; }}
    .badge {{ background: {rgba(f, .09)}; border-radius: 6px; min-width: 44px; min-height: 28px;
              font-family: {NERD}; font-size: 11px; font-weight: 700; color: {rgba(f, .8)}; }}
    row:selected .badge {{ background: rgba(0,0,0,.15); }}
    .thumb {{ border-radius: 6px; }}
    .t {{ font-size: 13px; }}
    .mono {{ font-family: {NERD}; font-size: 12.5px; }}
    .ago {{ font-size: 11px; color: {rgba(f, .55)}; }}
    .pinmark {{ font-family: {NERD}; font-size: 12px; color: {a}; }}
    row:selected .pinmark {{ color: {k}; }}
    .preview {{ background: {rgba(f, .05)}; border-radius: 16px; padding: 6px; }}
    textview, textview text {{ background: transparent; font-size: 14px; }}
    textview.mono text {{ font-family: {NERD}; font-size: 13px; }}
    .meta {{ font-size: 12px; color: {rgba(f, .65)}; }}
    .act {{ border-radius: 11px; padding: 7px 13px; background: {rgba(f, .08)}; font-size: 13px; }}
    .act:hover {{ background: {rgba(f, .16)}; }}
    .act.main {{ background: {a}; }}
    .act.main label {{ color: {k}; font-weight: 600; }}
    .act.danger:hover {{ background: rgba(229,72,77,.35); }}
    .keys {{ font-size: 11px; color: {rgba(f, .5)}; }}
    .empty {{ color: {rgba(f, .5)}; font-size: 14px; }}
    """
    prov = Gtk.CssProvider()
    prov.load_from_data(style.encode())
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)


def lab(text="", *classes, xalign=0.0, ellipsize=False):
    w = Gtk.Label(label=text)
    w.set_xalign(xalign)
    if ellipsize:
        w.set_ellipsize(3)
        w.set_max_width_chars(34)
    for c in classes:
        w.get_style_context().add_class(c)
    return w


def cls(w, *names, on=True):
    ctx = w.get_style_context()
    for n in names:
        (ctx.add_class if on else ctx.remove_class)(n)


def ago(ts):
    if not ts:
        return ""
    s = time.time() - ts
    if s < 60:
        return "now"
    if s < 3600:
        return f"{int(s // 60)} min"
    if s < 86400:
        return f"{int(s // 3600)} h"
    if s < 2 * 86400:
        return "yesterday"
    return time.strftime("%d %b", time.localtime(ts))


def kind_of(text):
    t = text.strip()
    if t.startswith(("http://", "https://", "www.")) and " " not in t:
        return "link"
    if "\n" not in t and (t.startswith(COMMANDS) or " | " in t or " && " in t):
        return "command"
    return "text"


def read_times():
    out = {}
    try:
        for line in TIMES.read_text().splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].isdigit():
                out[parts[0]] = int(parts[1])
    except OSError:
        pass
    return out


class Item:
    """One clipboard entry: from cliphist (line = its raw list line) or a pin (path = its file)."""

    def __init__(self, kind, preview, ts, line=None, path=None, info=""):
        self.kind, self.preview, self.ts, self.line, self.path, self.info = kind, preview, ts, line, path, info
        self.pinned = path is not None
        self.full = None                    # full text, read when first shown

    def content(self):
        """The item's bytes."""
        if self.path:
            return Path(self.path).read_bytes()
        return subprocess.run(["cliphist", "decode"], input=self.line, capture_output=True, timeout=5).stdout

    def image_file(self):
        if self.path:
            return self.path
        THUMBS.mkdir(parents=True, exist_ok=True)
        ident = self.line.split(b"\t", 1)[0].decode(errors="replace")
        f = THUMBS / f"{ident}.img"
        if not f.exists() or f.stat().st_size == 0:
            with open(f, "wb") as out:
                subprocess.run(["cliphist", "decode"], input=self.line, stdout=out, timeout=5)
        return str(f)

    def key(self):
        return hashlib.sha1(self.content()).hexdigest()[:16]


def read_history(raw):
    if raw is None:
        if not any(os.access(os.path.join(d, "cliphist"), os.X_OK) for d in os.environ.get("PATH", "").split(":")):
            return [], "cliphist is not installed (sudo apt install cliphist)"
        return [], "Could not read the clipboard"
    times = read_times()
    items = []
    for line in raw.split(b"\n"):
        if b"\t" not in line:
            continue
        ident, content = line.decode("utf-8", errors="replace").split("\t", 1)
        if content.startswith("[[ binary data"):
            items.append(Item("image", "Image", times.get(ident), line=line,
                              info=content.strip("[] ").replace("binary data", "").strip()))
        else:
            items.append(Item(kind_of(content), content, times.get(ident), line=line))
        if len(items) >= 300:
            break
    return items, None


def read_pins():
    items = []
    for meta in sorted(PINS.glob("*.json"), reverse=True):
        try:
            m = json.loads(meta.read_text())
            data = meta.with_suffix(".bin")
            if data.exists():
                items.append(Item(m["kind"], m.get("preview", ""), m.get("time"), path=str(data), info=m.get("info", "")))
        except (OSError, ValueError, KeyError):
            continue
    return items


class Clipboard(Gtk.Window):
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
        self.filter = "all"
        back = Gtk.EventBox()
        cls(back, "backdrop")
        back.connect("button-press-event", lambda *_: (self.close_panel(), True)[1])
        holder = Gtk.EventBox()
        holder.connect("button-press-event", lambda *_: True)
        holder.set_halign(Gtk.Align.CENTER)
        holder.set_valign(Gtk.Align.CENTER)
        panel = Gtk.Box()
        cls(panel, "panel")
        panel.set_size_request(1000, 580)

        # left: search, filters, list
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        cls(side, "side")
        side.set_size_request(400, -1)
        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Search the clipboard")
        self.entry.connect("changed", lambda *_: self.refilter())
        side.pack_start(self.entry, False, False, 0)
        chips = Gtk.Box(spacing=5)
        self.chips = {}
        for key, name in FILTERS:
            b = Gtk.Button()
            b.set_can_focus(False)
            b.add(lab(name, xalign=0.5))
            cls(b, "chip")
            b.connect("clicked", lambda _b, k=key: self.set_filter(k))
            chips.pack_start(b, False, False, 0)
            self.chips[key] = b
        side.pack_start(chips, False, False, 0)
        self.listbox = Gtk.ListBox()
        self.listbox.set_filter_func(self.visible)
        self.listbox.set_header_func(self.header)
        self.listbox.connect("row-selected", lambda _l, r: self.show(r))
        self.listbox.connect("row-activated", lambda _l, r: self.copy(r.item))
        scroll = self.scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.listbox)
        side.pack_start(scroll, True, True, 0)
        side.pack_start(lab("Tab filters · Ctrl+Enter pastes · Ctrl+P pins · Del removes", "keys"), False, False, 0)
        panel.pack_start(side, False, False, 0)

        # right: the chosen item, its details and actions
        view = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        cls(view, "viewer")          # not "view": GTK themes paint that class grey
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(90)
        frame = Gtk.Box()
        cls(frame, "preview")
        self.image = Gtk.Image()
        self.stack.add_named(self.image, "image")
        self.text = Gtk.TextView()
        self.text.set_editable(False)
        self.text.set_cursor_visible(False)
        self.text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.text.set_left_margin(10)
        self.text.set_right_margin(10)
        self.text.set_top_margin(8)
        tscroll = Gtk.ScrolledWindow()
        tscroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        tscroll.add(self.text)
        self.stack.add_named(tscroll, "text")
        self.empty = lab("", "empty", xalign=0.5)
        self.stack.add_named(self.empty, "empty")
        frame.pack_start(self.stack, True, True, 0)
        view.pack_start(frame, True, True, 0)
        self.meta = lab("", "meta")
        view.pack_start(self.meta, False, False, 0)
        acts = Gtk.Box(spacing=6)
        self.btn = {}
        for key, name, extra in (("copy", "Copy", "main"), ("paste", "Paste", ""), ("pin", "Pin", ""),
                                 ("open", "Open", ""), ("ocr", "Copy text", ""), ("delete", "Delete", "danger")):
            b = Gtk.Button()
            b.set_can_focus(False)
            b.label = lab(name, xalign=0.5)
            b.add(b.label)
            cls(b, "act", *([extra] if extra else []))
            b.connect("clicked", lambda _b, k=key: self.action(k))
            acts.pack_start(b, False, False, 0)
            self.btn[key] = b
        view.pack_start(acts, False, False, 0)
        panel.pack_start(view, True, True, 0)

        holder.add(panel)
        back.add(holder)
        self.add(back)
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", Gtk.main_quit)
        # a Stack only switches to a page that is visible: show its pages before the first item is shown
        self.stack.show_all()
        self.sig = None
        self.open = False

    # ------------------------------------------------------------------ show / hide
    def open_panel(self):
        """Show it with the history as it is now, on All with an empty search."""
        claim_pid()
        self.open = True
        self.entry.set_text("")
        self.load()
        self.filter = None
        self.set_filter("all")
        rows = self.rows()
        if rows:
            self.listbox.select_row(rows[0])
        self.show_all()
        self.show(self.listbox.get_selected_row())   # also hides the buttons that don't apply
        self.scroll.get_vadjustment().set_value(0)
        self.present()
        self.entry.grab_focus()

    def close_panel(self):
        self.hide()
        self.open = False
        release_pid()

    def toggle(self):
        if self.open:
            self.close_panel()
        else:
            self.open_panel()
        return True

    # ------------------------------------------------------------------ data
    def load(self, force=False):
        try:
            raw = subprocess.run(["cliphist", "list"], capture_output=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            raw = None
        pins = sorted(p.name for p in PINS.glob("*.json")) if PINS.exists() else []
        sig = hashlib.sha1((raw or b"-") + "\n".join(pins).encode()).hexdigest()
        if sig == self.sig and not force:
            for r in self.listbox.get_children():        # nothing new: only the "N min" labels move on
                if r.ago is not None:
                    r.ago.set_text(ago(r.item.ts))
            self.listbox.invalidate_headers()
            return
        self.sig = sig
        for r in self.listbox.get_children():
            self.listbox.remove(r)
        history, error = read_history(raw)
        self.error = error
        items = read_pins() + history
        self.add_rows(items[:60], 40)
        if len(items) > 60:                              # the rest once it is on screen
            GLib.idle_add(self.add_rows, items[60:], 0)

    def add_rows(self, items, thumbs):
        rows = [self.row(item) for item in items]
        for r in rows:
            self.listbox.add(r)
            r.show_all()
        imgs = [r for r in rows if r.item.kind == "image"][:thumbs]
        if imgs:
            threading.Thread(target=self.load_thumbs, args=(imgs,), daemon=True).start()
        return False

    def row(self, item):
        row = Gtk.ListBoxRow()
        row.item = item
        box = Gtk.Box(spacing=10)
        if item.kind == "image":
            badge = Gtk.Image.new_from_icon_name("image-x-generic", Gtk.IconSize.DND)
            badge.set_size_request(44, 28)
            cls(badge, "thumb")
            row.thumb = badge
            title = "Image" + (f" · {item.info.split()[-1]}" if item.info else "")
        else:
            badge = lab({"link": "URL", "command": "$_", "text": "Aa"}[item.kind], "badge", xalign=0.5)
            title = " ".join(item.preview.split())[:120]
        box.pack_start(badge, False, False, 0)
        t = lab(title, "t", *(["mono"] if item.kind == "command" else []), ellipsize=True)
        box.pack_start(t, True, True, 0)
        row.ago = None
        if item.pinned:
            box.pack_end(lab("\U000f0403", "pinmark"), False, False, 0)
        else:
            row.ago = lab(ago(item.ts), "ago")
            box.pack_end(row.ago, False, False, 0)
        row.add(box)
        return row

    def load_thumbs(self, rows):
        for r in rows:
            try:
                path = r.item.image_file()
                GLib.idle_add(self.set_thumb, r, path)
            except Exception as e:
                sys.stderr.write(f"clipboard: thumbnail: {e!r}\n")

    def set_thumb(self, row, path):
        try:
            row.thumb.set_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(path, 44, 28, True))
        except GLib.Error:
            pass
        return False

    # ------------------------------------------------------------------ list
    def visible(self, row):
        it = row.item
        if self.filter == "pin" and not it.pinned:
            return False
        if self.filter == "image" and it.kind != "image":
            return False
        if self.filter == "text" and it.kind not in ("text", "command"):
            return False
        if self.filter == "link" and it.kind != "link":
            return False
        q = self.entry.get_text().lower().strip()
        return not q or q in (("image " if it.kind == "image" else "") + it.preview.lower())

    def header(self, row, before):
        def group(r):
            if r.item.pinned:
                return "Pinned"
            ts = r.item.ts
            if not ts:
                return "Earlier"
            day = time.localtime(ts)[:3]
            return "Today" if day == time.localtime()[:3] else "Earlier"
        g = group(row)
        if before is None or group(before) != g:
            row.set_header(lab(g, "when"))
        else:
            row.set_header(None)

    def rows(self):
        return [r for r in self.listbox.get_children() if r.get_child_visible()]

    def refilter(self):
        self.listbox.invalidate_filter()
        self.listbox.invalidate_headers()
        rows = self.rows()
        sel = self.listbox.get_selected_row()
        if rows and (sel is None or sel not in rows):
            self.listbox.select_row(rows[0])
        elif not rows:
            self.listbox.unselect_all()
            self.show(None)

    def set_filter(self, key):
        self.filter = key
        for k, b in self.chips.items():
            cls(b, "on", on=k == key)
        self.refilter()

    def move(self, step):
        rows = self.rows()
        if not rows:
            return
        cur = self.listbox.get_selected_row()
        i = rows.index(cur) if cur in rows else -1
        r = rows[max(0, min(len(rows) - 1, i + step))]
        self.listbox.select_row(r)
        r.grab_focus()
        self.entry.grab_focus_without_selecting()

    # ------------------------------------------------------------------ preview
    def show(self, row):
        for b in self.btn.values():
            b.set_sensitive(row is not None)
        if row is None:
            self.empty.set_text(self.error or ("Nothing pinned yet: Ctrl+P pins an item" if self.filter == "pin"
                                               else "Nothing here" if self.listbox.get_children()
                                               else "The clipboard is empty"))
            self.stack.set_visible_child_name("empty")
            self.meta.set_text("")
            return
        it = row.item
        self.btn["pin"].label.set_text("Unpin" if it.pinned else "Pin")
        self.btn["open"].set_visible(it.kind in ("image", "link"))
        self.btn["ocr"].set_visible(it.kind == "image")
        when = ago(it.ts)
        if when:
            when = f"copied {when}" + (" ago" if when.endswith(("min", " h")) else "")
        if it.kind == "image":
            try:
                pix = GdkPixbuf.Pixbuf.new_from_file(it.image_file())
                w, h = pix.get_width(), pix.get_height()
                f = min(540 / w, 400 / h, 1.0)
                self.image.set_from_pixbuf(pix.scale_simple(max(1, int(w * f)), max(1, int(h * f)),
                                                            GdkPixbuf.InterpType.BILINEAR))
                info = f"{w} × {h}"
            except (GLib.Error, OSError, subprocess.SubprocessError):
                self.image.set_from_icon_name("image-x-generic", Gtk.IconSize.DIALOG)
                info = it.info
            self.stack.set_visible_child_name("image")
            self.meta.set_text(" · ".join(x for x in ("Image", info, when, "pinned" if it.pinned else "") if x))
            return
        if it.full is None:
            try:
                it.full = it.content().decode("utf-8", errors="replace")
            except (OSError, subprocess.SubprocessError):
                it.full = it.preview
        buf = self.text.get_buffer()
        buf.set_text(it.full[:20000])
        cls(self.text, "mono", on=it.kind == "command")
        self.stack.set_visible_child_name("text")
        lines = it.full.count("\n") + 1
        kind = {"link": "Link", "command": "Command", "text": "Text"}[it.kind]
        size = f"{len(it.full)} characters" + (f", {lines} lines" if lines > 1 else "")
        self.meta.set_text(" · ".join(x for x in (kind, size, when, "pinned" if it.pinned else "") if x))

    # ------------------------------------------------------------------ actions
    def selected(self):
        r = self.listbox.get_selected_row()
        return r.item if r else None

    def copy(self, it, then=None):
        if not it:
            return
        self.close_panel()
        try:
            data = it.content()
            p = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, start_new_session=True)
            p.communicate(data, timeout=5)
        except (OSError, subprocess.SubprocessError):
            pass
        if then:
            subprocess.Popen(["sh", "-c", then], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def action(self, key):
        it = self.selected()
        if not it:
            return
        if key == "copy":
            self.copy(it)
        elif key == "paste":
            # the window you were in gets Ctrl+V (Ctrl+Shift+V in a terminal)
            paste = ('sleep 0.25; c=$(hyprctl activewindow -j | python3 -c "import sys,json;'
                     'print(json.load(sys.stdin).get(\'class\',\'\'))" 2>/dev/null); '
                     'case "$c" in kitty|*term*|*Term*|foot|Alacritty) m="CTRL SHIFT";; *) m=CTRL;; esac; '
                     'hyprctl dispatch sendshortcut "$m, V, activewindow" >/dev/null')
            self.copy(it, then=paste)
        elif key == "pin":
            self.toggle_pin(it)
        elif key == "open":
            target = it.image_file() if it.kind == "image" else it.preview.strip()
            if target.startswith("www."):
                target = "https://" + target
            subprocess.Popen(["xdg-open", target], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.close_panel()
        elif key == "ocr":
            subprocess.Popen(["bash", str(SCRIPTS / "screenshot.sh"), "text-file", it.image_file()],
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.close_panel()
        elif key == "delete":
            self.delete(it)

    def toggle_pin(self, it):
        if it.pinned:
            for f in (Path(it.path), Path(it.path).with_suffix(".json")):
                f.unlink(missing_ok=True)
        else:
            try:
                data = it.content()
                PINS.mkdir(parents=True, exist_ok=True)
                name = f"{int(time.time() * 1000)}-{hashlib.sha1(data).hexdigest()[:8]}"
                (PINS / f"{name}.bin").write_bytes(data)
                (PINS / f"{name}.json").write_text(json.dumps({"kind": it.kind, "preview": it.preview[:300],
                                                               "time": it.ts or int(time.time()), "info": it.info}))
            except (OSError, subprocess.SubprocessError):
                return
        keep = self.filter
        self.load(force=True)
        self.filter = None
        self.set_filter(keep)

    def delete(self, it):
        if it.pinned:
            self.toggle_pin(it)
            return
        subprocess.run(["cliphist", "delete"], input=it.line, timeout=5)
        rows = self.rows()
        cur = self.listbox.get_selected_row()
        i = rows.index(cur) if cur in rows else 0
        self.listbox.remove(cur)
        rows = self.rows()
        if rows:
            self.listbox.select_row(rows[min(i, len(rows) - 1)])
        else:
            self.show(None)

    def on_key(self, _w, e):
        k, ctrl = e.keyval, bool(e.state & Gdk.ModifierType.CONTROL_MASK)
        if k == Gdk.KEY_Escape:
            self.close_panel()
        elif k in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
            keys = [f[0] for f in FILTERS]
            step = -1 if k == Gdk.KEY_ISO_Left_Tab else 1
            self.set_filter(keys[(keys.index(self.filter) + step) % len(keys)])
        elif k in (Gdk.KEY_Down, Gdk.KEY_Up, Gdk.KEY_Page_Down, Gdk.KEY_Page_Up):
            self.move({Gdk.KEY_Down: 1, Gdk.KEY_Up: -1, Gdk.KEY_Page_Down: 8, Gdk.KEY_Page_Up: -8}[k])
        elif k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.action("paste" if ctrl else "copy")
        elif ctrl and k in (Gdk.KEY_p, Gdk.KEY_P):
            self.action("pin")
        elif ctrl and k in (Gdk.KEY_o, Gdk.KEY_O):
            self.action("open")
        elif k == Gdk.KEY_Delete:
            self.action("delete")
        else:
            return False
        return True


def claim_pid():
    """Be the open overlay menu: close another one first (one at a time)."""
    try:
        other = int(PID_FILE.read_text().strip())
        if other != os.getpid():
            os.kill(other, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    PID_FILE.write_text(str(os.getpid()))


def release_pid():
    try:
        if PID_FILE.read_text().strip() == str(os.getpid()):
            PID_FILE.unlink()
    except OSError:
        pass


def main():
    # here only when no clipboard is running yet (see _signal_running): become the one that stays
    _log_errors()
    DAEMON_PID.write_text(str(os.getpid()))
    win = None
    try:
        css()
        win = Clipboard()

        def on_term():
            # another overlay menu asks the open clipboard to close: hide it. Otherwise quit.
            if win.open:
                win.close_panel()
                return True
            Gtk.main_quit()
            return False
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, on_term)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (Gtk.main_quit(), False)[1])
        def on_usr1():
            try:
                (RUN / "clipboard-ack").touch()
            except OSError:
                pass
            return win.toggle()
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, on_usr1)
        if "--daemon" not in sys.argv:
            win.open_panel()
        Gtk.main()
    finally:
        release_pid()
        try:
            if DAEMON_PID.read_text().strip() == str(os.getpid()):
                DAEMON_PID.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
