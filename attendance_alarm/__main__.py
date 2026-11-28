"""Entry point.

    python3 run.py              start the tray app
    python3 run.py --check      read today's entry once and print it (no GUI)
    python3 run.py --reset      forget today's alarm so the next start reads it again
"""
from __future__ import annotations

import argparse
import sys

from .config import Config, DayState, config_dir, get_password


def check() -> int:
    from .parsing import find_first_entry, today_jalali
    from .api import fetch_rows

    cfg = Config.load()
    if not cfg.username:
        print("نام کاربری تنظیم نشده؛ اول برنامه را اجرا کن و تنظیمات را پر کن.")
        return 1
    rows = fetch_rows(cfg, get_password(cfg))
    for r in rows:
        print(" | ".join(r))
    tj = today_jalali()
    entry = find_first_entry(rows, tj)
    print(f"\nامروز {tj[0]}/{tj[1]:02d}/{tj[2]:02d} — اولین ورود: {entry or 'ثبت نشده'}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="attendance-alarm")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.check:
        return check()
    if args.reset:
        DayState().save()
        print("آلارم امروز پاک شد.")
        return 0

    import os

    # Wayland does not allow "always on top" windows; XWayland does.
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    from PySide6.QtCore import QLockFile, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

    from .app import TITLE, Controller

    app = QApplication(sys.argv)
    app.setApplicationName("attendance-alarm")
    app.setQuitOnLastWindowClosed(False)
    app.setLayoutDirection(Qt.RightToLeft)

    lock = QLockFile(str(config_dir() / "app.lock"))
    if not lock.tryLock(100):
        print("برنامه از قبل در حال اجراست.")
        return 0

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, TITLE, "System tray در دسترس نیست؛ آلارم کار می‌کند ولی "
                                         "آیکون نمایش داده نمی‌شود.")
    ctl = Controller(Config.load())
    ctl.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
