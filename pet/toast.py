"""A small toast that pops up beside Morten when an agent finishes or needs you."""
import time

from PyQt6.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget

BG, LINE, TEXT, MUTED, DONE, ALERT = "#18181B", "#2F2F35", "#F2EFEA", "#9C978F", "#4CC38A", "#FF5A55"
FONT = "'Fira Sans', 'Ubuntu', 'Noto Sans', sans-serif"


class Toast(QWidget):
    clicked = pyqtSignal(object)   # the inbox item
    SHOW_S = 7.0

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.item = None
        self.frame = QFrame(self)
        self.frame.setStyleSheet(f"QFrame {{ background: {BG}; border: 1px solid {LINE}; border-radius: 12px; }}"
                                 f" QLabel {{ border: none; background: transparent; font-family: {FONT}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.frame)
        h = QHBoxLayout(self.frame)
        h.setContentsMargins(12, 10, 14, 10)
        h.setSpacing(10)
        self.dot = QLabel("●")
        h.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(2)
        self.title = QLabel("")
        self.title.setStyleSheet(f"color: {TEXT}; font-size: 13px; font-weight: 600;")
        self.line = QLabel("")
        self.line.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        self.line.setWordWrap(True)
        v.addWidget(self.title)
        v.addWidget(self.line)
        h.addLayout(v, 1)
        self.setFixedWidth(300)
        self.fx = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.fx)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.t0 = 0.0

    def pop(self, item, pet):
        self.item = item
        alert = item["kind"] == "alert"
        self.dot.setStyleSheet(f"color: {ALERT if alert else DONE}; font-size: 11px;")
        self.title.setText(f"{item['where']} {'needs you' if alert else 'finished'}")
        first = next((l.strip(" #*->") for l in item["text"].splitlines() if l.strip()), "")
        self.line.setText(first if len(first) < 90 else first[:88] + "…")
        self.adjustSize()
        g, scr = pet.frameGeometry(), pet.screen().availableGeometry()
        x = min(g.right() - self.width(), scr.right() - self.width() - 8)
        y = g.top() - self.height() - 6
        if y < scr.top():
            y = g.bottom() + 6
        self.move(max(scr.left() + 8, x), y)
        self.t0 = time.monotonic()
        self.fx.setOpacity(0.0)
        self.show()
        self.raise_()
        self.timer.start(30)

    def update_text(self, item, summary):
        if self.isVisible() and item is self.item and summary:
            self.line.setText(summary.splitlines()[0][:110])
            self.adjustSize()

    def tick(self):
        k = time.monotonic() - self.t0
        if k < 0.25:                       # fade + slide in
            self.fx.setOpacity(k / 0.25)
        elif k < self.SHOW_S:
            self.fx.setOpacity(1.0)
        elif k < self.SHOW_S + 0.5:        # fade out
            self.fx.setOpacity(1 - (k - self.SHOW_S) / 0.5)
        else:
            self.timer.stop()
            self.hide()

    def enterEvent(self, e):               # hovering keeps it up
        self.t0 = time.monotonic() - 0.3
        super().enterEvent(e)

    def mousePressEvent(self, e):
        self.hide()
        self.timer.stop()
        if self.item:
            self.clicked.emit(self.item)
