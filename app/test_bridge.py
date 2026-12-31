#!/usr/bin/env python3
"""Checks for 3C+ Bridge. Run: python3 test_bridge.py
Safe while the app is open: no real controller, no real key presses, no real settings."""
import importlib.util, os, sys, tempfile, time
os.environ.update(QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=tempfile.mkdtemp(), XDG_DATA_HOME=tempfile.mkdtemp())
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bridge_profiles as bp


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


failed, count = [], 0


def check(name, got, want=True):
    global count
    count += 1
    if got != want:
        failed.append(name)
        print(f"FAIL {name}\n  got  {got}\n  want {want}")


# ---------------- engine ----------------
b = load("bridge", "3c-bridge.py")
e, log, said = b.e, [], []
b.say = said.append
A, B, LB, RB, HOME, L4 = 304, 305, 310, 311, 316, 704


class Out:
    def __init__(self, n): self.n = n
    def write(self, t, c, v): log.append((self.n, c, v))
    def syn(self): pass
    def close(self): pass


class Ev:
    def __init__(self, t, c, v): self.type, self.code, self.value = t, c, v


def fresh(base="controller", **binds):
    global g
    g = b.Engine()
    g.set_profile(bp.resolve({"base": base, "binds": binds}))
    g.attach(Out("pad"), Out("key"), Out("mouse"))
    took(), said.clear()


def took():
    got = list(log)
    log.clear()
    return got


def key(code, v): g.feed(Ev(1, code, v)), g.feed(Ev(0, 0, 0))
def tap(code): key(code, 1), key(code, 0)
def axis(code, v): g.feed(Ev(3, code, v)), g.feed(Ev(0, 0, 0))
def later(s=1): g.tick(time.monotonic() + s, 0.01)


fresh(); tap(L4)
check("paddle", took(), [("pad", b.P3, 1), ("pad", b.P3, 0)])
fresh(L4=["pad", ["B", "LB"]]); tap(L4)
check("LB + B in order", took(), [("pad", LB, 1), ("pad", B, 1), ("pad", B, 0), ("pad", LB, 0)])
fresh(L4=["kbm", ["KEY_C", "KEY_LEFTCTRL"]]); tap(L4)
check("Ctrl + C", took(), [("key", 29, 1), ("key", 46, 1), ("key", 46, 0), ("key", 29, 0)])
fresh(L4=["pad", ["B"]]); key(L4, 1); key(B, 1); key(L4, 0)
check("shared button stays held", took(), [("pad", B, 1)])
fresh(); axis(e.ABS_BRAKE, 128)
check("analog trigger", took(), [("pad", e.ABS_Z, 513)])
fresh("desktop"); tap(A)
check("desktop click", took(), [("mouse", 272, 1), ("mouse", 272, 0)])

fresh(); tap(HOME); later()
check("Home alone", took(), [("pad", HOME, 1), ("pad", HOME, 0)])
fresh(); key(HOME, 1); tap(RB); tap(LB); key(HOME, 0); later()
check("Home + RB / LB", (took(), said), ([], ["@next", "@prev"]))
fresh(); key(HOME, 1); tap(A); key(HOME, 0)
check("Home chord", took(), [("pad", HOME, 1), ("pad", A, 1), ("pad", A, 0), ("pad", HOME, 0)])
fresh(); tap(HOME); key(HOME, 1); key(A, 1); later(); key(A, 0); key(HOME, 0); later()
check("#1 quick double Home", [x[2] for x in took() if x[1] == HOME], [1, 0, 1, 0])
check("#1 nothing left held", +g.count, {})

fresh(); key(A, 1); took(); g.feed(Ev(0, 3, 0)); g.feed(Ev(1, B, 1))
check("#4 asks for the real state", (g.feed(Ev(0, 0, 0)), took()), (True, []))
g.resync({B}, {e.ABS_BRAKE: 255, e.ABS_HAT0X: 0})
check("#4 catches up", took(), [("pad", A, 0), ("pad", B, 1), ("pad", e.ABS_Z, 1023)])

fresh("desktop"); axis(e.ABS_BRAKE, 255); key(A, 1); took()
g.set_profile(bp.resolve(bp.LOCKED[0]))
check("#9 held trigger waits", took(), [("mouse", 272, 0)])
axis(e.ABS_BRAKE, 200); axis(e.ABS_BRAKE, 0)
check("#9 still waits", took(), [])
axis(e.ABS_BRAKE, 255)
check("#9 fresh pull works", took(), [("pad", e.ABS_Z, 1023)])

# ---------------- hiding from Steam ----------------
import bridge_steam as st
box = tempfile.mkdtemp()
st.SYSTEM, st.FLATPAK_ROOTS = os.path.join(box, "steam.desktop"), []
icon = os.path.join(box, "icon.desktop")
st.others = lambda: [icon, os.path.join(box, "missing.desktop")]
check("no Steam", st.state(), "none")
plain = "[Desktop Entry]\nExec=/usr/bin/steam %U\n[Desktop Action Store]\nExec=/usr/bin/steam steam://store\n"
for p in (st.SYSTEM, icon):
    open(p, "w").write(plain)
os.chmod(icon, 0o711)
check("Steam found", st.state(), "shown")
st.set_hidden(True); st.set_hidden(True)
check("hidden once per line", (st.state(), st.read(st.MENU).count(st.ID), st.read(icon).count(st.ID)), ("hidden", 2, 2))
st.set_hidden(False)
check("shown again, all restored", (st.state(), os.path.exists(st.MENU), st.read(icon), os.stat(icon).st_mode & 0o777),
      ("shown", False, plain, 0o711))
own = plain.replace("%U", "-silent %U")
open(st.MENU, "w").write(own); st.set_hidden(True); hid = st.state(); st.set_hidden(False)
check("your own Steam entry survives", (hid, st.read(st.MENU)), ("hidden", own))

# ---------------- app ----------------
a = load("app", "3c-app.py")
from PyQt6.QtTest import QTest
for desktop, want in (("KDE", "xcb;wayland"), ("ubuntu:GNOME", "wayland;xcb"), ("sway", "wayland;xcb")):
    env = {"XDG_CURRENT_DESKTOP": desktop, "DISPLAY": ":0", "WAYLAND_DISPLAY": "wayland-0"}
    a.pick_platform(env)
    check(f"window route on {desktop}", env["QT_QPA_PLATFORM"], want)
errors, told = [], []
sys.excepthook = lambda t, v, tb: errors.append(f"{t.__name__}: {v}")
app = a.QApplication([])
app.setQuitOnLastWindowClosed(False)
real_start = a.Window.start
a.Window.start = lambda self: self.refresh()
a.Window.announce_profile = lambda self: None
a.Window.notify = lambda self, title, *x, **k: told.append(title)
top, soon = app.activeModalWidget, lambda ms, f: a.QTimer.singleShot(ms, f)


def window():
    global w, one, two
    store = bp.Store()
    store.mine = [bp.new_profile(n, bp.LOCKED[0]) for n in ("One", "Two")]
    one, two = (p["id"] for p in store.mine)
    store.active = one
    w = a.Window(store)
    w.show()
    told.clear()


def answer(text):
    QTest.mouseClick(w.panel.content.buttons[text], a.Qt.MouseButton.LeftButton)


window()
check("tray menu", [x.text().strip() for x in w.menu.actions()], ["Profile", "Show", "Quit"])
w.warn_battery(20)
check("battery warning", told, ["3C+ battery low"])
told.clear()
w.start_edit()
soon(20, lambda: w.edit_control("A"))
soon(80, lambda: (w.choose(two), w.step(1), top().pick_pad("A"), top().pick_pad("B"), top().accept()))
QTest.qWait(200)
check("#2 menu open: switch refused, edit kept",
      (w.store.active == one, w.draft["binds"], len(told)), (True, {"A": ["pad", ["B"]]}, 2))
soon(20, lambda: w.choose(two))
soon(60, lambda: (w.choose("default-desktop"), answer("Save")))
QTest.qWait(200)
check("#2 save question answered once", (w.active()["name"], w.store.get(one)["binds"]),
      ("Two", {"A": ["pad", ["B"]]}))
w.start_edit()
soon(20, lambda: w.edit_control("A")); soon(60, w.ask_quit)
QTest.qWait(200)
check("#2 Quit with a menu open", (w.quitting, top()), (True, None))

window()
QTest.keyClick(w.list, a.Qt.Key.Key_Down); QTest.qWait(30)
check("#5 arrow key switches", (w.active()["name"], w.list.currentItem().text()), ("Two", "Two"))
soon(20, lambda: answer("Delete")); w.delete_profile()
check("#6 delete in use", [w.active()["name"], len(w.store.mine)], ["Default controller", 1])
w.activate("default-desktop"); w.remove(w.store.get(one), "default-controller")
check("#6 delete another", w.active()["name"], "Default desktop")

# questions inside the window
def dirty(): w.draft or w.start_edit(); w.draft["binds"]["A"] = ["pad", ["B"]]


window(); dirty(); seen = {}
def look(): seen.update(up=w.panel.isVisible(), full=w.panel.size() == w.size(), open=(w.close(), w.isVisible())[1])
soon(0, look); soon(60, lambda: QTest.keyClick(w.focusWidget(), a.Qt.Key.Key_Escape))
check("X, X again, Esc", (w.close(), w.quitting, w.draft is not None, seen),
      (False, False, True, {"up": True, "full": True, "open": True}))
soon(20, lambda: QTest.keyClick(w.focusWidget(), a.Qt.Key.Key_Tab))
soon(40, lambda: QTest.keyClick(w.focusWidget(), a.Qt.Key.Key_Return))
w.cancel_edit()
check("Tab + Enter discards", (w.draft, w.panel, w.store.get(one)["binds"]), (None, None, {}))
dirty(); soon(20, w.ask_quit); soon(80, lambda: answer("Discard")); w.cancel_edit(); QTest.qWait(150)
check("Quit during a question", w.quitting)

window(); w.start_edit()
soon(20, lambda: (w.panel.content.modes["mouse"].setChecked(True), QTest.keyClick(w.focusWidget(), a.Qt.Key.Key_Return)))
w.edit_control("LS")
check("stick menu, Enter applies", w.draft["sticks"], {"LS": ["mouse", 5]})
soon(20, lambda: w.panel.content.go_click()); soon(80, lambda: top().reject()); w.edit_control("LS")
check("stick menu leads to its click", (w.panel, top(), w.draft["binds"]), (None, None, {}))
w.end_edit()
soon(20, lambda: (w.step(1), w.panel.content.tray.click(), QTest.keyClick(w.focusWidget(), a.Qt.Key.Key_Escape)))
[x for x in w.findChildren(a.QPushButton) if x.text() == "Settings"][0].click()
check("Settings: applies at once, blocks switching, Esc closes",
      (w.settings["close_to_tray"], w.store.active == one, w.panel), (True, True, None))
d = a.SettingsDialog(w, w.settings); d.hide_plain.click()
check("Settings: version", d.version.text(), "Version " + open(os.path.join(HERE, "..", "VERSION")).read().strip())
check("Settings: hides from Steam", (st.state(), d.hide_plain.isChecked()), ("hidden", True))
walk = []
def tabs():
    for _ in range(5):
        walk.append(w.panel.isAncestorOf(w.focusWidget())); QTest.keyClick(w.focusWidget(), a.Qt.Key.Key_Tab)
    QTest.keyClicks(w.panel.content.name, "Renamed"); QTest.keyClick(w.panel.content.name, a.Qt.Key.Key_Return)
soon(20, tabs); w.rename_profile()
check("rename: Tab stays inside, Enter saves", (walk, w.active()["name"]), ([True] * 5, "Renamed"))

window(); w.choose("default-controller")
soon(20, lambda: w.panel.content.accept()); w.start_edit()
check("copy made", (len(w.store.mine), w.draft is not None), (3, True))
w.cancel_edit()
check("#7 Cancel removes the copy", (len(w.store.mine), w.store.active), (2, "default-controller"))
soon(20, lambda: w.panel.content.accept()); w.start_edit(); w.save_edit()
check("#7 Save keeps it", len(w.store.mine), 3)
w.start_edit(); w.cancel_edit()
check("#7 later Cancel keeps it", len(w.store.mine), 3)


class Said:
    def __init__(self, text): self.text = text
    def readAllStandardOutput(self): return self.text.encode()
    def state(self): return a.QProcess.ProcessState.NotRunning


keep = w.proc
for text, want in (("Could not open the controller yet: x\n", "Could not open"),
                   ("Waiting for the 3C+\n", "Waiting for the 3C+. Turn")):
    w.proc = Said(text); w.child_said()
    check("#8 " + want, w.status.text().startswith(want))
w.proc = keep

# a bridge that dies at once, then one that works
broken, good = (os.path.join(tempfile.mkdtemp(), "x.py") for _ in range(2))
open(broken, "w").write("raise SystemExit('broken on purpose')")
open(good, "w").write("import time; print('Waiting for the 3C+', flush=True); time.sleep(30)")
a.Window.start, a.RESTARTS, a.BRIDGE = real_start, (30, 30, 30), broken
window(); QTest.qWait(1500)
check("#3 gives up and says so", (len(w.deaths), told, w.again.isHidden(), w.status.text()),
      (4, ["3C+ Bridge stopped"], False, "broken on purpose"))
a.BRIDGE = good
w.try_again(); QTest.qWait(300); w.proc.kill(); QTest.qWait(500)
check("#3 one crash restarts quietly", (len(w.deaths), w.proc.state().value, len(told), w.again.isHidden()),
      (1, 2, 1, True))
w.close_app()
check("no hidden errors", errors, [])

print(f"{count - len(failed)} of {count} checks passed", flush=True)
os._exit(bool(failed))
