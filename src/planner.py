"""预估现有待发岗位的顺序与最早时段。只读本机文件和台账，不查邮箱。"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import NamedTuple

import mail_guard
import post
from desk import in_window
from letters import carbon_copy, finance_label


class Row(NamedTuple):
    id: int
    role: str
    priority: str
    cutoff: str
    when: datetime | None
    note: str


def occupied(d, day):
    return d.q(
        "select count(*) from jobs where sent like ? and state in ('已投','发送中','待核实')",
        (day.isoformat() + "%",),
    ).fetchone()[0]


def slots(d, c, t):
    """按一分钟一封的常驻节奏估计。多个时间段有交集时只计算一次。"""
    last = float(d.value("lastsend") or 0)
    earliest = t
    if -60 <= t.timestamp() - last < 54:
        earliest = datetime.fromtimestamp(last + 54, t.tzinfo)
    begin = t.date()
    days = (date.fromisoformat(c["有效至"]) - begin).days + 1
    starts = sorted({int(a[:2]) * 60 + int(a[3:]) for a in c["发送时刻"]})
    for n in range(max(0, days)):
        day = begin + timedelta(days=n)
        free = c["单日上限"] - occupied(d, day)
        if free <= 0:
            continue
        end = 0
        midnight = datetime.combine(day, datetime.min.time(), t.tzinfo)
        for start in starts:
            opened = midnight + timedelta(minutes=start)
            if not in_window(c, opened):
                break
            until = min(1440, start + c["窗口分钟"])
            for minute in range(max(start, end), until):
                if free <= 0:
                    break
                when = midnight + timedelta(minutes=minute)
                if when.replace(second=59, microsecond=999999) < earliest:
                    continue
                yield max(when, earliest)
                free -= 1
            end = max(end, until)
            if free <= 0:
                break


def estimate(d, c, t):
    jobs = d.ranked()
    if not jobs:
        return []
    pdf = (d.root / "简历.pdf").read_bytes()
    profile = d.profile(c, pdf)
    schedule = slots(d, c, t)
    moment = next(schedule, None)
    prior = defaultdict(list)
    rows = []
    # PDF 文件只读取一次。预览只用小占位做收件人、标题、抄送和文件名校验。
    valid = (
        pdf.startswith(b"%PDF-")
        and len(pdf) <= 15 * 1024 * 1024
        and b"%%EOF" in pdf[-2048:]
    )
    for j, cut in jobs:
        addresses = post.recipients(j["addr"])
        previous = [item for addr in addresses for item in prior[addr]]
        note = d.pending_reason(c, j, profile, moment or t, cut, previous)
        if not note and not valid:
            note = "请核对简历 PDF"
        if not note and moment is None:
            note = "有效期内已无时段"
        if not note:
            try:
                post.compose(
                    c,
                    j["addr"],
                    j["subject"],
                    j["body"],
                    b"%PDF-1.7\n%%EOF",
                    j["filename"],
                    paired=bool(j["manual"]),
                    cc=carbon_copy(j["raw"]),
                )
            except ValueError as exc:
                note = str(exc)
        priority = finance_label(j["role"], j["score"])
        rows.append(
            Row(
                j["id"],
                j["role"],
                priority,
                cut.label,
                None if note else moment,
                note or ("已人工核对" if j["manual"] else "待发前复核"),
            )
        )
        if not note:
            for addr in addresses:
                prior[addr].append(j)
            moment = next(schedule, None)
    return rows


def summary(d, c, t):
    left = max(c["单日上限"] - occupied(d, t.date()), 0)
    reasons = mail_guard.notices(d, t)
    if not c["自动投递"]:
        reasons.append("投递开关关闭")
    if d.pause.exists():
        reasons.append("已暂停")
    if not d.secret.exists():
        reasons.append("未配置授权码")
    if not (d.value("hist") or d.value("history_ack")):
        reasons.append("未同步历史")
    elif d.value("hist_retry") or d.scan_incomplete():
        reasons.append("邮箱同步未完成")
    if c["有效至"] < t.date().isoformat():
        reasons.append("安排已过期")
    return f"今日剩余名额 {left}/{c['单日上限']}    ·    " + (
        "仅作预演，" + "、".join(reasons)
        if reasons
        else "实际发信前会再次检查邮箱与截止时间"
    )


def preview(d, c, t, options):
    """对编辑中的时段做只读预演，绝不写配置、停止或放行申请。"""
    import re

    allowed = ("窗口分钟", "单日上限", "发送时刻", "来源有效天数", "仅自动投优先岗")
    if not isinstance(options, dict) or set(options) - set(allowed):
        raise ValueError("预演只支持修改时段、上限、投递范围和来源天数。")
    if "仅自动投优先岗" in options and type(options["仅自动投优先岗"]) is not bool:
        raise ValueError("请用开关设置投递范围。")
    candidate = {**c, **options}
    starts = candidate["发送时刻"]
    if (
        not isinstance(starts, list)
        or not starts
        or len(starts) > 120
        or not all(
            isinstance(s, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", s)
            for s in starts
        )
    ):
        raise ValueError("请按 09:00 格式填写发送时刻。")
    for k in ("窗口分钟", "单日上限", "来源有效天数"):
        if type(candidate[k]) != int or candidate[k] < 1:
            raise ValueError(k + " 需要正整数。")
    if candidate["窗口分钟"] > 1440:
        raise ValueError("窗口长度不能超过一天。")
    windows = set()
    for s in starts:
        minute = int(s[:2]) * 60 + int(s[3:])
        windows.update(range(minute, min(1440, minute + candidate["窗口分钟"])))
    rows = estimate(d, candidate, t)
    dated = [r.when for r in rows if r.when]
    byday = defaultdict(int)
    for r in dated:
        byday[r.date().isoformat()] += 1
    return dict(
        capacity=min(len(windows), candidate["单日上限"]),
        all=len(rows),
        held=len(rows) - len(dated),
        priority_only=sum(r.note == "当前仅自动投优先岗" for r in rows),
        preferred=sum(bool(r.when and r.priority == "优先") for r in rows),
        days=list(byday.items()),
        first=dated[0].isoformat() if dated else "",
        last=dated[-1].isoformat() if dated else "",
        overlap=len(windows) < len(starts) * candidate["窗口分钟"],
    )
