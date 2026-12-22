"""Slash commands for the reply box: Claude Code's built-ins plus every skill and
command the agent can see (yours, the project's, and enabled plugins').

The scan runs as a small Python script, locally or on a remote machine through
`hc exec`, so a Mac agent gets the Mac's skills.
"""
import json
import subprocess
import sys
import time

BUILTIN = [
    ("clear", "Start a fresh conversation"),
    ("compact", "Summarize the conversation to free up context"),
    ("context", "Show what's using the context window"),
    ("model", "Switch the model"),
    ("usage", "Show plan usage and limits"),
    ("cost", "Show token usage for this session"),
    ("review", "Review a pull request"),
    ("init", "Write a CLAUDE.md for this project"),
    ("memory", "Edit memory files"),
    ("resume", "Resume an earlier conversation"),
    ("rewind", "Go back to an earlier point"),
    ("agents", "Manage subagents"),
    ("mcp", "Manage MCP servers"),
    ("hooks", "Manage hooks"),
    ("permissions", "Manage tool permissions"),
    ("config", "Open settings"),
    ("status", "Show version, model and account"),
    ("add-dir", "Add another working folder"),
    ("export", "Export the conversation"),
    ("help", "Show help"),
]

SCAN = r'''
import json, os, sys, glob
cwd = sys.argv[1] if len(sys.argv) > 1 else ""
home = os.path.expanduser("~")
out, seen = [], set()

def meta(path):
    name, desc = "", ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(6000)
    except Exception:
        return name, desc
    if text.startswith("---"):
        for line in text.split("\n")[1:]:
            if line.strip() == "---":
                break
            k, _, v = line.partition(":")
            v = v.strip().strip('"').strip("'")
            if k.strip() == "name":
                name = v
            elif k.strip() == "description" and v not in ("|", ">", ">-", "|-"):
                desc = v
    if not desc:
        for line in text.split("\n"):
            l = line.strip()
            if l and not l.startswith(("---", "#", "name:", "description:")):
                desc = l
                break
    return name, desc

def add(name, desc, kind):
    if name and name not in seen:
        seen.add(name)
        out.append({"name": name, "desc": " ".join(desc.split())[:160], "kind": kind})

def skills(root, kind, prefix=""):
    for p in sorted(glob.glob(os.path.join(root, "*", "SKILL.md")) + glob.glob(os.path.join(root, "synced", "*", "*", "SKILL.md"))):
        n, d = meta(p)
        add(prefix + (n or os.path.basename(os.path.dirname(p))), d, kind)

def commands(root, kind, prefix=""):
    for p in sorted(glob.glob(os.path.join(root, "**", "*.md"), recursive=True)):
        rel = os.path.relpath(p, root)[:-3].replace(os.sep, ":")
        add(prefix + rel, meta(p)[1], kind)

# the project (and its parents up to home)
d = cwd
while d and d.startswith(home) and d != home:
    skills(os.path.join(d, ".claude", "skills"), "project")
    commands(os.path.join(d, ".claude", "commands"), "project")
    d = os.path.dirname(d)
skills(os.path.join(home, ".claude", "skills"), "skill")
commands(os.path.join(home, ".claude", "commands"), "command")
try:
    enabled = json.load(open(os.path.join(home, ".claude", "settings.json"))).get("enabledPlugins", {})
    inst = json.load(open(os.path.join(home, ".claude", "plugins", "installed_plugins.json"))).get("plugins", {})
except Exception:
    enabled, inst = {}, {}
for key, on in enabled.items():
    if not on or key not in inst or not inst[key]:
        continue
    path, plug = inst[key][0].get("installPath", ""), key.split("@")[0]
    skills(os.path.join(path, "skills"), "plugin", plug + ":")
    commands(os.path.join(path, "commands"), "plugin", plug + ":")
print(json.dumps(out))
'''

_cache = {}  # (machine, cwd) -> (time, list)
TTL = 300


def scan(hc, machine, cwd):
    """[{name, desc, kind}]: built-ins last. machine '' = this computer."""
    key = (machine, cwd)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    try:
        if machine:
            cmd = [hc, "exec", "-i", "--on", machine, "python3", "-", cwd]
        else:
            cmd = [sys.executable, "-", cwd]
        r = subprocess.run(cmd, input=SCAN, capture_output=True, text=True, timeout=20)
        found = json.loads(r.stdout or "[]")
    except Exception:
        found = []
    names = {f["name"] for f in found}
    found += [{"name": n, "desc": d, "kind": "built-in"} for n, d in BUILTIN if n not in names]
    _cache[key] = (time.time(), found)
    return found


def match(items, query):
    """Prefix matches first, then anywhere in the name, then in the description."""
    q = query.lower()
    if not q:
        return items
    a = [i for i in items if i["name"].lower().startswith(q)]
    b = [i for i in items if i not in a and q in i["name"].lower()]
    c = [i for i in items if i not in a and i not in b and q in i["desc"].lower()]
    return a + b + c
