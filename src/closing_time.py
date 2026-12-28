"""解析招聘公告中的绝对截止时间。无时刻时保留日期，出现歧义交由助理核对。"""

import re
import unicodedata
from datetime import date
from typing import NamedTuple

DAY = re.compile(
    r"(?<![\d.])(?:(20\d\d)[ \t]*[./年-][ \t]*)?(\d{1,2})[ \t]*[./月-][ \t]*(\d{1,2})(?!\d)(?:[ \t]*[日号])?"
)
COMPACT = re.compile(r"(?<!\d)(20\d\d)(\d\d)(\d\d)(?!\d)")
PREFIX = re.compile(
    r"(?:截止(?:时间|日期|日|至|到)?|截至(?:时间|日期|至)?|DDL|deadline|(?:投递|报名|申请)时间(?:为)?[^。\n]{0,18}?(?:至|到)|即日起至)"
    r"(?:[\s:为至到、,】\]\(]*(?:北京时间\)?)?[\s:]*)$",
    re.I,
)
CLOCK = re.compile(
    r"[ \t]*(?:\(?[ \t]*(?:周|星期)[一二三四五六日天][ \t]*\)?[ \t]*)?"
    r"(?:\(?北京时间\)?[ \t]*)?(凌晨|早上|上午|中午|下午|傍晚|晚上|晚)?[ \t]*"
    r"(\d{1,2})(?:[ \t]*:[ \t]*(\d{1,2})(?!\d)(?::(\d{1,2})(?!\d))?|[ \t]*[时点][ \t]*(?:(半|\d{1,2})分?)?)"
    r"[ \t]*(am|pm)?",
    re.I,
)
END = re.compile(r"^[ \t]*(?:(?:为|申请|报名|投递)?(?:截止|截至)|(?:以|之)?前(?!后))")
IGNORE_DATE = re.compile(
    r"^[ \t]*(?:(?:以|之)?前)?(?:能|可|可以|必须|需|在|尽快|正式|现场|保证|来|能保证|可保证|完成){0,4}(?:到岗|上岗|到职|报到|报道|入职|毕业|开始实习|在岗|返校|离职|实习结束)"
)
ZONES = re.compile(
    r"美东|美西|纽约时间|伦敦时间|当地时间|格林尼治|UTC|GMT|PST|PDT|EST\b|EDT\b", re.I
)
UNCLEAR = re.compile(
    r"^[ \t]*(?:凌晨|早上|上午|中午|下午|傍晚|晚上|晚|[0-9]{1,2}(?:点|时|:))"
)


class Cutoff(NamedTuple):
    day: str = ""
    minute: int | None = None

    @property
    def label(self):
        if self.minute is None:
            return self.day or "未注明"
        return f"{self.day} {self.minute // 60:02}:{self.minute % 60:02}"

    def key(self):
        return self.day or "9999-12-31", (
            self.minute if self.minute is not None else 1440
        )


def time_of(h):
    period, hour, minute, seconds, zh, english = h.groups()
    hour = int(hour)
    minute = int(minute or (30 if zh == "半" else zh or 0))
    if (
        hour > 24
        or minute > 59
        or int(seconds or 0) > 59
        or hour == 24
        and (minute or int(seconds or 0))
    ):
        return -1
    if english:
        if period or not 1 <= hour <= 12:
            return -1
        hour = hour % 12 + (12 if english.lower() == "pm" else 0)
    elif period in ("下午", "晚上", "晚", "傍晚"):
        if 0 < hour < 12:
            hour += 12
        if hour == 0 or hour == 12 and period in ("晚上", "晚"):
            return -1
    elif period == "中午" and 1 <= hour <= 2:
        hour += 12
    elif period in ("凌晨", "早上", "上午"):
        if hour > 12:
            return -1
        if hour == 12 and period == "凌晨":
            hour = 0
    return hour * 60 + minute


def parse(raw, today):
    s = unicodedata.normalize("NFKC", raw).replace("\u200b", "").replace("\r", "")
    hits = set()
    for pattern in (DAY, COMPACT):
        for m in pattern.finditer(s):
            before = s[max(0, m.start() - 60) : m.start()]
            after = s[m.end() : m.end() + 60]
            clock = CLOCK.match(after)
            rest = after[clock.end() :] if clock else after
            explicit = PREFIX.search(before)
            if not explicit:
                if not END.match(rest) or IGNORE_DATE.match(rest):
                    continue
                if re.search(
                    r"(?:到岗|入职|毕业|报到|到职|实习开始)(?:时间|日期)?\s*[:为在]?\s*$",
                    before,
                ):
                    continue
            y, mo, day = m.groups()
            try:
                day = date(
                    int(y or today.year + (today.month == 12 and int(mo) <= 2)),
                    int(mo),
                    int(day),
                ).isoformat()
            except ValueError:
                return Cutoff("?")
            if ZONES.search(before[-12:] + after.split("\n", 1)[0][:26]):
                return Cutoff("?")
            minute = time_of(clock) if clock else None
            if minute == -1 or not clock and UNCLEAR.match(after):
                return Cutoff("?")
            if clock and re.match(r"^\s*(?:[~\-至到]\s*\d{1,2}\s*[:时点]|:\d)", rest):
                return Cutoff("?")
            hits.add(Cutoff(day, minute))
    if not hits:
        return Cutoff()
    if (
        len({item.day for item in hits}) != 1
        or len({item.minute for item in hits if item.minute != None}) > 1
    ):
        return Cutoff("?")
    return min(hits, key=Cutoff.key)


def for_job(j):
    """使用岗位最初录入日解析跨年日期，已有日期与新规则冲突时暂停。"""
    saved = j["due"] or ""
    parsed = parse(j["raw"], date.fromisoformat(j["created"][:10]))
    if saved and parsed.day and saved != parsed.day:
        return Cutoff("?")
    return parsed if parsed.day else Cutoff(saved)


def hold_reason(cut, t, manual=False):
    if cut.day == "?":
        return "截止日期无效或不明确，请按原文核对后补录"
    if not cut.day:
        return ""
    day = t.date().isoformat()
    if cut.day < day:
        return "截止日期已过。若有延期，请按最新公告补录。"
    if cut.day == day:
        if cut.minute is None and not manual:
            return "已到截止日，未注明具体时刻，请核对"
        if cut.minute is not None and cut.minute <= t.hour * 60 + t.minute:
            return "已过截止时刻 " + cut.label
    return ""
