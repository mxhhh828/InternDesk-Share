"""助理首页的只读统计。分组保留实际记录编号，所见数字与点击后的明细共用一份快照。"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from hashlib import sha256

import application_links
import closing_time
import contact_choices
import followup
import intake
import listing_cards
import mail_guard
import planner
import source_watch
import status
import triage
from letters import key
from sources import CN

SKIP = {"历史群消息", "重复"}
BAD = {"采集异常", "部分异常", "可能中断", "记录过期", "读取异常"}
PERIOD = {1: "今日", 7: "近 7 天", 30: "近 30 天"}
HELP = (
    (
        "新增 JD",
        "按北京时间首次入库的自然日计数。重复原文只保留一次，排除标记为重复和历史群消息的记录。包含备选和行业不符，未按用人方年级或时长筛除。",
    ),
    (
        "渠道归属",
        "同一份 JD 从多个入口重复出现时归首个入库渠道。以新渠道补全旧稿不重复加一。历史群消息再次发布时，按重新收到的日期归入。",
    ),
    (
        "本轮新增",
        "当前或最近一次抓取中首次入库的 JD。可能少于页面条数，也可能因一篇含多个岗位超过页面条数。未检查、停用和无记录用横杠。",
    ),
    (
        "待勘误",
        "当前仍在等待核对且未明确过期的申请，包含需网申、格式不全和邮箱待核实。各类待办可能指向同一岗位。",
    ),
    (
        "待投递",
        "当前排队的申请。真正发送前还要检查资料、投递历史、截止时刻和窗口名额。",
    ),
    (
        "已投",
        "区间内 SMTP 已接受的申请。手工投递、结果待核实和退信提醒单列。服务器接受不表示 HR 已读。",
    ),
    (
        "回信待办",
        "所有未标记处理的线索。按邮件头匹配，含自动回复、疑似退信和未匹配的面试提醒。通知过朋友的仍需处理。",
    ),
    (
        "日期范围",
        "今日、近 7 天、近 30 天均含当天，仅改变新增、已投及对应渠道的区间统计。待办、待发和采集状态显示当前值。",
    ),
)


@dataclass
class Channel:
    uid: str
    name: str
    kind: str
    status: str = ""
    at: str = ""
    url: str = ""
    batch: str = ""
    source_index: int = -1
    success: str = ""
    errors: int = 0
    processed: int = 0
    count: int = 0
    total: list = field(default_factory=list)
    added: list = field(default_factory=list)
    latest: list = field(default_factory=list)
    references: list = field(default_factory=list)
    priority: list = field(default_factory=list)
    check: list = field(default_factory=list)
    ready: list = field(default_factory=list)
    sent: list = field(default_factory=list)
    original: list = field(default_factory=list)
    scanned: bool = False

    @property
    def web(self):
        return self.source_index >= 0

    @property
    def latest_label(self):
        return (
            str(len(self.latest))
            if self.batch
            and (self.latest or self.status not in ("采集异常", "可能中断"))
            else "—"
        )

    @property
    def count_label(self):
        return str(len(self.added)) if self.scanned or self.added else "—"

    @property
    def attention(self):
        return self.status in BAD


@dataclass(frozen=True)
class Action:
    level: str
    title: str
    detail: str
    target: str
    amount: int | None = None


@dataclass
class Board:
    time: datetime
    days: int
    channels: dict = field(default_factory=dict)
    jobs: dict = field(default_factory=dict)
    segments: dict = field(default_factory=lambda: defaultdict(list))
    alerts: dict = field(default_factory=dict)
    replies: dict = field(default_factory=lambda: defaultdict(list))
    trend: dict = field(default_factory=dict)
    actions: list = field(default_factory=list)
    issues: int = 0
    warnings: list = field(default_factory=list)
    last_check: str = ""
    next_window: str = ""
    last_scan: str = ""
    quota: int = 0
    left: int = 0
    state: str = ""
    incomplete: bool = False
    calendar: dict = field(default_factory=dict)
    contacts: dict = field(default_factory=dict)
    schedule: dict = field(default_factory=dict)

    @property
    def day(self):
        return self.time.date().isoformat()

    @property
    def since(self):
        return (self.time.date() - timedelta(days=self.days - 1)).isoformat()

    @property
    def title(self):
        return PERIOD[self.days]

    def in_scope(self, stamp):
        return bool(stamp and self.since <= stamp[:10] <= self.day)

    @property
    def online(self):
        return [r for r in self.channels.values() if r.web and r.status != "已停用"]

    @property
    def disabled(self):
        return sum(r.web and r.status == "已停用" for r in self.channels.values())

    @property
    def total_ok(self):
        return sum(r.status == "正常" for r in self.online)

    def channels_for(self, sort="新增", group="全部"):
        rows = list(self.channels.values())
        if group == "网页":
            rows = [r for r in rows if r.web and r.kind != "订阅"]
        if group == "微信与补充":
            rows = [r for r in rows if not r.web or r.kind == "订阅"]
        if group == "需留意":
            rows = [
                r for r in rows if r.attention or r.status in ("未接入", "尚未检查")
            ]
        if sort == "新增":
            rows.sort(
                key=lambda r: (
                    -len(r.added),
                    -len(r.priority),
                    not r.attention,
                    not r.web,
                )
            )
        elif sort == "本轮":
            rows.sort(key=lambda r: (not bool(r.batch), -len(r.latest), -len(r.added)))
        elif sort == "待处理":
            rows.sort(key=lambda r: (not r.attention, -len(r.check), not r.web))
        elif sort == "优先岗":
            rows.sort(key=lambda r: (-len(r.priority), -len(r.added)))
        return rows


def time_string(stamp):
    if not stamp:
        return ""
    return datetime.fromtimestamp(float(stamp), CN).isoformat(timespec="seconds")


def load_channels(d, c, b):
    hosts = defaultdict(list)
    health = list(source_watch.rows(d, c, b.time))
    freshest = {}
    for r in d.q(
        """select channel,batch,started,finished from scan_batches
     where started >= ? or rowid in (select max(rowid) from scan_batches group by channel)
     order by rowid""",
        ((b.time.date() - timedelta(days=30)).isoformat(),),
    ):
        freshest[r["channel"]] = r
        if r["finished"] and r["finished"][:10] in b.trend:
            b.trend[r["finished"][:10]]["checked"] += 1
    seen = set()
    for i, (source, state) in enumerate(zip(c["来源"], health)):
        label = state["name"].split("  ", 1)[-1]
        ref = intake.web(source, label)
        if ref.channel in seen:
            continue
        seen.add(ref.channel)
        hosts[intake.host(source["url"])].append(ref)
        ch = Channel(
            ref.channel,
            label,
            ref.kind,
            state["status"],
            state["finished"] or state["started"],
            source["url"],
            source_index=i,
            success=state["success"],
            errors=state["errors"],
            processed=state["posts"],
            count=state["added"],
        )
        last = freshest.get(ch.uid)
        if last and last["started"] == state["started"]:
            ch.batch = last["batch"]
        ch.scanned = bool(state["success"] and b.in_scope(state["success"]))
        b.channels[ref.channel] = ch

    problems = {r[0] for r in d.q("select target from issues where handled=0")}

    def local(ref, at="", problem=False, state=""):
        if problem:
            state = "读取异常"
        elif not state:
            state = "已检查" if at else "尚未检查"
        r = Channel(ref.channel, ref.name, ref.kind, state, at, success=at)
        r.scanned = bool(b.in_scope(at) or state == "手动")
        b.channels[ref.channel] = r

    if c.get("独立群窗口"):
        for name in c["独立群窗口名单"]:
            local(
                intake.group(name),
                d.value("window-ok/" + key(name)) or "",
                "独立群窗口 · " + name in problems or "独立群窗口" in problems,
            )
    if c.get("读取系统通知", True):
        for name in c["微信通知名单"]:
            local(
                intake.group(name, True),
                d.value("notice_ok") or "",
                "微信通知" in problems,
            )
    if c["群聊导出目录"]:
        folder = c["群聊导出目录"]
        local(
            intake.GROUP,
            d.value("groups_dir_ok") or "",
            any(
                p == folder or p.startswith(folder.rstrip("/\\") + "\\")
                for p in problems
            ),
        )
    import wx_watch, wx_entries

    tracked = (
        wx_watch.brief(d, b.time)["rows"]
        if wx_watch.subscribers(wx_watch.config(d))
        else []
    )
    for row in tracked:
        ref = wx_entries.origin(row["kind"], row["name"])
        old = b.channels.get(ref.channel)
        if old and (old.success or "") > (row["at"] or ""):
            continue
        local(ref, row["at"], state=row["status"])
    local(intake.MANUAL, state="手动")
    local(
        intake.DROP,
        d.value("drop_ok") or "",
        any(p == str(d.drop) or p.startswith(str(d.drop) + "\\") for p in problems),
    )
    local(
        intake.MAIL,
        b.last_check,
        d.scan_incomplete() and d.secret.exists(),
        "" if d.secret.exists() else "未接入",
    )
    if (
        not tracked
        and not c["群聊导出目录"]
        and not c.get("独立群窗口")
        and not (c.get("读取系统通知", True) and c["微信通知名单"])
    ):
        local(
            intake.Origin("unlinked/weixin", "微信通知与群聊", "微信"), state="未接入"
        )
    return hosts


def display_cutoff(d, j):
    """只在工作台复用时间解析，实际入队、预演及发送独立核验。未保存原文。"""
    cache = getattr(d, "display_deadlines", None)
    if cache is None:
        return closing_time.for_job(j)
    fingerprint = (
        j["created"][:10],
        j["due"],
        sha256(j["raw"].encode("utf8")).digest(),
    )
    rec = cache.get(j["id"])
    if rec and rec[0] == fingerprint:
        return rec[1]
    cutoff = closing_time.for_job(j)
    if len(cache) >= 32768 and j["id"] not in cache:
        cache.clear()
    cache[j["id"]] = (fingerprint, cutoff)
    return cutoff


def load_jobs(d, b, hosts):
    completed = {
        r[0] for r in d.q("select job_id from jd_supplements where detailed=1")
    }
    day = b.day
    near = (b.time.date() + timedelta(days=3)).isoformat()
    data = b.segments
    select = """select j.id,j.role,j.state,j.score,j.created,j.sent,j.due,j.addr,j.reason,
            case when (j.state='待勘误' and coalesce(j.addr,'')='') or
                    (j.state in ('待勘误','备选','待发') and j.due not in ('','?')) then j.raw else '' end as raw,j.src,
            s.channel,s.name,s.kind,s.arrived,s.initial,s.batch
            from jobs j left join job_sources s on j.id=s.job_id
            order by j.score desc,case when j.due in ('','?') then '9999' else j.due end,j.id desc"""
    for j in d.q(select):
        uid = j["id"]
        state = j["state"]
        arrived = j["arrived"] or j["created"]
        if j["channel"]:
            ref = intake.Origin(j["channel"], j["name"], j["kind"], j["batch"])
        else:
            ref = intake.legacy(j["src"], hosts)
        ch = b.channels.get(ref.channel)
        if ch is None:
            ch = Channel(
                ref.channel,
                ref.name,
                ref.kind,
                "已有记录" if ref.kind in ("文章", "公众号", "微信") else "旧渠道",
            )
            b.channels[ref.channel] = ch
        ch.original.append(uid)
        new = (j["initial"] or state) not in SKIP and state != "重复"
        priority = j["score"] >= 100
        lane = triage.lane(j, b.time.date())
        cutoff = j["due"] or ""
        actual_cut = cutoff
        stale = lane == "已过期"
        if cutoff and cutoff != "?" and state in {"待发", "待勘误", "备选"}:
            cut = display_cutoff(d, j)
            actual_cut = cut.label
            if cut.day and cut.day != "?" and cut.day < day and state == "备选":
                stale = True
                lane = "已过期"
            if (
                cut.day == day
                and cut.minute is not None
                and closing_time.hold_reason(cut, b.time)
            ):
                stale = True
                lane = "已过期"
        b.jobs[uid] = dict(
            id=uid,
            role=j["role"],
            state=state,
            src=j["src"],
            arrived=arrived,
            channel=ch.uid,
            batch=ref.batch,
            priority=priority,
            fromListing=listing_cards.is_summary(j["src"]),
            teaser=listing_cards.is_summary(j["src"]) and uid not in completed,
            lane=lane,
            due=actual_cut,
            reason=j["reason"],
            sent=j["sent"],
            score=j["score"],
            primary=contact_choices.primary(j["addr"]),
            initial=j["initial"] or state,
        )
        data["全部"].append(uid)
        data["状态/" + state].append(uid)
        if new:
            ch.total.append(uid)
            if ch.batch and ch.batch == ref.batch:
                ch.latest.append(uid)
            if arrived[:10] in b.trend:
                b.trend[arrived[:10]]["new"] += 1
            if b.in_scope(arrived):
                ch.added.append(uid)
                data["新增"].append(uid)
                if priority and state != "排除":
                    ch.priority.append(uid)
                    data["优先新增"].append(uid)
        if state == "已投":
            if j["sent"][:10] in b.trend:
                b.trend[j["sent"][:10]]["sent"] += 1
            if b.in_scope(j["sent"]):
                ch.sent.append(uid)
                data["已投"].append(uid)
        if state == "待核实":
            data["待核实"].append(uid)
        if state == "待发":
            data["待发"].append(uid)
            ch.ready.append(uid)
        if stale:
            data["已过期"].append(uid)
            continue
        if state == "待勘误":
            ch.check.append(uid)
            data["待勘误"].append(uid)
            data["分类/" + lane].append(uid)
            if priority:
                data["优先勘误"].append(uid)
        if state in ("待发", "待勘误") and day <= cutoff <= near:
            data["临近截止"].append(uid)
            if state == "待勘误":
                data["临期勘误"].append(uid)
    for name in ("临近截止", "临期勘误"):
        data[name].sort(key=lambda i: (b.jobs[i]["due"], -b.jobs[i]["score"]))
    data["已投"].sort(key=lambda i: b.jobs[i]["sent"], reverse=True)
    b.contacts = contact_choices.grouped(b.jobs.values())


def load_replies(d, b):
    for a in d.q("""select a.uid,kind,role,state,created,job_id,mail_date,match_type
          from alerts a left join reply_meta using(uid)
          order by case when kind like '%面试%' then 0 when kind like '%退信%' then 1
                   when kind='自动回复' then 3 else 2 end,created desc"""):
        uid = a["uid"]
        b.alerts[uid] = dict(a)
        if a["created"][:10] in b.trend:
            b.trend[a["created"][:10]]["reply"] += 1
        if b.in_scope(a["created"]):
            b.replies["新增"].append(uid)
        if a["state"] == "已处理":
            continue
        b.replies["待办"].append(uid)
        if "面试" in a["kind"]:
            b.replies["面试"].append(uid)
        if "退信" in a["kind"]:
            b.replies["退信"].append(uid)
        if a["state"] == "通知待核实":
            b.replies["通知待核实"].append(uid)
        if a["state"] == "对象已变更":
            b.replies["对象已变更"].append(uid)
        if not a["job_id"]:
            b.replies["未关联"].append(uid)
        if a["state"] == "待通知":
            b.replies["待通知"].append(uid)
        if a["kind"] == "自动回复":
            b.replies["自动回复"].append(uid)


def load_actions(d, c, b):
    actions = b.actions
    jobs = b.segments
    replies = b.replies

    def action(level, title, detail, target, count=None):
        if count != 0:
            actions.append(Action(level, title, detail, target, count))

    action(
        "急",
        "查看面试与进度",
        "先确认时间，提醒申请人查看原信",
        "信/面试",
        len(replies["面试"]),
    )

    def count_steps(*stages):
        return sum(x["bucket"] in stages for x in b.schedule.values())

    action(
        "急",
        "核对收件助理",
        "旧通知已暂停，核实后可逐条重新提醒",
        "信/对象已变更",
        len(replies["对象已变更"]),
    )

    action(
        "急",
        "核对跟进提醒",
        "提醒对象变更或结果未明，请先核实",
        "跟进/需核实",
        count_steps("对象已变更", followup.UNSURE),
    )
    action(
        "急",
        "处理逾期安排",
        "核对面试、材料和联系时间",
        "跟进/已逾期",
        count_steps("已逾期"),
    )
    action(
        "急",
        "今天的跟进",
        "请按原信确认时间和后续安排",
        "跟进/今天",
        count_steps("今天"),
    )
    action(
        "待办",
        "补齐跟进时间",
        "等待申请人或招聘方确认",
        "跟进/时间待定",
        count_steps("时间待定"),
    )
    action(
        "待办",
        "七天内的跟进",
        "提前确认面试和材料准备",
        "跟进/七天内",
        count_steps("七天内"),
    )
    action(
        "急",
        "核实投递结果",
        "先看已发送文件夹，避免重投",
        "岗/待核实",
        len(jobs["待核实"]),
    )
    action(
        "急", "处理疑似退信", "核对原邮箱和退信原因", "信/退信", len(replies["退信"])
    )
    action(
        "急",
        "确认助理是否收到通知",
        "通知提交时连接异常，请核实后再试",
        "信/通知待核实",
        len(replies["通知待核实"]),
    )
    if b.day > c["有效至"]:
        action("急", "更新到岗安排", "当前个人安排已过期，投递已停止", "页/2")
    if b.warnings:
        action("急", "检查邮箱连接", b.warnings[0], "页/6")
    elif d.scan_incomplete() and d.secret.is_file():
        action("急", "完成邮箱同步", "上次查信中断，已暂缓新申请", "页/6")
    elif not d.secret.is_file():
        action("设置", "绑定 163 邮箱", "保存客户端授权码并测试登录", "页/2")
    elif not d.value("hist") and not d.value("history_ack"):
        action("设置", "核对历史投递", "先同步已发送，避免投向相同岗位", "页/6")
    if not c["接收通知"]:
        action("设置", "填写助理邮箱", "目前回信只在本机提示", "页/2")
    action(
        "急",
        "处理即将截止的申请",
        "先核对未来 3 天内到期的岗位",
        "岗/临期勘误",
        len(jobs["临期勘误"]),
    )
    action(
        "待办",
        "核对优先岗位",
        "先看行研、投研及其他优先方向",
        "岗/优先勘误",
        len(jobs["优先勘误"]),
    )
    others = set(replies["待办"]).difference(
        replies["面试"], replies["退信"], replies["通知待核实"]
    )
    if others:
        replies["其他"] = [i for i in replies["待办"] if i in others]
        action("待办", "处理其他回信", "含自动回复和未确认线索", "信/其他", len(others))
    if b.issues:
        action("急", "补查采集异常", "打开来源核对，需要时粘贴原文", "页/5", b.issues)
    if b.contacts:
        action(
            "待办",
            "对比同邮箱岗位",
            "按主收件人分组，可收起其余未核对草稿",
            "同邮箱",
            len(b.contacts),
        )
    if jobs["待发"]:
        action(
            "待办",
            "预演发信顺序",
            b.next_window + "，发送前会再次查重",
            "预演",
            len(jobs["待发"]),
        )
    for label, activity, reason in [
        ("核对邮箱", "核对收件人", "确认主收件人、域名和抄送"),
        ("确认时效", "确认岗位仍在招", "官网提供了邮箱，未注明截止日期"),
        ("核对格式", "补齐标题或正文", "请按公告核对命名和个人信息"),
        ("需要网申", "查看网申入口", "按原文去网站申请，完成后标记已手投"),
        ("核对机构", "核实招聘主体", "确认是符合偏好的金融机构"),
        ("补全原文", "补充职位原文", "缺少明确邮箱或招聘信息"),
    ]:
        action("待办", activity, reason, "岗/分类/" + label, len(jobs["分类/" + label]))
    if "unlinked/weixin" in b.channels:
        action(
            "设置", "接入微信和群聊", "在微信收件台选择需要检查的群聊和公众号", "页/3"
        )
    if d.pause.exists():
        action("设置", "投递处于暂停状态", "核实原因后再解除暂停", "页/6")
    elif not c["自动投递"]:
        action("设置", "当前只生成草稿", "核对资料、时段与限额后再开启投递", "页/2")
    if not b.jobs:
        action("待办", "开始采集岗位", "可以从已设网站收集或粘贴一条 JD", "采集")
    if not actions:
        action("就绪", "暂无紧急待办", "查看各来源的最新进展", "渠道")
    levels = {"急": 0, "设置": 1, "待办": 2, "就绪": 3}
    actions.sort(
        key=lambda a: (
            0
            if a.level == "急"
            else 1
            if a.title in ("绑定 163 邮箱", "核对历史投递")
            else 2
            if a.level == "待办"
            else 3,
            levels[a.level],
        )
    )


def snapshot(d, c, t, days=1):
    if days not in PERIOD:
        raise ValueError("请选择今日、近 7 天或近 30 天")
    t = t.astimezone(CN)
    b = Board(t, days)
    b.trend = {
        (t.date() - timedelta(days=k)).isoformat(): Counter()
        for k in reversed(range(30))
    }
    own = not d.db.in_transaction
    if own:
        d.q("begin")
    try:
        b.last_check = time_string(d.value("scan"))
        b.last_scan = time_string(d.value("net"))
        b.next_window = status.next_window(c, t)
        b.warnings = mail_guard.notices(d, t)
        b.incomplete = d.scan_incomplete()
        b.quota = c["单日上限"]
        b.left = max(b.quota - planner.occupied(d, t.date()), 0)
        b.state = (
            "个人安排过期"
            if b.day > c["有效至"]
            else "投递已暂停"
            if d.pause.exists()
            else "仅生成草稿"
            if not c["自动投递"]
            else "邮箱未就绪"
            if not d.secret.is_file()
            or b.warnings
            or b.incomplete
            or not (d.value("hist") or d.value("history_ack"))
            else "自动投递已开"
        )
        b.issues = d.q("select count(*) from issues where handled=0").fetchone()[0]
        hosts = load_channels(d, c, b)
        load_jobs(d, b, hosts)
        for rec in application_links.credits(d, b.since):
            channel = b.channels.get(rec["channel"])
            if channel and rec["job_id"] in b.jobs and b.in_scope(rec["at"]):
                channel.references.append(rec["job_id"])
        load_replies(d, b)
        b.schedule = {row["id"]: row for row in followup.listing(d, t, c)}
        load_actions(d, c, b)
        return b
    finally:
        if own:
            d.q("rollback")
