#!/bin/bash
# vmware-fix.sh [install|remove|status] - Stop VMware Workstation from closing when you click into a VM.
#
# Under Hyprland, XWayland answers one of VMware's keyboard requests (XKEYBOARD GetMap:
# request 135, minor 8) with BadValue, and GTK quits on any X error. This builds a tiny
# library that is loaded only into VMware and ignores exactly that error; every other
# error is handled as usual. Nothing under /usr is changed.
#   ~/.local/lib/vmware-xkb-fix.so                   the library
#   ~/.local/bin/vmware                              starts /usr/bin/vmware with it
#   ~/.local/share/applications/vmware-workstation.desktop   the app launcher uses it too
# `vmware-fix remove` deletes the three files.

LIB="$HOME/.local/lib/vmware-xkb-fix.so"
BIN="$HOME/.local/bin/vmware"
DESK="$HOME/.local/share/applications/vmware-workstation.desktop"
SYS_DESK=/usr/share/applications/vmware-workstation.desktop
MARK="made by vmware-fix"

if [ -t 1 ]; then G=$'\e[32m'; Y=$'\e[33m'; N=$'\e[0m'; else G= Y= N=; fi
ok()   { printf '%s✓%s %s\n' "$G" "$N" "$*"; }
fail() { printf '%s!%s %s\n' "$Y" "$N" "$*" >&2; exit 1; }

install_fix() {
    [ -x /usr/bin/vmware ] || fail "VMware Workstation isn't installed (no /usr/bin/vmware)."
    command -v gcc >/dev/null || fail "gcc is needed to build the fix: sudo apt install gcc"
    mkdir -p "${LIB%/*}" "${BIN%/*}" "${DESK%/*}"

    src=$(mktemp --suffix=.c) || fail "Couldn't create a temporary file."
    cat > "$src" <<'EOF'
/* vmware-xkb-fix: ignore XKEYBOARD GetMap BadValue (request 135, minor 8) so GTK doesn't exit. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <pthread.h>
typedef struct { int type; void *display; unsigned long resourceid; unsigned long serial;
                 unsigned char error_code, request_code, minor_code; } XErrorEvent;
typedef int (*XErrorHandler)(void *, XErrorEvent *);
static XErrorHandler app_handler, default_handler;
static XErrorHandler (*real_set)(XErrorHandler);
static pthread_once_t once = PTHREAD_ONCE_INIT;

static int filter(void *display, XErrorEvent *e)
{
    if (e && e->error_code == 2 && e->request_code == 135 && e->minor_code == 8)
        return 0;
    return app_handler ? app_handler(display, e) : 0;
}

static void setup(void)
{
    real_set = (XErrorHandler (*)(XErrorHandler)) dlsym(RTLD_NEXT, "XSetErrorHandler");
    if (real_set)
        app_handler = default_handler = real_set(filter);   /* filter stays installed for good */
}

XErrorHandler XSetErrorHandler(XErrorHandler handler)
{
    pthread_once(&once, setup);
    if (!real_set)
        return 0;
    XErrorHandler previous = app_handler;
    app_handler = handler ? handler : default_handler;
    return previous;
}
EOF
    if ! gcc -shared -fPIC -O2 -o "$LIB" "$src" -ldl -pthread; then
        rm -f "$src"
        fail "Building the fix failed (see above)."
    fi
    rm -f "$src"
    chmod 755 "$LIB"
    ok "Fix built: $LIB"

    if [ -e "$BIN" ] && ! grep -q "$MARK" "$BIN" 2>/dev/null; then
        fail "$BIN already exists and wasn't made by this script; move it away and run again."
    fi
    cat > "$BIN" <<EOF
#!/bin/sh
# $MARK: starts VMware Workstation with the XKEYBOARD fix (vmware-fix remove undoes it)
export LD_PRELOAD="\$HOME/.local/lib/vmware-xkb-fix.so\${LD_PRELOAD:+:\$LD_PRELOAD}"
export GDK_BACKEND=x11
exec /usr/bin/vmware "\$@"
EOF
    chmod 755 "$BIN"
    ok "Command: vmware (runs $BIN)"

    if [ -f "$SYS_DESK" ]; then
        { sed "s#^Exec=/usr/bin/vmware#Exec=$BIN#" "$SYS_DESK"; echo "# $MARK"; } > "$DESK"
        update-desktop-database "${DESK%/*}" >/dev/null 2>&1
        ok "App launcher: VMware Workstation opens with the fix"
    fi
    echo "Close VMware if it is open, then start it again."
}

remove_fix() {
    rm -f "$LIB"
    grep -q "$MARK" "$BIN" 2>/dev/null && rm -f "$BIN"
    grep -q "$MARK" "$DESK" 2>/dev/null && rm -f "$DESK"
    update-desktop-database "${DESK%/*}" >/dev/null 2>&1
    ok "Removed: VMware starts without the fix again."
}

case "${1:-install}" in
    install) install_fix ;;
    remove)  remove_fix ;;
    status)  if [ -f "$LIB" ]; then echo "installed"; else echo "not installed"; exit 1; fi ;;
    *) echo "usage: vmware-fix [install|remove|status]" >&2; exit 2 ;;
esac
