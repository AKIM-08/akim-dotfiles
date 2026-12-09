#!/bin/sh
# clip-store.sh - what `wl-paste --watch` runs for every copy (hyprland.hl): saves it in cliphist
# and notes when it was copied, for the "2 min ago" in the clipboard (Super + V).
# Copies a password manager marks as secret (KeePassXC, Bitwarden, 1Password...: wl-clipboard
# sets CLIPBOARD_STATE=sensitive for them) are never saved.
case "${CLIPBOARD_STATE:-}" in
    sensitive|clear) exit 0 ;;
esac
cliphist store || exit 0
times="${XDG_CACHE_HOME:-$HOME/.cache}/akim-dotfiles/clip-times"
id=$(cliphist list 2>/dev/null | head -n 1 | cut -f 1)
[ -n "$id" ] || exit 0
mkdir -p "${times%/*}"
printf '%s %s\n' "$id" "$(date +%s)" >> "$times"
# keep the file small: the last 1000 copies are plenty
if [ "$(wc -l < "$times")" -gt 1500 ]; then
    tail -n 1000 "$times" > "$times.tmp" && mv "$times.tmp" "$times"
fi
