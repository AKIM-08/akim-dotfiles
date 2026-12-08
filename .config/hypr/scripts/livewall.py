#!/usr/bin/env python3
"""livewall.py - animated wallpapers (GIF and video) behind the windows.

    livewall.py still <file>     print the path of a still frame (cached JPEG)
    livewall.py play <file>      play it (set-wallpaper.sh runs this after the transition)
    livewall.py stop             back to a still wallpaper
    livewall.py restore          at login: play again what was playing
    livewall.py status           for Settings, as JSON
    livewall.py daemon           (internal) the player; follows the charger

GIFs are played by awww, which animates them itself; videos by mpvpaper. They keep playing
behind full-screen windows. A video bigger than the screen, above 30 fps or not in H.264 is
first copied once (in the background, cached) at the screen's size, 30 fps, H.264: the graphics
chip decodes that almost for free (with its VA-API driver), where a 4K/60 file keeps a CPU core
busy. ~/.cache/live-wallpaper/player.log says what the player did. On battery: pause, show the still frame, or keep playing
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
LOG = STILLS / "player.log"
LIGHT = STILLS / "videos"                       # light copies of heavy videos
SETUP = STILLS / "player-setup"                 # the player setup that stayed light last time
# Ways to run mpv, tried in turn when one keeps a CPU thread busy; the one that stays light is kept.
SETUPS = [
    ("graphics chip", ["hwdec=auto-safe"]),
    ("processor decoding", ["hwdec=no", "vd-lavc-threads=2"]),
    ("graphics chip, no sync", ["hwdec=auto-safe", "video-sync=desync", "scale=bilinear", "dither=no"]),
]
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


def power_readings():
    """What the kernel says, e.g. "BAT0=Discharging AC=0" (written to the log on every change)."""
    parts = []
    for ps in sorted(Path("/sys/class/power_supply").glob("*")):
        try:
            kind = (ps / "type").read_text().strip()
            if kind == "Battery":
                parts.append(f"{ps.name}={(ps / 'status').read_text().strip()}")
            elif kind == "Mains":
                parts.append(f"{ps.name}={(ps / 'online').read_text().strip()}")
        except OSError:
            continue
    return " ".join(parts)


def on_battery(readings=None) -> bool:
    """On battery when any sign says so: a discharging battery (what btop shows) or a charger
    reported unplugged. A laptop that misreports one of them is still caught by the other."""
    readings = power_readings() if readings is None else readings
    for item in readings.split():
        name, _, value = item.partition("=")
        if value == "Discharging" or value == "0":
            return True
    return False


def log(msg):
    try:
        STILLS.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 300_000:
            LOG.replace(LOG.with_suffix(".old.log"))
        with LOG.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%F %T ") + msg + "\n")
    except OSError:
        pass


def screen_height() -> int:
    try:
        mons = json.loads(subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True,
                                         timeout=3).stdout)
        return max(int(m["height"]) for m in mons) or 1080
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return 1080


def probe(path):
    """(codec, width, height, fps) of the first video stream, or None."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=codec_name,width,height,avg_frame_rate", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=20).stdout
        st = json.loads(out)["streams"][0]
        num, _, den = st.get("avg_frame_rate", "0/1").partition("/")
        fps = float(num) / float(den or 1) if float(den or 1) else 0.0
        return st.get("codec_name", ""), int(st.get("width", 0)), int(st.get("height", 0)), fps
    except (OSError, ValueError, KeyError, IndexError, ZeroDivisionError, subprocess.SubprocessError):
        return None


def light_copy(path, keep_going):
    """The video to play: the file itself when it's already light, else a cached copy at the
    screen's height, <= 30 fps, H.264. Made once with ffmpeg at the lowest priority; keep_going()
    is polled so a newly picked wallpaper cancels it. None when cancelled."""
    p = Path(path)
    info = probe(p)
    if not info:
        log(f"ffprobe couldn't read {p.name}: playing it as it is")
        return str(p)
    codec, w, h, fps = info
    target = screen_height()
    if codec == "h264" and h <= target and fps <= 31:
        return str(p)
    tag = f"{p.resolve()}:{p.stat().st_mtime}:{target}"
    out = LIGHT / f"{p.stem[:40]}-{hashlib.md5(tag.encode()).hexdigest()[:10]}.mp4"
    if out.exists():
        return str(out)
    LIGHT.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + ".part.mp4")
    filters = []
    if h > target:
        filters.append(f"scale=-2:{target}")
    if fps > 31:
        filters.append("fps=30")
    cmd = ["nice", "-n", "19", "ffmpeg", "-v", "error", "-y", "-i", str(p), "-map", "0:v:0", "-map", "0:a:0?",
           *(["-vf", ",".join(filters)] if filters else []), "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)]
    log(f"making a light copy of {p.name} ({codec} {w}x{h} {fps:.0f} fps -> h264 {target}p <=30 fps)")
    notify(f"Preparing {p.name} for smooth playback (once; a still picture shows meanwhile).")
    proc = subprocess.Popen(cmd, stdin=DEVNULL, stdout=DEVNULL, stderr=subprocess.PIPE)
    while proc.poll() is None:
        if not keep_going():
            proc.kill()
            tmp.unlink(missing_ok=True)
            log("light copy cancelled (another wallpaper was picked)")
            return None
        time.sleep(1)
    if proc.returncode == 0 and tmp.exists() and tmp.stat().st_size:
        tmp.replace(out)
        log(f"light copy ready: {out.name} ({out.stat().st_size // 1_000_000} MB)")
        return str(out)
    err = (proc.stderr.read() or b"").decode(errors="replace").strip().splitlines()
    log(f"light copy failed ({err[-1] if err else 'ffmpeg error'}): playing the original")
    tmp.unlink(missing_ok=True)
    return str(p)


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
    signal_all(signal.SIGCONT)                          # a stray mpvpaper (frozen ones too)
    signal_all(signal.SIGTERM)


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


def player_pids():
    """Every mpvpaper of ours (found by the socket in its command line, so a copy it forked or
    re-ran is found too)."""
    out = subprocess.run(["pgrep", "-f", f"input-ipc-server={SOCK}"], capture_output=True, text=True).stdout
    return [int(p) for p in out.split() if p.isdigit() and int(p) != os.getpid()]


def proc_state(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (OSError, IndexError):
        return "?"


def signal_all(sig):
    for pid in player_pids():
        try:
            os.kill(pid, sig)
        except OSError:
            pass


def ipc_get(prop):
    """A property of the running mpv (e.g. hwdec-current), or None."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            s.connect(str(SOCK))
            s.sendall((json.dumps({"command": ["get_property", prop], "request_id": 7}) + "\n").encode())
            buf = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    return None
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    msg = json.loads(line or b"{}")
                    if msg.get("request_id") == 7:
                        return msg.get("data")
    except (OSError, ValueError):
        return None


CLK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def cpu_ticks(pids):
    total = 0
    for pid in pids:
        try:
            f = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            total += int(f[11]) + int(f[12])            # utime + stime
        except (OSError, IndexError, ValueError):
            pass
    return total


def thread_ticks(pids):
    """{tid: (thread name, cpu ticks)} for every thread of the player."""
    out = {}
    for pid in pids:
        for task in Path(f"/proc/{pid}/task").glob("*"):
            try:
                raw = (task / "stat").read_text()
                name = raw[raw.index("(") + 1:raw.rindex(")")]
                f = raw.rsplit(")", 1)[1].split()
                out[task.name] = (name, int(f[11]) + int(f[12]))
            except (OSError, ValueError, IndexError):
                continue
    return out


def busiest(before, after, seconds):
    """'name 98%, name 4%' for the threads that used the most CPU between two snapshots."""
    use = []
    for tid, (name, ticks) in after.items():
        if tid in before:
            use.append(((ticks - before[tid][1]) / CLK / seconds, name))
    use.sort(reverse=True)
    return ", ".join(f"{name} {load:.0%}" for load, name in use[:4] if load >= 0.01) or "none"


CAP = "15%"                                     # of one CPU thread: a healthy player needs 1-7%
_cap = None


def cpu_cap():
    """A command prefix that runs the player in a systemd scope with a CPU limit, or [].

    mpvpaper's own drawing loop sometimes keeps a whole thread busy (seen on Intel graphics with
    every decoder). Drawing a 30 fps video needs a few percent, so a short-period limit leaves the
    video smooth and takes the rest away. The 10 ms period keeps the pauses shorter than a frame."""
    global _cap
    if _cap is None:
        prefix = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
                  "-p", f"CPUQuota={CAP}", "-p", "CPUQuotaPeriodSec=10ms", "--"]
        try:
            ok = subprocess.run([*prefix, "true"], stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL,
                                timeout=10).returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        _cap = prefix if ok else []
        if not ok:
            log("no systemd user session: the player runs without a CPU limit")
    return _cap


def saved_setup():
    try:
        i = int(SETUP.read_text().strip())
        return i if 0 <= i < len(SETUPS) else 0
    except (OSError, ValueError):
        return 0


def awww(path):
    subprocess.run(["awww", "img", str(path), "--transition-type", "none", "--resize", "crop"],
                   stdout=DEVNULL, stderr=DEVNULL, timeout=20)


def daemon():
    try:
        return watch_player()
    except SystemExit:
        raise
    except BaseException:
        import traceback
        log("watcher crashed, stopping the player:\n" + traceback.format_exc())
        signal_all(signal.SIGCONT)
        signal_all(signal.SIGTERM)
        return 1


def watch_player():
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

    frozen = False                     # mpvpaper stopped with SIGSTOP (paused on battery)
    started = 0.0

    def freeze(on):
        """Pause for real: a paused mpvpaper still redraws every frame (a whole CPU thread), a
        stopped process keeps showing the last frame and costs nothing."""
        nonlocal frozen
        pids = player_pids()
        if not pids or frozen == on:
            return
        if on:
            ipc("set_property", "pause", True)             # sound and the video clock stop too
            signal_all(signal.SIGSTOP)
            time.sleep(0.3)
            states = {pid: proc_state(pid) for pid in pids}
            frozen = all(st == "T" for st in states.values())
            log(f"paused (on battery): {states}" if frozen else f"pause didn't take: {states}")
        else:
            signal_all(signal.SIGCONT)
            time.sleep(0.2)
            ipc("set_property", "pause", False)
            frozen = False
            log("playing")

    def kill_player():
        nonlocal player, frozen
        signal_all(signal.SIGCONT)                         # a stopped process can't handle SIGTERM
        signal_all(signal.SIGTERM)
        for _ in range(30):
            if not player_pids():
                break
            time.sleep(0.1)
        signal_all(signal.SIGKILL)
        if player:
            try:
                player.wait(1)
            except subprocess.TimeoutExpired:
                pass
        player, frozen = None, False

    def quit_(*_):
        kill_player()
        sys.exit(0)

    signal.signal(signal.SIGTERM, quit_)
    signal.signal(signal.SIGINT, quit_)

    if video and not shutil.which("mpvpaper"):
        notify("Video wallpapers need mpvpaper: Settings → Wallpaper → Animated wallpapers → Install. "
               "Showing a still picture meanwhile.")
        return 0

    def still_chosen():
        try:
            return STATE.read_text(encoding="utf-8").strip() == path
        except OSError:
            return False

    source = path
    if video:
        source = light_copy(path, still_chosen)
        if source is None:
            return 0
    log(f"start (watcher v4): {Path(path).name}" + (f" (playing {Path(source).name})" if source != path else ""))

    restarts = 0
    last_want = None
    busy = 0                           # rounds in a row where the player used too much CPU
    watch = (0, 0.0)                   # (cpu ticks, time) at the last check
    heavy_restarts = []                # times of watchdog restarts (capped)
    too_heavy_until = 0.0              # still picture until then (the player stayed heavy)
    setup = saved_setup()              # index in SETUPS
    tried = 0                          # setups tried since the last light one
    threads = {}                       # per-thread cpu ticks at the last check
    light_since = None                 # when the current player was first seen light
    last_report = 0.0
    while True:
        if not still_chosen():
            log("stop: another wallpaper was chosen")
            break
        cfg = config()
        readings = power_readings()
        battery = on_battery(readings)
        want = cfg["battery"] if battery else "play"
        if time.monotonic() < too_heavy_until:
            want = "still"                     # the player kept eating a CPU thread: rest a while
        if (want, readings) != last_want:
            log(f"{'on battery' if battery else 'charging'} [{readings or 'no power info'}] -> {want}")
            last_want = (want, readings)
        if video:
            alive = bool(player_pids())
            if alive and sound is not None and cfg["sound"] != sound:
                kill_player()                          # sound switched in Settings: restart
                alive = False
            if want == "still":
                if alive:
                    kill_player()                      # awww's still frame shows underneath
            elif not alive:
                if player is not None:                 # it died on its own
                    log(f"mpvpaper exited by itself (code {player.poll()}); restarting")
                    restarts += 1
                    if restarts > 5:
                        notify("The video wallpaper keeps stopping; showing a still picture.")
                        break
                SOCK.unlink(missing_ok=True)
                opts = ["loop-file=inf", *SETUPS[setup][1], "panscan=1.0", "msg-level=all=warn",
                        f"input-ipc-server={SOCK}"]
                if not cfg["sound"]:
                    opts.append("no-audio")
                if want == "pause":
                    opts.append("pause")
                logf = LOG.open("a", encoding="utf-8")     # mpv's warnings (e.g. no hardware decoding)
                player = subprocess.Popen([*cpu_cap(), "mpvpaper", "-o", " ".join(opts), "ALL", source],
                                          stdin=DEVNULL, stdout=logf, stderr=logf)
                logf.close()
                frozen, started = False, time.monotonic()
                busy, watch, threads, light_since = 0, (0, 0.0), {}, None
                log(f"mpvpaper started ({want}, {SETUPS[setup][0]}"
                    + (f", limited to {CAP} of a thread)" if cpu_cap() else ")"))
                sound = cfg["sound"]
            elif want == "pause":
                if time.monotonic() - started > 2:         # its first frame is on screen by now
                    freeze(True)
            elif frozen:
                freeze(False)
            elif shown == "pause":                         # started paused, never frozen yet
                ipc("set_property", "pause", False)
            else:
                # watchdog: a playing 1080p video with hardware decoding costs ~1-3% of a thread;
                # mpv sometimes slips into a mode that keeps a whole thread busy
                pids = player_pids()
                now, ticks, snap = time.monotonic(), cpu_ticks(pids), thread_ticks(pids)
                if watch[1] and now > watch[1]:
                    load = (ticks - watch[0]) / CLK / (now - watch[1])    # 1.0 = one full thread
                    busy = busy + 1 if load > 0.2 else 0
                    if now - last_report > 600 or busy == 1:
                        log(f"playing: {load:.0%} of a CPU thread, decoding: {ipc_get('hwdec-current') or 'software'}, "
                            f"dropped frames: {ipc_get('frame-drop-count')}, "
                            f"busiest threads: {busiest(threads, snap, now - watch[1])}")
                        last_report = now
                    if busy:
                        light_since = None
                    elif light_since is None:
                        light_since = now
                    elif now - light_since > 120 and tried:          # this setup stays light: keep it
                        log(f"'{SETUPS[setup][0]}' stays light ({load:.0%}): keeping it")
                        try:
                            SETUP.write_text(f"{setup}\n")
                        except OSError:
                            pass
                        tried = 0
                    if busy >= 10:                                       # ~30 s
                        heavy_restarts = [t for t in heavy_restarts if now - t < 1800] + [now]
                        kill_player()
                        player = None
                        busy, watch = 0, (0, 0.0)
                        if len(heavy_restarts) <= 3:
                            setup, tried = (setup + 1) % len(SETUPS), tried + 1
                            log(f"player stuck at {load:.0%} of a thread for 30 s: restarting it "
                                f"with '{SETUPS[setup][0]}'")
                        else:
                            log("still heavy after 3 restarts in 30 min: still picture for 30 min")
                            notify("The video wallpaper was using too much CPU. Showing a still picture; "
                                   "the video tries again in 30 minutes.")
                            heavy_restarts, too_heavy_until = [], now + 1800
                        time.sleep(1)
                        continue
                watch, threads = (ticks, now), snap
        elif want != shown:
            # GIF: awww plays it; paused or still means showing the still frame
            awww(path if want == "play" else (still or path))
            log(f"gif: {want}")
        if want != shown and want == "still" and video:
            log("still picture")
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
