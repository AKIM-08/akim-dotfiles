#!/usr/bin/env bash
# set-wallpaper.sh <image|gif|video> [awww transition] - switch the wallpaper, then retheme
#
# GIFs and videos: the transition and the theme use a still frame (livewall.py still), which
# current.jpg points at; the animation starts once the transition is over (livewall.py play).
#
# Uses the wallfx transition (character outline first / pixel colonies) unless
# ~/.config/hypr/wallpaper-transition says "classic"; the awww transition given here is
# used for classic mode and whenever wallfx can't run.

# Pictures folder in the user's language (~/Images in French, ~/Bilder in German...), from
# xdg-user-dirs; ~/Pictures when it isn't set
PICTURES_DIR=$(xdg-user-dir PICTURES 2>/dev/null)
{ [ -n "$PICTURES_DIR" ] && [ "$PICTURES_DIR" != "$HOME" ]; } || PICTURES_DIR="$HOME/Pictures"
WALLPAPER_DIR="$PICTURES_DIR/wallpapers"
CURRENT="$WALLPAPER_DIR/current.jpg"
WALLFX="$HOME/.config/hypr/scripts/wallfx"
WALLFX_VENV="$HOME/.local/share/wallfx/venv/bin/python"
MODE_FILE="$HOME/.config/hypr/wallpaper-transition"
APPLY_THEME="$HOME/.config/hypr/scripts/apply-pywal-theme.sh"
LIVE="$HOME/.config/hypr/scripts/livewall.py"

new=$(readlink -f "$1" 2>/dev/null)
if [ -z "$new" ] || [ ! -f "$new" ]; then
    notify-send -u critical "Wallpaper" "Not found: $1" 2>/dev/null
    exit 1
fi
animated=""
case "${new,,}" in
    *.gif|*.mp4|*.webm|*.mkv|*.mov|*.m4v)
        animated="$new"
        new=$(python3 "$LIVE" still "$animated") && [ -f "$new" ] || {
            notify-send -u critical "Wallpaper" "Couldn't read $(basename "$animated") (is ffmpeg installed?)" 2>/dev/null
            exit 1
        } ;;
esac
# One change at a time: picking again while a transition plays waits for it
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/set-wallpaper.lock"
flock -w 20 9

# What awww shows right now (the image path), empty when it can't say
shown() {
    awww query 2>/dev/null | sed -n 's/.*image: *//p' | head -1
}

# A transition left over from before would keep its old picture above the wallpaper
pkill -f "wallfx/wallfx-play.py" 2>/dev/null

# The transition plays over still pictures: stop the animation that is playing now
python3 "$LIVE" stop
fallback="${2:-outer}"

if ! pgrep -x awww-daemon >/dev/null; then
    awww-daemon >/dev/null 2>&1 9>&- & disown      # 9>&-: programs left running never hold the lock
    sleep 0.5
fi

# The transition starts from what is really on screen (current.jpg can be ahead of it when a
# change didn't go through)
old=$(shown); old=$(readlink -f "$old" 2>/dev/null)
[ -f "$old" ] || old=$(readlink -f "$CURRENT" 2>/dev/null)
ln -sf "$new" "$CURRENT"

mode=$(cat "$MODE_FILE" 2>/dev/null || echo outline)
played=""
# Each switch logs what wallfx did, so a silent failure can be diagnosed
LOG="$HOME/.cache/wallfx/last.log"
mkdir -p "$(dirname "$LOG")"
{ echo "== $(date '+%F %T')  mode=$mode"; echo "old: $old"; echo "new: $new"
  echo "awww-daemon pid: $(pgrep -x awww-daemon | tr '\n' ' ')"; echo "awww query: $(awww query 2>&1 | head -2)"; } > "$LOG"

if [ "$mode" != classic ] && [ -f "$old" ] && [ "$old" != "$new" ]; then
    py=python3; [ -x "$WALLFX_VENV" ] && py="$WALLFX_VENV"
    map=$("$py" "$WALLFX/wallfx-map.py" get "$new" 2>>"$LOG")
    echo "map ($py): ${map:-<none>}" >> "$LOG"
    if [ -n "$map" ] && [ -f "$map" ]; then
        # Falls back to the awww transition by itself if GTK layer shell / OpenGL are missing
        python3 "$WALLFX/wallfx-play.py" "$old" "$new" "$map" --fallback "$fallback" >>"$LOG" 2>&1 9>&- &
        played=1
    fi
elif [ "$old" = "$new" ]; then
    echo "same wallpaper as before: nothing to animate" >> "$LOG"
fi

if [ -z "$played" ]; then
    awww img "$new" --transition-type "$fallback" --transition-angle 30 --transition-step 90 \
        --transition-fps 60 --filter Lanczos3 --resize crop
fi

# Recolor while the transition plays
"$APPLY_THEME" "$new" 9>&-
wait

# Make sure the new wallpaper is what awww shows (the switch under the transition can fail),
# now and again a few seconds later (something may put the old one back), unless another change
# was made in the meantime
check() {
    [ "$(readlink -f "$CURRENT")" = "$new" ] || return 0
    local now; now=$(shown)
    echo "[$1] awww-daemon pid: $(pgrep -x awww-daemon | tr '\n' ' ') shows: ${now:-?}" >> "$LOG"
    if [ -n "$now" ] && [ "$(readlink -f "$now")" != "$new" ]; then
        echo "[$1] not the new wallpaper: setting it again" >> "$LOG"
        awww img "$new" --transition-type fade --transition-fps 60 --resize crop
    fi
}
check end
if [ -z "$animated" ]; then
    ( exec 9>&-; sleep 2; check "+2s"; sleep 4; check "+6s" ) >/dev/null 2>&1 &
    disown
fi
[ -n "$animated" ] && python3 "$LIVE" play "$animated" 9>&-
