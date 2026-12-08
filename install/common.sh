#!/bin/bash
# install/common.sh - Configuration deployment for akim-dotfiles (Debian)

set -o pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

die() {
    echo "ERROR: $*" >&2
    exit 1
}

warn() {
    echo "WARNING: $*" >&2
}

run_optional() {
    echo "--> $1"
    shift
    "$@" || warn "$1 failed (continuing)"
}

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"

backup_item() {
    local target="$1"
    if [ -e "$target" ] || [ -L "$target" ]; then
        local backup_path="${target}.backup-before-akim-dotfiles-${TIMESTAMP}"
        echo "--> Backing up $target to $backup_path"
        mv "$target" "$backup_path"
    fi
}

echo "=========================================================================="
echo " Deploying shared configuration files..."
echo "=========================================================================="

# 1. Base directories
echo "--> Creating target directories..."
mkdir -p "$HOME/.config"
mkdir -p "$HOME/.cache/wal"
mkdir -p "$HOME/.local/bin"
mkdir -p "$HOME/.local/share/themes"
mkdir -p "$HOME/.local/share/icons"
mkdir -p "$HOME/.local/share/fonts"

# User folders in the user's language: ~/Images and ~/Vidéos in French, ~/Bilder in German...
# (xdg-user-dirs). Everything uses these, never a hard-coded ~/Pictures or ~/Videos, so a French
# system doesn't end up with both "Images" and "Pictures".
command -v xdg-user-dirs-update &>/dev/null && xdg-user-dirs-update 2>/dev/null
xdg_folder() {   # xdg_folder PICTURES Pictures
    local d
    d=$(xdg-user-dir "$1" 2>/dev/null)
    if [ -n "$d" ] && [ "$d" != "$HOME" ]; then echo "$d"; else echo "$HOME/$2"; fi
}
PICTURES_DIR=$(xdg_folder PICTURES Pictures)
VIDEOS_DIR=$(xdg_folder VIDEOS Videos)
echo "--> Pictures folder: $PICTURES_DIR"

# Earlier versions always used ~/Pictures and ~/Videos: move what they put there into the
# user's real folders, then remove the English folder if nothing else is in it.
migrate_item() {   # migrate_item <old parent> <new parent> <name>
    local old="$1/$3" new="$2/$3"
    [ "$1" = "$2" ] && return 0
    [ -e "$old" ] || [ -L "$old" ] || return 0
    mkdir -p "$2"
    if [ -d "$old" ] && [ -d "$new" ]; then
        cp -rn "$old"/. "$new"/ && rm -rf "$old"
    elif [ ! -e "$new" ]; then
        mv "$old" "$new"
    fi
    echo "--> Moved $old to $new"
}
for name in wallpapers Screenshots akim-avatar.png; do migrate_item "$HOME/Pictures" "$PICTURES_DIR" "$name"; done
migrate_item "$HOME/Videos" "$VIDEOS_DIR" Recordings
for old in "$HOME/Pictures" "$HOME/Videos"; do
    [ "$old" != "$PICTURES_DIR" ] && [ "$old" != "$VIDEOS_DIR" ] && [ -d "$old" ] && rmdir "$old" 2>/dev/null \
        && echo "--> Removed the empty $old"
done
# current.jpg is a link to a wallpaper: after a move it must point into the new folder
if [ -L "$PICTURES_DIR/wallpapers/current.jpg" ] && [ ! -e "$PICTURES_DIR/wallpapers/current.jpg" ]; then
    ln -sf "$PICTURES_DIR/wallpapers/$(basename "$(readlink "$PICTURES_DIR/wallpapers/current.jpg")")" \
        "$PICTURES_DIR/wallpapers/current.jpg"
fi

mkdir -p "$PICTURES_DIR/wallpapers" "$PICTURES_DIR/Screenshots"

# 1b. JetBrainsMono Nerd Font check & installation (prevents broken icons/squares)
setup_nerd_fonts() {
    echo "--> Verifying JetBrainsMono Nerd Font..."
    mkdir -p "$HOME/.local/share/fonts"
    local has_font=false

    if ls "$HOME/.local/share/fonts"/JetBrainsMono*Nerd* >/dev/null 2>&1 || \
       ls "$HOME/.local/share/fonts"/JetBrains*Mono*Nerd* >/dev/null 2>&1 || \
       (command -v fc-list &>/dev/null && fc-list : family | grep -qi "JetBrainsMono Nerd Font"); then
        has_font=true
    fi

    if [ "$has_font" = false ]; then
        echo "--> Downloading & installing JetBrainsMono Nerd Font..."
        local font_dir="/tmp/jbm-nerd-font"
        mkdir -p "$font_dir"
        local archive="$font_dir/JetBrainsMono.tar.xz"
        local url="https://github.com/ryanoasis/nerd-fonts/releases/latest/download/JetBrainsMono.tar.xz"
        local downloaded=false

        if command -v curl &>/dev/null; then
            curl -fsSL "$url" -o "$archive" 2>/dev/null && downloaded=true
        elif command -v wget &>/dev/null; then
            wget -q --show-progress -O "$archive" "$url" 2>/dev/null && downloaded=true
        fi

        if [ "$downloaded" = true ] && [ -f "$archive" ]; then
            tar -xf "$archive" -C "$HOME/.local/share/fonts/" 2>/dev/null
            rm -rf "$font_dir"
            if command -v fc-cache &>/dev/null; then
                fc-cache -fv "$HOME/.local/share/fonts" >/dev/null 2>&1
            fi
            echo "--> JetBrainsMono Nerd Font installed successfully."
        else
            warn "Could not download JetBrainsMono Nerd Font automatically. Please install it into ~/.local/share/fonts/"
        fi
    else
        echo "--> JetBrainsMono Nerd Font is already installed."
    fi
}
setup_nerd_fonts

# 2. Cava + pywal16 integration
echo "--> Setting up Cava color theme integration with pywal16..."
mkdir -p "$HOME/.config/cava"
ln -sf "$HOME/.cache/wal/colors-cava" "$HOME/.config/cava/config"

# 3. Wallpapers & Avatar
REPO_WALLPAPERS_DIR="$REPO_ROOT/wallpapers"
TARGET_WALLPAPERS_DIR="$PICTURES_DIR/wallpapers"
TARGET_WALLPAPER="$TARGET_WALLPAPERS_DIR/current.jpg"

if [ -d "$REPO_WALLPAPERS_DIR" ]; then
    echo "--> Copying wallpapers from repo to $TARGET_WALLPAPERS_DIR..."
    find "$REPO_WALLPAPERS_DIR" -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.webp' \) -exec cp {} "$TARGET_WALLPAPERS_DIR/" \;
fi

# Lock screen picture: ~/.face (the usual place, also shown by GDM); never replace the user's own
if [ -f "$REPO_ROOT/assets/akim-avatar.png" ] && [ ! -e "$HOME/.face" ]; then
    echo "--> Installing the lock screen picture (~/.face)..."
    cp "$REPO_ROOT/assets/akim-avatar.png" "$HOME/.face"
fi

# Pick the first available wallpaper as default current.jpg (supports any filename, 1 to 100+ images)
first_wallpaper=$(find "$TARGET_WALLPAPERS_DIR" -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' -o -iname '*.webp' \) ! -name 'current.jpg' 2>/dev/null | sort | head -1)

if [ -n "$first_wallpaper" ]; then
    if [ ! -e "$TARGET_WALLPAPER" ]; then
        echo "--> Setting $(basename "$first_wallpaper") as current.jpg (symlink)..."
        ln -sf "$first_wallpaper" "$TARGET_WALLPAPER"
    fi
elif [ ! -f "$TARGET_WALLPAPER" ]; then
    echo "--> Generating fallback background..."
    python3 -c "
from PIL import Image
img = Image.new('RGB', (1920, 1080), color='#1e1e2e')
img.save('$TARGET_WALLPAPER', 'JPEG')
" || warn "Failed to create fallback wallpaper"
fi

# 4. Oh My Zsh
if [ ! -f "$HOME/.oh-my-zsh/oh-my-zsh.sh" ]; then
    echo "--> Installing Oh My Zsh..."
    RUNZSH=no CHSH=no sh -c "$(curl -fsSL https://raw.githubusercontent.com/ohmyzsh/ohmyzsh/master/tools/install.sh)" "" --unattended \
        || warn "Oh My Zsh installation failed"
fi

if [ -d "$HOME/.oh-my-zsh/themes" ]; then
    echo "--> Installing the Oh My Zsh themes (akim-blocks, akim-frame, akim-right, fishy)..."
    for theme in akim-blocks akim-frame akim-right fishy; do
        [ -f "$REPO_ROOT/omz-custom/themes/$theme.zsh-theme" ]             && cp "$REPO_ROOT/omz-custom/themes/$theme.zsh-theme" "$HOME/.oh-my-zsh/themes/"
    done
fi

if [ -n "$(command -v zsh 2>/dev/null)" ] && [ "$SHELL" != "$(command -v zsh)" ]; then
    echo "--> Setting zsh as default shell..."
    if sudo usermod -s "$(command -v zsh)" "$USER" 2>/dev/null; then
        echo "--> Default shell changed to zsh (effective after next login)."
    elif command -v chsh &>/dev/null && chsh -s "$(command -v zsh)" < /dev/null 2>/dev/null; then
        echo "--> Default shell changed to zsh (effective after next login)."
    else
        warn "Could not change default shell automatically. Run manually: chsh -s \$(command -v zsh)"
    fi
fi

# 5. Deploy configurations with safe backups
echo "--> Deploying .config files (with automatic backups)..."
cd "$REPO_ROOT" || die "Cannot change directory to $REPO_ROOT"

# Choices made in Settings and the shortcut / app overrides live inside these folders: keep them
# across a reinstall (the rest of each old folder still goes to the backup)
USER_STATE=(
    hypr/user-settings.hl hypr/user-apps.hl hypr/user-binds.hl hypr/cursor-theme
    hypr/power-menu-style hypr/wallpaper-transition hypr/wallpaper-picker-style hypr/desktop-extras.json hypr/nightlight hypr/idle.json hypr/boot-screens-auto kitty/opacity.conf hypr/screens.json hypr/overview-style
    hypr/hyprlock/active.conf
    waybar/layout.json
)
STATE_KEEP=$(mktemp -d)
for f in "${USER_STATE[@]}"; do
    if [ -e "$HOME/.config/$f" ]; then
        mkdir -p "$STATE_KEEP/$(dirname "$f")"
        cp -rp "$HOME/.config/$f" "$STATE_KEEP/$f"
    fi
done

for item in .config/*; do
    [ -e "$item" ] || continue
    base_name=$(basename "$item")
    target_dir="$HOME/.config/$base_name"
    backup_item "$target_dir"
    cp -r "$item" "$HOME/.config/" || die "Failed to copy $item"
done

cp -rp "$STATE_KEEP"/. "$HOME/.config/" 2>/dev/null && echo "--> Kept your settings (theme, bar, shortcuts, lock screen...)"
rm -rf "$STATE_KEEP"

# Configs that need a real folder path: point them at the user's Pictures folder
for f in "$HOME/.config/waypaper/config.ini" "$HOME/.config/swappy/config"; do
    [ -f "$f" ] && sed -i -e "s|~/Pictures|$PICTURES_DIR|g" -e "s|\$HOME/Pictures|$PICTURES_DIR|g" "$f"
done

# Ensure user-settings.hl / user-apps.hl exist so Hyprland never errors on startup
touch "$HOME/.config/hypr/user-settings.hl" "$HOME/.config/hypr/user-apps.hl" "$HOME/.config/hypr/user-binds.hl"

backup_item "$HOME/.zshrc"
cp "$REPO_ROOT/.zshrc" "$HOME/.zshrc" || die "Failed to copy .zshrc"

# 6. GTK Theme synchronization
sync_gtk_settings() {
    local settings theme icon search_dirs

    for settings in "$HOME/.config/gtk-3.0/settings.ini" "$HOME/.config/gtk-4.0/settings.ini"; do
        [ -f "$settings" ] || continue

        search_dirs="$HOME/.themes $HOME/.local/share/themes /usr/share/themes"
        theme=$(find $search_dirs -maxdepth 1 -type d \( \
            -iname 'catppuccin*mocha*blue*' -o \
            -iname 'Catppuccin*Mocha*Blue*' -o \
            -iname 'Catppuccin-Mocha-Standard-Blue-Dark' \
            \) 2>/dev/null | head -1)
        if [ -z "$theme" ]; then
            theme=$(find $search_dirs -maxdepth 1 -type d -iname '*catppuccin*mocha*' 2>/dev/null | head -1)
        fi
        if [ -n "$theme" ]; then
            theme=$(basename "$theme")
            sed -i "s/^gtk-theme-name=.*/gtk-theme-name=${theme}/" "$settings"
            echo "--> GTK theme set to: $theme ($settings)"
        else
            theme="Adwaita-dark"
            sed -i "s/^gtk-theme-name=.*/gtk-theme-name=${theme}/" "$settings"
            echo "--> Catppuccin theme not found; using built-in Adwaita-dark ($settings)"
        fi

        if [ "$settings" = "$HOME/.config/gtk-3.0/settings.ini" ]; then
            icon="Papirus-Dark"
            if [ -d "/usr/share/icons/$icon" ] || [ -d "$HOME/.icons/$icon" ] || [ -d "$HOME/.local/share/icons/$icon" ]; then
                sed -i "s/^gtk-icon-theme-name=.*/gtk-icon-theme-name=${icon}/" "$settings"
                echo "--> GTK icon theme set to: $icon"
            else
                warn "Papirus-Dark icon theme not found — check gtk-3.0/settings.ini manually"
            fi
        fi
    done

    # Synchronize dark theme to root & system-wide GTK configs (for GParted, Synaptic, etc.)
    echo "--> Synchronizing GTK Dark Theme for root & administrative applications..."
    if command -v sudo &>/dev/null; then
        sudo mkdir -p /root/.config/gtk-3.0 /root/.config/gtk-4.0 /etc/gtk-3.0 /etc/gtk-4.0 2>/dev/null || true
        [ -f "$HOME/.config/gtk-3.0/settings.ini" ] && sudo cp "$HOME/.config/gtk-3.0/settings.ini" /root/.config/gtk-3.0/ 2>/dev/null || true
        [ -f "$HOME/.config/gtk-3.0/settings.ini" ] && sudo cp "$HOME/.config/gtk-3.0/settings.ini" /etc/gtk-3.0/ 2>/dev/null || true
        [ -f "$HOME/.config/gtk-4.0/settings.ini" ] && sudo cp "$HOME/.config/gtk-4.0/settings.ini" /root/.config/gtk-4.0/ 2>/dev/null || true
        [ -f "$HOME/.config/gtk-4.0/settings.ini" ] && sudo cp "$HOME/.config/gtk-4.0/settings.ini" /etc/gtk-4.0/ 2>/dev/null || true
        if [ -f "$HOME/.config/gtk-3.0/gtk.css" ]; then
            sudo cp "$HOME/.config/gtk-3.0/gtk.css" /root/.config/gtk-3.0/ 2>/dev/null || true
            sudo cp "$HOME/.config/gtk-3.0/gtk.css" /etc/gtk-3.0/ 2>/dev/null || true
        fi
        if [ -d "$HOME/.local/share/themes" ]; then
            sudo cp -rn "$HOME/.local/share/themes"/* /usr/share/themes/ 2>/dev/null || true
        fi
    fi

    # Set GNOME / XDG interface color-scheme to prefer-dark for portals and browsers
    if command -v gsettings &>/dev/null; then
        echo "--> Configuring system interface to prefer-dark via gsettings..."
        local active_gtk_theme="${theme:-Adwaita-dark}"
        gsettings set org.gnome.desktop.interface color-scheme 'prefer-dark' 2>/dev/null || true
        gsettings set org.gnome.desktop.interface gtk-theme "$active_gtk_theme" 2>/dev/null || true
        gsettings set org.gnome.desktop.interface icon-theme 'Papirus-Dark' 2>/dev/null || true
    fi
}
sync_gtk_settings

# Folder icons in the wallpaper's color: a private icon theme in ~/.local/share/icons
# (Papirus-Akim); the system icon folders are never modified
python3 "$HOME/.config/hypr/scripts/apply-papirus-color.py" --force 2>/dev/null || true

# 7. Kvantum Theme for Qt
echo "--> Setting up Kvantum theme for Qt applications..."
if [ ! -d "$HOME/.config/Kvantum/catppuccin-mocha-blue" ]; then
    git clone --depth 1 https://github.com/catppuccin/Kvantum.git /tmp/catppuccin-kvantum 2>/dev/null || warn "Failed to clone Kvantum Catppuccin theme"
    if [ -d "/tmp/catppuccin-kvantum/themes/catppuccin-mocha-blue" ]; then
        mkdir -p "$HOME/.config/Kvantum"
        cp -r /tmp/catppuccin-kvantum/themes/catppuccin-mocha-blue "$HOME/.config/Kvantum/" 2>/dev/null
    fi
    rm -rf /tmp/catppuccin-kvantum
fi
if command -v kvantummanager &>/dev/null; then
    kvantummanager --set catppuccin-mocha-blue 2>/dev/null || true
fi

# 8. Set execute permissions on all custom scripts
echo "--> Making custom scripts executable..."
chmod +x "$HOME/.config/hypr/scripts/"*.sh 2>/dev/null || true
chmod +x "$HOME/.config/hypr/scripts/"*.py 2>/dev/null || true
chmod +x "$HOME/.config/hypr/scripts/wallfx/"* 2>/dev/null || true
chmod +x "$HOME/.config/waybar/scripts/"*.sh 2>/dev/null || true
chmod +x "$HOME/.config/waybar/scripts/"*.py 2>/dev/null || true

# Build the live Waybar config from the chosen theme + position (kept across reinstalls)
python3 "$HOME/.config/waybar/scripts/layout.py" \
    || warn "Waybar layout generation failed — run: ~/.config/waybar/scripts/layout.py"
chmod +x "$HOME/.config/swaync/"*.sh 2>/dev/null || true
chmod +x "$HOME/.config/swaync/"*.py 2>/dev/null || true
chmod +x "$HOME/.config/waypaper/wallpaper_script.sh" 2>/dev/null || true

# 8b. Sync web app icons for Rofi & system
if [ -x "$HOME/.config/hypr/scripts/sync-app-icons.sh" ]; then
    echo "--> Syncing web app icons for Rofi..."
    "$HOME/.config/hypr/scripts/sync-app-icons.sh" 2>/dev/null || true
fi

# 9. Generate dynamic pywal theme
echo "--> Generating initial color scheme from wallpaper..."
if [ -x "$HOME/.config/hypr/scripts/apply-pywal-theme.sh" ]; then
    "$HOME/.config/hypr/scripts/apply-pywal-theme.sh" "$TARGET_WALLPAPER" \
        || warn "Initial pywal theme generation failed — run: ~/.config/hypr/scripts/apply-pywal-theme.sh"
    # Pre-generate palettes for the other wallpapers so switching is instant
    echo "--> Caching color palettes for all wallpapers (background)..."
    nohup nice -n 19 "$HOME/.config/hypr/scripts/apply-pywal-theme.sh" --precache >/dev/null 2>&1 &
fi

# Boot menu (GRUB) and start-up animation (Plymouth) from the wallpaper and the user's name
# (Settings -> Wallpaper -> Boot screens: Sync / Reset)
if command -v update-grub &>/dev/null; then
    echo "--> Boot menu and start-up animation..."
    python3 "$HOME/.config/hypr/scripts/boot-screens.py" sync --sudo \
        || warn "Boot screens not changed — Settings -> Wallpaper -> Boot screens -> Sync"
fi

# 11. Configure Nautilus 'Open in Kitty' extension with keyboard shortcut
setup_nautilus_kitty() {
    echo "--> Configuring Nautilus 'Open in Kitty' extension with shortcut support..."
    mkdir -p "$HOME/.local/share/nautilus-python/extensions"
    curl -sSL "https://raw.githubusercontent.com/Stunkymonkey/nautilus-open-any-terminal/master/nautilus_open_any_terminal/nautilus_open_any_terminal.py" \
        -o "$HOME/.local/share/nautilus-python/extensions/nautilus_open_any_terminal.py" 2>/dev/null || true
    
    if command -v gsettings &>/dev/null; then
        gsettings set com.github.stunkymonkey.nautilus-open-any-terminal terminal 'kitty' 2>/dev/null || true
        gsettings set com.github.stunkymonkey.nautilus-open-any-terminal keybindings '<Shift>F4' 2>/dev/null || true
        gsettings set com.github.stunkymonkey.nautilus-open-any-terminal new-tab false 2>/dev/null || true
    fi
}
setup_nautilus_kitty

# akim-update: later updates in one command (pull + copy only what changed, settings kept)
ln -sf "$REPO_ROOT/install/update.sh" "$HOME/.local/bin/akim-update" 2>/dev/null     && chmod +x "$REPO_ROOT/install/update.sh" && echo "--> Update later with: akim-update"
ln -sf "$REPO_ROOT/install/vmware-fix.sh" "$HOME/.local/bin/vmware-fix" 2>/dev/null && chmod +x "$REPO_ROOT/install/vmware-fix.sh"

echo "=========================================================================="
echo " Common configuration deployment complete."
echo "=========================================================================="
