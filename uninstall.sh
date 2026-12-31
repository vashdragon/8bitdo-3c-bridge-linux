#!/bin/bash
# Removes 3C+ Bridge for the current user.
set -euo pipefail
DATA=${XDG_DATA_HOME:-$HOME/.local/share} CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}
DEST=$DATA/3c-bridge APPS=$DATA/applications RULE=/etc/udev/rules.d/71-3c-bridge.rules
app_open() {   # the app keeps its process number in a lock file while it runs
    local f pid
    for f in "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" /tmp; do
        f=$f/3c-bridge-$(id -u).lock
        pid=$(head -n 1 "$f" 2>/dev/null) || continue
        [[ $pid =~ ^[0-9]+$ ]] && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q '3c-app\.py' && return 0
    done
    return 1
}
yes() { local a; [ -t 0 ] || return 1; read -r -p "$1 [y/N] " a; [[ $a == [yY]* ]]; }
[ "$(id -u)" != 0 ] || { echo "Run this as your normal user, without sudo." >&2; exit 1; }
if app_open; then
    echo "3C+ Bridge is open. Quit it from the tray icon, then run this again." >&2; exit 1
fi
rm -f "$APPS/3c-bridge.desktop" "$CONFIG/autostart/3c-bridge.desktop" "$CONFIG/systemd/user/3c-bridge.service"
command -v systemctl >/dev/null && systemctl --user daemon-reload 2>/dev/null || true
steam() { "$DEST/runtime/bin/python3" -Es -B "$DEST/app/bridge_steam.py" "$1"; }
WAS=$(steam state || true)
steam show >/dev/null ||
    echo "Steam's setting could not be undone. See $APPS/steam.desktop"
if [ -e "$RULE" ]; then
    if yes "Remove the auto-launch rule? (needs sudo)"; then
        sudo rm "$RULE" && sudo udevadm control --reload
    else
        echo "Left in place: $RULE (harmless without the app)"
    fi
fi
if [ -d "$CONFIG/3c-bridge" ]; then
    if yes "Delete your profiles and settings too?"; then rm -r "$CONFIG/3c-bridge"; else echo "Kept: $CONFIG/3c-bridge"; fi
fi
rm -rf "$DEST"
echo "3C+ Bridge is removed."
if [ "$WAS" = hidden ]; then echo "Restart Steam to see the controller there again."; fi
