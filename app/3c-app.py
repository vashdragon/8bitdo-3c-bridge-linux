#!/usr/bin/env python3
"""3C+ Bridge: window + tray icon around 3c-bridge.py.

Open  = the bridge runs.   Close = it stops (or hides, see Settings).   Minimize = hides to the tray.
--auto     = started at login: goes to the tray and never pops up over a game.
--detected = started because the controller connected: the same, but only if Settings allows it.
"""
import copy, json, os, re, sys, time, traceback


def pick_platform(env):
    """KDE: through XWayland, because a native window is not told that it was minimized.
    Everywhere else: native. GNOME can lose an XWayland window that was hidden and shown again."""
    if "QT_QPA_PLATFORM" in env:
        return
    if "KDE" in env.get("XDG_CURRENT_DESKTOP", "").upper().split(":"):
        if env.get("DISPLAY"):
            env["QT_QPA_PLATFORM"] = "xcb;wayland"
    elif env.get("WAYLAND_DISPLAY"):
        env["QT_QPA_PLATFORM"] = "wayland;xcb"


pick_platform(os.environ)
import evdev
from PyQt6.QtCore import (QEvent, QEventLoop, QLockFile, QMetaType, QPointF, QProcess, QRectF, QSize, Qt, QThread, QTimer,
                          QVariantAnimation, pyqtSignal)
from PyQt6.QtGui import (QAction, QActionGroup, QColor, QFont, QFontMetricsF, QIcon, QPainter,
                         QPainterPath, QPen, QPixmap)
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFormLayout, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                             QMessageBox, QPushButton, QRadioButton, QSlider, QStackedWidget,
                             QSystemTrayIcon, QToolTip, QVBoxLayout, QWidget)

try:
    from PyQt6.QtDBus import QDBusArgument, QDBusConnection, QDBusMessage
except ImportError:                  # packaged separately on some systems
    QDBusMessage = None

import bridge_profiles as bp
import bridge_settings as bs
import bridge_steam as steam

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE = os.path.join(HERE, "3c-bridge.py")
APP_ID = "3c-bridge"
BG, PANEL, LINE, TEXT, DIM = "#1d211b", "#272d23", "#8fa67a", "#e8eee2", "#9aa58f"
GREEN = "#a9d15c"
AMBER = "#f0a94b"
WARN_AT = (20, 15, 10, 5)      # battery percentages that show a notification
RESTARTS = (1000, 2000, 4000)  # ms before each automatic restart; then give up and say so
BATTERY_DELAY = 10000          # ms after connecting; the first reading can be wrong

CHECK = os.path.join(HERE, "check.png").replace("\\", "/")
STYLE = f"""
QWidget{{background:{BG};color:{TEXT};font-size:14px}}
QPushButton{{background:{PANEL};border:1px solid {LINE};border-radius:6px;padding:6px 14px}}
QPushButton:hover,QPushButton:focus{{border-color:{GREEN}}}
QPushButton:checked{{background:{GREEN};color:{BG};border-color:{GREEN}}}
QPushButton:disabled{{color:#6d7668;border-color:#444c3f}}
QPushButton#main{{background:{GREEN};color:{BG};border-color:{GREEN};font-weight:bold}}
QPushButton#main:hover,QPushButton#main:focus{{border-color:{TEXT}}}
QPushButton#key{{padding:4px 2px;font-size:12px}}
QPushButton#tab{{text-align:left;padding:10px 14px}}
QListWidget{{background:{PANEL};border:1px solid #444c3f;border-radius:6px;padding:4px;outline:0}}
QListWidget::item{{padding:8px;border-radius:4px}}
QListWidget::item:hover{{background:#343c2f}}
QListWidget::item:selected{{background:{GREEN};color:{BG}}}
QLineEdit,QComboBox{{background:{PANEL};border:1px solid {LINE};border-radius:6px;padding:6px}}
QRadioButton::indicator{{width:14px;height:14px;border:2px solid {LINE};border-radius:9px;background:{BG}}}
QRadioButton::indicator:hover,QRadioButton::indicator:focus{{border-color:{TEXT}}}
QRadioButton::indicator:checked{{background:{GREEN};border-color:{GREEN}}}
QCheckBox{{spacing:10px}}
QCheckBox::indicator{{width:16px;height:16px;border:2px solid {LINE};border-radius:4px;background:{BG}}}
QCheckBox::indicator:hover,QCheckBox::indicator:focus{{border-color:{TEXT}}}
QCheckBox::indicator:checked{{background:{GREEN};border-color:{GREEN};image:url({CHECK})}}
QCheckBox::indicator:disabled{{border-color:#444c3f}}
QCheckBox:disabled{{color:#6d7668}}
QSlider::groove:horizontal{{height:6px;border-radius:3px;background:#444c3f}}
QSlider::sub-page:horizontal{{border-radius:3px;background:{GREEN}}}
QSlider::handle:horizontal{{width:18px;height:18px;margin:-6px 0;border-radius:9px;background:{TEXT}}}
QSlider::handle:horizontal:focus{{background:{GREEN}}}
QSlider::sub-page:horizontal:disabled,QSlider::handle:horizontal:disabled{{background:#6d7668}}
QMenu::item:selected{{background:{GREEN};color:{BG}}}
QToolTip{{background:{PANEL};color:{TEXT};border:1px solid {LINE}}}
"""

# control -> (label, shape, x, y, w, h), drawn on a 560 x 390 canvas; circles use their centre
R, C = "rect", "circle"
BUTTONS = {
    "LT": ("LT", R, 106, 16, 88, 24), "RT": ("RT", R, 366, 16, 88, 24),
    "LB": ("LB", R, 106, 48, 88, 22), "RB": ("RB", R, 366, 48, 88, 22),
    "L4": ("L4", R, 202, 48, 40, 22), "R4": ("R4", R, 318, 48, 40, 22),
    "PL": ("PL", R, 86, 260, 34, 52), "PR": ("PR", R, 440, 260, 34, 52),
    "Y": ("Y", C, 390, 118, 27, 27), "X": ("X", C, 361, 147, 27, 27),
    "B": ("B", C, 419, 147, 27, 27), "A": ("A", C, 390, 176, 27, 27),
    "MINUS": ("\u2212", C, 243, 134, 20, 20), "PLUS": ("+", C, 317, 134, 20, 20),
    "HOME": ("\u2302", C, 280, 170, 28, 28),
}
ELITE = {"L4": "P3", "R4": "P1", "PL": "P4", "PR": "P2"}
DPAD = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
DX, DY = 222, 222
STICKS = {"LS": ("LX", "LY", "L3", 170, 147), "RS": ("RX", "RY", "R3", 338, 222)}
SIDE = 170    # room on each side for binding labels


def control_rect(name):
    if name in BUTTONS:
        _, shape, x, y, w, h = BUTTONS[name]
        return QRectF(x, y, w, h) if shape == R else QRectF(x - w / 2, y - h / 2, w, h)
    if name in DPAD:
        x, y = DPAD[name]
        return QRectF(DX + x * 19 - 9.5, DY + y * 19 - 9.5, 19, 19)
    _, _, _, x, y = STICKS[name]
    return QRectF(x - 31, y - 31, 62, 62)


def body_path():
    def half(p, m):
        x = (lambda v: 560 - v) if m else (lambda v: v)
        if not m:
            p.moveTo(280, 88)
            p.lineTo(x(190), 88)
            p.cubicTo(x(150), 78, x(96), 84, x(76), 124)
            p.cubicTo(x(52), 180, x(34), 262, x(40), 322)
            p.cubicTo(x(46), 372, x(92), 376, x(116), 340)
            p.cubicTo(x(136), 308, x(150), 278, x(190), 276)
            p.lineTo(280, 276)
        else:
            p.lineTo(x(190), 276)
            p.cubicTo(x(150), 278, x(136), 308, x(116), 340)
            p.cubicTo(x(92), 376, x(46), 372, x(40), 322)
            p.cubicTo(x(34), 262, x(52), 180, x(76), 124)
            p.cubicTo(x(96), 84, x(150), 78, x(190), 88)
            p.closeSubpath()
    p = QPainterPath()
    half(p, False)
    half(p, True)
    return p


BODY = body_path()


class PadView(QWidget):
    """The controller outline. mode: view (live), edit (click to rebind), pick (choose outputs)."""
    clicked = pyqtSignal(str)

    def __init__(self, mode="view"):
        super().__init__()
        self.mode, self.live, self.hover = mode, mode == "pick", None
        self.keys, self.axes = set(), {}
        self.tags, self.changed, self.tips = [], set(), {}
        self.side = 0 if mode == "pick" else SIDE
        self.setMouseTracking(True)
        self.setMinimumSize(int((560 + 2 * self.side) * 0.72), int(390 * 0.72))

    def reset(self, live):
        self.keys, self.axes, self.live = set(), {}, live
        self.update()

    def set_state(self, keys, axes):
        self.keys, self.axes = keys, axes
        self.update()

    def set_mode(self, mode):
        self.mode, self.hover = mode, None
        self.unsetCursor()
        self.update()

    def set_profile(self, profile):
        """Label every control that does something other than its own normal job."""
        full, plain = bp.resolve(profile), bp.BASE["controller"]
        self.changed = set(profile["binds"]) | set(profile["sticks"])
        self.tips, left, right = {}, [], []
        arrows = all(full["binds"][d] == ["kbm", [f"KEY_{d}"]] for d in DPAD)
        for name in bp.INPUTS + bp.STICKS:
            stick = name in bp.STICKS
            what = bp.STICK_MODES[full["sticks"][name][0]] if stick else bp.describe(full["binds"][name])
            label = bp.IN_NAME.get(name, name)
            if stick:
                click = STICKS[name][2]
                self.tips[name] = f"{label}: {what}\nClick: {bp.describe(full['binds'][click])}"
                if full["sticks"][name][0] == plain["sticks"][name][0]:
                    continue
                what = what.split()[0]
            else:
                self.tips[name] = f"{label}: {what}"
                if full["binds"][name] == plain["binds"][name] or (
                        what == "Nothing" and name not in self.changed):
                    continue
            if arrows and name in DPAD:
                if name != "LEFT":
                    continue
                label, what = "D-pad", "Arrow keys"
            where = {"L3": "LS", "R3": "RS"}.get(name, name)
            label = {"L3": "L-click", "R3": "R-click", "UP": "Up", "DOWN": "Down", "LEFT": "Left",
                     "RIGHT": "Right"}.get(name, label) if label != "D-pad" else label
            at = control_rect(where).center()
            (left if at.x() <= 280 else right).append((at.y(), label, what, where, name in self.changed))
        self.tags = []
        for side, items in ((0, left), (1, right)):
            items.sort(key=lambda t: t[0])
            step = min(30, 372 / max(1, len(items)))
            y = max(20, min(sum(t[0] for t in items) / max(1, len(items)) - step * (len(items) - 1) / 2,
                            378 - step * (len(items) - 1)))
            for _, label, what, where, mine in items:
                self.tags.append((side, y, label, what, where, mine))
                y += step
        self.update()

    # ---- mouse ----
    def place(self):
        w = 560 + 2 * self.side
        k = min(self.width() / w, self.height() / 390)
        return k, (self.width() - w * k) / 2 + self.side * k, (self.height() - 390 * k) / 2

    def hit(self, pos):
        k, ox, oy = self.place()
        p = QPointF((pos.x() - ox) / k, (pos.y() - oy) / k)
        for name in [*BUTTONS, *DPAD, *STICKS]:
            if control_rect(name).adjusted(-3, -3, 3, 3).contains(p):
                return name
        return None

    def mouseMoveEvent(self, ev):
        name = self.hit(ev.position())
        if name != self.hover:
            self.hover = name
            if self.mode != "view" and name:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.unsetCursor()
            if self.mode == "pick" and name:
                name = STICKS[name][2] if name in STICKS else name
                QToolTip.showText(ev.globalPosition().toPoint(), bp.PAD_NAME[name], self)
            else:
                QToolTip.showText(ev.globalPosition().toPoint(), self.tips.get(name, ""), self)
            self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, ev):
        name = self.hit(ev.position())
        if name and self.mode != "view" and ev.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(name)

    # ---- drawing ----
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k, ox, oy = self.place()
        p.translate(ox, oy)
        p.scale(k, k)
        faded = self.mode == "view" and not self.live
        p.setOpacity(0.4 if faded else 1)
        lit = QColor(GREEN)
        p.setPen(QPen(QColor(LINE), 2.5))
        p.setBrush(QColor(PANEL))
        p.drawPath(BODY)
        keys = self.keys

        def outline(name, width=1.8):
            if self.hover == name and self.mode != "view":
                return QPen(QColor(TEXT), 2.6)
            if name in self.changed:
                return QPen(lit, 2.6)
            return QPen(QColor(LINE), width)

        def label(rect, text, on, size):
            f = QFont(self.font())
            f.setPixelSize(size)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(BG if on else TEXT))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

        # lines from the labels, under the buttons
        for side, y, _, _, where, mine in self.tags:
            at, c = control_rect(where).center(), QColor(GREEN if mine else LINE)
            c.setAlpha(150 if mine else 90)
            p.setPen(QPen(c, 1.2))
            x = -14 if side == 0 else 574
            p.drawLine(QPointF(x, y), QPointF(x + (12 if side == 0 else -12), y))
            p.drawLine(QPointF(x + (12 if side == 0 else -12), y), at)

        for name, (text, shape, *_) in BUTTONS.items():
            r, on, pull = control_rect(name), name in keys, 0
            if name in ("LT", "RT") and self.mode != "pick":
                on, pull = False, self.axes.get(name, 0) / 255
            pen = outline(name)
            if name in ("PL", "PR"):
                pen.setStyle(Qt.PenStyle.DashLine)   # dashed = on the back
            p.setPen(pen)
            p.setBrush(lit if on else QColor(BG))
            p.drawRoundedRect(r, 7, 7) if shape == R else p.drawEllipse(r)
            if pull > 0.01:
                clip = QPainterPath()
                clip.addRoundedRect(r.adjusted(1, 1, -1, -1), 6, 6)
                p.save()
                p.setClipPath(clip)
                p.fillRect(QRectF(r.x(), r.bottom() - r.height() * pull, r.width(), r.height() * pull), lit)
                p.restore()
            if self.mode == "pick":
                text = ELITE.get(name, text)
            label(r, text, on or pull > 0.6, 16 if name == "HOME" else 12 if shape == C else 11)

        cross = QPainterPath()
        cross.addRoundedRect(QRectF(DX - 9.5, DY - 28.5, 19, 57), 4, 4)
        bar = QPainterPath()
        bar.addRoundedRect(QRectF(DX - 28.5, DY - 9.5, 57, 19), 4, 4)
        p.setPen(QPen(QColor(LINE), 2))
        p.setBrush(QColor(BG))
        p.drawPath(cross.united(bar))
        for name in DPAD:
            r = control_rect(name).adjusted(2.5, 2.5, -2.5, -2.5)
            special = name in self.changed or (self.hover == name and self.mode != "view")
            p.setPen(outline(name) if special else Qt.PenStyle.NoPen)
            p.setBrush(lit if name in keys else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(r, 3, 3)

        for name, (ax, ay, click, x, y) in STICKS.items():
            dx, dy = (self.axes.get(ax, 128) - 128) / 128, (self.axes.get(ay, 128) - 128) / 128
            on, moved = click in keys, dx * dx + dy * dy > 0.02
            p.setPen(outline(name, 2))
            p.setBrush(QColor(BG))
            p.drawEllipse(QPointF(x, y), 31, 31)
            p.setPen(QPen(lit if moved or on or click in self.changed else QColor(LINE), 2))
            p.setBrush(lit if on else QColor(PANEL))
            p.drawEllipse(QPointF(x + dx * 12, y + dy * 12), 18, 18)

        # the labels themselves
        p.setOpacity(0.6 if faded else 1)
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        fm = QFontMetricsF(f)
        for side, y, name, what, _, mine in self.tags:
            text = fm.elidedText(f"{name}: {what}", Qt.TextElideMode.ElideRight, SIDE - 32)
            w = fm.horizontalAdvance(text) + 14
            box = QRectF(-14 - w if side == 0 else 574, y - 10, w, 20)
            p.setPen(QPen(QColor(GREEN if mine else LINE), 1.4 if mine else 1))
            p.setBrush(QColor(PANEL))
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor(TEXT))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

        if faded:
            p.setOpacity(1)
            box = QRectF(180, 160, 200, 44)
            p.setPen(QPen(QColor(AMBER), 2))
            p.setBrush(QColor(BG))
            p.drawRoundedRect(box, 8, 8)
            label(box, "Not connected", False, 18)
        p.end()


class BindDialog(QDialog):
    """Choose what one button sends: controller buttons, or keys and mouse buttons."""
    def __init__(self, parent, name, bind, default):
        super().__init__(parent)
        self.default, self.picked = default, {"pad": set(), "kbm": set()}
        title = bp.IN_NAME.get(name, name)
        self.setWindowTitle(f"Bind {title}")
        head = QLabel(f"<b>{title}</b> will send:")
        self.summary = QLabel()
        self.summary.setStyleSheet(f"color:{GREEN};font-size:16px;font-weight:bold")
        top = QHBoxLayout()
        top.addWidget(head)
        top.addWidget(self.summary, 1)

        self.tabs, self.pages = QButtonGroup(self), QStackedWidget()
        side = QVBoxLayout()
        for i, text in enumerate(("Controller", "Keyboard / Mouse")):
            b = QPushButton(text)
            b.setObjectName("tab")
            b.setCheckable(True)
            self.tabs.addButton(b, i)
            side.addWidget(b)
        side.addStretch(1)
        self.tabs.idClicked.connect(self.show_tab)

        self.pad = PadView("pick")
        self.pad.clicked.connect(self.pick_pad)
        self.pages.addWidget(self.pad)
        self.key_buttons = {}
        self.pages.addWidget(self.keyboard())
        middle = QHBoxLayout()
        middle.addLayout(side)
        middle.addWidget(self.pages, 1)

        note = QLabel("Pick one or more. They are held together for as long as you hold the button."
                      + ("\nHome with LB or RB always switches profiles." if name == "HOME" else ""))
        note.setStyleSheet(f"color:{DIM}")
        reset, clear, cancel, apply = (QPushButton(t) for t in
                                       ("Reset to default", "Clear", "Cancel", "Apply"))
        apply.setObjectName("main")
        apply.setDefault(True)
        reset.clicked.connect(lambda: self.load(self.default))
        clear.clicked.connect(self.clear)
        cancel.clicked.connect(self.reject)
        apply.clicked.connect(self.accept)
        row = QHBoxLayout()
        for w in (reset, clear):
            w.setAutoDefault(False)
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(apply)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(12)
        box.addLayout(top)
        box.addLayout(middle, 1)
        box.addWidget(note)
        box.addLayout(row)
        self.resize(960, 540)
        self.load(bind if bind[1] else ["pad", []])

    def keyboard(self):
        page = QWidget()
        grid = QGridLayout(page)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        def put(row, col, item):
            text, key, width = item
            b = QPushButton(text)
            b.setObjectName("key")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setMinimumWidth(10)
            b.setFixedHeight(32)
            b.clicked.connect(lambda on, k=key: self.pick_key(k, on))
            grid.addWidget(b, row, col, 1, width)
            self.key_buttons[key] = b

        for r, row in enumerate(bp.KEY_ROWS):
            col = seen = 0
            for item in row:
                if item is None:
                    col = (6, 24, 42, 62)[seen] if r == 0 else 62
                    seen += 1
                elif isinstance(item, int):
                    col += item
                else:
                    put(r, col, item)
                    col += item[2]
        for r, (title, row) in enumerate((("Mouse", bp.MOUSE_ROW), ("Media", bp.MEDIA_ROW))):
            lab = QLabel(title)
            lab.setStyleSheet(f"color:{DIM}")
            grid.addWidget(lab, 7 + 2 * r, 0, 1, 20)
            for i, item in enumerate(row):
                put(8 + 2 * r, i * 11, item)
        for c in range(77):
            grid.setColumnStretch(c, 1)
            grid.setColumnMinimumWidth(c, 5)
        grid.setRowMinimumHeight(6, 6)
        grid.setRowStretch(11, 1)
        return page

    def kind(self):
        return "pad" if self.pages.currentIndex() == 0 else "kbm"

    def load(self, bind):
        kind, outs = bind
        self.picked[kind] = set(outs)
        self.show_tab(0 if kind == "pad" else 1)

    def clear(self):
        self.picked[self.kind()] = set()
        self.refresh()

    def show_tab(self, i):
        self.tabs.button(i).setChecked(True)
        self.pages.setCurrentIndex(i)
        self.refresh()

    def pick_pad(self, name):
        self.picked["pad"] ^= {STICKS[name][2] if name in STICKS else name}
        self.refresh()

    def pick_key(self, key, on):
        (self.picked["kbm"].add if on else self.picked["kbm"].discard)(key)
        self.refresh()

    def result_bind(self):
        return bp.clean_bind([self.kind(), list(self.picked[self.kind()])])

    def refresh(self):
        self.pad.set_state(self.picked["pad"], {})
        for key, b in self.key_buttons.items():
            b.setChecked(key in self.picked["kbm"])
        self.summary.setText(bp.describe(self.result_bind()))


class StickDialog(QDialog):
    def __init__(self, parent, name, stick, default, click):
        super().__init__(parent)
        self.change_click = False
        self.setWindowTitle(f"Bind {bp.IN_NAME[name]}")
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 18, 14)
        box.setSpacing(10)
        box.addWidget(QLabel(f"<b>{bp.IN_NAME[name]}</b> works as:"))
        self.modes = {}
        for mode, text in bp.STICK_MODES.items():
            self.modes[mode] = QRadioButton(text)
            self.modes[mode].toggled.connect(self.refresh)
            box.addWidget(self.modes[mode])
        self.speed = QSlider(Qt.Orientation.Horizontal, minimum=1, maximum=10, pageStep=1)
        self.speed.valueChanged.connect(self.refresh)
        self.speed_label = QLabel()
        box.addWidget(self.speed_label)
        box.addWidget(self.speed)
        more = QPushButton(f"Change stick click ({bp.describe(click)})...")
        more.clicked.connect(self.go_click)
        reset, cancel, apply = QPushButton("Reset to default"), QPushButton("Cancel"), QPushButton("Apply")
        apply.setObjectName("main")
        apply.setDefault(True)
        reset.clicked.connect(lambda: self.load(default))
        cancel.clicked.connect(self.reject)
        apply.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(reset)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(apply)
        for b in (more, reset, cancel):
            b.setAutoDefault(False)
        box.addSpacing(6)
        box.addWidget(more)
        box.addSpacing(6)
        box.addLayout(row)
        self.setMinimumWidth(440)
        self.load(stick)

    def load(self, stick):
        self.modes[stick[0]].setChecked(True)
        self.speed.setValue(stick[1])
        self.refresh()

    def value(self):
        return [next(m for m, b in self.modes.items() if b.isChecked()), self.speed.value()]

    def refresh(self, *_):
        on = self.modes["mouse"].isChecked() or self.modes["scroll"].isChecked()
        self.speed.setEnabled(on)
        self.speed_label.setText(f"Speed: {self.speed.value()}" if on else "Speed (mouse and scroll only)")

    def go_click(self):
        self.change_click = True
        self.accept()


class SettingsDialog(QDialog):
    """Every box takes effect as soon as it is clicked."""
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Settings")
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 14)
        box.setSpacing(4)

        def option(text, note, on, slot):
            check = QCheckBox(text)
            check.setChecked(on)
            check.clicked.connect(lambda want: self.change(check, slot, want))
            small = QLabel(note)
            small.setWordWrap(True)
            small.setAlignment(Qt.AlignmentFlag.AlignTop)
            small.setStyleSheet(f"color:{DIM};font-size:12px;margin-left:30px;margin-bottom:12px")
            box.addWidget(check)
            box.addWidget(small)
            return check

        self.login = option("Launch on startup", "Starts in the tray when you log in.",
                            bs.starts_at_login(), bs.start_at_login)
        ready = bs.can_detect()
        self.detect = option(
            "Launch on controller detection",
            "Starts in the tray when the 3C+ connects over Bluetooth. Nothing happens if the app is already open."
            if ready else "Not available: the detection rule isn't installed on this computer.",
            ready and settings["launch_on_connect"], lambda on: self.put("launch_on_connect", on))
        self.detect.setEnabled(ready)
        self.tray = option("Close to tray", "The X button hides the window and the controller keeps working. "
                           "To quit, right-click the tray icon.",
                           settings["close_to_tray"], lambda on: self.put("close_to_tray", on))
        found = steam.state()
        self.hide_plain = option(
            "Hide the plain 3C+ from Steam",
            "Steam would otherwise list the controller twice. While hidden, Steam sees it over Bluetooth only "
            "when this app is running. Restart Steam after changing this."
            if found != "none" else "Not available: Steam wasn't found on this computer.",
            found == "hidden", steam.set_hidden)
        self.hide_plain.setEnabled(found != "none")
        done = QPushButton("Close")
        done.setDefault(True)
        done.clicked.connect(self.accept)
        box.addStretch(1)
        self.version = QLabel(f"Version {bs.version()}")
        self.version.setStyleSheet(f"color:{DIM};font-size:12px")
        self.version.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        row.addWidget(self.version)
        row.addStretch(1)
        row.addWidget(done)
        box.addLayout(row)
        self.setFixedWidth(460)

    def put(self, key, on):
        bs.save({**self.settings, key: on})
        self.settings[key] = on

    def change(self, check, slot, want):
        try:
            slot(want)
        except OSError as x:
            check.setChecked(not want)
            QMessageBox.warning(self, "Settings", f"That setting could not be saved: {x}")


class Panel(QWidget):
    """Shows a dialog inside the window, so it is there at once; only the dimming behind it
    fades in. (A separate window has to wait for the desktop, which can take a second or two.)"""
    def __init__(self, parent, content, title=""):
        super().__init__(parent)
        self.content, self.shade, self.loop = content, 0, QEventLoop(self)
        self.setStyleSheet(f"""
            #ask{{background:{PANEL};border:1px solid {LINE};border-radius:10px}}
            #ask QLabel,#ask QCheckBox,#ask QRadioButton,#ask QSlider{{background:transparent}}
            #ask QPushButton{{background:{BG}}}
            #ask QPushButton#main{{background:{GREEN}}}
            #ask QPushButton#main:disabled{{background:{BG}}}
            #ask QLineEdit,#ask QComboBox{{background:{BG}}}""")
        content.setObjectName("ask")
        content.setParent(self, Qt.WindowType.Widget)
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        if title:
            head = QLabel(title)
            head.setIndent(0)
            head.setStyleSheet("font-size:17px;font-weight:bold;margin-bottom:8px")
            content.layout().insertWidget(0, head)
        QVBoxLayout(self).addWidget(content, 0, Qt.AlignmentFlag.AlignCenter)
        content.finished.connect(self.loop.quit)
        self.fade = QVariantAnimation(self, startValue=0, endValue=150, duration=220)
        self.fade.valueChanged.connect(self.set_shade)

    def run(self, focus=None):
        self.setGeometry(self.parentWidget().rect())
        self.content.show()
        self.show()
        self.raise_()
        focus = focus or next(iter(self.stops()), None)
        if focus:
            focus.setFocus(Qt.FocusReason.TabFocusReason)
        self.fade.start()
        self.loop.exec()
        self.hide()
        self.deleteLater()
        return self.content.result()

    def reject(self):
        self.content.reject()

    def set_shade(self, value):
        self.shade = value
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, self.shade))
        p.end()

    def mousePressEvent(self, ev):
        ev.accept()                  # nothing behind it can be clicked

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.reject()
        ev.accept()

    def stops(self):
        """Everything Tab can land on, in order."""
        found, w = [], self.content.nextInFocusChain()
        while w is not self.content:
            if (self.content.isAncestorOf(w) and w.isEnabled() and w.isVisible()
                    and w.focusPolicy() & Qt.FocusPolicy.TabFocus
                    and (not isinstance(w, QRadioButton) or w.isChecked())):
                found.append(w)
            w = w.nextInFocusChain()
        return found

    def focusNextPrevChild(self, forward):
        """Tab stays inside the panel."""
        stops, now = self.stops(), self.window().focusWidget()
        if stops:
            i = stops.index(now) if now in stops else -1 if forward else 0
            stops[(i + (1 if forward else -1)) % len(stops)].setFocus(
                Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)
        return True


class Question(QDialog):
    """buttons: labels from left to right. Closing it any other way answers nothing, the safe choice."""
    def __init__(self, parent, text, buttons, default):
        super().__init__(parent)
        self.answer, self.buttons = None, {}
        body = QLabel(text)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        row = QHBoxLayout()
        row.addStretch(1)
        for name in buttons:
            b = self.buttons[name] = QPushButton(name)
            b.clicked.connect(lambda _, n=name: self.pick(n))
            row.addWidget(b)
        self.buttons[default].setDefault(True)
        inside = QVBoxLayout(self)
        inside.setContentsMargins(22, 18, 22, 18)
        inside.setSpacing(12)
        inside.addWidget(body)
        inside.addLayout(row)
        self.setFixedWidth(440)

    def pick(self, name):
        self.answer = name
        self.accept()


class NameDialog(QDialog):
    def __init__(self, parent, title, name, taken, sources=None, source=0):
        super().__init__(parent)
        self.taken = {t.casefold() for t in taken}
        self.setWindowTitle(title)
        self.name = QLineEdit(name, maxLength=32)
        self.name.selectAll()
        self.source = QComboBox()
        form = QFormLayout()
        form.addRow("Name", self.name)
        if sources:
            self.source.addItems(sources)
            self.source.setCurrentIndex(source)
            form.addRow("Start from", self.source)
        self.problem = QLabel()
        self.problem.setStyleSheet(f"color:{AMBER}")
        cancel, self.ok = QPushButton("Cancel"), QPushButton("OK")
        self.ok.setObjectName("main")
        self.ok.setDefault(True)
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.ok.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(self.problem, 1)
        row.addWidget(cancel)
        row.addWidget(self.ok)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.addLayout(form)
        box.addSpacing(8)
        box.addLayout(row)
        self.setMinimumWidth(400)
        self.name.textChanged.connect(self.check)
        self.check()

    def check(self, *_):
        text = self.name.text().strip()
        self.problem.setText("That name is taken." if text.casefold() in self.taken else "")
        self.ok.setEnabled(bool(text) and text.casefold() not in self.taken)


def make_icon(live=True):
    icon = QIcon()
    for size in (22, 32, 48, 64, 128):
        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        k = size / 520
        p.translate(size / 2, size / 2)
        p.scale(k, k)
        p.translate(-280, -224)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(GREEN if live else "#8a8f86"))
        p.drawPath(BODY)
        p.setBrush(QColor(BG))
        p.drawEllipse(QPointF(170, 155), 34, 34)
        p.drawEllipse(QPointF(390, 155), 34, 34)
        if not live:   # amber badge, so the state does not depend on colour alone
            p.setPen(QPen(QColor(BG), 18))
            p.setBrush(QColor(AMBER))
            p.drawEllipse(QPointF(430, 330), 92, 92)
            p.setPen(QPen(QColor(BG), 30, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(396, 296), QPointF(464, 364))
            p.drawLine(QPointF(464, 296), QPointF(396, 364))
        p.end()
        icon.addPixmap(pix)
    return icon


class Window(QWidget):
    def __init__(self, store=None):
        super().__init__()
        self.store = store or bp.Store()
        self.settings = bs.load()
        self.popup_id = 0            # the profile popup on screen, so it can be closed
        self.draft = None            # the copy being edited; None = not editing
        self.panel = None            # the menu or question open inside the window
        self.fresh = None            # editing a just-made profile: the one to go back to
        self.reason = ""             # the bridge's own last words, if it failed
        self.mac = self.battery = None
        self.warned = 101            # lowest warning already shown
        self.connected = self.quitting = self.lost = False
        self.icons = {True: make_icon(True), False: make_icon(False)}
        self.icon_live = None
        self.error, self.buffer, self.watching = "", "", None
        self.setWindowTitle("3C+ Bridge")

        self.list = QListWidget()
        self.list.setFixedWidth(222)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.currentItemChanged.connect(self.list_picked)   # mouse or arrow keys
        self.new_b, self.rename_b, self.delete_b = (QPushButton(t) for t in ("New", "Rename", "Delete"))
        self.new_b.clicked.connect(self.new_profile)
        self.rename_b.clicked.connect(self.rename_profile)
        self.delete_b.clicked.connect(self.delete_profile)
        for b in (self.new_b, self.rename_b, self.delete_b):
            b.setStyleSheet("padding:6px 4px;font-size:13px")
        small = QHBoxLayout()
        small.setSpacing(6)
        for b in (self.new_b, self.rename_b, self.delete_b):
            small.addWidget(b)
        head = QLabel("Profiles")
        head.setStyleSheet(f"color:{DIM};font-weight:bold")
        side = QVBoxLayout()
        side.addWidget(head)
        side.addWidget(self.list, 1)
        tip = QLabel("On the controller: hold <b>Home</b> and tap <b>LB</b> or <b>RB</b> to switch.")
        tip.setWordWrap(True)
        tip.setFixedWidth(222)
        tip.setStyleSheet(f"color:{DIM};font-size:12px")
        side.addWidget(tip)
        side.addLayout(small)

        self.title = QLabel()
        self.title.setStyleSheet("font-size:17px;font-weight:bold")
        self.hint = QLabel()
        self.hint.setStyleSheet(f"color:{DIM}")
        self.edit_b, self.save_b, self.cancel_b = (QPushButton(t) for t in
                                                   ("Edit profile", "Save", "Cancel"))
        self.save_b.setObjectName("main")
        self.edit_b.clicked.connect(self.start_edit)
        self.save_b.clicked.connect(self.save_edit)
        self.cancel_b.clicked.connect(self.cancel_edit)
        top = QHBoxLayout()
        top.addWidget(self.title)
        top.addSpacing(10)
        top.addWidget(self.hint, 1)
        for b in (self.edit_b, self.cancel_b, self.save_b):
            top.addWidget(b)
        self.view = PadView()
        self.view.clicked.connect(self.edit_control)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.again = QPushButton("Try again")
        self.again.clicked.connect(self.try_again)
        self.again.hide()
        hide = QPushButton("Hide to tray")
        hide.clicked.connect(self.to_tray)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.again)
        settings = QPushButton("Settings")
        settings.clicked.connect(lambda: self.open_inside(SettingsDialog(self, self.settings), "Settings"))
        row.addWidget(settings)
        row.addWidget(hide)
        main = QVBoxLayout()
        main.addLayout(top)
        main.addWidget(self.view, 1)
        main.addLayout(row)
        box = QHBoxLayout(self)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(16)
        box.addLayout(side)
        box.addLayout(main, 1)
        self.resize(1160, 560)

        self.tray = QSystemTrayIcon(self.icons[False], self)
        self.menu = QMenu()
        self.profile_menu = self.menu.addMenu("Profile")
        self.profile_group = None
        for text, slot in (("Show", self.bring_back),
                           ("Send test notification", self.test_notification),
                           ("Quit", self.ask_quit)):
            act = QAction(text, self.menu)
            act.triggered.connect(slot)
            self.menu.addAction(act)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.tray_click)
        self.tray.show()

        self.batt_timer = QTimer(self, interval=60000, timeout=self.ask_battery)
        self.batt_timer.start()
        self.batt_first = QTimer(self, interval=BATTERY_DELAY, singleShot=True,
                                 timeout=self.ask_battery)
        self.batt = QProcess(self)
        self.batt.finished.connect(self.got_battery)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.child_said)
        self.proc.started.connect(self.child_started)
        self.proc.finished.connect(self.child_ended)
        self.proc.errorOccurred.connect(
            lambda x: self.child_ended() if x == QProcess.ProcessError.FailedToStart else None)
        self.deaths = []             # when the bridge died, to stop restarting a broken one
        self.restart = QTimer(self, singleShot=True, timeout=self.start)
        self.fill_list()
        self.show_profile()
        self.start()
        if self.store.problem:
            QTimer.singleShot(0, lambda: QMessageBox.warning(self, "3C+ Bridge", self.store.problem))

    # ---- profiles ----
    def active(self):
        return self.store.get(self.store.active)

    def fill_list(self):
        self.list.blockSignals(True)
        self.list.clear()
        for p in self.store.all():
            item = QListWidgetItem(p["name"] + ("  (locked)" if bp.is_locked(p) else ""))
            item.setData(Qt.ItemDataRole.UserRole, p["id"])
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.profile_menu.clear()
        self.profile_group = QActionGroup(self.profile_menu)
        for p in self.store.all():
            act = QAction(p["name"].replace("&", "&&"), self.profile_group, checkable=True)
            act.setData(p["id"])
            act.triggered.connect(lambda _, pid=p["id"]: self.choose(pid, announce=True))
            self.profile_menu.addAction(act)

    def show_profile(self):
        p, editing = self.draft or self.active(), self.draft is not None
        locked = bp.is_locked(p)
        self.title.setText(p["name"].replace("&", "&&"))
        dirty = editing and self.draft != self.active()
        self.hint.setText(("Click a button to change it." + ("  Unsaved changes." if dirty else "")) if editing
                          else "Locked. Editing makes a copy." if locked else "")
        self.edit_b.setVisible(not editing)
        self.save_b.setVisible(editing)
        self.cancel_b.setVisible(editing)
        self.new_b.setEnabled(not editing)
        self.rename_b.setEnabled(not editing and not locked)
        self.delete_b.setEnabled(not editing and not locked)
        self.view.set_profile(p)
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == self.store.active:
                self.list.setCurrentRow(i)
        self.list.blockSignals(False)
        for act in self.profile_group.actions():
            act.setChecked(act.data() == self.store.active)
        self.refresh()

    def write_store(self):
        try:
            self.store.save()
            return True
        except OSError as x:
            QMessageBox.warning(self, "3C+ Bridge", f"Your profiles could not be saved: {x}")
            return False

    def activate(self, pid):
        self.store.active = pid
        self.write_store()
        self.tell(profile=self.active())
        self.show_profile()

    def menu_open(self):
        """The dialog or question on screen, if any. Profiles stay put until it is answered."""
        return QApplication.activeModalWidget() or self.panel

    def open_inside(self, content, title="", focus=None):
        self.panel = Panel(self, content, title)
        try:
            return self.panel.run(focus)
        finally:
            self.panel = None

    def ask(self, title, text, buttons, default):
        q = Question(self, text, buttons, default)
        self.open_inside(q, title, q.buttons[default])
        return q.answer

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self.panel:
            self.panel.setGeometry(self.rect())

    def answer_first(self):
        self.notify("Finish the open menu first", "Then you can switch profiles.")
        self.bring_back()
        self.show_profile()          # puts the marks in the list and tray menu back

    def choose(self, pid, announce=False):
        """Picked in the window or the tray menu. Takes effect right away."""
        if self.menu_open():
            self.answer_first()
        elif pid != self.store.active and self.settle_edits():
            self.activate(pid)
            if announce:
                self.announce_profile()
        else:
            self.show_profile()

    def list_picked(self, item, _=None):
        if item is not None:         # after the list has finished moving its highlight
            pid = item.data(Qt.ItemDataRole.UserRole)
            QTimer.singleShot(0, lambda: self.choose(pid))

    def step(self, by):
        """Home + LB / RB on the controller."""
        if self.draft is not None or self.menu_open():
            self.notify("Finish editing first" if self.draft is not None else "Finish the open menu first",
                        "Then you can switch profiles.")
            return
        ids = [p["id"] for p in self.store.all()]
        self.activate(ids[(ids.index(self.store.active) + by) % len(ids)])
        self.announce_profile()

    def announce_profile(self):
        """A short popup. The last one is closed first, so quick taps don't pile up.
        (Updating it in place fails: KDE does not show one again once it has faded.)"""
        title, text = self.active()["name"], "Controller profile"
        if QDBusMessage is not None:
            def typed(value, kind):
                arg = QDBusArgument()
                arg.add(value, kind.value)
                return arg

            def method(name, *args):
                msg = QDBusMessage.createMethodCall("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                                                    "org.freedesktop.Notifications", name)
                msg.setArguments(args)
                return msg
            kind, bus = QMetaType.Type, QDBusConnection.sessionBus()
            if self.popup_id:
                bus.send(method("CloseNotification", typed(self.popup_id, kind.UInt)))
            msg = method("Notify", "3C+ Bridge", typed(0, kind.UInt), os.path.join(HERE, "icon.png"),
                              title, text, typed([], kind.QStringList),
                              {"transient": True, "desktop-entry": APP_ID}, 2500)
            reply = bus.call(msg, timeout=500)
            if reply.type() == QDBusMessage.MessageType.ReplyMessage:
                self.popup_id = reply.arguments()[0]
                return
        self.tray.showMessage(title, text, QSystemTrayIcon.MessageIcon.Information, 2500)

    def names(self, but=None):
        return [p["name"] for p in self.store.all() if p is not but]

    def free_name(self, name):
        names, n, tail = {x.casefold() for x in self.names()}, 2, name
        while tail.casefold() in names:
            tail, n = f"{name} {n}", n + 1
        return tail

    def new_profile(self):
        every = self.store.all()
        d = NameDialog(self, "New profile", self.free_name("My profile"), self.names(),
                       [p["name"] for p in every], every.index(self.active()))
        if self.open_inside(d, d.windowTitle(), d.name):
            self.add_profile(d.name.text().strip(), every[d.source.currentIndex()])

    def add_profile(self, name, source):
        p, before = bp.new_profile(name, source), self.store.active
        self.store.mine.append(p)
        self.fill_list_after(p["id"])
        self.begin(p)
        self.fresh = before          # Cancel removes the new profile and goes back to this one

    def rename_profile(self):
        p = self.active()
        d = NameDialog(self, "Rename profile", p["name"], self.names(but=p))
        if self.open_inside(d, d.windowTitle(), d.name):
            p["name"] = d.name.text().strip()
            self.write_store()
            self.fill_list()
            self.show_profile()

    def delete_profile(self):
        p = self.active()
        if self.ask("Delete profile", f"Delete \u201c{p['name']}\u201d? This can't be undone.",
                    ("Delete", "Keep"), "Keep") == "Delete":
            self.remove(p, f"default-{p['base']}")

    def remove(self, p, fallback):
        """Only moves to another profile if the removed one was in use."""
        self.store.mine.remove(p)
        self.fill_list_after(fallback if self.store.active == p["id"] else self.store.active)

    def fill_list_after(self, pid):
        self.store.active = pid
        self.fill_list()
        self.activate(pid)

    # ---- editing ----
    def start_edit(self):
        p = self.active()
        if bp.is_locked(p):
            d = NameDialog(self, "Copy to edit", self.free_name("My " + p["base"]), self.names())
            if self.open_inside(d, d.windowTitle(), d.name):
                self.add_profile(d.name.text().strip(), p)
        else:
            self.begin(p)

    def begin(self, p):
        self.draft, self.fresh = copy.deepcopy(p), None
        self.view.set_mode("edit")
        self.show_profile()

    def end_edit(self, discard=False):
        made, before = self.active(), self.fresh
        self.draft = self.fresh = None
        self.view.set_mode("view")
        if discard and before is not None:
            self.remove(made, before)
        self.show_profile()

    def save_edit(self):
        i = next(i for i, p in enumerate(self.store.mine) if p["id"] == self.draft["id"])
        before, self.store.mine[i] = self.store.mine[i], self.draft
        if not self.write_store():
            self.store.mine[i] = before
            return False
        self.tell(profile=self.draft)
        self.end_edit()
        return True

    def cancel_edit(self):
        if self.draft != self.active():
            if self.ask("Cancel editing", "Discard this new profile?" if self.fresh is not None
                        else "Discard your unsaved changes?",
                        ("Discard", "Keep editing"), "Keep editing") != "Discard":
                return
        self.end_edit(discard=True)

    def settle_edits(self):
        """False = the user wants to stay where they are."""
        if self.draft is None:
            return True
        if self.draft == self.active():
            self.end_edit()
            return True
        if not self.isVisible():
            self.bring_back()
        said = self.ask("Unsaved changes", f"Save your changes to \u201c{self.draft['name']}\u201d?",
                        ("Save", "Discard", "Keep editing"), "Save")
        if said == "Save":
            return self.save_edit()
        if said == "Discard":
            self.end_edit(discard=True)
            return True
        return False

    def edit_control(self, name):
        draft = self.draft
        if draft is None:
            return
        full, base = bp.resolve(self.draft), bp.BASE[self.draft["base"]]
        if name in bp.STICKS:
            click = STICKS[name][2]
            d = StickDialog(self, name, full["sticks"][name], base["sticks"][name], full["binds"][click])
            if not self.open_inside(d) or self.draft is not draft:
                return
            self.put("sticks", name, d.value(), base)
            if d.change_click:
                self.edit_control(click)
            return
        d = BindDialog(self, name, full["binds"][name], base["binds"][name])
        if d.exec() and self.draft is draft:
            self.put("binds", name, d.result_bind(), base)

    def put(self, group, name, value, base):
        normal = base[group][name]
        if value == normal or (group == "binds" and not value[1] and not normal[1]):
            self.draft[group].pop(name, None)
        else:
            self.draft[group][name] = value
        self.show_profile()

    # ---- bridge process ----
    def try_again(self):
        self.deaths.clear()
        self.start()

    def start(self):
        self.error, self.reason, self.buffer = "", "", ""
        self.again.hide()
        self.proc.start(sys.executable, ["-Esu", BRIDGE, "--child"])
        self.refresh()

    def tell(self, **order):
        if self.proc.state() == QProcess.ProcessState.Running:
            self.proc.write((json.dumps(order) + "\n").encode())

    def child_started(self):
        self.watching = None
        self.tell(profile=self.active())
        self.watch()

    def watch(self):
        """Live button states are only sent while the window can be seen."""
        want = self.isVisible() and not self.isMinimized()
        if want != self.watching:
            self.watching = want
            self.tell(watch=want)

    def child_said(self):
        self.buffer += bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        *lines, self.buffer = self.buffer.split("\n")
        news, state = False, None
        for text in filter(None, map(str.strip, lines)):
            if text.startswith("S "):
                state = text
                continue
            news = True
            if text in ("@next", "@prev"):
                self.step(1 if text == "@next" else -1)
            elif text.startswith("Waiting for the 3C+"):
                self.error = ""
            elif text.startswith("Connected:"):
                self.connected, self.lost, self.error = True, False, ""
                self.view.reset(True)
                try:
                    dev = evdev.InputDevice(text.split()[1].rstrip(","))
                    self.mac = dev.uniq.upper()
                    dev.close()
                except OSError:
                    self.mac = None
                self.battery = None
                self.batt_first.start()
            elif text.startswith("Controller disconnected"):
                self.connected, self.battery, self.lost, state = False, None, True, None
                self.batt_first.stop()
                self.view.reset(False)
            elif text != "Stopped.":
                self.error = self.reason = text
        if state and self.connected:
            self.show_state(state)
        if news:
            self.refresh()

    def show_state(self, text):
        try:
            _, bits, *axes = text.split()
            bits, axes = int(bits, 16), dict(zip(("LX", "LY", "RX", "RY", "LT", "RT"), map(int, axes)))
        except ValueError:
            return
        self.view.set_state({b for i, b in enumerate(bp.INPUTS) if bits >> i & 1}, axes)

    def child_ended(self, *_):
        self.connected, self.battery, self.watching = False, None, None
        self.batt_first.stop()
        self.view.reset(False)
        if self.quitting:
            return
        now = time.monotonic()
        self.deaths = [t for t in self.deaths if now - t < 60] + [now]
        if len(self.deaths) <= len(RESTARTS):
            self.error = "The bridge stopped. Restarting it..."
            self.restart.start(RESTARTS[len(self.deaths) - 1])
        else:
            self.error = self.reason or "The bridge keeps stopping."
            self.again.show()
            self.notify("3C+ Bridge stopped", "The controller will not work until you open the app "
                        "and press Try again.", urgent=True)
        self.refresh()

    # ---- status ----
    def ask_battery(self):
        if (self.connected and self.mac and not self.batt_first.isActive()
                and self.batt.state() == QProcess.ProcessState.NotRunning):
            self.batt.start("bluetoothctl", ["info", self.mac])

    def got_battery(self, *_):
        m = re.search(r"Battery Percentage:.*\((\d+)\)", bytes(self.batt.readAllStandardOutput()).decode(errors="replace"))
        settled = self.connected and not self.batt_first.isActive()
        self.battery = int(m[1]) if m and settled else None
        self.refresh()
        if self.battery is not None:
            self.warn_battery(self.battery)

    def warn_battery(self, level):
        """One notification per step down; they reset once it has been charged."""
        if level > max(WARN_AT) + 5:
            self.warned = 101
        step = min((w for w in WARN_AT if level <= w), default=None)
        if step is None or step >= self.warned:
            return
        self.warned = step
        self.notify("3C+ battery low", f"{level}% left. Plug in the USB-C cable soon.", step <= 10)

    def notify(self, title, text, urgent=False):
        kind = QSystemTrayIcon.MessageIcon
        self.tray.showMessage(title, text, kind.Critical if urgent else kind.Warning, 8000)

    def test_notification(self, *_):
        self.notify("3C+ battery low (test)", "This is only a test. 20% left would look like this.")

    def refresh(self):
        if self.error:
            text = self.error
        elif self.connected:
            text = "Connected" + (f"  \u00b7  battery {self.battery}%" if self.battery is not None else "")
        elif self.lost:
            text = "Connection lost. Waiting for the 3C+ to come back."
        else:
            text = "Waiting for the 3C+. Turn it on in Bluetooth mode."
        self.status.setText(text)
        self.status.setStyleSheet(f"color:{TEXT if self.connected and not self.error else AMBER}")
        if self.icon_live != self.connected:
            self.icon_live = self.connected
            self.tray.setIcon(self.icons[self.connected])
            self.setWindowIcon(self.icons[self.connected])
        self.tray.setToolTip(f"3C+ Bridge\n{text}\nProfile: {self.active()['name']}")

    # ---- window and tray ----
    def to_tray(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide()
        else:
            self.showMinimized()

    def bring_back(self):
        if QApplication.platformName() == "wayland" and self.isVisible() and not self.isActiveWindow():
            self.hide()              # a native window may not raise itself; a newly shown one comes up in front
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        top = self.menu_open() or self
        top.raise_()
        top.activateWindow()

    def tray_click(self, why):
        if why == QSystemTrayIcon.ActivationReason.Trigger:
            self.to_tray() if self.isVisible() and not self.menu_open() else self.bring_back()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.watch()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.watch()

    def changeEvent(self, ev):
        if (ev.type() == QEvent.Type.WindowStateChange and self.isMinimized()
                and QSystemTrayIcon.isSystemTrayAvailable()):
            QTimer.singleShot(0, self.hide)
        super().changeEvent(ev)

    def close_app(self):
        if self.quitting:
            return
        self.quitting = True
        self.restart.stop()
        self.tray.hide()
        self.proc.terminate()
        if not self.proc.waitForFinished(2000):
            self.proc.kill()
            self.proc.waitForFinished(1000)
        self.batt.kill()
        self.batt.waitForFinished(500)
        QApplication.quit()

    def ask_quit(self, *_):
        if self.menu_open():         # cancel it, then ask about unsaved edits as usual
            self.menu_open().reject()
            QTimer.singleShot(0, self.ask_quit)
        elif self.settle_edits():
            self.close_app()

    def closeEvent(self, ev):
        if (not self.quitting and self.settings["close_to_tray"]
                and QSystemTrayIcon.isSystemTrayAvailable()):
            ev.accept()              # only hides; unsaved edits are still there when it comes back
        elif self.panel and not self.quitting:
            ev.ignore()              # already asking
        elif self.quitting or self.settle_edits():
            ev.accept()
            self.close_app()
        else:
            ev.ignore()


def report(kind, value, trace):
    """A bug in one click must not take the controller down: write it to the log and carry on."""
    traceback.print_exception(kind, value, trace)


def main():
    sys.excepthook = report
    detected = "--detected" in sys.argv[1:]
    auto = detected or "--auto" in sys.argv[1:]
    if detected and not bs.load()["launch_on_connect"]:
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName("3C+ Bridge")
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(make_icon())
    # Only one copy runs. Opening it again by hand brings the first window back.
    name = f"{APP_ID}-{os.getuid()}"
    lock = QLockFile(os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", name + ".lock"))
    lock.setStaleLockTime(0)
    first = lock.tryLock(100)
    for _ in range(1 if first else 10):   # the other copy may still be starting
        probe = QLocalSocket()
        probe.connectToServer(name)
        if probe.waitForConnected(300):
            if not auto:
                probe.write(b"show")
                probe.waitForBytesWritten(300)
                probe.disconnectFromServer()
            return 0
        if first or auto:
            break
        QThread.msleep(200)
    if not first:
        return 0
    QLocalServer.removeServer(name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(name)
    win = Window()

    def knock():
        sock = server.nextPendingConnection()
        sock.readyRead.connect(lambda: b"show" in bytes(sock.readAll()) and win.bring_back())
        sock.disconnected.connect(sock.deleteLater)

    def appear(tries=20):
        """At login the tray can take a moment to exist; without one, show the window."""
        if not auto:
            win.show()
        elif not QSystemTrayIcon.isSystemTrayAvailable():
            QTimer.singleShot(500, lambda: appear(tries - 1)) if tries else win.show()

    server.newConnection.connect(knock)
    appear()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
