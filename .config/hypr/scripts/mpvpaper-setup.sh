#!/bin/bash
# mpvpaper-setup.sh [--remove] - build mpvpaper (video wallpapers) from source into /usr/local.
# Debian doesn't package it. Needs the password (apt for the build tools, then the install).
# GIF wallpapers don't need it: awww plays those.

set -uo pipefail
VERSION=1.9
SRC=$(mktemp -d)
trap 'rm -rf "$SRC"' EXIT

if [ "${1:-}" = "--remove" ]; then
    sudo rm -f /usr/local/bin/mpvpaper /usr/local/bin/mpvpaper-holder \
        /usr/local/share/man/man1/mpvpaper.1 && echo "mpvpaper removed."
    exit 0
fi

echo "==> Installing the build tools (asks for your password)"
# Build files (-dev) must match the libraries already installed. Hyprland from backports brings
# newer ones (libxkbcommon, wayland): the plain -dev packages would downgrade them, so ask for
# the -dev version that matches each installed library.
pkgs=(git meson ninja-build pkg-config gcc libmpv-dev wayland-protocols libegl-dev)
for pair in libxkbcommon-dev:libxkbcommon0 libwayland-dev:libwayland-client0; do
    dev=${pair%%:*} lib=${pair#*:}
    v=$(dpkg-query -W -f='${Status} ${Version}' "$lib" 2>/dev/null | awk '/install ok installed/ {print $4}')
    if [ -n "$v" ]; then pkgs+=("$dev=$v"); else pkgs+=("$dev"); fi
done
# The backports of the release underneath: Debian's name (Parrot 7 "echo" is trixie), or Ubuntu's
base="$(. /etc/os-release 2>/dev/null
        if [ "$ID" = ubuntu ] || [ -n "$UBUNTU_CODENAME" ]; then echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}"
        elif [ "$ID" = debian ]; then echo "$VERSION_CODENAME"; else echo "${DEBIAN_CODENAME:-}"; fi)"
[ -z "$base" ] && case "$(. /etc/os-release 2>/dev/null; echo "$VERSION_CODENAME")" in
    echo) base=trixie ;; lorikeet|lory) base=bookworm ;;
esac
[ -z "$base" ] && case "$(cat /etc/debian_version 2>/dev/null)" in
    13*) base=trixie ;; 12*) base=bookworm ;; *) base=trixie ;;
esac
backports="$base-backports"
if ! sudo apt-get install -y "${pkgs[@]}" >/dev/null 2>&1; then
    echo "    matching versions not found; trying $backports..."
    sudo apt-get install -y -t "$backports" "${pkgs[@]%%=*}" >/dev/null \
        || { echo "apt couldn't install the build tools (see the message above)."; exit 1; }
fi

echo "==> Downloading mpvpaper $VERSION"
git clone -q --depth 1 --branch "$VERSION" https://github.com/GhostNaN/mpvpaper "$SRC/mpvpaper" \
    || { echo "Download failed."; exit 1; }

echo "==> Building"
cd "$SRC/mpvpaper" || exit 1
meson setup build --prefix=/usr/local --buildtype=release >/dev/null && ninja -C build >/dev/null \
    || { echo "The build failed (see above)."; exit 1; }
sudo ninja -C build install >/dev/null || { echo "Install failed."; exit 1; }

echo "==> Done: $(command -v mpvpaper). Video wallpapers work now."
# a video wallpaper chosen before mpvpaper existed starts playing now
python3 "$HOME/.config/hypr/scripts/livewall.py" restore 2>/dev/null || true
