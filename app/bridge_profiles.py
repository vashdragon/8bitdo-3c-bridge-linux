"""Shared by the app and the bridge: button names, default profiles, profile files."""
import copy, json, os, uuid

# ---- physical controls on the 3C+ ----
INPUTS = ["A", "B", "X", "Y", "LB", "RB", "LT", "RT", "MINUS", "PLUS", "HOME", "L3", "R3",
          "UP", "DOWN", "LEFT", "RIGHT", "L4", "R4", "PL", "PR"]
STICKS = ["LS", "RS"]
IN_NAME = {"MINUS": "\u2212", "PLUS": "+", "HOME": "Home", "L3": "Left stick click",
           "R3": "Right stick click", "UP": "D-pad up", "DOWN": "D-pad down",
           "LEFT": "D-pad left", "RIGHT": "D-pad right", "LS": "Left stick", "RS": "Right stick"}

# ---- what a button can send: the virtual Xbox Elite 2 ----
PAD_NAME = {**{k: k for k in INPUTS}, "MINUS": "View", "PLUS": "Menu", "HOME": "Xbox",
            "L3": "Left stick click", "R3": "Right stick click", "UP": "D-pad up",
            "DOWN": "D-pad down", "LEFT": "D-pad left", "RIGHT": "D-pad right",
            "L4": "P3", "R4": "P1", "PL": "P4", "PR": "P2"}
# held first, so a combo like LB + B reads as "LB, then B"
PAD_ORDER = ["LB", "RB", "LT", "RT", "L4", "R4", "PL", "PR", "HOME", "MINUS", "PLUS", "L3", "R3",
             "UP", "DOWN", "LEFT", "RIGHT", "A", "B", "X", "Y"]

# ---- keyboard and mouse: rows of (label, key, width); None = gap ----
def _row(text, width=4):
    return [(c, f"KEY_{c}", width) for c in text.split()]


KEY_ROWS = [
    [("Esc", "KEY_ESC", 4), None, *_row("F1 F2 F3 F4"), None, *_row("F5 F6 F7 F8"), None,
     *_row("F9 F10 F11 F12"), None, ("PrtSc", "KEY_SYSRQ", 6), ("Pause", "KEY_PAUSE", 6)],
    [("`", "KEY_GRAVE", 4), *_row("1 2 3 4 5 6 7 8 9 0"), ("-", "KEY_MINUS", 4), ("=", "KEY_EQUAL", 4),
     ("Backspace", "KEY_BACKSPACE", 10), None, ("Ins", "KEY_INSERT", 5), ("Home", "KEY_HOME", 5),
     ("PgUp", "KEY_PAGEUP", 5)],
    [("Tab", "KEY_TAB", 6), *_row("Q W E R T Y U I O P"), ("[", "KEY_LEFTBRACE", 4),
     ("]", "KEY_RIGHTBRACE", 4), ("\\", "KEY_BACKSLASH", 8), None, ("Del", "KEY_DELETE", 5),
     ("End", "KEY_END", 5), ("PgDn", "KEY_PAGEDOWN", 5)],
    [("Caps", "KEY_CAPSLOCK", 7), *_row("A S D F G H J K L"), (";", "KEY_SEMICOLON", 4),
     ("'", "KEY_APOSTROPHE", 4), ("Enter", "KEY_ENTER", 11)],
    [("Shift", "KEY_LEFTSHIFT", 9), *_row("Z X C V B N M"), (",", "KEY_COMMA", 4), (".", "KEY_DOT", 4),
     ("/", "KEY_SLASH", 4), ("Right Shift", "KEY_RIGHTSHIFT", 13), None, 5, ("\u2191", "KEY_UP", 5)],
    [("Ctrl", "KEY_LEFTCTRL", 6), ("Super", "KEY_LEFTMETA", 6), ("Alt", "KEY_LEFTALT", 6),
     ("Space", "KEY_SPACE", 26), ("Right Alt", "KEY_RIGHTALT", 9), ("Right Ctrl", "KEY_RIGHTCTRL", 9),
     None, ("\u2190", "KEY_LEFT", 5), ("\u2193", "KEY_DOWN", 5), ("\u2192", "KEY_RIGHT", 5)],
]
MOUSE_ROW = [("Left click", "BTN_LEFT", 11), ("Middle click", "BTN_MIDDLE", 11),
             ("Right click", "BTN_RIGHT", 11), ("Back", "BTN_SIDE", 11), ("Forward", "BTN_EXTRA", 11),
             ("Wheel up", "WHEEL_UP", 11), ("Wheel down", "WHEEL_DOWN", 11)]
MEDIA_ROW = [("Mute", "KEY_MUTE", 11), ("Volume \u2212", "KEY_VOLUMEDOWN", 11),
             ("Volume +", "KEY_VOLUMEUP", 11), ("Previous", "KEY_PREVIOUSSONG", 11),
             ("Play / Pause", "KEY_PLAYPAUSE", 11), ("Next", "KEY_NEXTSONG", 11)]
KBM_NAME = {k[1]: k[0] for row in KEY_ROWS + [MOUSE_ROW, MEDIA_ROW] for k in row if isinstance(k, tuple)}
KBM_NAME.update({"KEY_UP": "Up", "KEY_DOWN": "Down", "KEY_LEFT": "Left", "KEY_RIGHT": "Right"})
MODIFIERS = ["KEY_LEFTCTRL", "KEY_RIGHTCTRL", "KEY_LEFTMETA", "KEY_LEFTALT", "KEY_RIGHTALT",
             "KEY_LEFTSHIFT", "KEY_RIGHTSHIFT"]
KBM_ORDER = MODIFIERS + [k for k in KBM_NAME if k not in MODIFIERS]
STICK_MODES = {"normal": "Normal stick", "mouse": "Mouse pointer", "scroll": "Scroll", "off": "Off"}

# ---- the two locked defaults ----
BASE = {
    "controller": {"binds": {i: ["pad", [i]] for i in INPUTS},
                   "sticks": {"LS": ["normal", 5], "RS": ["normal", 5]}},
    "desktop": {"binds": {**{i: ["kbm", []] for i in INPUTS},
                          "A": ["kbm", ["BTN_LEFT"]], "B": ["kbm", ["BTN_RIGHT"]],
                          "X": ["kbm", ["BTN_MIDDLE"]], "Y": ["kbm", ["KEY_ENTER"]],
                          "LB": ["kbm", ["BTN_SIDE"]], "RB": ["kbm", ["BTN_EXTRA"]],
                          "MINUS": ["kbm", ["KEY_ESC"]], "PLUS": ["kbm", ["KEY_LEFTMETA"]],
                          "UP": ["kbm", ["KEY_UP"]], "DOWN": ["kbm", ["KEY_DOWN"]],
                          "LEFT": ["kbm", ["KEY_LEFT"]], "RIGHT": ["kbm", ["KEY_RIGHT"]]},
                "sticks": {"LS": ["mouse", 5], "RS": ["scroll", 5]}},
}
LOCKED = [{"id": "default-controller", "name": "Default controller", "base": "controller", "binds": {}, "sticks": {}},
          {"id": "default-desktop", "name": "Default desktop", "base": "desktop", "binds": {}, "sticks": {}}]


def clean_bind(b):
    """A valid [kind, outputs] in sending order, or None."""
    try:
        kind, outs = b
        order = {"pad": PAD_ORDER, "kbm": KBM_ORDER}[kind]
        return [kind, [o for o in order if o in outs]]
    except (TypeError, ValueError, KeyError):
        return None


def clean_stick(s):
    try:
        mode, speed = s
        return [mode, min(10, max(1, int(speed)))] if mode in STICK_MODES else None
    except (TypeError, ValueError):
        return None


def resolve(p):
    """Everything each control does: the profile's changes on top of its base."""
    full = copy.deepcopy(BASE.get(p.get("base"), BASE["controller"]))
    for key, names, clean in (("binds", INPUTS, clean_bind), ("sticks", STICKS, clean_stick)):
        for name, value in (p.get(key) or {}).items():
            value = clean(value)
            if name in names and value:
                full[key][name] = value
    return full


def describe(bind):
    kind, outs = bind
    names = PAD_NAME if kind == "pad" else KBM_NAME
    return " + ".join(names[o] for o in outs) or "Nothing"


def new_profile(name, source):
    p = copy.deepcopy(source)
    p.update(id=uuid.uuid4().hex[:12], name=name)
    return p


def is_locked(p):
    return p["id"] in ("default-controller", "default-desktop")


class Store:
    """~/.config/3c-bridge/profiles.json"""
    def __init__(self, path=None):
        root = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        self.path = path or os.path.join(root, "3c-bridge", "profiles.json")
        self.mine, self.active, self.problem = [], "default-controller", ""
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            for p in data["profiles"]:
                if p["base"] not in BASE or not isinstance(p["name"], str):
                    raise ValueError("unknown profile type")
                self.mine.append({"id": str(p["id"]), "name": p["name"], "base": p["base"],
                                  "binds": dict(p["binds"]), "sticks": dict(p["sticks"])})
            self.active = data["active"]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as x:
            self.mine = []
            try:
                os.replace(self.path, self.path + ".bad")   # kept, never overwritten silently
            except OSError:
                pass
            self.problem = f"Could not read your profiles ({x}). The file was kept as profiles.json.bad."
        if not any(p["id"] == self.active for p in self.all()):
            self.active = "default-controller"

    def all(self):
        return LOCKED + self.mine

    def get(self, pid):
        return next(p for p in self.all() if p["id"] == pid)

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "active": self.active, "profiles": self.mine}, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)
