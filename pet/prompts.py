"""Each agent's own prompts, newest last, the same list Claude Code's arrow-up walks through.

Herdr knows each agent's Claude process id. Claude Code writes ~/.claude/sessions/<pid>.json
with that process's session id, and ~/.claude/history.jsonl holds every prompt you typed,
tagged with its session id. The script below runs on the agent's own machine (locally, or
on another machine through `hc exec`), so it reads that machine's files.
"""
import json
import re
import subprocess
import sys
import time

SCRIPT = r'''
import json, os, sys
home = os.path.expanduser("~/.claude")
want = {}
for pid in sys.argv[1:]:
    try:
        with open(os.path.join(home, "sessions", pid + ".json")) as f:
            want[json.load(f)["sessionId"]] = pid
    except Exception:
        pass
out = {pid: [] for pid in sys.argv[1:]}
ts = {}
try:
    with open(os.path.join(home, "history.jsonl"), "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - 4000000))
        lines = f.read().decode("utf-8", "replace").splitlines()
except Exception:
    lines = []
for line in lines:
    try:
        e = json.loads(line)
    except Exception:
        continue
    pid = want.get(e.get("sessionId"))
    if pid and e.get("display"):
        out[pid].append(e["display"])
        ts[pid] = e.get("timestamp") or 0
print(json.dumps({p: {"prompts": v[-40:], "ts": ts.get(p, 0)} for p, v in out.items()}))
'''

_TAGS = re.compile(r"</?hc\b[^>]*>")
_CACHE = {}   # machine -> (time, {pid: [prompts]})
TTL = {"": 4, None: 4}
REMOTE_TTL = 20


def clean(p):
    return _TAGS.sub("", p).strip()


def fetch(hc, machine, pids, force=False):
    """{pid: {"prompts": [prompt, ...], "ts": ms of the last one}} for Claude processes on `machine`
    ("" = this computer)."""
    pids = sorted({str(p) for p in pids if p})
    if not pids:
        return {}
    hit = _CACHE.get(machine)
    ttl = TTL.get(machine, REMOTE_TTL)
    if hit and not force and time.time() - hit[0] < ttl and all(p in hit[1] for p in pids):
        return hit[1]
    cmd = [sys.executable, "-c", SCRIPT, *pids] if not machine else \
        [hc, "exec", "-i", "--on", machine, "python3", "-", *pids]
    try:
        out = subprocess.run(cmd, input=None if not machine else SCRIPT, capture_output=True,
                             text=True, timeout=3 if not machine else 8)
        data = {p: {"prompts": [clean(x) for x in v["prompts"]], "ts": v["ts"]} for p, v in json.loads(out.stdout).items()}
    except Exception:
        return hit[1] if hit else {}
    _CACHE[machine] = (time.time(), data)
    return data
