#!/bin/bash
# install/tools.sh - the programs the dotfiles' features use, one per line: "package|what it is for"
# (Debian names). install/debian.sh installs them all; akim-update offers the missing ones.
# Word lists and text-reading languages follow the system language, with English and French always.

cat <<'EOF'
libspa-0.2-bluetooth|Bluetooth headphones can't play sound without it
xdg-desktop-portal-gtk|Files and other GTK4 apps need it to follow light/dark mode
wl-clipboard|copy and paste
cliphist|the clipboard history (Super + V)
grim|screenshots
slurp|choosing an area to capture
hyprpicker|the screen stays still while you choose an area to capture (and the colour picker)
wf-recorder|screen recording
ffmpeg|screen recording and video wallpapers
tesseract-ocr|"Copy text" in the capture bar reads the words in a picture with it
tesseract-ocr-eng|"Copy text" reads English
tesseract-ocr-fra|"Copy text" reads French
wtype|the on-screen keyboard (Super + K) types with it
wamerican|English word suggestions on the on-screen keyboard
wfrench|French word suggestions on the on-screen keyboard
python3-gi|the dotfiles' own apps (Settings, quick panel, keyboard...)
gir1.2-gtklayershell-0.1|the dotfiles' panels and menus
power-profiles-daemon|power profiles (battery saver / performance)
qrencode|Share Wi-Fi shows your network as a QR code with it
udiskie|USB sticks open by themselves (and the Open / Eject pill)
EOF

# the system language: its word list and its text reading
lang="${LANG:-en}"; lang="${lang%%.*}"
case "$lang" in
    de*) echo "wngerman|German word suggestions on the on-screen keyboard"; echo "tesseract-ocr-deu|\"Copy text\" reads German" ;;
    es*) echo "wspanish|Spanish word suggestions on the on-screen keyboard"; echo "tesseract-ocr-spa|\"Copy text\" reads Spanish" ;;
    it*) echo "witalian|Italian word suggestions on the on-screen keyboard"; echo "tesseract-ocr-ita|\"Copy text\" reads Italian" ;;
    pt_BR*) echo "wbrazilian|Portuguese word suggestions on the on-screen keyboard"; echo "tesseract-ocr-por|\"Copy text\" reads Portuguese" ;;
    pt*) echo "wportuguese|Portuguese word suggestions on the on-screen keyboard"; echo "tesseract-ocr-por|\"Copy text\" reads Portuguese" ;;
    nl*) echo "wdutch|Dutch word suggestions on the on-screen keyboard"; echo "tesseract-ocr-nld|\"Copy text\" reads Dutch" ;;
    en_GB*) echo "wbritish|British English word suggestions on the on-screen keyboard" ;;
    pl*) echo "wpolish|Polish word suggestions on the on-screen keyboard"; echo "tesseract-ocr-pol|\"Copy text\" reads Polish" ;;
    sv*) echo "wswedish|Swedish word suggestions on the on-screen keyboard"; echo "tesseract-ocr-swe|\"Copy text\" reads Swedish" ;;
    da*) echo "wdanish|Danish word suggestions on the on-screen keyboard"; echo "tesseract-ocr-dan|\"Copy text\" reads Danish" ;;
    nb*|no*) echo "wnorwegian|Norwegian word suggestions on the on-screen keyboard"; echo "tesseract-ocr-nor|\"Copy text\" reads Norwegian" ;;
    ca*) echo "wcatalan|Catalan word suggestions on the on-screen keyboard"; echo "tesseract-ocr-cat|\"Copy text\" reads Catalan" ;;
    uk*) echo "wukrainian|Ukrainian word suggestions on the on-screen keyboard"; echo "tesseract-ocr-ukr|\"Copy text\" reads Ukrainian" ;;
    ar*) echo "tesseract-ocr-ara|\"Copy text\" reads Arabic" ;;
esac
