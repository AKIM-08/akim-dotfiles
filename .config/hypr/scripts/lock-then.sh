#!/bin/bash
# lock-then.sh <suspend|hibernate> - Lock the screen first, then sleep.
# Waits until hyprlock is really up before sleeping, so the password is always asked
# when the computer comes back (a hibernated computer resumes exactly as it went down).

action=${1:-suspend}
case "$action" in
    suspend|hibernate|suspend-then-hibernate|hybrid-sleep) ;;
    *) echo "usage: lock-then.sh <suspend|hibernate>" >&2; exit 1 ;;
esac

if ! pidof hyprlock >/dev/null 2>&1; then
    setsid -f hyprlock >/dev/null 2>&1
    for _ in $(seq 1 50); do
        pidof hyprlock >/dev/null 2>&1 && break
        sleep 0.1
    done
    sleep 1    # let it cover every screen
fi

if ! pidof hyprlock >/dev/null 2>&1; then
    notify-send -u critical "Power" "Couldn't lock the screen, so the computer stays awake." 2>/dev/null
    exit 1
fi

exec systemctl "$action"
