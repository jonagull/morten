"""Vim keys for a QTextEdit: Esc = NORMAL mode, i/a/o... = INSERT. Small and practical subset:
motions h j k l w b e 0 ^ $ gg G (with counts), edits x X dd D dw cw cc C yy p P u Ctrl+R, J,
V (visual line) and v (visual): move to grow the selection, then y d x c p, > < to indent."""
from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QTextCursor

M = QTextCursor.MoveOperation
K = QTextCursor.MoveMode.KeepAnchor


class Vim(QObject):
    mode_changed = pyqtSignal(str)     # "INSERT" / "NORMAL"
    leave = pyqtSignal()               # Esc in NORMAL: hand focus back
    submit = pyqtSignal()              # Enter in NORMAL: send

    def __init__(self, edit):
        super().__init__(edit)
        self.edit = edit
        self.enabled = True
        self.mode = "INSERT"
        self.pending = ""              # operator / prefix: d c y g
        self.vanchor = self.vhead = 0  # visual mode: where it started, where the cursor is
        self.count = ""
        edit.installEventFilter(self)

    def set_mode(self, m):
        self.mode = m
        self.pending = self.count = ""
        fm = self.edit.fontMetrics()
        self.edit.setCursorWidth(max(2, fm.horizontalAdvance("m")) if m == "NORMAL" else 2)
        self.mode_changed.emit(m if self.enabled else "")

    def eventFilter(self, obj, e):
        if not self.enabled or obj is not self.edit:
            return False
        if e.type() == QEvent.Type.ShortcutOverride and e.key() == Qt.Key.Key_Escape:
            e.accept()                 # keep the panel's Esc shortcut from firing
            return True
        if e.type() == QEvent.Type.FocusIn and self.mode != "INSERT":
            self.set_mode("INSERT")
        if e.type() != QEvent.Type.KeyPress:
            return False
        if e.key() == Qt.Key.Key_Escape:
            if self.mode == "INSERT":
                self.set_mode("NORMAL")
                c = self.edit.textCursor()
                if not c.atBlockStart():
                    c.movePosition(M.Left)
                    self.edit.setTextCursor(c)
            elif self.mode.startswith("VISUAL"):
                c = self.cur()
                c.setPosition(self.vhead)
                self.edit.setTextCursor(c)
                self.set_mode("NORMAL")
            else:
                self.pending = self.count = ""
                self.leave.emit()
            return True
        if self.mode == "INSERT":
            return False
        if self.mode.startswith("VISUAL"):
            return self.visual(e)
        return self.normal(e)

    # ---------- visual ----------
    def start_visual(self, line):
        c = self.cur()
        self.vanchor = self.vhead = c.position()
        self.set_mode("VISUAL LINE" if line else "VISUAL")
        self.paint_visual()

    def visual_range(self):
        doc = self.edit.document()
        a, h = self.vanchor, self.vhead
        if self.mode == "VISUAL LINE":
            b1, b2 = doc.findBlock(min(a, h)), doc.findBlock(max(a, h))
            return b1.position(), b2.position() + b2.length() - 1
        return min(a, h), min(max(a, h) + 1, doc.characterCount() - 1)

    def paint_visual(self):
        start, end = self.visual_range()
        c = self.cur()
        if self.vhead >= self.vanchor:
            c.setPosition(start)
            c.setPosition(end, K)
        else:
            c.setPosition(end)
            c.setPosition(start, K)
        self.edit.setTextCursor(c)

    def visual(self, e):
        t = e.text()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return False
        arrows = {Qt.Key.Key_Left: "h", Qt.Key.Key_Right: "l", Qt.Key.Key_Up: "k", Qt.Key.Key_Down: "j"}
        if e.key() in arrows:
            t = arrows[e.key()]
        if not t:
            return True
        if t.isdigit() and (t != "0" or self.count):
            self.count += t
            return True
        n = int(self.count or 1)
        self.count = ""
        line = self.mode == "VISUAL LINE"
        if self.pending == "g":
            self.pending = ""
            if t == "g":
                self.vhead = 0
                self.paint_visual()
            return True
        if t == "g":
            self.pending = "g"
            return True
        if (t == "V" and line) or (t == "v" and not line):
            return self.exit_visual()
        if t in ("V", "v"):
            self.mode = "VISUAL LINE" if t == "V" else "VISUAL"
            self.mode_changed.emit(self.mode)
            self.paint_visual()
            return True
        c = self.cur()
        c.clearSelection()
        c.setPosition(self.vhead)
        if self.motion(t, n, False, c) or t == "e":
            self.vhead = c.position()
            self.paint_visual()
            return True
        start, end = self.visual_range()
        c = self.cur()
        c.setPosition(start)
        c.setPosition(end, K)
        text = c.selectedText().replace("\u2029", "\n")
        if t == "y":
            QGuiApplication.clipboard().setText(text + ("\n" if line else ""))
            return self.exit_visual(start)
        if t in ("d", "x", "c", "s"):
            QGuiApplication.clipboard().setText(text + ("\n" if line else ""))
            if line and t in ("d", "x"):
                doc = self.edit.document()
                if end < doc.characterCount() - 1:
                    c.setPosition(end + 1, K)          # take the newline after the last line too
                elif start > 0:
                    c.setPosition(start - 1)           # last lines: take the newline before instead
                    c.setPosition(end, K)
            c.removeSelectedText()
            self.edit.setTextCursor(c)
            if t in ("c", "s"):
                self.set_mode("INSERT")
            else:
                self.set_mode("NORMAL")
            return True
        if t == "p":
            clip = QGuiApplication.clipboard().text()
            c.insertText(clip[:-1] if line and clip.endswith("\n") else clip)
            self.edit.setTextCursor(c)
            self.set_mode("NORMAL")
            return True
        if t in (">", "<"):
            doc = self.edit.document()
            b, last = doc.findBlock(start), doc.findBlock(end)
            c = self.cur()
            c.beginEditBlock()
            while b.isValid():
                c.setPosition(b.position())
                if t == ">":
                    c.insertText("  ")
                else:
                    lead = len(b.text()) - len(b.text().lstrip(" "))
                    c.setPosition(b.position() + min(2, lead), K)
                    c.removeSelectedText()
                if b == last:
                    break
                b = b.next()
            c.endEditBlock()
            return self.exit_visual(start)
        return True

    def exit_visual(self, pos=None):
        c = self.cur()
        c.clearSelection()
        c.setPosition(self.vhead if pos is None else pos)
        self.edit.setTextCursor(c)
        self.set_mode("NORMAL")
        return True

    def cur(self):
        return self.edit.textCursor()

    def move(self, op, n=1, keep=False, c=None):
        c = c or self.cur()
        c.movePosition(op, K if keep else QTextCursor.MoveMode.MoveAnchor, n)
        return c

    def motion(self, t, n, keep, c):
        """Apply a motion to cursor c. Returns False if t isn't a motion."""
        mm = K if keep else QTextCursor.MoveMode.MoveAnchor
        if t in ("h",):
            c.movePosition(M.Left, mm, n)
        elif t in ("l", " "):
            c.movePosition(M.Right, mm, n)
        elif t == "j":
            c.movePosition(M.Down, mm, n)
        elif t == "k":
            c.movePosition(M.Up, mm, n)
        elif t == "w":
            c.movePosition(M.NextWord, mm, n)
        elif t == "b":
            c.movePosition(M.PreviousWord, mm, n)
        elif t == "e":
            for _ in range(n):
                p = c.position()
                c.movePosition(M.EndOfWord, mm)
                if c.position() <= p + 1:
                    c.movePosition(M.NextWord, mm)
                    c.movePosition(M.EndOfWord, mm)
            if not keep:
                c.movePosition(M.Left)
        elif t == "0":
            c.movePosition(M.StartOfBlock, mm)
        elif t == "^":
            c.movePosition(M.StartOfBlock, mm)
            txt = c.block().text()
            c.movePosition(M.Right, mm, len(txt) - len(txt.lstrip()))
        elif t == "$":
            c.movePosition(M.EndOfBlock, mm)
            if not keep and c.positionInBlock() > 0:
                c.movePosition(M.Left)
        elif t == "G":
            c.movePosition(M.End, mm)
        else:
            return False
        return True

    def normal(self, e):
        t = e.text()
        mods = e.modifiers()
        ed = self.edit
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.submit.emit()
            return True
        if mods & Qt.KeyboardModifier.ControlModifier:
            if e.key() == Qt.Key.Key_R:
                ed.redo()
                return True
            return False                       # let Ctrl+Enter etc. through
        arrows = {Qt.Key.Key_Left: "h", Qt.Key.Key_Right: "l", Qt.Key.Key_Up: "k", Qt.Key.Key_Down: "j"}
        if e.key() in arrows:
            t = arrows[e.key()]
        if not t:
            return True
        if t.isdigit() and (t != "0" or self.count):
            self.count += t
            return True
        n = int(self.count or 1)
        op = self.pending
        self.count = ""

        if op == "g":
            self.pending = ""
            if t == "g":
                ed.setTextCursor(self.move(M.Start))
            return True
        if op in ("d", "c", "y"):
            self.pending = ""
            c = self.cur()
            if t == op:                                   # dd / cc / yy: whole lines
                c.movePosition(M.StartOfBlock)
                c.movePosition(M.EndOfBlock, K)
                for _ in range(n - 1):
                    c.movePosition(M.NextBlock, K)
                    c.movePosition(M.EndOfBlock, K)
                text = c.selectedText().replace("\u2029", "\n")
                if op == "y":
                    QGuiApplication.clipboard().setText(text + "\n")
                    return True
                QGuiApplication.clipboard().setText(text + "\n")
                if op == "d":
                    if not c.movePosition(M.NextBlock, K):     # last line: eat the newline before it
                        c2 = self.cur()
                        c2.setPosition(c.anchor())
                        if c2.movePosition(M.PreviousBlock):
                            c2.movePosition(M.EndOfBlock)
                            c.setPosition(c2.position())
                            c.setPosition(c.position(), QTextCursor.MoveMode.MoveAnchor)
                            c.setPosition(c2.position())
                            c.movePosition(M.NextBlock, K)
                            c.movePosition(M.EndOfBlock, K)
                c.removeSelectedText()
                ed.setTextCursor(c)
                if op == "c":
                    self.set_mode("INSERT")
                return True
            if op == "c" and t == "w":
                t = "e"                                   # cw acts like ce
            if not self.motion(t, n, True, c):
                return True
            if t == "e":
                c.movePosition(M.Right, K) if False else None
            text = c.selectedText().replace("\u2029", "\n")
            QGuiApplication.clipboard().setText(text)
            if op != "y":
                c.removeSelectedText()
            ed.setTextCursor(c)
            if op == "c":
                self.set_mode("INSERT")
            return True

        if t in ("V", "v"):
            self.start_visual(t == "V")
            return True
        if t in ("d", "c", "y", "g"):
            self.pending = t
            self.count = str(n) if n > 1 else ""
            return True
        c = self.cur()
        if self.motion(t, n, False, c):
            ed.setTextCursor(c)
            return True
        if t == "i":
            self.set_mode("INSERT")
        elif t == "a":
            if not c.atBlockEnd():
                c.movePosition(M.Right)
            ed.setTextCursor(c)
            self.set_mode("INSERT")
        elif t == "I":
            self.motion("^", 1, False, c)
            ed.setTextCursor(c)
            self.set_mode("INSERT")
        elif t == "A":
            c.movePosition(M.EndOfBlock)
            ed.setTextCursor(c)
            self.set_mode("INSERT")
        elif t in ("o", "O"):
            if t == "o":
                c.movePosition(M.EndOfBlock)
                c.insertText("\n")
            else:
                c.movePosition(M.StartOfBlock)
                c.insertText("\n")
                c.movePosition(M.Up)
            ed.setTextCursor(c)
            self.set_mode("INSERT")
        elif t == "x":
            c.movePosition(M.Right, K, n)
            QGuiApplication.clipboard().setText(c.selectedText())
            c.removeSelectedText()
            ed.setTextCursor(c)
        elif t == "X":
            c.movePosition(M.Left, K, n)
            c.removeSelectedText()
            ed.setTextCursor(c)
        elif t in ("D", "C"):
            c.movePosition(M.EndOfBlock, K)
            QGuiApplication.clipboard().setText(c.selectedText())
            c.removeSelectedText()
            ed.setTextCursor(c)
            if t == "C":
                self.set_mode("INSERT")
        elif t == "s":
            c.movePosition(M.Right, K, n)
            c.removeSelectedText()
            ed.setTextCursor(c)
            self.set_mode("INSERT")
        elif t in ("p", "P"):
            clip = QGuiApplication.clipboard().text()
            if clip.endswith("\n"):                      # a whole line: put it below / above
                if t == "p":
                    c.movePosition(M.EndOfBlock)
                    c.insertText("\n" + clip[:-1])
                else:
                    c.movePosition(M.StartOfBlock)
                    c.insertText(clip)
            else:
                if t == "p" and not c.atBlockEnd():
                    c.movePosition(M.Right)
                c.insertText(clip)
            ed.setTextCursor(c)
        elif t == "J":
            c.movePosition(M.EndOfBlock)
            if c.movePosition(M.NextBlock, K):
                c.insertText(" ")
            ed.setTextCursor(c)
        elif t == "u":
            ed.undo()
        return True
