#!/bin/sh
# Morten installer for macOS and Linux (X11). Run from the cloned folder: ./install.sh
set -e
cd "$(dirname "$0")"
PY=""
# Prefer versions every package has wheels for; Homebrew's folder is checked too.
for p in python3.12 python3.13 python3.11 python3.10 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.13 \
         /opt/homebrew/opt/python@3.12/bin/python3.12 /opt/homebrew/opt/python@3.13/bin/python3.13 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then PY="$p"; break; fi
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
echo "3/3  Adding the morten command"
LINK=""
for d in "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin; do
  case ":$PATH:" in *":$d:"*) [ -w "$d" ] && { LINK="$d/morten"; break; } ;; esac
done
if [ -z "$LINK" ]; then
  mkdir -p "$HOME/.local/bin"; LINK="$HOME/.local/bin/morten"
  echo "     note: add ~/.local/bin to your PATH to use the morten command, e.g.:"
  echo "           echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc"
fi
ln -sf "$PWD/bin/morten" "$LINK"
echo "     $LINK"
bin/morten
if [ "$(uname)" = Darwin ]; then
  cat <<'MSG'

macOS will ask for a few permissions (System Settings > Privacy & Security):
  - Input Monitoring: lets him type along and catch Ctrl+Option+M / Ctrl+Option+R
  - Microphone: voice replies
  - Screen Recording: the screenshot tool
Allow them for the app that started Morten (your terminal), then run: morten restart
MSG
fi
echo "Done. Type 'morten help' for commands. Click Morten, or press Ctrl+Alt+M (Ctrl+Option+M on a Mac)."
