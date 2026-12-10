#!/usr/bin/env python3
"""record-border.py X Y W H - a red frame around the area being recorded, with a timer.

Drawn on a click-through layer-shell overlay, just OUTSIDE the recorded area so it never shows
in the video. A small "● REC 00:12  Stop" pill sits above the area (below it when there's no room); clicking
it stops the recording. Only the pill takes clicks, the rest lets them through.
screenshot.sh starts it with the area from slurp and stops it with the recording.
"""
import os
import subprocess
import math
import sys
import time

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk   # noqa: E402
import cairo                                # noqa: E402

try:
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GtkLayerShell  # noqa: E402
except (ImportError, ValueError):
    sys.exit(0)

RED = (1.0, 0.2, 0.4)
GAP = 3          # px between the recorded area and the frame
LINE = 3


def main():
    try:
        x, y, w, h = (int(float(v)) for v in sys.argv[1:5])
    except (ValueError, IndexError):
        return 0
    win = Gtk.Window()
    win.set_app_paintable(True)
    if win.get_screen().get_rgba_visual():
        win.set_visual(win.get_screen().get_rgba_visual())
    GtkLayerShell.init_for_window(win)
    GtkLayerShell.set_namespace(win, "record-border")
    GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
    GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.NONE)
    GtkLayerShell.set_exclusive_zone(win, -1)
    for e in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
        GtkLayerShell.set_anchor(win, e, True)
    started = time.monotonic()
    o = GAP + LINE / 2
    pw, ph = 168, 26
    px = int(x - o)
    py = int(y - o - ph - 6 if y - o - ph - 6 > 0 else y + h + o + 6)

    def draw(_w, cr):
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.set_source_rgba(*RED, 0.95)
        cr.set_line_width(LINE)
        cr.rectangle(x - o, y - o, w + 2 * o, h + 2 * o)
        cr.stroke()
        secs = int(time.monotonic() - started)
        label = f"REC  {secs // 60:02d}:{secs % 60:02d}"
        cr.select_font_face("JetBrainsMono Nerd Font", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(13)
        ext = cr.text_extents(label)
        cr.set_source_rgba(0.06, 0.06, 0.08, 0.85)
        r = ph / 2
        cr.new_sub_path()
        cr.arc(px + r, py + r, r, math.pi / 2, 3 * math.pi / 2)
        cr.arc(px + pw - r, py + r, r, -math.pi / 2, math.pi / 2)
        cr.close_path()
        cr.fill()
        blink = 0.45 + 0.55 * abs(math.sin(time.monotonic() * 2.5))
        cr.set_source_rgba(*RED, blink)
        cr.arc(px + 15, py + ph / 2, 5, 0, 2 * math.pi)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.move_to(px + 27, py + ph / 2 - ext.y_bearing - ext.height / 2)
        cr.show_text(label)
        # the Stop part of the pill
        sx = px + pw - 54
        cr.set_source_rgba(*RED, 0.95)
        cr.new_sub_path()
        cr.arc(sx + 48 - 10, py + ph / 2, 10, -math.pi / 2, math.pi / 2)
        cr.arc(sx + 10, py + ph / 2, 10, math.pi / 2, 3 * math.pi / 2)
        cr.close_path()
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 1)
        cr.set_font_size(12)
        se = cr.text_extents("Stop")
        cr.move_to(sx + 24 - se.width / 2 - se.x_bearing, py + ph / 2 - se.y_bearing - se.height / 2)
        cr.show_text("Stop")
        return False

    def click(_w, e):
        if px <= e.x <= px + pw and py <= e.y <= py + ph:
            subprocess.Popen([os.path.expanduser("~/.config/hypr/scripts/screenshot.sh"), "record"],
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True

    win.connect("draw", draw)
    win.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
    win.connect("button-press-event", click)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    # Click-through except the pill
    win.input_shape_combine_region(cairo.Region(cairo.RectangleInt(px, py, pw, ph)))
    GLib.timeout_add(200, lambda: (win.queue_draw(), True)[1])
    Gtk.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
