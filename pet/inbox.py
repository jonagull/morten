"""Morten's inbox: when a Claude session finishes or needs you, show its last
message and let you answer it (typed or spoken) without leaving what you do.

Replies go to the session's Herdr terminal with `hc send`.
"""
import html
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import plat

from PyQt6.QtCore import QObject, QPoint, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (QApplication, QScrollArea, QStackedWidget, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QTextEdit,
                             QPushButton, QSizePolicy, QTextBrowser, QVBoxLayout, QWidget)

HC = shutil.which("hc") or str(Path.home() / ".local/bin/herdr-core")
SEEN_FILE = Path.home() / ".config" / "desktop-pet" / "seen.json"
PANEL_CFG = Path.home() / ".config" / "desktop-pet" / "panel.json"
WHISPER_MODEL = os.environ.get("MORTEN_WHISPER_MODEL", "base.en")


# ---------- reading the session ----------
def last_reply(transcript_path, max_bytes=400_000):
    """Text of Claude's final reply: the assistant text after its last tool call."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return ""
    texts = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("isSidechain"):
            continue
        t = e.get("type")
        if t not in ("assistant", "user"):
            continue
        content = (e.get("message") or {}).get("content")
        if t == "user":
            if texts:
                break
            continue
        if isinstance(content, list):
            kinds = [b.get("type") for b in content]
            if "tool_use" in kinds:
                if texts:
                    break
                continue
            for b in reversed(content):
                if b.get("type") == "text" and b.get("text", "").strip():
                    texts.append(b["text"].strip())
        elif isinstance(content, str) and content.strip():
            texts.append(content.strip())
    return "\n\n".join(reversed(texts))


SUMMARY_PROMPT = ("Summarize this message from a coding agent for a busy developer. Reply with exactly: line 1 = a TL;DR "
                  "under 12 words; then up to 2 bullets starting with '- ' for anything the developer must decide or do. "
                  "No preamble, no headings.")


_TAG = re.compile(r"<(system-reminder|command-[a-z-]+|local-command-[a-z-]+)>.*?</\\1>", re.S)


def conversation(transcript_path, max_msgs=40, max_bytes=3_000_000):
    """[(role, text)] of the visible chat: your prompts and Claude's text, no tool calls."""
    try:
        with open(transcript_path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return []
    msgs = []
    for line in lines:
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("isSidechain") or e.get("isMeta") or e.get("type") not in ("user", "assistant"):
            continue
        c = (e.get("message") or {}).get("content")
        parts = [c] if isinstance(c, str) else [b.get("text", "") for b in (c or []) if isinstance(b, dict) and b.get("type") == "text"]
        text = _TAG.sub("", "\n\n".join(parts)).strip()
        if not text or text.startswith("<"):
            continue
        role = "you" if e["type"] == "user" else "claude"
        if msgs and msgs[-1][0] == role:
            msgs[-1] = (role, msgs[-1][1] + "\n\n" + text)
        else:
            msgs.append((role, text))
    return msgs[-max_msgs:]


def _tool_arg(name, inp):
    if not isinstance(inp, dict):
        return ""
    if name == "Bash":
        v = inp.get("description") or inp.get("command", "")
    elif name in ("Read", "Edit", "Write", "MultiEdit", "NotebookEdit"):
        v = os.path.basename(inp.get("file_path", "") or inp.get("notebook_path", ""))
    elif name in ("Grep", "Glob"):
        v = inp.get("pattern", "")
    elif name in ("Agent", "Task"):
        v = inp.get("description", "")
    else:
        v = next((x for x in inp.values() if isinstance(x, str)), "")
    v = " ".join(str(v).split())
    return v if len(v) <= 70 else v[:68] + "…"


_ACT_CACHE = {}


def activity(transcript_path, max_events=400, max_bytes=4_000_000):
    """The session as Claude Code shows it: '> prompt', '● text', '● Tool(arg)', '  ⎿ result'."""
    try:
        st = os.stat(transcript_path)
    except Exception:
        return ""
    key = (transcript_path, st.st_size, st.st_mtime)
    if _ACT_CACHE.get("key") == key:
        return _ACT_CACHE["val"]
    try:
        with open(transcript_path, "rb") as f:
            f.seek(max(0, st.st_size - max_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return ""
    ev = []
    for line in lines:
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("isSidechain") or e.get("isMeta") or e.get("type") not in ("user", "assistant"):
            continue
        c = (e.get("message") or {}).get("content")
        if isinstance(c, str):
            c = [{"type": "text", "text": c}]
        for b in c or []:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text":
                txt = _TAG.sub("", b.get("text", "")).strip()
                if not txt or txt.startswith("<"):
                    continue
                if e["type"] == "user":
                    ev.append("")
                    ev += ["> " + l for l in txt.splitlines()]
                    ev.append("")
                else:
                    ev += [("● " if i == 0 else "  ") + l for i, l in enumerate(txt.splitlines())]
                    ev.append("")
            elif t == "tool_use":
                ev.append(f"● {b.get('name', '')}({_tool_arg(b.get('name', ''), b.get('input'))})")
            elif t == "tool_result":
                r = b.get("content")
                if isinstance(r, list):
                    r = " ".join(x.get("text", "") for x in r if isinstance(x, dict))
                first = next((l.strip() for l in str(r or "").splitlines() if l.strip()), "done")
                first = first if len(first) <= 90 else first[:88] + "…"
                ev.append(("  ⎿  ✗ " if b.get("is_error") else "  ⎿  ") + first)
                ev.append("")
    val = "\n".join(ev[-max_events * 3:]).strip()
    _ACT_CACHE.update(key=key, val=val)
    return val


SUMMARIES = False   # Haiku recap: off for now (too slow); the chat view is the default


def summarize(text):
    """A 1-3 line recap by Claude Haiku (via the claude CLI). '' if unavailable."""
    if not SUMMARIES or len(text) < 280:
        return ""
    claude = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    try:
        env = dict(os.environ, MORTEN_INTERNAL="1")
        r = subprocess.run([claude, "-p", "--model", "haiku", SUMMARY_PROMPT], input=text[:12000],
                           capture_output=True, text=True, timeout=45, env=env, cwd=tempfile.gettempdir())
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def asks(text):
    """The question(s) Claude is asking you, if any: last lines ending in '?'."""
    qs = [l.strip(" *-#>") for l in text.splitlines() if l.strip().endswith("?")]
    return qs[-2:]


def herdr_where(terminal):
    if not terminal:
        return ""
    try:
        out = subprocess.run([HC, "get", terminal, "--json"], capture_output=True, text=True, timeout=1.5)
        return json.loads(out.stdout).get("where", "")
    except Exception:
        return ""


# ---------- voice ----------
class Dictation(QObject):
    """Records from the default mic and re-transcribes the growing clip about
    twice a second, so the words appear while you talk. stop() does a final,
    more careful pass and emits final(text)."""
    partial = pyqtSignal(str)
    final = pyqtSignal(str)
    failed = pyqtSignal(str)
    model = None
    RATE = 16000

    def __init__(self):
        super().__init__()
        self.proc = None
        self.audio = bytearray()
        self.lock = threading.Lock()
        self.running = False
        self.cancelled = False

    def start(self):
        self.audio = bytearray()
        self.running, self.cancelled = True, False
        if not plat.IS_LINUX:  # no parec on macOS/Windows: read the mic through PortAudio
            import sounddevice as sd

            def got(data, _frames, _time, _status):
                with self.lock:
                    self.audio.extend(bytes(data))
            self.stream = sd.RawInputStream(samplerate=self.RATE, channels=1, dtype="int16", callback=got)
            self.stream.start()
        else:
            self.proc = subprocess.Popen(["parec", "--format=s16le", f"--rate={self.RATE}", "--channels=1",
                                          "--latency-msec=50"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self, cancel=False):
        self.cancelled = cancel
        self.running = False
        if self.proc:
            self.proc.terminate()
        self.proc = None
        st, self.stream = getattr(self, "stream", None), None
        if st:
            try:
                st.stop()
                st.close()
            except Exception:
                pass

    def _read(self):
        proc = self.proc
        while self.running and proc and proc.stdout:
            chunk = proc.stdout.read(3200)  # 0.1 s
            if not chunk:
                break
            with self.lock:
                self.audio.extend(chunk)

    def _samples(self, start=0):
        import numpy as np
        with self.lock:
            data = bytes(self.audio[start * 2:])
        return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0

    def _segs(self, a):
        segs, _ = Dictation.model.transcribe(a, beam_size=1, condition_on_previous_text=False, language="en",
                                             without_timestamps=False)
        return [(x.start, x.end, x.text.strip()) for x in segs]

    @staticmethod
    def load():
        if Dictation.model is None:
            from faster_whisper import WhisperModel
            Dictation.model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8")

    KEEP_S = 2.0       # the last 2 s may still change; everything before it is locked in
    COMMIT_AFTER = 6.0  # once the open tail is this long, lock in its finished sentences

    def _loop(self):
        """Streaming: only the not-yet-locked tail is re-transcribed, so it stays fast
        however long you talk, words already shown don't change, and stop is quick."""
        try:
            Dictation.load()
            committed, start, seen = "", 0, 0      # locked text, sample where the open tail starts
            while self.running:
                with self.lock:
                    n = len(self.audio) // 2
                if n - seen < self.RATE * 0.4:
                    time.sleep(0.05)
                    continue
                seen = n
                a = self._samples(start)
                if len(a) < self.RATE * 0.4:
                    continue
                segs = self._segs(a)
                dur = len(a) / self.RATE
                if dur > self.COMMIT_AFTER:
                    done = [x for x in segs if x[1] < dur - self.KEEP_S]
                    if done:
                        committed = (committed + " " + " ".join(x[2] for x in done)).strip()
                        start += int(done[-1][1] * self.RATE)
                        segs = [x for x in segs if x[1] >= dur - self.KEEP_S]
                tail = " ".join(x[2] for x in segs)
                if self.running:
                    self.partial.emit((committed + " " + tail).strip())
            if not self.cancelled:
                a = self._samples(start)
                tail = " ".join(x[2] for x in self._segs(a)) if len(a) >= self.RATE * 0.3 else ""
                self.final.emit((committed + " " + tail).strip())
        except Exception as e:
            self.failed.emit(str(e))


# ---------- panel ----------
BG, CARD, LINE, TEXT, MUTED = "#18181B", "#222226", "#2F2F35", "#F2EFEA", "#9C978F"
ACCENT, DONE, ALERT = "#F2EFEA", "#4CC38A", "#FF5A55"
FONT = "'Fira Sans', 'Ubuntu', 'Noto Sans', 'Segoe UI', sans-serif"

ACCENT = "#4C9BFF"   # unread / focus

STYLE = f"""
QFrame#panel {{ background: {BG}; border: 1px solid {LINE}; border-radius: 16px; }}
QLabel {{ color: {TEXT}; font-family: {FONT}; font-size: 13px; background: transparent; }}
QLabel#title {{ font-size: 16px; font-weight: 600; }}
QLabel#meta {{ color: {MUTED}; font-size: 12px; }}
QLabel#askLabel {{ color: #FFB3B0; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QFrame#ask {{ background: #2A1F24; border-radius: 10px; }}
QLabel#askText {{ font-size: 14px; font-weight: 600; color: #FFF1F0; }}
QTextBrowser {{ background: transparent; border: none; color: {TEXT}; font-family: {FONT}; font-size: 13px; }}
QLineEdit {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 7px 10px; color: {TEXT}; font-family: {FONT}; font-size: 13px; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QFrame#composer {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 14px; }}
QFrame#composer[focused="true"] {{ border-color: {ACCENT}; }}
QFrame#composer[recording="true"] {{ border-color: {ALERT}; }}
QTextEdit {{ background: transparent; border: none; color: {TEXT}; font-family: {FONT}; font-size: 13px; padding: 2px; }}
QPushButton {{ font-family: {FONT}; }}
QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {LINE}; padding: 6px 8px; font-family: {FONT}; font-size: 12px; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #45454D; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
QPushButton#ghost {{ background: transparent; color: {MUTED}; border: none; font-size: 12px; padding: 4px 8px; border-radius: 8px; }}
QPushButton#ghost:hover {{ color: {TEXT}; background: {CARD}; }}
QPushButton#icon {{ background: transparent; border: none; border-radius: 15px; }}
QPushButton#icon:hover {{ background: {LINE}; }}
QPushButton#mic {{ background: {LINE}; border: none; border-radius: 16px; }}
QPushButton#mic:hover {{ background: #3B3B42; }}
QPushButton#mic[recording="true"] {{ background: {ALERT}; }}
QPushButton#send {{ background: {ACCENT}; border: none; border-radius: 16px; }}
QPushButton#send:disabled {{ background: {LINE}; }}
QPushButton#mic:disabled {{ background: {CARD}; }}
QPushButton#pill {{ background: transparent; color: {MUTED}; border: 1px solid {LINE}; border-radius: 13px; padding: 4px 12px; font-size: 12px; }}
QPushButton#pill:hover {{ color: {TEXT}; }}
QPushButton#pill[active="true"] {{ background: {CARD}; color: {TEXT}; border-color: #45454D; }}
"""
BODY_CSS = f"p {{ margin-top: 0px; margin-bottom: 10px; }} li {{ margin-bottom: 4px; }} ul {{ margin-top: 0px; margin-bottom: 10px; -qt-list-indent: 1; }} code {{ font-family: 'Fira Mono', 'Cascadia Mono', Consolas, monospace; color: #F5C88A; }} h1, h2, h3 {{ font-size: 14px; margin: 8px 0 4px 0; }} a {{ color: #8EC5FF; }}"


def icon(kind, color, size=32):
    """Tiny line icons drawn in code: mic, send (arrow up), close (x), stop (square)."""
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    c = size / 2
    if kind == "mic":
        p.drawRoundedRect(QRectF(c - 3.5, c - 9, 7, 12), 3.5, 3.5)
        path = QPainterPath(QPointF(c - 7, c - 1)); path.cubicTo(c - 7, c + 7, c + 7, c + 7, c + 7, c - 1)
        p.drawPath(path)
        p.drawLine(QPointF(c, c + 5), QPointF(c, c + 9))
    elif kind == "send":
        p.drawLine(QPointF(c, c + 7), QPointF(c, c - 7))
        p.drawLine(QPointF(c - 6, c - 1), QPointF(c, c - 7)); p.drawLine(QPointF(c + 6, c - 1), QPointF(c, c - 7))
    elif kind == "back":
        p.drawLine(QPointF(c + 3, c - 6), QPointF(c - 3, c)); p.drawLine(QPointF(c - 3, c), QPointF(c + 3, c + 6))
    elif kind == "trash":
        p.drawLine(QPointF(c - 7, c - 5), QPointF(c + 7, c - 5))
        p.drawLine(QPointF(c - 2.5, c - 5), QPointF(c - 2, c - 8)); p.drawLine(QPointF(c - 2, c - 8), QPointF(c + 2, c - 8)); p.drawLine(QPointF(c + 2, c - 8), QPointF(c + 2.5, c - 5))
        path = QPainterPath(QPointF(c - 5.5, c - 5)); path.lineTo(c - 4.5, c + 8); path.lineTo(c + 4.5, c + 8); path.lineTo(c + 5.5, c - 5)
        p.drawPath(path)
        p.drawLine(QPointF(c - 1.5, c - 2), QPointF(c - 1.3, c + 5)); p.drawLine(QPointF(c + 1.5, c - 2), QPointF(c + 1.3, c + 5))
    elif kind == "gear":
        import math
        p.drawEllipse(QPointF(c, c), 3, 3)
        for k in range(8):
            ang = k * math.pi / 4
            p.drawLine(QPointF(c + 5.5 * math.cos(ang), c + 5.5 * math.sin(ang)),
                       QPointF(c + 8 * math.cos(ang), c + 8 * math.sin(ang)))
        p.drawEllipse(QPointF(c, c), 5.5, 5.5)
    elif kind == "camera":
        p.drawRoundedRect(QRectF(c - 8, c - 5, 16, 12), 2.5, 2.5)
        p.drawEllipse(QPointF(c, c + 1), 3.2, 3.2)
        p.drawLine(QPointF(c - 3, c - 5), QPointF(c - 2, c - 7.5)); p.drawLine(QPointF(c - 2, c - 7.5), QPointF(c + 2, c - 7.5))
        p.drawLine(QPointF(c + 2, c - 7.5), QPointF(c + 3, c - 5))
    elif kind == "pencil":
        p.drawLine(QPointF(c - 6, c + 6), QPointF(c + 4, c - 4))
        p.drawLine(QPointF(c + 4, c - 4), QPointF(c + 6, c - 2))
        p.drawLine(QPointF(c + 6, c - 2), QPointF(c - 4, c + 8))
        p.drawLine(QPointF(c - 6, c + 6), QPointF(c - 7, c + 9))
        p.drawLine(QPointF(c - 7, c + 9), QPointF(c - 4, c + 8))
    elif kind == "help":
        p.drawEllipse(QPointF(c, c), 8, 8)
        f = p.font(); f.setPixelSize(11); f.setBold(True); p.setFont(f)
        p.drawText(QRectF(c - 8, c - 8, 16, 16), Qt.AlignmentFlag.AlignCenter, "?")
    elif kind == "close":
        p.drawLine(QPointF(c - 5, c - 5), QPointF(c + 5, c + 5)); p.drawLine(QPointF(c + 5, c - 5), QPointF(c - 5, c + 5))
    elif kind == "stop":
        p.setBrush(QColor(color)); p.drawRoundedRect(QRectF(c - 5, c - 5, 10, 10), 2, 2)
    p.end()
    return QIcon(pm)


class Dot(QWidget):
    def __init__(self, color):
        super().__init__()
        self.color = QColor(color)
        self.setFixedSize(8, 8)

    def set_color(self, color):
        self.color = QColor(color)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawEllipse(0, 0, 8, 8)


_DETAIL_CACHE = {}  # address -> ((status, turn), {"since": ms, "title": str})


def _detail(addr):
    try:
        out = subprocess.run([HC, "get", addr, "--json"], capture_output=True, text=True, timeout=2)
        d = json.loads(out.stdout)
        fg = d.get("foreground") or {}
        st = d.get("status") or {}
        return {"since": d.get("status_ms") or d.get("created_ms") or 0, "title": d.get("title") or "",
                "pid": fg.get("pid") if fg.get("name") == "claude" else None,
                "step": st.get("msg", "") if st.get("state") == "working" else ""}
    except Exception:
        return {"since": 0, "title": "", "pid": None, "step": ""}


def herdr_agents():
    """Live Claude Code terminals in Herdr:
    [{terminal, where, status, turn, since (ms of last status change), title}]."""
    try:
        out = subprocess.run([HC, "ls", "--json"], capture_output=True, text=True, timeout=2)
        data = json.loads(out.stdout)
    except Exception:
        return None
    res, todo = [], []
    for t in data.get("terminals", []):
        if t.get("agent") != "claude-code" or t.get("state") != "live":
            continue
        a = {"terminal": t.get("address", ""), "where": t.get("where", "") or t.get("address", ""),
             "status": t.get("status") or "idle", "turn": t.get("turn", 0)}
        key = (a["status"], a["turn"])
        hit = _DETAIL_CACHE.get(a["terminal"])
        if hit and hit[0] == key and hit[1].get("pid") and a["status"] != "working":   # working: fresh step every time
            a.update(hit[1])
        else:
            todo.append((a, key))
        res.append(a)
    if todo:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(8) as ex:
            for (a, key), d in zip(todo, ex.map(lambda x: _detail(x[0]["terminal"]), todo)):
                _DETAIL_CACHE[a["terminal"]] = (key, d)
                a.update(d)
    return res


def span(ms):
    s = max(0, int(ms / 1000))
    return f"{s}s" if s < 60 else f"{s // 60}m" if s < 3600 else f"{s // 3600}h {s % 3600 // 60}m"


def ago(ms):
    if not ms:
        return ""
    m = int((time.time() * 1000 - ms) / 60000)
    return "just now" if m < 1 else f"{m}m ago" if m < 60 else f"{m // 60}h ago" if m < 48 * 60 else f"{m // 1440}d ago"


def herdr_screen(terminal, lines=800):
    """Claude Code's own screen for this agent (with history), minus its input box and footer."""
    try:
        out = subprocess.run([HC, "read", terminal, "--lines", str(lines)], capture_output=True, text=True, timeout=3)
        text = out.stdout
    except Exception:
        return ""
    rows = text.rstrip("\n").splitlines()
    for i in range(len(rows) - 1, max(-1, len(rows) - 15), -1):   # cut the prompt box at the bottom
        if rows[i].lstrip().startswith("❯"):
            j = i - 1 if i > 0 and set(rows[i - 1].strip()) <= set("─━-") else i
            rows = rows[:j]
            break
    while rows and not rows[-1].strip():
        rows.pop()
    return "\n".join(rows)


URL_RE = re.compile(r"https?://[^\s<>\"'`]+")
URL_CONT = re.compile(r"^\s*([A-Za-z0-9\-._~:/?#\[\]@!$&()*+,;=%]+)\s*$")


def _url_spans(lines):
    """{line: [(start, end, full_url)]}. A URL the terminal wrapped onto the next
    line(s) is joined back together, so every piece links to the whole address."""
    out, skip = {}, set()
    for i, line in enumerate(lines):
        for m in URL_RE.finditer(line):
            if (i, m.start()) in skip:
                continue
            url, parts = m.group(0), [(i, m.start(), m.end())]
            j = i
            while m.end() == len(line.rstrip()) and j + 1 < len(lines) and len(line) >= 40:
                c = URL_CONT.match(lines[j + 1])
                if not c or "://" in c.group(1):
                    break
                j += 1
                st = lines[j].index(c.group(1))
                parts.append((j, st, st + len(c.group(1))))
                skip.add((j, st))
                url += c.group(1)
                line = lines[j]
            url = url.rstrip(".,;:)]'\"")
            for (ln, a, b) in parts:
                out.setdefault(ln, []).append((a, b, url))
    return out


def _linkify(line, spans, _h):
    if not spans:
        return _h.escape(line)
    res, pos = [], 0
    for a, b, url in sorted(spans):
        res.append(_h.escape(line[pos:a]))
        res.append(f'<a href="{_h.escape(url, quote=True)}" style="color:#8EC5FF; text-decoration: underline;">'
                   f'{_h.escape(line[a:b])}</a>')
        pos = b
    res.append(_h.escape(line[pos:]))
    return "".join(res)


def screen_html(text, px=14):
    """Claude Code screen text as light HTML: steps bright, tool output dim, the spinner in amber."""
    import html as _h
    out = []
    lines = text.splitlines()
    hrefs = _url_spans(lines)
    for n, line in enumerate(lines):
        e = _linkify(line, hrefs.get(n, []), _h) or "&nbsp;"
        st = line.lstrip()
        if st.startswith("⎿  ✗"):
            color = "#FF8A86"
        elif st.startswith("●"):
            color = TEXT
        elif st.startswith("⎿") or line.startswith("     "):
            color = MUTED
        elif st[:1] in "*✻✽✶✳·✢" and "…" in st:
            color = "#E8B04B"
        elif st.startswith(">"):
            color = "#8EC5FF"
        else:
            color = "#CFCAC3"
        out.append(f'<div style="color:{color}; white-space:pre-wrap;">{e}</div>')
    return (f"<div style=\"font-family:'Fira Mono','DejaVu Sans Mono','Cascadia Mono',Consolas,monospace; font-size:{px}px; line-height:140%;\">"
            + "".join(out) + "</div>")


HAPP = str(Path.home() / ".local/bin/herdr-app")


def herdr_space(terminal):
    try:
        d = json.loads(subprocess.run([HC, "get", terminal, "--json"], capture_output=True, text=True, timeout=4).stdout)
        return (d.get("labels") or {}).get("herdr.space", ""), d.get("cwd", "")
    except Exception:
        return "", ""


def herdr_rename(terminal, name):
    sp, _cwd = herdr_space(terminal)
    if not sp:
        return "Couldn't find its space in Herdr."
    r = subprocess.run([HAPP, "do", "space.rename", json.dumps({"id": sp, "name": name})],
                       capture_output=True, text=True, timeout=5)
    return "" if '"ok": true' in r.stdout or '"ok":true' in r.stdout else (r.stdout or r.stderr).strip()[:120]


def herdr_new(name, folder, machine, task):
    args = {"argv": ["claude"], "focus": False}
    if name:
        args["name"] = name
    if folder:
        args["folder"] = folder
    if task:
        args["task"] = task
    args["machine"] = machine or ""
    r = subprocess.run([HAPP, "do", "space.new", json.dumps(args)], capture_output=True, text=True, timeout=15)
    return "" if '"ok": true' in r.stdout or '"ok":true' in r.stdout else (r.stdout or r.stderr).strip()[:160]


def herdr_folders():
    """Recent working folders per machine ('' = this PC), from live terminals."""
    try:
        data = json.loads(subprocess.run([HC, "ls", "--json"], capture_output=True, text=True, timeout=3).stdout)
    except Exception:
        return {}
    out = {}
    for t in data.get("terminals", []):
        addr, cwd = t.get("address", ""), t.get("cwd", "")
        if cwd:
            m = addr.split("/")[0] if "/" in addr else ""
            out.setdefault(m, [])
            if cwd not in out[m]:
                out[m].append(cwd)
    return out


CLAUDE_SESSIONS = Path.home() / ".claude" / "sessions"


def claude_app_session(sid):
    """(local_ id, title) of the Claude desktop app session running this Claude Code session, or ('', '')."""
    for f in CLAUDE_SESSIONS.glob("*.json"):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        host = str(d.get("hostSessionId") or "")
        if d.get("sessionId") == sid and host.startswith("local_"):
            return host, d.get("name") or ""
    return "", ""


def herdr_focus(terminal):
    """Show this agent in the Herdr app and bring its window forward."""
    app = shutil.which("herdr-app") or str(Path.home() / ".local/bin/herdr-app")
    try:
        subprocess.run([app, "do", "agent.focus", json.dumps({"terminal": terminal})],
                       capture_output=True, text=True, timeout=3)
        plat.raise_app("Herdr")
        return True
    except Exception:
        return False


class CircleButton(QPushButton):
    """Round icon button with small animations: a press 'pop', a pulse ring while
    recording, and a fly-away arrow when sending. Paints itself; ~60 fps only while animating."""
    def __init__(self, kind, bg, fg, size=40):
        super().__init__()
        self.kind, self.bg, self.fg = kind, QColor(bg), QColor(fg)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pulse = False       # recording ring
        self.t0 = 0.0            # start of the press pop
        self.fly = 0.0           # start of the send fly-away
        self.anim = QTimer(self)
        self.anim.timeout.connect(self.tick)

    def set_look(self, kind, bg, fg, pulse=False):
        self.kind, self.bg, self.fg, self.pulse = kind, QColor(bg), QColor(fg), pulse
        self.kick()

    def kick(self):
        if not self.anim.isActive():
            self.anim.start(16)
        self.update()

    def pop(self):
        self.t0 = time.monotonic()
        self.kick()

    def fly_away(self):
        self.fly = time.monotonic()
        self.kick()

    def tick(self):
        now = time.monotonic()
        if not self.pulse and now - self.t0 > 0.3 and now - self.fly > 0.6:
            self.anim.stop()
        self.update()

    def mousePressEvent(self, e):
        self.pop()
        super().mousePressEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        now = time.monotonic()
        w = self.width()
        c = QPointF(w / 2, w / 2)
        base = w / 2 - 5
        # press pop: shrink a little, spring back
        k = (now - self.t0) / 0.3
        scale = 1.0 - 0.12 * math.sin(math.pi * k) if 0 <= k < 1 else 1.0
        r = base * scale
        if self.pulse:   # soft ring breathing out from the button
            ph = (now % 1.2) / 1.2
            ring = QColor(self.bg)
            ring.setAlphaF(0.45 * (1 - ph))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ring)
            p.drawEllipse(c, base + 5 * ph, base + 5 * ph)
        bg = QColor(self.bg) if self.isEnabled() else QColor(LINE)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawEllipse(c, r, r)
        fg = QColor(self.fg) if self.isEnabled() else QColor(MUTED)
        pen = QPen(fg, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        x, y = c.x(), c.y()
        if self.kind == "send":
            f = (now - self.fly) / 0.45
            dy, alpha = 0.0, 1.0
            if 0 <= f < 1:   # arrow flies up and fades, then a new one rises in
                dy, alpha = -14 * f, 1 - f
            elif 1 <= f < 1.33:
                g = (f - 1) / 0.33
                dy, alpha = 8 * (1 - g), g
            fg.setAlphaF(alpha)
            pen.setColor(fg)
            p.setPen(pen)
            p.setClipRect(0, 0, w, w)
            p.drawLine(QPointF(x, y + 6 + dy), QPointF(x, y - 6 + dy))
            p.drawLine(QPointF(x - 5, y - 1 + dy), QPointF(x, y - 6 + dy))
            p.drawLine(QPointF(x + 5, y - 1 + dy), QPointF(x, y - 6 + dy))
        elif self.kind == "stop":
            p.setBrush(fg)
            p.drawRoundedRect(QRectF(x - 4.5, y - 4.5, 9, 9), 2, 2)
        else:  # mic
            p.drawRoundedRect(QRectF(x - 3, y - 8, 6, 10.5), 3, 3)
            path = QPainterPath(QPointF(x - 6, y - 1))
            path.cubicTo(x - 6, y + 6, x + 6, y + 6, x + 6, y - 1)
            p.drawPath(path)
            p.drawLine(QPointF(x, y + 4.5), QPointF(x, y + 8))


class StopButton(QPushButton):
    """Round ■ button, painted by hand so the square is always dead centre."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip("Stop this agent (like Esc in Claude Code)")
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")

    def enterEvent(self, e):
        self.update(); super().enterEvent(e)

    def leaveEvent(self, e):
        self.update(); super().leaveEvent(e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hot = self.underMouse()
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(ALERT if hot else LINE), 1))
        p.setBrush(QColor("#3A2326") if hot else Qt.GlobalColor.transparent)
        p.drawEllipse(r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ALERT if hot else MUTED))
        sq = 8
        p.drawRoundedRect(QRectF(r.center().x() - sq / 2, r.center().y() - sq / 2, sq, sq), 1.5, 1.5)


class Row(QPushButton):
    """One session in the overview: dot, name (+ session title), status on the right."""
    hovered = pyqtSignal(object, bool)
    stop_clicked = pyqtSignal()

    def enterEvent(self, e):
        self.hovered.emit(self, True)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.hovered.emit(self, False)
        super().leaveEvent(e)

    def __init__(self, dot, name, sub, right, bold=False, badge=False, draft=False, step="", stoppable=False):
        super().__init__()
        self.tip = ""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMinimumHeight((46 if sub else 38) + (16 if step else 0))
        self.set_selected(False)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(10)
        h.addWidget(Dot(dot))
        v = QVBoxLayout()
        v.setSpacing(1)
        n = QLabel(name)
        n.setStyleSheet(f"font-size: 13px; font-weight: {600 if bold else 400}; color: {TEXT};")
        v.addWidget(n)
        labels = [n]
        if sub:
            t = QLabel(sub if len(sub) < 52 else sub[:50] + "…")
            t.setStyleSheet(f"font-size: 12px; color: {MUTED};")
            v.addWidget(t)
            labels.append(t)
        if step:
            st = QLabel("⎿ " + (step if len(step) < 56 else step[:54] + "…"))
            st.setStyleSheet("font-size: 12px; color: #C9A25A;")
            v.addWidget(st)
            labels.append(st)
        h.addLayout(v, 1)
        if draft:
            pen = QLabel()
            pen.setPixmap(icon("pencil", ACCENT, 20).pixmap(20, 20))
            pen.setToolTip("You have an unsent draft here")
            h.addWidget(pen, 0, Qt.AlignmentFlag.AlignVCenter)
            labels.append(pen)
        r = QLabel(right)
        r.setStyleSheet(f"font-size: 11px; font-weight: 700; color: #FFFFFF; background: {ACCENT};"
                        f" border-radius: 9px; padding: 2px 8px;" if badge else f"font-size: 12px; color: {MUTED};")
        if badge:
            r.setFixedHeight(18)
        h.addWidget(r, 0, Qt.AlignmentFlag.AlignVCenter)
        labels.append(r)
        if stoppable:
            sb = StopButton()
            sb.clicked.connect(self.stop_clicked.emit)
            h.addWidget(sb, 0, Qt.AlignmentFlag.AlignVCenter)
        for w in labels:
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def _row_selected(self, on):
    self.setStyleSheet(f"QPushButton {{ background: {CARD if on else 'transparent'}; border: none; border-radius: 10px;"
                       f" text-align: left; {'border: 1px solid #45454D;' if on else ''} }}"
                       f" QPushButton:hover {{ background: {CARD}; }}")


Row.set_selected = _row_selected

SHORTCUTS = [
    ("Anywhere", [("Ctrl+Alt+M", "Open or close Morten's panel"), ("Ctrl+Alt+R", "Voice reply to the top agent"),
                  (",", "Settings (change these shortcuts)"), ("?", "Show these shortcuts"), ("Esc", "Back / close"), ("+  /  −", "Bigger / smaller text (or right-click)")]),
    ("Agent list", [("j  /  ↓", "Next agent"), ("k  /  ↑", "Previous agent"), ("Enter", "Open agent"),
                    ("/", "Search"), ("n", "New agent"), ("R", "Rename agent"), ("m", "Mark all done agents read"), ("o", "Open selected in Claude or Herdr")]),
    ("Inside an agent", [("Space", "Start / stop recording"), ("Enter", "Send (also while recording)"),
                         ("i", "Type a reply (then Esc = vim normal mode)"), ("V  /  v", "Vim: select lines / text, then y d c p > <"), ("1  2  3", "Quick replies"), ("f", "Last reply only"),
                         ("c", "Conversation"), ("t", "Chat (the default view)"), ("j  /  k", "Scroll the text"), ("o", "Open in Claude or Herdr"), ("d", "Trash the draft"), ("s", "Screenshot into the reply"),
                         ("↑  /  ↓", "In the reply box: your earlier prompts to this agent"),
                         ("x", "Stop the agent (also in the list)"),
                         ("h  /  ←", "Back to the list"), ("Enter", "Send while typing"), ("Shift+Enter", "New line")]),
]


HEAT = {"0": ("Cool", DONE), "1": ("Warm", "#E8B04B"), "2": ("Hot", "#FF8A3D"), "3": ("Very hot", ALERT)}


def human(n):
    n = float(n or 0)
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if n >= div:
            v = n / div
            return f"{v:.1f}{unit}" if v < 100 else f"{v:.0f}{unit}"
    return str(int(n))


LIMITS_FILE = Path(plat.runtime_dir()) / "morten-limits.json"


def _until(ts):
    s = int(ts - time.time())
    if s <= 0:
        return "now"
    d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    return f"{d}d {h}h" if d else f"{h}h {m:02d}m" if h else f"{m} min"


class LimitBar(QWidget):
    """One plan limit: label, filled bar, % used, time to reset."""
    def __init__(self, label):
        super().__init__()
        self.label, self.pct, self.reset = label, None, 0
        self.setFixedHeight(30)

    def set(self, pct, reset):
        self.pct, self.reset = pct, reset
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        f = p.font(); f.setPixelSize(11); f.setBold(True); p.setFont(f)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(0, 0, w, 14), Qt.AlignmentFlag.AlignLeft, self.label.upper())
        if self.pct is None:
            p.drawText(QRectF(0, 0, w, 14), Qt.AlignmentFlag.AlignRight, "no data yet")
            pct = 0
        else:
            pct = max(0.0, min(100.0, float(self.pct)))
            col = DONE if pct < 60 else "#E8B04B" if pct < 85 else ALERT
            p.setPen(QColor(col))
            f.setPixelSize(12); p.setFont(f)
            txt = f"{pct:.0f}%"
            p.drawText(QRectF(0, -1, w, 15), Qt.AlignmentFlag.AlignRight, txt)
            p.setPen(QColor(MUTED))
            f.setBold(False); f.setPixelSize(11); p.setFont(f)
            tw = p.fontMetrics().horizontalAdvance(txt) + 10
            p.drawText(QRectF(0, 0, w - tw, 14), Qt.AlignmentFlag.AlignRight, f"resets in {_until(self.reset)}")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(LINE))
        p.drawRoundedRect(QRectF(0, 19, w, 7), 3.5, 3.5)
        if self.pct is not None:
            p.setBrush(QColor(DONE if pct < 60 else "#E8B04B" if pct < 85 else ALERT))
            p.drawRoundedRect(QRectF(0, 19, max(7, w * pct / 100), 7), 3.5, 3.5)


class StatCard(QFrame):
    """A small card: big number, label, a muted sub line."""
    def __init__(self, label):
        super().__init__()
        self.setObjectName("stat")
        self.setStyleSheet(f"QFrame#stat {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; }}"
                           f" QLabel {{ background: transparent; border: none; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(11, 8, 11, 8)
        v.setSpacing(0)
        self.lab = QLabel(label.upper())
        self.lab.setStyleSheet(f"color: {MUTED}; font-size: 10px; font-weight: 600; letter-spacing: 1px;")
        self.big = QLabel("–")
        self.big.setStyleSheet(f"color: {TEXT}; font-size: 20px; font-weight: 700;")
        self.sub = QLabel("")
        self.sub.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        v.addWidget(self.lab)
        v.addWidget(self.big)
        v.addWidget(self.sub)

    def set(self, big, sub, color=TEXT):
        self.big.setText(big)
        self.big.setStyleSheet(f"color: {color}; font-size: 20px; font-weight: 700;")
        self.sub.setText(sub)


class Spark(QWidget):
    """Bars: Claude's output tokens per hour, last 24 h (newest on the right)."""
    def __init__(self):
        super().__init__()
        self.vals = [0] * 24
        self.setFixedHeight(34)

    def set(self, vals):
        self.vals = vals or [0] * 24
        peak = max(self.vals) or 1
        h_peak = 23 - self.vals.index(max(self.vals)) if any(self.vals) else 0
        self.setToolTip(f"Tokens written by Claude per hour, last 24 h. Busiest: {human(peak)} "
                        f"({'this hour' if h_peak == 0 else f'{h_peak} h ago'})")
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n, w, h = len(self.vals), self.width(), self.height() - 12
        peak = max(self.vals) or 1
        bw = w / n
        for i, v in enumerate(self.vals):
            bh = max(2, h * v / peak) if v else 2
            col = QColor(ACCENT if i == n - 1 else "#3E6FA8" if v else LINE)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(i * bw + 1.5, h - bh, bw - 3, bh), 1.5, 1.5)
        p.setPen(QColor(MUTED))
        f = p.font(); f.setPixelSize(9); p.setFont(f)
        p.drawText(QRectF(0, h + 1, w, 11), Qt.AlignmentFlag.AlignLeft, "24 h ago")
        p.drawText(QRectF(0, h + 1, w, 11), Qt.AlignmentFlag.AlignRight, "now")


def _lvl(pct):
    p = int(pct)
    return DONE if p < 60 else "#E8B04B" if p < 85 else ALERT


class MachinesTable(QFrame):
    """This PC + every connected machine: CPU, GPU, RAM, power, heat. Hover a row for details."""
    COLS = ["", "CPU", "GPU", "RAM", "Power", "Heat"]

    def __init__(self):
        super().__init__()
        from PyQt6.QtWidgets import QGridLayout
        self.setStyleSheet(f"QFrame#mt {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; }}"
                           f" QLabel {{ background: transparent; border: none; }}")
        self.setObjectName("mt")
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(12, 7, 12, 8)
        self.grid.setHorizontalSpacing(14)
        self.grid.setVerticalSpacing(4)
        for c, name in enumerate(self.COLS):
            h = QLabel(name)
            h.setStyleSheet(f"color: {MUTED}; font-size: 10px; font-weight: 600; letter-spacing: 1px;")
            self.grid.addWidget(h, 0, c, alignment=Qt.AlignmentFlag.AlignLeft if c == 0 else Qt.AlignmentFlag.AlignRight)
        self.grid.setColumnStretch(0, 1)
        self.cells = []

    def cell(self, r, c, html, tip=""):
        while len(self.cells) <= r:
            self.cells.append([])
        row = self.cells[r]
        while len(row) <= c:
            lab = QLabel()
            lab.setTextFormat(Qt.TextFormat.RichText)
            lab.setStyleSheet(f"font-size: 12px; color: {TEXT};")
            self.grid.addWidget(lab, r + 1, len(row),
                                alignment=Qt.AlignmentFlag.AlignLeft if len(row) == 0 else Qt.AlignmentFlag.AlignRight)
            row.append(lab)
        row[c].setText(html)
        row[c].setToolTip(tip)
        row[c].show()

    def set(self, ms):
        for r, m in enumerate(ms):
            on = m.get("state") == "connected" and m.get("cpu") is not None
            title = "This PC" if m.get("local") else (m.get("name") or m["machine"]).replace("’s", "'s")
            tip = "<br>".join(x for x in [f"<b>{title}</b>", m.get("chip", ""),
                              (f"GPU: {m['gpuname']}" if m.get("gpuname") else ""),
                              (f"GPU temp: {m['gtemp']}°C" if m.get("gtemp") else ""),
                              (f"Battery: {m['batt']}%{' (charging)' if m.get('charging') == '1' else ''}" if m.get("batt") else ""),
                              ("" if m.get("local") else f"<span style='color:{MUTED}'>via Herdr machine \"{m['machine']}\"</span>")] if x)
            dot = f"<span style='color:{DONE if on else MUTED}'>●</span>"
            short = title if len(title) <= 24 else title[:23] + "…"
            self.cell(r, 0, f"{dot}&nbsp; {short}", tip)
            if not on:
                self.cell(r, 1, f"<span style='color:{MUTED}'>offline</span>")
                for c in range(2, 6):
                    self.cell(r, c, "")
                continue
            pct = lambda k: f"<span style='color:{_lvl(m[k])}'>{m[k]}%</span>" if m.get(k, "") != "" else f"<span style='color:{MUTED}'>–</span>"
            self.cell(r, 1, pct("cpu"), tip)
            self.cell(r, 2, pct("gpu"), tip)
            self.cell(r, 3, pct("mem"), tip)
            power = []
            if m.get("watts"):
                power.append(f"{m['watts']} W" + (" <span style='color:%s'>gpu</span>" % MUTED if m.get("watts_note") == "GPU" else ""))
            if m.get("batt"):
                b = int(m["batt"])
                col = ALERT if b < 15 and m.get("charging") != "1" else TEXT
                power.append(f"<span style='color:{col}'>{'⚡' if m.get('charging') == '1' else '🔋'}{b}%</span>")
            self.cell(r, 4, " ".join(power) or f"<span style='color:{MUTED}'>–</span>", tip)
            if m.get("heat") in HEAT:
                word, col = HEAT[m["heat"]]
                heat = f"<span style='color:{col}'>{word}</span>"
            elif m.get("temp"):
                t = int(m["temp"])
                heat = f"<span style='color:{DONE if t < 70 else '#E8B04B' if t < 85 else ALERT}'>{t}°C</span>"
            else:
                heat = f"<span style='color:{MUTED}'>–</span>"
            self.cell(r, 5, heat, tip)
        for r in range(len(ms), len(self.cells)):
            for lab in self.cells[r]:
                lab.hide()


class KeyCapture(QPushButton):
    """Click, then press a key combo. Esc cancels, Backspace clears."""
    captured = pyqtSignal(str)       # GNOME accelerator, '' = cleared
    started = pyqtSignal()
    ended = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.capturing = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(150)
        self.clicked.connect(self.begin)
        self.look(False)

    def look(self, on):
        self.setStyleSheet(f"QPushButton {{ background: {CARD}; color: {TEXT}; border: 1px solid {ACCENT if on else LINE};"
                           f" border-radius: 8px; padding: 6px 12px; font-family: 'Fira Mono', 'Cascadia Mono', Consolas, monospace; font-size: 12px; }}"
                           f" QPushButton:hover {{ border-color: {ACCENT}; }}")

    def show_accel(self, accel):
        import keys
        self.setText(keys.pretty(accel))

    def begin(self):
        self.capturing = True
        self.setText("Press keys…  (Esc cancels)")
        self.look(True)
        self.setFocus()
        self.grabKeyboard()
        self.started.emit()

    def finish(self, accel=None):
        self.releaseKeyboard()
        self.capturing = False
        self.look(False)
        if accel is not None:
            self.captured.emit(accel)   # first: the new key is staged...
        self.ended.emit()               # ...then the shortcuts are switched back on with it

    def keyPressEvent(self, e):
        if not self.capturing:
            return super().keyPressEvent(e)
        k = e.key()
        if k in (Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Shift, Qt.Key.Key_Meta, Qt.Key.Key_Super_L,
                 Qt.Key.Key_Super_R, Qt.Key.Key_AltGr):
            return
        mods = e.modifiers()
        if k == Qt.Key.Key_Escape and not mods:
            return self.finish(None)
        if k == Qt.Key.Key_Backspace and not mods:
            return self.finish("")
        import keys
        seq = QKeySequence(e.keyCombination()).toString(QKeySequence.SequenceFormat.PortableText)
        self.finish(keys.from_qt(seq))

    def focusOutEvent(self, e):
        if self.capturing:
            self.finish(None)
        super().focusOutEvent(e)


class InboxPanel(QWidget):
    replied = pyqtSignal(str)  # session_id
    agents_ready = pyqtSignal(object)
    stopped = pyqtSignal(str, bool)
    summary_ready = pyqtSignal(object, str)
    added = pyqtSignal(object)
    screen_ready = pyqtSignal(str, str)
    machines_ready = pyqtSignal(object)
    usage_ready = pyqtSignal(object)
    renamed = pyqtSignal(str)
    slash_ready = pyqtSignal(object, object)   # (key, items)
    folders_ready = pyqtSignal(object)
    new_done = pyqtSignal(str, str)

    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(STYLE)
        self.items = []        # inbox: finished / needs-you, newest first
        self.transcripts = {}  # terminal -> transcript path (learned from hooks)
        self.prompts = {}      # terminal -> [your prompts to that agent, oldest first]
        self.prompt_ts = {}    # terminal -> ms of the last prompt (= when the current turn started)
        self.work_seen = {}    # (terminal, turn) -> ms Morten first saw it working (fallback)
        self.tip = QWidget(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.tip.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        tl = QVBoxLayout(self.tip)
        tl.setContentsMargins(0, 0, 0, 0)
        self.tip_lbl = QLabel()
        self.tip_lbl.setWordWrap(True)
        self.tip_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.tip_lbl.setMaximumWidth(440)
        self.tip_lbl.setStyleSheet(f"QLabel {{ background: {CARD}; color: {TEXT}; border: 1px solid {LINE};"
                                   f" border-radius: 8px; padding: 8px 10px; font-family: {FONT}; font-size: 13px; }}")
        tl.addWidget(self.tip_lbl)
        self.tip_target = None
        self.tip_row_term = None
        self.tip_timer = QTimer(self)
        self.tip_timer.setSingleShot(True)
        self.tip_timer.timeout.connect(self.show_tip)
        self.hist_i = -1       # arrow-up position in those prompts (-1 = your draft)
        self.hist_draft = ""
        self.agents = []       # live Herdr agents
        self.show_older = False
        self.current = None
        self.dictation = Dictation()
        self.dictation.partial.connect(self.on_partial)
        self.dictation.final.connect(self.on_final)
        threading.Thread(target=lambda: Dictation.load(), daemon=True).start()   # warm: first word shows fast
        self.dictation.failed.connect(lambda e: self.end_rec(f"Mic or speech error: {e[:80]}"))
        self.recording = False
        self.base_text = ""
        self.agents_ready.connect(self.on_agents)
        self.stopped.connect(self.on_stopped)
        self.sent.connect(self.on_sent)
        self.summary_ready.connect(self.on_summary)
        self.screen_ready.connect(self.on_screen)
        self.screen_cache = {}     # terminal -> (last ~2 pages of chat, more_available)
        self.prefetching = set()
        self.chat_lines = 45
        self.loading_earlier = False
        self.machines_ready.connect(self.on_machines)
        self.usage_ready.connect(self.on_usage)
        self.renamed.connect(self.on_renamed)
        self.folders_ready.connect(self.on_folders)
        self.new_done.connect(self.on_new_done)
        self.usage_timer = QTimer(self)
        self.usage_timer.timeout.connect(self.fetch_usage)
        self.machine_cards = []
        self.fetching_machines = False
        self.mach_timer = QTimer(self)
        self.mach_timer.timeout.connect(self.fetch_machines)
        self.drafts = {}      # terminal (or sid) -> unsent reply text
        self.shots = {}       # terminal (or sid) -> [screenshot files] for the next message
        self.live_timer = QTimer(self)
        self.live_timer.timeout.connect(self.fetch_screen)
        self.fetching_screen = False
        self.summaries = {}   # terminal -> (text it summarizes, summary)
        try:
            self.seen = json.loads(SEEN_FILE.read_text())   # terminal -> Herdr 'since' when last opened
        except Exception:
            self.seen = {}
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.fetch_agents)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        frame = QFrame()
        frame.setObjectName("panel")
        shadow = QGraphicsDropShadowEffect(blurRadius=36, xOffset=0, yOffset=8)
        shadow.setColor(QColor(0, 0, 0, 150))
        frame.setGraphicsEffect(shadow)
        outer.addWidget(frame)
        fl = QVBoxLayout(frame)
        fl.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        fl.addWidget(self.stack)
        self.stack.addWidget(self.build_overview())
        self.stack.addWidget(self.build_detail())
        self.stack.addWidget(self.scrollable(self.build_help()))
        self.stack.addWidget(self.scrollable(self.build_settings()))
        self.stack.addWidget(self.build_new())
        self.pet = None
        self.help_from = 0
        self.rows = []
        self.sel = 0
        self.view = "summary"
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        from PyQt6.QtWidgets import QSizeGrip
        grip = QSizeGrip(frame)
        grip.setFixedSize(26, 26)
        grip.setStyleSheet("background: transparent;")
        grip.setToolTip("Drag to resize (any edge works too)")
        grip.paintEvent = lambda _e, g=grip: self.paint_grip(g)
        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 2, 2)
        grip_row.addStretch(1)
        grip_row.addWidget(grip)
        fl.addLayout(grip_row)
        self.setMinimumSize(380, 420)

        for b in self.findChildren(QPushButton):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for w in self.findChildren(QScrollArea) + [self.body]:
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.search.installEventFilter(self)
        self.reply.installEventFilter(self)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.do_send)
        QShortcut(QKeySequence("Escape"), self, activated=self.on_escape)
        try:
            self.cfg = json.loads(PANEL_CFG.read_text())
        except Exception:
            self.cfg = {}
        w, h = self.cfg.get("size", [540, 720])
        self.text_px = self.cfg.get("text_px", 15)
        self.vim.enabled = self.cfg.get("vim", True)
        self.apply_text_size()
        self.resize(w, h)

    def icon_button(self, kind, tip, slot, size=30):
        b = QPushButton()
        b.setObjectName("icon")
        b.setIcon(icon(kind, MUTED, size))
        b.setIconSize(QSize(size, size))
        b.setFixedSize(size, size)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    # ---------- overview page ----------
    def build_overview(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 14, 14, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        t = QLabel("Your agents")
        t.setObjectName("title")
        head.addWidget(t, 1)
        newb = QPushButton("+ New")
        newb.setObjectName("ghost")
        newb.setToolTip("Start a new Claude agent (n)")
        newb.setCursor(Qt.CursorShape.PointingHandCursor)
        newb.clicked.connect(self.show_new)
        head.addWidget(newb)
        head.addWidget(self.icon_button("gear", "Settings (,)", self.show_settings))
        head.addWidget(self.icon_button("help", "Keyboard shortcuts (?)", self.show_help))
        head.addWidget(self.icon_button("close", "Close (Esc)", self.hide))
        lay.addLayout(head)
        self.toast_lbl = QLabel("", self)        # floats over whichever page is showing
        self.toast_lbl.setStyleSheet(f"QLabel {{ color: {TEXT}; background: #26262C; border: 1px solid {LINE};"
                                     f" border-radius: 13px; font-family: {FONT}; font-size: 12px; font-weight: 600;"
                                     f" padding: 5px 12px; }}")
        self.toast_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        from PyQt6.QtWidgets import QGraphicsOpacityEffect
        self.toast_lbl.setGraphicsEffect(QGraphicsOpacityEffect(self.toast_lbl))
        self.toast_lbl.hide()
        self.toast_timer = QTimer(self)
        self.toast_timer.timeout.connect(self.fade_toast)
        self.usage_box = QWidget()
        ub = QVBoxLayout(self.usage_box)
        ub.setContentsMargins(0, 0, 0, 0)
        ub.setSpacing(6)
        lim = QFrame()
        lim.setObjectName("lim")
        lim.setStyleSheet(f"QFrame#lim {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; }}")
        ll = QHBoxLayout(lim)
        ll.setContentsMargins(12, 8, 12, 8)
        ll.setSpacing(18)
        self.lim_5h, self.lim_7d = LimitBar("Session · 5h"), LimitBar("Week")
        ll.addWidget(self.lim_5h, 1)
        ll.addWidget(self.lim_7d, 1)
        lim.setToolTip("Your Claude plan's usage limits, as Claude Code last reported them")
        self.lim_box = lim
        lim.hide()
        ub.addWidget(lim)
        cards = QHBoxLayout()
        cards.setSpacing(6)
        self.c_tokens, self.c_wrote, self.c_turns, self.c_you = (StatCard("Tokens · 24h"), StatCard("Claude wrote"),
                                                                StatCard("Turns"), StatCard("Your prompts"))
        for c in (self.c_tokens, self.c_wrote, self.c_turns, self.c_you):
            cards.addWidget(c, 1)
        ub.addLayout(cards)
        self.spark = Spark()
        ub.addWidget(self.spark)
        self.usage_box.hide()
        lay.addWidget(self.usage_box)
        self.mach_table = MachinesTable()
        self.mach_table.hide()
        lay.addWidget(self.mach_table)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search all agents…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self.render_overview())
        lay.addWidget(self.search)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.scroll = scroll
        self.ov_body = QWidget()
        self.ov_list = QVBoxLayout(self.ov_body)
        self.ov_list.setContentsMargins(0, 0, 0, 0)
        self.ov_list.setSpacing(2)
        scroll.setWidget(self.ov_body)
        lay.addWidget(scroll, 1)
        return page

    def toggle_older(self):
        self.show_older = not self.show_older
        self.render_overview(force=True)

    def fetch_agents(self):
        threading.Thread(target=lambda: self.agents_ready.emit(herdr_agents()), daemon=True).start()

    def fetch_prompts(self, agents, force=False):
        """Each agent's own prompts (for the hover in the list and arrow-up in the reply box)."""
        import prompts
        by_machine = {}
        for a in agents or []:
            if a.get("pid"):
                m = a["terminal"].split("/")[0] if "/" in a["terminal"] else ""
                by_machine.setdefault(m, []).append(a)

        def work(m, group):
            got = prompts.fetch(HC, m, [a["pid"] for a in group], force=force)
            changed = False
            for a in group:
                v = got.get(str(a["pid"]))
                if v is not None and self.prompts.get(a["terminal"]) != v["prompts"]:
                    self.prompts[a["terminal"]] = v["prompts"]
                    changed = True
                if v is not None:
                    self.prompt_ts[a["terminal"]] = v["ts"]
            if changed:
                self.agents_ready.emit(None)     # repaint the list
        for m, group in by_machine.items():
            threading.Thread(target=work, args=(m, group), daemon=True).start()

    def on_agents(self, agents):
        if agents is not None:
            first = not self.agents
            self.agents = agents
            self.fetch_prompts(agents)
            if first or not getattr(self, "warmed", False):
                self.warmed = True
                for kind, x, _ms in self.entries():          # warm the ones you're likely to open
                    if kind in ("alert", "done", "working"):
                        self.prefetch(x)
            self.replied.emit("")          # Morten repaints his badge
        if self.stack.currentIndex() == 0:
            self.render_overview()

    RECENT_MS = 60 * 60 * 1000

    def entries(self):
        """Every session as (kind, data, sort_ms): inbox items merged with live Herdr agents."""
        now = time.time() * 1000
        inbox = {i["terminal"]: i for i in self.items if i["terminal"]}
        out, seen = [], set()
        for a in self.agents:
            i = inbox.get(a["terminal"])
            kind = "alert" if i and i["kind"] == "alert" else a["status"] if a["status"] in ("working", "done") else "idle"
            unread = bool(i) or (a["status"] == "done" and self.seen.get(a["terminal"]) != a.get("since"))
            x = dict(a, unread=unread, at=i["at"] if i else "")
            out.append((kind, x, a.get("since") or (i or {}).get("ms", 0) or 0))
            seen.add(a["terminal"])
        for i in self.items:  # not in Herdr (or Herdr not reachable)
            if not i["terminal"] or i["terminal"] not in seen:
                out.append((i["kind"], dict(i, unread=True, title=""), i.get("ms", now)))
        return out

    def render_overview(self, force=False):
        q0 = self.search.text().strip().lower() if hasattr(self, "search") else ""
        sig = repr((q0, self.show_older, int(time.time() // 60), sorted(self.drafts),
                    [(k, x.get("terminal"), x.get("where"), x.get("title"), x.get("unread"), int(ms // 60000),
                      (self.prompts.get(x.get("terminal", "")) or [""])[-1], x.get("step"),
                      self.prompt_ts.get(x.get("terminal", ""))) for k, x, ms in self.entries()]))
        if sig == getattr(self, "ov_sig", None) and not force and self.rows:
            return                      # nothing changed: keep the rows (and whatever you're hovering)
        self.ov_sig = sig
        hovered = getattr(self, "tip_row_term", None)
        self.hide_tip()
        while self.ov_list.count():
            it = self.ov_list.takeAt(0)
            w = it.widget()
            if w:
                w.hide(); w.setParent(None); w.deleteLater()
        self.rows = []
        now = time.time() * 1000
        q = self.search.text().strip().lower() if hasattr(self, "search") else ""
        all_ = self.entries()
        if q:
            found = sorted([e for e in all_ if q in (e[1]["where"] + " " + e[1].get("title", "") + " " +
                                                    " ".join(self.prompts.get(e[1].get("terminal", ""), [])[-5:])).lower()], key=lambda e: -e[2])
            needs, done_, running, recent_, older, older_list = [], [], [], found, 0, []
        else:
            fresh = lambda e: e[1]["unread"] or now - e[2] < self.RECENT_MS
            needs = sorted([e for e in all_ if e[0] == "alert"], key=lambda e: -e[2])
            running = sorted([e for e in all_ if e[0] == "working"], key=lambda e: -e[2])
            done_ = sorted([e for e in all_ if e[0] == "done" and e[1]["unread"]], key=lambda e: -e[2])
            read = [e for e in all_ if e[0] in ("done", "idle") and not e[1]["unread"]]
            recent_ = sorted([e for e in read if now - e[2] < self.RECENT_MS], key=lambda e: -e[2])
            older_list = sorted([e for e in read if now - e[2] >= self.RECENT_MS], key=lambda e: -e[2])
            older = len(older_list)

        def header(text):
            h = QLabel(text)
            h.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; padding: 8px 10px 2px 10px;")
            self.ov_list.addWidget(h)

        def row(kind, x, ms):
            unread_done = kind == "done" and x["unread"]
            color = ACCENT if unread_done else {"alert": ALERT, "done": DONE, "working": "#E8B04B"}.get(kind, MUTED)
            right = {"alert": "needs you", "working": "working"}.get(kind) or ago(ms) or kind
            if kind == "working":
                t0 = self.prompt_ts.get(x.get("terminal", "")) or \
                    self.work_seen.setdefault((x.get("terminal"), x.get("turn")), now)
                right = "working · " + span(now - t0)
            ps = self.prompts.get(x.get("terminal", "")) or []
            last = ps[-1] if ps else ""
            sub = x.get("title", "")
            if kind == "working" and last:
                sub = "› " + " ".join(last.split())
            step = " ".join((x.get("step") or "").split()) if kind == "working" else ""
            r = Row(color, x["where"], sub, right, bold=x["unread"] or kind == "alert",
                    draft=self.draft_key(x) in self.drafts, step=step, stoppable=kind == "working")
            r.stop_clicked.connect(lambda x=x: self.stop_agent(x))
            if last:
                t = last if len(last) < 700 else last[:700] + "…"
                head = html.escape(x.get("title") or x["where"])
                r.tip = (f"<b>{head}</b><br><span style='color:{MUTED}'>Last prompt</span>"
                         f"<br>{html.escape(t).replace(chr(10), '<br>')}")
            r.hovered.connect(self.on_row_hover)
            r.clicked.connect(lambda _c, x=x, kind=kind: self.open_detail(x, kind))
            r.data = (x, kind)
            self.rows.append(r)
            self.ov_list.addWidget(r)

        def separator():
            sep = QFrame()
            sep.setFixedHeight(1)
            sep.setStyleSheet(f"background: {LINE}; margin: 0 10px;")
            self.ov_list.addSpacing(8)
            self.ov_list.addWidget(sep)
            self.ov_list.addSpacing(2)

        sections = [("NEEDS YOU", needs), ("DONE", done_), ("RUNNING", running), ("RESULTS" if q else "RECENT", recent_)]
        if not q and self.show_older:
            sections.append(("EARLIER", older_list))
        first = True
        for label, rows in sections:
            if not rows:
                continue
            if not first:
                separator()
            first = False
            if label == "DONE":
                hr = QHBoxLayout()
                h = QLabel(f"DONE  {len(rows)}")
                h.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; padding: 8px 10px 2px 10px;")
                mb = QPushButton("Mark all read")
                mb.setObjectName("ghost")
                mb.setToolTip("Mark every finished agent as read (m)")
                mb.setCursor(Qt.CursorShape.PointingHandCursor)
                mb.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                mb.clicked.connect(self.mark_all_read)
                hw = QWidget()
                hr = QHBoxLayout(hw)
                hr.setContentsMargins(0, 0, 4, 0)
                hr.addWidget(h, 1)
                hr.addWidget(mb, 0, Qt.AlignmentFlag.AlignBottom)
                self.ov_list.addWidget(hw)
            else:
                header(f"{label}  {len(rows)}")
            for e in rows:
                row(*e)
        if first:
            e = QLabel("No matches." if q else "Nothing in the last hour. Good dog.")
            e.setStyleSheet(f"color: {MUTED}; font-size: 12px; padding: 8px 10px;")
            self.ov_list.addWidget(e)
        if older and not q:
            more = QPushButton(f"Hide older agents" if self.show_older else f"Show {older} older agents")
            more.setObjectName("ghost")
            more.setCursor(Qt.CursorShape.PointingHandCursor)
            more.clicked.connect(self.toggle_older)
            self.ov_list.addSpacing(6)
            more.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.ov_list.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
        self.ov_list.addStretch(1)
        self.select(min(self.sel, len(self.rows) - 1) if self.rows else 0, scroll=False)
        if hovered:
            for r in self.rows:
                if r.data[0].get("terminal") == hovered and r.underMouse():
                    self.on_row_hover(r, True, delay=0)

    # ---------- hover card (Qt's own tooltip waits ~0.7 s and dies when the list refreshes) ----------
    def on_row_hover(self, row, on, delay=150):
        if not on:
            if self.tip_target is row:
                self.hide_tip()
            return
        self.tip_target = row
        self.tip_row_term = row.data[0].get("terminal")
        if not row.tip:
            self.tip.hide()
            return
        self.tip_timer.start(delay)

    def show_tip(self):
        r = self.tip_target
        if r is None or not r.tip or not r.isVisible() or not r.underMouse():
            return
        self.tip_lbl.setText(r.tip)
        self.tip_lbl.adjustSize()
        self.tip.adjustSize()
        g = r.mapToGlobal(QPoint(0, r.height() + 4))
        scr = (r.screen() or QApplication.primaryScreen()).availableGeometry()
        x = max(scr.left(), min(g.x() + 24, scr.right() - self.tip.width()))
        y = g.y() if g.y() + self.tip.height() < scr.bottom() else r.mapToGlobal(QPoint(0, 0)).y() - self.tip.height() - 4
        self.tip.move(x, y)
        self.tip.show()
        self.tip.raise_()

    def hide_tip(self):
        self.tip_timer.stop()
        self.tip_target = None
        self.tip_row_term = None
        if hasattr(self, "tip"):
            self.tip.hide()

    # ---------- detail page ----------
    def build_detail(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(10, 14, 14, 14)
        lay.setSpacing(12)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self.icon_button("back", "All agents", self.show_overview))
        self.dot = Dot(DONE)
        head.addWidget(self.dot)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.title = QLabel("")
        self.title.setObjectName("title")
        self.title.setToolTip("Double-click to rename (R)")
        self.title.mouseDoubleClickEvent = lambda _e: self.start_rename()
        self.rename_edit = QLineEdit()
        self.rename_edit.setStyleSheet("font-size: 15px; font-weight: 600; padding: 3px 8px;")
        self.rename_edit.hide()
        self.rename_edit.returnPressed.connect(self.commit_rename)
        self.rename_edit.installEventFilter(self)
        self.meta = QLabel("")
        self.meta.setObjectName("meta")
        titles.addWidget(self.title)
        titles.addWidget(self.rename_edit)
        titles.addWidget(self.meta)
        head.addLayout(titles, 1)
        self.open_btn = QPushButton("Open in Herdr")
        self.open_btn.setObjectName("ghost")
        self.open_btn.clicked.connect(self.open_session)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("ghost")
        self.stop_btn.setToolTip("Stop this agent, like Esc in Claude Code (x)")
        self.stop_btn.clicked.connect(lambda: self.stop_agent())
        self.stop_btn.hide()
        head.addWidget(self.stop_btn)
        head.addWidget(self.open_btn)
        head.addWidget(self.icon_button("help", "Keyboard shortcuts (?)", self.show_help))
        head.addWidget(self.icon_button("close", "Close (Esc)", self.hide))
        lay.addLayout(head)

        inner = QVBoxLayout()
        inner.setContentsMargins(8, 0, 0, 0)
        inner.setSpacing(12)
        self.ask = QFrame()
        self.ask.setObjectName("ask")
        al = QVBoxLayout(self.ask)
        al.setContentsMargins(12, 10, 12, 10)
        al.setSpacing(4)
        lab = QLabel("CLAUDE ASKS")
        lab.setObjectName("askLabel")
        self.ask_text = QLabel("")
        self.ask_text.setObjectName("askText")
        self.ask_text.setWordWrap(True)
        al.addWidget(lab)
        al.addWidget(self.ask_text)
        inner.addWidget(self.ask)

        self.sum_box = QFrame()
        self.sum_box.setStyleSheet(f"QFrame {{ background: {CARD}; border-radius: 10px; }}")
        sl = QVBoxLayout(self.sum_box)
        sl.setContentsMargins(12, 10, 12, 10)
        sl.setSpacing(4)
        sh = QLabel("SUMMARY")
        sh.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; background: transparent;")
        self.sum_text = QLabel("")
        self.sum_text.setWordWrap(True)
        self.sum_text.setStyleSheet(f"font-size: 14px; color: {TEXT}; background: transparent;")
        self.sum_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        sl.addWidget(sh)
        sl.addWidget(self.sum_text)
        inner.addWidget(self.sum_box)
        views = QHBoxLayout()
        views.setSpacing(4)
        self.live_btn = QPushButton("Chat")
        self.full_btn = QPushButton("Last reply")
        self.convo_btn = QPushButton("Conversation")
        for b, v in ((self.live_btn, "live"), (self.full_btn, "full"), (self.convo_btn, "convo")):
            b.setObjectName("ghost")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c, v=v: self.set_view(v))
            views.addWidget(b)
        views.addStretch(1)
        inner.addLayout(views)

        self.body = QTextBrowser()
        self.body.setOpenExternalLinks(True)
        self.body.document().setDocumentMargin(0)
        self.body.verticalScrollBar().valueChanged.connect(self.on_chat_scroll)
        self.body.viewport().installEventFilter(self)   # select = copy
        inner.addWidget(self.body, 1)
        self.body_spacer = QWidget()
        self.body_spacer.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        inner.addWidget(self.body_spacer, 1)

        self.quick = QHBoxLayout()
        self.quick.setSpacing(6)
        for label in ("Yes, go ahead", "Commit it", "Explain more"):
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"QPushButton {{ background: transparent; color: {TEXT}; border: 1px solid {LINE}; border-radius: 13px;"
                            f" padding: 5px 12px; font-family: {FONT}; font-size: 12px; }} QPushButton:hover {{ background: {CARD}; }}"
                            f" QPushButton:disabled {{ color: #5A5660; }}")
            b.setToolTip("Send this reply now")
            b.clicked.connect(lambda _c, t=label: self.quick_send(t))
            self.quick.addWidget(b)
        self.quick.addStretch(1)
        inner.addLayout(self.quick)

        self.composer = QFrame()
        self.composer.setObjectName("composer")
        cv = QVBoxLayout(self.composer)
        cv.setContentsMargins(12, 8, 8, 8)
        cv.setSpacing(6)
        self.shots_row = QHBoxLayout()
        self.shots_row.setSpacing(6)
        self.shots_row.addStretch(1)
        cv.addLayout(self.shots_row)
        # "/" menu: Claude Code commands and skills, shown while the reply is just "/word"
        self.slash_box = QWidget()
        sb = QVBoxLayout(self.slash_box)
        sb.setContentsMargins(0, 0, 0, 4)
        sb.setSpacing(0)
        self.slash_rows = []
        for _ in range(7):
            r = QLabel()
            r.setTextFormat(Qt.TextFormat.RichText)
            r.setCursor(Qt.CursorShape.PointingHandCursor)
            r.mousePressEvent = (lambda _e, n=len(self.slash_rows): self.slash_pick(n))
            sb.addWidget(r)
            self.slash_rows.append(r)
        self.slash_hint = QLabel()
        self.slash_hint.setStyleSheet(f"color: {MUTED}; font-size: 11px; padding: 4px 8px 0 8px;")
        sb.addWidget(self.slash_hint)
        self.slash_box.hide()
        self.slash_items, self.slash_sel, self.slash_all, self.slash_key = [], 0, {}, None
        self.slash_ready.connect(self.on_slash_ready)
        cv.addWidget(self.slash_box)
        cl = QHBoxLayout()
        cl.setSpacing(6)
        cv.addLayout(cl)
        self.reply = QTextEdit()
        self.reply.setAcceptRichText(False)
        self.reply.setPlaceholderText("Reply…")
        self.reply.setFixedHeight(40)
        self.reply.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reply.textChanged.connect(self.sync_send)
        self.reply.textChanged.connect(self.grow_reply)
        self.reply.textChanged.connect(self.update_slash)
        cl.addWidget(self.reply, 1)
        from vim import Vim
        self.vim = Vim(self.reply)
        self.vim.leave.connect(self.setFocus)
        self.vim.submit.connect(self.do_send)
        self.vim_lbl = QLabel("")
        self.vim_lbl.setStyleSheet(f"font-family: 'Fira Mono', 'Cascadia Mono', Consolas, monospace; font-size: 10px; font-weight: 700;"
                                   f" color: {BG}; background: {ACCENT}; border-radius: 4px; padding: 1px 5px;")
        self.vim_lbl.hide()
        self.vim.mode_changed.connect(self.on_vim_mode)
        btns = QVBoxLayout()
        btns.addWidget(self.vim_lbl, 0, Qt.AlignmentFlag.AlignRight)
        btns.addStretch(1)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.rec = CircleButton("mic", LINE, TEXT)
        self.rec.clicked.connect(self.toggle_rec)
        self.send = CircleButton("send", ACCENT, BG)
        self.send.setToolTip("Send (Enter)")
        self.send.clicked.connect(self.do_send)
        self.trash = QPushButton()
        self.trash.setObjectName("icon")
        self.trash.setFixedSize(32, 32)
        self.trash.setIcon(icon("trash", MUTED, 32))
        self.trash.setIconSize(QSize(32, 32))
        self.trash.setToolTip("Throw away this draft")
        self.trash.clicked.connect(self.trash_draft)
        self.cam = QPushButton()
        self.cam.setObjectName("icon")
        self.cam.setFixedSize(32, 32)
        self.cam.setIcon(icon("camera", MUTED, 32))
        self.cam.setIconSize(QSize(32, 32))
        self.cam.setToolTip("Screenshot: drag an area, it's attached to this reply (s)")
        self.cam.clicked.connect(self.snip)
        row.addWidget(self.cam)
        row.addWidget(self.trash)
        row.addWidget(self.rec)
        row.addWidget(self.send)
        btns.addLayout(row)
        cl.addLayout(btns)
        inner.addWidget(self.composer)
        self.status = QLabel("")
        self.status.setObjectName("meta")
        inner.addWidget(self.status)
        self.busy_timer = QTimer(self)
        self.busy_timer.timeout.connect(self.tick_busy)
        self.busy_msg = ""
        lay.addLayout(inner, 1)
        self.set_mic_look(False)
        return page

    # ---------- data in ----------
    def learn(self, msg):
        t, path = msg.get("terminal", ""), msg.get("transcript_path", "")
        if t and path:
            self.transcripts[t] = path

    def add(self, kind, msg):
        self.learn(msg)
        sid = msg.get("session_id") or "default"
        self.items = [i for i in self.items if i["sid"] != sid]
        term = msg.get("terminal", "")
        app_id, app_name = claude_app_session(sid)
        where = herdr_where(term) or app_name or os.path.basename(msg.get("cwd", "")) or "Claude session"
        text = last_reply(msg["transcript_path"]) if kind == "done" and msg.get("transcript_path") else ""
        if kind == "alert":
            text = msg.get("message") or "Claude needs your input."
        item = {"sid": sid, "kind": kind, "terminal": term, "app_session": app_id, "where": where, "transcript": msg.get("transcript_path") or self.transcripts.get(term, ""),
                "text": text or "(No message found.)", "at": time.strftime("%H:%M"),
                "ms": time.time() * 1000, "summary": None}
        self.items.insert(0, item)
        if kind == "done" and text:
            def work(it=item):
                self.summary_ready.emit(it, summarize(it["text"]))
            threading.Thread(target=work, daemon=True).start()
        else:
            item["summary"] = ""
        self.added.emit(item)
        if term:     # read its chat now, so clicking the notification opens it instantly
            QTimer.singleShot(400, lambda it=item: self.prefetch(it))
        if self.isVisible():
            self.fetch_agents()

    def on_summary(self, item, summary):
        item["summary"] = summary
        if item.get("terminal"):
            self.summaries[item["terminal"]] = (item["text"], summary)
        if self.current is item:
            self.render_summary(item)

    def forget(self, sid):
        self.items = [i for i in self.items if i["sid"] != sid]

    def count(self):
        terms = {i["terminal"] for i in self.items if i["terminal"]}
        extra = sum(1 for a in self.agents if a["status"] == "done" and a["terminal"] not in terms
                    and self.seen.get(a["terminal"]) != a.get("since"))
        return len(self.items) + extra

    def mark_seen(self, xs):
        for x in xs:
            if x.get("terminal"):
                self.seen[x["terminal"]] = x.get("since")
            if x.get("sid"):
                self.forget(x["sid"])
            for i in [i for i in self.items if x.get("terminal") and i["terminal"] == x["terminal"] and i["kind"] == "done"]:
                self.items.remove(i)
        try:
            SEEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            SEEN_FILE.write_text(json.dumps(self.seen))
        except Exception:
            pass
        self.replied.emit("")

    def mark_all_read(self):
        self.mark_seen([e[1] for e in self.entries() if e[0] == "done" and e[1]["unread"]])
        self.render_overview(force=True)
        self.toast("All marked read  ✓")

    @staticmethod
    def draft_key(x):
        return x.get("terminal") or x.get("sid") or x.get("where", "")

    def save_draft(self):
        if self.current is None or self.recording:
            return
        t = self.reply.toPlainText().strip()
        k = self.draft_key(self.current)
        if t:
            self.drafts[k] = self.reply.toPlainText()
        else:
            self.drafts.pop(k, None)

    TEXT_SIZES = [("Small", 13), ("Normal", 15), ("Large", 17), ("Extra large", 19)]

    def apply_text_size(self):
        self.body.setStyleSheet(f"QTextBrowser {{ font-size: {self.text_px}px; }}")
        self.reply.setStyleSheet(f"QTextEdit {{ font-size: {self.text_px}px; }}")

    def set_text_size(self, px):
        self.text_px = px
        self.cfg["text_px"] = px
        try:
            PANEL_CFG.parent.mkdir(parents=True, exist_ok=True)
            PANEL_CFG.write_text(json.dumps(self.cfg))
        except Exception:
            pass
        self.apply_text_size()
        if self.current is not None and self.stack.currentIndex() == 1:   # redraw what's showing
            self.last_screen = None
            if self.view == "live" and self.current.get("terminal") in self.screen_cache:
                self.show_chat(*self.screen_cache[self.current["terminal"]])
            else:
                self.set_view(self.view, toggle=False)

    def contextMenuEvent(self, e):
        from PyQt6.QtWidgets import QMenu
        m = QMenu(self)
        m.setStyleSheet(f"QMenu {{ background: {CARD}; color: {TEXT}; border: 1px solid {LINE}; padding: 4px; font-family: {FONT}; }}"
                        f" QMenu::item {{ padding: 5px 18px; border-radius: 6px; }} QMenu::item:selected {{ background: {LINE}; }}")
        sub = m.addMenu("Text size")
        sub.setStyleSheet(m.styleSheet())
        for name, px in self.TEXT_SIZES:
            a = sub.addAction(("✓  " if px == self.text_px else "     ") + name)
            a.triggered.connect(lambda _c, px=px: self.set_text_size(px))
        m.addAction("Settings").triggered.connect(self.show_settings)
        m.addAction("Keyboard shortcuts").triggered.connect(self.show_help)
        m.exec(e.globalPos())

    def has_alert(self):
        return any(i["kind"] == "alert" for i in self.items)

    # ---------- navigation ----------
    def show_overview(self):
        self.save_draft()
        if self.recording:
            self.dictation.stop(cancel=True)
            self.end_rec("")
        self.current = None
        self.live_timer.stop()
        self.stack.setCurrentIndex(0)
        self.render_overview(force=True)
        self.fetch_agents()
        if self.focusWidget() is not self.search:
            self.setFocus()

    def open_detail(self, x, kind):
        self.hide_tip()
        term = x.get("terminal", "")
        item = next((i for i in self.items if (term and i["terminal"] == term) or i["sid"] == x.get("sid")), None)
        if item is None:
            path = self.transcripts.get(term, "")
            text = last_reply(path) if path else ""
            if not text:
                text = ("Working on it… Morten shows the summary when it finishes." if kind == "working"
                        else "Morten hasn't seen this session's last reply yet. Use Chat to see it.")
            item = {"sid": None, "kind": kind, "terminal": term, "where": x["where"], "text": text, "at": "", "transcript": path}
        if self.current is not None and self.current is not item:
            self.save_draft()
        self.reply.setPlainText(self.drafts.get(self.draft_key(item), ""))
        self.hist_i = -1
        self.stop_btn.setVisible(kind == "working" and bool(term))
        self.fetch_prompts([a for a in self.agents if a["terminal"] == term], force=True)
        self.current_for_shots = item
        self.reply.moveCursor(self.reply.textCursor().MoveOperation.End)
        self.base_text = ""
        if not item.get("transcript"):
            item["transcript"] = self.transcripts.get(term, "")
        if term:
            self.mark_seen([x])
            self.replied.emit("")
        self.current = item
        self.show_shots()
        self.view = "summary"
        self.last_screen = None
        if item["sid"]:
            self.forget(item["sid"])     # opened = read
            self.replied.emit(item["sid"])
        k = item["kind"]
        self.dot.set_color({"alert": ALERT, "done": DONE, "working": "#E8B04B"}.get(k, MUTED))
        self.title.setText(item["where"])
        self.meta.setText({"alert": "Needs you", "done": "Finished", "working": "Working", "idle": "Ready"}.get(k, k)
                          + (f" · {item['at']}" if item.get("at") else ""))
        q = asks(item["text"]) if k in ("done", "alert") else []
        self.ask_text.setText("\n".join(q))
        self.ask.setVisible(bool(q))
        if item.get("summary") is None and term in self.summaries and self.summaries[term][0] == item["text"]:
            item["summary"] = self.summaries[term][1]
        if item.get("summary") is None and k == "done" and len(item["text"]) >= 280 and not item.get("summarizing"):
            item["summarizing"] = True   # older finished session: summarize on demand
            threading.Thread(target=lambda it=item: self.summary_ready.emit(it, summarize(it["text"])), daemon=True).start()
        self.render_summary(item)
        target = self.open_target(item)
        self.open_btn.setText("Open in Claude" if target == "claude" else "Open in Herdr")
        self.open_btn.setVisible(bool(target))
        can = bool(term)
        for k_ in range(self.quick.count()):
            w_ = self.quick.itemAt(k_).widget()
            if w_:
                w_.setEnabled(can)
        self.reply.setEnabled(can)
        self.rec.setEnabled(can)
        self.reply.setPlaceholderText(("Add to its queue…" if k == "working" else "Reply or give it a new task…") + "  (Enter sends · Shift+Enter new line)"
                                      if can else "Reply in Claude: press o or Open in Claude." if item.get("app_session")
                                      else "This session isn't in Herdr, so you can't reply here.")
        self.sync_send()
        self.say("")
        self.stack.setCurrentIndex(1)
        self.setFocus()
        if self.view == "live":
            self.fetch_screen()        # set_view asked before the page switched, and was turned away

    def stop_agent(self, x=None):
        """Press Claude Code's stop key in that agent (Herdr's `hc interrupt`)."""
        x = x or self.current or {}
        term = x.get("terminal")
        if not term:
            return
        self.toast(f"Stopping {x.get('where', term)}…")

        def work():
            try:
                out = subprocess.run([HC, "interrupt", term, "--timeout", "5"], capture_output=True, text=True, timeout=12)
                ok = out.returncode == 0
            except Exception:
                ok = False
            self.stopped.emit(x.get("where", term), ok)
        threading.Thread(target=work, daemon=True).start()

    def on_stopped(self, where, ok):
        self.toast(f"Stopped {where}" if ok else f"Couldn't stop {where}")
        self.fetch_agents()

    def open_target(self, item):
        """'claude', 'herdr' or '': the setting picks when a session is in both."""
        app, term = item.get("app_session"), item.get("terminal")
        if app and (self.cfg.get("open_in", "claude") == "claude" or not term):
            return "claude"
        return "herdr" if term else ""

    def open_session(self, item=None):
        item = item or self.current
        if not item:
            return
        target = self.open_target(item)
        if target == "claude":
            try:
                plat.open_file(f"claude://code/continue?session={item['app_session']}")
            except Exception:
                return self.say("Couldn't open the Claude app.")
            if item.get("sid"):
                self.forget(item["sid"])
                self.replied.emit(item["sid"])
            self.hide()
        elif target == "herdr" and herdr_focus(item["terminal"]):
            if item.get("sid"):
                self.forget(item["sid"])
                self.replied.emit(item["sid"])
            self.hide()
        elif target == "herdr":
            self.say("Couldn't reach the Herdr app.")

    def render_summary(self, item):
        long_ = len(item["text"]) >= 280
        summ = item.get("summary")
        self.has_summary = long_ and summ != ""
        self.sum_box.setVisible(self.has_summary)
        if self.has_summary:
            self.sum_text.setText("\n".join(("•  " + l[2:]) if l.startswith("- ") else l for l in summ.splitlines())
                                  if summ else "Summarizing…")
        self.full_btn.setVisible(self.has_summary)
        self.convo_btn.setVisible(bool(item.get("transcript")))
        self.live_btn.setVisible(bool(item.get("terminal")))
        self.live_btn.setToolTip("What Claude Code shows right now, updated live (t)")
        self.full_btn.setVisible(True)
        self.full_btn.setToolTip("Only Claude's last message (f)")
        self.live_btn.setToolTip("The session as Claude Code shows it, live (t)")
        if self.view == "summary":
            self.view = "live" if item.get("terminal") or item.get("transcript") else "full"
        self.set_view(self.view, toggle=False)

    def set_view(self, v, toggle=True):
        it0 = self.current or {}
        home = "live" if it0.get("terminal") or it0.get("transcript") else "full"
        if toggle and v == self.view:
            v = home
        if v == "summary" and not self.has_summary:
            v = home
        if v == "live" and not it0.get("terminal"):   # the live chat comes from Herdr; without it, read the transcript
            v = "convo" if it0.get("transcript") else "full"
        self.view = v
        it = self.current or {}
        self.live_timer.stop()
        if v == "live":
            self.chat_lines = self.PAGE_LINES
            self.loading_earlier = False
            term = it.get("terminal", "")
            if term in self.screen_cache:          # instant: last known chat, then refresh
                self.last_screen = None
                self.show_chat(*self.screen_cache[term])
            else:
                self.body.setHtml(screen_html("Loading…" + ("  (on the Mac, ~2 s)" if "/" in term else ""), self.text_px))
            self.fetch_screen()
            self.live_timer.start(3000 if "/" in term else 1000)
        elif v == "convo":
            msgs = conversation(it.get("transcript", ""))
            md = "\n\n".join(("**You**\n\n" + "\n".join("> " + l for l in t.splitlines())) if r == "you"
                              else ("**Claude**\n\n" + t) for r, t in msgs) or "No conversation found."
            self.set_body(md)
            QTimer.singleShot(0, lambda: self.body.verticalScrollBar().setValue(self.body.verticalScrollBar().maximum()))
        elif v == "full":
            self.set_body(it.get("text", ""))
        self.body.setVisible(v != "summary")
        self.body_spacer.setVisible(v == "summary")
        self.sum_box.setVisible(self.has_summary and v not in ("convo", "live"))
        for k_ in range(self.quick.count()):          # reading mode: give the text the room
            w_ = self.quick.itemAt(k_).widget()
            if w_:
                w_.setVisible(v not in ("convo", "live"))
        self.ask.setVisible(self.ask.isVisible() and v != "live")
        for b, name, label in ((self.live_btn, "live", "Chat"), (self.full_btn, "full", "Last reply"), (self.convo_btn, "convo", "Conversation")):
            b.setText(("✓ " if v == name else "") + label)

    def fetch_machines(self):
        self.read_limits()
        if self.fetching_machines or not self.isVisible():
            return
        self.fetching_machines = True
        import machines as _m
        threading.Thread(target=lambda: self.machines_ready.emit(_m.all_stats(HC)), daemon=True).start()

    def fetch_usage(self):
        if getattr(self, "fetching_usage", False) or not self.isVisible():
            return
        self.fetching_usage = True

        def work():
            import machines as _m
            import usage as _u
            self.usage_ready.emit(_u.combined(HC, _m.machines(HC)))
        threading.Thread(target=work, daemon=True).start()

    def read_limits(self):
        try:
            d = json.loads(LIMITS_FILE.read_text())
        except Exception:
            return
        rl = d.get("rate_limits") or {}
        now = time.time()
        for bar, key in ((self.lim_5h, "five_hour"), (self.lim_7d, "seven_day")):
            w = rl.get(key)
            if w and (w.get("resets_at") or 0) > now:
                bar.set(w.get("used_percentage"), w.get("resets_at"))
            else:
                bar.set(0 if w else None, (w or {}).get("resets_at") or 0)
        age = int((now - d.get("at", now)) // 60)
        self.lim_box.setToolTip("Your Claude plan's usage limits, as Claude Code last reported them"
                                + (f" ({age} min ago)" if age else " (just now)"))
        self.lim_box.show()
        self.usage_box.show()

    def on_usage(self, u):
        self.fetching_usage = False
        t = u.get("total") or {}
        if not t:
            return
        allin = t.get("input", 0) + t.get("cache_read", 0) + t.get("cache_write", 0) + t.get("output", 0)
        cached = round(100 * t.get("cache_read", 0) / allin) if allin else 0
        self.c_tokens.set(human(allin), f"{cached}% from cache")
        self.c_wrote.set(human(t.get("output", 0)), f"{human(t.get('out_1h', 0))} last hour", ACCENT)
        self.c_turns.set(f"{t.get('turns', 0):,}", f"{t.get('tools', 0):,} tool calls")
        self.c_you.set(f"{t.get('prompts', 0):,}", f"{t.get('sessions', 0)} sessions")
        per = u.get("per") or {}
        models = ", ".join(f"{k} ×{v}" for k, v in sorted((t.get("models") or {}).items(), key=lambda kv: -kv[1])
                           if not k.startswith("<"))
        tip = "<br>".join([f"<b>Last 24 hours</b>"] + [
            f"{name}: {human(d.get('output', 0))} written, {d.get('turns', 0)} turns, {d.get('sessions', 0)} sessions"
            for name, d in per.items()] + [f"<span style='color:{MUTED}'>Models: {models}</span>"])
        for c in (self.c_tokens, self.c_wrote, self.c_turns, self.c_you):
            c.setToolTip(tip)
        self.spark.set(t.get("hours"))
        self.usage_box.show()

    def on_machines(self, ms):
        self.fetching_machines = False
        self.mach_table.set(ms)
        self.mach_table.setVisible(bool(ms))

    PAGE_LINES = 45           # what the chat shows at first: about one screen
    MORE_LINES = 120          # added each time you scroll to the top

    def chat_text(self, term, path, lines):
        """Last `lines` lines of the chat: transcript history if known, else Herdr's screen."""
        screen = herdr_screen(term, lines=lines)
        hist = activity(path) if path else ""
        if hist:
            status = [l for l in screen.splitlines() if l.lstrip()[:1] in "*✻✽✶✳·✢" and "…" in l]
            text = hist + ("\n\n" + "\n".join(status[-1:]) if status else "")
        else:
            text = screen
        rows = text.splitlines()
        more = len(rows) > lines
        return ("\n".join(rows[-lines:]), more)

    def prefetch(self, x):
        """Warm the cache for an agent before you open it (Mac agents take ~2.5 s to read)."""
        term = x.get("terminal")
        if not term or term in self.prefetching:
            return
        self.prefetching.add(term)
        path = x.get("transcript") or self.transcripts.get(term, "")

        def work():
            try:
                self.screen_cache[term] = self.chat_text(term, path, self.PAGE_LINES)
            finally:
                self.prefetching.discard(term)
        threading.Thread(target=work, daemon=True).start()

    def fetch_screen(self):
        it = self.current
        if not it or not it.get("terminal") or self.fetching_screen or not self.isVisible() or self.stack.currentIndex() != 1:
            if not self.isVisible() or self.stack.currentIndex() != 1:
                self.live_timer.stop()
            return
        self.fetching_screen = True
        term = it["terminal"]
        path = it.get("transcript") or self.transcripts.get(term, "")
        lines = self.chat_lines
        threading.Thread(target=lambda: self.screen_ready.emit(term, json.dumps(self.chat_text(term, path, lines))),
                         daemon=True).start()

    def on_screen(self, term, payload):
        self.fetching_screen = False
        text, more = json.loads(payload) if payload.startswith("[") else (payload, False)
        if self.chat_lines == self.PAGE_LINES:
            self.screen_cache[term] = (text, more)
        if self.view != "live" or not self.current or self.current.get("terminal") != term:
            return
        self.show_chat(text, more)

    def show_chat(self, text, more):
        if text == getattr(self, "last_screen", None):
            return
        self.last_screen = text
        self.chat_more = more
        sb = self.body.verticalScrollBar()
        at_bottom = sb.value() >= sb.maximum() - 8
        old_max, keep = sb.maximum(), sb.value()
        head = "· · ·  scroll up for earlier  · · ·\n\n" if more else ""
        self.body.setHtml(screen_html(head + (text or "Nothing on screen yet."), self.text_px))
        if at_bottom:
            QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()))
        elif self.loading_earlier:      # keep your place when earlier lines are added above
            self.loading_earlier = False
            QTimer.singleShot(0, lambda: sb.setValue(keep + sb.maximum() - old_max))
        else:
            sb.setValue(keep)

    def on_chat_scroll(self, v):
        if (v == 0 and self.view == "live" and getattr(self, "chat_more", False)
                and not self.loading_earlier and self.body.verticalScrollBar().maximum() > 0):
            self.loading_earlier = True
            self.chat_lines += self.MORE_LINES
            self.fetch_screen()

    def toggle_full(self):
        self.set_view("full")

    def set_body(self, md):
        from PyQt6.QtGui import QTextBlockFormat, QTextCursor
        self.body.setMarkdown(md)
        doc = self.body.document()
        cur = QTextCursor(doc)
        block = doc.begin()
        while block.isValid():
            fmt = block.blockFormat()
            fmt.setBottomMargin(4 if block.textList() else 10)
            fmt.setTopMargin(0)
            fmt.setLineHeight(135, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            cur.setPosition(block.position())
            cur.setBlockFormat(fmt)
            block = block.next()

    def quick_send(self, text):
        if self.recording:
            return
        self.reply.setPlainText(text)
        self.do_send()

    def trash_draft(self):
        if self.recording:
            self.dictation.stop(cancel=True)
            self.end_rec("")
        self.reply.clear()
        self.base_text = ""
        if self.current is not None:
            self.drafts.pop(self.draft_key(self.current), None)
            self.shots.pop(self.draft_key(self.current), None)
            self.show_shots()
        self.say("")
        self.reply.setFocus()

    def grow_reply(self):
        """Grow the reply box with its text (like Claude's), up to about 12 lines."""
        doc = self.reply.document()
        doc.setTextWidth(max(50, self.reply.viewport().width()))
        h = int(doc.size().height()) + 6
        self.reply.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if h > 240 else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.reply.setFixedHeight(max(40, min(h, 240)))

    # ----- "/" commands and skills -----
    def slash_target(self):
        it = getattr(self, "current", None) or {}
        term = it.get("terminal", "")
        return (term.split("/", 1)[0] if "/" in term else ""), term

    def update_slash(self):
        text = self.reply.toPlainText()
        m = re.fullmatch(r"/([^\s/]*)", text)
        if not m or self.stack.currentIndex() != 1 or text == getattr(self, "slash_dismissed", None):
            self.slash_box.hide()
            return
        self.slash_dismissed = None
        machine, term = self.slash_target()
        if term not in self.slash_all:
            self.slash_all[term] = None             # loading
            def work(machine=machine, term=term):
                import slash
                cwd = herdr_space(term)[1] if term else ""
                self.slash_ready.emit(term, slash.scan(HC, machine, cwd))
            threading.Thread(target=work, daemon=True).start()
        self.slash_query = m.group(1)
        self.slash_sel = 0
        self.paint_slash()

    def on_slash_ready(self, term, items):
        self.slash_all[term] = items
        if self.slash_box.isVisible() or re.fullmatch(r"/\S*", self.reply.toPlainText()):
            self.update_slash()

    def paint_slash(self):
        import slash
        _m, term = self.slash_target()
        allv = self.slash_all.get(term)
        if allv is None:
            self.slash_items = []
            for r in self.slash_rows:
                r.hide()
            self.slash_hint.setText("Loading commands and skills…")
            self.slash_box.show()
            return
        found = slash.match(allv, self.slash_query)
        self.slash_items = found[:len(self.slash_rows)]
        if not self.slash_items:
            self.slash_box.hide()
            return
        self.slash_sel = min(self.slash_sel, len(self.slash_items) - 1)
        px = max(12, getattr(self, "text_px", 15) - 2)
        for i, r in enumerate(self.slash_rows):
            if i >= len(self.slash_items):
                r.hide()
                continue
            it = self.slash_items[i]
            on = i == self.slash_sel
            desc = it["desc"]
            if len(desc) > 58:
                desc = desc[:56].rstrip() + "…"
            esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            r.setText(f"<span style='color:{TEXT if on else '#D9D4CC'}; font-weight:600'>/{esc(it['name'])}</span>"
                      f" <span style='color:{MUTED}; font-size:{px - 2}px'>{esc(it['kind'])}</span><br>"
                      f"<span style='color:{MUTED}; font-size:{px - 1}px'>{esc(desc)}</span>")
            r.setStyleSheet(f"font-size: {px}px; padding: 5px 8px; border-radius: 8px;"
                            f" background: {'#2B3A52' if on else 'transparent'};")
            r.show()
        more = len(found) - len(self.slash_items)
        self.slash_hint.setText(("↑↓ choose · Tab/Enter pick · Esc close") + (f" · {more} more, keep typing" if more > 0 else ""))
        self.slash_box.show()

    def slash_pick(self, n):
        if n >= len(self.slash_items):
            return
        self.reply.setPlainText("/" + self.slash_items[n]["name"] + " ")
        self.reply.moveCursor(self.reply.textCursor().MoveOperation.End)
        self.slash_box.hide()
        self.reply.setFocus()

    def sync_send(self):
        has_term = bool(self.current and self.current["terminal"])
        has_shots = bool(self.current and self.shots.get(self.draft_key(self.current)))
        self.send.setEnabled(has_term and (self.recording or has_shots or bool(self.reply.toPlainText().strip())))

    def say(self, msg):
        self.busy_timer.stop()
        self.status.setStyleSheet("")
        self.status.setText(msg)
        self.status.setVisible(bool(msg))

    def busy(self, msg):
        """A clearly-alive status line: spinner + text, until say() replaces it."""
        self.busy_msg, self.busy_n = msg, 0
        self.status.setStyleSheet(f"color: {ACCENT}; font-weight: 600;")
        self.status.setVisible(True)
        self.tick_busy()
        self.busy_timer.start(90)

    def tick_busy(self):
        f = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"[self.busy_n % 10]
        self.busy_n += 1
        self.status.setText(f"{f}  {self.busy_msg}")

    # ---------- screenshots ----------
    def snip(self):
        if not (self.current and self.current.get("terminal")):
            return
        from snip import Snipper
        self.setWindowOpacity(0.0)        # out of the picture, but the recording keeps going
        self.snipping_item = self.current

        def go():
            self.snipper = Snipper()
            self.snipper.done.connect(self.on_snip)
            self.snipper.start()
        QTimer.singleShot(180, go)

    def on_snip(self, pm):
        self.setWindowOpacity(1.0)
        self.raise_()
        self.activateWindow()
        if pm is None or self.current is not self.snipping_item:
            return
        d = Path(tempfile.gettempdir()) / "morten-shots"
        d.mkdir(exist_ok=True)
        f = d / (time.strftime("shot-%Y%m%d-%H%M%S-") + f"{int(time.time() * 1000) % 1000:03d}.png")
        pm.save(str(f), "PNG")
        self.shots.setdefault(self.draft_key(self.current), []).append(str(f))
        self.show_shots()
        self.sync_send()
        self.say("Screenshot attached. It goes with your next message.")

    def show_shots(self):
        while self.shots_row.count() > 1:
            w = self.shots_row.takeAt(0).widget()
            if w:
                w.hide(); w.deleteLater()
        files = self.shots.get(self.draft_key(self.current or {}), [])
        for n, f in enumerate(files):
            box = QWidget()
            box.setFixedSize(76, 54)
            th = QPushButton(box)
            th.setGeometry(0, 8, 66, 46)
            th.setIcon(QIcon(QPixmap(f).scaled(64, 44, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                               Qt.TransformationMode.SmoothTransformation)))
            th.setIconSize(QSize(62, 42))
            th.setToolTip("Click to view it big")
            th.setCursor(Qt.CursorShape.PointingHandCursor)
            th.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            th.setStyleSheet(f"QPushButton {{ border: 1px solid {LINE}; border-radius: 6px; padding: 0; background: {BG}; }}"
                             f" QPushButton:hover {{ border-color: {ACCENT}; }}")
            th.clicked.connect(lambda _c, f=f: plat.open_file(f))
            x = QPushButton("×", box)
            x.setGeometry(54, 0, 22, 22)
            x.setToolTip("Remove this screenshot")
            x.setCursor(Qt.CursorShape.PointingHandCursor)
            x.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            x.setStyleSheet(f"QPushButton {{ background: #3A3A41; color: {TEXT}; border: 2px solid {BG}; border-radius: 11px;"
                            f" font-size: 15px; font-weight: 700; padding: 0 0 2px 0; }}"
                            f" QPushButton:hover {{ background: {ALERT}; color: white; }}")
            x.clicked.connect(lambda _c, f=f: self.drop_shot(f))
            self.shots_row.insertWidget(n, box)
        self.grow_reply()

    def drop_shot(self, f):
        k = self.draft_key(self.current or {})
        if f in self.shots.get(k, []):
            self.shots[k].remove(f)
        self.show_shots()
        self.sync_send()

    # ---------- reply ----------
    sent = pyqtSignal(object, str, bool, str)   # item, text, ok, error

    def prompt_history(self, key):
        """Arrow up / down on the first / last line walks through your earlier prompts to this agent."""
        from PyQt6.QtGui import QTextCursor
        it = self.current or {}
        ps = self.prompts.get(it.get("terminal", "")) or []
        cur = self.reply.textCursor()
        doc = self.reply.document()
        if key == Qt.Key.Key_Up:
            if cur.blockNumber() != 0 or not ps or self.hist_i >= len(ps) - 1:
                return False
            if self.hist_i == -1:
                self.hist_draft = self.reply.toPlainText()
            self.hist_i += 1
            text = ps[-1 - self.hist_i]
        else:
            if cur.blockNumber() != doc.blockCount() - 1 or self.hist_i < 0:
                return False
            self.hist_i -= 1
            text = self.hist_draft if self.hist_i < 0 else ps[-1 - self.hist_i]
        self.reply.setPlainText(text)
        c = self.reply.textCursor()
        c.movePosition(QTextCursor.MoveOperation.End)
        self.reply.setTextCursor(c)
        n = len(ps)
        if not self.recording:
            self.say(f"Prompt {n - self.hist_i} of {n}  ·  ↑ older  ↓ newer" if self.hist_i >= 0 else "")
        return True

    def do_send(self):
        self.hist_i = -1
        if self.recording:   # Send while recording: finish the transcript, then send it
            self.send_after_final = True
            self.rec.setEnabled(False)
            self.busy("Transcribing, then sending…")
            self.dictation.stop()
            return
        i, text = self.current, self.reply.toPlainText().strip()
        files = list(self.shots.get(self.draft_key(i or {}), []))
        if i and files and not text:
            text = "Look at this screenshot."
        if not i or not text or not i["terminal"] or self.stack.currentIndex() != 1 or getattr(self, "sending", False):
            return
        self.sending = True
        self.send.fly_away()
        self.reply.setEnabled(False)
        self.say("")

        if files:
            self.busy(f"Sending {len(files)} screenshot{'s' if len(files) > 1 else ''}…")

        def work():
            try:
                msg = text
                paths = []
                for f in files:
                    if "/" in i["terminal"]:            # agent on another machine: copy it over first
                        r = subprocess.run([HC, "put", i["terminal"], f], capture_output=True, text=True, timeout=30)
                        if r.returncode != 0:
                            raise RuntimeError("couldn't copy the screenshot: " + (r.stderr or r.stdout).strip()[:80])
                        out = r.stdout.strip().splitlines()
                        paths.append(out[-1].strip() if out else f)
                    else:
                        paths.append(f)
                if paths:
                    msg = msg + "\n\n" + "\n".join(f"Screenshot: {p}" for p in paths)
                r = subprocess.run([HC, "send", i["terminal"], msg], capture_output=True, text=True, timeout=15)
                self.sent.emit(i, text, r.returncode == 0, (r.stderr or r.stdout).strip()[:120])
            except Exception as e:
                self.sent.emit(i, text, False, str(e)[:120])
        threading.Thread(target=work, daemon=True).start()

    def on_sent(self, i, text, ok, err):
        self.sending = False
        self.reply.setEnabled(bool(self.current and self.current["terminal"]))
        if ok:
            self.drafts.pop(self.draft_key(i), None)
            self.shots.pop(self.draft_key(i), None)
            self.show_shots()
            if self.current is i:
                self.reply.clear()
            if i["sid"]:
                self.forget(i["sid"])
            self.replied.emit(i["sid"] or "")
            # let the arrow finish flying, then go back with a small confirmation
            QTimer.singleShot(260, lambda: (self.show_overview(), self.toast(f"Sent to {i['where']}  ✓"), self.setFocus()))
        else:
            self.say(f"Not sent: {err or 'unknown error'}")

    def copy_selection(self):
        """Selecting text in the chat copies it right away, like Herdr does."""
        cur = self.body.textCursor()
        if not cur.hasSelection():
            return
        text = cur.selection().toPlainText()
        if not text.strip() or text == getattr(self, "last_copied", None) and time.monotonic() - self.last_copy_t < 0.5:
            return
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtGui import QClipboard
        cb = QApplication.clipboard()
        cb.setText(text)
        if cb.supportsSelection():
            cb.setText(text, QClipboard.Mode.Selection)
        self.last_copied, self.last_copy_t = text, time.monotonic()
        n = text.count("\n") + 1
        self.toast(f"Copied {n} line{'s' if n != 1 else ''} · {len(text):,} characters" if n > 1
                   else f"Copied {len(text):,} characters")

    def toast(self, msg):
        ok = msg.rstrip().endswith("✓") or msg.startswith(("Copied", "Stopped", "Shortcut set"))
        msg = msg.rstrip().rstrip("✓").rstrip()
        self.toast_lbl.setText(("<span style='color:%s'>✓</span>&nbsp;&nbsp;" % DONE if ok else "") + html.escape(msg))
        self.toast_lbl.adjustSize()
        page = self.stack.currentWidget() if hasattr(self, "stack") else self
        g = page.mapTo(self, page.rect().topLeft()) if page is not self else self.rect().topLeft()
        x = g.x() + (page.width() - self.toast_lbl.width()) // 2
        if self.stack.currentIndex() == 1 and self.composer.isVisible():     # just above the reply box
            y = self.composer.mapTo(self, QPoint(0, 0)).y() - self.toast_lbl.height() - 10
        else:
            y = g.y() + page.height() - self.toast_lbl.height() - 24
        self.toast_lbl.move(x, max(g.y() + 8, y))
        self.toast_lbl.raise_()
        self.toast_lbl.show()
        eff = self.toast_lbl.graphicsEffect()
        eff.setOpacity(1.0)
        self.toast_t = time.monotonic()
        self.toast_timer.start(30)

    def fade_toast(self):
        k = time.monotonic() - self.toast_t
        eff = self.toast_lbl.graphicsEffect()
        if k > 2.2:
            eff.setOpacity(max(0.0, 1 - (k - 2.2) / 0.5))
        if k > 2.7:
            self.toast_timer.stop()
            self.toast_lbl.hide()

    def set_mic_look(self, on):
        self.rec.set_look("stop" if on else "mic", ALERT if on else LINE, "#FFFFFF" if on else TEXT, pulse=on)
        self.composer.setProperty("recording", "true" if on else "false")
        self.rec.setToolTip("Stop recording" if on else "Record a reply")
        self.composer.style().unpolish(self.composer)
        self.composer.style().polish(self.composer)

    def toggle_rec(self):
        if not self.recording:
            self.recording = True
            self.base_text = self.reply.toPlainText().strip()
            self.set_mic_look(True)
            self.reply.setPlaceholderText("Listening…")
            self.sync_send()
            self.busy("Listening…  Send when done, or ■ to edit first.")
            try:
                self.dictation.start()
            except Exception as e:
                self.end_rec(f"Mic failed: {e}")
        else:
            self.rec.setEnabled(False)
            self.busy("Transcribing your voice…")
            self.dictation.stop()

    def on_partial(self, text):
        if self.recording:
            self.reply.setPlainText((self.base_text + " " + text).strip())
            self.reply.moveCursor(self.reply.textCursor().MoveOperation.End)

    def on_final(self, text):
        if not self.recording:
            return
        self.reply.setPlainText((self.base_text + " " + text).strip())
        then_send = getattr(self, "send_after_final", False)
        self.send_after_final = False
        self.end_rec("" if (text and then_send) else "Read it over, edit if you like, then Send." if text else "Didn't catch that.")
        if then_send and self.reply.toPlainText().strip():
            self.do_send()
            return
        self.reply.setFocus()
        self.reply.moveCursor(self.reply.textCursor().MoveOperation.End)

    def end_rec(self, msg):
        self.recording = False
        self.rec.setEnabled(bool(self.current and self.current["terminal"]))
        self.set_mic_look(False)
        self.reply.setPlaceholderText("Reply…  (Enter sends · Shift+Enter new line)")
        self.sync_send()
        self.say(msg)

    def on_escape(self):
        self.send_after_final = False
        if self.stack.currentIndex() in (2, 3, 4):
            self.stack.setCurrentIndex(self.help_from if self.help_from in (0, 1) else 0)
            self.setFocus()
            return
        fw = self.focusWidget()
        if fw is self.search and not self.recording:
            if self.search.text():
                self.search.clear()
            self.setFocus()
            return
        if fw is self.reply and not self.recording:
            self.setFocus()
            return
        if self.recording:
            self.dictation.stop(cancel=True)
            self.reply.setPlainText(self.base_text)
            self.end_rec("Cancelled.")
        elif self.stack.currentIndex() == 1:
            self.show_overview()
        else:
            self.hide()

    # ---------- keyboard ----------
    def select(self, i, scroll=True):
        if not self.rows:
            self.sel = 0
            return
        self.sel = max(0, min(i, len(self.rows) - 1))
        for n, r in enumerate(self.rows):
            r.set_selected(n == self.sel)
        if scroll:
            self.scroll.ensureWidgetVisible(self.rows[self.sel], 0, 30)
        self.prefetch(self.rows[self.sel].data[0])

    def eventFilter(self, obj, e):
        from PyQt6.QtCore import QEvent
        if not hasattr(self, "new_task"):        # still building the panel
            return False
        if obj is self.body.viewport() and e.type() == QEvent.Type.MouseButtonRelease:
            QTimer.singleShot(0, self.copy_selection)
        if obj is self.reply and self.slash_box.isVisible() and \
                e.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            k, ctrl = e.key(), bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
            nav = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}
            if ctrl and k == Qt.Key.Key_N:
                nav[k] = 1
            if ctrl and k == Qt.Key.Key_P:
                nav[k] = -1
            if k in nav or k in (Qt.Key.Key_Tab, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
                e.accept()
                if e.type() == QEvent.Type.KeyPress:
                    if k in nav:
                        self.slash_sel = (self.slash_sel + nav[k]) % max(1, len(self.slash_items))
                        self.paint_slash()
                    elif k == Qt.Key.Key_Escape:
                        self.slash_box.hide()
                        self.slash_dismissed = self.reply.toPlainText()
                    else:
                        self.slash_pick(self.slash_sel)
                return True
        if obj is self.reply and e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) \
                and (not self.vim.enabled or self.vim.mode == "INSERT"):
            mods = e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
            if mods == Qt.KeyboardModifier.ShiftModifier:
                self.reply.textCursor().insertText("\n")       # Shift+Enter: new line
                return True
            if mods == Qt.KeyboardModifier.NoModifier:
                self.do_send()                                  # Enter: send
                return True
        if obj is self.reply and e.type() == QEvent.Type.KeyPress and e.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) \
                and not e.modifiers() and (not self.vim.enabled or self.vim.mode == "INSERT") and self.prompt_history(e.key()):
            return True
        if obj is self.reply and e.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.composer.setProperty("focused", "true" if e.type() == QEvent.Type.FocusIn else "false")
            self.composer.style().unpolish(self.composer)
            self.composer.style().polish(self.composer)
        if obj is self.rename_edit and e.type() == QEvent.Type.ShortcutOverride and e.key() == Qt.Key.Key_Escape:
            e.accept()
            return True
        if e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if obj is self.rename_edit and k == Qt.Key.Key_Escape:
                self.end_rename()
                return True
            if obj is self.new_task and k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and \
                    e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.start_new()
                return True
            if obj is self.search and k in (Qt.Key.Key_Down, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                self.setFocus()
                if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.rows:
                    self.rows[self.sel].click()
                else:
                    self.select(0)
                return True
        return super().eventFilter(obj, e)

    def keyPressEvent(self, e):
        k, t = e.key(), e.text()
        page = self.stack.currentIndex()
        if t in ("+", "=", "-"):
            sizes = [px for _n, px in self.TEXT_SIZES]
            i = min(range(len(sizes)), key=lambda n: abs(sizes[n] - self.text_px))
            return self.set_text_size(sizes[max(0, min(len(sizes) - 1, i + (-1 if t == "-" else 1)))])
        if t == "," and self.stack.currentIndex() != 3:
            return self.show_settings()
        if t == "?":
            return self.show_help() if page != 2 else self.on_escape()
        if page == 0:
            if t == "j" or k == Qt.Key.Key_Down:
                return self.select(self.sel + 1)
            if t == "k" or k == Qt.Key.Key_Up:
                return self.select(self.sel - 1)
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or t == "l" or k == Qt.Key.Key_Right:
                if self.rows:
                    self.rows[self.sel].click()
                return
            if t == "m":
                return self.mark_all_read()
            if t == "n":
                return self.show_new()
            if t == "R" and self.rows:
                x, kind = self.rows[self.sel].data
                x["kind"] = kind
                self.open_detail(x, kind)
                return self.start_rename()
            if t == "/":
                self.search.setFocus()
                return self.search.selectAll()
            if t == "x" and self.rows:
                x, kind = self.rows[self.sel].data
                return self.stop_agent(x) if kind == "working" else None
            if t == "o" and self.rows:
                x, _kind = self.rows[self.sel].data
                return self.open_session(x)
        elif page == 1:
            if k == Qt.Key.Key_Space:
                return self.toggle_rec() if self.rec.isEnabled() or self.recording else None
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                return self.do_send()
            if t in ("i", "r") or k == Qt.Key.Key_Tab:
                self.reply.setFocus()
                return self.reply.moveCursor(self.reply.textCursor().MoveOperation.End)
            if t in ("1", "2", "3"):
                return self.quick_send(("Yes, go ahead", "Commit it", "Explain more")[int(t) - 1])
            if t == "f":
                return self.set_view("full")
            if t == "t" and self.live_btn.isVisible():
                return self.set_view("live")
            if t == "c" and self.convo_btn.isVisible():
                return self.set_view("convo")
            if t == "o":
                return self.open_session()
            if t == "x" and self.stop_btn.isVisible():
                return self.stop_agent()
            if t == "d":
                return self.trash_draft()
            if t == "s":
                return self.snip()
            if t == "R":
                return self.start_rename()
            if t == "h" or k in (Qt.Key.Key_Left, Qt.Key.Key_Backspace):
                return self.show_overview()
            if t == "j" and self.view != "summary":
                sb = self.body.verticalScrollBar(); return sb.setValue(sb.value() + 60)
            if t == "k" and self.view != "summary":
                sb = self.body.verticalScrollBar(); return sb.setValue(sb.value() - 60)
        super().keyPressEvent(e)

    def scrollable(self, page):
        """Long pages scroll instead of squeezing their rows until the text is clipped."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        scroll.setWidget(page)
        return scroll

    def build_help(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 14, 14, 14)
        lay.setSpacing(6)
        head = QHBoxLayout()
        t = QLabel("Keyboard shortcuts")
        t.setObjectName("title")
        head.addWidget(t, 1)
        head.addWidget(self.icon_button("close", "Back (Esc)", self.on_escape))
        lay.addLayout(head)
        for group, keys in SHORTCUTS:
            g = QLabel(group.upper())
            g.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; padding-top: 10px;")
            lay.addWidget(g)
            for key, what in keys:
                row = QHBoxLayout()
                kl = QLabel(key)
                kl.setFixedWidth(110)
                kl.setStyleSheet(f"font-family: 'Fira Mono', 'Cascadia Mono', Consolas, monospace; font-size: 12px; color: {TEXT};"
                                 f" background: {CARD}; border: 1px solid {LINE}; border-radius: 6px; padding: 2px 8px;")
                wl = QLabel(what)
                wl.setStyleSheet(f"font-size: 13px; color: {TEXT};")
                row.addWidget(kl)
                row.addSpacing(10)
                row.addWidget(wl, 1)
                lay.addLayout(row)
        lay.addStretch(1)
        return page

    # ---------- settings ----------
    def build_settings(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 14, 14, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        t = QLabel("Settings")
        t.setObjectName("title")
        head.addWidget(t, 1)
        head.addWidget(self.icon_button("close", "Back (Esc)", self.on_escape))
        lay.addLayout(head)

        def section(name):
            g = QLabel(name.upper())
            g.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; padding-top: 12px;")
            lay.addWidget(g)

        def line(label, widget, hint=""):
            row = QHBoxLayout()
            v = QVBoxLayout()
            v.setSpacing(1)
            l = QLabel(label)
            l.setStyleSheet(f"font-size: 13px; color: {TEXT};")
            v.addWidget(l)
            if hint:
                h = QLabel(hint)
                h.setStyleSheet(f"font-size: 11px; color: {MUTED};")
                v.addWidget(h)
            row.addLayout(v, 1)
            row.addWidget(widget)
            lay.addLayout(row)

        def pills(options, current, on_pick):
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(4)
            btns = []
            for name, val in options:
                b = QPushButton(name)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                b.val = val
                btns.append(b)
                h.addWidget(b)

            def paint(cur):
                for b in btns:
                    on = b.val == cur
                    b.setStyleSheet(f"QPushButton {{ background: {ACCENT if on else CARD}; color: {'#FFFFFF' if on else TEXT};"
                                    f" border: 1px solid {ACCENT if on else LINE}; border-radius: 8px; padding: 5px 10px; font-size: 12px; }}")
            for b in btns:
                b.clicked.connect(lambda _c, b=b: (on_pick(b.val), paint(b.val)))
            w.repaint_pills = paint
            paint(current)
            return w

        section("Global shortcuts")
        self.key_open = KeyCapture()
        self.key_rec = KeyCapture()
        line("Open Morten's panel", self.key_open, "From anywhere, even in other apps")
        line("Voice reply", self.key_rec, "Opens the top agent and starts recording; press again to stop")
        self.key_msg = QLabel("")
        self.key_msg.setWordWrap(True)
        self.key_msg.setStyleSheet(f"font-size: 12px; color: {ALERT};")
        lay.addWidget(self.key_msg)
        for cap, action in ((self.key_open, "open"), (self.key_rec, "record")):
            cap.captured.connect(lambda accel, a=action: self.set_global_key(a, accel))
            cap.started.connect(self.pause_global_keys)
            cap.ended.connect(self.resume_global_keys)

        section("Reading")
        self.size_pills = pills(self.TEXT_SIZES, 15, self.set_text_size)
        line("Text size", self.size_pills, "Also: + and − in the panel")

        self.vim_pills = pills([("On", True), ("Off", False)], True, self.set_vim)
        line("Vim keys in the reply box", self.vim_pills, "Esc = normal mode (hjkl w b dd cw …), i = type")

        self.open_pills = pills([("Claude app", "claude"), ("Herdr", "herdr")], "claude", self.set_open_in)
        line("Open sessions in", self.open_pills, "When a session is in both; otherwise whichever has it")

        section("Morten")
        self.scale_pills = pills([("2x", 2), ("3x", 3), ("4x", 4), ("5x", 5)], 3, lambda v: self.pet and self.pet.set_scale(v))
        line("Size on screen", self.scale_pills)
        self.sound_pills = pills([("On", False), ("Off", True)], False, lambda v: self.pet and self.pet.set_muted(v))
        line("Sounds", self.sound_pills, "Chime when an agent finishes or needs you")
        lay.addStretch(1)
        foot = QLabel(f"Log: {plat.LOG}")
        foot.setStyleSheet(f"font-size: 11px; color: {MUTED};")
        lay.addWidget(foot)
        return page

    def show_settings(self):
        import keys
        if self.stack.currentIndex() not in (2, 3):
            self.help_from = self.stack.currentIndex()
        self.key_open.show_accel(keys.get("open"))
        self.key_rec.show_accel(keys.get("record"))
        self.key_msg.setText("")
        self.size_pills.repaint_pills(self.text_px)
        self.vim_pills.repaint_pills(self.vim.enabled)
        self.open_pills.repaint_pills(self.cfg.get("open_in", "claude"))
        if self.pet is not None:
            self.scale_pills.repaint_pills(self.pet.scale)
            self.sound_pills.repaint_pills(self.pet.muted)
        self.stack.setCurrentIndex(3)
        self.setFocus()

    def open_settings(self, pet):
        if not self.isVisible():
            self.open_near(pet)
        self.show_settings()

    def pause_global_keys(self):
        import keys
        self.paused_keys = {a: keys.get(a) for a in keys.ACTIONS}
        for a in keys.ACTIONS:
            keys.set(a, "")

    def resume_global_keys(self):
        import keys
        for a, accel in getattr(self, "paused_keys", {}).items():
            keys.set(a, accel)
        self.paused_keys = {}

    def set_global_key(self, action, accel):
        import keys
        if accel:
            who = keys.conflict(accel, skip_action=action)
            if who:
                self.key_msg.setText(f"{keys.pretty(accel)} is already used by: {who}. Pick another.")
                QTimer.singleShot(0, self.show_settings_keys)
                return
        self.paused_keys[action] = accel   # applied when capture ends
        QTimer.singleShot(0, self.show_settings_keys)
        self.key_msg.setText("")
        self.toast(f"Shortcut set: {keys.pretty(accel)}" if accel else "Shortcut removed")

    def show_settings_keys(self):
        import keys
        self.key_open.show_accel(keys.get("open"))
        self.key_rec.show_accel(keys.get("record"))

    # ---------- rename ----------
    def start_rename(self, x=None):
        x = x or self.current
        if not x or not x.get("terminal"):
            return
        self.renaming = x
        if self.stack.currentIndex() != 1:
            self.open_detail(x, x.get("kind") or "done") if x is not self.current else None
        self.rename_edit.setText(x["where"].split(" / ")[0])
        self.title.hide()
        self.rename_edit.show()
        self.rename_edit.setFocus()
        self.rename_edit.selectAll()

    def end_rename(self):
        self.rename_edit.hide()
        self.title.show()
        self.setFocus()

    def commit_rename(self):
        x, name = self.renaming, self.rename_edit.text().strip()
        self.end_rename()
        if not name or name == x["where"].split(" / ")[0]:
            return
        tail = x["where"].split(" / ")[1] if " / " in x["where"] else ""
        x["where"] = name + (f" / {tail}" if tail else "")
        self.title.setText(x["where"])

        def work():
            err = herdr_rename(x["terminal"], name)
            _DETAIL_CACHE.pop(x["terminal"], None)
            self.renamed.emit(err)
        threading.Thread(target=work, daemon=True).start()

    def on_renamed(self, err):
        self.say(f"Rename failed: {err}" if err else "Renamed  ✓")
        self.fetch_agents()

    # ---------- new agent ----------
    def build_new(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(18, 14, 14, 14)
        lay.setSpacing(8)
        head = QHBoxLayout()
        t = QLabel("New agent")
        t.setObjectName("title")
        head.addWidget(t, 1)
        head.addWidget(self.icon_button("close", "Back (Esc)", self.on_escape))
        lay.addLayout(head)

        def label(txt):
            l = QLabel(txt.upper())
            l.setStyleSheet(f"color: {MUTED}; font-size: 11px; font-weight: 600; letter-spacing: 1px; padding-top: 8px;")
            lay.addWidget(l)

        label("Machine")
        self.new_machines = QHBoxLayout()
        self.new_machines.setSpacing(4)
        self.new_machines.addStretch(1)
        lay.addLayout(self.new_machines)
        label("Folder")
        self.new_folder = QLineEdit()
        self.new_folder.setPlaceholderText("~ (home), or pick a recent one below")
        lay.addWidget(self.new_folder)
        self.new_recent = QHBoxLayout()
        self.new_recent.setSpacing(4)
        self.new_recent.addStretch(1)
        lay.addLayout(self.new_recent)
        label("Name")
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText("Optional: e.g. landing page")
        lay.addWidget(self.new_name)
        label("First message")
        self.new_task = QTextEdit()
        self.new_task.setAcceptRichText(False)
        self.new_task.setPlaceholderText("What should it do? (optional)  Ctrl+Enter starts it")
        self.new_task.setStyleSheet(f"QTextEdit {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 10px; padding: 6px; font-size: {getattr(self, 'text_px', 15)}px; }}")
        lay.addWidget(self.new_task, 1)
        row = QHBoxLayout()
        self.new_msg = QLabel("")
        self.new_msg.setObjectName("meta")
        row.addWidget(self.new_msg, 1)
        go = QPushButton("Start agent")
        go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.setStyleSheet(f"QPushButton {{ background: {ACCENT}; color: white; border: none; border-radius: 9px;"
                         f" padding: 8px 16px; font-weight: 600; font-size: 13px; }} QPushButton:disabled {{ background: {LINE}; }}")
        go.clicked.connect(self.start_new)
        self.new_go = go
        row.addWidget(go)
        lay.addLayout(row)
        self.new_machine = ""
        self.new_task.installEventFilter(self)
        return page

    def show_new(self):
        if self.stack.currentIndex() in (0, 1):
            self.help_from = self.stack.currentIndex()
        self.new_msg.setText("")
        self.stack.setCurrentIndex(4)
        self.new_name.setFocus()
        threading.Thread(target=lambda: self.folders_ready.emit(herdr_folders()), daemon=True).start()
        self.fill_new_machines()

    def fill_new_machines(self):
        import machines as _m
        while self.new_machines.count() > 1:
            w = self.new_machines.takeAt(0).widget()
            if w:
                w.hide(); w.deleteLater()
        opts = [("This PC", "")] + [(m["name"], m["name"]) for m in _m.machines(HC) if m.get("state") == "connected"]
        for n, (label, val) in enumerate(opts):
            b = QPushButton(label)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            on = val == self.new_machine
            b.setStyleSheet(f"QPushButton {{ background: {ACCENT if on else CARD}; color: {'white' if on else TEXT};"
                            f" border: 1px solid {ACCENT if on else LINE}; border-radius: 8px; padding: 5px 12px; font-size: 12px; }}")
            b.clicked.connect(lambda _c, v=val: (setattr(self, "new_machine", v), self.fill_new_machines(),
                                                 self.on_folders(getattr(self, "folders", {}))))
            self.new_machines.insertWidget(n, b)

    def on_folders(self, folders):
        self.folders = folders
        while self.new_recent.count() > 1:
            w = self.new_recent.takeAt(0).widget()
            if w:
                w.hide(); w.deleteLater()
        home = "/Users/" if self.new_machine else "/home/"
        recent = [f for f in folders.get(self.new_machine, []) if f.rstrip("/").count("/") > 2][:5]
        for n, f in enumerate(recent):
            short = f.split("/")[-1] or f
            b = QPushButton(short)
            b.setToolTip(f)
            b.setObjectName("pill")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _c, f=f: self.new_folder.setText(f))
            self.new_recent.insertWidget(n, b)

    def start_new(self):
        name, folder = self.new_name.text().strip(), self.new_folder.text().strip()
        task, machine = self.new_task.toPlainText().strip(), self.new_machine
        if folder.startswith("~"):
            folder = ""  if folder in ("~", "~/") else folder   # Herdr starts in home by default
        self.new_go.setEnabled(False)
        self.new_msg.setText("Starting…")

        def work():
            self.new_done.emit(herdr_new(name, folder, machine, task), name or (folder.split("/")[-1] if folder else "new agent"))
        threading.Thread(target=work, daemon=True).start()

    def on_new_done(self, err, label):
        self.new_go.setEnabled(True)
        if err:
            self.new_msg.setText(f"Couldn't start it: {err}")
            return
        self.new_name.clear()
        self.new_task.clear()
        self.stack.setCurrentIndex(0)
        self.render_overview(force=True)
        self.toast(f"Started {label}  ✓")
        self.setFocus()
        QTimer.singleShot(1500, self.fetch_agents)

    def on_vim_mode(self, m):
        self.vim_lbl.setText(m)
        self.vim_lbl.setVisible(bool(m) and m != "INSERT")
        col = "#E8B04B" if m.startswith("VISUAL") else ACCENT
        self.vim_lbl.setStyleSheet(f"font-family: 'Fira Mono', 'Cascadia Mono', Consolas, monospace; font-size: 10px; font-weight: 700;"
                                   f" color: {BG}; background: {col}; border-radius: 4px; padding: 1px 5px;")

    def set_open_in(self, where):
        self.cfg["open_in"] = where
        try:
            PANEL_CFG.parent.mkdir(parents=True, exist_ok=True)
            PANEL_CFG.write_text(json.dumps(self.cfg))
        except Exception:
            pass
        if self.current:
            target = self.open_target(self.current)
            self.open_btn.setText("Open in Claude" if target == "claude" else "Open in Herdr")

    def set_vim(self, on):
        self.vim.enabled = on
        self.cfg["vim"] = on
        self.vim.set_mode("INSERT")
        try:
            PANEL_CFG.write_text(json.dumps(self.cfg))
        except Exception:
            pass

    # ---------- global voice reply ----------
    def global_record(self, pet):
        if not self.isVisible():
            self.open_near(pet)
        if self.stack.currentIndex() == 1 and self.current and self.current.get("terminal"):
            return self.toggle_rec()
        if self.stack.currentIndex() != 0:
            self.show_overview()
        if not self.rows:
            self.render_overview(force=True)
        if not self.rows:
            return self.toast("No agent to talk to yet.")
        self.rows[self.sel].click()
        QTimer.singleShot(150, lambda: (self.current and self.current.get("terminal") and not self.recording
                                        and self.toggle_rec()))

    def show_help(self):
        if self.stack.currentIndex() != 2:
            self.help_from = self.stack.currentIndex()
        self.stack.setCurrentIndex(2)
        self.setFocus()

    # ---------- resizing (any edge of the window, or the corner grip) ----------
    def paint_grip(self, g):
        p = QPainter(g)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#5A5A62"))
        for dx, dy in ((12, 4), (8, 8), (12, 8), (4, 12), (8, 12), (12, 12)):
            p.drawEllipse(QPointF(dx, dy), 1.2, 1.2)

    def _edges(self, pos):
        m, c, w, h = 22, 48, self.width(), self.height()   # edge band, and a generous corner zone
        x, y = pos.x(), pos.y()
        ed = Qt.Edge(0)
        if x < m: ed |= Qt.Edge.LeftEdge
        if x > w - m: ed |= Qt.Edge.RightEdge
        if y < m: ed |= Qt.Edge.TopEdge
        if y > h - m: ed |= Qt.Edge.BottomEdge
        if ed in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):       # near a corner on the side: take the corner
            if y < c: ed |= Qt.Edge.TopEdge
            elif y > h - c: ed |= Qt.Edge.BottomEdge
        elif ed in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            if x < c: ed |= Qt.Edge.LeftEdge
            elif x > w - c: ed |= Qt.Edge.RightEdge
        return ed

    def mousePressEvent(self, e):
        ed = self._edges(e.position().toPoint())
        if ed != Qt.Edge(0) and self.windowHandle():
            self.windowHandle().startSystemResize(ed)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        ed = self._edges(e.position().toPoint())
        L, R, T, B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        cur = {L: Qt.CursorShape.SizeHorCursor, R: Qt.CursorShape.SizeHorCursor, T: Qt.CursorShape.SizeVerCursor,
               B: Qt.CursorShape.SizeVerCursor, L | T: Qt.CursorShape.SizeFDiagCursor, R | B: Qt.CursorShape.SizeFDiagCursor,
               R | T: Qt.CursorShape.SizeBDiagCursor, L | B: Qt.CursorShape.SizeBDiagCursor}.get(ed)
        if cur:
            self.setCursor(cur)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(e)

    # ---------- placement ----------
    def open_near(self, pet):
        screen = pet.screen().availableGeometry()
        g = pet.frameGeometry()
        x = g.left() - self.width() + 10
        if x < screen.left():
            x = g.right() - 10
        y = min(max(screen.top(), g.bottom() - self.height() + 18), screen.bottom() - self.height())
        self.move(x, y)
        self.show_overview()
        self.show()
        self.raise_()
        self.activateWindow()
        if self.windowHandle():
            self.windowHandle().requestActivate()
        self.setFocus()
        QTimer.singleShot(200, self.force_focus)   # GNOME may refuse focus to a tool window: insist
        self.poll.start(3000)
        self.fetch_machines()
        self.mach_timer.start(3000)
        self.fetch_usage()
        self.usage_timer.start(60000)

    def force_focus(self):
        if self.windowHandle():
            self.windowHandle().requestActivate()
        plat.mac_activate()
        if self.isVisible() and not self.isActiveWindow():
            plat.win_activate(self)
        if self.isVisible() and not self.isActiveWindow() and shutil.which("xdotool"):
            subprocess.run(["xdotool", "windowactivate", str(int(self.winId()))], capture_output=True, timeout=2)
        self.setFocus()

    def changeEvent(self, e):
        from PyQt6.QtCore import QEvent
        super().changeEvent(e)   # stays open when you click elsewhere: close with Esc, × or Ctrl+Alt+M

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.isVisible():
            try:
                PANEL_CFG.parent.mkdir(parents=True, exist_ok=True)
                self.cfg["size"] = [self.width(), self.height()]
                PANEL_CFG.write_text(json.dumps(self.cfg))
            except Exception:
                pass

    def hideEvent(self, e):
        self.hide_tip()
        self.poll.stop()
        self.mach_timer.stop()
        self.usage_timer.stop()
        self.save_draft()
        super().hideEvent(e)
