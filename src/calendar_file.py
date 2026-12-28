"""按本人操作导出 iCalendar 文件，不访问日历服务。RFC 5545。"""

import re
from datetime import timezone
from pathlib import Path
from uuid import uuid4

import followup as follow


def fold(line):
    """UTF-8 字符不可切开。续行首空格也计入 75 字节。"""
    if any(ord(c) < 32 or ord(c) == 127 for c in line):
        raise ValueError("日历字段不允许控制字符")
    result = []
    piece = bytearray()
    for char in line:
        raw = char.encode("utf8")
        if len(piece) + len(raw) > 75:
            result.append(bytes(piece))
            piece = bytearray(b" ")
        piece.extend(raw)
    result.append(bytes(piece))
    return b"\r\n".join(result) + b"\r\n"


def utc(when):
    return when.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def export_bytes(d, row, t):
    """只导出已确认时间的单个事项。用随机标识支持跨设备识别且不导出个人信息。"""
    when = follow.parse(row["due"])
    if (
        not when
        or row["state"] != follow.ACTIVE
        or row["step"] not in follow.STEPS
        or any(type(row[k]) != int or row[k] < 0 for k in ("id", "version", "job_id"))
    ):
        raise ValueError("请先选择进行中、时间已确定的事项")

    def stable_uid():
        follow.check_current(d, row)
        d.q(
            "insert or ignore into calendar_keys(task,uid) values(?,?)",
            (row["id"], uuid4().hex),
        )
        token = d.q(
            "select uid from calendar_keys where task=?", (row["id"],)
        ).fetchone()[0]
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            raise ValueError("请检查台账中的日历标识")
        return token

    uid = follow._commit(d, stable_uid)
    ref = f"申请 #{row['job_id']} · " if row["job_id"] else ""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//InternDesk//Follow-up//ZH",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:{uid}@interndesk.invalid",
        "DTSTAMP:" + utc(t),
        "DTSTART:" + utc(when),
        "SEQUENCE:" + str(row["version"]),
        "CLASS:PRIVATE",
        "TRANSP:TRANSPARENT",
        f"SUMMARY:{row['step']} · 跟进 #{row['id']}",
        f"DESCRIPTION:{ref}北京时间 {follow.minute(when)}。请在投递台核对原信和最新安排。",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return b"".join(map(fold, lines))


def write(d, row, t, path):
    path = Path(path)
    if path.suffix.lower() != ".ics" or ":" in path.name:
        raise ValueError("文件名应以 .ics 结尾")
    data = export_bytes(d, row, t)
    try:
        with path.open("xb") as f:
            f.write(data)
    except FileExistsError:
        raise ValueError("已有同名文件，请选择新文件名。") from None
