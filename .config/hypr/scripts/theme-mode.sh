#!/bin/bash
# theme-mode.sh [auto|light|dark|toggle|status] - Light or dark desktop, for the whole system.
#   auto    follow the wallpaper: bright pictures give a light theme (the default)
#   light   always light          dark    always dark
#   toggle  switch to the opposite of what is shown now (then it stays fixed)
#   status  print the choice and what is shown now, e.g. "auto light"
# The choice is kept in ~/.config/hypr/theme-mode; apply-pywal-theme.sh does the recoloring.

FILE="$HOME/.config/hypr/theme-mode"
APPLY="$HOME/.config/hypr/scripts/apply-pywal-theme.sh"

choice=$(tr -d '[:space:]' 2>/dev/null < "$FILE")
case "$choice" in light|dark) ;; *) choice=auto ;; esac
now=$(cat "$HOME/.cache/wal/mode" 2>/dev/null)
[ "$now" = light ] || now=dark

case "${1:-status}" in
    status) echo "$choice $now"; exit 0 ;;
    toggle) if [ "$now" = light ]; then new=dark; else new=light; fi ;;
    auto|light|dark) new=$1 ;;
    *) echo "usage: theme-mode.sh [auto|light|dark|toggle|status]" >&2; exit 2 ;;
esac

mkdir -p "${FILE%/*}"
echo "$new" > "$FILE"
setsid -f "$APPLY" >/dev/null 2>&1
