"""Local-only subscription list, schedule, checkpoints and progress.
This module owns no Windows input. The foreground navigator runs on its
own work lane after an explicit request or an enabled, due, idle slot.
"""

from __future__ import annotations

import hashlib
import math
import json
import re
import secrets
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import wx_entries
import wx_lens
from wx_surface import Pause

SETTINGS = "wx-main/list"
STATUS = "wx-main/status"
STOP = "wx-main/stop"
SLOTS = "wx-main/slots"
DEFAULTS = ["08:30", "13:35", "20:30"]
WINDOW_MINUTES = 170
IDLE_SECONDS = 65
SUGGEST = {}
SUGGEST_LOCK = threading.Lock()
TYPES = ("group", "account")
PREVIEW = ("probe", "discover")


def _get(d, k, default=None):
    try:
        raw = json.loads(d.value(k) or "{}")
        if isinstance(raw, dict) and raw:
            return raw
    except (ValueError, TypeError):
        pass
    return {} if default is None else default


def _set(d, k, value):
    d.value(k, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _local(d):
    try:
        return str(Path(d.root).resolve()).casefold()
    except TypeError:
        return "memory/" + str(id(d))


def _suggest(d, items=None):
    # Unapproved names are not configuration or history. Clear them at expiry,
    # on a new probe, or on exit. Never write them to the ledger.
    key = _local(d)
    now = time.monotonic()
    with SUGGEST_LOCK:
        for old in list(SUGGEST):
            if SUGGEST[old][0] <= now:
                SUGGEST.pop(old)
        if items is not None:
            SUGGEST[key] = (now + 600, list(items)[:36])
        return SUGGEST.get(key, (0, []))[1]


def clean_names(values):
    if not isinstance(values, list) or len(values) > 24:
        raise ValueError("最多同时接收 24 个来源。")
    seen = set()
    result = []
    for value in values:
        if (
            not isinstance(value, str)
            or not 2 <= len(value.strip()) <= 80
            or not wx_entries._valid_name(value.strip())
            or re.search(
                r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]|\.{3}|…|https?://",
                value,
                re.I,
            )
        ):
            raise ValueError(
                "请逐行填写完整群名或公众号名，勿使用省略号、链接或联系方式。"
            )
        item = value.strip()
        key = wx_lens.exact(item)
        if len(key) < 2 or key in (
            "公众号",
            "微信",
            "群聊",
            "订阅号消息",
            "聊天记录",
            "文件传输助手",
            "联系人",
            "搜索",
            "wechat",
            "weixin",
        ):
            raise ValueError("请使用具体的群名或公众号名。")
        if key in seen:
            continue
        result.append(item)
        seen.add(key)
    return result


def validated(p):
    groups = clean_names(p.get("groups"))
    accounts = clean_names(p.get("accounts"))
    if len(groups) + len(accounts) > 24:
        raise ValueError("群和公众号合计最多 24 个。")
    if {wx_lens.exact(i) for i in groups} & {wx_lens.exact(i) for i in accounts}:
        raise ValueError("群聊与公众号名称相同，请先核对来源。")
    enabled = p.get("enabled")
    if type(enabled) is not bool:
        raise ValueError("请确认是否开启空闲巡检。")
    times = p.get("times")
    if (
        not isinstance(times, list)
        or len(times) > 8
        or not all(
            isinstance(x, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", x)
            for x in times
        )
    ):
        raise ValueError("最多设置 8 个时刻，使用 08:30 这样的格式。")
    if enabled and (not (groups or accounts) or not times):
        raise ValueError("启动巡检前请填写名单和时刻。")
    return dict(
        groups=groups, accounts=accounts, times=sorted(set(times)), enabled=enabled
    )


def config(d):
    raw = _get(d, SETTINGS)
    if raw:
        try:
            version = raw["version"]
            if not isinstance(version, str) or not re.fullmatch(
                "[a-f0-9]{24}", version
            ):
                raise ValueError
            return {
                **validated(raw),
                "version": version,
                "since": str(raw.get("since", "")),
            }
        except (ValueError, KeyError, TypeError):
            pass
    return dict(
        groups=[],
        accounts=[],
        times=list(DEFAULTS),
        enabled=False,
        version="",
        since="",
    )


def _key(kind, name):
    return "wx-main/" + kind + "/" + hashlib.sha256(name.encode("utf8")).hexdigest()


def subscribers(cfg):
    return [(kind, n) for kind in TYPES for n in cfg[kind + "s"]]


def save(d, p, now):
    cfg = validated(p)
    if p.get("confirmed") is not True:
        raise ValueError("请确认当前名单和巡检方式。")
    with d.lock("wx-watch.lock"):
        old = config(d)
        if old["version"] != p.get("version"):
            raise ValueError("名单已更新，请重新打开后检查。")
        v = secrets.token_hex(12)
        stale = set(subscribers(old)) - set(subscribers(cfg))
        d.q("begin immediate")
        try:
            for item in stale:
                d.q("delete from kv where k=?", (_key(*item),))
                cache_kind = "recent" if item[0] == "account" else "screen"
                d.q("delete from kv where k=?", (_key(cache_kind, item[1]),))
            _set(
                d,
                SETTINGS,
                {**cfg, "version": v, "since": now.isoformat(timespec="seconds")},
            )
            _set(d, SLOTS, {"version": v})
            _set(d, STATUS, {})
            d.log(
                "微信主窗口 · 已更新接收名单，共 "
                + str(len(subscribers(cfg)))
                + " 个来源"
            )
            d.q("commit")
        except BaseException:
            d.q("rollback")
            raise
        _suggest(d, [])


def next_slot(d, cfg, now):
    if not cfg["enabled"] or not cfg["times"]:
        return None, None
    slots = _get(d, SLOTS)
    if slots.get("version") != cfg["version"]:
        return None, None
    since = cfg.get("since", "")
    try:
        if not since:
            return None, None
        since = datetime.fromisoformat(since)
        if (since.tzinfo is None) != (now.tzinfo is None):
            return None, None
    except (ValueError, TypeError):
        return None, None
    last = slots.get("done", "")
    retry = slots.get("retry", 0)
    if not isinstance(last, str) or not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d(?:[+-]\d\d:\d\d)?", last
    ):
        last = ""
    if (
        type(retry) not in (int, float)
        or not 0 < retry < 1e11
        or not math.isfinite(retry)
    ):
        retry = 0
    due = None
    upcoming = None
    for day in (-1, 0, 1):
        for clock in cfg["times"]:
            h, m = map(int, clock.split(":"))
            cur = (now + timedelta(days=day)).replace(
                hour=h, minute=m, second=0, microsecond=0
            )
            tag = cur.isoformat(timespec="minutes")
            if cur < since or tag <= last:
                continue
            if cur > now:
                upcoming = upcoming or cur
            elif now - cur <= timedelta(minutes=WINDOW_MINUTES):
                due = cur
    if (
        due
        and slots.get("pending") == due.isoformat(timespec="minutes")
        and retry > now.timestamp()
    ):
        when = datetime.fromtimestamp(retry, now.tzinfo)
        if when - due <= timedelta(minutes=WINDOW_MINUTES):
            upcoming = min(upcoming, when) if upcoming else when
        due = None
    return due, upcoming


def due(d, now):
    return next_slot(d, config(d), now)[0] is not None


def _busy(status, now):
    try:
        return bool(
            status.get("run") and -8 <= now.timestamp() - float(status["pulse"]) < 300
        )
    except (ValueError, TypeError, KeyError, OverflowError):
        return False


def stop(d, now):
    status = _get(d, STATUS)
    if _busy(status, now):
        d.value(STOP, status["run"])


def previous(d, key):
    row = _get(d, key)
    for k in ("added", "today"):
        if type(row.get(k)) is not int or row[k] < 0:
            row[k] = 0
    ids = row.get("ids")
    row["ids"] = (
        [i for i in ids if type(i) is int and i > 0][:160]
        if isinstance(ids, list)
        else []
    )
    return row


def _missed_slot(d, cfg, now, success):
    """One display-only reminder. Never consume, retry or create a schedule slot."""
    if not cfg["enabled"] or not cfg["times"]:
        return ""
    slots = _get(d, SLOTS)
    if slots.get("version") != cfg["version"]:
        return ""
    try:
        since = datetime.fromisoformat(cfg["since"])
        done = datetime.fromisoformat(slots["done"]) if slots.get("done") else None
        covered = datetime.fromisoformat(success) if success else None
        # A newer slot replaces an older one, just as in next_slot(). Do not
        # ask for a manual check while today's latest slot can still retry.
        for offset in (0, -1):
            for clock in reversed(cfg["times"]):
                h, m = map(int, clock.split(":"))
                when = (now + timedelta(days=offset)).replace(
                    hour=h, minute=m, second=0, microsecond=0
                )
                if when > now:
                    continue
                if when < since or now - when <= timedelta(minutes=WINDOW_MINUTES):
                    return ""
                if (done and done >= when) or (covered and covered >= when):
                    return ""
                return when.isoformat(timespec="minutes")
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return ""


def _review_jobs(d, kind, name, candidates, *, classify=False):
    """Tie the review shortcut to this source and actual open drafts only.

    Jobs in an older article or from another source must not take the place
    of a fragment which has no job. Never copy recipients into the row data.
    """
    if not isinstance(candidates, (list, tuple)):
        return []
    ids = list(
        dict.fromkeys(n for n in candidates if type(n) is int and 0 < n < 2**63)
    )[:160]
    if (
        not ids
        or not d.q(
            "select 1 from sqlite_master where type='table' and name='wx_entry_sources'"
        ).fetchone()
    ):
        return []
    marks = ",".join(["?"] * len(ids))
    result = d.q(
        f"""select distinct j.id, j.addr, j.reason from jobs j
        join wx_entry_sources x on x.job_id=j.id
        where j.state='待勘误' and x.kind=? and x.name=? and j.id in ({marks})""",
        (kind, name, *ids),
    )
    flags = (
        "多个邮箱",
        "多个地址",
        "邮箱显示不完整",
        "招聘信息不完整",
        "不符合条件者勿投",
        "地点可能不同",
    )
    valid = {
        i
        for i, addr, reason in result
        if not classify
        or not (addr or "").strip()
        or any(k in (reason or "") for k in flags)
    }
    return [n for n in ids if n in valid]


def brief(d, now):
    cfg = config(d)
    s = _get(d, STATUS)
    busy = _busy(s, now)
    active, upcoming = next_slot(d, cfg, now)
    upcoming = active or upcoming
    rows = []
    day = now.date().isoformat()
    success = s.get("lastSuccess", "")
    missed = "" if busy else _missed_slot(d, cfg, now, success)
    batch = s.get("batch")
    for kind, name in subscribers(cfg):
        r = previous(d, _key(kind, name))
        same = bool(batch and r.get("batch") == batch)
        status = r.get("status", "尚未检查")
        if status == "检查中" and not (busy and same and s.get("run") == batch):
            status = "中断"
        missing = r.get("missing", 0)
        problem_ids = _review_jobs(d, kind, name, r.get("problemIds", []))
        problem_ids = [i for i in problem_ids if i in r["ids"]]
        rows.append(
            dict(
                kind=kind,
                name=name,
                status=status,
                current=same
                and r.get("day") == day
                and str(r.get("at", ""))[:16] >= missed[:16],
                problem=bool(r.get("problem")) or status == "中断",
                at=r.get("at", ""),
                detail=r.get("detail", ""),
                added=r.get("added", 0),
                today=r.get("today", 0) if r.get("day") == day else 0,
                ids=r.get("ids", [])[:160],
                problemIds=problem_ids,
                missing=missing if type(missing) is int and 0 < missing < 10000 else 0,
            )
        )
    stopped = busy and d.value(STOP) == s["run"]
    stage = s.get("stage", "")
    reason = s.get("reason", "")
    if stopped:
        stage = "正在停止"
    if not busy and s.get("run"):
        stage, reason = "上次中断", "上轮检查未完成，请重新检查。"
    return {
        **{k: cfg[k] for k in ("groups", "accounts", "times", "enabled", "version")},
        "rows": rows,
        "suggestions": _suggest(d),
        "busy": busy,
        "stage": stage,
        "reason": reason,
        "mode": s.get("mode", ""),
        "missed": missed,
        "lastSuccess": success,
        "last": s.get("last", ""),
        "added": s.get("added", 0),
        "today": sum(row["today"] for row in rows),
        "next": upcoming.isoformat(timespec="minutes") if upcoming else "",
    }


class Session:
    """One run, independent of the mail lock and deliberately unable to send."""

    def __init__(self, d, mode, cfg, clock):
        import desk

        self.d = d
        self.clock = clock
        self.mode = mode
        self.cfg = cfg
        self.c = desk.config(d.root)
        self.run = secrets.token_hex(10)
        self.roster = subscribers(cfg)
        self.tallies = {}
        self.items = []
        prior = _get(d, STATUS)
        # Keep the last intake identity through a connection probe. Distinct
        # runs can finish within the same minute, so dates alone do not suffice.
        self.result = {
            "run": self.run,
            "stage": "连接 Windows 微信",
            "last": prior.get("last", ""),
            "mode": mode,
            "batch": prior.get("batch", "") if mode in PREVIEW else self.run,
            "lastSuccess": prior.get("lastSuccess", ""),
            "added": 0,
            "reason": "",
        }
        self.extra = ""
        self._last_check = -1
        self.problems = set()

    def cancelled(self):
        return (
            self.d.cancel()
            or self.d.value(STOP) == self.run
            or config(self.d)["version"] != self.cfg["version"]
        )

    def fast_cancel(self):
        if self.d.cancel():
            return True
        now = time.monotonic()
        if now - self._last_check < 0.09:
            return False
        self._last_check = now
        return self.cancelled()

    def check(self):
        if self.cancelled():
            raise Pause("stopped")

    def stage(self, label):
        self.check()
        self.result.update(stage=label, pulse=self.clock().timestamp())
        _set(self.d, STATUS, self.result)

    def suggest(self, kind, name):
        if kind not in TYPES or len(self.items) >= 36:
            return
        try:
            n = clean_names([name])[0]
        except (ValueError, TypeError, IndexError):
            return
        key = wx_lens.exact(n)
        if all(wx_lens.exact(item) != key for _, item in self.roster) and all(
            wx_lens.exact(item["name"]) != key for item in self.items
        ):
            self.items.append(dict(kind=kind, name=n))

    def _row(self, kind, name):
        if (kind, name) not in self.roster:
            raise ValueError("只读取已选的来源")
        key = _key(kind, name)
        today = self.clock().date().isoformat()
        if key not in self.tallies:
            old = previous(self.d, key)
            self.tallies[key] = dict(
                status="检查中",
                at="",
                day=today,
                detail="",
                added=0,
                batch=self.run,
                today=old.get("today", 0) if old.get("day") == today else 0,
                ids=old.get("ids", [])[:160],
                problemIds=[],
                missing=0,
                duplicate=0,
                partial=0,
                read=0,
                links=0,
            )
        if self.tallies[key]["day"] != today:
            self.tallies[key].update(day=today, today=0)
        return self.tallies[key]

    def ingest(self, kind, name, **data):
        self.check()
        if self.mode in PREVIEW:
            raise ValueError("连接检测不会收录岗位")
        row = self._row(kind, name)
        import desk

        if self.c != desk.config(self.d.root):
            raise Pause("changed")
        result = wx_entries.ingest(self.d, self.c, kind=kind, name=name, **data)
        flagged = _review_jobs(self.d, kind, name, result["ids"], classify=True)
        row["problemIds"] = list(dict.fromkeys(flagged + row["problemIds"]))[:160]
        if result.get("partial") and not result["ids"]:
            row["missing"] += 1
        if result.get("partial") and result.get("reason"):
            # Only fixed diagnostic text, never the source, article or message.
            note = result["reason"].rstrip("。")
            if note and note not in row["detail"] and len(row["detail"]) < 90:
                row["detail"] = " · ".join(filter(None, (row["detail"], note)))[:170]
        row["read"] += 1
        for k in ("added", "duplicate", "links", "partial"):
            row[k] += int(result[k])
        row["today"] += result["added"]
        row["ids"] = list(dict.fromkeys(result["ids"] + row["ids"]))[:160]
        self.result["added"] += result["added"]
        row.update(at=self.clock().isoformat(timespec="seconds"))
        _set(self.d, _key(kind, name), row)
        if result["added"]:
            self.result["pulse"] = self.clock().timestamp()
            _set(self.d, STATUS, self.result)
        return result

    def record(self, kind, name, status="", detail="", *, problem=False):
        self.check()
        if self.mode in PREVIEW:
            return
        row = self._row(kind, name)
        if row.get("reused"):
            old = previous(self.d, _key(kind, name))
            row["problemIds"] = _review_jobs(
                self.d, kind, name, old.get("problemIds", [])
            )
            missing = old.get("missing", 0)
            row["missing"] = (
                missing if type(missing) is int and 0 < missing < 10000 else 0
            )
        if (row["partial"] or row["problemIds"] or row["missing"]) and status in (
            "",
            "已检查",
            "已收录",
        ):
            status = "需核对"
            detail = detail or row.get("detail") or ""
            problem = True
        if row["problemIds"] and "邮箱" not in detail:
            detail = " · ".join(
                filter(
                    None, (detail, f"{len(row['problemIds'])} 份请核对投递邮箱或原文")
                )
            )
        if row["missing"] and "补录" not in detail:
            detail = " · ".join(filter(None, (detail, "有未收录片段，请回微信补录")))
        if problem and not detail:
            detail = "部分信息不完整，请在微信核对原文。"
        if problem:
            self.problems.add((kind, name))
        else:
            self.problems.discard((kind, name))
        if not detail:
            blocks = []
            if row["added"]:
                blocks.append(f"新增 {row['added']} 份待勘误")
            if row["duplicate"]:
                blocks.append(f"已有 {row['duplicate']} 份")
            if row["links"]:
                blocks.append(f"收到 {row['links']} 篇链接")
            detail = "，".join(blocks) or "已检查可读取的范围，未发现新岗位。"
        if not status:
            status = "已收录" if row["added"] else "已检查"
        row.update(
            status=status,
            problem=bool(problem),
            detail=detail,
            at=self.clock().isoformat(timespec="seconds"),
        )
        _set(self.d, _key(kind, name), row)
        if not problem:
            from studio_wechat import update_reading

            update_reading(
                self.d,
                wx_entries.origin(kind, name),
                row["at"],
                row["read"],
                row["added"],
            )

    def finish(self, error=""):
        _suggest(self.d, self.items)
        finished = self.clock()
        added = self.result["added"]
        incomplete = 0
        for key, r in self.tallies.items():
            if r["status"] == "检查中":
                r.update(status="中断", detail="已收下识别完成的岗位，其余留待下次。")
                _set(self.d, key, r)
                incomplete += 1
        if error:
            label = "已停止" if error == "stopped" else "本次未完成"
            message = str(Pause(error))
            if added:
                message += f" 已收录 {added} 份。"
        elif self.mode in PREVIEW:
            label = "已连接"
            message = self.extra or (
                "已发现 " + str(len(self.items)) + " 个候选。勾选后保存才会接收。"
                if self.items
                else "微信已连接。未发现候选，请打开一个招聘群或公众号页，再试一次。"
            )
        else:
            full = self.mode in ("all", "auto")
            skipped = len(self.roster) - len(self.tallies) if full else 0
            issues = len(self.problems) + incomplete + skipped
            label = "需核对" if issues else "本轮完成"
            prefix = (
                "本轮检查"
                if full
                else ("本次补查" if self.mode == "one" else "本次试读")
            )
            message = f"{prefix} {len(self.tallies)} 个来源，新增 {added} 份。"
            if issues:
                message += f" {issues} 个来源需核对，请查看「来源状态」。"
            elif added:
                message += " 请在待勘误里核对邮箱与原文。"
            if full and not issues:
                self.result["lastSuccess"] = finished.isoformat(timespec="seconds")
            if self.extra:
                message += self.extra
        if self.mode not in PREVIEW:
            self.result.update(last=finished.isoformat(timespec="seconds"))
        self.result.update(stage=label, reason=message, run="", pulse=0)
        _set(self.d, STATUS, self.result)
        if self.mode not in PREVIEW and error not in (
            "locked",
            "occupied",
            "not_running",
            "not_found",
        ):
            self.d.log("微信主窗口 · " + label + " · 新增 " + str(added) + " 份")


def _select(cfg, mode, version, index):
    """Resolve one displayed row against exactly the reviewed configuration."""
    if mode != "one":
        if index is not None:
            raise ValueError("请重新选择微信操作。")
        return cfg
    if not version or cfg["version"] != version:
        raise ValueError("名单已更改，请重新核对。")
    rows = subscribers(cfg)
    if type(index) is not int or not 0 <= index < len(rows):
        raise ValueError("请从来源状态重新选择要补查的来源。")
    kind, name = rows[index]
    # Same config version for cancellation. The worker cannot see or activate
    # other groups or accounts, and a one-off never consumes the daily slot.
    chosen = {**cfg, "groups": [], "accounts": []}
    chosen[kind + "s"] = [name]
    return chosen


def validate_mode(d, mode, confirmed, now, version=None, *, index=None):
    cfg = config(d)
    if mode not in ("probe", "page", "all", "discover", "one"):
        raise ValueError("请重新选择微信操作。")
    if mode in ("all", "discover", "one") and confirmed is not True:
        raise ValueError("请先确认允许在微信内切换会话。")
    if mode not in PREVIEW and not subscribers(cfg):
        raise ValueError("请先设置接收名单。")
    if version is not None and version != cfg["version"]:
        raise ValueError("名单已更改，请重新核对。")
    _select(cfg, mode, version, index)
    if _busy(_get(d, STATUS), now):
        raise ValueError("主窗口正在检查。")
    return cfg["version"]


def run(d, mode, *, clock=None, driver=None, version=None, index=None):
    import desk
    from wx_walk import collect

    clock = clock or desk.now
    now = clock()
    if mode not in ("probe", "page", "all", "auto", "discover", "one"):
        raise ValueError("请选择微信检查方式。")
    with d.lock("wx-watch.lock"):
        cfg = config(d)
        if version is not None and cfg["version"] != version:
            raise ValueError("名单已更改，请重新核对。")
        cfg = _select(cfg, mode, version, index)
        if mode not in PREVIEW and not subscribers(cfg):
            return
        slot = ""
        if mode == "auto":
            active, _ = next_slot(d, cfg, now)
            if not active:
                return
            slot = active.isoformat(timespec="minutes")
        state = Session(d, mode, cfg, clock)
        error = ""
        try:
            state.stage("检查微信连接")
            (driver or collect)(state)
            state.check()
        except Pause as exc:
            error = exc.code
        except Exception:
            # An automation library exception can contain text from another app.
            # Never place that data in the program's log.
            error = "unavailable"
        finally:
            if slot:
                old = _get(d, SLOTS)
                st = {"version": cfg["version"]}
                if error in (
                    "occupied",
                    "locked",
                    "inactive",
                    "interrupted",
                    "not_running",
                    "not_found",
                    "minimized",
                    "timeout",
                    "changed",
                    "search_missing",
                    "time_limit",
                ):
                    st.update(
                        done=old.get("done", ""),
                        pending=slot,
                        retry=clock().timestamp()
                        + (90 if error in ("occupied", "interrupted") else 300),
                    )
                else:
                    st["done"] = slot
                _set(d, SLOTS, st)
            state.finish(error)
    return brief(d, clock())
