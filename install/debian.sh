#!/bin/bash
# install/debian.sh - Debian package & integration installer for akim-dotfiles
# Preserves GNOME, GDM, and dual-boot configurations.

set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

die() {
    echo "ERROR: $*" >&2
    exit 1
}

warn() {
    echo "WARNING: $*" >&2
}

run_optional() {
    echo "--> $1"
    shift
    "$@" || warn "$1 failed (continuing)"
}

# Ubuntu and systems built on it (Mint, Pop!_OS, Zorin...): their own release names and archive,
# never Debian's package sources
ubuntu_base() {
    [ -f /etc/os-release ] || return 0
    (
        . /etc/os-release
        if [ "${ID:-}" = ubuntu ] || [ -n "${UBUNTU_CODENAME:-}" ] || [[ " ${ID_LIKE:-} " == *" ubuntu "* ]]; then
            echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}"
        fi
    )
}

# The Debian release this system is built on (Debian itself, Parrot, other Debian-based systems)
debian_base() {
    local id="" code="" like="" dcode="" ver=""
    if [ -f /etc/os-release ]; then
        id=$(. /etc/os-release; echo "${ID:-}")
        code=$(. /etc/os-release; echo "${VERSION_CODENAME:-}")
        dcode=$(. /etc/os-release; echo "${DEBIAN_CODENAME:-}")
    fi
    if [ "$id" = "debian" ] && [ -n "$code" ]; then
        case "$code" in stable) code=trixie ;; testing) code=forky ;; esac
        echo "$code"; return
    fi
    [ -n "$dcode" ] && { echo "$dcode"; return; }
    case "$code" in
        echo) echo trixie; return ;;
        lorikeet|lory) echo bookworm; return ;;
        ara) echo bullseye; return ;;
    esac
    ver=$(cat /etc/debian_version 2>/dev/null)
    case "$ver" in
        14*|forky*) echo forky ;;
        13*|trixie*) echo trixie ;;
        12*|bookworm*) echo bookworm ;;
        11*|bullseye*) echo bullseye ;;
        *sid*) echo sid ;;
        *) echo "" ;;
    esac
}

if [ ! -f /etc/debian_version ] && ! command -v apt-get &>/dev/null; then
    die "This script requires Debian or a Debian-based Linux distribution."
fi

echo "=========================================================================="
echo " Starting Debian Environment Inspection & Preparation"
echo "=========================================================================="

# 1. Inspect Debian Environment
echo "--> Detecting system information..."
if [ -f /etc/os-release ]; then
    . /etc/os-release
    DEBIAN_VERSION="${VERSION_CODENAME:-$VERSION_ID}"
    echo "    Distribution: $PRETTY_NAME ($DEBIAN_VERSION)"
fi
echo "    Kernel:       $(uname -r)"
echo "    Architecture: $(uname -m)"

# Check GPU
GPU_INFO=$(lspci 2>/dev/null | grep -Ei 'vga|3d|display' || echo "Unknown GPU")
echo "    GPU:          $GPU_INFO"

# Check active Display Manager (Ensuring GDM preservation)
ACTIVE_DM=""
if [ -f /etc/X11/default-display-manager ]; then
    ACTIVE_DM=$(basename "$(cat /etc/X11/default-display-manager 2>/dev/null)")
fi
echo "    Display Mgr:  ${ACTIVE_DM:-unknown}"
echo "    Desktop Env:  ${XDG_CURRENT_DESKTOP:-none (or non-graphical)}"

echo ""
echo "NOTE: Your current desktop and login screen stay installed and working."
echo "      Hyprland will be added as a selectable session on the login screen."
echo "=========================================================================="

# 2. Update APT repositories
echo "--> Updating APT package lists..."
if ! sudo apt-get update; then
    warn "apt-get update completed with warnings or errors."
    warn "This is typically caused by a third-party repository with a missing/expired GPG key (e.g. Spotify, PPAs)."
    warn "Official Debian repositories are still updated; continuing installation..."
fi

# 2a. Ubuntu: Hyprland and most of the tools are in "universe"; Hyprland is packaged from 24.10 on
UBUNTU_CODE="$(ubuntu_base)"
if [ -n "$UBUNTU_CODE" ]; then
    echo "--> Ubuntu-based system ($UBUNTU_CODE)"
    if ! LC_ALL=C apt-cache policy 2>/dev/null | grep -q "/universe"; then
        echo "--> Enabling the 'universe' package section..."
        sudo apt-get install -y software-properties-common >/dev/null 2>&1 || true
        if sudo add-apt-repository -y universe >/dev/null 2>&1; then
            sudo apt-get update || warn "apt-get update failed after enabling universe."
            echo "    ✓ universe enabled"
        else
            warn "Couldn't enable universe: enable it in Software & Updates, then run install.sh again"
        fi
    fi
    if ! command -v Hyprland &>/dev/null && ! LC_ALL=C apt-cache policy hyprland 2>/dev/null | grep -q "Candidate: [0-9]"; then
        die "Hyprland isn't packaged for this Ubuntu ($UBUNTU_CODE). Ubuntu 25.04 or newer is needed (26.04 LTS recommended)."
    fi
fi

# 3. Base & Core Build Utilities
echo "--> Installing build essentials and tools..."
sudo apt-get install -y \
    build-essential \
    cargo \
    git \
    curl \
    wget \
    zsh \
    pipx \
    python3-pip \
    python3-pil \
    python3-numpy \
    python3-opengl \
    python3-venv \
    libnotify-bin \
    pkg-config \
    libglib2.0-bin \
    unzip \
    tar \
    xz-utils \
    || die "Failed to install base build tools."

pipx ensurepath >/dev/null 2>&1 || true
export PATH="$HOME/.local/bin:$PATH"

# 4. Hyprland & Wayland Ecosystem Packages
echo "--> Installing Hyprland and Wayland ecosystem packages from APT..."
APT_CORE_PKGS=(
    kitty
    waybar
    rofi
    cliphist
    wl-clipboard
    grim
    slurp
    brightnessctl
    gammastep
    playerctl
    pipewire
    pipewire-pulse
    wireplumber
    libspa-0.2-bluetooth
    xdg-desktop-portal
    xdg-desktop-portal-hyprland
    xdg-desktop-portal-gtk
    fonts-jetbrains-mono
    fonts-font-awesome
    fonts-nerd-symbols
    papirus-icon-theme
    qt5ct
    qt6ct
    btop
    fastfetch
    chafa
    nautilus
    python3-nautilus
    blueman
    network-manager
    zsh-syntax-highlighting
    zsh-autosuggestions
    imagemagick
    mate-polkit
    power-profiles-daemon
    swappy
    pulseaudio-utils
    ffmpeg
    x11-xserver-utils
    udiskie
    udisks2
    gvfs-backends
    gvfs-fuse
    xdg-user-dirs
    # GTK 3 + layer-shell for the Python apps (Settings, quick panel, island, power menu...)
    python3-gi
    gir1.2-gtk-3.0
    python3-cairo
    python3-gi-cairo
    gir1.2-gtklayershell-0.1
    dbus-bin
    libmtp-runtime
    bolt
    usbutils
)

# 2b. Enable backports repository if applicable
# CODENAME is the Debian release underneath: Parrot and other Debian-based systems have their own
# names (Parrot 7 "echo" is Debian 13 trixie), and a Debian source must use Debian's name.
if [ -n "$UBUNTU_CODE" ]; then
    CODENAME="$UBUNTU_CODE"     # Ubuntu's own backports ($CODENAME-backports), already set up by Ubuntu
else
    CODENAME="$(debian_base)"
fi
[ -z "$UBUNTU_CODE" ] && [ -n "$CODENAME" ] && [ "$CODENAME" != "${VERSION_CODENAME:-}" ] && echo "    Based on Debian: $CODENAME"
if [ "$CODENAME" = "bookworm" ] || [ "$CODENAME" = "bullseye" ]; then
    warn "This system is based on Debian $CODENAME: its Hyprland is old or missing."
    warn "Debian 13 (trixie) or newer is recommended (on Parrot: Parrot 7)."
fi

# Testing and sid have no backports (/etc/debian_version is then "forky/sid")
if [ -z "$UBUNTU_CODE" ] && [ -n "$CODENAME" ] && [ "$CODENAME" != "sid" ] && [ "$CODENAME" != "unstable" ] \
        && ! grep -qs "sid" /etc/debian_version; then
    BACKPORT_SUITE="${CODENAME}-backports"
    echo "--> Checking $BACKPORT_SUITE repository..."
    BACKPORTS_FILE="/etc/apt/sources.list.d/backports.list"
    if grep -qs "deb.debian.org.*$BACKPORT_SUITE\|^[^#]*debian.* $BACKPORT_SUITE\|^Suites:.*$BACKPORT_SUITE" /etc/apt/sources.list /etc/apt/sources.list.d/*.list /etc/apt/sources.list.d/*.sources; then
        echo "    ✓ $BACKPORT_SUITE already configured"
    else
        # Not on Debian itself (Parrot...): Debian's signing key may be missing
        KEYRING=/usr/share/keyrings/debian-archive-keyring.gpg
        [ -f "$KEYRING" ] || sudo apt-get install -y debian-archive-keyring >/dev/null 2>&1 || true
        if [ -f "$KEYRING" ]; then
            echo "deb [signed-by=$KEYRING] http://deb.debian.org/debian $BACKPORT_SUITE main contrib non-free non-free-firmware" | sudo tee "$BACKPORTS_FILE" > /dev/null
            sudo apt-get update || warn "apt-get update failed after adding backports."
            echo "    ✓ $BACKPORT_SUITE added (only used for packages asked from it)"
        else
            warn "Debian's signing key isn't available: skipping $BACKPORT_SUITE"
        fi
    fi
fi

# Optional packages available in standard APT
APT_EXTRA_PKGS=(
    sway-notification-center
    qt5-style-kvantum
    qt6-style-kvantum
    pavucontrol
    bluez
    wf-recorder
    # Terminal: fuzzy history/file search, smart cd, ls with icons, cat with colors, fast find
    fzf
    zoxide
    eza
    bat
    fd-find
    command-not-found
    cava
    # Mouse pointer (scripts/cursors.py)
    breeze-cursor-theme
)

# Hyprland packages (REQUIRED)
HYPRLAND_PKGS=(
    hyprland
    hyprlock
    hypridle
    xdg-desktop-portal-hyprland
)

echo "--> Installing Hyprland core packages..."
for pkg in "${HYPRLAND_PKGS[@]}"; do
    echo "    Installing $pkg..."
    if ! sudo apt-get install -y "$pkg"; then
        echo "    Trying backports for $pkg..."
        { [ -n "$CODENAME" ] && sudo apt-get install -y -t "$CODENAME-backports" "$pkg" 2>/dev/null; } \
            || warn "Failed to install $pkg from APT or backports."
    fi
done

for pkg in "${APT_CORE_PKGS[@]}"; do
    run_optional "Installing $pkg" sudo apt-get install -y "$pkg"
done

for pkg in "${APT_EXTRA_PKGS[@]}"; do
    run_optional "Installing (extra/trixie) $pkg" sudo apt-get install -y "$pkg"
done

# If SwayNC package name is 'swaync' instead of 'sway-notification-center'
if ! command -v swaync &>/dev/null; then
    sudo apt-get install -y swaync 2>/dev/null || true
fi

# 5. Non-Packaged / AUR Tools Setup

## 5a. Nerd Fonts (JetBrainsMono Nerd Font)
echo "--> Setting up JetBrainsMono Nerd Font icons..."
mkdir -p "$HOME/.local/share/fonts"
if ! ls "$HOME/.local/share/fonts"/JetBrainsMono*Nerd* >/dev/null 2>&1 && ! (command -v fc-list &>/dev/null && fc-list : family | grep -qi "JetBrainsMono Nerd Font"); then
    echo "    Downloading JetBrainsMono Nerd Font symbols..."
    mkdir -p /tmp/jbm-nerd-font
    dl_ok=false
    url="https://github.com/ryanoasis/nerd-fonts/releases/latest/download/JetBrainsMono.tar.xz"
    if command -v curl &>/dev/null; then
        curl -fsSL "$url" -o /tmp/jbm-nerd-font/JetBrainsMono.tar.xz 2>/dev/null && dl_ok=true
    elif command -v wget &>/dev/null; then
        wget -q --show-progress -O /tmp/jbm-nerd-font/JetBrainsMono.tar.xz "$url" 2>/dev/null && dl_ok=true
    fi
    if [ "$dl_ok" = true ] && [ -f /tmp/jbm-nerd-font/JetBrainsMono.tar.xz ]; then
        tar -xf /tmp/jbm-nerd-font/JetBrainsMono.tar.xz -C "$HOME/.local/share/fonts/" 2>/dev/null \
            && rm -rf /tmp/jbm-nerd-font \
            && fc-cache -fv "$HOME/.local/share/fonts" >/dev/null 2>&1 \
            || warn "Could not unpack JetBrainsMono Nerd Font archive"
        echo "    JetBrainsMono Nerd Font installed successfully."
    else
        warn "Could not download JetBrainsMono Nerd Font archive"
    fi
fi

## 5b. Python tools (pywal16 & waypaper via pipx)
echo "--> Installing Python utilities (pywal16, waypaper)..."
pipx install pywal16 --force 2>/dev/null || pipx install pywal --force 2>/dev/null || warn "Could not install pywal via pipx (fallback python script is bundled)"
pipx install waypaper --force 2>/dev/null || warn "Could not install waypaper via pipx"

## 5c. Catppuccin Mocha GTK Theme
echo "--> Installing Catppuccin Mocha GTK Theme..."
mkdir -p "$HOME/.local/share/themes"
if [ ! -d "$HOME/.local/share/themes/catppuccin-mocha-blue-standard+default" ] && [ ! -d "/usr/share/themes/catppuccin-mocha-blue-standard+default" ]; then
    echo "    Downloading and applying Catppuccin Mocha GTK theme..."
    mkdir -p /tmp/catppuccin-gtk
    if curl -LsS "https://raw.githubusercontent.com/catppuccin/gtk/main/install.py" -o /tmp/catppuccin-gtk/install.py 2>/dev/null; then
        (cd /tmp/catppuccin-gtk && python3 install.py mocha blue -d "$HOME/.local/share/themes") 2>/dev/null || warn "Catppuccin GTK install.py failed"
    fi
    rm -rf /tmp/catppuccin-gtk
fi

## 5d. Mouse pointer: Breeze, from APT (see APT_EXTRA_PKGS and scripts/cursors.py)

## 5e. Papirus folder colors
# Recolored per wallpaper in a private theme (scripts/apply-papirus-color.py), so the system
# icon folders stay read-only. Older versions of this installer made them writable for every
# user and installed papirus-folders: undo that.
if [ -d /usr/share/icons/Papirus ]; then
    sudo chmod -R go-w /usr/share/icons/Papirus* 2>/dev/null || true
    [ -x /usr/local/bin/papirus-folders ] && sudo papirus-folders -D --theme Papirus-Dark >/dev/null 2>&1 || true
fi

## 5f. Rust tools: awww (animated wallpaper daemon) & snmenu (radial power menu)
echo "--> Setting up Rust tools (awww, snmenu)..."
mkdir -p "$HOME/.local/bin"

if ! command -v awww &>/dev/null || ! command -v awww-daemon &>/dev/null; then
    echo "    Building awww & awww-daemon from source..."
    sudo apt-get install -y cargo liblz4-dev pkg-config libwayland-dev 2>/dev/null || true
    
    # Ensure rustc >= 1.89
    if ! command -v rustup &>/dev/null && [ "$(rustc --version 2>/dev/null | awk '{print $2}' | cut -d. -f2 || echo 0)" -lt 89 ]; then
        echo "    Installing modern Rust via rustup for compilation..."
        curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y 2>/dev/null || true
        [ -f "$HOME/.cargo/env" ] && source "$HOME/.cargo/env"
    fi
    
    rm -rf /tmp/awww 2>/dev/null
    git clone --depth=1 https://codeberg.org/LGFae/awww.git /tmp/awww 2>/dev/null && {
        (cd /tmp/awww && cargo build --release --locked && cp target/release/awww target/release/awww-daemon "$HOME/.local/bin/" && sudo cp target/release/awww target/release/awww-daemon /usr/local/bin/ 2>/dev/null)
        rm -rf /tmp/awww
    } || warn "Failed to build awww from source"
fi

# Video decoding on the graphics chip (VA-API): video wallpapers and browsers barely use the CPU
for v in /sys/class/drm/card*/device/vendor; do
    case "$(cat "$v" 2>/dev/null)" in
        0x8086) sudo apt-get install -y intel-media-va-driver i965-va-driver 2>/dev/null || true; break ;;
        0x1002) sudo apt-get install -y mesa-va-drivers 2>/dev/null || true; break ;;
    esac
done

# Every tool the features use (install/tools.sh: capture, text reading, keyboard, word lists in
# your language...), each on its own so a missing one can't stop the rest
while IFS='|' read -r p _why; do
    [ -n "$p" ] || continue
    sudo apt-get install -y "$p" >/dev/null 2>&1 || echo "    (optional $p not available, skipped)"
done < <(bash "$REPO_ROOT/install/tools.sh")

# mpvpaper: video wallpapers (not packaged in Debian; GIFs work without it)
if ! command -v mpvpaper &>/dev/null; then
    echo "    Building mpvpaper (video wallpapers)..."
    bash "$REPO_ROOT/.config/hypr/scripts/mpvpaper-setup.sh" || warn "Failed to build mpvpaper (video wallpapers stay still; Settings -> Wallpaper can retry)"
fi

if ! command -v snmenu &>/dev/null && [ ! -x "$HOME/.local/bin/snmenu" ]; then
    echo "    Setting up snmenu (radial power menu)..."
    sudo apt-get install -y python3-gi gir1.2-gtk-3.0 python3-cairo python3-gi-cairo gir1.2-gtklayershell-0.1 dbus-bin 2>/dev/null || true
    
    mkdir -p "$HOME/.local/bin"
    if [ -f "$REPO_ROOT/.config/hypr/scripts/snmenu.py" ]; then
        cp "$REPO_ROOT/.config/hypr/scripts/snmenu.py" "$HOME/.local/bin/snmenu"
        chmod +x "$HOME/.local/bin/snmenu"
    fi
fi

# 6. Wayland Session Registration for GDM & PAM Configuration
echo "--> Ensuring Hyprland Wayland session is registered with the login screen..."
sudo mkdir -p /usr/share/wayland-sessions
HYPR_EXEC="Hyprland"
if command -v start-hyprland &>/dev/null || [ -x /usr/bin/start-hyprland ]; then
    HYPR_EXEC="start-hyprland"
fi
echo "    Configuring /usr/share/wayland-sessions/hyprland.desktop (Exec=$HYPR_EXEC)..."
sudo tee /usr/share/wayland-sessions/hyprland.desktop > /dev/null << EOF
[Desktop Entry]
Name=Hyprland
Comment=An intelligent dynamic tiling Wayland compositor
Exec=$HYPR_EXEC
Type=Application
DesktopNames=Hyprland
Keywords=tiling;wm;windowmanager;window;manager;
EOF
sudo chmod 644 /usr/share/wayland-sessions/hyprland.desktop 2>/dev/null || true

# 7. Configure PAM for hyprlock (essential for Debian authentication)
echo "--> Configuring PAM for hyprlock..."
sudo tee /etc/pam.d/hyprlock > /dev/null << 'EOF'
#%PAM-1.0
@include common-auth
@include common-account
@include common-password
@include common-session
EOF

# 8. Ensure systemd doesn't start hypridle immediately before input is ready
echo "--> Disabling systemd user hypridle service (started with delay in hyprland.hl)..."
systemctl --user disable hypridle.service 2>/dev/null || true
systemctl --user mask hypridle.service 2>/dev/null || true

# 9. Add user to input and video groups (for keyboard/mouse access under Wayland)
echo "--> Ensuring user is in input and video groups..."
sudo usermod -aG input,video "$USER" 2>/dev/null || true

# 10. Ensure GDM is enabled and active as default display manager
echo "--> Ensuring GDM (GNOME Display Manager) is active..."
# Only replace SDDM when GDM is there to take over (otherwise the machine would boot to a text screen)
if command -v gdm3 &>/dev/null || [ -f /lib/systemd/system/gdm3.service ] || [ -f /lib/systemd/system/gdm.service ]; then
    sudo systemctl disable sddm 2>/dev/null || true
fi

# Explicitly unmask, enable, and link GDM3 service as display-manager
if command -v gdm3 &>/dev/null || [ -f /lib/systemd/system/gdm3.service ] || [ -f /etc/systemd/system/gdm3.service ]; then
    sudo systemctl unmask gdm3 2>/dev/null || true
    sudo systemctl enable gdm3 2>/dev/null || true
    sudo ln -sf /lib/systemd/system/gdm3.service /etc/systemd/system/display-manager.service 2>/dev/null || true
elif command -v gdm &>/dev/null || [ -f /lib/systemd/system/gdm.service ]; then
    sudo systemctl unmask gdm 2>/dev/null || true
    sudo systemctl enable gdm 2>/dev/null || true
    sudo ln -sf /lib/systemd/system/gdm.service /etc/systemd/system/display-manager.service 2>/dev/null || true
fi

# Add robust timing & auto-restart override (prevents cold boot GPU driver race condition / black screen)
echo "--> Configuring GDM startup delay & auto-restart protection..."
sudo mkdir -p /etc/systemd/system/gdm3.service.d 2>/dev/null || true
sudo tee /etc/systemd/system/gdm3.service.d/override.conf > /dev/null << 'EOF'
[Service]
ExecStartPre=/bin/sleep 2
Restart=always
RestartSec=2
EOF

# GDM must keep Wayland on: with WaylandEnable=false it hides every Wayland session from the
# session menu, Hyprland included. Older versions of this installer set it (to work around a
# cold-boot black screen, now handled by the delay + restart above), which made Hyprland vanish
# from the login screen after each install: undo that.
for gdm_conf in /etc/gdm3/daemon.conf /etc/gdm3/custom.conf; do
    if [ -f "$gdm_conf" ] && grep -q '^WaylandEnable=false' "$gdm_conf"; then
        sudo sed -i 's/^WaylandEnable=false/#WaylandEnable=false/' "$gdm_conf" 2>/dev/null || true
        echo "    Turned Wayland back on in $gdm_conf (Hyprland shows in the session menu again)"
    fi
done

sudo systemctl daemon-reload 2>/dev/null || true

# Ensure graphical target is default boot target (prevents black screen / TTY text boot)
sudo systemctl set-default graphical.target 2>/dev/null || true

# Set Debian default-display-manager configuration file
if [ -x /usr/sbin/gdm3 ]; then
    echo "/usr/sbin/gdm3" | sudo tee /etc/X11/default-display-manager >/dev/null
elif [ -x /usr/sbin/gdm ]; then
    echo "/usr/sbin/gdm" | sudo tee /etc/X11/default-display-manager >/dev/null
fi

# 10b. Newer kitty (official build) when Debian's is too old for the scrollbar
bash "$(dirname "${BASH_SOURCE[0]}")/kitty-latest.sh" || warn "Kept Debian's kitty (no scrollbar)"

# 11. Set Kitty as default system terminal emulator
echo "--> Configuring Kitty as default terminal emulator..."
if command -v kitty &>/dev/null; then
    KITTY_BIN=$(command -v kitty)
    sudo update-alternatives --install /usr/bin/x-terminal-emulator x-terminal-emulator "$KITTY_BIN" 50 2>/dev/null || true
    sudo update-alternatives --set x-terminal-emulator "$KITTY_BIN" 2>/dev/null || true
    if command -v gsettings &>/dev/null; then
        gsettings set org.gnome.desktop.default-applications.terminal exec 'kitty' 2>/dev/null || true
        gsettings set org.gnome.desktop.default-applications.terminal exec-arg '-e' 2>/dev/null || true
    fi
fi

# 12. Set up Nautilus Terminal shortcut schema
if [ -d /usr/share/glib-2.0/schemas ]; then
    echo "--> Installing Nautilus Terminal shortcut schema..."
    sudo curl -sSL https://raw.githubusercontent.com/Stunkymonkey/nautilus-open-any-terminal/master/nautilus_open_any_terminal/schemas/com.github.stunkymonkey.nautilus-open-any-terminal.gschema.xml \
        -o /usr/share/glib-2.0/schemas/com.github.stunkymonkey.nautilus-open-any-terminal.gschema.xml 2>/dev/null || true
    sudo glib-compile-schemas /usr/share/glib-2.0/schemas/ 2>/dev/null || true
fi

echo "=========================================================================="
echo " Debian package and dependency layer installation complete."
echo "=========================================================================="
