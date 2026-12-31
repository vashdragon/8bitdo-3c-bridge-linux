"""The three settings, and the files behind them."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
FILE = os.path.join(CONFIG, "3c-bridge", "settings.json")
AUTOSTART = os.path.join(CONFIG, "autostart", "3c-bridge.desktop")
# both are needed before the controller can open the app; the installer puts them there
RULES = [f"{d}/71-3c-bridge.rules" for d in ("/etc/udev/rules.d", "/usr/lib/udev/rules.d")]
SERVICES = [os.path.join(CONFIG, "systemd/user/3c-bridge.service"), "/usr/lib/systemd/user/3c-bridge.service"]
DEFAULTS = {"launch_on_connect": True, "close_to_tray": False}


def version():
    try:
        with open(os.path.join(HERE, "..", "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "unknown"


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        return {k: data[k] if isinstance(data.get(k), bool) else v for k, v in DEFAULTS.items()}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


def save(settings):
    write(FILE, json.dumps(settings, indent=2))


def can_detect():
    return any(map(os.path.exists, RULES)) and any(map(os.path.exists, SERVICES))


def starts_at_login():
    """The file itself is the setting, so it stays right if it is changed in System Settings."""
    try:
        with open(AUTOSTART, encoding="utf-8") as f:
            return "hidden=true" not in f.read().lower().replace(" ", "")
    except OSError:
        return False


def start_at_login(on):
    if on:
        quote = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        write(AUTOSTART, "[Desktop Entry]\nType=Application\nName=3C+ Bridge\n"
              f"Exec={quote(sys.executable)} -Es {quote(os.path.join(HERE, '3c-app.py'))} --auto\n"
              f"Icon={os.path.join(HERE, 'icon.png')}\nTerminal=false\nX-KDE-autostart-after=panel\n")
    elif os.path.exists(AUTOSTART):
        os.remove(AUTOSTART)
