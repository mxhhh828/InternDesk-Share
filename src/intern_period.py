"""识别招聘方给出的入职窗口，供岗位库筛选。纯本地，不修改投递和档案。

>>> day = date(2026, 12, 27)
>>> winter = (date(2027, 1, 1), date(2027, 2, 28))
>>> match("2027暑期实习，1月20日网申截止", *winter, today=day)["status"]
'miss'
>>> match("一月中下旬可到岗，每周4天，至少6个月", *winter, today=day)["status"]
'match'
>>> match("日常实习，入职时间面议", *winter, today=day)["status"]
'check'

区间含首尾，单侧限制的未知端为空字符串。只解释首次到岗时间，不能用
实习期间中途的月份推断可入职，也不能把招聘、投递或毕业日当入职日。
"""

from __future__ import annotations

import re
import unicodedata
from calendar import monthrange
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import lru_cache

# 月份只是面向学生的筛选约定，并非校历，若原文有确切日期则优先采用。
SEASONS = {
    "winter": (1, 2, "寒假"),
    "spring": (3, 5, "春季"),
    "summer": (6, 8, "暑期"),
    "autumn": (9, 11, "秋季"),
}
_ALIASES = {
    "winter": ("寒假", "寒期", "冬季", "冬期", "winter"),
    "spring": ("春季", "春期", "spring"),
    "summer": ("暑期", "暑假", "夏季", "夏期", "summer"),
    "autumn": ("秋季", "秋期", "autumn", "fall"),
}
_SEASON = {word: k for k, names in _ALIASES.items() for word in names}
_BOTH = r"寒(?:、|或|和|/)?暑(?:假|期)"
_NUM = r"(?:[0-9]{1,2}|[零〇一二两三四五六七八九十]{1,3})"
_YEAR = r"(?:20[0-9]{2}年?|二[〇零一二三四五六七八九]{3}年|[2-4][0-9]年|今年|本年|明年|来年|次年|翌年|后年)"
_YEAR_RE = re.compile(_YEAR)
_YEAR_OFFSETS = {
    "今年": 0,
    "本年": 0,
    "明年": 1,
    "来年": 1,
    "次年": 1,
    "翌年": 1,
    "后年": 2,
}
_PART = r"(?:中下旬|上中旬|中上旬|上半月|下半月|上旬|中旬|下旬|月初|月中|月底|月末|初|中(?!心|介|期)|底|末)"
_UNIT = rf"(?:{_PART}|{_NUM}(?:日|号|(?=[~\-至到起之以或、前后入能可上]|$)))"
_DASH = r"(?:[-~—–－～―]+|至|到|to|through)"
_OR = r"(?:或(?:者)?|/|、|以及|和|与|及|及其|择一|或是|亦可|或者是|也可|均可)"
_MONTH_PART = rf"{_NUM}月(?:份)?(?:{_UNIT})?"
_ENG_NAMES = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
_ENG_MONTH = "(?:" + "|".join(_ENG_NAMES + [w[:3] for w in _ENG_NAMES]) + ")"
_ENG_DATE = (
    rf"(20[0-9]{{2}})?(?:([0-9]{{1,2}})(?:st|nd|rd|th)?)?({_ENG_MONTH})\.?"
    r"(?:(?!20[0-9]{2})([0-9]{1,2})(?:st|nd|rd|th)?)?(20[0-9]{2})?(?!\d)"
)
_ENG_RE = re.compile(_ENG_DATE, re.IGNORECASE)
_ENG_COMMA = re.compile(
    rf"({_ENG_MONTH}\.?\s*\d{{1,2}}(?:st|nd|rd|th)?),\s*(?=20[0-9]{{2}})", re.IGNORECASE
)
_TOKEN = re.compile(
    rf"(?<!\d)(?:"
    rf"(?P<both>{_YEAR}?{_BOTH})"
    rf"|(?P<season>{_YEAR}?(?:{'|'.join(_SEASON)})(?:20[0-9]{{2}}(?![\d届级]))?)"
    rf"|(?P<iso>20[0-9]{{2}}[-/.][0-9]{{1,2}}(?:[-/.][0-9]{{1,2}})?(?![\d月]))"
    rf"|(?P<compact>20[0-9]{{6}}(?!\d))"
    rf"|(?P<english>{_ENG_DATE})"
    rf"|(?P<quarter>(?:{_YEAR})?(?:第?[一二三四1234]季度|Q[1-4]|[上下]半年)(?:20[0-9]{{2}}(?![\d届级]))?)"
    rf"|(?P<month>{_YEAR}?{_MONTH_PART})"
    rf"|(?P<shortmonth>{_YEAR}?{_NUM}(?=(?:{_DASH}|{_OR}){_MONTH_PART}))"
    rf"|(?P<shortday>{_NUM}(?:日|号)(?![常期]))"
    rf"|(?P<shortpart>(?<=[~—–―至到和或、/\-]){_PART})"
    rf"|(?P<md>[0-9]{{1,2}}[./-][0-9]{{1,2}}(?:日|号)?(?![\d月个天周年%]))"
    rf"|(?P<relative>(?:本|下个?|这个?)月(?:份)?(?:{_UNIT})?|本周|下周|本星期|下星期|今天|明天|今日|明日|后天|{_NUM}(?:天|周)内)"
    rf")",
    re.IGNORECASE,
)
_LATER = re.compile(r"最早|不早于|不得早于|最快")
_EARLY = re.compile(r"最迟|最晚|不晚于|不迟于|不得晚于|不得迟于|不超过|不得超过")
# 只有日期与起始词之间全部是时间修饰语才绑定。不能跨到「毕业」「笔试」等其他事件。
_START = (
    r"到岗(?:位)?|入职|上岗|到职|入组|入岗|入司|报到|报道(?:时间|日期)|开始上班|正式上班|开始工作|开始(?:正式)?实习|"
    r"实习(?:开始|起始|起算|启动)|可实习时间|到公司实习|"
    r"start(?:ing)?date|onboard(?:ing)?|availablefrom|commenc(?:e|ing)|starting|(?:internship|expected)start(?:date)?|startsin"
)
_PERIOD = r"实习(?:时间|日期|起止|期限|期间|周期|时段|安排|档期|期(?!限))|工作(?:起始|时间)|internship(?:period|dates?)"
_EVENT = re.compile(rf"(?P<start>{_START})|(?P<period>{_PERIOD})", re.IGNORECASE)
_BRIDGE = re.compile(
    r"(?:[【】()<>:：\[\]*·•【】及上下~]|时间|月份|日期|时点|要求|安排|为|在|于|自|从|"
    r"需|要|须|得|按|能|可|能否|可以|能够|接受|保证|正式|全职|全勤|现场|线下|线上|之间|期间|"
    r"统一|集中|开始|起|为期|左右|前后|之|以|或|前|后|内|底|月底|末|下旬|上旬|中旬|任选|可选|"
    r"最迟|最晚|最早|最快|不早于|不得早于|不迟于|不晚于|不得晚于|不得迟于|不超过|不得超过|"
    r"有望|约|预计|计划|暂定|初定|定于|拟定|拟|希望|建议|尽量|最好|优先|尽快|都|皆|均|即|随时|将|"
    r"即可|起始|截至|截止|开|分批|分批次|年|过后|\((?:春节|元旦|过年|开学|放假)(?:前后|后|前|期间)\)|"
    r"on|from|in|by|after|before){0,12}\Z",
    re.IGNORECASE,
)
_OUTSIDE = re.compile(
    r"(?:申请|投递|网申|报名|招聘|招募|宣讲|笔试|面试|公示|公布|发布|刊发|推送|更新|转发|"
    r"提交|截止|截至|递交|简历|校招|春招|秋招|毕业|结业|返校|留用|转正|结束|离职|入学|拿到学位|"
    r"回顾|复盘|收到|录取|答辩|学期结束|实习截止|deadline|apply|applications?|posted|graduation)"
    r"(?:时间|日期|安排|年度|日|至|于|为|在|自|从|截至|截止|起止|前|后|内|:|【|】|\[|\]|\(|\)|by|on){0,6}$",
    re.IGNORECASE,
)
_OTHER_SIDE = re.compile(
    r"^(?:起|前|后|之前|之后|底|末|开始|截止|开启|开放|为|进行|正式|统一|可|的){0,5}"
    r"(?:网申|报名|笔试|面试|发布|推送|截止|投递|申请|毕业|录取|入学|实习结束|实习截止|完成实习|离职|返校|转正|答辩|宣讲|招聘会|招生)"
)
_FORMAT = re.compile(
    r"(?:标题|主题|邮件名|示例|样例|例如|举例|模板|如[:(]|格式如|命名|落款|请注明|请标明|署名|请填写|填入|填写示范|eg[.:])",
    re.IGNORECASE,
)
_NEG = re.compile(
    r"(?:不(?:考虑|招(?:收)?|限于?|限制|接受|支持|安排|是|能|可以|可|要|含|包括)|非|谢绝|暂无|暂不|无需|除去|排除|没有)"
    r"(?:仅|只|纯|在|于|招|招收|短期|和|或|及|以及|/|、|的|是|可|能|有|做|今年|明年|来|实习|:|【|\(|[0-9]{4}年?){0,4}$"
)
_SEASON_RIGHT = re.compile(
    r"^(?:假期|档|期间|阶段|班|招募|招收|开放)?"
    r"(?:[^\s,;。!？#]{0,12}?(?:实习|见习|实践|研习|入职|入组|到岗|到职|岗位|项目|上岗|"
    r"研究助理|行研|投研|分析师|招实习|intern|analyst|placement|associate|program))",
    re.IGNORECASE,
)
_SEASON_NO = re.compile(
    r"^(?:期间|档)?(?:(?:短期)?(?:实习生?|到岗|入职)?(?:不接受|不招|不可|不予|不考虑|不收|暂停|已停招)|"
    r"招聘季|招聘时间|宣讲|校招|申请期|面试|笔试|开放申请|开放(?:寒|暑|春季|秋季)|投递|发布|"
    r"简历|实习生?招聘会|(?:项目|实习|实习生|见习|兼职|项目实习)(?:的|工作|相关)?"
    r"(?:经历|背景|经验|证明|收获|留用结果|复盘|总结|分享|回顾|而非|转正|结束|留任|答辩|offer|转正))",
    re.IGNORECASE,
)
_SOFT = re.compile(
    r"优先|为佳|最好|更佳|倾向|首选|理想|可协商|可商议|可调整|不限|灵活|为宜|建议|尽量|可沟通|可另议"
)
_FLEX = re.compile(
    r"均可|都可|皆可|任选|二选一|择一|不同批|两批|多批|第一批|第二批|分批|可选|也可|另有|可提前|或者|可任选|(?:到岗|入职|上岗|入组|实习)或"
)
_HOLIDAY = re.compile(
    r"(?:春节|过年|农历新年|年后|年前|节后|节前|开学|放假|元旦)(?:前后|后|前|起|之后|之前|期间|左右)?"
)
_NOW = re.compile(
    rf"(?:即刻|立即|马上|尽快|尽早|随时|近期|即日|立刻|快速|本月|下月|年前|年后)(?:可|能|起|正式|开始|线上|线下|来|安排|可立即){{0,3}}(?:{_START}|实习(?!生))"
    rf"|(?:{_START}|{_PERIOD})(?:日期|时间|安排|要求|:|为|请|需|须|越快越好|希望|最好){{0,5}}(?:尽快|立即|随时|即刻|越快越好|马上|近期|即日)"
    r"|asap|急需到岗|可立即上班",
    re.IGNORECASE,
)
_ROLLING = re.compile(
    r"日常(?:实习|岗|见习)|长期(?:实习|招募|招聘|开放|招收)|滚动(?:录取|招聘|招募|开放|安排|入职)|"
    r"全年(?:均可|可|都可|招聘|招募|开放|实习|招聘|到岗)|常年(?:开放|招募|招聘)|"
    r"(?:实习时间|入职|到岗)(?:时间|日期|要求|:|可|均)?(?:不限|灵活|待定|随时|可商议|面议|均可|可协商|可沟通|可灵活|另议)"
)
_LINK = re.compile(
    r"(?:https?://|www\.|mp\.weixin\.qq\.com/)[^\s,。；，;<>（）【】]+", re.IGNORECASE
)
_CONTACT = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,96}@[A-Za-z0-9._-]+|(?<!\d)(?:\+?86[ .-]?)?1[3-9](?:[ .-]?\d){9}(?!\d)"
)
_BREAK = re.compile(r"[\r\n，,。;；!！?？|]+")
_RELATIVE_EVIDENCE = re.compile(
    rf"(?:本|下个?|这个?)(?:星期|周|月)|今天|明天|今日|明日|后天|{_NUM}(?:天|周)内|明年|今年|后年"
)
_DAY = timedelta(days=1)
_CN = str.maketrans("〇零一二两三四五六七八九", "001223456789")


@dataclass(frozen=True, slots=True)
class _Point:
    start: date
    end: date
    kind: str = "explicit"
    precise: bool = False
    guessed: bool = False


@dataclass(frozen=True, slots=True)
class _Cue:
    start: date | None
    end: date | None
    kind: str
    quote: str
    soft: bool = False
    inferred: bool = False
    period: bool = False
    option: bool = False


@dataclass(frozen=True, slots=True)
class _Reading:
    cues: tuple[_Cue, ...]
    kind: str
    label: str
    evidence: str
    reason: str
    uncertain: bool = False


def _n(token):
    token = token.translate(_CN)
    if "十" not in token:
        return int(token)
    high, low = token.split("十")
    return int(high or 1) * 10 + int(low or 0)


def _year(raw, origin):
    if raw in _YEAR_OFFSETS:
        return origin.year + _YEAR_OFFSETS[raw]
    yr = _n(raw.removesuffix("年"))
    return yr + 2000 if yr < 100 else yr


def _month(year, month, part=""):
    last = monthrange(year, month)[1]
    part = part.lstrip("月")
    if not part:
        lo, hi = 1, last
    elif part in ("初", "上旬"):
        lo, hi = 1, 10
    elif part in ("中", "中旬"):
        lo, hi = 11, 20
    elif part in ("上中旬", "中上旬"):
        lo, hi = 1, 20
    elif part == "中下旬":
        lo, hi = 11, last
    elif part in ("下旬", "底", "末"):
        lo, hi = 21, last
    elif part == "上半月":
        lo, hi = 1, 15
    elif part == "下半月":
        lo, hi = 16, last
    else:
        lo = hi = _n(part.rstrip("日号"))
    return _Point(date(year, month, lo), date(year, month, hi), precise=lo == hi)


def _relative(raw, base):
    if raw.endswith(("周内", "天内")):
        days = _n(raw[:-2]) * (7 if raw.endswith("周内") else 1)
        if not 1 <= days <= 60:
            raise ValueError
        return _Point(base, base + timedelta(days=days))
    if "周" in raw or "星期" in raw:
        monday = base - timedelta(days=base.weekday())
        if raw.startswith("下"):
            monday += timedelta(days=7)
        return _Point(max(base, monday), monday + timedelta(days=6))
    if "月" in raw:
        m = base.month + int(raw[0] == "下")
        out = _month(
            base.year + (m - 1) // 12,
            (m - 1) % 12 + 1,
            raw.split("月", 1)[1].lstrip("份"),
        )
        return out
    day = base + timedelta(days={"后天": 2, "明日": 1, "明天": 1}.get(raw, 0))
    return _Point(day, day, precise=True)


def _point(m, origin, previous=None, *, season=None, option=False):
    raw = m.group().lower()
    typ = m.lastgroup
    if typ == "relative":
        return _relative(raw, origin)
    if typ in ("shortday", "shortpart"):
        if not previous:
            raise ValueError
        return _month(previous.start.year, previous.start.month, raw)
    yr_match = _YEAR_RE.match(raw)
    year = _year(yr_match.group(), origin) if yr_match else None
    if previous and yr_match and yr_match.group() in ("次年", "翌年"):
        year = previous.start.year + 1
    token = raw[yr_match.end() :] if yr_match else raw
    part = ""
    if typ == "english":
        begin, day, name, post, finish = _ENG_RE.fullmatch(raw).groups()
        if day and post or begin and finish:
            raise ValueError
        year = int(begin or finish) if begin or finish else None
        month = next(i for i, v in enumerate(_ENG_NAMES, 1) if v.startswith(name))
        part = day or post or ""
    elif typ in ("iso", "compact", "md"):
        fields = (
            [raw[:4], raw[4:6], raw[6:]]
            if typ == "compact"
            else re.split(r"[./-]", raw)
        )
        if len(fields[0]) == 4:
            year = int(fields.pop(0))
        month = int(fields[0])
        if len(fields) > 1:
            part = fields[1]
    elif typ in ("both", "season", "quarter"):
        if token[-4:].isdigit():
            year = int(token[-4:])
            token = token[:-4]
        if typ == "quarter":
            if token in ("上半年", "下半年"):
                month = 1 if token == "上半年" else 7
                span = 6
            else:
                quarter = _n(
                    token.removeprefix("第").removeprefix("q").removesuffix("季度")
                )
                month = quarter * 3 - 2
                span = 3
            end_month = month + span - 1
            year = year or origin.year + int(origin.month - end_month > 2)
            return _Point(
                date(year, month, 1),
                _month(year, end_month).end,
                guessed=not yr_match and not raw[-4:].isdigit(),
            )
        season = season or _SEASON[token]
        month, _, _ = SEASONS[season]
    elif typ == "shortmonth":
        month = _n(token)
    else:
        marker, part = token.split("月", 1)
        month = _n(marker)
        part = part.lstrip("份")
    last = SEASONS[season][1] if season else month
    inferred = year is None
    if year is None:
        if previous and option and not previous.guessed:
            # 当前年底的“两批入职，2026年12月底或1月初”省略了第二批年份。
            rolls = (
                previous.start.year == origin.year
                and previous.start.month >= 11
                and month <= 2
            )
            year = previous.start.year + int(rolls)
        elif previous and not option:
            year = previous.start.year + int(month < previous.start.month)
        else:
            # 不把刚过去的一月公告滚动到下一年。遇到年底预招下一届时跨年。
            year = origin.year + int(origin.month - last > 2)
    if not 2000 <= year <= 2100:
        raise ValueError
    if season:
        return _Point(
            date(year, month, 1), _month(year, last).end, season, guessed=inferred
        )
    return replace(_month(year, month, part), guessed=inferred)


_RANGE = re.compile(rf"{_DASH}(?:同年|次年)?\Z", re.IGNORECASE)
_CHOICES = re.compile(rf"{_OR}(?:分别|在|于)?\Z")
_JOB = re.compile(
    r"实习|研究助理|投研|行研|实训|见习|岗位|计划|项目|实务|intern|analyst",
    re.IGNORECASE,
)
_PERIOD_AFTER = re.compile(
    r"^(?:期间|在岗|可|能|起|开始|全职|全天|线下|参加|进行|连续|现场|均可|两批|分批|任选){0,4}实习(?!生(?:招聘|公告|招募)|经历|总结|证明|招聘|信息|推荐|汇总|岗位|内推|分享|机会|公告|生招聘会)"
)
_NO_DATE = re.compile(
    r"^(?:以上|以下|起步|及以上|以内|或以上|以上|个月|周|个工作日|天|小时|纪要|工作日|次|薪|补贴|工资|报告|更新)"
)
_BOUND_RIGHT = re.compile(
    r"(?:最早|最快|最晚|最迟|不迟于|不晚于|不早于|不得早于|不得晚于|不超过|不得超过)[在于:]*$"
)
_SINGLE_FUTURE = re.compile(r"^(?:及以?后|及之后|以后|之后|过后|后(?!续)|开始可|起)")
_SINGLE_PAST = re.compile(r"^(?:及以?前|及之前|以前|之前|前)")
_EVIDENCE_PRIVATE = re.compile(
    r"[@＠]|https?[:：]|www\.|\d{9,}|(?:\d[ .-]?){3,4}[- ]\d{7,8}|[\r\n]", re.IGNORECASE
)


def _boundaries(before, after):
    """只在日期旁短距离内寻找同一个事件的起始词，避免跨到旁边的日期。"""
    left = right = None
    for anchor in _EVENT.finditer(before[-30:]):
        bridge = before[-30:][anchor.end() :]
        if len(bridge) <= 16 and _BRIDGE.fullmatch(bridge):
            left = (anchor.lastgroup, anchor.group() + bridge)
    anchor = _EVENT.search(after[:30])
    if anchor and anchor.start() <= 16 and _BRIDGE.fullmatch(after[: anchor.start()]):
        right = (anchor.lastgroup, after[: anchor.end()])
    return left, right


def _join(a, b):
    if _RANGE.fullmatch(a):
        return "range"
    if _CHOICES.fullmatch(a) or a == "" and b in ("season", "both"):
        return "options"
    return ""


def _groups(line):
    tokens = []
    joins = []
    # 密集数字或损坏的粘贴文本不应挤占工作台。
    for i, token in enumerate(_TOKEN.finditer(line)):
        if i >= 80:
            break
        if tokens:
            gap = line[tokens[-1].end() : token.start()]
            how = _join(gap, token.lastgroup)
            if not how or len(tokens) >= 8:
                yield tokens, joins
                tokens = []
                joins = []
            else:
                joins.append(how)
        tokens.append(token)
    if tokens:
        yield tokens, joins


def _is_season_hint(before, after):
    if _SEASON_NO.match(after) or _OTHER_SIDE.match(after):
        return False
    if re.search(
        r"(?:参加过|曾参加|曾参与|参与过|曾在|往年|此前|已完成|上段|上一段|去年|上个|具备|拥有|有过|结束|参加完)$",
        before,
    ):
        return False
    if re.search(
        r"(?:实习|见习|项目).{0,5}(?:经历|经验|收获|背景|复盘|总结|结束后|优先留用)",
        after[:20],
    ):
        return False
    if re.search(
        r"实习生?招聘(?:时间|日期|宣讲|笔试|面试)|实习(?:生)?申请(?:时间|日期)",
        after[:18],
    ):
        return False
    if re.search(
        r"(?:转为|可转|有机会获得|有机会留用|获得|推荐至|有望获得|争取|留用至|留用为)$",
        before,
    ):
        return False
    return bool(
        _SEASON_RIGHT.match(after)
        or _JOB.search(before[-24:])
        or not re.search(r"[\w\u4e00-\u9fff]", before + after)
        or re.search(
            r"^(?:档|期间|班|可选|均可|都可|可兼职|轮岗|两档|分别招募|可选其一)", after
        )
    )


def _quote(value):
    """仅保留判断用的词组。绝不返回整段招聘原文或联系人。"""
    value = value.strip(" -:()[]【】")
    if _EVIDENCE_PRIVATE.search(value):
        return ""
    return value[:54] + ("…" if len(value) > 54 else "")


def _limit(point, prefix, suffix):
    lo, hi = point.start, point.end
    if re.match(r"^(?:前后|左右|上下)", suffix):
        return lo, hi
    if _LATER.search(prefix):
        return lo, None
    if _EARLY.search(prefix):
        return None, hi
    if prefix.lower().endswith("before"):
        return None, lo - _DAY
    if prefix.lower().endswith("after"):
        return hi + _DAY, None
    if prefix.lower().endswith("by"):
        return None, hi
    if _SINGLE_FUTURE.match(suffix):
        return (lo if suffix.startswith(("起", "及", "开始")) else hi + _DAY), None
    if _SINGLE_PAST.match(suffix):
        # 「二月前」截止于一月末，而「二月底前」覆盖整个二月。
        if suffix.startswith("及") or lo.day != hi.day and lo.day > 1:
            return None, hi
        return None, lo - _DAY
    return lo, hi


def _extract(line, tokens, joins, origin, has_pub, choice, paired):
    a, b = tokens[0].start(), tokens[-1].end()
    before, after, raw = line[:a], line[b:], line[a:b]
    typ = tokens[0].lastgroup
    season = any(m.lastgroup in ("season", "both") for m in tokens)
    if typ in ("shortday", "shortpart") or _NO_DATE.match(after):
        return (), None
    left, right = _boundaries(before, after)
    if (
        _FORMAT.search(before)
        or _NEG.search(before)
        or re.match(
            r"^(?:不招|不接收|不接受|不需要|不得|不可到岗|不要求|不开放|不安排|无名额|不考虑)",
            after,
        )
        or _NEG.search(before[: -len(left[1])] if left else "")
    ):
        return (), None
    if (
        not left
        and _OUTSIDE.search(before)
        and not (season and _SEASON_RIGHT.match(after))
    ):
        return (), None
    if (
        not right
        and _OTHER_SIDE.match(after)
        and not (season and _SEASON_RIGHT.match(after))
    ):
        return (), None
    if (
        left
        and left[0] == "period"
        and re.search(r"至少|不少于|超过|大于|长达|最少|仅|持续", before[-8:])
    ):
        return (), None
    if not left and not right:
        if season:
            if not _is_season_hint(before, after):
                return (), None
        elif (
            _PERIOD_AFTER.match(after)
            and (
                "range" in joins
                or "options" in joins
                and ("或" in raw or choice)
                or re.match(r"^(?:可|起|开始|期间|能|可全职)", after)
            )
            and not re.search(
                r"截止|投递|申请|宣讲|面试|网申|报名|招聘|毕业", before[-10:]
            )
        ):
            right = ("period", _PERIOD_AFTER.match(after).group())
        elif not (
            paired
            and _BOUND_RIGHT.search(before)
            and len(before) < 12
            and not _OUTSIDE.search(before[: _BOUND_RIGHT.search(before).start()])
        ):
            return (), None
    if season and (_SEASON_NO.match(after) or _OTHER_SIDE.match(after)):
        return (), None
    prefix = left[1] if left else ""
    suffix = right[1] if right else ""
    if limit := _BOUND_RIGHT.search(before[: len(before) - len(prefix)]):
        prefix = limit.group() + prefix
    if not suffix:
        tail = re.match(
            r"^(?:前后|左右|及以前|及以后|之前|之后|起|前|后|期间|实习生?|项目|internship|analyst)",
            after,
            re.IGNORECASE,
        )
        suffix = tail.group() if tail else ""
    quote = _quote(prefix + raw + suffix)
    if not has_pub and any(t.lastgroup == "relative" for t in tokens):
        return (), _Reading(
            (),
            "unknown",
            "相对时间待核",
            quote,
            "原文使用相对日期，没有可靠的发布日期。",
        )
    if not season and typ == "shortmonth" and left and re.search("周期|期限", left[1]):
        return (), _Reading(
            (), "unknown", "月数待核", quote, "可能是实习时长，未确认实际开始月份。"
        )
    if (
        typ == "relative"
        and raw.endswith(("天内", "周内"))
        and re.search(
            r"录用|通知|通过|面试|offer|获得|收到|签约|确认|约定|录取",
            before[-14:],
            re.IGNORECASE,
        )
    ):
        return (), _Reading(
            (),
            "unknown",
            "按通知时间",
            quote,
            "需从收到通知或录用时起算，暂不能换算到岗日。",
        )
    points = []
    try:
        for index, token in enumerate(tokens):
            if token.lastgroup == "both":
                points.extend(
                    _point(token, origin, season=name) for name in ("winter", "summer")
                )
            else:
                previous = points[-1] if points else None
                points.append(
                    _point(
                        token,
                        origin,
                        previous,
                        option=index and joins[index - 1] == "options",
                    )
                )
    except (ValueError, KeyError, OverflowError):
        return (), _Reading(
            (), "unknown", "日期待核", quote, "原文日期不完整或无效，请核实。"
        )
    soft = bool(_SOFT.search(before[-14:] + after[:14]))
    role = (
        "start"
        if any(item and item[0] == "start" for item in (left, right))
        else "period"
    )
    options = choice or typ == "both" or "options" in joins
    cues = []
    n = 0
    while n < len(points):
        p = points[n]
        period = False
        inferred = p.guessed
        if n < len(joins) and joins[n] == "range":
            n += 1
            q = points[n]
            if q.end < p.start or n < len(joins) and joins[n] == "range":
                return (), _Reading(
                    (),
                    "mixed",
                    "起止时间待核",
                    quote,
                    "日期先后顺序异常或有多段时间，请核实。",
                )
            period = role == "period" and not re.search(
                r"均可|皆可|都可|随时|任选", after[:12]
            )
            start, end = p.start, (p.end if period else q.end)
            inferred = inferred or q.guessed
        else:
            start, end = _limit(p, prefix, after if n == len(points) - 1 else "")
        cues.append(_Cue(start, end, p.kind, quote, soft, inferred, period, options))
        n += 1
    return cues, None


def _display(day):
    return f"{day.year}年{day.month}月{day.day}日"


def _dates(lo, hi):
    if lo is None:
        return "最晚" + _display(hi)
    if hi is None:
        return _display(lo) + "起"
    if lo == hi:
        return _display(lo)
    year = f"{lo.year}年"
    month = f"{lo.month}月"
    if lo.month == hi.month and lo.year == hi.year:
        last = monthrange(hi.year, hi.month)[1]
        part = {
            (1, last): "",
            (1, 10): "上旬",
            (11, 20): "中旬",
            (21, last): "下旬",
            (11, last): "中下旬",
            (1, 20): "中上旬",
            (1, 15): "上半月",
            (16, last): "下半月",
        }
        return year + month + part.get((lo.day, hi.day), f"{lo.day}–{hi.day}日")
    if lo.day == 1 and hi.day == monthrange(hi.year, hi.month)[1]:
        return (
            year
            + month
            + "至"
            + (str(hi.year) + "年" if hi.year != lo.year else "")
            + f"{hi.month}月"
        )
    return (
        _display(lo)
        + "至"
        + (_display(hi) if hi.year != lo.year else f"{hi.month}月{hi.day}日")
    )


def _caption(cue):
    if cue.kind in SEASONS and cue.start and cue.end:
        name = SEASONS[cue.kind][-1]
        return f"{cue.start.year}年{name}"
    return _dates(cue.start, cue.end) + ("起" if cue.period else "")


def _overlaps(cue, lo, hi):
    return not (
        (cue.start and hi and cue.start > hi) or (cue.end and lo and cue.end < lo)
    )


def _resolve(items):
    candidates = list(dict.fromkeys(items))
    if len(candidates) == 1:
        return candidates, False
    # 岗位标题经常省略年份，不能让标题的推断年份与正文明确写出的年份冲突。
    candidates = [
        c
        for c in candidates
        if not (
            c.inferred
            and c.kind in SEASONS
            and any(d.kind == c.kind and not d.inferred for d in candidates)
        )
    ]
    precise = [c for c in candidates if c.kind == "explicit" and c.start and c.end]
    if precise:
        candidates = [
            c
            for c in candidates
            if c.kind not in SEASONS
            or not any(
                c.start and c.end and c.start <= d.start <= d.end <= c.end
                for d in precise
            )
        ]
    # 有明确起始日时，用其收窄季节。多条要求无法同时成立则呈现冲突，不强行排除。
    lo = max((c.start for c in candidates if c.start), default=None)
    hi = min((c.end for c in candidates if c.end), default=None)
    if lo and hi and lo > hi:
        return candidates, not any(c.option for c in candidates)
    if len(candidates) > 1 and all(c.option and c.start and c.end for c in candidates):
        return candidates, False
    specific = min(
        candidates,
        key=lambda c: (c.kind != "explicit", c.soft, c.start != lo, c.end != hi),
    )
    quote = specific.quote
    if lo != specific.start or hi != specific.end:
        quote = " / ".join(dict.fromkeys(c.quote for c in candidates if c.quote))[:90]
    return [
        replace(
            specific,
            start=lo,
            end=hi,
            quote=quote,
            kind="explicit"
            if any(c.kind == "explicit" for c in candidates)
            else specific.kind,
            soft=all(c.soft for c in candidates),
        )
    ], False


def _summary(items, warning):
    candidates, conflict = _resolve(items)
    selected = tuple(candidates[:8])
    labels = list(dict.fromkeys(_caption(c) for c in selected))
    names = {c.kind for c in selected}
    kind = next(iter(names)) if len(names) == 1 else "mixed"
    if conflict:
        kind = "mixed"
    quotes = list(dict.fromkeys(c.quote for c in selected if c.quote))
    evidence = " / ".join(quotes[:2])[:92]
    label = "或".join(labels[:2]) + ("等" if len(labels) > 2 else "")
    if conflict or len(candidates) > 8:
        return _Reading(
            selected,
            kind,
            "多段时间待核",
            evidence,
            "入职时间相互冲突或有多项安排，需核对原文。",
            True,
        )
    if warning and warning.kind in ("mixed", "unknown"):
        evidence = " / ".join(
            dict.fromkeys(v for v in (warning.evidence, evidence) if v)
        )[:92]
        return _Reading(selected, kind, label, evidence, warning.reason, True)
    if any(c.period for c in selected):
        reason = "按实习期的开头判断，中途在岗不代表可开始实习。"
    elif kind in SEASONS:
        first, last, _ = SEASONS[kind]
        reason = f"按项目名称估计为 {first}–{last} 月，具体到岗日待核。"
    elif kind == "mixed" or len(selected) > 1:
        reason = "原文提供多种入职安排，可按其中一个时间选择。"
    elif selected[0].soft:
        reason = "原文写的是优先安排，其他时间仍可核实。"
    else:
        reason = "按原文给出的到岗日期判断。"
    if any(c.inferred for c in selected):
        reason += "年份按公告时间推断。"
    return _Reading(selected, kind, label, evidence, reason)


_FIELD_BREAK = re.compile(
    rf"((?:{_START}|{_PERIOD})(?:时间|日期|要求)?[】\]: \t]{{0,8}})\n(?=\s*(?:{_YEAR}|{_NUM}|寒|暑|春|秋|下|本))",
    re.IGNORECASE,
)
_SIDE_BY_SIDE = re.compile(
    rf"(?<=[日号月旬假期])[,，](?=(?:(?:\d{{1,2}}月?{_DASH})?\d{{1,2}}[月日号]|暑期|寒假|暑假)"
    rf"(?:均可|都可|择一|皆可|任选|两批|分批))"
)


@lru_cache(maxsize=2048)
def _parse(text, origin, has_pub):
    s = unicodedata.normalize("NFKC", text).replace("\u200b", "").replace("\r\n", "\n")
    s = _CONTACT.sub(" ", _LINK.sub(" ", s))
    s = _FIELD_BREAK.sub(r"\1", s)
    s = _ENG_COMMA.sub(r"\1", s)
    s = _SIDE_BY_SIDE.sub("、", s)
    items = []
    doubtful = now = rolling = holiday = None
    lines = ["".join(s.split()) for s in _BREAK.split(s)]
    for i, line in enumerate(lines):
        if not line:
            continue
        choice = bool(_FLEX.search(line))
        paired = False
        if _LATER.search(line) or _EARLY.search(line):
            neighbors = lines[max(0, i - 1) : i] + lines[i + 1 : i + 2]
            paired = any(
                _EVENT.search(t)
                and (
                    (_LATER.search(line) and _EARLY.search(t))
                    or (_EARLY.search(line) and _LATER.search(t))
                )
                for t in neighbors
            )
        for tokens, joins in _groups(line):
            cues, warn = _extract(line, tokens, joins, origin, has_pub, choice, paired)
            items.extend(cues)
            doubtful = doubtful or warn
        if len(items) > 16:
            return _Reading(
                (),
                "mixed",
                "多段时间待核",
                "",
                "时间片段过多，请拆分不同岗位或核对原文。",
                True,
            )
        if not _FORMAT.search(line):
            if (
                now is None
                and (hit := _NOW.search(line))
                and not _NEG.search(line[: hit.start()])
            ):
                now = _Reading(
                    (),
                    "immediate",
                    "尽快到岗",
                    _quote(hit.group()),
                    "未提供可换算的到岗日期，请确认最晚何时可入职。",
                )
            if (
                rolling is None
                and (roll := _ROLLING.search(line))
                and not _NEG.search(line[: roll.start()])
            ):
                rolling = _Reading(
                    (),
                    "rolling",
                    "日常或灵活",
                    _quote(roll.group()),
                    "日常、滚动或可协商，未给出明确到岗窗口。",
                )
            if holiday is None and (special := _HOLIDAY.search(line)):
                left, right = _boundaries(
                    line[: special.start()], line[special.end() :]
                )
                if left or right:
                    phrase = (
                        (left[1] if left else "")
                        + special.group()
                        + (right[1] if right else "")
                    )
                    holiday = _Reading(
                        (),
                        "unknown",
                        special.group() + "待核",
                        _quote(phrase),
                        "相对假期或开学时间未注明具体日期，请确认。",
                    )
    if items:
        # “寒假实习，春节后入职”不能靠项目名称推定一月可到岗。
        if holiday and not any(c.kind == "explicit" for c in items):
            doubtful = doubtful or holiday
        return _summary(items, doubtful)
    return (
        doubtful
        or holiday
        or now
        or rolling
        or _Reading(
            (),
            "unknown",
            "未注明入职时间",
            "",
            "未找到明确的入职时间，招聘期和截止日不作到岗依据。",
        )
    )


def _as_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raise TypeError("请传入日历日期。")


def _read(text, today, published):
    origin = _as_date(published if published is not None else today)
    text = str(text or "")
    if len(text) > 16000:
        text = text[:12000] + "\n" + text[-4000:]
    return _parse(text, origin, published is not None)


def _public(reading):
    pairs = list(dict.fromkeys((c.start, c.end) for c in reading.cues))
    return {
        "kind": reading.kind,
        "label": reading.label,
        "evidence": reading.evidence,
        "reason": reading.reason,
        "ranges": [
            {"start": a.isoformat() if a else "", "end": b.isoformat() if b else ""}
            for a, b in pairs
        ],
    }


def analyse(text: str, *, today: date, published: date | None = None) -> dict:
    """发布日期只用于推断无年份的日期和相对日期。输出不依赖机器时钟。"""
    return _public(_read(text, today, published))


def match(
    text: str, start: date, end: date, *, today: date, published: date | None = None
) -> dict:
    """筛选用户可以开始实习的日期区间。match、check、miss 分别表示匹配、待确认和时间不符。"""
    start, end = _as_date(start), _as_date(end)
    if start > end:
        raise ValueError("最晚到岗日不能早于最早到岗日。")
    return _screen(text, start, end, today, published)


def _screen(text, start, end, today, published, imported=None):
    """收录日期只锚定省略的年份。转发的「下周到岗」须有原稿发布日期。"""
    reading = _read(text, imported or today, published)
    out = _public(reading)
    relative_year = False
    if published:
        origin = _as_date(published).isoformat()
        if "年份按公告时间推断" in out["reason"]:
            out["reason"] = out["reason"].replace("公告时间", f"来源日期 {origin} ")
        elif reading.cues and _RELATIVE_EVIDENCE.search(out["evidence"]):
            out["reason"] += f"相对时间以来源日期 {origin} 为准。"
    elif imported:
        out["reason"] = out["reason"].replace(
            "公告时间", f"收录日期 {imported.isoformat()} "
        )
        if re.search(r"明年|来年|今年|本年|后年", out["evidence"]):
            relative_year = True
            out.update(
                label="相对年份待核",
                ranges=[],
                reason="原文使用相对年份，没有可靠的发布日期。",
            )
    if start is None:
        out["status"] = "all"
        return out
    out["status"] = "check"
    today = _as_date(today)
    if end < today:
        out["status"] = "miss"
        out["reason"] = "选择的到岗日期已经过去，请更新目标。"
        return out
    if relative_year or reading.uncertain or not reading.cues:
        return out
    start = max(start, today)
    candidates = [cue for cue in reading.cues if _overlaps(cue, start, end)]
    if not candidates:
        if any(c.soft for c in reading.cues):
            out["reason"] = "所选日期不在优先时段内，原文仍有商量余地。"
        else:
            out["status"] = "miss"
            past = all(c.end and c.end < today for c in reading.cues)
            out["reason"] = (
                "原文要求的到岗时间已过。" if past else "与所选到岗时间不重合。"
            ) + out["reason"]
        return out
    if all(
        c.start is None and end < c.end or c.end is None and start > c.start
        for c in candidates
    ):
        out["reason"] = "只说明最早或最晚日期，请确认所选时段能否入职。"
    else:
        out["status"] = "match"
    return out
