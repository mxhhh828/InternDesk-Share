"""从用户已导出的聊天记录提取独立招聘消息。时间采用北京时间。"""

import csv
import io
import json
import re
from datetime import date, datetime, timedelta, timezone

import letters
import picks

CN = timezone(timedelta(hours=8))
HISTORICAL = "历史群消息"
OLD_NOTE = "历史群消息，发布时间较早，先确认是否仍在招聘"
BAD_TIME = "群消息日期异常，请核对原始时间"
KINDS = (".txt", ".md", ".jsonl", ".csv", ".json", ".tsv")
TEXT_KEYS = (
    "text",
    "content",
    "message",
    "msg",
    "msgcontent",
    "strcontent",
    "消息内容",
    "内容",
    "正文",
    "文本",
    "消息",
)
DATE_KEYS = (
    "createtime",
    "createat",
    "createdat",
    "msgtime",
    "sendtime",
    "messagetime",
    "timestamp",
    "时间戳",
    "发送时间",
    "消息时间",
    "日期时间",
    "时间",
    "日期",
    "date",
    "time",
)
LINK_KEYS = ("shareurl", "url", "link", "链接")
FIELD_NAMES = set(TEXT_KEYS + LINK_KEYS)
DATE_LABEL = re.compile(
    r"截止|截至|投递|报名|申请时间|发布日|发布时|笔试|面试|入职|到岗|地址|工作时间|上班|下班|ddl|deadline",
    re.I,
)
RELEVANT = re.compile(
    r"实习|投研|行研|行业研究|研究助理|应聘|简历|证券研究所|投递方式|mp\.weixin\.qq\.com/s[/?]|"
    + picks.PATTERN,
    re.I,
)
DAY = r"20[0-9]{2}[-/.年][0-9]{1,2}[-/.月][0-9]{1,2}日?"
MARK = re.compile(
    r"(?m)^[ \t]*(?:-{3,}|={3,}|(?:[^\n\r]{0,50}?[ \t]+)?\[?(?P<day>"
    + DAY
    + r")[ T]\d\d?:\d\d(?::\d\d)?\]?(?:[ \t].{0,50})?)[ \t]*\r?$"
)
INLINE = re.compile(
    r"^[ \t]*\[?("
    + DAY
    + r")[ T]\d\d?:\d\d(?::\d\d)?\]?[ \t]+([^:：\n\r]{1,35})[:：][ \t]*(.+)$"
)


def column(name):
    return (
        re.sub(r"[\s_-]", "", name).lower().strip("\ufeff")
        if isinstance(name, str)
        else ""
    )


def day_of(value):
    if value is None or not str(value).strip():
        return ""
    value = str(value).strip()
    try:
        if re.fullmatch(r"\d{10}|\d{13}|\d{16}", value):
            scale = {10: 1, 13: 1_000, 16: 1_000_000}[len(value)]
            return datetime.fromtimestamp(int(value) / scale, CN).date().isoformat()
        if re.search(r"(?:Z|[+-]\d{2}:?\d{2})$", value) and ":" in value:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo:
                return dt.astimezone(CN).date().isoformat()
        match = re.match(r"^(20[0-9]{2})[-/.年](\d{1,2})[-/.月](\d{1,2})(?!\d)", value)
        if match:
            return date(*map(int, match.groups())).isoformat()
    except (ValueError, OverflowError, OSError):
        pass
    return "?"


def record(obj):
    if not isinstance(obj, dict):
        return "", ""
    d = {column(k): v for k, v in obj.items()}
    text = next(
        (d[k].strip() for k in TEXT_KEYS if isinstance(d.get(k), str) and d[k].strip()),
        "",
    )
    # 只识别适配的文章或公开招聘页，不打开其他卡片或个人资料。
    for k in LINK_KEYS:
        url = d.get(k)
        if (
            isinstance(url, str)
            and (
                re.fullmatch(r"https://mp\.weixin\.qq\.com/s[/?]\S{1,1600}", url)
                or picks.DETAIL.fullmatch(url)
            )
            and url not in text
        ):
            text = (text + "\n" + url).strip()
    rawtime = next((d[k] for k in DATE_KEYS if str(d.get(k) or "").strip()), "")
    return day_of(rawtime), text


def objects(raw, kind, warnings=None):
    if kind in (".csv", ".tsv"):
        reader = csv.DictReader(
            io.StringIO(raw), delimiter="\t" if kind == ".tsv" else ","
        )
        if not reader.fieldnames or not set(
            map(column, reader.fieldnames)
        ).intersection(FIELD_NAMES):
            raise ValueError("没有找到群聊内容列，请使用 text、content 或 消息内容")
        invalid = 0
        for row in reader:
            if None in row or None in row.values():
                invalid += 1
            else:
                yield row
        if invalid:
            note = f"表格有 {invalid} 行列数不一致，请用双引号包住有换行、逗号的内容"
            if warnings is not None:
                warnings.append(note)
            else:
                raise ValueError(note)
    elif kind == ".json":
        docs = json.loads(raw)
        if isinstance(docs, dict):
            docs = next(
                (
                    v
                    for k, v in docs.items()
                    if column(k)
                    in ("messages", "data", "msglist", "messagelist", "消息列表")
                    and isinstance(v, list)
                ),
                [docs],
            )
        if not isinstance(docs, list) or not any(
            isinstance(r, dict) and any(column(k) in FIELD_NAMES for k in r)
            for r in docs
        ):
            if docs == []:
                return
            raise ValueError("未识别 JSON 消息列表，请使用 messages 数组")
        yield from docs
    else:
        invalid = 0
        for line in raw.splitlines():
            if line.strip():
                try:
                    obj = json.loads(line)
                    if not isinstance(obj, dict) or not any(
                        column(k) in FIELD_NAMES for k in obj
                    ):
                        invalid += 1
                        continue
                    yield obj
                except ValueError:
                    invalid += 1
        if invalid:
            note = f"JSONL 有 {invalid} 行不完整，其他有效消息已保留，请核对导出文件"
            if warnings is not None:
                warnings.append(note)
            else:
                raise ValueError(note)


def text_records(raw):
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    # 同一行的时间、发言人和内容分开。保留消息正文，不保存发言人标识。
    pending = []
    current = ""
    for line in raw.splitlines():
        inline = INLINE.fullmatch(line)
        heading = MARK.fullmatch(line)
        if (
            heading
            and heading["day"]
            and (
                DATE_LABEL.search(line[: heading.start("day")])
                or (
                    not line[: heading.start("day")].strip(" \t[")
                    and pending
                    and re.search(
                        r"(?:截止(?:日期|时间)?|截至|投递时间|面试时间|DDL|deadline)\s*[:：]?\s*$",
                        pending[-1],
                        re.I,
                    )
                )
            )
        ):
            pending.append(line)
            continue
        if inline and (
            not RELEVANT.search(inline[2])
            and inline[2] not in ("工作内容", "岗位职责", "任职要求", "招聘信息")
        ):
            if pending:
                yield current, "\n".join(pending).strip()
            pending = [inline[3].strip()]
            current = day_of(inline[1])
        elif heading:
            if pending:
                yield current, "\n".join(pending).strip()
            current = day_of(heading["day"])
            pending = []
            if heading["day"]:
                tail = line[heading.end("day") :].strip()
                tail = re.sub(r"^[T ]?\d{1,2}:\d\d(?::\d\d)?\]?\s*", "", tail).strip()
                if RELEVANT.search(tail) and not re.fullmatch(
                    r".{1,26}(?:群|群聊|公众号)", tail
                ):
                    pending.append(tail)
        else:
            pending.append(line)
    if pending:
        yield current, "\n".join(pending).strip()


def messages(raw, kind, warnings=None):
    entries = (
        text_records(raw)
        if kind in (".md", ".txt")
        else (record(o) for o in objects(raw, kind, warnings))
    )
    for s, msg in entries:
        if not msg or not RELEVANT.search(msg):
            continue
        if len(msg) > 40000:
            raise ValueError("单条群消息过长，请按 --- 或原始时间分隔各条消息")
        yield s, msg


def batches(raw, kind, today, days, warnings=None):
    """同一次导出中优先保留日期较新的一份。截止时间明确、仍有效的旧帖保留人工核对。"""
    lower = (today - timedelta(days=days)).isoformat()
    recent = {}
    for stamp, msg in messages(raw, kind, warnings):
        identifier = letters.key(re.sub(r"\s+", "", letters.norm(msg)).lower())
        status = 0
        if stamp == "?" or stamp > today.isoformat():
            status = 1
        elif stamp and stamp < lower:
            due = letters.deadline(letters.norm(msg), date.fromisoformat(stamp))
            status = (
                2
                if "长期有效" in msg or due and due != "?" and due >= today.isoformat()
                else 3
            )
        priority = (status, 0 if stamp else 1)
        if identifier in recent:
            last, previous, _ = recent[identifier]
            if last < priority or (last == priority and previous >= stamp):
                continue
        recent[identifier] = (priority, stamp, msg)
    groups = {}
    for (status, _), day, msg in sorted(recent.values(), key=lambda entry: entry[0]):
        reason = ("", BAD_TIME, "较早的群消息仍有在招提示，请重新核实有效期", OLD_NOTE)[
            status
        ]
        groups.setdefault((day, reason), []).append(msg)
    for (day, reason), parts in groups.items():
        yield day, reason, "\n---\n".join(parts)
