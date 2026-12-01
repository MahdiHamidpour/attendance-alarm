"""Entry point.

    python3 run.py              start the tray app
    python3 run.py --check      read today's entry once and print it (no GUI)
    python3 run.py --reset      forget today's alarm so the next start reads it again
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import signal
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


def setup_logging() -> None:
    """Log to ~/.config/attendance-alarm/app.log, including unhandled exceptions."""
    handler = logging.handlers.RotatingFileHandler(
        config_dir() / "app.log", maxBytes=500_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    def hook(exc_type, exc, tb):
        logging.getLogger("crash").error("unhandled exception", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)
    sys.excepthook = hook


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
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from .app import TITLE, Controller

    app = QApplication(sys.argv)
    app.setApplicationName("attendance-alarm")
    app.setQuitOnLastWindowClosed(False)
    app.setLayoutDirection(Qt.RightToLeft)

    setup_logging()
    log = logging.getLogger("main")

    # Closing the terminal it was started from must not kill the app.
    signal.signal(signal.SIGHUP, lambda *_: log.info("SIGHUP ignored (terminal closed?)"))
    def on_term(signum, _frame):
        log.info("received signal %s, quitting", signal.Signals(signum).name)
        app.quit()
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    from PySide6.QtCore import QTimer
    wake = QTimer()  # lets Python run its signal handlers while Qt's loop is idle
    wake.start(500)
    wake.timeout.connect(lambda: None)

    lock = QLockFile(str(config_dir() / "app.lock"))
    if not lock.tryLock(100):
        print("برنامه از قبل در حال اجراست.")
        return 0

    log.info("started (pid %d)", os.getpid())
    if not QSystemTrayIcon.isSystemTrayAvailable():
        # Not a modal box: at login the panel may simply not be up yet.
        log.warning("system tray not available at startup")
        from .system import notify
        notify(TITLE, "System tray در دسترس نیست؛ آلارم کار می‌کند ولی آیکون دیده نمی‌شود.")
    ctl = Controller(Config.load())
    ctl.start()
    code = app.exec()
    log.info("exiting with code %s", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
