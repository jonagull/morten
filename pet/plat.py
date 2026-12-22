"""The few things that differ between Linux, macOS and Windows, in one place."""
import os
import shutil
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
IS_LINUX = not (IS_MAC or IS_WIN)
# macOS and Windows catch Morten's shortcuts in his own key listener; Linux hands them to GNOME.
OWN_HOTKEYS = IS_MAC or IS_WIN
LOG = os.path.normpath(os.path.expanduser("~/.morten/morten.log")) if not IS_LINUX else f"/tmp/morten-{os.environ.get('USER', '')}.log"
# Windows has no Unix sockets for the hook to reach, so the pet listens on a named pipe.
PIPE = f"morten-desktop-pet-{os.environ.get('USERNAME', '')}"


def runtime_dir():
    """Per-user folder for the socket and small state files (same rule as bin/pet-notify)."""
    d = os.environ.get("XDG_RUNTIME_DIR") or (os.path.expanduser("~/.morten") if not IS_LINUX else "/tmp")
    os.makedirs(d, exist_ok=True)
    return d


def play(path):
    """Play a sound file without waiting for it."""
    if IS_WIN:
        import winsound
        try:
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass
        return
    cmd = ["afplay", str(path)] if IS_MAC else ["paplay", str(path)]
    if shutil.which(cmd[0]):
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_file(path):
    if IS_WIN:
        os.startfile(str(path))
        return
    subprocess.Popen(["open" if IS_MAC else "xdg-open", str(path)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def raise_app(name):
    """Bring another app's window to the front (used for 'Open in Herdr')."""
    if IS_MAC:
        subprocess.run(["open", "-a", name], capture_output=True, timeout=3)
    elif IS_LINUX and shutil.which("wmctrl"):
        subprocess.run(["wmctrl", "-x", "-a", name.lower()], capture_output=True, timeout=2)


def win_activate(widget):
    """Windows refuses focus to a background app; borrowing the foreground thread's input lets the panel take it."""
    if not IS_WIN:
        return False
    try:
        import ctypes
        u = ctypes.windll.user32
        hwnd = int(widget.winId())
        fg = u.GetForegroundWindow()
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        other = u.GetWindowThreadProcessId(fg, None)
        if other and other != me:
            u.AttachThreadInput(other, me, True)
        u.BringWindowToTop(hwnd)
        u.SetForegroundWindow(hwnd)
        if other and other != me:
            u.AttachThreadInput(other, me, False)
        return True
    except Exception:
        return False


def redirect_output():
    """pythonw has no console: send print/tracebacks to the log instead of nowhere."""
    if IS_WIN and (sys.stdout is None or sys.stderr is None or "pythonw" in sys.executable.lower()):
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        f = open(LOG, "a", buffering=1, encoding="utf-8", errors="replace")
        sys.stdout = sys.stderr = f
    if IS_WIN:  # no symlinks without Developer Mode; the Whisper cache works anyway
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")


def hide_child_consoles():
    """Without this every hc/claude/python call from the windowless pet flashes a console window."""
    if not IS_WIN:
        return
    orig = subprocess.Popen.__init__

    def init(self, *a, **kw):
        kw["creationflags"] = kw.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        orig(self, *a, **kw)
    subprocess.Popen.__init__ = init


# ---------- macOS window tweaks through the Objective-C runtime (no extra packages) ----------
_objc = None


def _rt():
    global _objc
    if _objc is None:
        import ctypes
        import ctypes.util
        lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        lib.objc_getClass.restype = ctypes.c_void_p
        lib.objc_getClass.argtypes = [ctypes.c_char_p]
        lib.sel_registerName.restype = ctypes.c_void_p
        lib.sel_registerName.argtypes = [ctypes.c_char_p]
        _objc = (ctypes, lib)
    return _objc


def _send(obj, sel, *args, restype=None):
    ctypes, lib = _rt()
    f = lib.objc_msgSend
    f.restype = restype or ctypes.c_void_p
    f.argtypes = [ctypes.c_void_p, ctypes.c_void_p] + [type(a) for a in args]
    return f(obj, lib.sel_registerName(sel), *args)


def mac_accessory_app():
    """No Dock icon and no menu bar: Morten is a floating pet, not a normal app."""
    if not IS_MAC:
        return
    try:
        ctypes, lib = _rt()
        app = _send(lib.objc_getClass(b"NSApplication"), b"sharedApplication")
        _send(app, b"setActivationPolicy:", ctypes.c_long(1))  # NSApplicationActivationPolicyAccessory
    except Exception as e:
        print("dock icon tweak failed:", e, file=sys.stderr)


def mac_activate():
    """Give Morten keyboard focus (needed after a global shortcut)."""
    if not IS_MAC:
        return
    try:
        ctypes, lib = _rt()
        app = _send(lib.objc_getClass(b"NSApplication"), b"sharedApplication")
        _send(app, b"activateIgnoringOtherApps:", ctypes.c_bool(True))
    except Exception:
        pass


def mac_float(widget):
    """Keep a window above other apps, on every Space and over full-screen apps."""
    if not IS_MAC:
        return
    try:
        ctypes, _lib = _rt()
        view = ctypes.c_void_p(int(widget.winId()))
        win = _send(view, b"window")
        if not win:
            return
        win = ctypes.c_void_p(win)
        _send(win, b"setLevel:", ctypes.c_long(25))  # NSStatusWindowLevel
        # canJoinAllSpaces (1) | stationary (16) | fullScreenAuxiliary (256)
        _send(win, b"setCollectionBehavior:", ctypes.c_ulong(1 | 16 | 256))
        _send(win, b"setHidesOnDeactivate:", ctypes.c_bool(False))
    except Exception as e:
        print("float tweak failed:", e, file=sys.stderr)
