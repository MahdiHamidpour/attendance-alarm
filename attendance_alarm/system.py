"""Ubuntu integration: autostart, desktop notifications, alarm sound file."""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import sys
import wave
from pathlib import Path

from .config import config_dir

AUTOSTART_FILE = Path.home() / ".config" / "autostart" / "attendance-alarm.desktop"
APP_FILE = Path.home() / ".local" / "share" / "applications" / "attendance-alarm.desktop"
PROJECT_DIR = Path(__file__).resolve().parent.parent
ICON_FILE = PROJECT_DIR / "assets" / "attendance-alarm.svg"


def _desktop_entry(autostart: bool) -> str:
    run = PROJECT_DIR / "run.py"
    text = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Attendance Alarm\n"
        "Name[fa]=آلارم ساعت کاری\n"
        "GenericName=Work hours alarm\n"
        "Comment=آلارم پایان ساعت کاری از روی ورود ثبت‌شده در Web Kart\n"
        "Keywords=alarm;attendance;webkart;آلارم;ساعت کاری;ورود;\n"
        f'Exec="{sys.executable}" "{run}"\n'
        f"Icon={ICON_FILE}\n"
        "Terminal=false\n"
        "Categories=Utility;Clock;\n"
        "StartupNotify=false\n"
    )
    if autostart:
        text += "X-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=15\n"
    return text


def _write_if_changed(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def install_app_entry() -> None:
    """Launcher in the application list (Show Applications)."""
    _write_if_changed(APP_FILE, _desktop_entry(autostart=False))


def set_autostart(enabled: bool) -> None:
    if not enabled:
        AUTOSTART_FILE.unlink(missing_ok=True)
        return
    _write_if_changed(AUTOSTART_FILE, _desktop_entry(autostart=True))


def notify(title: str, body: str, urgent: bool = False, tray=None) -> None:
    """System notification via notify-send; falls back to the tray balloon."""
    if shutil.which("notify-send"):
        cmd = ["notify-send", "-a", "Attendance Alarm", "-i", str(ICON_FILE)]
        if urgent:
            cmd += ["-u", "critical"]
        try:
            subprocess.Popen(cmd + [title, body])
            return
        except OSError:
            pass
    if tray is not None:
        tray.showMessage(title, body)


def alarm_wav() -> Path:
    """Generate a short two-tone beep (once) and return its path."""
    path = config_dir() / "alarm.wav"
    if path.exists():
        return path
    rate = 44100
    frames = bytearray()
    for freq, dur in ((880, 0.18), (0, 0.07), (880, 0.18), (0, 0.07), (1175, 0.3), (0, 0.6)):
        for i in range(int(rate * dur)):
            env = min(1.0, i / 400, (rate * dur - i) / 400)
            v = 0.5 * env * math.sin(2 * math.pi * freq * i / rate) if freq else 0.0
            frames += struct.pack("<h", int(v * 32767))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


class Sound:
    """Plays the alarm with paplay / pw-play / aplay, optionally looping."""

    PLAYERS = ("paplay", "pw-play", "aplay")

    def __init__(self):
        from PySide6.QtCore import QProcess

        self._QProcess = QProcess
        self.player = next((p for p in self.PLAYERS if shutil.which(p)), None)
        self.file = str(alarm_wav())
        self.proc = None
        self.remaining = 0

    def play(self, loops: int | None = None):
        """loops=None -> until stop()."""
        self.stop()
        if not self.player:
            from PySide6.QtWidgets import QApplication

            QApplication.beep()
            return
        self.remaining = -1 if loops is None else loops
        self._next()

    def _next(self, *_):
        if self.remaining == 0:
            return
        if self.remaining > 0:
            self.remaining -= 1
        self.proc = self._QProcess()
        self.proc.finished.connect(self._next)
        self.proc.start(self.player, [self.file])

    def stop(self):
        self.remaining = 0
        if self.proc is not None:
            self.proc.finished.disconnect()
            self.proc.kill()
            self.proc.waitForFinished(1000)
            self.proc = None
