#!/usr/bin/env python3
"""Morten the desk dog: a tiny always-on-top pixel Jack Russell.

Types along when you type (timing only, never which keys), and reacts to
Claude Code events (wired up in Phase 4). Right-click him for the menu.
"""
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtNetwork import QLocalServer
from PyQt6.QtGui import QAction, QActionGroup, QColor, QCursor, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QWidget

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plat  # noqa: E402
from inbox import InboxPanel  # noqa: E402
from toast import Toast  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SPRITES = ROOT / "assets" / "sprites"
SOUNDS = ROOT / "assets" / "sounds"
CONFIG = Path.home() / ".config" / "desktop-pet" / "config.json"
FRAME_W, FRAME_H = 40, 42
SOCKET = plat.PIPE if plat.IS_WIN else os.path.join(plat.runtime_dir(), "desktop-pet.sock")
SESSION_STALE_S = 15 * 60  # forget a 'working' session that went silent

TICK_MS = 120            # ~8 fps
TYPING_HOLD_MS = 600     # stay in typing this long after the last key
HOT_WINDOW_S = 3.0       # overheat if >= HOT_KEYS presses within this window
HOT_KEYS = 24
SLEEP_AFTER_S = 5 * 60
CELEBRATE_S = 2.4


def load_config():
    try:
        return json.loads(CONFIG.read_text())
    except Exception:
        return {}


def save_config(cfg):
    try:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, indent=2))
    except Exception:
        pass


class KeyTicks(QObject):
    """Bridges pynput's thread to Qt. Emits only 'a key was pressed'.
    On macOS it also matches Morten's own global shortcuts (keys.json); the key is
    compared and dropped, never stored or logged."""
    tick = pyqtSignal()
    hotkey = pyqtSignal(str)
    scrolled = pyqtSignal(int)   # +1 up / -1 down; only the direction is used
    MODS = {"ctrl": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt": "alt", "alt_l": "alt", "alt_r": "alt",
            "alt_gr": "alt", "shift": "shift", "shift_l": "shift", "shift_r": "shift",
            "cmd": "cmd", "cmd_l": "cmd", "cmd_r": "cmd"}

    def start(self):
        try:
            from pynput import keyboard
        except Exception as e:  # no pynput: pet still works, just no typing
            print("typing reaction off:", e, file=sys.stderr)
            return
        # The callback ignores the key argument on purpose: nothing about
        # which key was pressed is read, stored or logged.
        if not plat.OWN_HOTKEYS:
            self.listener = keyboard.Listener(on_press=lambda _key: self.tick.emit())
        else:
            self.held = set()
            self.listener = keyboard.Listener(on_press=self._mac_press, on_release=self._mac_release)
        self.listener.daemon = True
        self.listener.start()
        try:
            from pynput import mouse
            self.mouse = mouse.Listener(on_scroll=lambda _x, _y, _dx, dy: dy and self.scrolled.emit(1 if dy > 0 else -1))
            self.mouse.daemon = True
            self.mouse.start()
        except Exception as e:
            print("scroll reaction off:", e, file=sys.stderr)

    def _mac_press(self, key):
        self.tick.emit()
        name = getattr(key, "name", None)
        if name in self.MODS:
            self.held.add(self.MODS[name])
            return
        if not self.held:
            return
        import keys
        vk = getattr(key, "vk", None)
        for accel, event in keys.bindings().items():
            mods, k = keys.parse(accel)
            want = (ord(k.upper()) if len(k) == 1 and k.isalnum() else None) if plat.IS_WIN else keys.MAC_VK.get(k)
            if mods == self.held and (want == vk or name == k):
                self.hotkey.emit(event)

    def _mac_release(self, key):
        name = getattr(key, "name", None)
        if name in self.MODS:
            self.held.discard(self.MODS[name])


class Morten(QWidget):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.scale = int(self.cfg.get("scale", 3))
        self.muted = bool(self.cfg.get("muted", False))

        self.setWindowFlags(Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Morten")

        self.sheets = {}
        for p in SPRITES.glob("*.png"):
            pm = QPixmap(str(p))
            n = max(1, pm.width() // FRAME_W)
            self.sheets[p.stem] = [pm.copy(i * FRAME_W, 0, FRAME_W, FRAME_H) for i in range(n)]

        try:
            self.meta = json.loads((SPRITES / "meta.json").read_text())
        except Exception:
            self.meta = {"eyes": [], "pupil": 2}
        # state
        self.base = "idle"           # idle | working | alert
        self.celebrate_until = 0.0
        self.typing_until = 0.0
        self.paw = 0
        self.presses = []
        self.last_activity = time.monotonic()
        self.t = 0
        self.drag_offset = None
        self.hot_until = 0.0
        self.pet_until = self.fail_until = self.scroll_until = 0.0
        self.rub, self.last_mouse = [], None
        self.dragging = False
        self.scroll_dir, self.scroll_energy, self.scroll_phase = 1, 0.0, 0
        self.setMouseTracking(True)     # hover moves, for petting

        self.apply_size()
        self.place()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.on_tick)
        self.timer.start(TICK_MS)

        self.pupils = []
        self.looker = QTimer(self)
        self.looker.timeout.connect(self.on_look)
        self.looker.start(33)

        self.raiser = QTimer(self)  # re-assert "on top" in case something covered us
        self.raiser.timeout.connect(self.raise_)
        self.raiser.start(2000)

        self.sessions = {}  # session_id -> (state, last_seen)
        self.server = QLocalServer(self)
        QLocalServer.removeServer(SOCKET)
        if self.server.listen(SOCKET):
            self.server.newConnection.connect(self.on_conn)
        else:
            print("socket failed:", self.server.errorString(), file=sys.stderr)

        self.inbox = InboxPanel()
        self.inbox.replied.connect(lambda _sid: self.update())
        self.inbox.pet = self
        self.toast = Toast()
        self.inbox.added.connect(lambda item: (not self.inbox.isVisible()) and self.toast.pop(item, self))
        self.inbox.summary_ready.connect(self.toast.update_text)
        self.toast.clicked.connect(self.open_item)
        self.press_pos = None

        self.keys = KeyTicks()
        self.keys.tick.connect(self.on_key)
        self.keys.hotkey.connect(lambda ev: self.on_claude(ev, ""))
        self.keys.scrolled.connect(self.on_scroll)
        self.keys.start()

    # ----- geometry -----
    def apply_size(self):
        self.setFixedSize(FRAME_W * self.scale, FRAME_H * self.scale)

    def place(self):
        if "x" in self.cfg and "y" in self.cfg:
            self.move(self.cfg["x"], self.cfg["y"])
            return
        geo = QApplication.primaryScreen().availableGeometry()
        self.move(geo.right() - self.width() - 24, geo.bottom() - self.height() - 24)

    # ----- state -----
    def mode(self):
        now = time.monotonic()
        if self.dragging:
            return "drag"
        if now < self.celebrate_until:
            return "done"
        if now < self.fail_until:
            return "failed"
        if self.base == "alert":
            return "alert"
        if now < self.pet_until:
            return "pet"
        if now < self.scroll_until:
            if self.scroll_energy > 7:
                return "scroll_fast"
            return "scroll_up" if self.scroll_dir > 0 else "scroll_down"
        if now < self.typing_until:
            # overheat with hysteresis: once hot, stay hot at least 2 s, so it doesn't flicker
            recent = [p for p in self.presses if now - p < HOT_WINDOW_S]
            if len(recent) >= HOT_KEYS:
                self.hot_until = now + 2.0
            return "hot" if now < self.hot_until else "typing"
        if self.base == "working":
            return "working"
        if now - self.last_activity > SLEEP_AFTER_S:
            return "sleep"
        return "idle"

    def on_scroll(self, d):
        now = time.monotonic()
        if self.scroll_dir != d:
            self.scroll_energy = 0.0
        self.scroll_dir = d
        self.scroll_energy = min(14.0, self.scroll_energy + 1.0)
        self.scroll_phase += 1
        self.scroll_until = now + 0.9
        self.last_activity = now
        self.wake()
        self.update()

    def on_key(self):
        now = time.monotonic()
        self.paw = 1 - self.paw
        self.typing_until = now + TYPING_HOLD_MS / 1000
        self.last_activity = now
        self.presses = [p for p in self.presses if now - p < HOT_WINDOW_S] + [now]
        self.wake()
        self.update()

    def set_event(self, event):
        """Claude Code events: working | done | needs_input | idle."""
        self.last_activity = time.monotonic()
        if event == "working":
            self.base = "working"
        elif event == "done":
            self.base = "idle"
            self.celebrate_until = time.monotonic() + CELEBRATE_S
            self.play("done")
        elif event == "needs_input":
            self.base = "alert"
            self.play("alert")
        else:
            self.base = "idle"
        self.wake()
        self.update()

    # ----- Claude Code socket -----
    def on_conn(self):
        while self.server.hasPendingConnections():
            c = self.server.nextPendingConnection()
            c.readyRead.connect(lambda c=c: self.on_data(c))
            c.disconnected.connect(c.deleteLater)

    def on_data(self, c):
        while c.canReadLine():
            try:
                msg = json.loads(bytes(c.readLine()).decode())
            except Exception:
                continue
            self.on_claude(msg.get("event", ""), msg.get("session_id", "") or "default",
                           msg.get("notification_type", ""), msg)

    def open_item(self, item):
        self.inbox.open_near(self)
        self.inbox.open_detail(item, item["kind"])

    def toggle_panel(self):
        """Global shortcut: open it; if it's open but behind/unfocused, bring it to you; if focused, close it."""
        if self.inbox.isVisible() and self.inbox.isActiveWindow():
            self.inbox.hide()
        elif self.inbox.isVisible():
            plat.mac_activate()
            self.inbox.raise_()
            self.inbox.activateWindow()
            self.inbox.force_focus()
        else:
            self.toast.hide()
            self.inbox.open_near(self)

    def on_claude(self, event, sid, ntype="", msg=None):
        now = time.monotonic()
        msg = msg or {}
        if event == "open_panel":       # global shortcut
            self.toggle_panel()
            return
        if event == "record":           # global shortcut: voice reply
            self.toast.hide()
            self.inbox.global_record(self)
            return
        self.inbox.learn(msg)
        if event in ("done", "needs_input") and ntype != "idle_prompt":
            try:
                self.inbox.add("done" if event == "done" else "alert", msg)
            except Exception as e:
                print("inbox:", e, file=sys.stderr)
        elif event in ("working", "session_end"):
            self.inbox.forget(sid)
        if event == "failed":          # a tool call or the whole turn hit an error
            self.fail_until = now + 2.5
            if ntype == "stop":
                self.sessions.pop(sid, None)
        elif event == "working":
            self.sessions[sid] = ("working", now)
        elif event == "needs_input":
            if ntype == "idle_prompt":
                return
            self.sessions[sid] = ("alert", now)
            self.play("alert")
        elif event == "done":
            self.sessions.pop(sid, None)
            self.celebrate_until = now + CELEBRATE_S
            self.play("done")
        elif event == "session_end":
            self.sessions.pop(sid, None)
        self.refresh_base()
        self.last_activity = now
        self.wake()
        self.update()

    def refresh_base(self):
        now = time.monotonic()
        self.sessions = {k: v for k, v in self.sessions.items() if now - v[1] < SESSION_STALE_S}
        states = {v[0] for v in self.sessions.values()}
        self.base = "alert" if "alert" in states else "working" if "working" in states else "idle"

    def wake(self):
        if self.timer.interval() != TICK_MS:
            self.timer.setInterval(TICK_MS)

    def on_tick(self):
        self.t += 1
        self.scroll_energy *= 0.8
        # sleeping: slow the timer right down to save CPU
        self.timer.setInterval(500 if self.mode() == "sleep" else TICK_MS)
        self.update()

    def play(self, name):
        if self.muted:
            return
        f = SOUNDS / f"{name}.wav"
        if f.exists():
            try:
                plat.play(f)
            except Exception:
                pass

    # ----- drawing -----
    def current_frame(self):
        m = self.mode()
        frames = self.sheets.get(m) or self.sheets.get("idle")
        if m in ("typing", "hot"):
            return frames[self.paw % len(frames)]
        if m == "idle":
            return frames[1] if self.blinking(m) and len(frames) > 1 else frames[0]
        if m == "sleep":
            return frames[(self.t // 2) % len(frames)]
        if m.startswith("scroll"):
            return frames[self.scroll_phase % len(frames)]
        return frames[self.t % len(frames)]

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawPixmap(self.rect(), self.current_frame())
        self.draw_pupils(p)
        self.draw_badge(p)

    def draw_badge(self, p):
        n = self.inbox.count()
        if not n:
            return
        sc = self.scale
        d = 7 * sc
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor("#FF4843" if self.inbox.has_alert() else "#4C9BFF"))
        p.setPen(QColor("#F4F1EC"))
        p.drawEllipse(1, 1, d, d)
        f = p.font()
        f.setBold(True)
        f.setPixelSize(int(d * 0.6))
        p.setFont(f)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(1, 1, d, d, Qt.AlignmentFlag.AlignCenter, str(min(n, 9)))

    PUPIL_MODES = ("idle", "typing", "working", "alert", "scroll_up", "scroll_down")

    def pupil_targets(self, m):
        """Per eye: pupil offset inside the eye white, in sprite px (0..eye-pupil), as floats."""
        sc = self.scale
        eye, pupil = self.meta.get("eye", 4), self.meta.get("pupil", 2)
        span = eye - pupil
        mid = span / 2
        cur = QCursor.pos()
        out = []
        for ex, ey in self.meta.get("eyes", []):
            c = self.mapToGlobal(QPoint(int((ex + eye / 2) * sc), int((ey + eye / 2) * sc)))
            vx, vy = cur.x() - c.x(), cur.y() - c.y()
            dist = math.hypot(vx, vy) or 1.0
            reach = min(1.0, dist / (14.0 * sc))   # reaches the rim quickly, so it really looks at you
            tx, ty = mid + vx / dist * reach * mid * 1.15, mid + vy / dist * reach * mid * 1.15
            if m in ("working", "scroll_up"):
                ty = 0.0                           # thinking / scrolling up: eyes up
            elif m == "scroll_down":
                ty = float(span)
            out.append((min(span, max(0.0, tx)), min(span, max(0.0, ty))))
        return out

    def on_look(self):
        """~30 fps: ease the pupils toward the cursor; repaint only when they move."""
        m = self.mode()
        if m not in self.PUPIL_MODES:
            return
        targets = self.pupil_targets(m)
        if len(self.pupils) != len(targets):
            self.pupils = [list(t) for t in targets]
        moved = False
        for cur, tgt in zip(self.pupils, targets):
            for i in (0, 1):
                d = tgt[i] - cur[i]
                if abs(d) > 0.01:
                    cur[i] += d * 0.35
                    moved = True
        if moved:
            self.update()

    def draw_pupils(self, p):
        m = self.mode()
        if m not in self.PUPIL_MODES or self.blinking(m):
            return
        sc, size = self.scale, self.meta.get("pupil", 2)
        if not self.pupils:
            self.pupils = [list(t) for t in self.pupil_targets(m)]
        for (ex, ey), (dx, dy) in zip(self.meta.get("eyes", []), self.pupils):
            p.fillRect(round((ex + dx) * sc), round((ey + dy) * sc), size * sc, size * sc, QColor("#1E1412"))

    def blinking(self, m):
        return m == "idle" and self.t % 36 in (0, 1)

    # ----- mouse -----
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.press_pos = e.globalPosition().toPoint()

    def mouseMoveEvent(self, e):
        pos = e.globalPosition().toPoint()
        if self.drag_offset is not None:
            if not self.dragging and self.press_pos and (pos - self.press_pos).manhattanLength() >= 4:
                self.dragging = True
                self.wake()
            self.move(pos - self.drag_offset)
            return
        # petting: rub the cursor back and forth over him
        now = time.monotonic()
        if self.last_mouse is not None:
            self.rub = [(t, d) for t, d in self.rub if now - t < 1.2] + [(now, (pos - self.last_mouse).manhattanLength())]
            if sum(d for _t, d in self.rub) > 60 * self.scale and len(self.rub) > 8:
                if now >= self.pet_until:
                    self.wake()
                self.pet_until = now + 1.6
                self.last_activity = now
        self.last_mouse = pos

    def leaveEvent(self, _e):
        self.last_mouse, self.rub = None, []

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.drag_offset is not None:
            self.drag_offset = None
            self.dragging = False
            self.rub = []
            self.update()
            moved = (e.globalPosition().toPoint() - self.press_pos).manhattanLength() if self.press_pos else 99
            if moved < 4:  # a click, not a drag: open / close the inbox
                if self.inbox.isVisible():
                    self.inbox.hide()
                else:
                    self.inbox.open_near(self)
            else:
                self.cfg.update(x=self.x(), y=self.y())
                save_config(self.cfg)

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        mute = QAction("Mute", menu, checkable=True)
        mute.setChecked(self.muted)
        mute.toggled.connect(self.set_muted)
        menu.addAction(mute)

        size = menu.addMenu("Size")
        grp = QActionGroup(size)
        for s in (2, 3, 4, 5):
            a = QAction(f"{s}x", size, checkable=True)
            a.setChecked(s == self.scale)
            a.triggered.connect(lambda _c, s=s: self.set_scale(s))
            grp.addAction(a)
            size.addAction(a)

        demo = menu.addMenu("Try a state")
        for label, ev in (("Claude working", "working"), ("Done (hop + chime)", "done"),
                          ("Needs input", "needs_input"), ("Back to idle", "idle")):
            a = QAction(label, demo)
            a.triggered.connect(lambda _c, ev=ev: self.set_event(ev))
            demo.addAction(a)

        menu.addAction("Your agents", lambda: self.inbox.open_near(self))
        menu.addAction("Settings…", lambda: self.inbox.open_settings(self))
        menu.addSeparator()
        menu.addAction("Quit", QApplication.quit)
        menu.exec(e.globalPos())

    def set_muted(self, on):
        self.muted = on
        self.cfg["muted"] = on
        save_config(self.cfg)

    def set_scale(self, s):
        bottom_right = self.frameGeometry().bottomRight()
        self.scale = s
        self.apply_size()
        self.move(bottom_right - QPoint(self.width() - 1, self.height() - 1))
        self.cfg.update(scale=s, x=self.x(), y=self.y())
        save_config(self.cfg)


def _log_error(kind, value, tb):
    """A bug in one feature is logged, never fatal: PyQt would otherwise abort the whole pet."""
    import traceback
    traceback.print_exception(kind, value, tb)
    sys.stderr.flush()


def main():
    plat.redirect_output()
    plat.hide_child_consoles()
    sys.excepthook = _log_error
    try:
        import keys
        keys.ensure_defaults()          # Ctrl+Alt+M / Ctrl+Alt+R unless you changed them
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("Morten")
    app.setQuitOnLastWindowClosed(True)
    plat.mac_accessory_app()
    pet = Morten()
    pet.show()
    for w in (pet, pet.inbox, pet.toast):
        w.winId()                       # make the native window now so it can be tweaked
        plat.mac_float(w)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
