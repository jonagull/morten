"""Claude Code usage from the transcripts on this PC and on Herdr's machines (last 24 h)."""
import json
import subprocess
import sys
import time

# Runs on each machine (python3, 3.9-safe). Reads only transcripts touched in the last 24 h.
SCAN = r'''
import json, os, time
root = os.path.expanduser("~/.claude/projects")
now = time.time(); since = now - 86400
hours = [0] * 24
tot = dict(input=0, cache_read=0, cache_write=0, output=0, turns=0, tools=0, prompts=0, sessions=0, out_1h=0)
models = {}
seen = set()
for d, _, files in os.walk(root):
    for f in files:
        if not f.endswith(".jsonl"):
            continue
        p = os.path.join(d, f)
        try:
            if os.path.getmtime(p) < since:
                continue
        except OSError:
            continue
        active = False
        with open(p, "rb") as fh:
            for raw in fh:
                if b'"timestamp"' not in raw:
                    continue
                try:
                    e = json.loads(raw)
                except Exception:
                    continue
                ts = e.get("timestamp") or ""
                try:
                    t = time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
                except Exception:
                    continue
                if t < since:
                    continue
                m = e.get("message") or {}
                if e.get("type") == "user" and not e.get("isMeta") and not e.get("isSidechain"):
                    c = m.get("content")
                    if isinstance(c, str) and c.strip() and not c.lstrip().startswith("<"):
                        tot["prompts"] += 1
                if e.get("type") != "assistant":
                    continue
                active = True
                c = m.get("content") or []
                if isinstance(c, list):
                    tot["tools"] += sum(1 for b in c if isinstance(b, dict) and b.get("type") == "tool_use")
                u = m.get("usage")
                key = (m.get("id"), e.get("requestId"))
                if not u or key in seen:
                    continue
                seen.add(key)
                tot["turns"] += 1
                tot["input"] += u.get("input_tokens") or 0
                tot["cache_read"] += u.get("cache_read_input_tokens") or 0
                tot["cache_write"] += u.get("cache_creation_input_tokens") or 0
                out = u.get("output_tokens") or 0
                tot["output"] += out
                h = int((now - t) // 3600)
                if 0 <= h < 24:
                    hours[23 - h] += out
                if now - t < 3600:
                    tot["out_1h"] += out
                mod = (m.get("model") or "?").replace("claude-", "")
                models[mod] = models.get(mod, 0) + 1
        if active:
            tot["sessions"] += 1
tot["hours"] = hours
tot["models"] = models
print(json.dumps(tot))
'''


def scan_local():
    try:
        r = subprocess.run([sys.executable, "-I", "-c", SCAN], capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout)
    except Exception:
        return None


def scan_remote(hc, machine):
    try:
        r = subprocess.run([hc, "exec", "-i", "--on", machine, "python3", "-"], input=SCAN,
                           capture_output=True, text=True, timeout=90)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return None


def combined(hc, machines):
    """{'total': {...}, 'per': {'this PC': {...}, 'mac': {...}}}"""
    per = {}
    local = scan_local()
    if local:
        per["This PC"] = local
    for m in machines:
        if m.get("state") == "connected":
            r = scan_remote(hc, m["name"])
            if r:
                per[m["name"]] = r
    total = {}
    for d in per.values():
        for k, v in d.items():
            if k == "hours":
                total["hours"] = [a + b for a, b in zip(total.get("hours", [0] * 24), v)]
            elif k == "models":
                mm = total.setdefault("models", {})
                for mk, mv in v.items():
                    mm[mk] = mm.get(mk, 0) + mv
            else:
                total[k] = total.get(k, 0) + v
    return {"total": total, "per": per, "at": time.time()}
