#!/bin/bash
# theme-mode.sh [auto|light|dark|toggle|status|schedule on|off|watch] - Light or dark desktop,
# for the whole system.
#   auto    follow the wallpaper: bright pictures give a light theme (the default)
#   light   always light          dark    always dark
#   toggle  switch to the opposite of what is shown now (then it stays fixed)
#   status  print the choice, what is shown now and the schedule, e.g. "auto light off"
#   schedule on|off  dark from sunset to sunrise (times from your timezone, suntimes.py), the
#                    choice above during the day
#   watch   (started at login) switches at sunset and sunrise while the schedule is on
# The choice is kept in ~/.config/hypr/theme-mode, the schedule in theme-schedule;
# apply-pywal-theme.sh does the recoloring.

FILE="$HOME/.config/hypr/theme-mode"
SCHEDULE="$HOME/.config/hypr/theme-schedule"
SCRIPTS="$HOME/.config/hypr/scripts"
APPLY="$SCRIPTS/apply-pywal-theme.sh"

choice=$(tr -d '[:space:]' 2>/dev/null < "$FILE")
case "$choice" in light|dark) ;; *) choice=auto ;; esac
now=$(cat "$HOME/.cache/wal/mode" 2>/dev/null)
[ "$now" = light ] || now=dark
sched=$(tr -d '[:space:]' 2>/dev/null < "$SCHEDULE")
[ "$sched" = on ] || sched=off

watch() {
    # one watcher at a time
    exec 9>"${XDG_RUNTIME_DIR:-/tmp}/theme-schedule.lock"
    flock -n 9 || exit 0
    local was="" night wait
    while [ "$(tr -d '[:space:]' 2>/dev/null < "$SCHEDULE")" = on ]; do
        if python3 "$SCRIPTS/suntimes.py" night; then night=yes; else night=no; fi
        # at login the theme is already right; afterwards recolor when day turns to night or back
        [ -n "$was" ] && [ "$night" != "$was" ] && setsid -f "$APPLY" >/dev/null 2>&1
        was=$night
        wait=$(python3 "$SCRIPTS/suntimes.py" next 2>/dev/null)
        # wake at least every 10 minutes: a laptop that slept through sunset catches up
        [ "${wait:-600}" -gt 600 ] 2>/dev/null && wait=600
        sleep "${wait:-600}"
    done
}

case "${1:-status}" in
    status) echo "$choice $now $sched"; exit 0 ;;
    watch)  watch; exit 0 ;;
    schedule)
        case "$2" in
            on|off) ;;
            *) echo "usage: theme-mode.sh schedule on|off" >&2; exit 2 ;;
        esac
        mkdir -p "${SCHEDULE%/*}"
        echo "$2" > "$SCHEDULE"
        [ "$2" = on ] && setsid -f "$0" watch >/dev/null 2>&1
        setsid -f "$APPLY" >/dev/null 2>&1
        exit 0 ;;
    toggle)
        if [ "$now" = light ]; then new=dark; else new=light; fi
        # at night the schedule keeps it dark: switching to light by hand turns the schedule off
        if [ "$sched" = on ] && [ "$new" = light ] && python3 "$SCRIPTS/suntimes.py" night; then
            echo off > "$SCHEDULE"
            notify-send -e -a "Light or dark" -u low "Dark at night is off" "Settings → Wallpaper turns it back on" 2>/dev/null
        fi ;;
    auto|light|dark) new=$1 ;;
    *) echo "usage: theme-mode.sh [auto|light|dark|toggle|status|schedule on|off|watch]" >&2; exit 2 ;;
esac

mkdir -p "${FILE%/*}"
echo "$new" > "$FILE"
setsid -f "$APPLY" >/dev/null 2>&1
