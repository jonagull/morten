#!/bin/sh
# Morten installer for macOS and Linux (X11). Run from the cloned folder: ./install.sh
set -e
cd "$(dirname "$0")"
PY=""
for p in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then PY="$p"; break; fi
done
[ -n "$PY" ] || { echo "Morten needs Python 3.9 or newer."; exit 1; }
echo "1/3  Python environment ($($PY --version))"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
if [ "$(uname)" = Linux ] && ! ldconfig -p 2>/dev/null | grep -q libxcb-cursor; then
  echo "     note: Qt needs libxcb-cursor0. Install it with: sudo apt install libxcb-cursor0"
fi
echo "2/3  Connecting Claude Code"
.venv/bin/python bin/morten-setup
echo "3/3  Starting Morten"
bin/morten
if [ "$(uname)" = Darwin ]; then
  cat <<'MSG'

macOS will ask for a few permissions (System Settings > Privacy & Security):
  - Input Monitoring: lets him type along and catch Ctrl+Option+M / Ctrl+Option+R
  - Microphone: voice replies
  - Screen Recording: the screenshot tool
Allow them for the app that started Morten (your terminal), then run: bin/morten stop && bin/morten
MSG
fi
echo "Done. Click Morten, or press Ctrl+Alt+M (Ctrl+Option+M on a Mac)."
