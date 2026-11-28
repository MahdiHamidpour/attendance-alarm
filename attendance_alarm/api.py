"""Web Kart HTTP API client (standard library only).

Login:   POST {api}/NewLoginPersonel  form: username, password=base64(pw), loginType=0
         -> {"ResponseResultType": 9, "Values": "<token>"}
Data:    GET  {api}/ioInfo/GetPersonIoInfo?beginDate=1405/09/03&endDate=1405/09/03&perno=241
         headers: token, username
         -> {"ResponseResultType": 1, "Values": [{"BeginDate", "BeginTime", ...}]}
"""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from .config import Config
from .parsing import today_jalali

LOGIN_OK = 9
DATA_OK = 1


class LoginError(Exception):
    pass


class FetchError(Exception):
    pass


def _request(url: str, data: dict | None = None, headers: dict | None = None,
             timeout: float = 10) -> dict:
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers={
        "Accept": "application/json, text/plain, */*",
        **({"Content-Type": "application/x-www-form-urlencoded"} if body else {}),
        **(headers or {}),
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        raise FetchError(f"خطای سرور: HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise FetchError("سامانه در دسترس نیست.") from e
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except ValueError as e:
        raise FetchError("پاسخ سامانه قابل خواندن نبود.") from e


def login(cfg: Config, password: str) -> str:
    api = cfg.api_url.rstrip("/")
    res = _request(f"{api}/NewLoginPersonel", data={
        "username": cfg.username,
        "password": base64.b64encode(password.encode()).decode(),
        "loginType": "0",
    }, headers={"token": "", "username": ""})
    token = res.get("Values")
    if res.get("ResponseResultType") != LOGIN_OK or not isinstance(token, str) or not token:
        msg = res.get("Message") or "نام کاربری/رمز را بررسی کن."
        raise LoginError(f"ورود به سامانه ناموفق بود: {msg}")
    return token


def fetch_rows(cfg: Config, password: str) -> list[list[str]]:
    """Today's in/out records as rows: [BeginDate, Day, BeginTime, EndTime, EndDate, Duration]."""
    token = login(cfg, password)
    jy, jm, jd = today_jalali()
    day = f"{jy}/{jm:02d}/{jd:02d}"
    query = urllib.parse.urlencode({"beginDate": day, "endDate": day,
                                    "perno": cfg.perno or cfg.username})
    res = _request(f"{cfg.api_url.rstrip('/')}/ioInfo/GetPersonIoInfo?{query}",
                   headers={"token": token, "username": cfg.username})
    values = res.get("Values")
    if res.get("ResponseResultType") != DATA_OK or not isinstance(values, list):
        raise FetchError(f"خواندن ورود و خروج ناموفق بود: {res.get('Message') or 'پاسخ نامعتبر'}")
    return [[str(v.get(k) or "") for k in
             ("BeginDate", "EnterDayName", "BeginTime", "EndTime", "EndDate", "Duration")]
            for v in values if isinstance(v, dict)]
