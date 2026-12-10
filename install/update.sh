#!/usr/bin/env bash
# update.sh (akim-update) - bring the installed dotfiles up to date with GitHub.
#
#   akim-update            pull, copy only the files that changed, restart what needs it
#   akim-update --check    only say whether an update is waiting (nothing is changed)
#   akim-update --dry-run  list the files an update would copy (nothing is changed)
#
# It also updates kitty when it is the official build (install/kitty-latest.sh, kitty-update).
#
# Your settings are never overwritten (theme, bar, shortcuts, apps, lock screen...: the same list
# the installer keeps), and a file removed from the repo is only deleted from ~/.config if you
# never changed it. Packages are not installed here: when the installer itself changed, you are
# told to run ./install.sh again.

set -uo pipefail

SELF=$(readlink -f "${BASH_SOURCE[0]}")
REPO=$(cd "$(dirname "$SELF")/.." && pwd)

# Same list as USER_STATE in install/common.sh: choices made in Settings and your own overrides
USER_STATE=(
    hypr/user-settings.hl hypr/user-apps.hl hypr/user-binds.hl hypr/cursor-theme
    hypr/power-menu-style hypr/wallpaper-transition hypr/wallpaper-picker-style hypr/desktop-extras.json hypr/nightlight hypr/idle.json hypr/boot-screens-auto kitty/opacity.conf hypr/screens.json hypr/overview-style
    hypr/hyprlock/active.conf
    waybar/layout.json
)

if [ -t 1 ]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; D=$'\e[2m'; N=$'\e[0m'; else B= G= Y= R= D= N=; fi
say()  { printf '%s\n' "$*"; }
step() { printf '%s==>%s %s\n' "$B" "$N" "$*"; }
warn() { printf '%s!%s %s\n' "$Y" "$N" "$*"; }
die()  { printf '%sx%s %s\n' "$R" "$N" "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] && die "Run akim-update as your normal user, not with sudo."
cd "$REPO" || die "Can't open $REPO"
git rev-parse --git-dir >/dev/null 2>&1 || die "$REPO is not a git clone of akim-dotfiles."

# Offer the short command: ~/.local/bin/akim-update -> this script
link="$HOME/.local/bin/akim-update"
if [ "$(readlink -f "$link" 2>/dev/null)" != "$SELF" ]; then
    mkdir -p "$HOME/.local/bin" && ln -sf "$SELF" "$link" 2>/dev/null
fi
[ -e "$HOME/.local/bin/kitty-update" ] || ln -sf "$REPO/install/kitty-latest.sh" "$HOME/.local/bin/kitty-update" 2>/dev/null

# kitty's official build (install/kitty-latest.sh) isn't updated by apt: update it here too
update_kitty() {
    [ -x "$HOME/.local/kitty.app/bin/kitty" ] || return 0
    [ -f "$REPO/install/kitty-latest.sh" ] || return 0
    bash "$REPO/install/kitty-latest.sh" --update --quiet || warn "kitty update failed (try: kitty-update)"
}

# Packages added to the installer after some people installed: offered here so they don't have to
# run the whole installer again (asks before using sudo; never silently).
# Video decoding on the graphics chip (VA-API) for this computer's GPU: video wallpapers, browsers
va_driver() {
    local v
    for v in /sys/class/drm/card*/device/vendor; do
        case "$(cat "$v" 2>/dev/null)" in
            0x8086) echo "intel-media-va-driver|Intel graphics decode videos (video wallpapers, browsers) with it, not the CPU"
                    echo "i965-va-driver|older Intel graphics (up to 2017) record the screen with it instead of the CPU"; return ;;
            0x1002) echo "mesa-va-drivers|AMD graphics decode videos (video wallpapers, browsers) with it, not the CPU"; return ;;
        esac
    done
}

check_packages() {
    command -v dpkg >/dev/null || return 0
    local pkg why missing=() reasons=()
    while IFS='|' read -r pkg why; do
        dpkg -s "$pkg" 2>/dev/null | grep -q '^Status: install ok installed' && continue
        # not in this system's repositories: skip it (one unknown name would fail the whole install)
        apt-cache policy "$pkg" 2>/dev/null | grep -q 'Candidate: [^(]' || continue
        missing+=("$pkg"); reasons+=("$why")
    done < <(bash "$REPO/install/tools.sh"; va_driver)
    [ ${#missing[@]} -gt 0 ] || return 0
    warn "New or missing tools for the dotfiles' features:"
    for i in "${!missing[@]}"; do say "  ${missing[$i]}: ${reasons[$i]}"; done
    if [ -t 0 ]; then
        printf '  Install now? It asks for your password. [Y/n] '
        read -r answer
        case "$answer" in [nN]*) ;; *)
            if sudo apt-get install -y "${missing[@]}" >/dev/null; then
                case " ${missing[*]} " in *" libspa-0.2-bluetooth "*)
                    systemctl --user restart wireplumber pipewire pipewire-pulse 2>/dev/null ;; esac
                say "  ${G}Installed.${N} Log out and back in if something still looks off."
            else
                warn "Install failed (no internet?). Try: sudo apt install ${missing[*]}"
            fi
            return 0 ;;
        esac
    fi
    say "  To install: sudo apt install ${missing[*]}"
}

# VMware Workstation closes when you click into a VM under Hyprland (an XKEYBOARD error from
# XWayland). install/vmware-fix.sh fixes it for VMware only; offered once when VMware is installed.
check_vmware() {
    ln -sf "$REPO/install/vmware-fix.sh" "$HOME/.local/bin/vmware-fix" 2>/dev/null
    [ -x /usr/bin/vmware ] || return 0
    [ -f "$HOME/.local/lib/vmware-xkb-fix.so" ] && return 0
    local asked="$HOME/.cache/akim-dotfiles/vmware-fix-asked"
    [ -f "$asked" ] && return 0
    warn "VMware Workstation is installed: under Hyprland it closes when you click into a VM."
    if [ -t 0 ]; then
        printf '  Set up the fix now? (no password needed) [Y/n] '
        read -r answer
        mkdir -p "${asked%/*}" && touch "$asked"
        case "$answer" in [nN]*) say "  Later: vmware-fix" ;; *) bash "$REPO/install/vmware-fix.sh" install | sed 's/^/  /' ;; esac
        return 0
    fi
    say "  To fix it: vmware-fix"
}

# Older installers set WaylandEnable=false in GDM, which hides Hyprland from the login screen's
# session menu. Offer to undo it (needs the password, so it asks first; never silently).
check_gdm() {
    local bad=() f
    for f in /etc/gdm3/daemon.conf /etc/gdm3/custom.conf; do
        [ -f "$f" ] && grep -q '^WaylandEnable=false' "$f" && bad+=("$f")
    done
    [ ${#bad[@]} -gt 0 ] || return 0
    warn "The login screen hides Hyprland (WaylandEnable=false in ${bad[*]}), set by an older installer."
    if [ -t 0 ]; then
        printf '  Fix it now? It asks for your password. [Y/n] '
        read -r answer
        case "$answer" in [nN]*) ;; *)
            sudo sed -i 's/^WaylandEnable=false/#WaylandEnable=false/' "${bad[@]}" \
                && say "  ${G}Fixed:${N} Hyprland shows in the session menu after the next restart."
            return 0 ;;
        esac
    fi
    say "  To fix it: sudo sed -i 's/^WaylandEnable=false/#WaylandEnable=false/' ${bad[*]}"
}

# --------------------------------------------------------------------------- phase 1: pull
if [ "${1:-}" != "--apply" ]; then
    mode="${1:-}"
    step "Checking GitHub..."
    git fetch --quiet origin || die "Couldn't reach GitHub (no internet?)."
    branch=$(git rev-parse --abbrev-ref HEAD)
    upstream=$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null) || upstream="origin/$branch"
    behind=$(git rev-list --count "HEAD..$upstream" 2>/dev/null || echo 0)
    if [ "$behind" -eq 0 ]; then
        say "${G}Dotfiles already up to date.${N}"
        [ "$mode" = "--check" ] || [ "$mode" = "--dry-run" ] || { update_kitty; check_gdm; check_packages; check_vmware; }
        exit 0
    fi
    say "$behind new change(s):"
    git --no-pager log --format="  ${D}·${N} %s" "HEAD..$upstream" | head -15
    [ "$mode" = "--check" ] && exit 0
    if [ "$mode" = "--dry-run" ]; then
        step "Files an update would copy:"
        git --no-pager diff --name-status "HEAD" "$upstream" | sed 's/^/  /'
        exit 0
    fi

    old=$(git rev-parse HEAD)
    if ! git merge --ff-only --quiet "$upstream" 2>/dev/null; then
        die "Your copy of the repo has its own changes, so it can't be updated automatically.
  See them with:   cd $REPO && git status
  Keep a copy and update:   git stash && akim-update"
    fi
    # The pull may have changed this very script: carry on with the new version
    exec bash "$REPO/install/update.sh" --apply "$old"
fi

# --------------------------------------------------------------------------- phase 2: apply
old="$2"
new=$(git rev-parse HEAD)

is_state() {
    local f
    for f in "${USER_STATE[@]}"; do [ "$1" = "$f" ] && return 0; done
    return 1
}

pictures=$(xdg-user-dir PICTURES 2>/dev/null)
{ [ -n "$pictures" ] && [ "$pictures" != "$HOME" ]; } || pictures="$HOME/Pictures"

# Where a repo file lives once installed (empty: not copied)
target_of() {
    case "$1" in
        .config/*)            printf '%s' "$HOME/$1" ;;
        .zshrc)               printf '%s' "$HOME/.zshrc" ;;
        omz-custom/themes/*)  [ -d "$HOME/.oh-my-zsh/themes" ] && printf '%s' "$HOME/.oh-my-zsh/themes/${1##*/}" ;;
        wallpapers/*)         printf '%s' "$pictures/wallpapers/${1##*/}" ;;
    esac
}

TILDE="~"
copied=() skipped=() removed=() kept=() installer=false
while IFS=$'\t' read -r status path rest; do
    # Renames come as R100<TAB>old<TAB>new: treat as delete old + add new
    if [[ "$status" == R* ]]; then
        changes=("D	$path" "A	$rest")
    else
        changes=("$status	$path")
    fi
    for c in "${changes[@]}"; do
        st=${c%%	*}; f=${c#*	}
        case "$f" in install/update.sh|install/rollback.sh|install/kitty-latest.sh) continue ;; install/*|install.sh) installer=true; continue ;; esac
        dest=$(target_of "$f")
        [ -n "$dest" ] || continue
        rel=${f#.config/}
        if [[ "$f" == .config/* ]] && is_state "$rel" && [ -e "$dest" ]; then
            skipped+=("$rel"); continue
        fi
        if [ -L "$dest" ]; then                 # a link made by the theme (cava, cpmenu...): leave it
            skipped+=("${dest/#$HOME/$TILDE}"); continue
        fi
        if [ "$st" = D ]; then
            [ -f "$dest" ] || continue
            if git show "$old:$f" 2>/dev/null | cmp -s - "$dest"; then
                rm -f "$dest"
                removed+=("${dest/#$HOME/$TILDE}")
            else
                kept+=("${dest/#$HOME/$TILDE}")
            fi
        else
            mkdir -p "$(dirname "$dest")"
            cp "$f" "$dest" || { warn "Couldn't copy $f"; continue; }
            case "$dest" in *.sh|*.py) chmod +x "$dest" ;; esac
            copied+=("$f")
        fi
    done
done < <(git diff --name-status -M "$old" "$new")

# Files of the repo that never arrived (an update that was cut short, or skipped): copied too
missing=()
while IFS= read -r f; do
    dest=$(target_of "$f")
    [ -n "$dest" ] && [ ! -e "$dest" ] && [ ! -L "$dest" ] || continue
    is_state "${f#.config/}" && continue
    mkdir -p "$(dirname "$dest")"
    cp "$f" "$dest" || continue
    case "$dest" in *.sh|*.py) chmod +x "$dest" ;; esac
    missing+=("$f")
done < <(git ls-files .config)

step "Updated ${#copied[@]} file(s)"
for f in "${copied[@]}"; do say "  ${D}·${N} $f"; done
for f in "${missing[@]}"; do say "  ${D}· was missing:${N} $f"; done
for f in "${removed[@]}"; do say "  ${D}· removed${N} $f"; done
for f in "${skipped[@]}"; do say "  ${D}· kept your${N} $f"; done
for f in "${kept[@]}"; do warn "$f is gone from the repo but you changed it, so it was kept"; done

changed() { local p; for p in "${copied[@]}" "${removed[@]}" "${missing[@]}"; do [[ "$p" == *$1* ]] && return 0; done; return 1; }

# --------------------------------------------------------------------------- restart what needs it
running() { pgrep -f "$1" >/dev/null 2>&1; }
restarted=()

# The same fix-ups the installer does after copying
for f in "$HOME/.config/waypaper/config.ini" "$HOME/.config/swappy/config"; do
    [ -f "$f" ] && sed -i -e "s|~/Pictures|$pictures|g" -e "s|\$HOME/Pictures|$pictures|g" "$f"
done
touch "$HOME/.config/hypr/user-settings.hl" "$HOME/.config/hypr/user-apps.hl" "$HOME/.config/hypr/user-binds.hl"
python3 "$HOME/.config/hypr/scripts/apply-papirus-color.py" >/dev/null 2>&1 &

if [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
    if changed waybar/ || changed scripts/island.py; then
        python3 "$HOME/.config/waybar/scripts/layout.py" >/dev/null 2>&1
        setsid -f "$HOME/.config/waybar/scripts/launch.sh" >/dev/null 2>&1
        restarted+=("bar")
    fi
    if changed swaync/; then
        swaync-client -R >/dev/null 2>&1; swaync-client -rs >/dev/null 2>&1
        restarted+=("notifications")
    fi
    if changed scripts/livewall.py; then
        python3 "$HOME/.config/hypr/scripts/livewall.py" restore >/dev/null 2>&1   # running player gets the new code
    fi
    if changed scripts/clip-store.sh; then
        # the clipboard watchers started at login get the new store script (copy times, no passwords)
        pkill -f "wl-paste --type (text|image) --watch" 2>/dev/null
        chmod +x "$HOME/.config/hypr/scripts/clip-store.sh"
        for t in text image; do
            setsid -f wl-paste --type "$t" --watch "$HOME/.config/hypr/scripts/clip-store.sh" >/dev/null 2>&1
        done
        restarted+=("clipboard")
    fi
    if changed .config/udiskie/config.yml || pgrep -af "udiskie" | grep -qv -- "--no-notify"; then
        # USB sticks: restart udiskie so its own pop-ups stop (desktop-extras shows the pill)
        if pgrep -x udiskie >/dev/null && command -v udiskie >/dev/null; then
            pkill -x udiskie 2>/dev/null
            sleep 0.3
            setsid -f udiskie --tray --no-notify >/dev/null 2>&1
        fi
    fi
    if changed scripts/sysmon.py; then
        # the monitor stays loaded: start the new version (hidden)
        pkill -INT -f "scripts/sysmon.py" 2>/dev/null
        sleep 0.3
        setsid -f python3 "$HOME/.config/hypr/scripts/sysmon.py" --daemon >/dev/null 2>&1
    fi
    if changed scripts/vkbd.py; then
        # the on-screen keyboard stays loaded: start the new version (hidden)
        pkill -INT -f "scripts/vkbd.py" 2>/dev/null
        sleep 0.3
        setsid -f python3 "$HOME/.config/hypr/scripts/vkbd.py" --daemon >/dev/null 2>&1
    fi
    if changed scripts/clipboard.py; then
        # the clipboard stays loaded: start the new version (hidden) instead of keeping the old one
        pkill -INT -f "scripts/clipboard.py" 2>/dev/null     # INT quits even when it is open
        sleep 0.3
        pkill -KILL -f "scripts/clipboard.py" 2>/dev/null    # one that was stuck
        setsid -f python3 "$HOME/.config/hypr/scripts/clipboard.py" --daemon >/dev/null 2>&1
    fi
    if changed scripts/theme-mode.sh || changed scripts/suntimes.py; then
        # start the sunset / sunrise watcher now instead of at the next login (it exits if the
        # schedule is off, and only one runs at a time)
        chmod +x "$HOME/.config/hypr/scripts/theme-mode.sh"
        setsid -f "$HOME/.config/hypr/scripts/theme-mode.sh" watch >/dev/null 2>&1
    fi
    if changed scripts/idle.py; then
        python3 "$HOME/.config/hypr/scripts/idle.py" start >/dev/null 2>&1
        restarted+=("idle times")
    fi
    if changed scripts/desktop-extras.py || changed scripts/overview.py || changed scripts/screens.py; then
        setsid -f python3 "$HOME/.config/hypr/scripts/desktop-extras.py" >/dev/null 2>&1
        restarted+=("desktop widgets")
    fi
    if changed kitty/; then
        pkill -USR1 -x kitty 2>/dev/null && restarted+=("kitty")
    fi
    if changed wal/templates || changed apply-pywal-theme.sh; then
        cur="$pictures/wallpapers/current.jpg"
        [ -e "$cur" ] && setsid -f "$HOME/.config/hypr/scripts/apply-pywal-theme.sh" "$(readlink -f "$cur")" >/dev/null 2>&1 \
            && restarted+=("colors")
    fi
    # Hyprland reloads its own config when the files change; check it is still valid
    sleep 1
    hyprctl reload >/dev/null 2>&1
    errors=$(hyprctl configerrors 2>/dev/null | grep -v '^\s*$')
    if [ -n "$errors" ]; then
        warn "Hyprland reports a problem in its config:"
        printf '%s\n' "$errors" | sed 's/^/    /'
        say  "    (often a line in user-settings.hl / user-binds.hl that a new version no longer accepts)"
    fi
fi

[ ${#restarted[@]} -gt 0 ] && say "Restarted: $(IFS=,; printf '%s' "${restarted[*]}" | sed 's/,/, /g')"
changed .zshrc || changed omz-custom && say "Open a new terminal for the shell changes."
changed scripts/settings.py && running "scripts/settings.py" && say "Close and reopen Settings to see its changes."
$installer && warn "The installer changed too (new packages or system setup). When you have a moment:
    cd $REPO && ./install.sh"
update_kitty
check_gdm
check_packages
check_vmware
say "${G}Done.${N}"
