"""Morten's global shortcuts, stored as GNOME custom keybindings (gsettings)."""
import ast
import subprocess
from pathlib import Path

BASE = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = BASE + ".custom-keybinding"
ROOT = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
NOTIFY = str(Path(__file__).resolve().parent.parent / "bin" / "pet-notify")

# id -> (path name, label, event sent to Morten, default accelerator)
ACTIONS = {
    "open": ("morten", "Morten: open agents panel", "open_panel", "<Control><Alt>m"),
    "record": ("morten-record", "Morten: start / stop voice reply", "record", "<Control><Alt>r"),
}
SCHEMAS = ["org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", BASE,
           "org.gnome.mutter.keybindings", "org.gnome.mutter.wayland.keybindings",
           "org.gnome.shell.extensions.pop-shell"]


def _gs(*args):
    return subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5).stdout.strip()


def _list():
    raw = _gs("get", BASE, "custom-keybindings")
    try:
        return list(ast.literal_eval(raw.replace("@as ", "")))
    except Exception:
        return []


def get(action):
    path = ROOT + ACTIONS[action][0] + "/"
    if path not in _list():
        return ""
    return _gs("get", f"{CUSTOM}:{path}", "binding").strip("'")


def set(action, accel):
    """Bind (or with accel='' unbind) an action. Returns '' or an error message."""
    name, label, event, _d = ACTIONS[action]
    path = ROOT + name + "/"
    paths = _list()
    if path not in paths:
        paths.append(path)
        _gs("set", BASE, "custom-keybindings", str(paths))
    _gs("set", f"{CUSTOM}:{path}", "name", label)
    _gs("set", f"{CUSTOM}:{path}", "command", f"{NOTIFY} {event}")
    _gs("set", f"{CUSTOM}:{path}", "binding", accel)
    return ""


def ensure_defaults():
    for a, (_n, _l, _e, default) in ACTIONS.items():
        if not get(a) and ROOT + ACTIONS[a][0] + "/" not in _list():
            set(a, default)


def conflict(accel, skip_action=None):
    """Name of whatever already uses this accelerator, or ''."""
    want = accel.lower()
    for a in ACTIONS:
        if a != skip_action and get(a).lower() == want:
            return ACTIONS[a][1]
    for schema in SCHEMAS:
        for line in _gs("list-recursively", schema).splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and f"'{want}'" in parts[2].lower():
                return f"{parts[1].replace('-', ' ')} ({schema.split('.')[-2]})"
    for p in _list():
        if any(p == ROOT + v[0] + "/" for v in ACTIONS.values()):
            continue
        if _gs("get", f"{CUSTOM}:{p}", "binding").strip("'").lower() == want:
            return _gs("get", f"{CUSTOM}:{p}", "name").strip("'")
    return ""


def from_qt(seq):
    """'Ctrl+Alt+M' (QKeySequence portable text) -> '<Control><Alt>m'."""
    if not seq:
        return ""
    parts = seq.split("+")
    if seq.endswith("++"):
        parts = parts[:-2] + ["plus"]
    mods = {"Ctrl": "<Control>", "Alt": "<Alt>", "Shift": "<Shift>", "Meta": "<Super>"}
    out = "".join(mods[p] for p in parts[:-1] if p in mods)
    key = parts[-1]
    special = {"Esc": "Escape", "Space": "space", "Return": "Return", "Enter": "Return", "Tab": "Tab",
               "Backspace": "BackSpace", "Del": "Delete", "Ins": "Insert", "PgUp": "Page_Up", "PgDown": "Page_Down",
               "Home": "Home", "End": "End", "Left": "Left", "Right": "Right", "Up": "Up", "Down": "Down"}
    key = special.get(key, key.lower() if len(key) == 1 else key)
    return out + key


def pretty(accel):
    """'<Control><Alt>m' -> 'Ctrl+Alt+M'."""
    if not accel:
        return "Not set"
    names = {"<Control>": "Ctrl+", "<Primary>": "Ctrl+", "<Alt>": "Alt+", "<Shift>": "Shift+", "<Super>": "Super+"}
    out = accel
    for k, v in names.items():
        out = out.replace(k, v)
    tail = out.split("+")[-1]
    return out[: len(out) - len(tail)] + (tail.upper() if len(tail) == 1 else tail)
