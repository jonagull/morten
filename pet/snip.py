"""Drag a rectangle on any screen to capture it (X11, no external tools)."""
from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QWidget


class Snipper(QWidget):
    done = pyqtSignal(object)   # QPixmap, or None if cancelled

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.BypassWindowManagerHint)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        vg = QRect()
        for s in QGuiApplication.screens():
            vg = vg.united(s.geometry())
        self.vg = vg
        # freeze the desktop: one shot per screen, pasted into one big image
        self.shot = QPixmap(vg.size())
        self.shot.fill(Qt.GlobalColor.black)
        p = QPainter(self.shot)
        for s in QGuiApplication.screens():
            g = s.geometry()
            p.drawPixmap(g.topLeft() - vg.topLeft(), s.grabWindow(0))
        p.end()
        self.a = self.b = None
        self.setGeometry(vg)

    def start(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.grabKeyboard()

    def sel(self):
        return QRect(self.a, self.b).normalized() if self.a and self.b else QRect()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.shot)
        p.fillRect(self.rect(), QColor(0, 0, 0, 110))
        r = self.sel()
        if not r.isEmpty():
            p.drawPixmap(r, self.shot, r)
            p.setPen(QPen(QColor("#4C9BFF"), 2))
            p.drawRect(r.adjusted(0, 0, -1, -1))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(r.left() + 4, r.top() - 6, f"{r.width()} × {r.height()}")
        else:
            p.setPen(QColor("#FFFFFF"))
            f = p.font(); f.setPixelSize(16); p.setFont(f)
            c = QCursor.pos() - self.vg.topLeft()
            p.drawText(c + QPoint(16, 28), "Drag to capture  ·  click = whole screen  ·  Esc cancels")

    def mousePressEvent(self, e):
        self.a = self.b = e.position().toPoint()
        self.update()

    def mouseMoveEvent(self, e):
        if self.a is not None and e.buttons():
            self.b = e.position().toPoint()
        self.update()

    def mouseReleaseEvent(self, e):
        r = self.sel()
        if r.width() < 6 or r.height() < 6:      # a click: the screen under the cursor
            s = QGuiApplication.screenAt(e.globalPosition().toPoint()) or QGuiApplication.primaryScreen()
            r = QRect(s.geometry().topLeft() - self.vg.topLeft(), s.geometry().size())
        self.finish(self.shot.copy(r))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.finish(None)

    def finish(self, pm):
        self.releaseKeyboard()
        self.hide()
        self.done.emit(pm)
        self.deleteLater()
