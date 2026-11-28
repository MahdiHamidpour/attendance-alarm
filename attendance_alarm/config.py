"""Settings, password storage and per-day alarm state."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_NAME = "attendance-alarm"
KEYRING_SERVICE = "attendance-alarm-webkart"


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    d = base / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    return d


CONFIG_FILE = "config.json"
STATE_FILE = "state.json"


@dataclass
class Config:
    api_url: str = "http://192.168.19.80:8084"
    username: str = ""
    perno: str = ""  # personnel number; empty = same as username
    work_minutes: int = 8 * 60 + 45
    # Latest allowed entry; a later entry is counted from here and needs hourly leave.
    latest_entry_minutes: int = 9 * 60 + 15
    # Reminders before the alarm (minutes). Notification only.
    reminders: list[int] = field(default_factory=lambda: [5])
    # How the main alarm is delivered. Any combination.
    alarm_sound: bool = True
    alarm_popup: bool = True
    alarm_notification: bool = True
    snooze_minutes: int = 5
    autostart: bool = False
    # Used only when the OS keyring is unavailable.
    password_plain: str = ""

    @classmethod
    def load(cls) -> "Config":
        path = config_dir() / CONFIG_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        cfg = cls(**{k: v for k, v in data.items() if k in known})
        cfg.reminders = sorted({int(m) for m in cfg.reminders if int(m) > 0}, reverse=True)
        return cfg

    def save(self) -> None:
        path = config_dir() / CONFIG_FILE
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        if sys.platform != "win32":
            os.chmod(path, 0o600)


def get_password(cfg: Config) -> str:
    try:
        import keyring

        pw = keyring.get_password(KEYRING_SERVICE, cfg.username)
        if pw:
            return pw
    except Exception:
        pass
    return cfg.password_plain


def set_password(cfg: Config, password: str) -> bool:
    """Store the password. Returns True if the OS keyring was used."""
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, cfg.username, password)
        cfg.password_plain = ""
        return True
    except Exception:
        cfg.password_plain = password
        return False


@dataclass
class DayState:
    """The alarm that has been set for one day."""

    date: str = ""            # ISO Gregorian date, e.g. 2026-11-24
    entry: str = ""           # HH:MM first entry
    done: bool = False        # main alarm dismissed
    snooze_until: str = ""    # ISO datetime, or ""
    reminders_sent: list[int] = field(default_factory=list)

    @classmethod
    def load(cls) -> "DayState":
        try:
            data = json.loads((config_dir() / STATE_FILE).read_text(encoding="utf-8"))
            known = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in data.items() if k in known})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        (config_dir() / STATE_FILE).write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )
