#!/usr/bin/env bash
# screenshot.sh - Multi-choice Screenshot and Screen Recording tool for Hyprland
# Features:
# - Full toggle support (SUPER+P opens and closes menu, SUPER+SHIFT+P captures region)
# - Clean transparent marquee selection
# - Persistent on-screen red bounding box during region video recording
# - Audio source selection: system sound, system sound + microphone, or no sound

set -euo pipefail

# Pictures folder in the user's language (~/Images in French, ~/Bilder in German...), from
# xdg-user-dirs; ~/Pictures when it isn't set
PICTURES_DIR=$(xdg-user-dir PICTURES 2>/dev/null)
{ [ -n "$PICTURES_DIR" ] && [ "$PICTURES_DIR" != "$HOME" ]; } || PICTURES_DIR="$HOME/Pictures"
VIDEOS_DIR=$(xdg-user-dir VIDEOS 2>/dev/null)
{ [ -n "$VIDEOS_DIR" ] && [ "$VIDEOS_DIR" != "$HOME" ]; } || VIDEOS_DIR="$HOME/Videos"
DIR="${XDG_SCREENSHOTS_DIR:-$PICTURES_DIR/Screenshots}"
VID_DIR="$VIDEOS_DIR/Recordings"
mkdir -p "$DIR" "$VID_DIR"

TIMESTAMP=$(date +%Y-%m-%d_%H-%M-%S)
FILE="$DIR/screenshot-${TIMESTAMP}.png"
REC_FILE="$VID_DIR/recording-${TIMESTAMP}.mp4"
LOOPBACK_FILE="/tmp/wf_loopback_module.id"
MIC_VOL_FILE="/tmp/akimrec_mic_volume"

# Slurp appearance: Dark dim outside, crisp white border, 100% transparent inside
SLURP_ARGS=(-d -b "#00000055" -c "#ffffff" -s "#00000000" -w 2)

# slurp, then wait until its layer (with the white border) is really gone, so grim never catches
# the border while it fades out.
pick() {
    local out rc i
    out=$(slurp "$@"); rc=$?
    [ $rc -eq 0 ] || return $rc
    if command -v hyprctl &>/dev/null; then
        for i in 1 2 3 4 5 6 7 8 9 10; do
            hyprctl layers 2>/dev/null | grep -q "namespace: selection" || break
            sleep 0.05
        done
    fi
    sleep 0.05
    printf '%s\n' "$out"
}

CAPTURE_PY="$HOME/.config/hypr/scripts/capture.py"
CAPTURE_DELAY="${CAPTURE_DELAY:-0}"
case "$CAPTURE_DELAY" in ''|*[!0-9]*) CAPTURE_DELAY=0 ;; esac

has_layer_shell() {
    python3 -c 'import gi; gi.require_version("GtkLayerShell", "0.1")' 2>/dev/null
}

# The card of the last shot is closed first, so it is never in the next one
close_preview() {
    local f="${XDG_RUNTIME_DIR:-/tmp}/capture-preview.pid"
    [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null
    return 0
}

# Frozen screen while an area is chosen: menus, tooltips and a video wallpaper are caught as they
# were. hyprpicker shows a still picture of every screen; grim then captures that picture. Not with
# a delay (then things are meant to move).
FREEZE_PID=""
freeze_screen() {
    [ "$CAPTURE_DELAY" -gt 0 ] && return 0
    command -v hyprpicker &>/dev/null || return 0
    hyprpicker -r -z >/dev/null 2>&1 &
    FREEZE_PID=$!
    sleep 0.2
}
unfreeze_screen() {
    [ -n "$FREEZE_PID" ] && kill "$FREEZE_PID" 2>/dev/null
    FREEZE_PID=""
    return 0
}
trap unfreeze_screen EXIT

# The delay chosen in the capture bar: a ring counts down (gone before the shot); 1 = cancelled
wait_delay() {
    local n="${2:-$CAPTURE_DELAY}"
    [ "$n" -gt 0 ] 2>/dev/null || return 0
    if has_layer_shell; then
        python3 "$CAPTURE_PY" countdown "$n" "${1:-Esc cancels}" || return 1
        sleep 0.25
    else
        sleep "$n"
    fi
}

# "brave-browser" -> part of the file name, for shots of one window
app_name() {
    printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9]\+/-/g; s/^-//; s/-$//' | cut -c1-30
}
name_file_for() {
    local app
    app=$(app_name "$1")
    [ -n "$app" ] && FILE="$DIR/screenshot-${app}-${TIMESTAMP}.png"
    return 0
}

# Copy, then the preview card (Edit, Pin, Folder, Text, Delete); a notification without layer-shell
post_capture() {
    local target_file="$1"
    local label="${2:-Screenshot}"
    [ -s "$target_file" ] || return 0
    if command -v wl-copy &>/dev/null; then
        wl-copy < "$target_file"
    fi
    if has_layer_shell; then
        setsid -f python3 "$CAPTURE_PY" preview "$target_file" "$label" >/dev/null 2>&1
    elif command -v notify-send &>/dev/null; then
        notify-send -e -a "Screenshot" -u low -t 2500 -h string:x-canonical-private-synchronous:screenshot \
            -i "$target_file" "$label" "Saved to $(basename "$target_file") and copied to clipboard"
    fi
}

# Words in a picture -> clipboard (tesseract; English, plus French/German/... when installed)
ocr_file() {
    local img="$1" langs="eng" l text
    if ! command -v tesseract &>/dev/null; then
        notify-send -a "Copy text" "Copy text needs tesseract" "sudo apt install tesseract-ocr (akim-update offers it)" -u normal
        return 1
    fi
    for l in fra deu spa ita por; do
        tesseract --list-langs 2>/dev/null | grep -qx "$l" && langs="$langs+$l"
    done
    text=$(tesseract "$img" - -l "$langs" 2>/dev/null | sed -e 's/[[:space:]]*$//' | sed -e '/./,$!d' | sed -e ':a' -e '/^\n*$/{$d;N;ba' -e '}')
    if [ -z "${text//[[:space:]]/}" ]; then
        notify-send -e -a "Copy text" -u low -t 2500 -h string:x-canonical-private-synchronous:screenshot "No text found"
        return 0
    fi
    printf '%s' "$text" | wl-copy
    local short="${text:0:140}"
    short=${short//&/&amp;}; short=${short//</&lt;}; short=${short//>/&gt;}
    notify-send -e -a "Copy text" -u low -t 3500 -h string:x-canonical-private-synchronous:screenshot \
        "Text copied" "$short"
}

capture_text() {
    freeze_screen
    local geom tmp
    geom=$(pick "${SLURP_ARGS[@]}") || exit 0
    wait_delay || exit 0
    tmp=$(mktemp --suffix=.png)
    grim -g "$geom" "$tmp"
    unfreeze_screen
    ocr_file "$tmp"
    rm -f "$tmp"
}

# Capture active window geometry
get_active_window_geom() {
    if command -v hyprctl &>/dev/null; then
        hyprctl activewindow -j 2>/dev/null | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    if 'at' in data and 'size' in data and data['size'][0] > 0 and data['size'][1] > 0:
        cls = data.get('class', '').lower()
        if 'rofi' not in cls and cls != '':
            print(f\"{data['at'][0]},{data['at'][1]} {data['size'][0]}x{data['size'][1]}\")
except Exception:
    sys.exit(1)
"
    fi
}

# 1. Selection (Region)
capture_region() {
    sleep 0.1
    freeze_screen
    local geom
    geom=$(pick "${SLURP_ARGS[@]}") || exit 0
    wait_delay || exit 0
    grim -g "$geom" "$FILE"
    unfreeze_screen
    post_capture "$FILE" "Area"
}

# 2. Entire Screen (Full)
capture_full() {
    sleep 0.35
    wait_delay || exit 0
    grim "$FILE"
    post_capture "$FILE" "Screen"
}

# 3. Active Window
capture_window() {
    # Ensure Rofi menu has finished closing and compositor fade-out animation completes
    sleep 0.35
    local geom
    geom=$(get_active_window_geom 2>/dev/null) || geom=""
    if [ -z "$geom" ]; then
        geom="${PREV_WINDOW_GEOM:-}"
    fi

    if [ -n "$geom" ]; then
        name_file_for "$(hyprctl activewindow -j 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin).get("class",""))' 2>/dev/null)"
        wait_delay || exit 0
        grim -g "$geom" "$FILE"
        post_capture "$FILE" "Window"
    else
        capture_region
    fi
}

# 4. Select a Window (Interactive click)
capture_select_window() {
    sleep 0.1
    freeze_screen
    local geom
    if command -v hyprctl &>/dev/null; then
        geom=$(hyprctl clients -j | python3 -c "
import sys, json
try:
    clients = json.load(sys.stdin)
    boxes = [f\"{c['at'][0]},{c['at'][1]} {c['size'][0]}x{c['size'][1]}\" for c in clients if c.get('mapped', True) and 'rofi' not in c.get('class', '').lower()]
    print('\n'.join(boxes))
except Exception:
    pass
" | pick "${SLURP_ARGS[@]}") || exit 0
    else
        geom=$(pick "${SLURP_ARGS[@]}") || exit 0
    fi
    name_file_for "$(hyprctl clients -j 2>/dev/null | GEOM="$geom" python3 -c '
import json, os, sys
g = os.environ["GEOM"]
for c in json.load(sys.stdin):
    a, z = c["at"], c["size"]
    if "%d,%d %dx%d" % (a[0], a[1], z[0], z[1]) == g:
        print(c.get("class", "")); break
' 2>/dev/null)"
    wait_delay || exit 0
    grim -g "$geom" "$FILE"
    unfreeze_screen
    post_capture "$FILE" "Window"
}

# 5. Region + Draw / Annotate (Swappy Editor)
capture_swappy() {
    sleep 0.1
    freeze_screen
    local geom
    geom=$(pick "${SLURP_ARGS[@]}") || exit 0
    wait_delay || exit 0
    if command -v swappy &>/dev/null; then
        grim -g "$geom" "$FILE.tmp.png"
        unfreeze_screen
        env GTK_THEME=Adwaita:dark swappy -f "$FILE.tmp.png" -o "$FILE" 2>/dev/null || swappy -f "$FILE.tmp.png" -o "$FILE"
        rm -f "$FILE.tmp.png"
        if [ -f "$FILE" ]; then
            post_capture "$FILE" "Drawing"
        fi
    else
        grim -g "$geom" "$FILE"
        unfreeze_screen
        post_capture "$FILE" "Area"
        if command -v notify-send &>/dev/null; then
            notify-send -e -a "Screenshot" "Tip" "Install swappy to draw arrows/text on screenshots: sudo apt install swappy" -u low
        fi
    fi
}

REC_META="/tmp/wf_rec_active.info"
# The script that is starting a recording (countdown, area selection, encoder tests): for those few
# seconds wf-recorder isn't running yet, but the key must still stop it rather than start another
REC_STARTER="${XDG_RUNTIME_DIR:-/tmp}/screenrec-starter.pid"

recording_active() {
    if pgrep -x wf-recorder &>/dev/null || pgrep -x wl-screenrec &>/dev/null; then
        return 0
    fi
    local pid
    pid=$(cat "$REC_STARTER" 2>/dev/null)
    [ -n "$pid" ] && [ "$pid" != "$$" ] && kill -0 "$pid" 2>/dev/null &&
        tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q "screenshot.sh"
}

# Helper: Unload any active loopback modules to prevent mic bleeding into desktop/speaker audio
cleanup_loopback() {
    # Our own audio modules only (the "Both" mix); never the user's other loopbacks
    if command -v pactl &>/dev/null; then
        if [ -f "$LOOPBACK_FILE" ]; then
            while read -r mod_id; do
                [ -n "$mod_id" ] && pactl unload-module "$mod_id" 2>/dev/null || true
            done < "$LOOPBACK_FILE"
        fi
        pactl list short modules 2>/dev/null | awk '/akimrec/ {print $1}' | while read -r mid; do
            pactl unload-module "$mid" 2>/dev/null || true
        done
    fi
    rm -f "$LOOPBACK_FILE"
    # The microphone volume lowered for the recording goes back to what it was
    if [ -f "$MIC_VOL_FILE" ]; then
        wpctl set-volume @DEFAULT_AUDIO_SOURCE@ "$(cat "$MIC_VOL_FILE")" 2>/dev/null || true
        rm -f "$MIC_VOL_FILE"
    fi
}

toggle_recording() {
    local REC_TARGET="${1:-ask}"          # area / screen from the capture bar; ask = choose with slurp
    # If already running (or still starting), STOP recording, filter noise, and clean up
    if recording_active; then
        # still starting: end that script first (its countdown, area selection or encoder test),
        # so it can't launch the recorder after this
        local starter
        starter=$(cat "$REC_STARTER" 2>/dev/null)
        if [ -n "$starter" ] && [ "$starter" != "$$" ] && kill -0 "$starter" 2>/dev/null; then
            kill "$starter" 2>/dev/null
            pkill -f "capture.py countdown" 2>/dev/null
            pkill -x slurp 2>/dev/null
            for _ in 1 2 3 4 5 6 7 8 9 10; do
                kill -0 "$starter" 2>/dev/null || break
                sleep 0.2
            done
        fi
        rm -f "$REC_STARTER"
        pkill -INT -x wf-recorder 2>/dev/null || true
        pkill -INT -x wl-screenrec 2>/dev/null || true
        pkill -f "record-border.py" 2>/dev/null || true
        
        cleanup_loopback

        local saved_mode=""
        local saved_file=""
        if [ -f "$REC_META" ]; then
            saved_mode=$(awk -F'|' '{print $1}' "$REC_META" 2>/dev/null || true)
            saved_file=$(awk -F'|' '{print $2}' "$REC_META" 2>/dev/null || true)
            rm -f "$REC_META"
        fi

        # Wait up to 5 seconds for recorder to exit cleanly and flush the MP4 trailer
        local wait_count=0
        while pgrep -x wf-recorder &>/dev/null || pgrep -x wl-screenrec &>/dev/null; do
            sleep 0.2
            wait_count=$((wait_count + 1))
            if [ "$wait_count" -ge 25 ]; then
                pkill -9 -x wf-recorder 2>/dev/null || true
                pkill -9 -x wl-screenrec 2>/dev/null || true
                break
            fi
        done

        echo "[$(date)] Stop requested. File: $saved_file, Mode: $saved_mode" >> /tmp/screenrec.log

        if command -v notify-send &>/dev/null; then
            if [ -n "$saved_file" ] && [ -s "$saved_file" ]; then
                notify-send -a "Screen Recorder" -u low -t 4000 -h string:x-canonical-private-synchronous:screenrec \
                    -i video-x-generic "Recording saved" "$(basename "$saved_file") in $VID_DIR"
            else
                [ -n "$saved_file" ] && rm -f "$saved_file"
                notify-send -a "Screen Recorder" -u low -t 2500 -h string:x-canonical-private-synchronous:screenrec \
                    -i video-x-generic "Recording cancelled" "It was stopped before it started"
            fi
        fi
        exit 0
    fi

    # Check recorder availability
    local RECORDER=""
    if command -v wf-recorder &>/dev/null; then
        RECORDER="wf-recorder"
    elif command -v wl-screenrec &>/dev/null; then
        RECORDER="wl-screenrec"
    fi

    if [ -z "$RECORDER" ]; then
        if command -v notify-send &>/dev/null; then
            notify-send -a "Screen Recorder" "Recorder Not Installed" "Install wf-recorder: <b>sudo apt install wf-recorder</b>" -u critical
        fi
        exit 1
    fi

    # 1. Ask for Audio Choice via quick rofi menu
    local opt_sys="󰓃  Device / System Audio (Desktop Sounds)"
    local opt_both="󰓃󰍬 Both (System Audio + Microphone)"
    local opt_none="󰝟  No Audio (Muted Video)"

    local audio_choice="" key=""
    # The sound chosen in the capture bar; otherwise the pill bar (remembers the last choice), or
    # the Rofi list when GTK layer-shell is missing
    case "${CAPTURE_SOUND:-}" in
        sys)  audio_choice="$opt_sys" ;;
        both) audio_choice="$opt_both" ;;
        none) audio_choice="$opt_none" ;;
    esac
    if [ -n "$audio_choice" ]; then
        :
    elif has_layer_shell; then
        key=$(python3 "$HOME/.config/hypr/scripts/overlay_menu.py" audio 2>/dev/null | tail -1)
        case "$key" in
            sys)  audio_choice="$opt_sys" ;;
            both) audio_choice="$opt_both" ;;
            none) audio_choice="$opt_none" ;;
            *)    audio_choice="" ;;
        esac
    else
        audio_choice=$(printf "%s\n%s\n%s" "$opt_sys" "$opt_both" "$opt_none" | \
            rofi -dmenu -i -p "󰍬 Audio Source" -theme "$HOME/.config/rofi/screenshot.rasi" || true)
    fi

    if [ -z "$audio_choice" ]; then
        # User cancelled audio prompt
        exit 0
    fi

    # Always clear existing loopbacks first so microphone is not leaking into output sinks
    cleanup_loopback

    # Discover devices accurately using wpctl inspect, pw-dump, or pactl
    local AUDIO_TARGET=""
    local SINK_NAME=""
    local MIC_NAME=""
    local MON_NAME=""

    if command -v python3 &>/dev/null; then
        read -r MON_NAME MIC_NAME SINK_NAME <<< "$(python3 -c "
import subprocess, json, sys

def cmd(args):
    try:
        return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL)
    except Exception:
        return ''

mon_target = ''
mic_target = ''
sink_name = ''

# Strategy 1: wpctl inspect (WirePlumber native - highest accuracy)
def wpctl_node(target):
    out = cmd(['wpctl', 'inspect', target])
    for line in out.splitlines():
        line = line.strip()
        if 'node.name' in line and '=' in line:
            return line.split('=', 1)[1].strip().strip('\"').strip(\"'\")
    return ''

wp_mic = wpctl_node('@DEFAULT_AUDIO_SOURCE@')
if wp_mic and 'output' not in wp_mic.lower() and not wp_mic.endswith('.monitor'):
    mic_target = wp_mic

wp_sink = wpctl_node('@DEFAULT_AUDIO_SINK@')
if wp_sink:
    sink_name = wp_sink
    mon_target = f'{wp_sink}.monitor'

# Strategy 2: pw-dump (Native PipeWire JSON)
if not mon_target or not mic_target:
    pw_raw = cmd(['pw-dump'])
    if pw_raw:
        try:
            data = json.loads(pw_raw)
            def_sink = ''
            def_source = ''
            for item in data:
                if item.get('type') == 'PipeWire:Interface:Metadata' and item.get('props', {}).get('metadata.name') == 'default':
                    for meta in item.get('metadata', []):
                        k = meta.get('key', '')
                        v = meta.get('value', {})
                        val_str = v.get('name', '') if isinstance(v, dict) else str(v)
                        if k == 'default.audio.sink':
                            def_sink = val_str
                        elif k == 'default.audio.source':
                            def_source = val_str

            sinks = []
            sources = []
            for item in data:
                if item.get('type') == 'PipeWire:Interface:Node':
                    props = item.get('info', {}).get('props', {})
                    mc = str(props.get('media.class', ''))
                    nn = str(props.get('node.name', ''))
                    if not nn:
                        continue
                    if 'Sink' in mc and not nn.endswith('.monitor'):
                        sinks.append(nn)
                    elif 'Source' in mc and not nn.endswith('.monitor') and 'output' not in nn.lower() and 'sink' not in nn.lower():
                        sources.append(nn)

            if not sink_name and def_sink:
                sink_name = def_sink
                mon_target = f'{def_sink}.monitor'
            elif not mon_target and sinks:
                sink_name = sinks[0]
                mon_target = f'{sinks[0]}.monitor'

            if not mic_target and def_source and not def_source.endswith('.monitor') and 'output' not in def_source.lower():
                mic_target = def_source
            elif not mic_target and sources:
                mic_target = sources[0]
        except Exception:
            pass

# Strategy 3: pactl
if not mon_target or not mic_target:
    p_sink = cmd(['pactl', 'get-default-sink']).strip()
    p_source = cmd(['pactl', 'get-default-source']).strip()
    p_sources = cmd(['pactl', 'list', 'short', 'sources'])

    monitors = []
    mics = []
    for line in p_sources.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            n = parts[1]
            if n.endswith('.monitor'):
                monitors.append(n)
            elif 'input' in n.lower() or not n.endswith('.monitor'):
                mics.append(n)

    if not mon_target:
        if p_sink:
            sink_name = p_sink
            mon_target = f'{p_sink}.monitor'
        elif monitors:
            mon_target = monitors[0]

    if not mic_target:
        if p_source and not p_source.endswith('.monitor') and 'output' not in p_source.lower():
            mic_target = p_source
        elif mics:
            mic_target = mics[0]

# Fallbacks
if not mon_target:
    mon_target = '@DEFAULT_AUDIO_SINK@.monitor'
if not mic_target:
    mic_target = '@DEFAULT_AUDIO_SOURCE@'

print(f'{mon_target} {mic_target} {sink_name}')
" 2>/dev/null || echo "@DEFAULT_AUDIO_SINK@.monitor @DEFAULT_AUDIO_SOURCE@ default")"
    else
        MON_NAME="@DEFAULT_AUDIO_SINK@.monitor"
        MIC_NAME="@DEFAULT_AUDIO_SOURCE@"
    fi

    # Optimize microphone hardware volume to eliminate fan clipping
    case "$audio_choice" in
        *"Both"*)
            if command -v wpctl &>/dev/null; then
                wpctl set-mute @DEFAULT_AUDIO_SOURCE@ 0 2>/dev/null || true
                local cur_vol
                cur_vol=$(wpctl get-volume @DEFAULT_AUDIO_SOURCE@ 2>/dev/null | awk '{print $2}' || echo "0.60")
                if awk "BEGIN {exit !($cur_vol > 0.70)}"; then
                    echo "$cur_vol" > "$MIC_VOL_FILE"          # put back when the recording stops
                    wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 0.65 2>/dev/null || true
                fi
            fi
            ;;
    esac

    local AUDIO_ARGS=()

    case "$audio_choice" in
        *"Device / System"*)
            AUDIO_TARGET="$MON_NAME"
            ;;
        *"Both"*)
            # A silent "Recording mix" device that receives the system sound and the microphone;
            # the recorder records that mix. Nothing is played back, so you don't hear yourself.
            if [ -n "$MIC_NAME" ] && command -v pactl &>/dev/null; then
                local ids=() id
                id=$(pactl load-module module-null-sink sink_name=akimrec_mix \
                    sink_properties=device.description=Recording-mix 2>/dev/null) && ids+=("$id")
                id=$(pactl load-module module-loopback source="$MON_NAME" sink=akimrec_mix latency_msec=30 \
                    source_dont_move=true sink_dont_move=true 2>/dev/null) && ids+=("$id")
                id=$(pactl load-module module-loopback source="$MIC_NAME" sink=akimrec_mix latency_msec=30 \
                    source_dont_move=true sink_dont_move=true 2>/dev/null) && ids+=("$id")
                printf '%s\n' "${ids[@]}" > "$LOOPBACK_FILE"
                # A new device must not become the default output
                [ -n "$SINK_NAME" ] && pactl set-default-sink "$SINK_NAME" 2>/dev/null
                AUDIO_TARGET="akimrec_mix.monitor"
            else
                AUDIO_TARGET="$MON_NAME"
            fi
            ;;
        *"No Audio"*)
            AUDIO_TARGET=""
            ;;
    esac

    if [ -n "$AUDIO_TARGET" ]; then
        if [ "$RECORDER" = "wf-recorder" ]; then
            AUDIO_ARGS=(--audio="$AUDIO_TARGET")
        else
            AUDIO_ARGS=(--audio --audio-device "$AUDIO_TARGET")
        fi
    fi

    # Record metadata and debug log
    echo "${audio_choice}|${REC_FILE}" > "$REC_META"
    echo "$$" > "$REC_STARTER"
    echo "[$(date)] Starting record: Choice='$audio_choice', Target='$AUDIO_TARGET', File='$REC_FILE', Mic='$MIC_NAME', Sink='$SINK_NAME', Mon='$MON_NAME'" >> /tmp/screenrec.log

    # 2. The area (or the whole screen). No notification here: it would still be on screen when
    #    the recording starts.
    local geom=""
    if [ "$REC_TARGET" != "screen" ]; then
        geom=$(slurp -d -b "#00000055" -c "#ff3366" -s "#00000000" -w 2 || true)
        if [ "$REC_TARGET" = "area" ] && [ -z "$geom" ]; then
            cleanup_loopback
            rm -f "$REC_META"
            exit 0
        fi
    fi

    # 3. If region selected, launch persistent red border overlay
    if [ -n "$geom" ]; then
        # Parse x, y, width, height from geom format "X,Y WxH"
        local pos=${geom% *}
        local dim=${geom#* }
        local gx=${pos%,*}
        local gy=${pos#*,}
        local gw=${dim%x*}
        local gh=${dim#*x}

        python3 "$HOME/.config/hypr/scripts/record-border.py" "$gx" "$gy" "$gw" "$gh" >/dev/null 2>&1 &
    fi

    # 3b. The delay chosen in the capture bar (none: it starts at once, once the bar has gone).
    #     The countdown is gone before the first frame.
    local lead="$CAPTURE_DELAY"
    [ "$lead" -gt 0 ] 2>/dev/null || sleep 0.3
    if ! wait_delay "Recording starts · Print or Super + Shift + R stops it" "$lead"; then
        pkill -f "record-border.py" 2>/dev/null || true
        cleanup_loopback
        rm -f "$REC_META"
        exit 0
    fi

    # 4. Start recording process. wf-recorder encodes on the graphics chip (VA-API) when it can,
    #    which keeps the CPU (and the fan) quiet; if that doesn't start, it encodes on the CPU.
    if [ "$RECORDER" = "wf-recorder" ]; then
        local GEOM_ARGS=() VIDEO_ARGS=()
        [ -n "$geom" ] && GEOM_ARGS=(-g "$geom")
        # Encoding on the graphics chip (VA-API) keeps the CPU and the fan quiet. Best: the chip also
        # turns the picture into nv12 (scale_vaapi). Some drivers can't (the free iHD driver on older
        # Intel chips has no video processing and encodes only in low-power mode): then the CPU does
        # the cheap colour conversion (format=nv12, then hwupload) and the chip still does the encoding. Each way is
        # tried once; the one that records is remembered.
        local VA_OK="$HOME/.cache/akim-dotfiles/recorder-vaapi" try drv dma ok=""
        local VA_BASE=(-c h264_vaapi -d /dev/dri/renderD128 -F "scale_vaapi=format=nv12:out_range=full")
        local tries=() d cpu_known=1
        # "cpu" remembered: none of the ways worked here, so don't test them again before every
        # recording (that was seconds of waiting). Tested again after a week, or once a video
        # driver is installed (a dri folder newer than the note).
        if [ "$(cat "$VA_OK" 2>/dev/null)" = cpu ] && [ -z "$(find "$VA_OK" -mtime +6 2>/dev/null)" ]; then
            for d in /usr/lib/*/dri /usr/lib/dri; do
                [ -d "$d" ] && [ "$d" -nt "$VA_OK" ] && cpu_known=""
            done
        else
            cpu_known=""
        fi
        [ -n "$cpu_known" ] && echo "[$(date)] VA-API didn't work here before: CPU straight away" >> /tmp/screenrec.log
        if [ -e /dev/dri/renderD128 ] && [ -z "$cpu_known" ]; then
            [ -s "$VA_OK" ] && tries+=("$(cat "$VA_OK")")
            # (ls fails if any of the paths is missing, so look for any output instead)
            [ -n "$(ls /usr/lib/*/dri/i965_drv_video.so /usr/lib/dri/i965_drv_video.so 2>/dev/null)" ] &&
                tries+=("i965|dmabuf" "i965|no-dmabuf")
            tries+=("default|dmabuf" "default|nv12-lowpower" "default|nv12")
        fi
        for try in "${tries[@]}"; do
            drv=${try%|*}; dma=${try#*|}
            case "$dma" in
                dmabuf)         VIDEO_ARGS=("${VA_BASE[@]}") ;;
                no-dmabuf)      VIDEO_ARGS=("${VA_BASE[@]}" --no-dmabuf) ;;
                nv12-lowpower)  VIDEO_ARGS=("${VA_BASE[@]:0:4}" --no-dmabuf -F "format=nv12,hwupload" -p low_power=1) ;;
                nv12)           VIDEO_ARGS=("${VA_BASE[@]:0:4}" --no-dmabuf -F "format=nv12,hwupload") ;;
                *)              continue ;;
            esac
            echo "[$(date)] trying VA-API: driver $drv, $dma" >> /tmp/screenrec.log
            if [ "$drv" = "default" ]; then
                wf-recorder "${GEOM_ARGS[@]}" -f "$REC_FILE" "${VIDEO_ARGS[@]}" "${AUDIO_ARGS[@]}" >>/tmp/screenrec.log 2>&1 &
            else
                LIBVA_DRIVER_NAME="$drv" wf-recorder "${GEOM_ARGS[@]}" -f "$REC_FILE" "${VIDEO_ARGS[@]}" "${AUDIO_ARGS[@]}" >>/tmp/screenrec.log 2>&1 &
            fi
            # A way that doesn't work ends within a moment: move on as soon as it does (the one
            # that works is recording from the start, so its 1.5 s check costs nothing)
            local rec_pid=$! n=0
            while [ "$n" -lt 15 ] && kill -0 "$rec_pid" 2>/dev/null; do
                sleep 0.1
                n=$((n + 1))
            done
            if kill -0 "$rec_pid" 2>/dev/null; then
                ok=1
                mkdir -p "${VA_OK%/*}" && echo "$try" > "$VA_OK"
                echo "[$(date)] encoding on the graphics chip (VA-API, driver $drv, $dma)" >> /tmp/screenrec.log
                break
            fi
            rm -f "$REC_FILE"
        done
        # On the CPU: a fast x264 preset (bigger file, a fraction of the work of the default one)
        local CPU_ARGS=(-c libx264 -p preset=superfast -p crf=23)
        if [ -z "$ok" ]; then
            [ ${#tries[@]} -gt 0 ] && mkdir -p "${VA_OK%/*}" && echo cpu > "$VA_OK"
            wf-recorder "${GEOM_ARGS[@]}" -f "$REC_FILE" "${CPU_ARGS[@]}" "${AUDIO_ARGS[@]}" >>/tmp/screenrec.log 2>&1 &
            echo "[$(date)] encoding on the CPU (x264 superfast)" >> /tmp/screenrec.log
        fi
    else
        if [ -n "$geom" ]; then
            wl-screenrec -g "$geom" -f "$REC_FILE" "${AUDIO_ARGS[@]}" &
        else
            wl-screenrec -f "$REC_FILE" "${AUDIO_ARGS[@]}" &
        fi
    fi

}

# 7. Color Picker (Hyprpicker with Python/PIL fallback)
pick_color() {
    local color=""
    if command -v hyprpicker &>/dev/null; then
        color=$(hyprpicker -n 2>/dev/null || true)
    fi

    # Fallback to grim + slurp single pixel + python PIL if hyprpicker is unavailable
    if [ -z "$color" ]; then
        local pt
        pt=$(slurp -p -d -b "#00000055" -c "#ffffff" || true)
        if [ -n "$pt" ]; then
            local tmp_pixel="/tmp/pixel_pick.png"
            grim -g "$pt" "$tmp_pixel" 2>/dev/null
            if [ -f "$tmp_pixel" ]; then
                color=$(python3 -c "
from PIL import Image
try:
    im = Image.open('$tmp_pixel')
    px = im.getpixel((0,0))
    print('#{:02x}{:02x}{:02x}'.format(px[0], px[1], px[2]))
except Exception:
    pass
" 2>/dev/null || true)
                rm -f "$tmp_pixel"
            fi
        fi
    fi

    if [ -n "$color" ]; then
        if command -v wl-copy &>/dev/null; then
            echo -n "$color" | wl-copy
        fi
        if command -v notify-send &>/dev/null; then
            notify-send -a "Color Picker" "Color Copied" "Hex: <b>$color</b>" -u normal
        fi
    fi
}

# Interactive Rofi Screenshot & Record Menu (with toggle support)
show_menu() {
    # While recording (or starting one), the same key stops it straight away (no menu that would
    # end up in the video)
    if recording_active; then
        toggle_recording
    fi
    # The capture bar; this rofi list only when GTK layer-shell is missing
    # (errors go to ~/.cache/akim-dotfiles/capture.log; if the bar fails, the list below opens)
    if has_layer_shell; then
        mkdir -p "$HOME/.cache/akim-dotfiles"
        python3 "$CAPTURE_PY" bar 2>>"$HOME/.cache/akim-dotfiles/capture.log" && exit 0
    fi

    # If menu is already open, toggle it off!
    if pgrep -x rofi >/dev/null; then
        pkill -x rofi
        exit 0
    fi

    # Save active window geometry before Rofi takes focus
    PREV_WINDOW_GEOM=$(get_active_window_geom 2>/dev/null || true)

    local is_recording="󰑋  Screen Record (Start / Stop)"
    if pgrep -x wf-recorder &>/dev/null || pgrep -x wl-screenrec &>/dev/null; then
        is_recording="󰓛  STOP Screen Recording (Active)"
    fi

    local opt_region="󰄀  Selection (Marquee Box)"
    local opt_screen="󰍹  Entire Screen"
    local opt_window="󱂬  Active Window"
    local opt_pick_win="󰒉  Select a Window"
    local opt_swappy="󰄄  Selection + Draw / Annotate"
    local opt_color="󱃚  Color Picker (Magnifier)"

    local selected
    selected=$(printf "%s\n%s\n%s\n%s\n%s\n%s\n%s" \
        "$opt_region" \
        "$opt_screen" \
        "$opt_window" \
        "$opt_pick_win" \
        "$opt_swappy" \
        "$is_recording" \
        "$opt_color" | \
        rofi -dmenu -i -p "󰄀 Capture" -theme "$HOME/.config/rofi/screenshot.rasi")

    case "$selected" in
        *"Selection (Marquee"*) capture_region ;;
        *"Entire Screen"*)       capture_full ;;
        *"Active Window"*)       capture_window ;;
        *"Select a Window"*)     capture_select_window ;;
        *"Selection + Draw"*)    capture_swappy ;;
        *"Screen Record"*|*"STOP Screen Recording"*) toggle_recording ;;
        *"Color Picker"*)        pick_color ;;
    esac
}

# Action dispatch
MODE="${1:-menu}"

case "$MODE" in
    menu|"")
        show_menu
        ;;
    region|area|selection)
        close_preview
        capture_region
        ;;
    text|ocr)
        close_preview
        capture_text
        ;;
    text-file)
        ocr_file "${2:-}"
        ;;
    record-area)
        toggle_recording area
        ;;
    record-screen)
        toggle_recording screen
        ;;
    full|screen)
        close_preview
        capture_full
        ;;
    window)
        close_preview
        capture_window
        ;;
    window-select|select-window)
        close_preview
        capture_select_window
        ;;
    swappy|edit|draw)
        close_preview
        capture_swappy
        ;;
    record|toggle-record|recording)
        toggle_recording
        ;;
    color|colorpicker)
        pick_color
        ;;
    *)
        echo "Usage: $0 [menu|region|full|window|window-select|swappy|text|record|record-area|record-screen|color]" >&2
        exit 1
        ;;
esac
