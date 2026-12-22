"""Stats for the other computers Herdr is connected to (hc machine ls), read over Herdr's own link."""
import json
import subprocess

STATS_SH = r'''
if [ "$(uname)" = Darwin ]; then
  n=$(sysctl -n hw.ncpu)
  echo "name=$(scutil --get ComputerName 2>/dev/null)"
  echo "chip=$(sysctl -n machdep.cpu.brand_string)"
  echo "cpu=$(ps -A -o %cpu= | awk -v n=$n '{s+=$1} END {printf "%d", s/n}')"
  echo "mem=$(memory_pressure 2>/dev/null | awk -F': ' '/free percentage/{gsub("%","",$2); print 100-$2}')"
  b=$(pmset -g batt)
  echo "batt=$(echo "$b" | grep -o '[0-9]*%' | head -1 | tr -d %)"
  echo "charging=$(echo "$b" | grep -q 'AC Power' && echo 1 || echo 0)"
  t=$HOME/.morten/therm
  if [ ! -x "$t" ]; then
    mkdir -p "$HOME/.morten"
    printf 'import Foundation\nprint(ProcessInfo.processInfo.thermalState.rawValue)\n' > "$HOME/.morten/therm.swift"
    swiftc -O "$HOME/.morten/therm.swift" -o "$t" >/dev/null 2>&1
  fi
  echo "heat=$("$t" 2>/dev/null)"
  echo "gpu=$(ioreg -r -d 1 -c IOAccelerator | grep -o '"Device Utilization %"=[0-9]*' | head -1 | cut -d= -f2)"
  w=$(ioreg -rn AppleSmartBattery | grep -o '"SystemLoad"=[0-9]*' | head -1 | cut -d= -f2)
  [ -n "$w" ] && echo "watts=$((w / 1000))"
  echo "gpuname=$(system_profiler SPDisplaysDataType 2>/dev/null | awk -F': ' '/Total Number of Cores/{print $2 " GPU cores"; exit}')"
else
  n=$(nproc)
  echo "name=$(hostname)"
  echo "chip=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ //')"
  echo "cpu=$(awk -v n=$n '{printf "%d", $1/n*100}' /proc/loadavg)"
  echo "mem=$(awk '/MemTotal/{t=$2}/MemAvailable/{a=$2} END {printf "%d", (t-a)/t*100}' /proc/meminfo)"
  b=$(cat /sys/class/power_supply/BAT*/capacity 2>/dev/null | head -1); echo "batt=$b"
  echo "charging=$(cat /sys/class/power_supply/A*/online 2>/dev/null | head -1)"
  m=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)
  [ -n "$m" ] && echo "temp=$((m/1000))"
fi
'''


def machines(hc):
    try:
        out = subprocess.run([hc, "machine", "ls", "--json"], capture_output=True, text=True, timeout=4).stdout
        return json.loads(out).get("machines", [])
    except Exception:
        return []


def stats(hc, name):
    """{name, chip, cpu, mem, batt, charging, heat|temp} as strings, or {} if unreachable."""
    try:
        r = subprocess.run([hc, "exec", "-i", "--on", name, "sh"], input=STATS_SH,
                           capture_output=True, text=True, timeout=20)
    except Exception:
        return {}
    d = {}
    for line in r.stdout.splitlines():
        k, _, v = line.partition("=")
        if k and v.strip():
            d[k.strip()] = v.strip()
    return d


def all_stats(hc):
    out = [local_stats()]
    for m in machines(hc):
        s = stats(hc, m["name"]) if m.get("state") == "connected" else {}
        out.append({"machine": m["name"], "state": m.get("state", ""), **s})
    return out


# ---------- this computer (read directly, no Herdr) ----------
import os
import shutil
import socket
import sys
_prev = {}


def _cpu_pct():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:]]
    idle, total = v[3] + v[4], sum(v)
    pi, pt = _prev.get("cpu", (idle, total))
    _prev["cpu"] = (idle, total)
    return 0 if total == pt else round(100 * (1 - (idle - pi) / (total - pt)))


def _cpu_temp():
    base = "/sys/class/hwmon"
    try:
        for h in os.listdir(base):
            with open(f"{base}/{h}/name") as f:
                if f.read().strip() in ("coretemp", "k10temp", "zenpower"):
                    with open(f"{base}/{h}/temp1_input") as t:
                        return int(t.read()) // 1000
    except Exception:
        pass
    return None


def _win_stats(d):
    import ctypes
    import platform

    class MEM(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                    ("tp", "ap", "tf", "af", "tv", "av", "ae")]
    m = MEM()
    m.len = ctypes.sizeof(MEM)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        d["mem"] = str(m.load)
    i, k, u = (ctypes.c_ulonglong() for _ in range(3))
    if ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i), ctypes.byref(k), ctypes.byref(u)):
        idle, total = i.value, k.value + u.value   # kernel time already includes idle
        pi, pt = _prev.get("cpu", (idle, total))
        _prev["cpu"] = (idle, total)
        d["cpu"] = str(0 if total == pt else round(100 * (1 - (idle - pi) / (total - pt))))
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            d["chip"] = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except Exception:
        d["chip"] = platform.processor()


def _linux_stats(d):
    d["cpu"] = str(_cpu_pct())
    with open("/proc/cpuinfo") as f:
        d["chip"] = next((l.split(":", 1)[1].strip() for l in f if l.startswith("model name")), "")
    mi = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo") if l.split()[1].isdigit()}
    d["mem"] = str(round(100 * (1 - mi["MemAvailable"] / mi["MemTotal"])))
    t = _cpu_temp()
    if t is not None:
        d["temp"] = str(t)


def local_stats():
    if sys.platform == "darwin":
        d = {"machine": "this Mac", "state": "connected", "local": True}
        try:
            r = subprocess.run(["sh"], input=STATS_SH, capture_output=True, text=True, timeout=15)
            for line in r.stdout.splitlines():
                k, _, v = line.partition("=")
                if k and v.strip():
                    d[k.strip()] = v.strip()
        except Exception:
            pass
        return d
    d = {"machine": "this PC", "state": "connected", "local": True, "name": socket.gethostname()}
    try:
        if sys.platform == "win32":
            _win_stats(d)
        else:
            _linux_stats(d)
    except Exception:
        pass
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            out = subprocess.run([smi, "--query-gpu=name,utilization.gpu,power.draw,temperature.gpu",
                                  "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3).stdout
            name, util, watts, gtemp = [x.strip() for x in out.splitlines()[0].split(",")]
            d.update(gpu=util, gpuname=name.replace("NVIDIA GeForce ", ""), watts=str(round(float(watts))),
                     watts_note="GPU", gtemp=gtemp)
        except Exception:
            pass
    return d
