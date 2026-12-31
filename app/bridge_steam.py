"""Hides the plain Bluetooth 3C+ from Steam, or shows it again.
It is done by starting Steam with one extra setting, so it takes effect when Steam restarts.
Also used by the installer: bridge_steam.py state | hide | show"""
import os, re, subprocess, sys

NAME, ID = "SDL_GAMECONTROLLER_IGNORE_DEVICES", "0x2dc8/0x2067"
PREFIX = f"env {NAME}={ID} "
MARK = "# added by 3C+ Bridge\n"
DATA = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
SYSTEM = "/usr/share/applications/steam.desktop"
MENU = os.path.join(DATA, "applications", "steam.desktop")
FLATPAK = "com.valvesoftware.Steam"
FLATPAK_ROOTS = [os.path.join(DATA, "flatpak"), "/var/lib/flatpak"]


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def others():
    """Other ways Steam may be started. Changed only if they exist."""
    desk = re.search(r'^XDG_DESKTOP_DIR="(.*)"', read(os.path.join(CONFIG, "user-dirs.dirs")), re.M)
    desk = desk[1].replace("$HOME", os.path.expanduser("~")) if desk else os.path.expanduser("~/Desktop")
    return [os.path.join(CONFIG, "autostart", "steam.desktop"), os.path.join(desk, "steam.desktop")]


def with_prefix(text):
    return re.sub(rf"^Exec=(?!env {NAME}=)", f"Exec={PREFIX}", text, flags=re.M)


def without_prefix(text):
    return text.replace(f"Exec={PREFIX}", "Exec=")


def native():
    return os.path.exists(SYSTEM) or os.path.exists(MENU)


def flatpak():
    return any(os.path.isdir(os.path.join(root, "app", FLATPAK)) for root in FLATPAK_ROOTS)


def state():
    """'hidden', 'shown', or 'none' when Steam isn't installed. Reads files only, so it is instant."""
    found = []
    if native():
        found.append(ID in read(MENU))
    if flatpak():
        found.append(re.search(rf"^{NAME}=.*{ID}", read(os.path.join(DATA, "flatpak", "overrides", FLATPAK)), re.M))
    return "none" if not found else "hidden" if all(found) else "shown"


def change(path, edit):
    old = read(path)
    new = edit(old)
    if new != old:
        with open(path, "w", encoding="utf-8") as f:     # in place, so it keeps its permissions
            f.write(new)


def set_hidden(on):
    if native():
        if on and not os.path.exists(MENU):
            os.makedirs(os.path.dirname(MENU), exist_ok=True)
            with open(MENU, "w", encoding="utf-8") as f:
                f.write(with_prefix(read(SYSTEM)).rstrip("\n") + "\n" + MARK)
        elif on:
            change(MENU, with_prefix)
        elif os.path.exists(MENU):
            plain = without_prefix(read(MENU))
            if plain.endswith(MARK) or (os.path.exists(SYSTEM) and plain == read(SYSTEM)):
                os.remove(MENU)      # only a copy; the system's own entry takes over again
            else:
                change(MENU, without_prefix)
        for path in others():
            if os.path.exists(path):
                change(path, with_prefix if on else without_prefix)
    if flatpak():
        option = f"--env={NAME}={ID}" if on else f"--unset-env={NAME}"
        done = subprocess.run(["flatpak", "override", "--user", option, FLATPAK], capture_output=True, text=True)
        if done.returncode:
            raise OSError(done.stderr.strip() or "flatpak refused the change")


if __name__ == "__main__":
    want = sys.argv[1] if len(sys.argv) == 2 else ""
    if want in ("hide", "show"):
        set_hidden(want == "hide")
    print(state())
