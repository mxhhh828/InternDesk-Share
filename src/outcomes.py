"""按实际投递的岗位归集回信、跟进和人工确认的进展。仅本地统计。"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import followup

SCHEMA = """
create table if not exists hand_dates(job_id integer primary key, day text not null);
create table if not exists progress_events(
    id integer primary key autoincrement, job_id integer not null, day text not null, kind text not null,
    recorded text not null, unique(job_id,day,kind));
create index if not exists progress_by_day on progress_events(job_id,day,id);
"""
MARKS = (
    "收到笔试",
    "获邀面试",
    "参加面试",
    "获得录用",
    "接受录用",
    "明确未通过",
    "主动结束",
)
INTERVIEWS = {"获邀面试", "参加面试"}
OFFERS = {"获得录用", "接受录用"}
REPLIES = {"招聘回信", "面试或进度", "未通过", "疑似招聘回信"}
APPLIED = {"已手投", "已投"}
PERIODS = {"近 7 天": 7, "近 30 天": 30, "近 90 天": 90, "全部时间": 0}
METRICS = ("已申请", "招聘回信", "面试", "录用", "七天未回")
MORE = ("疑似退信", "仅自动回复", "有进度提示", "明确未通过", "已手投", "手投日期待补")
NOTES = {
    "已申请": "按投递日期选取申请。含 SMTP 接收与已手投，每个岗位只统计一次。",
    "招聘回信": "有已关联的招聘回信、进度或拒信。自动回复、退信和未匹配邮件不计入。",
    "面试": "已登记获邀或参加面试的申请。招聘邮件的进度提示不会直接计作面试。",
    "录用": "只计本人或助理已登记获得或接受录用的申请。",
    "七天未回": "投递日已过七个自然日，无招聘回信、退信、人工进展或进行中的跟进。不会自动催信。",
    "疑似退信": "存在已匹配的退信提示。同一申请也可能有其他来信，请查原邮箱。",
    "仅自动回复": "关联的来信均为自动回复。",
    "有进度提示": "匹配到面试、笔试、补材料或其他进度提示。确认后可在详情登记。",
    "明确未通过": "最近一次人工登记为明确未通过。",
    "已手投": "手投日期默认是标记日，可以在详情更正。投递前检查此记录可避免重复。",
    "手投日期待补": "旧版已手投记录缺少时间，仅在全部时间可见。双击补录实际投递日。",
}


def valid_day(value, t):
    try:
        parsed = date.fromisoformat(value)
        if (
            value != parsed.isoformat()
            or parsed > followup.local(t).date()
            or parsed.year < 2000
        ):
            raise ValueError
        return parsed.isoformat()
    except (TypeError, ValueError):
        raise ValueError(
            "请按 2027-01-08 格式填写已经发生的日期，不可晚于今天"
        ) from None


def check_job(d, job_id):
    row = d.q(
        """select j.id,j.state,j.sent,m.day from jobs j left join hand_dates m on m.job_id=j.id
          where j.id=?""",
        (job_id,),
    ).fetchone()
    if not row or row["state"] not in APPLIED:
        raise ValueError("只可登记已投或已手投的申请，请刷新台账")
    return row


def hand_date(d, job_id, prior, value, t):
    when = valid_day(value, t)

    def save():
        row = check_job(d, job_id)
        if row["state"] != "已手投" or (row["day"] or "") != prior:
            raise ValueError("手投日期或状态已变化，请刷新")
        if d.q(
            "select 1 from progress_events where job_id=? and day<? limit 1",
            (job_id, when),
        ).fetchone():
            raise ValueError("投递日不能晚于已登记的进展日，请核对时间")
        d.q("insert or replace into hand_dates values(?,?)", (job_id, when))
        d.log(f"已核对申请 #{job_id} 的手投日期")

    followup._commit(d, save)


def record(d, job_id, kind, day, t):
    when = valid_day(day, t)
    if kind not in MARKS:
        raise ValueError("请选择一项已经确认的进展")

    def save():
        row = check_job(d, job_id)
        ref = (row["sent"] or "")[:10] if row["state"] == "已投" else row["day"]
        if ref and when < ref:
            raise ValueError("进展日早于投递日，请先核对日期")
        if d.q(
            "select 1 from progress_events where job_id=? and day=? and kind=?",
            (job_id, when, kind),
        ).fetchone():
            raise ValueError("已经登记过同一天的相同进展")
        uid = d.q(
            "insert into progress_events(job_id,day,kind,recorded) values(?,?,?,?)",
            (job_id, when, kind, followup.minute(t)),
        ).lastrowid
        d.log(f"申请 #{job_id} · 登记进展 · {kind}")
        return uid

    return followup._commit(d, save)


def remove(d, item):
    def undo():
        check_job(d, item["job_id"])
        changed = d.q(
            "delete from progress_events where id=? and job_id=? and kind=? and day=? and recorded=?",
            (item["id"], item["job_id"], item["kind"], item["day"], item["recorded"]),
        ).rowcount
        if changed != 1:
            raise ValueError("记录已变化，请刷新")
        d.log(f"申请 #{item['job_id']} · 撤销一条人工进展")

    followup._commit(d, undo)


@dataclass
class Case:
    id: int
    day: str
    channel: str
    role: str
    state: str
    priority: bool
    mails: list = field(default_factory=list)
    marks: list = field(default_factory=list)
    tasks: list = field(default_factory=list)
    metrics: set = field(default_factory=set)
    last: str = ""
    stage: str = ""
    label: str = ""

    def summarize(self, today):
        self.metrics = {"已申请"}
        if self.state == "已手投":
            self.metrics.add("已手投")
            if not self.day:
                self.metrics.add("手投日期待补")
        self.mails.sort(
            key=lambda r: (r["mail_date"] or r["created"], r["uid"]), reverse=True
        )
        kinds = {a["kind"].removeprefix("待核对 · ") for a in self.mails}
        steps = {r["kind"] for r in self.marks}
        if kinds & REPLIES:
            self.metrics.add("招聘回信")
        if "面试或进度" in kinds:
            self.metrics.add("有进度提示")
        if kinds == {"自动回复"}:
            self.metrics.add("仅自动回复")
        if "疑似退信" in kinds:
            self.metrics.add("疑似退信")
        if steps & INTERVIEWS:
            self.metrics.add("面试")
        if steps & OFFERS:
            self.metrics.add("录用")
        if self.marks:
            self.stage = self.marks[-1]["kind"]
            if self.stage == "明确未通过":
                self.metrics.add("明确未通过")
        self.label = (
            "进度提示"
            if "有进度提示" in self.metrics
            else "收到拒信"
            if "未通过" in kinds
            else "有招聘回信"
            if "招聘回信" in self.metrics
            else "疑似退信"
            if "疑似退信" in self.metrics
            else "仅自动回复"
            if "仅自动回复" in self.metrics
            else "未见回信"
        )
        if self.mails:
            r = self.mails[0]
            self.last = (r["mail_date"] or r["created"])[:10]
        if (
            self.day
            and self.day <= (today - timedelta(days=7)).isoformat()
            and not (
                self.metrics & {"招聘回信", "疑似退信"} or self.marks or self.tasks
            )
        ):
            self.metrics.add("七天未回")


def collect(d, b):
    dates = dict(d.q("select job_id,day from hand_dates"))
    cases = {}
    for uid, j in b.jobs.items():
        if j["state"] not in APPLIED:
            continue
        when = dates.get(uid, "") if j["state"] == "已手投" else (j["sent"] or "")[:10]
        cases[uid] = Case(uid, when, j["channel"], j["role"], j["state"], j["priority"])
    for a in b.alerts.values():
        if a["job_id"] in cases:
            cases[a["job_id"]].mails.append(a)
    for a in b.schedule.values():
        if a["job_id"] in cases:
            cases[a["job_id"]].tasks.append(a)
    for r in d.q("select * from progress_events order by day,id"):
        if r["job_id"] in cases:
            cases[r["job_id"]].marks.append(dict(r))
    for a in cases.values():
        a.summarize(b.time.date())
    return sorted(cases.values(), key=lambda a: (a.day, a.id), reverse=True)


def select(cases, t, days=30, channel="", priority=False, metric="已申请"):
    today = followup.local(t).date()
    start = (today - timedelta(days=days - 1)).isoformat() if days else ""
    end = today.isoformat()
    return [
        r
        for r in cases
        if start <= r.day <= end
        and (not channel or channel == r.channel)
        and (not priority or r.priority)
        and metric in r.metrics
    ]


def counts(cases):
    return {name: sum(name in r.metrics for r in cases) for name in METRICS + MORE}


def grouped(cases):
    groups = defaultdict(list)
    for r in cases:
        groups[r.channel].append(r)
    return {uid: counts(subset) for uid, subset in groups.items()}


def rate(num, denom):
    return f"{100 * num / denom:.1f}%" if denom else "—"
