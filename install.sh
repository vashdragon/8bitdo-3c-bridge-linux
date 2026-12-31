#!/bin/bash
# Installs or updates 3C+ Bridge for the current user. Only the auto-launch rule needs sudo.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DATA=${XDG_DATA_HOME:-$HOME/.local/share} CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}
DEST=$DATA/3c-bridge APPS=$DATA/applications
RULE=71-3c-bridge.rules
say() { printf '%s\n' "$*"; }
stop() { printf 'Not installed: %s\n' "$*" >&2; exit 1; }
app_open() {   # the app keeps its process number in a lock file while it runs
    local f pid
    for f in "${XDG_RUNTIME_DIR:-/run/user/$(id -u)}" /tmp; do
        f=$f/3c-bridge-$(id -u).lock
        pid=$(head -n 1 "$f" 2>/dev/null) || continue
        [[ $pid =~ ^[0-9]+$ ]] && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q '3c-app\.py' && return 0
    done
    return 1
}
yes() {   # yes "question" [y]   the second word is the answer for just pressing Enter
    local a d=${2:-n} hint='[y/N]'
    [ "$d" = y ] && hint='[Y/n]'
    if [ -t 0 ]; then read -r -p "$1 $hint " a; else a=''; fi
    [[ ${a:-$d} == [yY]* ]]
}

[ "$(id -u)" != 0 ] || stop "run this as your normal user, without sudo."
[ "$(uname -m)" = x86_64 ] || stop "this download is for 64-bit Intel/AMD computers."
[ -x "$HERE/runtime/bin/python3" ] || stop "files are missing. Unpack the whole download first."
"$HERE/runtime/bin/python3" -Es -c 'import evdev; from PyQt6 import QtWidgets' 2>/dev/null ||
    stop "it can't run on this system. It needs glibc 2.34 or newer (Ubuntu 22.04, or any distro from 2022 on)."
app_open && stop "3C+ Bridge is open. Quit it from the tray icon, then run this again."

# the app: copied beside the old one, then swapped in
mkdir -p "$DATA" "$APPS"
rm -rf "$DEST.new" "$DEST.old"
mkdir "$DEST.new"
cp -r "$HERE"/{app,runtime,uninstall.sh,LICENSE,VERSION,$RULE} "$DEST.new/"
UPDATE=0
if [ -d "$DEST" ]; then UPDATE=1; mv "$DEST" "$DEST.old"; fi
mv "$DEST.new" "$DEST"
rm -rf "$DEST.old"
say "Installed version $(cat "$DEST/VERSION") in $DEST"

quoted() { printf '"%s"' "$(printf '%s' "$1" | sed 's/[\\"`$]/\\&/g; s/%/%%/g')"; }
RUN="$(quoted "$DEST/runtime/bin/python3") -Es $(quoted "$DEST/app/3c-app.py")"
cat > "$APPS/3c-bridge.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=3C+ Bridge
Comment=Extra buttons, rumble and profiles for the 8BitDo Ultimate 3C+ over Bluetooth
Exec=$RUN
Icon=$DEST/app/icon.png
Terminal=false
Categories=Game;
Keywords=8bitdo;controller;gamepad;
StartupWMClass=3c-bridge
EOF
if [ -e "$CONFIG/autostart/3c-bridge.desktop" ]; then     # keep "Launch on startup" pointing here
    (cd "$DEST/app" && "$DEST/runtime/bin/python3" -Es -B -c 'import sys; sys.path.insert(0, "."); import bridge_settings as b; b.starts_at_login() and b.start_at_login(True)')
fi

# opened by the rule below when the controller connects
if command -v systemctl >/dev/null; then
    mkdir -p "$CONFIG/systemd/user"
    cat > "$CONFIG/systemd/user/3c-bridge.service" <<EOF
[Unit]
Description=3C+ Bridge (started when the 8BitDo Ultimate 3C+ connects over Bluetooth)
PartOf=graphical-session.target
After=graphical-session.target

[Service]
ExecCondition=/bin/sh -c 'test -n "\$DISPLAY\$WAYLAND_DISPLAY"'
ExecStart=$RUN --detected
Slice=app.slice
EOF
    systemctl --user daemon-reload 2>/dev/null || true
fi

# Steam: hide the plain Bluetooth controller, so only the bridge's virtual one shows up
steam() { "$DEST/runtime/bin/python3" -Es -B "$DEST/app/bridge_steam.py" "$1"; }
case "$(steam state)" in
    none) say "Steam: not found, skipped" ;;
    hidden) say "Steam: the plain 3C+ is already hidden" ;;
    shown)
        if [ "$UPDATE" = 1 ]; then
            say "Steam: left as it is (see Settings in the app)"
        else
            say "" "Steam will list the 3C+ twice: the plain Bluetooth controller and the one from this app." \
                "Hiding the plain one is recommended. You can change this later in the app's Settings."
            if yes "Hide the plain one from Steam?" y; then
                steam hide >/dev/null && say "Steam: hidden. Restart Steam to apply."
            else
                say "Steam: not changed"
            fi
        fi ;;
esac
command -v update-desktop-database >/dev/null && update-desktop-database -q "$APPS" 2>/dev/null || true

# the rule that opens the app when the controller connects
if cmp -s "$HERE/$RULE" "/etc/udev/rules.d/$RULE"; then
    say "Launch on controller detection: already set up"
else
    say "" "To open by itself when the controller connects, 3C+ Bridge needs one system file (sudo):" "  /etc/udev/rules.d/$RULE"
    if yes "Add it now?" && sudo install -m644 "$HERE/$RULE" /etc/udev/rules.d/ && sudo udevadm control --reload; then
        say "Launch on controller detection: set up"
    else
        say "Skipped. Everything else works. To add it later, run this installer again."
    fi
fi
[ -w /dev/uinput ] || say "" "Warning: this system doesn't let you create virtual controllers yet." \
    "Install your distro's steam-devices package (or Steam itself), then log out and back in."
say "" "Done. Open 3C+ Bridge from your app menu." "The controller can be off or not paired yet. The app waits for it."
