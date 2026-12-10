#!/bin/bash
# mic-mute.sh - Toggle the microphone, and say so (the pill at the bottom, or a notification)
exec "$(dirname "$0")/volume-control.sh" mic-mute
