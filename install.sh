#!/usr/bin/env bash
# Install on Ubuntu 22.04: system packages and a virtualenv.
set -euo pipefail
cd "$(dirname "$0")"

echo "==> System packages (sudo)"
sudo apt-get update -qq
# libxcb-cursor0: needed by Qt 6.5+ | libnotify-bin: notify-send | pulseaudio-utils: paplay
sudo apt-get install -y python3-venv libxcb-cursor0 libnotify-bin pulseaudio-utils

echo "==> Python virtualenv"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "==> Adding the launcher to the application list"
.venv/bin/python run.py --install-desktop

echo
echo "Done. Find it in Show Applications as \"Attendance Alarm\", or start it with:"
echo "  .venv/bin/python run.py"
echo "Test reading once:     .venv/bin/python run.py --check"
