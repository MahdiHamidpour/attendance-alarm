"""Entry point.

    python3 run.py              start the tray app
    python3 run.py --check      read today's entry once and print it (no GUI)
    python3 run.py --reset      forget today's alarm so the next start reads it again
"""
from __future__ import annotations

import argparse
import os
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


INSTANCE_NAME = f"attendance-alarm-{os.getuid()}"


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
    ap.add_argument("--install-desktop", action="store_true",
                    help="add the launcher to the application list")
    args = ap.parse_args()

    if args.check:
        return check()
    if args.install_desktop:
        from .system import APP_FILE, install_app_entry

        install_app_entry()
        print(f"Launcher installed: {APP_FILE}")
        return 0
    if args.reset:
        DayState().save()
        print("آلارم امروز پاک شد.")
        return 0


    # Wayland does not allow "always on top" windows; XWayland does.
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    from PySide6.QtCore import QLockFile, Qt
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from .app import TITLE, Controller

    app = QApplication(sys.argv)
    app.setApplicationName("attendance-alarm")
    app.setDesktopFileName("attendance-alarm")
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
        # Already running (e.g. clicked again in the app list): tell that instance.
        from PySide6.QtNetwork import QLocalSocket

        sock = QLocalSocket()
        sock.connectToServer(INSTANCE_NAME)
        if sock.waitForConnected(1000):
            sock.write(b"activate\n")
            sock.waitForBytesWritten(1000)
            sock.disconnectFromServer()
        print("برنامه از قبل در حال اجراست.")
        return 0

    log.info("started (pid %d)", os.getpid())
    if not QSystemTrayIcon.isSystemTrayAvailable():
        # Not a modal box: at login the panel may simply not be up yet.
        log.warning("system tray not available at startup")
        from .system import notify
        notify(TITLE, "System tray در دسترس نیست؛ آلارم کار می‌کند ولی آیکون دیده نمی‌شود.")
    cfg = Config.load()
    from . import system
    try:
        system.install_app_entry()           # keep the launcher's paths current
        system.set_autostart(cfg.autostart)
    except OSError as e:
        log.warning("could not write desktop entries: %s", e)
    ctl = Controller(cfg)

    from PySide6.QtNetwork import QLocalServer

    QLocalServer.removeServer(INSTANCE_NAME)  # stale socket from a crash
    server = QLocalServer()
    server.listen(INSTANCE_NAME)

    def on_connection():
        conn = server.nextPendingConnection()
        conn.readyRead.connect(lambda: (conn.readAll(), ctl.activate()))
        conn.disconnected.connect(conn.deleteLater)
    server.newConnection.connect(on_connection)
    ctl.start()
    code = app.exec()
    log.info("exiting with code %s", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
