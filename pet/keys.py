"""Morten's global shortcuts.

Linux: stored as GNOME custom keybindings (gsettings), so GNOME runs bin/pet-notify.
macOS: stored in ~/.config/desktop-pet/keys.json and caught by Morten's own key
listener (see app.py), because macOS has no command-line shortcut settings.
Accelerators use the GNOME format everywhere, e.g. '<Control><Alt>m'.
"""
import ast
import builtins
import json
import subprocess
from pathlib import Path

from plat import IS_MAC, OWN_HOTKEYS

KEYS_FILE = Path.home() / ".config" / "desktop-pet" / "keys.json"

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


def _mac_load():
    try:
        return json.loads(KEYS_FILE.read_text())
    except Exception:
        return {}


def _mac_save(d):
    KEYS_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEYS_FILE.write_text(json.dumps(d, indent=2))


def bindings():
    """{accel: event} for the Mac listener."""
    return {acc: ACTIONS[a][2] for a, acc in _mac_load().items() if acc and a in ACTIONS}


def _gs(*args):
    return subprocess.run(["gsettings", *args], capture_output=True, text=True, timeout=5).stdout.strip()


def _list():
    raw = _gs("get", BASE, "custom-keybindings")
    try:
        return list(ast.literal_eval(raw.replace("@as ", "")))
    except Exception:
        return []


def get(action):
    if OWN_HOTKEYS:
        return _mac_load().get(action, "")
    path = ROOT + ACTIONS[action][0] + "/"
    if path not in _list():
        return ""
    return _gs("get", f"{CUSTOM}:{path}", "binding").strip("'")


def set(action, accel):
    """Bind (or with accel='' unbind) an action. Returns '' or an error message."""
    if OWN_HOTKEYS:
        d = _mac_load()
        d[action] = accel
        _mac_save(d)
        return ""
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
    if OWN_HOTKEYS:
        d = _mac_load()
        if not d:
            _mac_save({a: v[3] for a, v in ACTIONS.items()})
        return
    for a, (_n, _l, _e, default) in ACTIONS.items():
        if not get(a) and ROOT + ACTIONS[a][0] + "/" not in _list():
            set(a, default)


def conflict(accel, skip_action=None):
    """Name of whatever already uses this accelerator, or ''."""
    want = accel.lower()
    for a in ACTIONS:
        if a != skip_action and get(a).lower() == want:
            return ACTIONS[a][1]
    if OWN_HOTKEYS:
        return ""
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
    if IS_MAC:  # Qt calls Cmd "Ctrl" and Control "Meta" on macOS
        mods = {"Ctrl": "<Super>", "Meta": "<Control>", "Alt": "<Alt>", "Shift": "<Shift>"}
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
    if IS_MAC:
        names.update({"<Alt>": "Option+", "<Super>": "Cmd+"})
    out = accel
    for k, v in names.items():
        out = out.replace(k, v)
    tail = out.split("+")[-1]
    return out[: len(out) - len(tail)] + (tail.upper() if len(tail) == 1 else tail)


# ---------- macOS: match key presses against the bindings ----------
# ANSI virtual key codes, so Option+letter still matches (Option changes the typed character).
MAC_VK = dict(zip("asdfhgzxcv", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]))
MAC_VK.update({"b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20,
               "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "o": 31, "u": 32, "i": 34,
               "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, "space": 49, "Escape": 53,
               "Return": 36, "Tab": 48, "comma": 43, "period": 47, "slash": 44, "minus": 27})


def parse(accel):
    """'<Control><Alt>m' -> ({'ctrl', 'alt'}, 'm')."""
    mods, rest = builtins.set(), accel  # this module's own set() shadows the builtin
    for tag, m in (("<Control>", "ctrl"), ("<Primary>", "ctrl"), ("<Alt>", "alt"), ("<Shift>", "shift"), ("<Super>", "cmd")):
        if tag in rest:
            mods.add(m)
            rest = rest.replace(tag, "")
    return mods, rest
