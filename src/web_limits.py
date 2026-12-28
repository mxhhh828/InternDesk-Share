"""采集时按主机保存服务端限流期限。分页线程共享时间表，不访问台账连接。"""

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from math import isfinite
from threading import Lock, get_ident
from urllib.error import HTTPError
from urllib.parse import urlsplit
import time

_LOCAL = ContextVar("site_limits", default=None)
_PREFIX = "web:pause:"
_BEIJING = timezone(timedelta(hours=8))


class Paused(ValueError):
    def __init__(self, until):
        self.until = until
        super().__init__("网站限制访问，已暂停至 " + label(until) + "（北京时间）")


def label(until):
    try:
        return datetime.fromtimestamp(until, _BEIJING).strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, OverflowError, OSError):
        return "站点指定期限"


def _key(url):
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return _PREFIX + sha256(host.encode()).hexdigest()


def delay(error):
    header = str((error.headers or {}).get("Retry-After", "")).strip()
    if error.code not in (429, 403) and not (error.code == 503 and header):
        return 0
    try:
        if header.isascii() and header.isdigit():
            seconds = int(header[:10]) if len(header) <= 10 else 9999999999
        else:
            dt = parsedate_to_datetime(header)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            seconds = dt.timestamp() - time.time()
    except (ValueError, TypeError, OverflowError, OSError, IndexError):
        seconds = 0
    # 即使是格式不合法或过短的 Retry-After，也不在一小时内反复访问。
    return max(seconds, 3600)


def _prior(db):
    state = {}
    now = time.time()
    for k, v in db.q("select k,v from kv where k glob 'web:pause:*'"):
        try:
            end = float(v)
        except (ValueError, TypeError):
            continue
        if isfinite(end) and end > now:
            state[k] = end
    # 兼容只记录 HTTP 状态码的旧台账。手动处理异常也不能提前访问。
    after = datetime.fromtimestamp(now - 3600, _BEIJING).isoformat(timespec="seconds")
    for url, stamp in db.q(
        "select target,t from issues where t>=? and detail like 'HTTP 429%' and target like 'https://%'",
        (after,),
    ):
        try:
            end = datetime.fromisoformat(stamp).timestamp() + 3600
            k = _key(url)
        except (TypeError, ValueError, OSError, OverflowError):
            continue
        if end > now:
            state[k] = max(end, state.get(k, 0))
    return state


def description(db, url):
    end = _prior(db).get(_key(url))
    return str(Paused(end)) if end else ""


class _Run:
    def __init__(self, db):
        self.owner = get_ident()
        self.mutex = Lock()
        self.db = db
        self.zju_start = 0
        self.changed = set()
        self.state = _prior(db)

    def flush(self):
        if get_ident() != self.owner:
            return
        with self.mutex:
            for k in self.changed:
                self.db.value(k, self.state[k])
            self.changed.clear()

    def record(self, url, seconds):
        k = _key(url)
        with self.mutex:
            self.state[k] = max(self.state.get(k, 0), time.time() + seconds)
            self.changed.add(k)
        self.flush()


@contextmanager
def session(db):
    run = _Run(db)
    token = _LOCAL.set(run)
    try:
        yield
    finally:
        _LOCAL.reset(token)
        run.flush()


def until(url):
    run = _LOCAL.get()
    if run is None:
        return 0
    with run.mutex:
        expire = run.state.get(_key(url), 0)
    return expire if expire > time.time() else 0


def check(url):
    end = until(url)
    if end:
        raise Paused(end)


@contextmanager
def request(url):
    run = _LOCAL.get()
    if run is None:
        yield
        return
    check(url)
    school = (urlsplit(url).hostname or "").rstrip(".") == "www.career.zju.edu.cn"
    if school:
        wait = run.zju_start - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        check(url)
    try:
        yield
    except HTTPError as error:
        seconds = delay(error)
        if seconds:
            run.record(url, seconds)
            actual = error.geturl()
            if actual and _key(actual) != _key(url):
                run.record(actual, seconds)
        raise
    finally:
        if school:
            run.zju_start = time.monotonic() + 5
