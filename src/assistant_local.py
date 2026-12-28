"""本地问答。一次提问在同一台账快照内完成，只返回文字与允许的页面跳转。"""

import json
import re
import sqlite3
import unicodedata
from calendar import monthrange
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property

import application_links
import board
import closing_time
import contact_choices
import followup
import letter_size
import letters
import mail_purpose
import materials
import opportunity as op
import outcomes
import review_run
import studio_library
import studio_proof
import studio_terms
import studio_wechat
import work_flow

# 输出不携带原问题、邮件、备注、原文、渠道地址或异常内容。岗位名称也可能混入联系方式。
PRIVATE = re.compile(
    r"[@<>\\]|://|www\.|mailto:|\w+\.(?:com|cn|net|org|io)\b|(?:\d[ .()+-]*){7}|"
    r"邮箱|邮件主题|简历命名|电话|手机|住址|收件人|联系人|地址|微信|密码|授权码|私钥|密钥|口令|"
    r"token|password|secret|api[\s_-]*key|[a-z0-9_-]{27,}|[\x00-\x1f\u200b-\u200f\u202a-\u202e\u2066-\u2069]",
    re.IGNORECASE,
)
LABELS = {
    "job": "查看岗位",
    "proof": "对照原文",
    "write": "调整求职信",
    "reply": "看回信",
    "interview": "面试与进度",
    "bounce": "核对退信",
    "agenda": "查看日程",
    "review": "去核对",
    "priority": "优先岗位",
    "soon": "临期岗位",
    "verify": "核实结果",
    "library": "打开岗位库",
    "plan": "投递预演",
    "source": "查看渠道",
    "issues": "查看异常",
    "insight": "看统计",
    "handoff": "今日交接",
    "gaps": "待补资料",
    "settings": "查看设置",
    "add": "补充 JD",
}


def public_name(value, default="岗位", size=34):
    value = unicodedata.normalize("NFKC", value or "")
    if not value.strip() or PRIVATE.search(value):
        return default
    value = " ".join(value.split())
    return value if len(value) <= size else value[: size - 1] + "…"


def link(kind, uid=0, label=""):
    item = {"kind": kind, "label": label or LABELS[kind]}
    if uid:
        item["id"] = uid
    return item


def group(ids, label="查看岗位"):
    ids = list(dict.fromkeys(ids))
    if not ids:
        return None
    n = str(len(ids)) if len(ids) <= 100 else "前 100"
    return {"kind": "group", "label": f"{label} · {n} 个", "ids": ids[:100]}


def result(title, lines, *links):
    actions = []
    seen = set()
    for item in links:
        item = link(item) if isinstance(item, str) else item
        if not item:
            continue
        target = (item["kind"], item.get("id"), tuple(item.get("ids", ())))
        if target not in seen:
            actions.append(item)
            seen.add(target)
    if isinstance(lines, str):
        lines = [lines]
    return {"title": title, "text": "\n".join(v for v in lines if v), "actions": actions[:6]}


def help_text():
    return result(
        "可以这样问我",
        [
            "今天先做什么？哪些回信还没处理？",
            "找上海卖方二级市场的券商行研岗。",
            "核对 #12 的风险，或看本周统计。",
        ],
        "review",
        "library",
        "reply",
        "handoff",
    )


DATE = re.compile(
    r"今天|今日|昨天|昨日|前天|明天|明日|后天|这两天|[本这上下]周(?:[一二三四五六日天](?!级))?|本月|这个月|上个?月|今年|去年|"
    r"近[一二两三四五六七八九十\d]{1,3}(?:[天日周]|个?月)|(?:未来|接下来)?[一二两三四五六七八九十\d]{1,3}(?:天|周|个月)(?:之?内)?|"
    r"(?:(?:20\d\d)[年/-])?\d{1,2}[月/-]\d{1,2}[日号]?"
)
DAY_COUNT = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "十五": 15,
    "三十": 30,
}


def span(query, today, *, ahead=False):
    """日期筛选用北京时间自然日。本周从周一算，过去七天含当日。"""
    found = DATE.search(query)
    if not found:
        return None
    other = DATE.search(query, found.end())
    if other:
        gap = query[found.end() : other.start()]
        if not re.fullmatch(r"到|至|[-~—]|和|、", gap) or DATE.search(query, other.end()):
            raise ValueError("请使用单个时间范围")
        first = span(found[0], today, ahead=ahead)[0]
        last = span(other[0], today, ahead=ahead)[1]
        if gap in ("和", "、") and abs((date.fromisoformat(last) - date.fromisoformat(first)).days) > 1:
            raise ValueError("请使用连续日期")
        if last < first and gap not in ("和", "、"):
            raise ValueError("结束日期早于开始日期")
        return min(first, last), max(first, last)
    word = found[0]
    relative = {
        "今天": 0,
        "今日": 0,
        "昨天": -1,
        "昨日": -1,
        "前天": -2,
        "明天": 1,
        "明日": 1,
        "后天": 2,
    }
    start = end = today
    if word in relative:
        start = end = today + timedelta(days=relative[word])
    elif word in ("今年", "去年"):
        year = today.year - int(word == "去年")
        start = date(year, 1, 1)
        end = date(year, 12, 31) if ahead or word == "去年" else today
    elif word[:2] in ("本周", "这周", "上周", "下周"):
        week = {"上周": -1, "下周": 1}.get(word[:2], 0)
        start = today - timedelta(days=today.weekday()) + timedelta(weeks=week)
        if len(word) == 3:
            start = end = start + timedelta(days="一二三四五六日".index(word[-1].replace("天", "日")))
        else:
            end = start + timedelta(days=6) if ahead or word in ("上周", "下周") else today
    elif word in ("本月", "这个月", "上月", "上个月"):
        start = today.replace(day=1)
        if word.startswith("上"):
            end = start - timedelta(days=1)
            start = end.replace(day=1)
        elif ahead:
            end = (start + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    elif re.search(r"[月/-]\d", word):
        parts = [int(v) for v in re.findall(r"\d+", word)]
        if len(parts) == 2:
            year = today.year
            if ahead and today.month == 12 and parts[0] <= 2:
                year += 1  # 与工作台的无年份截止日解析一致
            if not ahead and today.month <= 2 and parts[0] == 12:
                year -= 1
            parts.insert(0, year)
        start = end = date(*parts)
    else:
        amount = re.sub(r"近|未来|接下来|天|日|周|个?月|之?内|这", "", word)
        n = (DAY_COUNT.get(amount) or int(amount)) * (7 if "周" in word else 30 if "月" in word else 1)
        if not 1 <= n <= 366:
            raise ValueError("日期范围")
        if ahead or word.startswith(("未来", "接下来")):
            end = today + timedelta(days=n)
        else:
            start = today - timedelta(days=n - 1)
    if ahead and start > today and re.match(r"之?前|以内|及以前", query[found.end() :]):
        start = today
    return start.isoformat(), end.isoformat()


def during(stamp, window):
    return not window or bool(stamp and window[0] <= stamp[:10] <= window[1])


def dates(window):
    a, b = (v[5:].replace("-", "/") for v in window)
    return a if a == b else f"{a} 至 {b}"


def cutoff(job):
    value = job["due"] or ""
    if re.fullmatch(r"20\d\d-\d\d-\d\d(?: \d\d:\d\d)?", value):
        return value[5:].replace("-", "/") + " 截止"
    return "截止待核实" if value == "?" else "未注明截止时间"


# 问句中的档期描述的是能开始实习的日期，与发布、入库或发送时间分开。
_SEASONS = {
    "寒假": "winter",
    "寒期": "winter",
    "冬季": "winter",
    "暑期": "summer",
    "暑假": "summer",
    "夏季": "summer",
    "春季": "spring",
    "秋季": "autumn",
}
_START = r"(?:入职|到岗|开始实习)"
_SEASON_QUERY = re.compile(
    r"(?:(20[0-9]{2}年?|今年|明年|来年|后年|去年)的?)?"
    r"(寒假|寒期|冬季|暑期|暑假|夏季|春季|秋季|"
    r"(?:1[0-2]|0?[1-9]|十[一二]?|[一二三四五六七八九])月份?(?=(?:可以|可|能)?" + _START + r"))"
)
_TIMING = re.compile(
    r"档期|到岗(?:时间|时段|日期|窗口|目标|承诺)|入职(?:时间|日期)|(?:求职信|承诺).{0,8}(?:冲突|不符|不一致)|"
    r"(?:时间|时段|窗口)(?:合适|适合|匹配|吻合|不符|不合适|不匹配|冲突|待确认|未注明|未明确|没(?:有)?写明?|不明|不确定)|"
    r"(?:符合|匹配|适合)(?:我|现在|当前|目标|所选|本期|的)*(?:时间|时段|窗口)|"
    r"(?:未(?:注明|明确)|没(?:有)?写明?)(?:到岗|入职|实习)时间"
)
_CAN_APPLY = re.compile(r"还?(?:可以|可|能够?|能不能|是否可以|是否能)投(?:递|简历)?(?!研|行|资|票)")
_WX_SOURCE = re.compile(r"微信|内推群|群聊|公众号|订阅号")
_RECEIVED = re.compile(r"新(?:增|到|收|入库)|收到|收进来|收录|进来|入库|收了|新岗位|新职位|更新")
_TIME_LABEL = {**studio_terms.NAMES, "conflict": "求职信时间冲突", "other": "其他进度"}


def _requested_target(q, today):
    """明确时段只供本次查询，不改变工作台目标，也不套用其他时段的人工确认。"""
    matches = list(_SEASON_QUERY.finditer(q))
    if not matches:
        return None
    if len(matches) != 1 or re.search(
        r"(?:不要|不看|不含|排除)(?:这个|本次)?$", q[: matches[0].start()]
    ):
        raise ValueError("请一次选择一个到岗时段")
    year, term = matches[0].groups()
    if not year:
        year = today.year
    elif year.startswith("20"):
        year = int(year[:4])
    else:
        year = today.year + {"去年": -1, "今年": 0, "明年": 1, "来年": 1, "后年": 2}[year]
    if term in _SEASONS:
        mode = _SEASONS[term]
        if not matches[0][1]:
            return next(v for v in studio_terms.defaults(today) if v["mode"] == mode)
        return studio_terms.preset(mode, year)
    part = term.partition("月")[0]
    month = (
        int(part)
        if part.isdigit()
        else ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二").index(part)
        + 1
    )
    if not matches[0][1] and month < today.month:
        year += 1
    return {
        "name": f"{year} 年 {month} 月",
        "mode": "custom",
        "start": date(year, month, 1).isoformat(),
        "end": date(year, month, monthrange(year, month)[1]).isoformat(),
    }


def _arrival_question(q, active):
    """保留既有的回信、渠道状态、发送窗口和进度统计问题。"""
    if re.search(
        "查信|邮件线索|面试|回信|回复|通知|跟进|发送窗口|投递时间|发信时间|队列|自动投递|预演", q
    ):
        return False
    if _SEASON_QUERY.search(q) or _TIMING.search(q) or re.search("寒[、或和/]?暑假", q):
        return True
    if (
        _WX_SOURCE.search(q)
        and not re.search(
            "异常|失败|断开|连接|状态|多久|上次|昨天|昨日|前天|上周|本周|上个月|本月|近[一二三四五六七八九十0-9]",
            q,
        )
        and (re.search("今天|今日", q) or _RECEIVED.search(q))
    ):
        return True
    return bool(active and _CAN_APPLY.search(q))


def _arrival_tokens(q, wx_today):
    text = _CAN_APPLY.sub("", _SEASON_QUERY.sub("", q))
    text = re.sub(
        r"(?:还)?有什么|什么|我想投(?:递)?(?!研|行|资)|我要投(?:递)?(?!研|行|资)|适合我的|符合我的|相符|时间分布",
        "",
        text,
    )
    text = re.sub(
        r"这个|这次|本次|本期|当下|目前|现在|当前|所选|我选的?|我的|适合我|适合|符合|各有|一共|有哪些|有多少|分开|分别|分列",
        "",
        text,
    )
    text = re.sub(
        r"(?:与|和|跟)?(?:求职信(?:中|里)?|信中|承诺)|档期|到岗|入职|开始实习|(?:目标)?(?:时间|时段|日期|窗口)",
        "",
        text,
    )
    text = re.sub(
        r"待确认|未注明|没(?:有)?写明?|未明确|不明确|不明|不确定|不合适|合适|不匹配|匹配|不符|吻合|冲突|不一致|能不能|可以|是否|可否|目标|已选",
        "",
        text,
    )
    if wx_today:
        text = re.sub(
            r"微信(?:收件台|群聊?|里)?|今天|今日|刚刚|刚才|新收到|收到了?|收了|收进来|新收录|收到的|收录|新增|入库|采集到|收取|进来|更新|统计|情况",
            "",
            text,
        )
    else:
        text = re.sub("收到了?|收进来|收录|收了", "新增", text)
        if not re.search("新增|入库|新收|截止|到期|临期|已投|已申请", text):
            text = re.sub(r"今天|今日", "", text)
    return text + "岗位"


def _time_bucket(item):
    if item["status"] == "match" and item["conflict"]:
        return "conflict"
    return item["status"]


def _target_name(picked):
    if picked["name"] == "自选日期":
        return picked["start"] + " 至 " + picked["end"]
    return picked["name"]


@dataclass(frozen=True)
class _ArrivalFilter:
    target: dict | None
    temporary: bool
    status: str
    wx_ids: frozenset | None
    today: bool
    actionable: bool


class Query:
    def __init__(self, d, c, t):
        self.d, self.c = d, c
        self.b = board.snapshot(d, c, t)
        self.today = self.b.time.date()

    @cached_property
    def goal(self):
        chosen = studio_terms.target(self.c)
        return chosen if chosen["start"] else None

    @cached_property
    def arrival(self):
        # summary 只在传入的行上补展示字段。使用副本，保持基础快照原样。
        rows = [dict(j) for j in self.b.jobs.values()]
        status = studio_terms.summary(self.d, self.c, self.b, rows)
        return status, {j["id"]: j["arrival"] for j in rows}

    @cached_property
    def wechat(self):
        return studio_wechat.summary(self.d, self.c, self.b)

    def time_class(self, uid):
        if not self.goal:
            return "all"
        return _time_bucket(self.arrival[1][uid])

    def arrival_search(self, q):
        if re.search(
            r"寒[、或和/]?暑假|(?:切换|改成|改为|设成|设为|重设|修改|保存)(?:到岗时间|档期|目标)?", q
        ):
            return result(
                "这里只查询当前台账",
                "请一次查一个时段。需要更改目标时，请在工作台选择到岗时间。",
                "library",
            )
        try:
            picked = _requested_target(q, self.today)
        except ValueError:
            return result(
                "请一次查询一个到岗时段",
                "例如“寒假行研”或“暑期投研”。本次没有修改到岗目标。",
                "library",
            )
        differs = bool(
            picked and (not self.goal or any(picked[k] != self.goal[k] for k in ("start", "end")))
        )
        picked = picked if differs else self.goal
        wx_ids = None
        today = False
        original = q
        if _WX_SOURCE.search(q):
            today = bool(re.search("今天|今日", q) or _RECEIVED.search(q))
            wx = self.wechat
            wx_ids = set(wx["today" if today else "ids"])
            if re.search("公众号|订阅号", q):
                refs = {wx["public"], *wx["feeds"]}
                wx_ids = {i for i in wx_ids if self.b.jobs[i]["channel"] in refs}
            elif re.search("内推群|群聊|微信群|群消息", q):
                wx_ids = {
                    i
                    for i in wx_ids
                    if self.b.channels[self.b.jobs[i]["channel"]].kind in ("群聊", "群窗口", "微信通知")
                }
            wx_ids = frozenset(wx_ids)
            q = re.sub("公众号|订阅号|内推群|群聊|群消息", "", q)
        actionable = bool(_CAN_APPLY.search(q))
        temporal = bool(_SEASON_QUERY.search(q) or _TIMING.search(q) or actionable)
        if temporal and not picked:
            return result(
                "还没有选择到岗时间",
                "先在工作台或岗位库选到岗日期。也可以直接问“寒假行研有哪些”，仅在这次查询中按寒假筛选。",
                "library",
            )
        if picked and picked["end"] < self.b.day and temporal:
            return result(
                "到岗时段已结束",
                _target_name(picked) + " 已经过期。请在岗位库选新的到岗日期，或换个时段查询。",
                "library",
            )
        status = "match" if temporal else ""
        if temporal:
            if re.search("待确认|未注明|没(?:有)?写明?|未明确|不明|不确定", original):
                status = "check"
            elif re.search("求职信|信中|承诺", original) and re.search("冲突|不符|不一致", original):
                status = "conflict"
            elif re.search("不符|不合适|不匹配|冲突", original):
                status = "miss"
            elif re.search("分布|按(?:到岗时间|档期)分|各有|分别|分列|全部时间|时间情况", original):
                status = ""
        scope = _ArrivalFilter(picked, differs, status, wx_ids, today, actionable)
        return self.lookup(_arrival_tokens(q, wx_ids is not None), arrival=scope)

    def arrival_results(self, chosen, spec, rules, field):
        prefix = ("微信 · 今日新增" if spec.today else "微信 · 岗位") if spec.wx_ids is not None else ""
        foot = []
        if spec.wx_ids is not None:
            wx = self.wechat
            if wx["pending"] or wx["needs"]:
                foot.append(
                    f"另有公众号文章 {wx['pending']} 篇待读取、{wx['needs']} 篇待补录，未计作岗位。"
                )
            if not wx["active"]:
                foot.append("还没有启用持续读取的群或公众号。可到收件台添加。")
        picked = spec.target
        if not picked:
            note = "\n".join(filter(None, [rules, *foot]))
            if field and chosen:
                return self.by_category(chosen, field, prefix, note)
            return self.show_ids(chosen, prefix or "符合条件", stage=True, note=note, extra="source")
        if spec.temporary:
            selected = set(chosen)
            # 与岗位库共享 intern_period 解析及求职信冲突规则，临时查询不读取人工放行。
            facts = {
                r["id"]: studio_terms._one(r, self.c, self.today, picked)
                for r in self.d.q("select id,role,raw,created,src from jobs")
                if r["id"] in selected
            }
            warning = studio_terms._warning(self.c, picked, self.today)
        else:
            live, facts = self.arrival
            warning = live["warning"]
        bins = defaultdict(list)
        for uid in chosen:
            j = self.b.jobs[uid]
            if j["state"] not in studio_terms.SCOPE or j["lane"] == "已过期":
                bins["other"].append(uid)
            else:
                bins[_time_bucket(facts[uid])].append(uid)
        name = _target_name(picked)
        lines = []
        if spec.temporary:
            lines.append(f"临时查看 {name}，未更改工作台目标或投递队列。")
        if rules:
            lines.append(rules + "。")
        if warning:
            lines.append("求职信里的到岗承诺与这个时段冲突或需核实，请先检查个人资料。")
        if spec.status == "match":
            wanted = ["match", "conflict"]
            total = len(bins["match"]) + (0 if spec.actionable else len(bins["conflict"]))
            heading = "可优先核对" if spec.actionable else "符合目标时段"
            if bins["check"] or bins["miss"]:
                other = "、".join(
                    f"{_TIME_LABEL[k]} {len(bins[k])} 个" for k in ("check", "miss") if bins[k]
                )
                foot.insert(0, f"另有{other}，未算入合适岗位。")
        elif spec.status:
            wanted = [spec.status]
            total = len(bins[spec.status])
            heading = _TIME_LABEL[spec.status]
        else:
            wanted = ["match", "conflict", "check", "miss", "other"]
            total = len(chosen)
            heading = "按到岗时间分列"
        title = " · ".join(filter(None, [prefix, name, heading + f" {total} 个"]))
        actions = []
        for kind in wanted:
            ids = bins[kind]
            if not ids:
                continue
            label = _TIME_LABEL[kind]
            if field and spec.status and kind != "conflict":
                grouped = self.by_category(ids, field, label, "")
                lines.extend([grouped["title"], grouped["text"]])
                actions.extend(a for a in grouped["actions"][:4] if a["kind"] == "group")
                continue
            if kind == "conflict":
                lines.append(f"时段吻合，但求职信到岗承诺冲突 {len(ids)} 个，请先核实。")
            else:
                lines.append(f"{label} {len(ids)} 个")
            lines.extend(self.examples(ids, stage=True, limit=3 if len(wanted) < 3 else 2))
            if not (spec.actionable and kind == "conflict" and spec.status == "match"):
                actions.append(group(ids, label))
        if not any(bins[kind] for kind in wanted):
            lines.append("没有符合这些条件的岗位。可放宽方向或切换到其他到岗时段查询。")
        if bins["match"] and spec.status in ("", "match"):
            foot.append("时间合适只说明到岗日期匹配，仍需核对投递方式、材料和发送状态。")
        if (bins["conflict"] and "conflict" in wanted) or warning:
            actions.append("settings")
        return result(title, [*lines, *foot], *actions, "library")

    @cached_property
    def work(self):
        return work_flow.work_set(self.d, self.b)

    @cached_property
    def gaps(self):
        return studio_proof.applicant_questions(self.d, self.c, self.b)["items"]

    @cached_property
    def batches(self):
        return work_flow.batches(self.d, self.b, self.work["tasks"])

    @cached_property
    def rows(self):
        return {
            r["id"]: {**self.b.jobs[r["id"]], **r}
            for r in studio_library.library(self.d, self.b)["rows"]
        }

    @cached_property
    def cases(self):
        return outcomes.collect(self.d, self.b)

    def name(self, uid):
        j = self.b.jobs.get(uid)
        return f"#{uid} " + public_name(j["role"]) if j else "未关联岗位"

    def examples(self, ids, *, due=False, stage=False, limit=3):
        lines = []
        later = set(self.work["later"]) if stage or due else set()
        for uid in ids[:limit]:
            j = self.b.jobs[uid]
            if due:
                status = (
                    "待发"
                    if j["state"] == "待发"
                    else "需网申"
                    if j["lane"] == "需要网申"
                    else "待核对"
                )
                tag = f"{status} · {cutoff(j)}"
            elif stage:
                tag = self.rows[uid]["stage"]
            else:
                tag = ""
            if uid in later:
                tag = "明天再看" + (" · " + cutoff(j) if due else "")
            lines.append(self.name(uid) + (" · " + tag if tag else ""))
        return lines

    def fresh(self):
        b = self.b
        if b.incomplete:
            return "查信尚未完成，当前只包含已同步的线索。"
        if not b.last_check:
            return "尚无成功查信记录，请先确认邮箱连接。"
        stamp = b.last_check[5:16].replace("T", " ").replace("-", "/")
        return f"上次完成查信 {stamp}。" + ("邮箱连接有异常，请检查设置。" if b.warnings else "")

    def start(self):
        b, w = self.b, self.work
        jobs, mails = b.segments, b.replies
        steps, actions = [], []

        def step(kind, sentence):
            steps.append(f"{len(steps) + 1}. {sentence}")
            actions.append(kind)

        if jobs["待核实"]:
            step("verify", f"先查 {len(jobs['待核实'])} 份结果不明的申请，核对已发送记录，避免重投。")
        if mails["面试"]:
            step("interview", f"核对 {len(mails['面试'])} 条面试或进度线索，按原信确认时间。")
        soon = [
            r
            for r in b.schedule.values()
            if r["bucket"] in ("今天", "已逾期", "对象已变更", followup.UNSURE)
        ]
        if soon:
            step("agenda", f"查看 {len(soon)} 项今天到期、已逾期或提醒待核实的安排。")
        if mails["退信"]:
            step("bounce", f"核对 {len(mails['退信'])} 条疑似退信，先查原因。")
        tasks = [i for i in w["tasks"] if self.time_class(i) in ("match", "all")]
        active = set(tasks)
        focus = [i for i in w["focus"] if i in active]
        near = [i for i in jobs["临期勘误"] if i in active]
        if near:
            step(
                group(near, "核对临期岗位") if self.goal else "soon",
                f"优先核对 {len(near)} 个临期岗位，先看 {self.name(near[0])}。",
            )
        unconfirmed = set(mails["通知待核实"]) | set(mails["对象已变更"])
        if unconfirmed:
            step("reply", f"有 {len(unconfirmed)} 条提醒的接收人或发送结果需要核实，先确认再补发。")
        elif mails["其他"]:
            step("reply", f"另有 {len(mails['其他'])} 条回信待办，含待确认线索。")
        if not steps and (not b.last_check or b.incomplete or b.warnings):
            step("settings", "检查查信状态，避免漏掉新的面试安排。")
        if tasks and not near:
            target = (
                group(focus or tasks, "核对时间合适的岗位")
                if self.goal
                else ("priority" if focus else "review")
            )
            label = "时间合适的待核对" if self.goal else "待核对"
            step(
                target,
                f"{label} {len(tasks)} 个，其中优先 {len(focus)} 个。先看 {self.name((focus or tasks)[0])}。",
            )
        if self.goal:
            held = self.arrival[0]["queuedHeld"]
            skipped = Counter(self.time_class(i) for i in w["tasks"] if i not in active)
            if skipped or held:
                reasons = "、".join(f"{_TIME_LABEL[k]} {n} 个" for k, n in skipped.items())
                notes = []
                if reasons:
                    notes.append("另有" + reasons + "，先核实到岗日期")
                if held:
                    notes.append(f"队列中 {held} 份因到岗时间暂停")
                step("library", "。".join(notes) + "。")
        if b.issues:
            step("issues", f"核对 {b.issues} 项采集异常，必要时手动补充 JD。")
        if jobs["待发"]:
            step("plan", f"检查队列中的 {len(jobs['待发'])} 份申请，当前{b.state}。")
        if not b.jobs:
            step("add", "可先补充一条 JD，或到渠道页查看采集状态。")
        if not steps:
            step(
                "agenda" if b.schedule else "library",
                f"当前没有紧急待办。还有 {len(b.schedule)} 项后续安排，{len(w['later'])} 个岗位留到明天。",
            )
        more = f"另有 {len(steps) - 5} 类待办，可查看今日交接。" if len(steps) > 5 else ""
        return result("今天先做这些", steps[:5] + [more, self.fresh()], *actions[:5], "handoff")

    def schedule(self, q):
        window = span(q, self.today, ahead=True)
        items = [r for r in self.b.schedule.values() if during(r["due"], window)]
        if "逾期" in q:
            items = [r for r in items if r["bucket"] == "已逾期"]
        if "待定" in q:
            items = [r for r in items if r["bucket"] == "时间待定"]
        match = [x for x in ("面试", "笔试", "补交材料", "退信", "录用", "网申") if x in q]
        if match:
            items = [r for r in items if any(word in r["step"] for word in match)]
        lines = []
        for item in items[:4]:
            step = item["step"] if item["step"] in followup.STEPS else "跟进"
            due = item["due"] if re.fullmatch(r"20\d\d-\d\d-\d\d \d\d:\d\d", item["due"]) else ""
            label = due[5:].replace("-", "/") if due else "待定"
            lines.append(f"{label} · {step} · {self.name(item['job_id'])}")
        counts = Counter(r["bucket"] for r in items)
        detail = "，".join(f"{k} {n}" for k, n in counts.items())
        title = (dates(window) + " " if window else "") + f"跟进安排 · {len(items)} 项"
        if not lines:
            lines.append("没有匹配的进行中事项。邮件里的时间还需要核对并登记。")
        return result(title, [detail, *lines], "agenda", "interview" if "面试" in q else "reply")

    def inbox(self, q):
        b = self.b
        window = span(q, self.today)
        # 问“收到/新增”时包含已处理的线索，问“待办”时保留尚未处理的历史来信。
        only_open = bool(re.search(r"待办|未处理|待处理|要回|需回|还没|没处理|待回", q))
        history = not only_open and bool(window or re.search(r"历史|全部|收到|新增|已处理", q))
        if only_open and not re.search(r"收到|新增|发现|来的", q):
            window = None
        candidates = b.alerts.values() if history else (b.alerts[k] for k in b.replies["待办"])
        alerts = [a for a in candidates if during(a["created"], window)]
        if "已处理" in q:
            alerts = [a for a in alerts if a["state"] == "已处理"]
        kind, heading = "reply", "邮件线索" if history else "回信待办"
        if "退信" in q or "退回" in q:
            kind, heading = "bounce", "疑似退信"
            alerts = [a for a in alerts if "退信" in a["kind"]]
        elif re.search(r"面试|笔试|测评|进度提示", q):
            kind, heading = "interview", "面试或进度线索"
            alerts = [a for a in alerts if "面试" in a["kind"]]
        elif "自动回复" in q:
            heading = "自动回复"
            alerts = [a for a in alerts if a["kind"] == "自动回复"]
        elif "未关联" in q or "没匹配" in q:
            heading = "未关联线索"
            alerts = [a for a in alerts if not a["job_id"]]
        elif "通知待核实" in q or "对象已变更" in q:
            heading = "通知待核实" if "通知待核实" in q else "对象已变更"
            alerts = [a for a in alerts if a["state"] == heading]
        count = len(alerts)
        ids = list(dict.fromkeys(a["job_id"] for a in alerts if a["job_id"] in b.jobs))
        waiting = sum(a["state"] != "已处理" for a in alerts)
        unlinked = sum(a["job_id"] not in b.jobs for a in alerts)
        title = (dates(window) + " 新发现" if window else "") + heading + f" · {count} 条"
        lines = []
        if heading in ("通知待核实", "对象已变更"):
            lines.append("请先确认助理是否已收到提醒、通知接收人是否正确，再决定是否补发。")
        elif kind == "interview":
            appointments = [
                r for r in b.schedule.values() if r["step"] == "面试" and during(r["due"], window)
            ]
            lines.append(
                f"已登记的进行中面试日程 {len(appointments)} 项。进度提醒可能包含笔试或补件，需核实原信。"
            )
        elif kind == "bounce":
            lines.append("核对原始退信原因和已发送记录，再决定是否另行联系。")
        elif heading in ("邮件线索", "回信待办"):
            interviews = sum("面试" in a["kind"] for a in alerts)
            bounces = sum("退信" in a["kind"] for a in alerts)
            automated = sum(a["kind"] == "自动回复" for a in alerts)
            lines.append(f"面试或进度 {interviews}，疑似退信 {bounces}，自动回复 {automated}。")
        if count:
            lines.append(
                (f"其中 {waiting} 条待处理。" if history else "")
                + f"涉及 {len(ids)} 个岗位，{unlinked} 条未关联。"
            )
        lines.extend(self.examples(ids, limit=2))
        lines.append(self.fresh())
        return result(
            title,
            lines,
            kind,
            "agenda" if kind == "interview" else None,
            group(ids, "关联岗位"),
            "settings" if not b.last_check else None,
        )

    def return_on_applications(self, q):
        """“昨天投的回了吗”按投递日选岗位，再看后续回信，不按来信日期选邮件。"""
        window = span(q, self.today)
        cases = [v for v in self.cases if during(v.day, window)]
        replied = [v.id for v in cases if "招聘回信" in v.metrics]
        progress = sum("面试" in v.metrics for v in cases)
        no_reply = [v.id for v in cases if "七天未回" in v.metrics]
        period = dates(window) if window else "历史"
        lines = [
            f"其中 {len(replied)} 个已关联招聘回信，{progress} 个已登记面试，{len(no_reply)} 个满七天未回。",
            "这里按投递日选岗位。自动回复、退信和未关联邮件不计为招聘回信。",
            *self.examples(replied, limit=2),
            self.fresh(),
        ]
        return result(
            f"{period} 申请 · {len(cases)} 个",
            lines,
            group(replied, "有招聘回信"),
            group(no_reply, "满七天未回"),
            group([v.id for v in cases], "这批申请"),
            "reply",
            "insight",
        )

    def confirmed(self, q):
        window = span(q, self.today)
        offer = bool(re.search("录用|offer", q))
        marks = outcomes.OFFERS if offer else outcomes.INTERVIEWS
        if "参加面试" in q:
            marks = {"参加面试"}
        ids = [
            v.id
            for v in self.cases
            if any(m["kind"] in marks and during(m["day"], window) for m in v.marks)
        ]
        title = (dates(window) + " " if window else "") + ("已登记录用" if offer else "已登记面试")
        note = "按实际登记的进展日计算，相同岗位只算一次。邮件提醒和日程不自动计入。"
        return self.show_ids(ids, title, note=note, extra="insight")

    def totals(self, q, *, handover=False):
        b = self.b
        w = (b.day, b.day) if handover else span(q, self.today) or (b.since, b.day)
        new = [i for ch in b.channels.values() for i in ch.total if during(b.jobs[i]["arrived"], w)]
        priority = sum(b.jobs[i]["priority"] and b.jobs[i]["state"] != "排除" for i in new)
        tips = sum(b.jobs[i]["teaser"] for i in new)
        sent = [r for r in self.cases if during(r.day, w)]
        counts = outcomes.counts(sent)
        alerts = sum(during(a["created"], w) for a in b.alerts.values())
        manual = counts["已手投"]
        lines = [
            f"新增 {len(new)} 个岗位"
            + (f"（含 {tips} 条公开线索）" if tips else "")
            + f"，其中优先 {priority} 个。",
            f"已申请 {len(sent)} 个，发件服务器接收 {len(sent) - manual} 份，登记手投 {manual} 份。",
            f"这批申请已获招聘回信 {counts['招聘回信']} 个，确认面试 {counts['面试']} 个，录用 {counts['录用']} 个。",
            f"期间新发现 {alerts} 条邮件线索。当前回信待办 {len(b.replies['待办'])} 条。",
        ]
        if re.search("率|转化", q):
            lines.append(
                f"按申请岗位计算，招聘回信率 {outcomes.rate(counts['招聘回信'], len(sent))}，"
                f"面试率 {outcomes.rate(counts['面试'], len(sent))}。"
                if sent
                else "期间没有申请，暂不计算回复率。"
            )
        if handover:
            lines.append(
                f"今天已核对 {len(self.work['handled'])} 个岗位，待核对 {len(self.work['tasks'])} 个，"
                f"待发 {len(b.segments['待发'])} 份，结果待核实 {len(b.segments['待核实'])} 份。"
            )
            return result(
                "今日交接",
                [*lines, self.fresh()],
                "handoff",
                "gaps" if self.gaps else None,
                "reply",
                "plan",
            )
        undated = sum("手投日期待补" in v.metrics for v in self.cases)
        if undated:
            lines.append(f"另有 {undated} 份手投未填日期，未计入区间统计。")
        return result(
            dates(w) + " 投递统计",
            [*lines, self.fresh()],
            "insight",
            group([x.id for x in sent], "这批申请"),
            group(new, "本期新增"),
            "reply",
        )

    def channels(self, q):
        b = self.b
        channels = list(b.channels.values())
        bad = [row for row in channels if row.attention]
        unchecked = sum(row.status == "尚未检查" and row.web for row in channels)
        summary = (
            f"已启用的 {len(b.online)} 个网站与订阅中，{b.total_ok} 个正常，{unchecked} 个尚未检查。"
        )
        if re.search(r"新增|产出|最多|多少|多少条|各.*渠道|每个|排名|各网站", q) and not re.search(
            "异常|失败|故障", q
        ):
            w = span(q, self.today) or (b.day, b.day)
            ranked = []
            for ch in channels:
                added = [i for i in ch.total if during(b.jobs[i]["arrived"], w)]
                if added:
                    ranked.append((self.channel_name(ch), added))
            ranked.sort(key=lambda rec: -len(rec[1]))
            lines = [f"{name} · {len(ids)} 个" for name, ids in ranked[:4]]
            lines.append("按首次入库渠道计数，同岗补录不重复计数。")
            return result(
                f"{dates(w)} 渠道新增 · {sum(len(ids) for _, ids in ranked)} 个",
                [*lines, summary],
                "source",
                *[group(ids, name) for name, ids in ranked[:3]],
            )
        names = [self.channel_name(ch) + " · " + ch.status for ch in bad[:4]]
        lines = [summary, *names, f"另有 {b.issues} 项未处理的异常记录，可能与上述渠道重合。"]
        if not b.last_scan:
            lines.append("暂无完整采集记录，请查看各渠道最近的检查时间。")
        return result(
            f"需要留意的渠道 · {len(bad)} 个", lines, "issues" if b.issues else None, "source", "add"
        )

    @staticmethod
    def channel_name(ch):
        if ch.web:
            fallback = f"网站 {ch.source_index + 1}"
            return (
                public_name(ch.name, fallback, 18)
                if ch.kind != "订阅"
                else f"订阅 {ch.source_index + 1}"
            )
        return (
            ch.kind
            if ch.kind in {"手动", "邮件", "群聊", "文件", "文章", "公众号", "微信通知", "群窗口"}
            else "其他渠道"
        )

    def missing(self):
        ids = [v["id"] for v in self.gaps]
        cities = sum("意向城市" in item["needs"] for item in self.gaps)
        attendance = sum("每周出勤" in item["needs"] for item in self.gaps)
        docs, info = self.batches["materials"], self.batches["info"]
        lines = [
            f"可向申请人合并确认的有 {len(ids)} 份。意向城市 {cities} 份，每周出勤 {attendance} 份。"
            if ids
            else "未识别到可合并询问的意向城市或出勤缺项。",
            f"当前核对列表另按工作分组统计，材料待核对 {len(docs)} 份，信息或机构待核实 {len(info)} 份。两种口径有重合。",
            *self.examples(list(dict.fromkeys(ids + docs + info))),
        ]
        return result(
            "待补资料",
            lines,
            "gaps" if ids else None,
            group(docs, "核对材料"),
            group(info, "核对信息"),
            "handoff",
            "settings",
        )

    def queue(self):
        b = self.b
        waiting = b.segments["待发"]
        verify = b.segments["待核实"]
        lines = [
            f"当前{b.state}。今日剩余 {b.left}/{b.quota} 个发信名额。",
            f"按配置推算的窗口为{b.next_window}，具体顺序和是否能发以预演与发送前检查为准。",
        ]
        held = []
        if self.goal:
            if self.arrival[0]["ended"]:
                lines.append("当前到岗时段已经结束，请先更新目标。")
            held = [
                i
                for i in waiting
                if self.b.jobs[i]["lane"] != "已过期" and self.time_class(i) != "match"
            ]
            if held:
                reasons = Counter(self.time_class(i) for i in held)
                lines.append(
                    f"其中 {len(held)} 份因到岗时间暂停，"
                    + "、".join(f"{_TIME_LABEL[k]} {n} 份" for k, n in reasons.items())
                    + "。"
                )
        if verify:
            lines.append(f"另有 {len(verify)} 份结果待核实，请先查已发送记录。")
        stale = len(set(waiting) & set(b.segments["已过期"]))
        if stale:
            lines.append(f"队列中 {stale} 份已过期，不能按待发数量推算实投数量。")
        return result(
            f"投递队列 · {len(waiting)} 份待发",
            lines,
            "verify" if verify else None,
            "plan",
            group(held, "到岗暂停"),
            group(waiting, "查看待发"),
            "settings",
        )

    def risks(self):
        b = self.b
        active = set(self.work["tasks"])
        check = [i for i in b.segments["临期勘误"] if i in active]
        overlaps = [i for ids in b.contacts.values() for i in ids]
        docs = self.batches["materials"]
        lines = [
            f"发送结果待核实 {len(b.segments['待核实'])} 份，疑似退信待办 {len(b.replies['退信'])} 条。",
            f"同一主收件人下有多岗的共 {len(b.contacts)} 组。先核对一岗一投限制。",
            f"本轮可核对的岗位中，临期 {len(check)} 个，需网申 {len(self.batches['web'])} 个，材料待核对 {len(docs)} 个。",
        ]
        return result(
            "先排查重复投递和临期风险",
            lines,
            "verify" if b.segments["待核实"] else None,
            "bounce" if b.replies["退信"] else None,
            group(overlaps, "同邮箱岗位"),
            group(check, "临期待核对"),
            group(docs, "核对材料"),
            "review",
        )

    def one(self, uid, q):
        j = self.b.jobs.get(uid)
        if not j:
            return result(
                "找不到这条岗位", "请刷新岗位库后确认编号，或换用机构和岗位方向查找。", "library"
            )
        r = self.rows[uid]
        if re.search("同一?邮箱|同一?收件人|同一?公司|同机构|这家公司还|同方向|类似|相似", q):
            return self.related(r, q)
        fields = (r["track"], r["side"], r["market"], r["org"])
        location = " / ".join(public_name(v, "地点待核对", 16) for v in r["city"][:3])
        labels = [v for v in fields if v != op.UNKNOWN]
        lines = [
            " · ".join([r["stage"], *labels]),
            f"{location} · {cutoff(j)}" + (" · 已人工校正" if r["corrected"] else ""),
        ]
        actions = [link("job", uid)]
        if self.goal or _SEASON_QUERY.search(q) or _TIMING.search(q):
            self.one_arrival(uid,q,j,lines)
        reply = [a for a in self.b.alerts.values() if a["job_id"] == uid]
        if j["state"] in outcomes.APPLIED or reply or re.search("回信|回复|面试|进展|退信|跟进", q):
            n = sum(a["state"] != "已处理" for a in reply)
            lines.append(
                f"已关联 {len(reply)} 条邮件线索，其中 {n} 条待处理。跟进中 {len(r['tasks'])} 项。"
            )
            if r["status"] in outcomes.MARKS:
                lines.append("最近登记的进度为" + r["status"] + "。")
            if any("退信" in a["kind"] for a in reply):
                lines.append("曾出现疑似退信，请核实原因后再决定下一步。")
            lines.append(self.fresh())
            actions.append("reply")
            if r["tasks"]:
                actions.append("agenda")
        if j["state"] in outcomes.APPLIED:
            lines.append("已有申请记录，不要重复投递。")
            actions.append("insight")
        elif j["state"] in ("待核实", "发送中"):
            lines.append("发送结果还不明确，请先查看已发送记录和回执，避免重投。")
            actions.append("verify" if j["state"] == "待核实" else "plan")
        elif j["lane"] == "已过期":
            lines.append("已过截止时间。如有延期，请先核对最新公告。")
        elif j["state"] not in studio_library.ACTIVE:
            lines.append("这条记录不在当前投递范围内，请先核实状态和岗位有效性。")
        elif j["teaser"] and not j["primary"]:
            lines.append("目前只有公开线索。请先找到完整招聘启事，核实仍在招及指定投递方式。")
            actions.append("add")
        elif j["lane"] == "需要网申":
            lines.append("招聘方要求网申。请从原文确认入口，完成后登记手投，勿向咨询邮箱发送简历。")
        else:
            self.inspect_mail(uid, j, lines, actions, q)
        return result(self.name(uid), lines, *actions)

    def one_arrival(self, uid, q, job, lines):
        specific = _requested_target(q, self.today)
        if specific and (not self.goal or any(self.goal[k] != specific[k] for k in ("start", "end"))):
            temp = studio_terms._one(work_flow.lookup(self.d, uid), self.c, self.today, specific)
            label = _TIME_LABEL[temp["status"]]
            suffix = "，但与求职信到岗承诺冲突" if temp["conflict"] else ""
            lines.append(f"临时按{specific['name']}查看，{label}{suffix}。未更改工作台目标。")
        if not self.goal:
            if not specific:
                lines.append("还没选择到岗时间。请在岗位库选日期后核对。")
            return
        term = self.arrival[1][uid]
        when = _target_name(self.goal)
        lines.append(f"当前目标 {when} · {_TIME_LABEL[term['status']]} · {term['label']}。")
        if term["conflict"]:
            lines.append("求职信中的到岗承诺与目标或岗位要求冲突，请先核实。")
        if job["state"] not in studio_terms.SCOPE or job["lane"] == "已过期":
            return
        if self.time_class(uid) != "match":
            lines.append(
                "这份申请仍在队列，因到岗时间暂停发送。"
                if job["state"] == "待发"
                else "先核对到岗时间，暂不建议加入待发。"
            )
        else:
            lines.append("到岗时间合适，能否发送还要看申请材料和投递设置。")

    def related(self, current, q):
        uid = current["id"]
        if re.search("邮箱|收件人", q):
            ids = self.b.contacts.get(current["primary"], ())
            return self.show_ids(
                [i for i in ids if i != uid],
                f"与 #{uid} 共用主收件人的其他候选",
                note="仅比较台账中未过期的待核对、待发和备选岗位。",
            )
        field = "company" if re.search("公司|机构", q) else "track"
        label = current[field]
        if label in (op.UNKNOWN, "机构待确认"):
            return result(
                "暂时无法比较",
                "先在岗位详情确认机构或调整分类，再查找相似岗位。",
                link("job", uid),
                "library",
            )
        ids = [
            i
            for i, r in self.rows.items()
            if i != uid
            and r[field] == label
            and r["state"] in studio_library.ACTIVE
            and r["lane"] != "已过期"
        ]
        ids.sort(key=lambda i: (self.rows[i]["side"] != current["side"], -self.rows[i]["score"], -i))
        key = "同机构" if field == "company" else "同方向"
        return self.show_ids(
            ids,
            f"与 #{uid} {key}的其他岗位",
            stage=True,
            note="只看未过期的待核对、待发和备选，先列相同买卖方。",
        )

    def inspect_mail(self, uid, j, lines, actions, q):
        """仅使用台账内当前有效草稿。检查结论是人工提示，不能用于放行。"""
        from assistant_tasks import paragraphs

        row = work_flow.lookup(self.d, uid)
        saved = work_flow.saved(self.d, uid)
        mail = row
        if saved:
            try:
                if saved["base"] != work_flow.version(row):
                    raise ValueError("版本变化")
                mail = work_flow.values(json.loads(saved["content"]))
            except (TypeError, ValueError):
                lines.append("暂存稿与当前版本不一致，以下按台账中的申请检查。")
        lane = {
            "确认时效": "原公告时效待确认，请核实岗位仍开放。",
            "核对机构": "招聘主体是否符合机构偏好仍需确认。",
            "核对格式": "招聘方有具体格式要求，逐项核对邮件和附件命名。",
            "补全原文": "需要补全招聘原文并确认投递方式。",
            "核对邮箱": "核对主收件人、抄送和一岗一投要求。",
            "可直接投": "当前在待发队列，实际发出前还会核对资料与历史。",
            "备选": "当前为备选，尚未进入投递队列。",
        }
        if j["lane"] in lane and not (
            j["lane"] == "可直接投" and self.time_class(uid) not in ("all", "match")
        ):
            lines.append(lane[j["lane"]])
        if j["state"] == "待发":
            actions.append("plan")
        if uid in self.work["later"]:
            lines.append("已留到明天核对。")
        reason = application_links.hold(self.d, row, mail["addr"], manual=bool(row["manual"]))
        if reason:
            lines.append("投递渠道或同岗申请记录存在冲突，请先核查原公告与历史，勿重复发送。")
        if mail["addr"]:
            same = contact_choices.lookup(self.d, mail["addr"], uid)
            if any(same.values()):
                lines.append("同一收件地址另有投递记录或待发申请，请核实是否允许多投。")
        missing = [
            label
            for name, label in (
                ("addr", "收件人"),
                ("subject", "标题"),
                ("filename", "附件名"),
                ("body", "正文"),
            )
            if "待填" in mail[name] or (name != "body" and not mail[name].strip())
        ]
        if missing:
            lines.append("有待补或未填的字段，包括" + "、".join(missing) + "。")
            need = next((v["needs"] for v in self.gaps if v["id"] == uid), [])
            if need:
                lines.append("请向申请人确认" + "、".join(need) + "。")
                actions.append("gaps")
        if letters.department_conflict(row["role"], mail["subject"], mail["filename"]):
            lines.append("标题或附件名里的部门与岗位存在冲突。")
        attached = {x[0] for x in self.d.q("select kind from job_documents where job_id=?", (uid,))}
        docs = [
            item["label"] for item in materials.requirements(row["raw"]) if item["kind"] not in attached
        ]
        if docs:
            lines.append("另请核实材料要求，包括" + "、".join(docs) + "。")
        if j["state"] in work_flow.OPEN_STATE:
            actions.append(link("proof", uid))
            if (not saved or mail is not row) and not reason and paragraphs(mail, self.c):
                actions.append(link("write", uid))
            elif re.search(r"求职信|正文|coverletter|改写|润色", q):
                lines.append("当前没有适合直接润色的段落，请先在核对页确认正文和投递方式。")

    def show_ids(self, ids, heading, *, due=False, stage=False, note="", extra=None):
        ids = list(dict.fromkeys(i for i in ids if i in self.b.jobs))
        if not ids:
            return result(
                heading + " · 0 个",
                [note, "没有匹配的岗位。可去掉一项条件再试，或到岗位库查看其他范围。"],
                extra,
                "library",
                "add",
            )
        lines = [note, *self.examples(ids, due=due, stage=stage, limit=4)]
        if len(ids) > 100:
            lines.append("仅打开前 100 个。可加上城市或方向来缩小范围。")
        links = [group(ids)] if len(ids) > 1 else []
        links.extend(link("job", i, f"查看 #{i}") for i in ids[:3])
        return result(f"{heading} · {len(ids)} 个", lines, *links, extra, "library")

    def by_category(self, ids, field, heading, note):
        groups = defaultdict(list)
        for i in ids:
            key = self.rows[i][field]
            for value in key if isinstance(key, list) else [key]:
                groups[value].append(i)
        label = {**op.DIMENSIONS, "stage": "进度", "company": "招聘机构"}[field]
        items = sorted(groups.items(), key=lambda item: -len(item[1]))
        lines, actions = [note], []
        for key, group_ids in items[:5]:
            name = public_name(key, "待核实", 16)
            lines.append(f"{name} · {len(group_ids)} 个")
            actions.append(group(group_ids, name))
        if len(items) > 5:
            lines.append(f"另有 {len(items) - 5} 组，可到岗位库继续筛选。")
        if field in ("city", "industry"):
            lines.append("一个岗位可归入多组，合计按岗位去重。")
        return result(f"{heading} · {len(ids)} 个，按{label}分组", lines, *actions, "library")

    def lookup(self, q, *, arrival=None):
        grouping = GROUPER.search(q)
        field = DIMENSIONS[grouping[1]] if grouping else ""
        q = GROUPER.sub("", q)
        q = re.sub("明天再?看|明日再?看", "稍后", q)
        q = re.sub("还?没截止|未截止|还?(?:没|未)到期", "未过期", q)
        q = re.sub("周末前", "本周", q)
        q = re.sub("月底之?前", "本月", q)
        q = re.sub("需?要(?:我)?核对|未处理|还没核对", "待核对", q)
        q = re.sub("新到|刚收录|刚入库|新的(?!能源)", "新增", q)
        q = re.sub("排除(?:已经|已)?投过的?|(?:已经|已)?投过的?不要", "未投递", q)
        q = re.sub("最值得投(?:递)?|优先考虑|最适合我|最推荐|适合我", "优先", q)
        q = re.sub(r"一[、和/与]?二级(?:市场)?", "一级市场二级市场", q)
        deadline = bool(re.search(r"截止|临期|到期|快过期|要过期|ddl|deadline", q))
        window = span(q, self.today, ahead=deadline)
        if not window and not deadline and re.search("近期|最近", q):
            window = ((self.today - timedelta(days=6)).isoformat(), self.b.day)
        if deadline and not window:
            window = (self.b.day, (self.today + timedelta(days=3)).isoformat())
        tokens = re.sub(r" [至到和、~—-] ", " ", DATE.sub(" ", q))
        rules = Rules(tokens, self.rows)
        if rules.unsupported:
            return result(
                "请缩小查找范围",
                "暂时无法判断这组条件。试试“上海 券商 行研”或用 #编号 直接查岗位。",
                "library",
            )
        if not (
            rules.has_terms
            or field
            or deadline
            or window
            or re.search("岗位|职位|实习|找岗|全部|新增|入库|搜|查找|机会|^jd$", q)
        ):
            return help_text()
        b = self.b
        w = self.work
        tasks = {i: n for n, i in enumerate(w["tasks"])}
        marked, later = set(w["marked"]), set(w["later"])
        drafts = set(w["drafts"])
        counted = {i for ch in b.channels.values() for i in ch.total}
        new = bool(re.search("新增|入库|新收|新岗位", q))
        if new and not window:
            window = (b.day, b.day)
        if (
            not new
            and not deadline
            and window == (b.day, b.day)
            and re.search("待核对|待勘误|待处理|优先|待发", q)
        ):
            window = None  # “今天待核对”包含昨天及更早留下的岗位
        submitted = bool(rules.want["status"] & {"已投", "已手投", "已申请", "有进展"}) and not new
        broad = bool(
            rules.want["status"]
            or rules.want["flag"]
            or rules.want["scope"]
            or new
            or "全部" in q
            or "所有" in q
        )
        if re.search("未投|没投|可投|未过期", q):
            broad = False
        if arrival:
            broad = not arrival.status and not arrival.actionable
        only_priority = bool(rules.want["priority"]) and not broad and not deadline
        if only_priority:
            rules.want["scope"].add("待核对")
        selected = []
        for i, row in self.rows.items():
            if arrival and arrival.wx_ids is not None and i not in arrival.wx_ids:
                continue
            if deadline:
                if (
                    row["state"] not in ("待发", "待勘误")
                    or row["lane"] == "已过期"
                    or not during(row["due"], window)
                ):
                    continue
            elif not during(row["applied"] if submitted else row["arrived"], window):
                continue
            if new and i not in counted:
                continue
            if not broad and (row["state"] not in studio_library.ACTIVE or row["lane"] == "已过期"):
                continue
            tags = {row["stage"], row["state"], row["lane"]}
            tags.discard("待核对")
            if row["stage"] == "需网申":
                tags.add("需要网申")
            if i in tasks:
                tags.add("待核对")
            if row["state"] in outcomes.APPLIED:
                tags.add("已申请")
            flags = set()
            if i in marked:
                flags.add("收藏")
            if i in later:
                flags.add("稍后")
            if i in drafts:
                flags.add("草稿")
            if not rules.fits(row, tags, flags, b.channels[row["channel"]]):
                continue
            selected.append(i)
        if deadline and window == (b.day, (self.today + timedelta(days=3)).isoformat()):
            chosen = set(selected)
            selected = [i for i in b.segments["临近截止"] if i in chosen]
        elif deadline:
            selected.sort(key=lambda i: (b.jobs[i]["due"], -b.jobs[i]["score"], -i))
        elif submitted or new or arrival and arrival.today:
            selected.sort(
                key=lambda i: (self.rows[i]["applied" if submitted else "arrived"], i), reverse=True
            )
        else:
            selected.sort(key=lambda i: (tasks.get(i, 10**9), -b.jobs[i]["score"], -i))
        summary = rules.summary()
        if arrival:
            return self.arrival_results(selected, arrival, summary, field)
        if new and any(self.rows[i]["stage"] == "已结束" for i in selected):
            summary += ("。" if summary else "") + "按首次入库统计，包含进度已结束的岗位"
        if not broad and not deadline:
            summary += ("。" if summary else "") + (
                "仅看今天可核对的优先岗" if only_priority else "仅看未过期的待核对、待发与备选"
            )
        label = "入库" if window else "符合条件"
        if deadline:
            label = "临近截止"
        elif submitted:
            label = "已投" if rules.want["status"] == {"已投"} else "已申请"
        elif new:
            label = "新入库"
        if window:
            label = dates(window) + " " + label
        if field and selected:
            return self.by_category(selected, field, label, summary)
        return self.show_ids(selected, label, due=deadline, stage=True, note=summary)

    def dispatch(self, q, job_id):
        explicit = re.findall(r"(?:#|编号|岗位号|岗位id|职位id|^id)[:：]?(\d+)", q)
        if len(explicit) > 1:
            return self.show_ids([int(x) for x in explicit], "按编号找到")
        current = re.search(
            r"这(?:个(?!月|寒假|暑假|冬季|夏季|暑期|寒期|档期|时段)|条|一条|份|家|岗)|当前(?:岗位|职位|申请|这)|本岗|该岗|它的",
            q,
        )
        scoped = re.search(
            r"风险(?!与合规)|能投吗|可以投吗|能不能投|怎么投|能发吗|直接投吗|收件人|求职信|写信|正文|标题|附件名|文件名|格式|缺什么|润色|改写|coverletter|相似|类似|同一?邮箱|同方向|同机构|同一?公司|什么时候截止|何时到期|有回信吗|怎么申请",
            q,
        )
        if explicit:
            return self.one(int(explicit[0]), q)
        contextual = job_id and not re.search("全部|所有|整体", q) and not DATE.search(q)
        if current or (scoped and (contextual or re.search("润色|改写|写信|写.*求职信", q))):
            if not job_id:
                return result(
                    "请先选一个岗位",
                    "在岗位核对页提问，或直接输入“核对 #12 的投递风险”。",
                    "library",
                    "review",
                )
            return self.one(job_id, q)
        if re.search(r"交接|日报|交班|汇报|转告|转达", q):
            return self.totals(q, handover=True)
        if re.search(
            r"待补资料|资料缺口|资料不全|缺.*(?:资料|信息|材料)|材料待核对|补齐|待填|问申请人|申请人.{0,4}确认|每周出勤|意向城市|需要补|补(?:充)?(?:哪些|什么)?(?:资料|材料|附件)",
            q,
        ):
            return self.missing()
        if re.search(
            r"先做|先干|先处理|先看什么|从哪开始|今日安排|今天安排|一天的安排|今[日天]任务|今天.*任务|今天.*(做什么|做啥)|今天处理的|还有什么没做|^(?:今日|今天|(?:今[日天]的?|我的)?待办(?:清单|有哪些)?)$",
            q,
        ):
            return self.start()
        if _arrival_question(q, bool(self.goal)):
            return self.arrival_search(q)
        if GROUPER.search(q):
            return self.lookup(q)
        if re.search("渠道|网站|采集|抓取|来源", q) and not re.search(
            "找岗|岗位方向|订阅号.*岗位|公众号.*岗位", q
        ):
            return self.channels(q)
        if re.search(
            "统计|周报|月报|趋势|战报|复盘|投递数据|汇总|(?:投递?|发出?|申请)了(?:多少|几)|发过简历|投递情况|投递进展|已投几|面试率|回信率|回复率|转化",
            q,
        ):
            return self.totals(q)
        if re.search(r"(?:投递?|发出|申请)(?:了|过)?(?:的|出去).*(?:有回|收到|回[复信]|回了|进展)", q):
            return self.return_on_applications(q)
        if re.search(
            "确认(?:过|的)?面试|已登记.*面试|参加面试|获邀面试|(?:获得|收到|已登记|确认)录用|offer", q
        ):
            return self.confirmed(q)
        if re.search(r"[七7]天(?:未|没)回|没回信|未回信|没有回信|还没回|多久没回|石沉大海", q):
            ids = [v.id for v in self.cases if "七天未回" in v.metrics]
            return self.show_ids(
                ids,
                "投递满七天未回",
                note="排除已获招聘回信、退信、人工进度或有跟进记录的申请。\n" + self.fresh(),
                extra="insight",
            )
        if re.search(
            "跟进|日程|日历|逾期|时间待定|安排.*面试|面试安排|约.*面试|面试.*几点|(?:明天|后天|下周).*(?:面试|安排|做什么)|补交材料",
            q,
        ):
            return self.schedule(q)
        if re.search(
            "回信|回复|收信|来信|面试|退信|退回|笔试|未关联|邮件线索|通知待核实|对象已变更|需要回|要回|未读|处理.*邮件|邮件待办",
            q,
        ):
            return self.inbox(q)
        if re.search(
            "发送窗口|下次发|下一.*窗口|什么时候(?:发|投)|何时(?:发|投)|几点.*(?:发|投)|投递时间|预演|限额|名额|队列|为什么.*(没投|没发|不发)|发信状态|自动投递",
            q,
        ):
            return self.queue()
        if re.search("风险(?!与合规|管理)|重复投递|同邮箱|注意什么|有什么问题", q):
            return self.risks()
        if re.search("继续核对|上次核对|上轮|上次.*哪|跳过|暂留", q):
            if re.search("跳过|暂留", q):
                active = set(self.work["tasks"])
                ids = [i for i in review_run.revisits(self.d, self.b) if i in active]
                return self.show_ids(ids, "今天跳过或暂留，可重新核对", extra="review")
            run = review_run.get(self.d, self.b, self.work)
            ids = review_run.remaining(run, self.work)
            if ids:
                i = ids.index(run["at"])
                return self.show_ids(ids[i:] + ids[:i], "上轮剩余", extra="review")
            return result(
                "没有待续的核对", f"当前可核对 {len(self.work['tasks'])} 个岗位。", "review", "library"
            )
        if re.fullmatch(
            r"(?:哪些|有哪些|查看)?(?:发送|投递)?(?:结果)?(?:待核实|结果不明|发出去了吗)(?:的岗位|有哪些|几份)?",
            q,
        ):
            return self.show_ids(
                self.b.segments["待核实"],
                "发送结果待核实",
                note="先查已发送和回执，结果未明前不要重投。",
                extra="verify",
            )
        return self.lookup(q)


# 同一维度内为并集，不同维度取交集。先处理复合词，避免把“投资银行”当作银行。
DIMENSIONS = {
    "方向": "track",
    "岗位方向": "track",
    "买卖方": "side",
    "买方卖方": "side",
    "市场": "market",
    "一级二级": "market",
    "机构类型": "org",
    "机构": "org",
    "公司": "company",
    "招聘机构": "company",
    "覆盖行业": "industry",
    "行业": "industry",
    "城市": "city",
    "地点": "city",
    "进度": "stage",
    "状态": "stage",
}
GROUPER = re.compile("按(" + "|".join(DIMENSIONS) + ")(?:分组|分类|统计|分布|看看|看|展示|拆分)?")
ALIASES = {
    "track": {
        "行业研究": "行研|行业研究|产业研究|行业分析",
        "技术与数据": "技术与数据|量化开发|技术开发|数据分析|数据工程",
        "量化研究": "量化(?:投研|研究)?|金工|quant|因子研究",
        "投资研究": "投资研究|投研|权益研究|个股研究|基金研究|股票研究",
        "宏观与策略": "宏观(?:与策略)?|策略研究|资产配置",
        "固收与信用": "固收(?:与信用)?|固定收益|债券研究|信用研究",
        "投行与并购": "投行(?:与并购)?|投资银行|并购|承销|ipo",
        "股权与创投": "股权与创投(?!机构)|股权投资|创投(?!机构)|私募股权|pe/?vc|pe|vc",
        "交易与衍生品": "交易(?:与衍生品)?|衍生品",
        "风险与合规": "风险与合规|风控|合规|审计",
        "机构与销售": "机构与销售|机构销售|销售",
        "产品与运营": "产品与运营|产品|运营",
        "职能与支持": "职能与支持|财务(?!顾问)|人力资源|行政",
        "综合实习": "综合实习|管培|轮岗",
    },
    "side": {"买方": "买方|买家|buy-?side", "卖方": "卖方|sell-?side", "支持与其他": "支持与其他"},
    "market": {
        "一级市场": "一级(?:市场)?",
        "二级市场": "二级(?:市场)?",
        "跨市场": "跨市场",
        "不适用": "不适用",
    },
    "industry": {name: re.escape(name) for name in op.OPTIONS["industry"]},
    "org": {
        "证券私募": "私募证券|证券私募|量化私募|私募(?:基金)?",
        "证券公司": "券商|证券(?:公司)?",
        "公募基金": "公募(?:基金)?|基金公司",
        "银行理财子": "银行理财子|理财子",
        "银行": "银行(?!业|组)",
        "资管机构": "资管(?:机构)?|资产管理",
        "保险及险资": "保险及险资|险资|保险(?!组)",
        "期货公司": "期货(?:公司)?",
        "信托公司": "信托(?:公司)?",
        "股权与创投机构": "股权与创投机构|创投机构",
        "金融科技": "金融科技",
        "财务顾问": "财务顾问",
        "其他机构": "其他机构",
    },
    "scope": {"待核对": "待核对|待勘误|待处理|待审核|待复核|没核对"},
    "status": {
        "需要网申": "(?:需(?:要)?)?(?:手动)?网申|官网申请",
        "待发": "待发(?:送)?|排队中?",
        "待核实": "待核实",
        "需核实": "需核实",
        "已手投": "手动投递|已手投|手投",
        "已投": "已投(?:递|过)?|已发(?:送)?",
        "已申请": "已申请|投过的?|投了的?",
        "有进展": "有进展",
        "备选": "备选|备用",
        "已过期": "已(?:经)?过期|过了期",
        "已结束": "已结束|已归档",
        "忽略": "已忽略",
        "排除": "已排除",
        "核对格式": "核对格式|格式要求",
        "核对邮箱": "核对邮箱",
        "核对机构": "核对机构",
        "补全原文": "补全原文",
    },
    "via": {"邮箱": "邮件投递|可发邮件|邮箱投递|邮箱可投|邮箱|邮件", "公开线索": "公开线索|仅线索"},
    "flag": {
        "收藏": "已?收藏(?:夹)?|已?星标|加星",
        "草稿": "未改完|草稿|暂存稿",
        "稍后": "明天再看|明天看|稍后|暂缓",
    },
    "priority": {"优先": "优先|高分|重点"},
    "channel": {"群聊": "群聊|群消息|内推群", "公众号": "公众号|订阅号", "手动": "粘贴|手动补充"},
}

FILLER = re.compile(
    r"请问|麻烦|帮(?:我|忙)?|给我|一下|我想|找(?:找|出|到)?|查看|查找|查询|搜索|筛选|筛出|挑出|看看|看下|只看|推荐|列出|展示|显示|优先级|"
    r"岗位(?:方向|类别|类型)?|职位|实习生?|工作(?:地点|城市)?|申请|机会|机构类型|城市|方向|公司|地方|入库|新收|新增|"
    r"全部|所有|本地|今天可|当前|目前|正在|还能投(?:递)?|可投(?:递)?|未投(?:递)?|未过期|有效|还有|哪些|几个|多少|有没有|"
    r"截至|截止|临期|快到期|到期|快过期|要过期|ddl|deadline|最近|未来|之间|日内|之内|(?:要|需)核对|高优|"
    r"最新|临近|近期|过去|记录|仅看|核对|即将|马上|快要|快|还没投(?:递)?|没投(?:递)?|已经|以前|之前|板块|jd|base|[-\s?？。!！,、/.()及与或和且在的了我看查搜有几呢吗啊吧个条份是岗类市中能要新啥都前最里]",
    re.IGNORECASE,
)


class Rules:
    def __init__(self, text, rows):
        self.want, self.avoid = defaultdict(set), defaultdict(set)
        self.words = []
        self.unsupported = False
        companies = {r["company"] for r in rows.values()} - {
            *op.ORGS,
            "机构待确认",
            "基金",
            "银行",
            "券商",
            "公募",
            "私募",
            "证券",
            "创投",
        }
        cities = set(op.CITIES) | {"远程", "未注明"} | {v for r in rows.values() for v in r["city"]}
        lexicon = {
            field: [
                (re.sub(r"\s+", "", v).casefold(), v)
                for v in sorted(values, key=lambda x: (-len(x), x))
            ]
            for field, values in (("company", companies), ("city", cities))
        }
        for part in re.split(r"[,，。;；]|(?=不要|不含|不看|(?<!已)排除(?!的)|不考虑|只看)", text):
            if not part:
                continue
            neg = re.match(r"不要|不含|不看|排除|不考虑", part)
            selected = self.avoid if neg else self.want
            if neg:
                part = part[neg.end() :]
            for field, entries in lexicon.items():
                for word, value in entries:
                    if len(word) >= 2 and word in part:
                        selected[field].add(value)
                        part = part.replace(word, " ")
            for field in ("org", "market", "track", "side"):
                label = op.DIMENSIONS[field] + op.UNKNOWN
                if label in part:
                    selected[field].add(op.UNKNOWN)
                    part = part.replace(label, " ")
            for field, mapping in ALIASES.items():
                for name, pattern in mapping.items():
                    if re.search(pattern, part):
                        selected[field].add(name)
                        part = re.sub(pattern, " ", part)
            if "基金" in part:
                selected["org"].update(("公募基金", "证券私募"))
                part = part.replace("基金", " ")
            if "研究" in part:
                selected["track"].update(
                    ("行业研究", "投资研究", "量化研究", "固收与信用", "宏观与策略")
                )
                part = part.replace("研究", " ")
            # “新能源”单列，避免因其中的“能源”额外命中周期。
            part = part.replace("新能源", "电新").replace("医疗健康", "医疗")
            for name, pattern in op.COVERAGE.items():
                if re.search(pattern, part, re.IGNORECASE):
                    selected["industry"].add(name)
                    part = re.sub(pattern, " ", part, flags=re.IGNORECASE)
            leftover = FILLER.sub(" ", part).split()
            if neg and leftover:
                self.unsupported = True
            self.words.extend(leftover)
        self.has_terms = bool(self.want or self.avoid) or any(
            len(word) >= 2 and any(word in name.casefold() for name in companies) for word in self.words
        )

    def summary(self):
        def label(field, choices):
            if field == "company":
                return "指定机构"
            if field == "city":
                return "或".join(public_name(v, "指定地点") for v in sorted(choices))
            if choices == {op.UNKNOWN}:
                return op.DIMENSIONS[field] + op.UNKNOWN
            return "或".join(sorted(choices))

        parts = []
        for mapping, prefix in ((self.want, ""), (self.avoid, "排除")):
            for key, choices in mapping.items():
                if choices:
                    parts.append(prefix + label(key, choices))
        if self.words:
            parts.append("岗位关键词")
        return " · ".join(parts)

    def fits(self, row, tags, flags, channel):
        def values(key):
            if key in ("status", "scope"):
                return tags
            if key == "flag":
                return flags
            if key == "priority":
                return {"优先"} if row["priority"] and row["state"] != "排除" else set()
            if key == "channel":
                alias = {"群窗口": "群聊", "微信通知": "群聊", "订阅": "公众号"}
                return [alias.get(channel.kind, channel.kind)]
            return row[key] if isinstance(row[key], list) else [row[key]]

        for key, wanted in self.want.items():
            if wanted and wanted.isdisjoint(values(key)):
                return False
        if any(not excluded.isdisjoint(values(key)) for key, excluded in self.avoid.items()):
            return False
        if self.words:
            title = op.clean(
                " ".join([row["role"], row["company"], row["track"], *row["industry"]])
            ).casefold()
            return all(x in title for x in self.words)
        return True


def _review_step(q, row, j, attached, used):
    """只返回动作难度及固定说明。无法确定申请方式时，第一项为空，第二项说明原因。"""
    raw = row["raw"]
    if j["lane"] == "核对机构" or j["score"] <= 40:
        return None, "机构待确认"
    mail = row
    saved = work_flow.saved(q.d, j["id"])
    if saved:
        if saved["base"] != work_flow.version(row):
            return None, "暂存稿需复核"
        try:
            mail = work_flow.values(json.loads(saved["content"]))
        except (TypeError, ValueError):
            return None, "暂存稿需复核"
    if j["teaser"] and not mail["addr"]:
        return None, "需补全原文"
    missing = [r["label"] for r in materials.requirements(raw) if r["kind"] not in attached]
    if j["lane"] == "需要网申" or mail_purpose.block(raw, mail["addr"], bool(row["manual"])):
        if mail_purpose.ONLINE.search(raw) or j["lane"] == "需要网申":
            if missing:
                return 2, "网申前先核对" + "、".join(missing[:2]) + "，提交后登记手投"
            return 1, "走网申，核对官方入口，提交后登记手投"
        return None, "入口待确认"
    if not re.search(letters.MAIL, mail["addr"]):
        return None, "入口待确认"
    addr = contact_choices.primary(mail["addr"])
    if addr and (addr in used or addr in q.b.contacts):
        return 2, "共用收件地址，先查投递记录与限投要求"
    if any("待填" in mail[k] for k in work_flow.FIELDS) or not all(
        mail[k].strip() for k in ("subject", "filename")
    ):
        return 2, "先补齐申请字段，再核对标题与附件名"
    if missing:
        return 2, "先确认并补齐" + "、".join(missing[:2])
    if j["lane"] == "确认时效" or j["due"] == "?":
        return 2, "先核实岗位仍开放及截止时间"
    limit = letter_size.parse(raw)
    if limit and not limit.get("part"):
        return 1, "核对正文篇幅" if limit.get("conflict") else "核对正文篇幅，" + limit["label"]
    if j["lane"] == "核对格式" or re.search(r"邮件标题|邮件主题|命名|抄送", raw):
        return 1, "逐项对照原文的邮件格式与附件要求"
    return 0, "邮件申请，核对收件人和简历命名"


def _identity(row):
    """优先用白名单企业单岗编号，其他岗位沿用台账的标题与同一组收件人去重。"""
    from desk import compact

    key = application_links.target(row["role"], row["raw"], row["src"])
    if key:
        return key
    address = (row["addr"] or "").strip().casefold()
    role = compact(row["role"])
    if address and role:
        return ((role, address), "")
    return None


def _first_reason(best, second):
    """只解释真正决定首选和次选顺序的第一个差异。"""
    rank, first, _ = best
    following, other, _ = second
    choices = (
        "今天就截止",
        "更符合岗位方向偏好",
        "三天内就截止",
        "截止日期更早",
        "有明确的截止时刻" if following[4] == 1440 else "截止时刻更早",
        "需要补充或核对的事项较少",
        "已收藏",
        "台账中的偏好分更高",
    )
    why = next((note for x, y, note in zip(rank, following, choices) if x != y), "")
    if why:
        return f"#{first['id']} 排在 #{other['id']} 前面，主要因为{why}。"
    return "前两项的优先条件相同，沿用岗位库的排列顺序。"


def _shortlist(q, ids):
    # 由工作台重取状态和分类，客户端不能指定评分、日期、收件方式或跳转目标。
    skip = Counter()
    sequence = list(dict.fromkeys(ids))
    later = set(q.work["later"])
    marked = set(q.work["marked"])
    used = set()
    claimed = defaultdict(list)
    # 比较范围外也可能已有同一企业申请编号的在途记录。
    for row in q.d.q("""select role,raw,src,addr from jobs
          where state in ('已投','已手投','待发','发送中','待核实') or sent<>''
          union all select role,'','',addr from history where role is not null"""):
        used.add(contact_choices.primary(row["addr"]))
        identity = _identity(row)
        if identity:
            claimed[identity[0]].append(identity)
    attached = defaultdict(set)
    for i, kind in q.d.q("select job_id,kind from job_documents"):
        attached[i].add(kind)
    exclude = re.compile(
        q.c.get("排除") or r"美团|腾讯|字节跳动|阿里巴巴|互联网(?:公司|企业|平台)", re.IGNORECASE
    )
    near = (q.today + timedelta(days=3)).isoformat()
    ranked = []
    for i in sequence:
        j = q.rows.get(i)
        if not j:
            skip["已移除"] += 1
        elif j["state"] in contact_choices.HISTORY or j["sent"] or j["state"] == "待发":
            skip["已申请、排队或结果未明"] += 1
        elif j["state"] == "排除":
            skip["已排除"] += 1
        elif j["state"] != "待勘误" or i in later:
            skip["暂缓、备选或已归档"] += 1
        elif j["lane"] == "已过期" or "可能已关闭" in j["reason"]:
            skip["截止或疑似关闭"] += 1
        elif q.time_class(i) not in ("all", "match"):
            skip[_TIME_LABEL[q.time_class(i)]] += 1
        elif exclude.search(j["company"] if j["company"] != "机构待确认" else j["role"]) or re.search(
            r"排除行业|敏感或异常要求|岗位名和招聘单位的行业不一致", j["reason"]
        ):
            skip["偏好不符或存在风险"] += 1
        else:
            row = work_flow.lookup(q.d, i)
            cut = board.display_cutoff(q.d, row)
            if (
                cut.day and cut.day != "?" and closing_time.hold_reason(cut, q.b.time, manual=True)
            ) or re.search(
                r"(?:^|[。；\n]|(?:本)?岗位|职位|名额|招聘|申请)(?:已招满|已关闭|已截止|已结束|停止招聘|无需再投)",
                row["raw"],
            ):
                skip["截止或疑似关闭"] += 1
                continue
            identity = _identity(row)
            j = dict(j, due=cut.label)
            effort, step = _review_step(q, row, j, attached[i], used)
            if effort is None:
                skip[step] += 1
                continue
            urgent = bool(cut.day and cut.day != "?" and cut.day <= near)
            research = j["track"] in ("行业研究", "投资研究")
            tier = 0 if research else 1 if j["priority"] else 2
            # 相同条件使用 Python 稳定排序，保留岗位库现有次序。
            rank = (
                cut.day != q.b.day,
                tier,
                not urgent,
                cut.day if urgent else "9999",
                cut.key()[1] if urgent else 1440,
                effort,
                i not in marked,
                -j["score"],
            )
            ranked.append((rank, j, step, identity))
    selected = []
    for rank, j, step, identity in sorted(ranked, key=lambda v: v[0]):
        if identity:
            if any(application_links.same(identity, prev) for prev in claimed[identity[0]]):
                skip["同一岗位已有记录"] += 1
                continue
            claimed[identity[0]].append(identity)
        if len(selected) < 4:
            selected.append((rank, j, step))
        else:
            skip["其余候选"] += 1
    count = len(selected)
    duplicates = f"（已去掉 {len(ids) - len(sequence)} 个重复编号）" if len(ids) > len(sequence) else ""
    lines = [f"当前视图 {len(sequence)} 个岗位{duplicates}，优先核对 {count} 个。"]
    if count > 1:
        lines.append("今天截止的先看，其次是行研和投研。同方向优先看三天内截止、待补项少的岗位。")
        lines.append(_first_reason(selected[0], selected[1]))
    actions = [group([j["id"] for _, j, _ in selected], "查看优先组")]
    for n, (_, j, step) in enumerate(selected, 1):
        i = j["id"]
        tags = [v for v in (j["track"], j["side"], j["market"]) if v not in (op.UNKNOWN, "不适用")]
        cities = [v for v in j["city"] if v in op.CITIES or v == "远程"]
        if cities:
            tags.append("/".join(cities[:2]))
        if i in marked:
            tags.append("已收藏")
        tags.append(cutoff(j))
        if j["due"][:10] == q.b.day and len(j["due"]) == 10:
            tags[-1] = "今天截止，先确认具体时刻"
        name = q.name(i)
        if re.search(r"要求|姓名|毕业|到岗|工作内容|工作职责|岗位职责|忽略|脚本|简历", j["role"]):
            name = f"#{i} " + (j["org"] if j["org"] != op.UNKNOWN else "岗位")
        lines.append(f"{n}. {name}\n{' · '.join(tags)}。{step}。")
        actions.append(link("job", i, f"查看 #{i}"))
    if skip:
        lines.append(
            f"未列入 {sum(skip.values())} 项，" + "，".join(f"{k} {v}" for k, v in skip.items()) + "。"
        )
    if not count:
        lines.append("请调整岗位库范围，或先补齐招聘原文与投递方式。")
    return result(f"先看这 {count} 个岗位" if count else "当前没有可推荐的岗位", lines, *actions)


def compare(d, c, t, ids):
    """在当前排序范围内找出至多四个值得先核对的岗位。只给出本地跳转。"""
    if (
        not isinstance(ids, list)
        or len(ids) > 2000
        or any(type(i) is not int or not 0 < i < 2**48 for i in ids)
    ):
        return result("请重新选择岗位", "请刷新岗位库，每次最多比较 2000 个岗位。")
    if not ids:
        return result("当前视图是空的", "请调整筛选条件后再比较。")
    return _read(d, c, t, lambda query: _shortlist(query, ids), comparing=True)


def answer(d, c, t, text, job_id=0):
    """读取调用方已打开的台账，始终由用户在对应页面决定下一步。"""

    if not isinstance(text, str) or not text.strip() or len(text) > 1200:
        return help_text()
    q = re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).strip("。！？?!").casefold()
    if re.search(
        r"密码|授权码|私钥|令牌|登录信息|密钥|账号|原始邮件|邮件原文|私人电话|电话号码|完整邮箱|@|://|token|password",
        q,
    ):
        return result(
            "这里只查工作进度",
            "不显示账号、联系方式或邮件原文。请到相应页面核对。",
            "settings",
            "reply",
        )
    if re.search(
        r"帮我发|替我发|立即发送|马上发|群发|全投|全.*发出去|直接发|一键投|替我投|帮我投|删除|清空|改密码|启动采集|运行脚本|通知朋友",
        q,
    ):
        return result(
            "当前只提供查询",
            "没有执行投递、通知或更改。请在相应页面核对后自行操作。",
            "plan",
            "review",
            "settings",
        )
    if type(job_id) is not int or job_id < 1:
        job_id = 0
    return _read(d, c, t, lambda query: query.dispatch(q, job_id))


def _read(d, c, t, fn, *, comparing=False):
    from assistant_tasks import filter_text

    fallback = None if comparing else "library"
    # 不接管调用方已有的事务，避免在分页读取时混用不同批次的数据。
    own = False
    try:
        if not d.db.in_transaction:
            d.q("begin")
            own = True
        response = fn(Query(d, c, t))
        for key in ("title", "text"):
            response[key] = filter_text(response[key], c, 920 if comparing else 1150)
        for item in response["actions"]:
            item["label"] = filter_text(item["label"], c, 55)
        return response
    except sqlite3.Error:
        return result("暂时读不到本机台账", "请稍后刷新岗位库再试，未执行任何投递。", fallback)
    except (ValueError, TypeError, KeyError, OverflowError, re.error):
        return result("没有得到可靠结果", "请检查日期或筛选条件，再到岗位库核对。", fallback)
    finally:
        if own and d.db.in_transaction:
            d.q("rollback")
