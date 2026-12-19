"""The few things that differ between Linux and macOS, in one place."""
import os
import shutil
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
LOG = os.path.expanduser("~/.morten/morten.log") if IS_MAC else f"/tmp/morten-{os.environ.get('USER', '')}.log"


def runtime_dir():
    """Per-user folder for the socket and small state files (same rule as bin/pet-notify)."""
    d = os.environ.get("XDG_RUNTIME_DIR") or (os.path.expanduser("~/.morten") if IS_MAC else "/tmp")
    os.makedirs(d, exist_ok=True)
    return d


def play(path):
    """Play a sound file without waiting for it."""
    cmd = ["afplay", str(path)] if IS_MAC else ["paplay", str(path)]
    if shutil.which(cmd[0]):
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_file(path):
    subprocess.Popen(["open" if IS_MAC else "xdg-open", str(path)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def raise_app(name):
    """Bring another app's window to the front (used for 'Open in Herdr')."""
    if IS_MAC:
        subprocess.run(["open", "-a", name], capture_output=True, timeout=3)
    elif shutil.which("wmctrl"):
        subprocess.run(["wmctrl", "-x", "-a", name.lower()], capture_output=True, timeout=2)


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
