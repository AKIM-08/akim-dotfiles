#!/usr/bin/env python3
"""livewall.py - animated wallpapers (GIF and video) behind the windows.

    livewall.py still <file>     print the path of a still frame (cached JPEG)
    livewall.py play <file>      play it (set-wallpaper.sh runs this after the transition)
    livewall.py stop             back to a still wallpaper
    livewall.py restore          at login: play again what was playing
    livewall.py status           for Settings, as JSON
    livewall.py daemon           (internal) the player; follows the charger

GIFs are played by awww, which animates them itself; videos by mpvpaper. They keep playing
behind full-screen windows. On battery: pause, show the still frame, or keep playing
(~/.config/hypr/live-wallpaper.json, Settings -> Wallpaper).

current.jpg always points at a still picture (the frame made here), so the theme, the lock
screen, the boot screens and the transitions keep working on a normal image.
"""

import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
HYPR = HOME / ".config" / "hypr"
STATE = HYPR / "live-wallpaper"                 # the animated wallpaper being shown
CONFIG = HYPR / "live-wallpaper.json"
STILLS = HOME / ".cache" / "live-wallpaper"
RUN = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/live-wallpaper-{os.getuid()}")
SOCK = RUN / "live-wallpaper.sock"
PIDFILE = RUN / "live-wallpaper.pid"
VIDEO = {".mp4", ".webm", ".mkv", ".mov", ".m4v"}
GIF = {".gif"}
ANIMATED = VIDEO | GIF
DEFAULTS = {"battery": "pause", "sound": False}
DEVNULL = subprocess.DEVNULL


def is_animated(path) -> bool:
    return Path(path).suffix.lower() in ANIMATED


def kind(path) -> str:
    """'VIDEO', 'GIF' or '' (for the pickers' badges)."""
    ext = Path(path).suffix.lower()
    return "VIDEO" if ext in VIDEO else "GIF" if ext in GIF else ""


def still_for(path):
    """A JPEG of one frame of an animated wallpaper, made once with ffmpeg and cached."""
    p = Path(path)
    try:
        tag = f"{p.resolve()}:{p.stat().st_mtime}"
    except OSError:
        return None
    out = STILLS / f"{p.stem[:40]}-{hashlib.md5(tag.encode()).hexdigest()[:10]}.jpg"
    if out.exists():
        return out
    STILLS.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.jpg")
    seeks = (["-ss", "1"], []) if p.suffix.lower() in VIDEO else ([],)   # 1 s in: past fade-ins
    for seek in seeks:
        try:
            r = subprocess.run(["ffmpeg", "-v", "error", "-y", *seek, "-i", str(p), "-frames:v", "1",
                                "-q:v", "2", str(tmp)], stdout=DEVNULL, stderr=DEVNULL, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            break
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size:
            tmp.replace(out)
            return out
    tmp.unlink(missing_ok=True)
    return None


def current_wallpaper(walls: Path) -> str:
    """The wallpaper the user picked: the animated file when one plays, else current.jpg's target."""
    try:
        f = STATE.read_text(encoding="utf-8").strip()
        if f and Path(f).is_file():
            return f
    except OSError:
        pass
    return os.path.realpath(walls / "current.jpg")


def config() -> dict:
    c = dict(DEFAULTS)
    try:
        c.update(json.loads(CONFIG.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    if c["battery"] not in ("pause", "still", "play"):
        c["battery"] = "pause"
    return c


def on_battery() -> bool:
    base = Path("/sys/class/power_supply")
    try:
        for ps in base.iterdir():
            if (ps / "type").read_text().strip() == "Mains":
                return (ps / "online").read_text().strip() != "1"
        for ps in base.glob("BAT*"):
            return (ps / "status").read_text().strip() == "Discharging"
    except OSError:
        pass
    return False


def notify(text):
    subprocess.run(["notify-send", "-a", "Wallpaper", "Wallpaper", text], stdout=DEVNULL, stderr=DEVNULL)


# ------------------------------------------------------------------ control
def daemon_pid():
    try:
        pid = int(PIDFILE.read_text().strip())
        os.kill(pid, 0)
        if "livewall" in Path(f"/proc/{pid}/cmdline").read_text(errors="replace"):
            return pid
    except (OSError, ValueError):
        pass
    return None


def stop_daemon():
    pid = daemon_pid()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(30):
            if daemon_pid() is None:
                break
            time.sleep(0.1)
    subprocess.run(["pkill", "-f", str(SOCK)], stdout=DEVNULL, stderr=DEVNULL)   # a stray mpvpaper


def play(path):
    path = os.path.realpath(path)
    if not is_animated(path) or not os.path.isfile(path):
        print(f"not an animated wallpaper: {path}", file=sys.stderr)
        return 1
    stop_daemon()
    HYPR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(path + "\n", encoding="utf-8")
    subprocess.Popen([sys.executable, os.path.abspath(__file__), "daemon"], stdin=DEVNULL, stdout=DEVNULL,
                     stderr=DEVNULL, start_new_session=True)
    return 0


def stop():
    STATE.unlink(missing_ok=True)
    stop_daemon()
    return 0


def restore():
    try:
        f = STATE.read_text(encoding="utf-8").strip()
    except OSError:
        return 0
    if f and os.path.isfile(f):
        return play(f)
    STATE.unlink(missing_ok=True)      # the file is gone: awww already shows its still
    return 0


# ------------------------------------------------------------------ player
def ipc(*command):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(str(SOCK))
            s.sendall((json.dumps({"command": list(command)}) + "\n").encode())
        return True
    except OSError:
        return False


def awww(path):
    subprocess.run(["awww", "img", str(path), "--transition-type", "none", "--resize", "crop"],
                   stdout=DEVNULL, stderr=DEVNULL, timeout=20)


def daemon():
    RUN.mkdir(parents=True, exist_ok=True)
    PIDFILE.write_text(f"{os.getpid()}\n")
    try:
        path = STATE.read_text(encoding="utf-8").strip()
    except OSError:
        return 0
    video = Path(path).suffix.lower() in VIDEO
    still = still_for(path)
    player = None
    shown = None                       # "play" / "pause" / "still" as last applied
    sound = None

    def kill_player():
        nonlocal player
        if player and player.poll() is None:
            player.terminate()
            try:
                player.wait(3)
            except subprocess.TimeoutExpired:
                player.kill()
        player = None

    def quit_(*_):
        kill_player()
        sys.exit(0)

    signal.signal(signal.SIGTERM, quit_)
    signal.signal(signal.SIGINT, quit_)

    if video and not shutil.which("mpvpaper"):
        notify("Video wallpapers need mpvpaper: Settings → Wallpaper → Animated wallpapers → Install. "
               "Showing a still picture meanwhile.")
        return 0

    restarts = 0
    while True:
        try:
            if STATE.read_text(encoding="utf-8").strip() != path:
                break                                  # another wallpaper was chosen
        except OSError:
            break
        cfg = config()
        want = cfg["battery"] if on_battery() else "play"
        if video:
            alive = player is not None and player.poll() is None
            if alive and sound is not None and cfg["sound"] != sound:
                kill_player()                          # sound switched in Settings: restart
                alive = False
            if want == "still":
                if alive:
                    kill_player()                      # awww's still frame shows underneath
            elif not alive:
                if player is not None:                 # it died on its own
                    restarts += 1
                    if restarts > 5:
                        notify("The video wallpaper keeps stopping; showing a still picture.")
                        break
                SOCK.unlink(missing_ok=True)
                opts = ["loop-file=inf", "hwdec=auto", "panscan=1.0", "really-quiet",
                        f"input-ipc-server={SOCK}"]
                if not cfg["sound"]:
                    opts.append("no-audio")
                if want == "pause":
                    opts.append("pause")
                player = subprocess.Popen(["mpvpaper", "-o", " ".join(opts), "ALL", path],
                                          stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL)
                sound = cfg["sound"]
            elif want != shown:
                ipc("set_property", "pause", want == "pause")
        elif want != shown:
            # GIF: awww plays it; paused or still means showing the still frame
            awww(path if want == "play" else (still or path))
        shown = want
        time.sleep(3)
    kill_player()
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "still" and len(sys.argv) > 2:
        out = still_for(sys.argv[2])
        if not out:
            print(f"could not read a frame from {sys.argv[2]} (is ffmpeg installed?)", file=sys.stderr)
            return 1
        print(out)
        return 0
    if cmd == "play" and len(sys.argv) > 2:
        return play(sys.argv[2])
    if cmd == "stop":
        return stop()
    if cmd == "restore":
        return restore()
    if cmd == "daemon":
        return daemon()
    if cmd == "status":
        try:
            f = STATE.read_text(encoding="utf-8").strip()
        except OSError:
            f = ""
        print(json.dumps({"file": f, "playing": daemon_pid() is not None, "mpvpaper": bool(shutil.which("mpvpaper")),
                          **config()}))
        return 0
    print(__doc__.strip())
    return 2


if __name__ == "__main__":
    sys.exit(main())
