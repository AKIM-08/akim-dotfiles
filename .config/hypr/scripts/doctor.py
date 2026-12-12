#!/usr/bin/env python3
"""doctor.py - is everything in place? (Settings -> About -> Help)

    doctor.py check          what is wrong, readable
    doctor.py check --json   the same for Settings: [{id, title, ok, detail, fix}]
    doctor.py fix ID         run the fix of one check (the ones that need no password)
    doctor.py report         one text file with the system, the checks and the logs, copied to the
                             clipboard (and saved as ~/akim-report.txt) to send to whoever helps

A fix is {"label", "cmd", "terminal"}: terminal fixes (they ask for a password, or show progress)
open in kitty; the others run here.
"""

import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
CONFIG = HOME / ".config"
SCRIPTS = Path(__file__).resolve().parent
RUN = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
REPORT = HOME / "akim-report.txt"

# Programs the dotfiles start or call, with their Debian package (Arch: same unless given)
COMMANDS = {
    "kitty": "kitty", "waybar": "waybar", "rofi": "rofi", "swaync": "sway-notification-center",
    "awww": None, "playerctl": "playerctl", "brightnessctl": "brightnessctl", "nmcli": "network-manager",
    "pactl": "pulseaudio-utils", "wpctl": "wireplumber", "hyprlock": "hyprlock", "hypridle": "hypridle",
    "notify-send": "libnotify-bin",
}


def run(cmd, timeout=6):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def repo():
    """The dotfiles folder (akim-update is a link into it)."""
    upd = HOME / ".local" / "bin" / "akim-update"
    try:
        root = Path(os.path.realpath(upd)).parent.parent
        if (root / ".git").exists():
            return root
    except OSError:
        pass
    for p in (HOME / "akim-dotfiles", HOME / "dotfiles", HOME / "Downloads" / "akim-dotfiles"):
        if (p / ".git").exists():
            return p
    return None


def running(pattern):
    try:
        return subprocess.run(["pgrep", "-f", pattern], capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True                 # can't tell: don't report it


def terminal(cmd, hold=True):
    """A command in kitty that says when it is done."""
    return ["kitty", "--hold" if hold else "--detach", "sh", "-c",
            f"{cmd}; echo; echo 'Done: you can close this window.'"]


def result(cid, title, ok, detail="", fix=None):
    return {"id": cid, "title": title, "ok": ok, "detail": detail, "fix": fix}


# ------------------------------------------------------------------------------ the checks
def check_programs():
    missing_pkgs, missing_cmds = [], []
    root = repo()
    apt = shutil.which("dpkg-query") is not None
    if apt and root and (root / "install" / "tools.sh").exists():
        lines = run(["bash", str(root / "install" / "tools.sh")]).splitlines()
        pkgs = [ln.split("|", 1)[0].strip() for ln in lines if "|" in ln]
        if pkgs:
            out = run(["dpkg-query", "-W", "-f=${Package} ${Status}\n"] + pkgs)
            ok = {ln.split()[0] for ln in out.splitlines() if ln.endswith("install ok installed")}
            missing_pkgs = [p for p in pkgs if p not in ok]
    for cmd, pkg in COMMANDS.items():
        if not shutil.which(cmd):
            missing_cmds.append(cmd)
            if apt and pkg and pkg not in missing_pkgs:
                missing_pkgs.append(pkg)
    if not missing_pkgs and not missing_cmds:
        return result("programs", "Programs", True, "Everything the dotfiles use is installed")
    names = sorted(set(missing_pkgs) | set(c for c in missing_cmds if not COMMANDS.get(c)))
    fix = None
    if apt and missing_pkgs:
        fix = {"label": "Install", "terminal": True,
               "cmd": terminal("sudo apt update && sudo apt install -y " + " ".join(map(shlex.quote, missing_pkgs)))}
    elif shutil.which("pacman") and missing_cmds:
        fix = {"label": "Install", "terminal": True,
               "cmd": terminal("sudo pacman -S --needed " + " ".join(map(shlex.quote, missing_cmds)))}
    extra = ""
    if "awww" in missing_cmds:
        extra = " (awww, the wallpaper program, comes with install.sh)"
    return result("programs", "Programs", False, "Missing: " + ", ".join(names) + extra, fix)


def check_files():
    root = repo()
    if not root:
        return result("files", "Dotfiles files", False,
                      "The dotfiles folder wasn't found (akim-update isn't installed): run install.sh again")
    files = run(["git", "-C", str(root), "ls-files", ".config"], timeout=10).splitlines()
    missing = [f for f in files if not (HOME / f).exists() and not (HOME / f).is_symlink()]
    if not missing:
        return result("files", "Dotfiles files", True, f"All {len(files)} files are in place")
    shown = ", ".join(f[len(".config/"):] for f in missing[:4]) + (f" and {len(missing) - 4} more" if len(missing) > 4 else "")
    upd = HOME / ".local" / "bin" / "akim-update"
    return result("files", "Dotfiles files", False, f"{len(missing)} missing: {shown}",
                  {"label": "Update", "terminal": True, "cmd": terminal(shlex.quote(str(upd)))})


def check_executable():
    bad = []
    for d in (CONFIG / "hypr" / "scripts", CONFIG / "waybar" / "scripts", CONFIG / "swaync", CONFIG / "waypaper"):
        for f in list(d.glob("*.sh")) + list(d.glob("*.py")):
            try:
                if f.read_bytes()[:2] == b"#!" and not os.access(f, os.X_OK):
                    bad.append(f)
            except OSError:
                pass
    if not bad:
        return result("exec", "Scripts can run", True)
    return result("exec", "Scripts can run", False,
                  f"{len(bad)} script(s) can't be started: " + ", ".join(f.name for f in bad[:4]),
                  {"label": "Fix", "terminal": False, "cmd": ["chmod", "+x"] + [str(f) for f in bad]})


def check_config():
    if not shutil.which("hyprctl"):
        return result("config", "Hyprland settings", False, "hyprctl not found: is Hyprland running?")
    out = run(["hyprctl", "configerrors"])
    errors = [ln for ln in out.splitlines() if ln.strip() and "no errors" not in ln.lower()]
    if not errors:
        return result("config", "Hyprland settings", True, "No errors")
    first = errors[0]
    fix = None
    m = re.search(r"file (\S+) at line (\d+)", first)
    if m and shutil.which("nano"):
        fix = {"label": "Open", "terminal": True,
               "cmd": ["kitty", "nano", f"+{m.group(2)}", m.group(1)]}
    return result("config", "Hyprland settings", False,
                  f"{len(errors)} error(s): {first[:160]}", fix)


def bar_program():
    try:
        out = run(["python3", str(CONFIG / "waybar" / "scripts" / "layout.py"), "--program"])
        return out or "waybar"
    except Exception:              # noqa: BLE001
        return "waybar"


def check_helpers():
    helpers = [
        ("desktop widgets and pop-ups", "hypr/scripts/desktop-extras.py",
         f"python3 {CONFIG}/hypr/scripts/desktop-extras.py"),
        ("clipboard (Super + V)", "hypr/scripts/clipboard.py", f"python3 {CONFIG}/hypr/scripts/clipboard.py --daemon"),
        ("clipboard history", "wl-paste --type text --watch",
         f"wl-paste --type text --watch {CONFIG}/hypr/scripts/clip-store.sh"),
        ("notifications", "^swaync", f"{CONFIG}/swaync/start.sh"),
        ("wallpaper", "awww-daemon", "awww-daemon"),
    ]
    if shutil.which("udiskie"):
        helpers.append(("USB sticks", "udiskie", "udiskie --tray --no-notify"))
    prog = bar_program()
    if "island" in prog:
        helpers.append(("bar", "hypr/scripts/island.py", f"{CONFIG}/waybar/scripts/launch.sh"))
    else:
        helpers.append(("bar", "^waybar", f"{CONFIG}/waybar/scripts/launch.sh"))
    down = [(name, cmd) for name, pat, cmd in helpers if not running(pat)]
    if not down:
        return result("helpers", "Background helpers", True, "All running")
    script = "; ".join(f"setsid -f {c} >/dev/null 2>&1" for _, c in down)
    return result("helpers", "Background helpers", False, "Not running: " + ", ".join(n for n, _ in down),
                  {"label": "Start", "terminal": False, "cmd": ["sh", "-c", script]})


def check_shortcuts():
    try:
        binds = json.loads(run(["hyprctl", "binds", "-j"]) or "[]")
    except ValueError:
        binds = []
    broken = []
    for b in binds:
        if b.get("dispatcher") != "exec":
            continue
        for tok in shlex.split(b.get("arg", ""), posix=True) if b.get("arg") else []:
            if tok.startswith(("~/", "/home/", str(HOME))) and re.search(r"\.(sh|py)$", tok):
                if not Path(os.path.expanduser(tok)).exists():
                    keys = "+".join(x for x in (mods(b.get("modmask", 0)), b.get("key", "")) if x)
                    broken.append(f"{keys} ({Path(tok).name})")
                break
    if not binds:
        return result("shortcuts", "Shortcuts", True, "Couldn't read them (is Hyprland running?)")
    if not broken:
        return result("shortcuts", "Shortcuts", True, f"{len(binds)} shortcuts, each one starts something")
    upd = HOME / ".local" / "bin" / "akim-update"
    return result("shortcuts", "Shortcuts", False, "Start a missing script: " + ", ".join(broken[:5]),
                  {"label": "Update", "terminal": True, "cmd": terminal(shlex.quote(str(upd)))})


def mods(mask):
    names = [(64, "Super"), (4, "Ctrl"), (8, "Alt"), (1, "Shift")]
    return "+".join(n for bit, n in names if mask & bit)


def check_frozen():
    """A helper that is there but stuck (the clipboard answers a signal within a second)."""
    try:
        pid = int((RUN / "clipboard-daemon.pid").read_text().strip())
        if b"clipboard.py" not in Path(f"/proc/{pid}/cmdline").read_bytes():
            raise ValueError
        state = Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0]
    except (OSError, ValueError, IndexError):
        return result("frozen", "Nothing frozen", True)
    if state in ("T", "t", "Z"):
        return result("frozen", "Nothing frozen", False, "The clipboard is stuck",
                      {"label": "Restart", "terminal": False,
                       "cmd": ["sh", "-c", f"kill -9 {pid}; setsid -f python3 {CONFIG}/hypr/scripts/clipboard.py --daemon"]})
    return result("frozen", "Nothing frozen", True)


def check_disk():
    try:
        st = os.statvfs(HOME)
        free = st.f_bavail * st.f_frsize
    except OSError:
        return result("disk", "Disk space", True)
    gb = free / 1e9
    if gb >= 2:
        return result("disk", "Disk space", True, f"{gb:.0f} GB free")
    return result("disk", "Disk space", False,
                  f"Only {gb:.1f} GB free: the theme, screenshots and updates can fail. Empty the trash or Downloads",
                  {"label": "Open Files", "terminal": False, "cmd": ["xdg-open", str(HOME)]})


CHECKS = [check_programs, check_files, check_executable, check_config, check_helpers, check_shortcuts,
          check_frozen, check_disk]


def all_checks():
    out = []
    for c in CHECKS:
        try:
            out.append(c())
        except Exception as e:     # noqa: BLE001
            out.append(result(c.__name__[6:], c.__name__[6:].capitalize(), False, f"check failed: {e}"))
    return out


# ------------------------------------------------------------------------------ the report
def tail(path, n=60):
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])
    except OSError:
        return None


def report():
    user = os.environ.get("USER") or HOME.name
    parts = []

    def add(title, text):
        if text:
            parts.append(f"===== {title} =====\n{text.rstrip()}\n")

    os_name = ""
    m = re.search(r'^PRETTY_NAME="?([^"\n]+)', tail("/etc/os-release", 50) or "", re.M)
    if m:
        os_name = m.group(1)
    root = repo()
    add("System", "\n".join(x for x in [
        f"date: {time.strftime('%Y-%m-%d %H:%M')}",
        f"os: {os_name}", f"kernel: {run(['uname', '-r'])}",
        f"hyprland: {(run(['hyprctl', 'version']).splitlines() or [''])[0]}",
        "gpu: " + " / ".join(ln.split(': ', 1)[-1] for ln in run(['sh', '-c', 'lspci | grep -iE "vga|3d|display"']).splitlines()),
        f"screens: {run(['sh', '-c', 'hyprctl monitors | grep -E \"^Monitor|@\"'])}",
        f"language: {os.environ.get('LANG', '')}  keyboard: {(run(['hyprctl', 'getoption', 'input:kb_layout']).splitlines() or [''])[0]}",
        f"bar: {bar_program()}",
    ] if x))
    if root:
        add("Dotfiles", "\n".join([
            f"commit: {run(['git', '-C', str(root), 'log', '-1', '--format=%h %s (%cr)'])}",
            "changed by hand: " + (", ".join(run(['git', '-C', str(root), 'status', '--short']).split()[1::2][:20]) or "nothing"),
        ]))
    lines = []
    for r in all_checks():
        lines.append(f"[{'ok' if r['ok'] else '!!'}] {r['title']}: {r['detail']}")
    add("Checks", "\n".join(lines))
    add("Hyprland errors", run(["hyprctl", "configerrors"]))
    for title, path in [("user-settings.hl", CONFIG / "hypr" / "user-settings.hl"),
                        ("user-binds.hl", CONFIG / "hypr" / "user-binds.hl"),
                        ("wallpaper change", HOME / ".cache" / "wallfx" / "last.log"),
                        ("video wallpaper", HOME / ".cache" / "live-wallpaper" / "player.log")]:
        add(title, tail(path, 80))
    for path in sorted(glob.glob(str(HOME / ".cache" / "akim-dotfiles" / "*.log"))):
        add(Path(path).name, tail(path, 60))
    text = "\n".join(parts)
    text = text.replace(str(HOME), "~")
    if len(user) > 2:
        text = re.sub(rf"\b{re.escape(user)}\b", "user", text)
    REPORT.write_text(text, encoding="utf-8")
    copied = False
    if shutil.which("wl-copy"):
        try:
            # wl-copy stays in the background to hold the clipboard: it must not keep our output open,
            # or whoever reads it (Settings, $(...) in the palette) waits for it forever
            copied = subprocess.run(["wl-copy"], input=text, text=True, timeout=5,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
        except (OSError, subprocess.SubprocessError):
            pass
    print(f"{'Copied, and saved' if copied else 'Saved'} as ~/akim-report.txt ({len(text.splitlines())} lines)")
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        res = all_checks()
        if "--json" in sys.argv:
            print(json.dumps(res))
        else:
            for r in res:
                mark = "\033[32m✓\033[0m" if r["ok"] else "\033[33m!\033[0m"
                print(f" {mark} {r['title']}" + (f": {r['detail']}" if r["detail"] else ""))
        return 0 if all(r["ok"] for r in res) else 1
    if cmd == "fix" and len(sys.argv) > 2:
        for r in all_checks():
            if r["id"] == sys.argv[2] and r["fix"]:
                subprocess.Popen(r["fix"]["cmd"], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return 0
        return 1
    if cmd == "report":
        return report()
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
