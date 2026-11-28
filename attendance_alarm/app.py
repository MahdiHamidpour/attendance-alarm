"""Tray application: sets the alarm once a day and fires reminders/alarm."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QObject, QThread, QTime, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QDialogButtonBox, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
    QSpinBox, QSystemTrayIcon, QTimeEdit, QVBoxLayout, QWidget,
)

from . import system
from .config import Config, DayState, get_password, set_password
from .parsing import find_first_entry, parse_time, to_ascii_digits, to_fa_digits, today_jalali
from .api import LoginError, fetch_rows

TITLE = "آلارم ساعت کاری"


def fa(t) -> str:
    return to_fa_digits(t.strftime("%H:%M") if hasattr(t, "strftime") else t)


def fmt_minutes(m: int) -> str:
    return to_fa_digits(f"{m // 60}:{m % 60:02d}")


# --------------------------------------------------------------------------- worker
class FetchWorker(QThread):
    done = Signal(object)       # list of rows
    failed = Signal(str, bool)  # message, is_login_error

    def __init__(self, cfg: Config, password: str):
        super().__init__()
        self.cfg, self.password = cfg, password

    def run(self):
        try:
            self.done.emit(fetch_rows(self.cfg, self.password))
        except LoginError as e:
            self.failed.emit(str(e), True)
        except Exception as e:
            self.failed.emit(str(e) or e.__class__.__name__, False)


# --------------------------------------------------------------------------- dialogs
class SettingsDialog(QDialog):
    def __init__(self, cfg: Config, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setWindowTitle("تنظیمات " + TITLE)
        self.setLayoutDirection(Qt.RightToLeft)
        form = QFormLayout()

        self.url = QLineEdit(cfg.api_url)
        self.user = QLineEdit(cfg.username)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.setPlaceholderText("بدون تغییر" if get_password(cfg) else "")
        self.work = QTimeEdit(QTime(cfg.work_minutes // 60, cfg.work_minutes % 60))
        self.work.setDisplayFormat("HH:mm")
        self.reminders = QLineEdit(", ".join(str(m) for m in cfg.reminders))
        self.reminders.setPlaceholderText("مثلاً 15, 5   (خالی = بدون یادآوری)")
        self.a_sound = QCheckBox("صدا")
        self.a_popup = QCheckBox("پنجره پاپ‌آپ")
        self.a_notif = QCheckBox("نوتیفیکیشن سیستم")
        self.a_sound.setChecked(cfg.alarm_sound)
        self.a_popup.setChecked(cfg.alarm_popup)
        self.a_notif.setChecked(cfg.alarm_notification)
        methods = QWidget()
        mh = QHBoxLayout(methods)
        mh.setContentsMargins(0, 0, 0, 0)
        for w in (self.a_sound, self.a_popup, self.a_notif):
            mh.addWidget(w)
        self.snooze = QSpinBox()
        self.snooze.setRange(1, 120)
        self.snooze.setValue(cfg.snooze_minutes)
        self.snooze.setSuffix(" دقیقه")
        self.autostart = QCheckBox("اجرا با روشن شدن کامپیوتر")
        self.autostart.setChecked(cfg.autostart)

        form.addRow("آدرس API سامانه:", self.url)
        form.addRow("نام کاربری:", self.user)
        form.addRow("رمز عبور:", self.pw)
        form.addRow("مدت کار روزانه:", self.work)
        form.addRow("یادآوری قبل از موعد (دقیقه):", self.reminders)
        form.addRow("شکل آلارم:", methods)
        form.addRow("Snooze:", self.snooze)
        form.addRow("", self.autostart)

        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _save(self):
        try:
            text = to_ascii_digits(self.reminders.text()).replace("،", ",")
            rem = sorted({int(x) for x in text.split(",") if x.strip()}, reverse=True)
            if any(m <= 0 for m in rem):
                raise ValueError
        except ValueError:
            QMessageBox.warning(self, TITLE, "یادآوری‌ها باید عدد مثبت و با کاما جدا شده باشند.")
            return
        if not (self.a_sound.isChecked() or self.a_popup.isChecked() or self.a_notif.isChecked()):
            QMessageBox.warning(self, TITLE, "حداقل یک شکل آلارم را انتخاب کن.")
            return
        if not self.user.text().strip():
            QMessageBox.warning(self, TITLE, "نام کاربری را وارد کن.")
            return
        c = self.cfg
        old_user = c.username
        old_pw = get_password(c)
        c.api_url = self.url.text().strip() or c.api_url
        c.username = self.user.text().strip()
        c.work_minutes = self.work.time().hour() * 60 + self.work.time().minute()
        c.reminders = rem
        c.alarm_sound = self.a_sound.isChecked()
        c.alarm_popup = self.a_popup.isChecked()
        c.alarm_notification = self.a_notif.isChecked()
        c.snooze_minutes = self.snooze.value()
        c.autostart = self.autostart.isChecked()
        # typed password, or carry the stored one over to a renamed user
        new_pw = self.pw.text() or (old_pw if old_user != c.username else "")
        if new_pw and not set_password(c, new_pw):
            QMessageBox.information(
                self, TITLE, "Keyring سیستم در دسترس نبود؛ رمز در فایل تنظیمات ذخیره شد.")
        c.save()
        try:
            system.set_autostart(c.autostart)
        except OSError as e:
            QMessageBox.warning(self, TITLE, f"تنظیم اجرای خودکار ناموفق بود: {e}")
        self.accept()


class AlarmDialog(QDialog):
    snoozed = Signal()
    dismissed = Signal()

    def __init__(self, entry: str, alarm_at: dt.datetime, snooze_min: int):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        lay = QVBoxLayout(self)
        head = QLabel("⏰ ساعت کاری امروزت تمام شد!")
        head.setStyleSheet("font-size: 20px; font-weight: bold;")
        lay.addWidget(head)
        lay.addWidget(QLabel(f"ورود: {fa(entry)}    پایان: {fa(alarm_at)}"))
        row = QHBoxLayout()
        ok = QPushButton("باشه")
        sn = QPushButton(f"{to_fa_digits(snooze_min)} دقیقه دیگر")
        ok.clicked.connect(lambda: (self.dismissed.emit(), self.accept()))
        sn.clicked.connect(lambda: (self.snoozed.emit(), self.accept()))
        row.addWidget(ok)
        row.addWidget(sn)
        lay.addLayout(row)
        ok.setDefault(True)

    def closeEvent(self, e):  # closing the window counts as "OK"
        self.dismissed.emit()
        super().closeEvent(e)


# --------------------------------------------------------------------------- controller
class Controller(QObject):
    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.state = DayState()
        self.status = "در حال آماده‌سازی…"
        self.worker: FetchWorker | None = None
        self.dialog: AlarmDialog | None = None
        self.firing = False

        self.sound = system.Sound()

        self.tray = QSystemTrayIcon()
        self.menu = QMenu()
        self.menu.setLayoutDirection(Qt.RightToLeft)
        self.act_status = QAction(self.status)
        self.act_status.setEnabled(False)
        self.menu.addAction(self.act_status)
        self.menu.addSeparator()
        self.menu.addAction("خواندن دوباره از سامانه", self.fetch)
        self.menu.addAction("تنظیم دستی ساعت ورود…", self.manual_entry)
        self.menu.addAction("تنظیمات…", self.open_settings)
        self.menu.addSeparator()
        self.menu.addAction("خروج", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip(TITLE)
        self.tray.setIcon(self._icon(None))
        self.tray.show()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(10_000)

    # ---- helpers
    def today(self) -> str:
        return dt.date.today().isoformat()

    def alarm_time(self) -> dt.datetime | None:
        if self.state.date != self.today() or not self.state.entry:
            return None
        t = parse_time(self.state.entry)
        start = dt.datetime.combine(dt.date.fromisoformat(self.state.date), t)
        return start + dt.timedelta(minutes=self.cfg.work_minutes)

    def notify(self, title, body, urgent=False):
        system.notify(title, body, urgent, self.tray)

    def _icon(self, progress: float | None) -> QIcon:
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#777"), 7))
        p.drawEllipse(8, 8, 48, 48)
        if progress is not None:
            color = QColor("#2ecc71") if progress >= 1 else QColor("#f39c12")
            p.setPen(QPen(color, 8))
            p.drawArc(8, 8, 48, 48, 90 * 16, -int(360 * 16 * min(progress, 1.0)))
        p.setPen(QPen(QColor("#ddd"), 5))
        p.drawLine(32, 32, 32, 18)
        p.drawLine(32, 32, 42, 32)
        p.end()
        return QIcon(pm)

    def refresh_ui(self):
        alarm = self.alarm_time()
        if alarm:
            now = dt.datetime.now()
            left = int((alarm - now).total_seconds() // 60)
            self.status = (f"ورود {fa(self.state.entry)} | آلارم {fa(alarm)} | "
                           + (f"مانده {fmt_minutes(left + 1)}" if left >= 0 else "تمام شد"))
            total = self.cfg.work_minutes * 60
            progress = 1 - max(0.0, (alarm - now).total_seconds()) / total
            self.tray.setIcon(self._icon(progress))
        else:
            self.tray.setIcon(self._icon(None))
        self.act_status.setText(self.status)
        self.tray.setToolTip(f"{TITLE}\n{self.status}")

    # ---- startup / fetching
    def start(self):
        if not self.cfg.username or not get_password(self.cfg):
            if not self.open_settings():
                self.status = "نام کاربری/رمز تنظیم نشده"
                self.refresh_ui()
                return
        self.begin_day()

    def begin_day(self):
        """Called at startup and when the date changes: at most one fetch per day."""
        st = DayState.load()
        if st.date == self.today() and st.entry:
            self.state = st  # alarm for today is already set: do not set it again
            self.refresh_ui()
            return
        self.state = DayState(date=self.today())
        self.fetch()

    def fetch(self):
        if self.worker and self.worker.isRunning():
            return
        self.status = "در حال خواندن از سامانه…"
        self.refresh_ui()
        self.worker = FetchWorker(self.cfg, get_password(self.cfg))
        self.worker.done.connect(self.on_rows)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_rows(self, rows):
        entry = find_first_entry(rows, today_jalali())
        if entry is None:
            self.status = "ورود امروز در سامانه ثبت نشده"
            self.refresh_ui()
            self.notify(TITLE, "زمان ورود امروز در سامانه پیدا نشد؛ آلارمی تنظیم نشد.")
            return
        self.set_entry(entry.strftime("%H:%M"))

    def on_failed(self, msg, is_login):
        self.status = "خطا: " + msg
        self.refresh_ui()
        self.notify(TITLE, msg + ("\nاز منوی برنامه، تنظیمات را باز کن." if is_login else ""),
                    urgent=is_login)

    def set_entry(self, hhmm: str):
        if self.state.date == self.today() and self.state.entry == hhmm:
            self.refresh_ui()
            return  # same alarm already set
        self.state = DayState(date=self.today(), entry=hhmm)
        self.state.save()
        self.refresh_ui()
        self.notify(TITLE, f"ورود: {fa(hhmm)} — آلارم برای ساعت {fa(self.alarm_time())} تنظیم شد.")

    def manual_entry(self):
        text, ok = QInputDialog.getText(None, TITLE, "ساعت ورود امروز (مثلاً 08:30):",
                                        text=self.state.entry or "")
        if not ok:
            return
        t = parse_time(text)
        if not t:
            QMessageBox.warning(None, TITLE, "ساعت نامعتبر است.")
            return
        self.set_entry(t.strftime("%H:%M"))

    def open_settings(self) -> bool:
        ok = SettingsDialog(self.cfg).exec() == QDialog.Accepted
        self.refresh_ui()
        return ok

    # ---- timing
    def tick(self):
        if self.state.date and self.state.date != self.today():
            self.begin_day()  # computer stayed on past midnight
        alarm = self.alarm_time()
        if alarm and not self.state.done and not self.firing:
            now = dt.datetime.now()
            if now < alarm:
                due = [m for m in self.cfg.reminders
                       if m not in self.state.reminders_sent
                       and now >= alarm - dt.timedelta(minutes=m)]
                if due:
                    left = int((alarm - now).total_seconds() // 60) + 1
                    self.notify(TITLE, f"{to_fa_digits(left)} دقیقه تا پایان ساعت کاری "
                                       f"(ساعت {fa(alarm)})")
                    self.state.reminders_sent += due
                    self.state.save()
            else:
                snooze = self.state.snooze_until
                if not snooze or now >= dt.datetime.fromisoformat(snooze):
                    self.fire(alarm)
        self.refresh_ui()

    def fire(self, alarm: dt.datetime):
        self.firing = True
        c = self.cfg
        if c.alarm_notification:
            self.notify("⏰ " + TITLE, f"ساعت کاری تمام شد (ورود {fa(self.state.entry)}، "
                                       f"پایان {fa(alarm)}).", urgent=True)
        if c.alarm_sound:
            # with a popup: ring until answered; without one: ring a few times
            self.sound.play(None if c.alarm_popup else 4)
        if c.alarm_popup:
            self.dialog = AlarmDialog(self.state.entry, alarm, c.snooze_minutes)
            self.dialog.dismissed.connect(self.dismiss)
            self.dialog.snoozed.connect(self.snooze)
            self.dialog.show()
            self.dialog.raise_()
            self.dialog.activateWindow()
        else:
            self.dismiss()

    def _stop(self):
        if self.cfg.alarm_popup:
            self.sound.stop()
        self.firing = False
        self.dialog = None

    def dismiss(self):
        if not self.firing:
            return
        self.state.done = True
        self.state.save()
        self._stop()

    def snooze(self):
        until = dt.datetime.now() + dt.timedelta(minutes=self.cfg.snooze_minutes)
        self.state.snooze_until = until.isoformat(timespec="seconds")
        self.state.save()
        self._stop()
