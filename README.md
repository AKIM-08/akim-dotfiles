# akim-dotfiles

A Hyprland desktop for **Debian 13 (Trixie)** where everything takes its colors from the wallpaper.
Change the wallpaper and the bar, terminal, menus, notifications, lock screen, GTK and Qt apps,
and even `btop`, `cava` and the terminal prompt follow, in about a second, without reloading
anything.

Built on a 14" laptop with a French AZERTY keyboard; it works on any single-screen Debian machine
and in any language.

## What you get

| | |
|---|---|
| **Theme from the wallpaper** | pywal16 palettes, cached per wallpaper so switching is instant. Light or dark: *Auto* gives bright wallpapers a light desktop, or keep it always light / always dark, and optionally dark from sunset to sunrise (times from your timezone) (Settings → Wallpaper, `Super + Shift + L`). Applied live to Waybar, kitty (and everything open in it), Rofi, SwayNC, GTK 3/4, Qt, hyprlock, Hyprland borders, btop, cava, Papirus folder icons and Discord (pywal-discord). |
| **Animated wallpapers** | GIFs and videos (MP4, WebM) in the wallpapers folder play behind your windows, full-screen ones included. The colors come from a still frame. On battery they pause (or show the still frame, or keep playing: Settings → Wallpaper). Videos need mpvpaper, built by the installer or from Settings. |
| **Wallpaper transitions** | *Outline*: characters are drawn first, then the scene fills in around them (optional AI model, see below). *Classic*: awww wipes and waves. |
| **8 bar styles** | Default, Line, Zen, Experimental, Capsule, Powerline, Dock (hides until you touch the screen edge) and Island (an iOS-style dynamic island at the top). Any edge, three sizes, adjustable gap. |
| **Settings app** (`Super + H`) | Bar, wallpaper transition, lock screen, menus, terminal prompt, display, night light, Wi-Fi, Bluetooth, sound, power, mouse, language and keyboard, default apps, and every keyboard shortcut (rebindable). |
| **Quick panel** (`Super + N`) | Live music card, Wi-Fi, Bluetooth, mute, mic, do-not-disturb, night light, caffeine, dark mode, screenshot, volume and brightness sliders. |
| **Welcome tour** | At the first login: wallpaper, light or dark, bar style and five shortcuts to try, every choice applied as you click. Settings → About → Show the tour again. |
| **Updates in Settings** | Settings → About lists what changed on GitHub and updates in one click (your settings are kept), and counts the system package updates. |
| **Little pop-ups at the bottom** | Like the volume one: Caps Lock, a keyboard layout switch, the power profile, the mic on/off, and Bluetooth headphones connecting with their battery (a warning at 20% and 10%). Settings → Appearance → Desktop turns them off with the volume one. |
| **USB sticks** | Plugging one in shows a pill with Open and Eject. Eject finishes the copying first (with a bar) and says when it's safe to unplug; pulling one out mid-copy warns you. |
| **Share Wi-Fi** (Share next to your network in the Wi-Fi menu, or the palette) | Your network as a QR code: a phone's camera joins it. Show or copy the password (kept out of the clipboard history). |
| **Check my setup** (Settings → About, or the palette) | Finds missing programs and files, scripts that can't run, stopped helpers, broken shortcuts and Hyprland errors, with a Fix button for each. |
| **Send a report** (Settings → About, or the palette) | The system, those checks and the recent logs in one text, copied and saved as `~/akim-report.txt`: paste it to whoever helps you. Your home folder and user name are hidden. |
| **Focus timer** (click it on the bar, the quick panel's timer button, or "focus" in the palette) | Rounds of work and breaks (25/5, 50/10, 90 min or your own). The time left shows next to the workspaces (right click pauses); Do Not Disturb is on while you focus and a soft sound marks each break. |
| **Calendar and weather** (click the clock) | The month (scroll for others), the weather now and for four days (Open-Meteo, no account), and today's sunrise and dark time. |
| **On-screen keyboard** (`Super + K`, or the keyboard button in the quick panel) | For a broken keyboard or a touch screen: a full AZERTY keyboard across the bottom (windows make room), or a small one you drag anywhere, resize from its corner and make see-through by scrolling on its bar. Keys follow your layout (AZERTY, QWERTY, QWERTZ), word suggestions in your language (the installer adds its word list), emoji and clipboard, Ctrl / Alt / Super shortcuts. It types into the window you were in, in the wallpaper's colours. |
| **System monitor** (`Super + T`) | Live graphs for CPU (and each thread), memory, network, disk, battery and the graphics chip, over the last minute, 5 minutes or hour, and the programs using the most (End closes one). Two views: a panel, and a column on the right that windows make room for (also a click on the bar's CPU or memory). |
| **Command palette** (`Super + Space`) | One search for apps, every setting, actions (lock, dark mode, Wi-Fi, screenshot...), shortcuts, files, sums (`12*7`), emoji (`:heart`) and commands (`> htop`). The things you use most come first. |
| **Launcher** (`Super + Q`) | Apps and files in one window; `Tab` switches between them, `Ctrl + Enter` opens a folder. |
| **Lock screen** | Four designs (Classic, Clock, Card, Minimal), picked in Settings. |
| **Power menu** (`Super + Esc`) | Radial or cards, asks again before shutdown, reboot and log out. |
| **Terminal** | kitty with a thin cursor that leaves a short trail, three zsh prompts (`prompt-style blocks / frame / right`), fzf, zoxide, eza, a fastfetch dashboard with usage meters, btop and cava in the wallpaper colors. |
| **Laptop care** | Power profiles, caffeine, night light, dim / lock / suspend on idle, hibernate before the battery runs out. |

## Requirements

- **Debian 13 (Trixie)**, Testing or Sid. Bookworm works with backports, with older Hyprland.
- **Parrot OS 7** (built on Debian 13) works the same way: the installer uses Debian's names for the release underneath.
- **Ubuntu 25.04 or newer** (26.04 LTS recommended), and systems built on it. Ubuntu 24.04 has no Hyprland package. The installer turns on the `universe` section, where Hyprland is.
- A user with `sudo`, and an internet connection during the install.
- Intel or AMD graphics. **NVIDIA**: see [NVIDIA](#nvidia) below.

Your current desktop and login screen (GNOME and GDM, Parrot's desktop and its login screen...) stay installed and working: Hyprland is added as another session on the login screen.

## Install

```bash
git clone https://github.com/AKIM-08/akim-dotfiles.git
cd akim-dotfiles
./install.sh
```

Run it as your normal user, not with `sudo`; it asks for your password when it needs it. It takes
a while the first time (it builds `awww` from source). Everything it prints is also saved to
`~/.cache/akim-dotfiles-install.log`.

Then log out, choose **Hyprland** in the login screen's session menu (the gear icon), and log in.
`Super + H` opens Settings, `Super + G` lists every shortcut.

What the installer does:

- Installs the packages (APT, plus `pywal16` and `waypaper` with pipx), the JetBrainsMono Nerd
  Font, the Catppuccin GTK and Kvantum themes and Papirus icons.
- Copies the configs into `~/.config`. **Every folder it replaces is backed up first**
  (`<folder>.backup-before-akim-dotfiles-<date>`), and so is `~/.zshrc`.
- Puts the wallpapers in `wallpapers/` inside **your** Pictures folder: the one your system
  language uses (`~/Pictures`, `~/Images` in French, `~/Bilder` in German...). Screenshots go to
  `<Pictures>/Screenshots`, screen recordings to `<Videos>/Recordings`.
- Registers the Hyprland session and sets up PAM so hyprlock accepts your password.
- Makes zsh your shell with Oh My Zsh.

### Update

```bash
akim-update
```

It pulls the latest version, copies only the files that changed, restarts what needs it (bar,
notifications, desktop widgets) and tells you if Hyprland finds a problem in its config.
`akim-update --check` only says whether an update is waiting; `akim-update --dry-run` lists the
files it would copy. If the command isn't found yet, run it once as
`bash ~/akim-dotfiles/install/update.sh`.

Kitty is installed from its official build when Debian's is too old (Debian 13 has 0.41; the
draggable scrollbar needs 0.43). apt doesn't update that one: `akim-update` does, or run
`kitty-update` on its own. `bash ~/akim-dotfiles/install/kitty-latest.sh --remove` goes back to
Debian's kitty.

When the installer itself changed (new packages), `akim-update` tells you to run it again:

```bash
cd akim-dotfiles
./install.sh
```

Both **keep your choices**: bar theme and position, lock screen, power menu style, wallpaper
transition, night light, pointer size, desktop widgets, shortcuts you changed, and your default
apps.

### Undo

```bash
./install.sh --rollback
```

Puts back the configuration you had before the first install (the oldest backup of each folder).

## Shortcuts

`Super` is the Windows key. Workspaces use the number row: on AZERTY that is
`Super + & é " ' ( - è _ ç à`.

| Keys | Action |
|---|---|
| `Super + Return` | Terminal (kitty) |
| `Super + T` | System monitor (1 2 switch view) |
| `Super + K` | On-screen keyboard |
| `Super + Space` | Command palette: search apps, settings, actions, files, sums, emoji |
| `Super + Q` | Launcher (apps and files) |
| `Super + F` | Files (Nautilus) |
| `Super + B` | Web browser |
| `Super + A` | Close the window |
| `Alt + Tab` | Window overview (carousel): hold Alt, tap Tab to move, let go to jump; type to find a window |
| `Super + W` | Wallpaper picker |
| `Super + Alt + ←` / `→` | Previous / next wallpaper |
| `Super + N` | Quick panel |
| `Super + Shift + N` | Notifications |
| `Super + H` | Settings |
| `Super + Shift + H` | Quick settings (Rofi) |
| `Super + Shift + T` | Bar style |
| `Super + Shift + D` | Screens: extend, same picture or only one (HDMI, USB-C) |
| `Super + G` | Shortcut list |
| `Super + V` | Clipboard: list and a large preview; filters, pins, paste into the window (Ctrl + Enter); password-manager copies are never kept |
| `Print` or `Super + P` | Capture bar: area, window, screen, draw, copy text (OCR), colour, record; delay and sound. The same key stops a recording |
| `Super + Shift + P` / `Super + Alt + P` | Screenshot of a region / the whole screen |
| `Super + Shift + R` | Record the screen |
| `Super + L` | Lock |
| `Super + Esc` | Power menu |
| `Super + Tab` | Float the window, centered |
| `Super + Shift + F` | Fullscreen |
| `Super + S` / `Super + Shift + S` | Show the scratchpad / send the window to it |
| `Super + Shift + L` | Light / dark desktop |
| `Super + C` | Caffeine (stay awake) |
| `Super + F12` | Power profile |
| `Super + M` | Log out of Hyprland |

Change any of them in **Settings → Shortcuts**: click *Change* and press the new keys. Your changes
live in `~/.config/hypr/user-binds.hl` and survive updates.

## Everyday use

**Wallpapers.** Drop images (`.jpg`, `.png`, `.webp`, any name) into `<Pictures>/wallpapers`.
They get a cached palette in the background, so switching to them is instant. Use images at least
as large as your screen.

**Outline transition.** For the transition that draws people and characters first, install the
detection models once:

```bash
~/.config/hypr/scripts/wallfx/wallfx-setup.sh
```

(a few hundred MB in `~/.local/share/wallfx`; `--remove` uninstalls it). Pick *Outline* or *Classic* in
Settings → Appearance → Wallpaper.

**Terminal prompt.** `prompt-style blocks`, `prompt-style frame` or `prompt-style right`, or
Settings → Appearance → Terminal. `fastfetch` shows the system dashboard.

**Language.** Settings → Language & region changes the system language (asks for your password;
apps you open afterwards use it at once, apps already open once reopened, the login screen at the
next login) and the keyboard layout (immediately; two layouts switch with
`Alt + Shift`).

**Idle.** By default the screen dims after 10 minutes, locks and turns off after 15, and the
laptop sleeps after 20. Set each time separately on battery and plugged in (or *Never*) in
Settings → Power → When idle. On battery it also hibernates before running empty (needs swap).

**Boot screens.** The boot menu (GRUB) shows your wallpaper with the entries in a dark column, and
the start-up animation (Plymouth) shows it blurred with a spinning ring and your name (the one set
on your account). The installer sets them up. In Settings → Wallpaper → Boot screens, *Follow the wallpaper*
updates them by themselves after each wallpaper change (asks for your password once, to allow only
that update without it), *Sync* updates them now, *Reset* goes back to Debian's.

**Updating.** `akim-update` updates the dotfiles and kitty; `kitty-update` updates only kitty.
See [Update](#update).

## Customising

Your own changes are safest in these files, which updates never replace:

| File | For |
|---|---|
| `~/.config/hypr/user-settings.hl` | Any Hyprland setting (Settings writes here too) |
| `~/.config/hypr/user-binds.hl` | Your shortcuts |
| `~/.config/hypr/user-apps.hl` | Default terminal and file manager |

Everything else is in the repo:

```
.config/
├── hypr/            Hyprland, hyprlock (4 designs), hypridle, and the scripts:
│   └── scripts/     settings.py, quickpanel.py, island.py, apply-pywal-theme.sh, wallfx/ ...
├── waybar/          bar themes (themes/<name>/), layout.py builds the live config
├── rofi/            launcher and menus
├── kitty/  swaync/  fastfetch/  btop/  wal/ (pywal templates)  gtk-3.0/  gtk-4.0/  qt5ct/  qt6ct/
omz-custom/themes/   the three zsh prompts
wallpapers/          the wallpapers copied on install
install/             debian.sh (packages), common.sh (configs), rollback.sh
```

## NVIDIA

Uncomment these two lines near the top of `~/.config/hypr/hyprland.hl`, then log out and back in:

```
env = LIBVA_DRIVER_NAME,nvidia
env = __GLX_VENDOR_LIBRARY_NAME,nvidia
```

## Troubleshooting

| Problem | Try |
|---|---|
| The install stopped with an error | Read `~/.cache/akim-dotfiles-install.log`, fix the reported step, run `./install.sh` again |
| No bar | `~/.config/waybar/scripts/launch.sh` |
| Colors didn't follow the wallpaper | `~/.config/hypr/scripts/apply-pywal-theme.sh` |
| A red error banner at the top | A line in `~/.config/hypr/user-settings.hl` or `user-binds.hl` is not valid for your Hyprland version |
| Outline transition does nothing | Run `wallfx-setup.sh` (above); the last run is logged in `~/.cache/wallfx/last.log` |
| Bluetooth missing | `sudo systemctl enable --now bluetooth` |
| Language didn't change | Log out and back in; the new language applies at login |
| VMware Workstation closes when you click into a VM | `vmware-fix` (ignores the keyboard error XWayland sends it; `vmware-fix remove` undoes it) |

## Credits

Hyprland, Waybar, Rofi, SwayNC, kitty, hyprlock / hypridle, awww, pywal16, waypaper, Catppuccin,
Papirus, Breeze cursors, JetBrainsMono Nerd Font, Oh My Zsh, fastfetch, btop, cava, and the
`isnet` segmentation models used by the outline transition.
