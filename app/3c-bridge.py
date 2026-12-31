#!/usr/bin/env python3
"""8BitDo Ultimate 3C+ (Bluetooth) -> virtual Xbox Elite 2 pad, keyboard and mouse.

Start:  python3 ~/3c-bridge/3c-bridge.py        (default controller profile)
Stop:   Ctrl+C. The virtual pad disappears and the real one goes back to normal.
The virtual pad exists only while the 3C+ is connected, so games notice a dropout and pause.
Needs no root and changes no system settings.
"""
import errno, glob, json, math, os, select, signal, sys, time
from collections import Counter
import evdev
from evdev import AbsInfo, InputDevice, UInput, ecodes as e
from bridge_profiles import INPUTS, KBM_NAME, LOCKED, resolve

# ---- settings ----
TRIGGER_RUMBLE = 0.6   # trigger vibration as a share of grip vibration; 0 = off
POINTER_SPEED = 200    # pixels per second for each step of the speed slider (1-10)
SCROLL_SPEED = 4       # wheel notches per second for each step
STICK_DEADZONE = 0.12  # only for mouse and scroll
# ------------------

VENDOR, PRODUCT = 0x2DC8, 0x2067
CHILD = "--child" in sys.argv[1:]
# Elite paddles: P1/P2 right side, P3/P4 left side
P1, P2, P3, P4 = 0x2C4, 0x2C5, 0x2C6, 0x2C7
# what the 3C+ sends -> our name
REAL = {e.BTN_A: "A", e.BTN_B: "B", e.BTN_X: "X", e.BTN_Y: "Y", e.BTN_TL: "LB", e.BTN_TR: "RB",
        e.BTN_SELECT: "MINUS", e.BTN_START: "PLUS", e.BTN_MODE: "HOME", e.BTN_THUMBL: "L3",
        e.BTN_THUMBR: "R3", 704: "L4", 705: "R4", 309: "PL", 306: "PR"}
REAL_AXES = {e.ABS_X: "LX", e.ABS_Y: "LY", e.ABS_Z: "RX", e.ABS_RZ: "RY",
             e.ABS_BRAKE: "LT", e.ABS_GAS: "RT"}
# our name -> what the virtual Elite sends
PADKEY = {"A": e.BTN_A, "B": e.BTN_B, "X": e.BTN_X, "Y": e.BTN_Y, "LB": e.BTN_TL, "RB": e.BTN_TR,
          "MINUS": e.BTN_SELECT, "PLUS": e.BTN_START, "HOME": e.BTN_MODE, "L3": e.BTN_THUMBL,
          "R3": e.BTN_THUMBR, "L4": P3, "R4": P1, "PL": P4, "PR": P2}
PADAXES = {"LX": e.ABS_X, "LY": e.ABS_Y, "RX": e.ABS_RX, "RY": e.ABS_RY, "LT": e.ABS_Z, "RT": e.ABS_RZ,
           "HX": e.ABS_HAT0X, "HY": e.ABS_HAT0Y}


def say(text):
    """One line to the app or terminal. Never waits: a stuck window must not delay input."""
    try:
        os.write(1, (text + "\n").encode())
    except OSError:
        pass


def stick(v):
    return (v - 128) * 32767 // 127 if v >= 128 else (v - 128) * 256


def make_pad():
    s = AbsInfo(0, -32768, 32767, 16, 128, 0)
    t = AbsInfo(0, 0, 1023, 0, 0, 0)
    h = AbsInfo(0, -1, 1, 0, 0, 0)
    axes = [(PADAXES[a], s) for a in ("LX", "LY", "RX", "RY")]
    axes += [(PADAXES[a], t) for a in ("LT", "RT")] + [(PADAXES[a], h) for a in ("HX", "HY")]
    caps = {e.EV_KEY: list(PADKEY.values()), e.EV_ABS: axes, e.EV_FF: [e.FF_RUMBLE]}
    return UInput(caps, name="Microsoft X-Box One Elite 2 pad", vendor=0x045E,
                  product=0x0B00, version=0x0407, bustype=e.BUS_USB, max_effects=16)


def make_keyboard():
    return UInput({e.EV_KEY: [e.ecodes[k] for k in KBM_NAME if k.startswith("KEY_")]},
                  name="3C+ Bridge keyboard", vendor=0x1209, product=0x3C01, bustype=e.BUS_VIRTUAL)


def make_mouse():
    return UInput({e.EV_KEY: [e.ecodes[k] for k in KBM_NAME if k.startswith("BTN_")],
                   e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL, e.REL_HWHEEL,
                              e.REL_WHEEL_HI_RES, e.REL_HWHEEL_HI_RES]},
                  name="3C+ Bridge mouse", vendor=0x1209, product=0x3C02, bustype=e.BUS_VIRTUAL)


def find_real():
    for path in evdev.list_devices():
        try:
            d = InputDevice(path)
        except OSError:
            continue
        if (d.info.vendor, d.info.product) == (VENDOR, PRODUCT):
            raw = glob.glob(f"/sys/class/input/{os.path.basename(path)}/device/device/hidraw/hidraw*")
            if raw:
                return d, "/dev/" + os.path.basename(raw[0])
        d.close()
    return None, None


class Rumble:
    def __init__(self):
        self.fd, self.effects, self.playing = None, {}, {}
        self.last, self.sent = b"\0" * 4, 0.0

    def handle(self, ui, ev):
        if ev.type == e.EV_UINPUT and ev.code == e.UI_FF_UPLOAD:
            up = ui.begin_upload(ev.value)
            r = up.effect.u.ff_rumble_effect
            self.effects[up.effect.id] = (r.strong_magnitude, r.weak_magnitude,
                                          up.effect.ff_replay.length)
            up.retval = 0
            ui.end_upload(up)
        elif ev.type == e.EV_UINPUT and ev.code == e.UI_FF_ERASE:
            er = ui.begin_erase(ev.value)
            self.effects.pop(er.effect_id, None)
            self.playing.pop(er.effect_id, None)
            er.retval = 0
            ui.end_erase(er)
        elif ev.type == e.EV_FF and ev.code in self.effects:
            if ev.value > 0:
                ms = self.effects[ev.code][2]
                self.playing[ev.code] = (time.monotonic() + ms * ev.value / 1000
                                         if ms else float("inf"))
            else:
                self.playing.pop(ev.code, None)

    def update(self):
        now = time.monotonic()
        self.playing = {i: t for i, t in self.playing.items() if t > now and i in self.effects}
        strong = max((self.effects[i][0] for i in self.playing), default=0) >> 8
        weak = max((self.effects[i][1] for i in self.playing), default=0) >> 8
        trig = [min(255, int(max(strong, weak) * TRIGGER_RUMBLE))] * 2
        self.send(bytes([strong, weak] + trig))

    def send(self, data):
        now = time.monotonic()
        if self.fd is None or (data == self.last and not (any(data) and now - self.sent > 0.5)):
            return
        try:
            os.write(self.fd, b"\x05" + data)
            self.last, self.sent = data, now
        except OSError:
            pass


class Engine:
    """Turns what the 3C+ does into what the active profile says it should do."""
    def __init__(self):
        self.pad = self.keyboard = self.mouse = None
        self.map = resolve(LOCKED[0])
        self.clear()

    def clear(self):
        self.down = set()            # physical buttons held right now
        self.raw = {"LX": 128, "LY": 128, "RX": 128, "RY": 128, "LT": 0, "RT": 0}
        self.parked = set()          # triggers held across a switch: ignored until let go
        self.engaged = {}            # physical button -> what it is holding down
        self.count = Counter()       # output -> how many buttons are holding it
        self.sent = {a: 0 for a in PADAXES}
        self.home, self.used, self.pulse_end = None, set(), 0.0
        self.gap = False             # Linux lost some events; waiting for a clean point
        self.wheel = {}              # held wheel outputs -> next repeat
        self.frac = {"x": 0.0, "y": 0.0, "WHEEL": 0.0, "HWHEEL": 0.0}
        self.notch = {"WHEEL": 0, "HWHEEL": 0}

    def attach(self, pad, keyboard, mouse):
        self.clear()
        self.pad, self.keyboard, self.mouse = pad, keyboard, mouse

    def detach(self):
        for dev in (self.pad, self.keyboard, self.mouse):
            if dev is not None:
                dev.close()          # also lets go of anything still held
        self.pad = self.keyboard = self.mouse = None
        self.clear()

    def set_profile(self, full):
        if self.pad:
            self.end_pulse()
            for b in list(self.engaged):
                self.disengage(b)    # nothing stays stuck across a switch
        self.parked = {t for t in ("LT", "RT") if self.raw[t] > 30}
        if self.home == "down":
            self.home = "used"
        self.map = full
        self.frac = dict.fromkeys(self.frac, 0.0)
        if self.pad:
            self.axes()

    # ---- from the real controller ----
    def feed(self, ev):
        """Returns True when Linux dropped events and the real state must be read again."""
        if ev.type == e.EV_SYN and ev.code == e.SYN_DROPPED:
            self.gap = True
        if self.gap:                 # everything up to the next report is incomplete
            if ev.type == e.EV_SYN and ev.code == e.SYN_REPORT:
                self.gap = False
                return True
            return False
        if ev.type == e.EV_KEY and ev.code in REAL and ev.value in (0, 1):
            self.button(REAL[ev.code], ev.value)
        elif ev.type == e.EV_ABS:
            if ev.code in REAL_AXES:
                name = REAL_AXES[ev.code]
                self.raw[name] = ev.value
                if name in ("LT", "RT"):
                    if ev.value <= 30:
                        self.parked.discard(name)
                    self.button(name, ev.value > (70 if name in self.down else 100))
            elif ev.code == e.ABS_HAT0X:
                self.button("LEFT", ev.value < 0)
                self.button("RIGHT", ev.value > 0)
            elif ev.code == e.ABS_HAT0Y:
                self.button("UP", ev.value < 0)
                self.button("DOWN", ev.value > 0)
        elif ev.type == e.EV_SYN and ev.code == e.SYN_REPORT:
            self.axes()
        return False

    def resync(self, keys, axes):
        """Catch up with what is really held: let go first, then press."""
        now = {name for code, name in REAL.items() if code in keys}
        for b in [b for b in REAL.values() if b in self.down and b not in now]:
            self.button(b, False)
        for b in [b for b in REAL.values() if b in now]:
            self.button(b, True)
        for code, value in axes.items():
            self.feed(evdev.InputEvent(0, 0, e.EV_ABS, code, value))
        self.axes()

    def button(self, b, on):
        if bool(on) == (b in self.down):
            return
        if on:
            self.down.add(b)
            if b == "HOME":
                self.end_pulse()     # a new press must not overlap the last tap
                self.home = "wait"   # decided by what happens next
                return
            if self.home in ("wait", "used") and b in ("LB", "RB"):
                self.home = "used"
                self.used.add(b)
                say("@prev" if b == "LB" else "@next")
                return
            if self.home == "wait":  # Home + another button: a normal Steam chord
                self.home = "down"
                self.engage("HOME")
            self.engage(b)
        else:
            self.down.discard(b)
            if b == "HOME":
                if self.home == "wait":      # tapped alone: send it now, briefly
                    self.engage("HOME")
                    self.pulse_end = time.monotonic() + 0.08
                elif self.home == "down":
                    self.disengage("HOME")
                self.home = None
            elif b in self.used:
                self.used.discard(b)
            else:
                self.disengage(b)

    def end_pulse(self):
        if self.pulse_end:
            self.pulse_end = 0.0
            self.disengage("HOME")

    # ---- holding and letting go of outputs ----
    def engage(self, b):
        self.disengage(b)            # never hold the same button twice
        kind, outs = self.map["binds"][b]
        if b in ("LT", "RT") and kind == "pad":      # trigger to trigger stays analog
            outs = [o for o in outs if o not in ("LT", "RT")]
        self.engaged[b] = (kind, outs)
        for o in outs:
            self.count[kind, o] += 1
            if self.count[kind, o] == 1:
                self.output(kind, o, 1)

    def disengage(self, b):
        kind, outs = self.engaged.pop(b, ("pad", []))
        for o in reversed(outs):
            self.count[kind, o] -= 1
            if self.count[kind, o] == 0:
                self.output(kind, o, 0)

    def output(self, kind, o, value):
        # one frame per key, so a modifier always lands before the key it modifies
        if kind == "pad":
            if o in PADKEY:
                self.pad.write(e.EV_KEY, PADKEY[o], value)
                self.pad.syn()
            else:
                self.axes()
        elif o.startswith("WHEEL_"):
            if value:
                self.scroll("WHEEL", 120 if o == "WHEEL_UP" else -120)
                self.wheel[o] = time.monotonic() + 0.35
            else:
                self.wheel.pop(o, None)
        else:
            dev = self.mouse if o.startswith("BTN_") else self.keyboard
            dev.write(e.EV_KEY, e.ecodes[o], value)
            dev.syn()

    def axes(self):
        held = lambda o: self.count["pad", o] > 0
        want = {}
        for s in ("L", "R"):
            normal = self.map["sticks"][s + "S"][0] == "normal"
            for a in ("X", "Y"):
                want[s + a] = stick(self.raw[s + a]) if normal else 0
        for t in ("LT", "RT"):
            want[t] = 1023 if held(t) else max(
                [self.raw[i] * 1023 // 255 for i in ("LT", "RT")
                 if i not in self.parked and self.map["binds"][i][0] == "pad" and t in self.map["binds"][i][1]], default=0)
        want["HX"] = held("RIGHT") - held("LEFT")
        want["HY"] = held("DOWN") - held("UP")
        changed = [a for a in want if want[a] != self.sent[a]]
        for a in changed:
            self.pad.write(e.EV_ABS, PADAXES[a], want[a])
            self.sent[a] = want[a]
        if changed:
            self.pad.syn()

    # ---- things that keep going while held ----
    def scroll(self, axis, amount):
        self.mouse.write(e.EV_REL, getattr(e, f"REL_{axis}_HI_RES"), amount)
        self.notch[axis] += amount
        whole = int(self.notch[axis] / 120)
        if whole:
            self.mouse.write(e.EV_REL, getattr(e, f"REL_{axis}"), whole)
            self.notch[axis] -= whole * 120
        self.mouse.syn()

    def move(self, key, amount):
        self.frac[key] += amount
        whole = int(self.frac[key])
        self.frac[key] -= whole
        return whole

    def tick(self, now, dt):
        """Returns True while something needs a quick next tick."""
        busy = False
        if self.pulse_end:
            busy = True
            if now >= self.pulse_end:
                self.end_pulse()
        for o, due in list(self.wheel.items()):
            busy = True
            if now >= due:
                self.scroll("WHEEL", 120 if o == "WHEEL_UP" else -120)
                self.wheel[o] = now + 0.08
        for s in ("L", "R"):
            mode, speed = self.map["sticks"][s + "S"]
            if mode not in ("mouse", "scroll"):
                continue
            x, y = (self.raw[s + "X"] - 128) / 127, (self.raw[s + "Y"] - 128) / 127
            size = math.hypot(x, y)
            if size <= STICK_DEADZONE:
                continue
            busy = True
            pull = min(1.0, (size - STICK_DEADZONE) / (1 - STICK_DEADZONE)) ** 2
            if mode == "mouse":
                v = POINTER_SPEED * speed * pull * dt / size
                dx, dy = self.move("x", x * v), self.move("y", y * v)
                if dx or dy:
                    self.mouse.write(e.EV_REL, e.REL_X, dx)
                    self.mouse.write(e.EV_REL, e.REL_Y, dy)
                    self.mouse.syn()
            else:
                v = SCROLL_SPEED * speed * 120 * pull * dt / size
                for axis, amount in (("WHEEL", -y * v), ("HWHEEL", x * v)):
                    whole = self.move(axis, amount)
                    if whole:
                        self.scroll(axis, whole)
        return busy

    def snapshot(self):
        bits = sum(1 << i for i, b in enumerate(INPUTS) if b in self.down)
        r = self.raw
        return f"S {bits:x} {r['LX']} {r['LY']} {r['RX']} {r['RY']} {r['LT']} {r['RT']}"


def stop(*_):
    raise KeyboardInterrupt


def die_with_parent():
    """Used by the app: if the app ever crashes, this process stops too."""
    import ctypes
    ctypes.CDLL(None).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


def main():
    if CHILD:
        die_with_parent()
        os.set_blocking(0, False)
        os.set_blocking(1, False)
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)
    engine, rumble, real, retry = Engine(), Rumble(), None, 0.0
    failed = False                   # the last try to open the controller went wrong
    watch = False                    # the app wants live button states
    inbox, shown, shown_at = b"", "", 0.0
    say("Waiting for the 3C+ over Bluetooth... (Ctrl+C to stop)")

    def drop():
        nonlocal real
        if rumble.fd is not None:
            rumble.playing.clear()
            rumble.send(b"\0" * 4)
            os.close(rumble.fd)
            rumble.fd, rumble.last = None, b"\0" * 4
        rumble.effects.clear()
        engine.detach()              # Steam and the game see the controller unplugged
        if real is not None:
            try:
                real.ungrab()
            except OSError:
                pass
            real.close()
            real = None

    def connect():
        nonlocal real, failed
        dev, raw = find_real()
        if not dev:
            if failed:
                failed = False
                say("Waiting for the 3C+")
            return
        made = []
        try:
            dev.grab()               # hides the real pad's input so nothing is doubled
            rumble.fd = os.open(raw, os.O_WRONLY)
            for make in (make_pad, make_keyboard, make_mouse):
                made.append(make())
            engine.attach(*made)
            real, failed = dev, False
            say(f"Connected: {dev.path}, rumble via {raw}")
        except (OSError, evdev.UInputError) as x:
            for m in made:
                m.close()
            if rumble.fd is not None:
                os.close(rumble.fd)
                rumble.fd = None
            dev.close()
            if getattr(x, "errno", None) == errno.EBUSY:
                sys.exit("Another copy is already running.")
            failed = True
            say(f"Could not open the controller yet: {x}")

    def listen():
        """Orders from the app: one JSON object per line."""
        nonlocal inbox, watch, shown
        try:
            data = os.read(0, 65536)
        except BlockingIOError:
            return
        if not data:
            raise KeyboardInterrupt  # the app is gone
        inbox += data
        *lines, inbox = inbox.split(b"\n")
        for line in lines:
            try:
                order = json.loads(line)
            except ValueError:
                continue
            if "profile" in order:
                engine.set_profile(resolve(order["profile"]))
            if "watch" in order:
                watch, shown = bool(order["watch"]), ""

    orders = [0] if CHILD else []
    last, busy = time.monotonic(), False
    try:
        while True:
            if real is None and time.monotonic() >= retry:
                retry = time.monotonic() + 1
                connect()
            if real is None:
                if select.select(orders, [], [], 0.25)[0]:
                    listen()
                last = time.monotonic()
                continue
            late = watch and engine.snapshot() != shown
            wait = 0.008 if busy else 0.016 if late else 0.05 if rumble.playing else 0.5
            ready = select.select([engine.pad.fd, real.fd] + orders, [], [], wait)[0]
            if engine.pad.fd in ready:
                for ev in engine.pad.read():
                    rumble.handle(engine.pad, ev)
            if 0 in ready:
                listen()
            if real.fd in ready:
                try:
                    gap = [engine.feed(ev) for ev in real.read()]
                    if any(gap):
                        codes = [*REAL_AXES, e.ABS_HAT0X, e.ABS_HAT0Y]
                        engine.resync(real.active_keys(), {c: real.absinfo(c).value for c in codes})
                except OSError:
                    say("Controller disconnected. Waiting...")
                    drop()
                    continue
            now = time.monotonic()
            busy = engine.tick(now, min(now - last, 0.05) if busy else 0.008)
            last = now
            rumble.update()
            if watch and now - shown_at >= 0.015:
                state = engine.snapshot()
                if state != shown:
                    shown, shown_at = state, now
                    say(state)
    except KeyboardInterrupt:
        say("Stopped.")
    finally:
        drop()


if __name__ == "__main__":
    main()
