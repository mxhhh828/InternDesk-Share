import contextlib
import hashlib
import json
import msvcrt
import re
import sqlite3
import sys
from datetime import date, timedelta
from email.utils import getaddresses, parseaddr
from pathlib import Path

import application_links
import article_flow
import catalog
import chat_export
import closing_time
import contact_choices
import daily
import followup
import intake
import letter_arrival
import mail_guard
import materials
import outcomes
import post
import public_posts
import reply_links
import seasons
import source_watch
import sources
import studio_terms
import studio_wechat
import trusted_routes
import web_limits
import wechat_articles
import work_flow
from letters import (
    INCOMPLETE_NOTICE,
    analyze,
    carbon_copy,
    clean,
    department_conflict,
    finance_rank,
    key,
    split_jobs,
)
from sources import now

ASSETS = Path(__file__).resolve().parent
BASE = (
    Path(sys.executable).parent
    if getattr(sys, "frozen", False)
    else ASSETS.parent / "交付"
)


def config(root):
    c = json.loads((root / "设置.json").read_text(encoding="utf-8-sig"))
    studio_terms.target(c)
    c.setdefault("独立群窗口", False)
    c.setdefault("独立群窗口名单", [])
    c.setdefault("读取系统通知", True)
    c.setdefault("补充放行规则", [])
    c.setdefault("助理日报时刻", "")
    if c.get("信件篇幅", "标准") not in ("标准", "精简"):
        raise ValueError("信件篇幅请选择标准或精简")
    if (
        not isinstance(c["助理日报时刻"], str)
        or c["助理日报时刻"]
        and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", c["助理日报时刻"])
    ):
        raise ValueError("助理日报时刻需留空或使用 17:30 格式")
    for k in (
        "姓名",
        "邮箱",
        "学校",
        "年级",
        "专业",
        "电话",
        "毕业",
        "到岗",
        "时长",
        "有效至",
    ):
        if (
            not isinstance(c.get(k), str)
            or not c[k].strip()
            or re.search(r"[\x00-\x1f]", c[k])
        ):
            raise ValueError("请检查个人信息中的 " + k)
    for k in ("每周", "城市", "接收通知", "群聊导出目录"):
        if not isinstance(c[k], str) or re.search(r"[\x00-\x1f]", c[k]):
            raise ValueError("请检查设置中的 " + k)
    for k in (
        "来源",
        "发送时刻",
        "休息日",
        "补班日",
        "微信通知名单",
        "允许自动投递域名",
        "已确认收件地址",
    ):
        if not isinstance(c.get(k, []), list):
            raise ValueError(k + " 应填写列表")
    for src in c["来源"]:
        if (
            not isinstance(src, dict)
            or src.get("mode") not in ("文章", "订阅", "列表", "官网", "跟踪")
            or not isinstance(src.get("url"), str)
            or not src["url"].startswith("https://")
        ):
            raise ValueError("请检查来源类型和 HTTPS 地址")
        if type(src.get("trusted", False)) != bool:
            raise ValueError("来源 trusted 只能为 true 或 false")
        if type(src.get("enabled", True)) != bool:
            raise ValueError("来源 enabled 只能为 true 或 false")
        catalog.title(src.get("alias", ""))
        if src["mode"] == "官网" and src["url"] not in sources.company_sites.NAMES:
            raise ValueError("官网模式只支持已适配的招聘页，其他来源请选择列表或文章")
        if src["mode"] == "跟踪":
            sources.picks.validate(src)
        if sources.parse.urlsplit(src["url"]).hostname == sources.market_jobs.HOST:
            sources.market_jobs.validate(src)
        if "match" in src:
            re.compile(src["match"])
    for day in c["休息日"] + c["补班日"]:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("日期请使用 2027-01-01 格式")
    for k in ("优先", "金融机构", "排除"):
        re.compile(c[k])
    for k in c.get("同邮箱排序", []):
        re.compile(k)
    for preset in c.get("写信偏好", []):
        re.compile(preset["匹配"])
    if not all(post.valid(addr) for addr in c.get("已确认收件地址", [])):
        raise ValueError("已确认收件地址含无效邮箱")
    if not re.fullmatch(r"[\w.+-]+@163\.com", c["邮箱"], re.ASCII):
        raise ValueError("仅支持 163 发信邮箱")
    if c["接收通知"] and (
        not post.valid(c["接收通知"]) or c["接收通知"].lower() == c["邮箱"].lower()
    ):
        raise ValueError("请检查助理邮箱")
    if not c["发送时刻"] or not all(
        re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", s) for s in c["发送时刻"]
    ):
        raise ValueError("时刻格式应为 09:00")
    if date.fromisoformat(c["有效至"]).isoformat() != c["有效至"]:
        raise ValueError("有效至请使用 2027-01-31 格式")
    for k in ["窗口分钟", "单日上限", "查信分钟", "抓取分钟", "来源有效天数"]:
        if type(c[k]) != int or c[k] < 1:
            raise ValueError(k + " 需要正整数")
    for k in [
        "自动投递",
        "信任补充目录",
        "仅自动投优先岗",
        "独立群窗口",
        "读取系统通知",
    ]:
        if type(c[k]) != bool:
            raise ValueError(k + " 只能设置 true 或 false")
    import windows_io

    windows_io.check_group_names(c["独立群窗口名单"])
    if c["独立群窗口"] and not c["独立群窗口名单"]:
        raise ValueError("先填写允许读取的独立群窗口全名")
    if any(
        not isinstance(n, str) or not n.strip() or len(n) > 200
        for n in c["微信通知名单"]
    ):
        raise ValueError("通知名单应逐行填写完整标题")
    trusted_routes.validate(c)
    return c


def in_window(c, t):
    day = t.date().isoformat()
    if (
        day > c["有效至"]
        or day in c["休息日"]
        or t.weekday() > 4
        and day not in c["补班日"]
    ):
        return False
    return any(
        0 <= t.hour * 60 + t.minute - int(s[:2]) * 60 - int(s[3:]) < c["窗口分钟"]
        for s in c["发送时刻"]
    )


def compact(s):
    return re.sub(r"[\W_]|日常|招聘|实习生?|急招|招募|应聘|申请", "", s).lower()


def replaceable_copy(old, raw):
    """只有因来源不确定而单独搁置的文本，才允许被含原文的可信补录替换。"""
    # 同一条截断消息会同时带有渠道提示和残缺标题提示。新原文仍须
    # 独立通过发件检查，保留其他任何一种勘误原因都会阻止自动替换。
    source_warning = (old["reason"] or "").removesuffix("；" + INCOMPLETE_NOTICE)
    if (
        old["state"] != "待勘误"
        or old["manual"]
        or source_warning
        not in (
            "通知可能截断，请核对原文",
            "仅获取可见消息，请核对岗位、日期和邮箱",
            "群聊导出，核对消息和邮箱",
            "邮箱补充，请核对招聘地址和原文",
            "公开文章，请核对时间、机构和邮箱",
            "补充目录未受信任",
        )
    ):
        return False
    original = re.sub(r"\s+", "", old["raw"]).rstrip("….")
    incoming = re.sub(r"\s+", "", raw)
    return bool(original and original in incoming)


def source_config(c, src):
    page = src.split("#", 1)[0]
    if page in sources.company_sites.NAMES:
        return {**c, "来源名称": sources.company_sites.NAMES[page] + "官网"}
    label = next(
        (
            label
            for prefix, label in [
                ("https://career.cuhk.edu.cn/", "香港中文大学（深圳）职业规划与发展处"),
                ("https://career.nankai.edu.cn/", "南开大学学生就业指导中心"),
                ("https://bs-cdc.ecust.edu.cn/", "华东理工大学商学院"),
                ("https://www.kysec.cn/", "开源证券官网"),
                ("https://www.apluscap.com/news/", "洪泰基金官网"),
                ("https://job.hust.edu.cn/", "华中科技大学就业信息网"),
                ("https://www.career.zju.edu.cn/", "浙江大学就业指导与服务中心"),
            ]
            if src.startswith(prefix)
        ),
        "",
    )
    return {**c, "来源名称": label}


def stamp():
    return now().isoformat(timespec="seconds")


def describe(e):
    import imaplib
    import smtplib
    from urllib.error import HTTPError

    if isinstance(e, (imaplib.IMAP4.error, smtplib.SMTPAuthenticationError)):
        return "邮箱认证或读取失败，请核对授权码和 IMAP/SMTP 服务"
    if isinstance(e, smtplib.SMTPResponseException):
        return "SMTP " + str(e.smtp_code)
    if isinstance(e, HTTPError):
        return f"HTTP {e.code}，" + (
            "原站限制访问，请核对可见原文"
            if e.code in (401, 403, 429)
            else "请核对网页或稍后重试"
        )
    if isinstance(e, (ValueError, RuntimeError, FileNotFoundError)):
        return str(e)[:120]
    return type(e).__name__ + "，请检查网络、设置及文件权限"


class Desk:
    def __init__(self, root=BASE):
        self.cancel = lambda: False
        self.web_progress = None
        self.root = Path(root)
        self.data = self.root / "运行记录"
        self.data.mkdir(exist_ok=True)
        self.drop = self.root / "补充JD"
        self.drop.mkdir(exist_ok=True)
        self.secret = self.data / "本机授权.bin"
        self.pause = self.root / "暂停投递.flag"
        self.db = sqlite3.connect(
            self.data / "台账.sqlite", timeout=8, isolation_level=None
        )
        self.db.row_factory = sqlite3.Row
        self.display_deadlines = {}
        self.q = self.db.execute
        self.q("pragma journal_mode=WAL")
        self.q("pragma synchronous=FULL")
        self.db.executescript(
            """
        create table if not exists jobs(id integer primary key,uid text unique,role text,addr text,score integer,due text,subject text,filename text,body text,state text,reason text,raw text,src text,created text,mid text default '',sent text default '',manual integer default 0,profile text);
        create table if not exists history(mid text primary key,addr text,subject text,role text);
        create table if not exists alerts(uid text primary key,created text,kind text,role text,summary text,state text);
        create table if not exists reply_meta(uid text primary key,job_id integer,mail_date text,match_type text);
        create table if not exists kv(k text primary key,v text);
        create table if not exists logs(t text,msg text);
        create table if not exists issues(target text primary key,t text,detail text,handled integer default 0);
        create table if not exists source_health(uid text primary key,started text,finished text,success text,posts integer,added integer,errors integer,total integer,streak integer);
        create table if not exists job_sources(job_id integer primary key,channel text not null,name text not null,kind text not null,batch text not null,arrived text not null,initial text not null);
        create index if not exists dated_sources on job_sources(channel,arrived);
        create table if not exists scan_batches(batch text primary key,channel text not null,started text not null,finished text default '',posts integer default 0,added integer default 0,errors integer default 0);
        create index if not exists dated_batches on scan_batches(channel,started);
        create table if not exists scan_details(batch text primary key,examined integer,cached integer,note text,problem text);
        create index if not exists recorded_in_batch on job_sources(batch,channel);
        create table if not exists articles(url text primary key,source text,added text,state text default '待采集',attempts integer default 0,retry real default 0);
        create index if not exists by_recipient on jobs(addr,state);
        create index if not exists sendqueue on jobs(state,score desc,created);
        create index if not exists board_order on jobs(score desc,case when due in ('','?') then '9999' else due end,id desc);
        create index if not exists desktop_order on jobs(case state when '待核实' then 0 when '待勘误' then 1 when '待发' then 2 when '已投' then 3 else 4 end,score desc,id desc);
        create index if not exists sent_day on jobs(state,sent);
        create index if not exists history_addr on history(addr);
        """
            + followup.SCHEMA
            + outcomes.SCHEMA
            + reply_links.SCHEMA
            + work_flow.SCHEMA
            + article_flow.SCHEMA
        )

    def close(self):
        self.display_deadlines.clear()
        self.db.close()

    def issue(self, target, detail=""):
        if not detail:
            self.q("delete from issues where target=?", (target,))
            return
        self.q(
            """insert into issues(target,t,detail) values (?,?,?)
                 on conflict(target) do update set t=excluded.t,detail=excluded.detail,
                 handled=case when issues.detail=excluded.detail then issues.handled else 0 end""",
            (target, stamp(), detail[:220]),
        )

    @contextlib.contextmanager
    def lock(self, filename="run.lock"):
        with open(self.data / filename, "a+b") as f:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise RuntimeError("另一轮操作正在进行，请稍后再试")
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def log(self, msg):
        self.q("insert into logs values(?,?)", (stamp(), clean(msg)[:360]))
        if self.q("select last_insert_rowid()").fetchone()[0] % 500 == 0:
            self.q("delete from logs where rowid < (select max(rowid)-10000 from logs)")

    def value(self, k, v=None):
        if v is not None:
            self.q("insert or replace into kv values(?,?)", (k, str(v)))
        row = self.q("select v from kv where k=?", (k,)).fetchone()
        return row[0] if row else ""

    def profile(self, c, pdf=None):
        if pdf is None:
            pdf = (self.root / "简历.pdf").read_bytes()
        return key(
            json.dumps(
                {
                    k: c.get(k)
                    for k in (
                        "姓名",
                        "学校",
                        "专业",
                        "电话",
                        "邮箱",
                        "年级",
                        "毕业",
                        "到岗",
                        "时长",
                        "每周",
                        "城市",
                        "优先",
                        "金融机构",
                        "排除",
                        "允许自动投递域名",
                        "同邮箱排序",
                        "信任补充目录",
                        "称呼",
                        "结尾",
                        "写信偏好",
                        *(("信件篇幅",) if c.get("信件篇幅") == "精简" else ()),
                    )
                },
                ensure_ascii=False,
            )
            + hashlib.sha256(pdf).hexdigest()
        )

    def add(
        self, text, src="手动补充", reason="", c=None, *, origin=None, tracking=None
    ):
        # 同一批的全部岗位完成匹配后才对其他连接可见，防止发出低优先级的首项。
        self.q("begin immediate")
        try:
            total = self._add(text, src, reason, c, origin, tracking)
            self.q("commit")
            return total
        except BaseException:
            self.q("rollback")
            raise

    def _add(self, text, src="手动补充", reason="", c=None, origin=None, tracking=None):
        c = c or config(self.root)
        tracking = tracking or intake.identify(src, origin)
        n = 0
        pdf = (self.root / "简历.pdf").read_bytes()
        profile = self.profile(c, pdf)
        for raw in split_jobs(text):
            item_reason = reason
            if not src.startswith("https://") and reason != chat_export.OLD_NOTE:
                links = sources.article_links(raw)
                if (
                    not links
                    and src.endswith((".txt", ".url", ".md"))
                    and not reason.startswith("群聊")
                    and re.fullmatch(r"https://\S{1,1600}", raw)
                ):
                    links = [raw]
                for url in links:
                    self.q(
                        "insert or ignore into articles(url,source,added) values(?,?,?)",
                        (url, src, stamp()),
                    )
                if (links and wechat_articles.links_only(raw)) or (
                    links
                    and not re.search(sources.MAIL, raw)
                    and len(re.sub(r"https://\S+", "", raw)) < 140
                ):
                    continue
            if len(raw) > 40000:
                raw = raw[:40000]
                item_reason = "长文本被截断，请拆分"
            uid = key(re.sub(r"\s+", "", raw).lower())
            # 已由助理明确并入某份岗位的完整原文再次转发时，沿用原来的编号。
            if work_flow.supplement_id(self, uid):
                continue
            exact = self.q(
                "select id,addr,role,state,raw,reason,manual from jobs where uid=?",
                (uid,),
            ).fetchone()
            revive = bool(
                exact
                and exact["state"] == chat_export.HISTORICAL
                and not exact["manual"]
                and reason not in (chat_export.OLD_NOTE, chat_export.BAD_TIME)
            )
            if (
                exact
                and not revive
                and (
                    (
                        item_reason
                        and not (
                            origin
                            and c.get("补充放行规则")
                            and exact["reason"] != item_reason
                        )
                    )
                    or not replaceable_copy(exact, raw)
                )
            ):
                continue
            a = analyze(raw, source_config(c, src), now().date(), item_reason)
            if (
                (not exact or revive)
                and reason != chat_export.OLD_NOTE
                and application_links.remember(self, a, src, tracking, uid, stamp())
            ):
                continue
            if a["state"] == "待发":
                blocked = closing_time.hold_reason(
                    closing_time.parse(a["raw"], now().date()), now()
                )
                if blocked:
                    a.update(state="待勘误", reason=blocked)
            if reason == chat_export.OLD_NOTE and a["state"] != "排除":
                a["state"] = chat_export.HISTORICAL
            age = public_posts.age_note(raw, now().date(), c["来源有效天数"])
            if age and a["state"] in ("待勘误", "待发"):
                a.update(
                    state="待勘误", reason="；".join(filter(None, [age, a["reason"]]))
                )
            signature = (
                "" if age else trusted_routes.eligible(c, origin, a, now().date())
            )
            if signature:
                item_reason = ""
                a.update(state="待发", reason=trusted_routes.APPROVED)
            if (
                a["state"] == "待发"
                and not signature
                and a["addr"] not in c.get("已确认收件地址", [])
                and a["addr"].split("@")[-1].lower() not in c["允许自动投递域名"]
            ):
                a.update(state="待勘误", reason="新邮箱域名，请核对后放行")
            if c.get("仅自动投优先岗") and a["score"] < 100 and a["state"] == "待发":
                a.update(state="待勘误", reason="当前仅自动投优先岗")
            if a["state"] == "待发" and a["addr"] in (
                c["接收通知"].lower(),
                c["邮箱"].lower(),
            ):
                a.update(state="待勘误", reason="与通知或本人邮箱相同")
            if a["state"] == "待发":
                reason_time = studio_terms.auto_reason(
                    c, a["role"], a["raw"], now(), src=src
                )
                if reason_time:
                    a.update(state="待勘误", reason=reason_time)
            if a["state"] == "待发":
                try:
                    post.compose(
                        c,
                        a["addr"],
                        a["subject"],
                        a["body"],
                        pdf,
                        a["filename"],
                    )
                except ValueError as exc:
                    a.update(state="待勘误", reason=str(exc))
            if (
                exact
                and not revive
                and (
                    a["state"] != "待发"
                    or a["addr"] != exact["addr"]
                    or compact(a["role"]) != compact(exact["role"])
                )
            ):
                continue
            previous = (
                [
                    row
                    for row in self.q(
                        "select id,role,state,manual,reason,raw,created from jobs where addr=? and state not in ('排除','重复','历史群消息')",
                        (a["addr"],),
                    )
                    if compact(row["role"]) == compact(a["role"])
                    and not seasons.distinct(row, a["raw"], now().date())
                ]
                if a["addr"]
                else []
            )
            if (
                previous
                and a["state"] == "待发"
                and not item_reason
                and all(replaceable_copy(row, a["raw"]) for row in previous)
            ):
                for row in previous:
                    if not exact or row["id"] != exact["id"]:
                        self.q(
                            "update jobs set state='重复',reason='已补录完整原文，保留旧记录' where id=?",
                            (row["id"],),
                        )
                previous = []
            if previous:
                if exact:
                    continue
                a.update(state="重复", reason="相同岗位和邮箱已有记录")
            elif a["state"] == "待发":
                other = self.q(
                    "select id,score,manual,role,raw,created,src from jobs where state='待发' and addr=? order by score desc limit 1",
                    (a["addr"],),
                ).fetchone()
                if other:
                    why = "同一邮箱已有优先岗位，保留备选，不会自动重复投递"
                    left_out = bool(studio_terms.hold(self, c, other, now()))
                    if left_out:
                        why = "同一邮箱的另一份岗位符合当前到岗目标，保留原稿"
                    if not other["manual"] and (
                        left_out
                        or a["score"] > finance_rank(other["role"], other["score"])
                    ):
                        self.q(
                            "update jobs set state='备选',reason=? where id=? and state='待发'",
                            (why, other["id"]),
                        )
                    else:
                        a.update(state="备选", reason=why)
            a.update(uid=uid, created=stamp(), src=src, profile=profile)
            if signature and a["state"] == "待发":
                self.value("route/" + uid, signature)
            if exact:
                self.q(
                    "update jobs set " + ",".join(k + "=?" for k in a) + " where id=?",
                    (*a.values(), exact["id"]),
                )
                if revive:
                    intake.save(self, exact["id"], tracking, a["created"], a["state"])
                self.log(
                    (
                        "收到新的群消息或补录，重新检查 #"
                        if revive
                        else "已按可信原文更新 #"
                    )
                    + str(exact["id"])
                )
                continue
            inserted = self.q(
                "insert or ignore into jobs("
                + ",".join(a)
                + ") values("
                + ",".join("?" * len(a))
                + ")",
                tuple(a.values()),
            )
            if inserted.rowcount:
                intake.save(
                    self, inserted.lastrowid, tracking, a["created"], a["state"]
                )
                n += 1
        if n:
            self.log(f"新增 {n} 条 · {src.split('?')[0][:80]}")
        return n

    def chats(self, c):
        import asyncio

        import windows_io

        if c.get("读取系统通知", True) and c.get("微信通知名单"):
            try:
                activity = {n: [0, 0] for n in c["微信通知名单"]}
                for group, body in asyncio.run(windows_io.notices(c["微信通知名单"])):
                    if group not in activity:
                        continue
                    activity[group][0] += 1
                    activity[group][1] += self.add(
                        body, "微信通知 · " + group, "通知可能截断，请核对原文", c
                    )
                for name, counts in activity.items():
                    studio_wechat.update_reading(
                        self, intake.group(name, True), stamp(), *counts
                    )
                self.issue("微信通知")
                self.value("notice_ok", stamp())
            except Exception as e:
                if self.due("notice_error", 60):
                    self.log("微信通知不可用 " + describe(e))
                    self.value("notice_error", now().timestamp())
                self.issue("微信通知", describe(e))
        else:
            self.issue("微信通知")
        names = c.get("独立群窗口名单", []) if c.get("独立群窗口", False) else []
        allowed = {"独立群窗口 · " + group for group in names}
        for old in self.q(
            "select target from issues where target like '独立群窗口 · %'"
        ).fetchall():
            if old[0] not in allowed:
                self.issue(old[0])
        if not names:
            self.issue("独立群窗口")
            return
        try:
            pairs, outcomes = windows_io.visible_groups(names)
            activity = {n: [0, 0] for n in names}
            for group, body in pairs:
                if group not in activity or outcomes.get(group):
                    continue
                activity[group][0] += 1
                activity[group][1] += self.add(
                    body,
                    "微信独立窗口 · " + group,
                    "仅获取可见消息，请核对岗位、日期和邮箱",
                    c,
                    origin=("群窗口", group),
                )
            for group, problem in outcomes.items():
                self.issue("独立群窗口 · " + group, problem)
                if not problem:
                    self.value("window-ok/" + key(group), stamp())
                    studio_wechat.update_reading(
                        self, intake.group(group), stamp(), *activity[group]
                    )
            self.issue("独立群窗口")
        except Exception as e:
            self.issue("独立群窗口", describe(e))
            if self.due("groups_error", 60):
                self.log("读取独立群窗口失败 " + describe(e))
                self.value("groups_error", now().timestamp())

    def collect(self, c, force=False, network=True):
        with self.lock("chats.lock"):
            self.chats(c)
        with self.lock("files.lock"):
            self.files(c, force)
        if network:
            self.online(c, force)

    def files(self, c, force=False, *, group_only=False):
        dirs = (
            []
            if group_only
            else [(self.drop, "" if c["信任补充目录"] else "补充目录未受信任", False)]
        )
        if c["群聊导出目录"]:
            group_dir = Path(c["群聊导出目录"])
            with contextlib.suppress(OSError):
                if group_dir.samefile(self.drop):
                    dirs.clear()
            dirs.append((group_dir, trusted_routes.ARCHIVE, True))
        for folder, why, is_group in dirs:
            try:
                entries = list(folder.iterdir())
            except OSError:
                self.issue(str(folder), "目录不可用，请检查路径、权限或网络连接")
                continue
            self.issue(str(folder))
            self.value("groups_dir_ok" if is_group else "drop_ok", stamp())
            for p in entries:
                if self.cancel():
                    return
                if (
                    p.suffix.lower()
                    not in (
                        ".txt",
                        ".md",
                        ".html",
                        ".htm",
                        ".eml",
                        ".url",
                        ".png",
                        ".jpg",
                        ".jpeg",
                        ".bmp",
                        ".jsonl",
                        ".json",
                        ".tsv",
                        ".csv",
                        ".xlsx",
                        ".docx",
                        ".pdf",
                    )
                    or not p.is_file()
                ):
                    continue
                uid = ""
                try:
                    st = p.stat()
                    uid = key(str(p) + str(st.st_size) + str(st.st_mtime_ns))
                    if self.value(uid):
                        continue
                    if not force and not self.due("retry" + uid, 120):
                        continue
                    if not force and now().timestamp() - st.st_mtime < 3:
                        continue
                    if st.st_size == 0:
                        raise ValueError("空文件，等待写入或重新导出")
                    kind = p.suffix.lower()
                    export = (
                        kind in (".json", ".jsonl", ".csv", ".tsv")
                        or is_group
                        and kind in (".txt", ".md")
                    )
                    if export:
                        if st.st_size > sources.MAX:
                            raise ValueError("群消息文件大于 5 MB，请按日期分段导出")
                        with p.open("rb") as stream:
                            raw = sources.decode(stream.read(sources.MAX + 1))
                        warnings = []
                        batches = list(
                            chat_export.batches(
                                raw, kind, now().date(), c["来源有效天数"], warnings
                            )
                        )
                        r = "群消息导入，请核对邮箱"
                    else:
                        raw, r = sources.read_file(p, ASSETS, defer=True)
                    after = p.stat()
                    if (after.st_mtime_ns, after.st_size) != (
                        st.st_mtime_ns,
                        st.st_size,
                    ):
                        self.issue(str(p), "文件仍在写入，下一轮再读取")
                        continue
                    if export:
                        for date_hint, warning, text in batches:
                            title = p.name + (
                                " · 消息日期 " + date_hint
                                if date_hint and date_hint != "?"
                                else ""
                            )
                            origin = (
                                ("导出", c["群聊导出目录"])
                                if is_group and not warning and not warnings
                                else None
                            )
                            self.add(
                                text,
                                title,
                                warning or why or r,
                                c,
                                origin=origin,
                                tracking=intake.GROUP if is_group else intake.DROP,
                            )
                        self.value(uid, "ok" if batches else "no_job")
                        self.issue(str(p), "。".join(warnings))
                        continue
                    if not raw.strip():
                        raise ValueError("未提取到正文")
                    self.add(
                        raw,
                        p.name,
                        why or r,
                        c,
                        tracking=intake.GROUP if is_group else intake.DROP,
                    )
                    self.value(uid, "ok")
                    self.issue(str(p))
                except Exception as e:
                    self.log("读取失败 " + p.name + " " + describe(e))
                    target = str(p)
                    if p.suffix.lower() in (".txt", ".url"):
                        with contextlib.suppress(Exception):
                            with p.open("rb") as handle:
                                candidate = sources.decode(handle.read(4096)).strip()
                            if re.fullmatch(
                                r"https://mp\.weixin\.qq\.com/\S+", candidate
                            ):
                                target = candidate
                    self.issue(target, describe(e))
                    if uid:
                        self.value("retry" + uid, now().timestamp())

    def has_articles(self):
        return bool(
            self.q(
                """select 1 from articles a left join issues i on i.target=a.url
           where a.state='待采集' and retry<=? and coalesce(i.handled,0)=0 limit 1""",
                (now().timestamp(),),
            ).fetchone()
        )

    def article_batch(self, c, force=False, *, wechat_only=False):
        jobs = self.q(
            """select a.* from articles a left join issues i on a.url=i.target
        where a.state<>'完成' and coalesce(i.handled,0)=0
        and (? or (a.state='待采集' and a.retry<=?))
        and (?=0 or a.url like 'https://mp.weixin.qq.com/%')
        order by attempts,added limit 8""",
            (force, now().timestamp(), wechat_only),
        ).fetchall()
        for j in jobs:
            if self.cancel():
                return
            url = j["url"]
            paused = web_limits.until(url)
            if paused:
                self.q(
                    "update articles set retry=max(retry,?) where url=?", (paused, url)
                )
                self.issue(url, str(web_limits.Paused(paused)))
                continue
            try:
                meta = {}
                raw = (
                    sources.read_article(url, metadata=meta)
                    if intake.host(url) == "mp.weixin.qq.com"
                    else sources.read_article(url)
                )
                partial = (
                    "部分公众号海报未读取，请核对已收录岗位并粘贴缺少的截图"
                    if meta.get("failed_posters") or meta.get("extra_posters")
                    else ""
                )
                if article_flow.store(self, c, j, raw, partial=partial):
                    self.log("已读取补充链接 · " + j["source"][:46])
            except Exception as e:
                reason = describe(e)
                paused = web_limits.until(url)
                state = (
                    "待补录"
                    if (not paused and isinstance(e, ValueError)) or j["attempts"] >= 2
                    else "待采集"
                )
                self.q("begin immediate")
                try:
                    changed = self.q(
                        "update articles set attempts=attempts+1,state=?,retry=? where url=? and state=? and attempts=?",
                        (
                            state,
                            max(paused, now().timestamp() + 3600),
                            url,
                            j["state"],
                            j["attempts"],
                        ),
                    )
                    if changed.rowcount:
                        self.issue(
                            url,
                            reason
                            + (
                                (
                                    "，暂停至 " + web_limits.label(paused)
                                    if paused
                                    else "，一小时后重试"
                                )
                                if state == "待采集"
                                else "，请粘贴原文"
                            ),
                        )
                        self.log("补充链接 " + state + " · " + reason)
                    self.q("commit")
                except BaseException:
                    self.q("rollback")
                    raise

    def online(self, c, force=False, *, only="", wechat_only=False):
        if only:
            selected = catalog.entry(c, only)
            if not selected.get("enabled", True):
                raise ValueError("该来源已停用，启用后再检查")
            force = True
        if not force and not self.has_articles() and not self.due("net", c["抓取分钟"]):
            return
        with self.lock("web.lock"), web_limits.session(self):
            if wechat_only:
                self.article_batch(c, wechat_only=True)
            elif not only:
                self.article_batch(c, force)
            if not force and not self.due("net", c["抓取分钟"]):
                return
            planned = {}
            for src in [selected] if only else c["来源"]:
                if src.get("enabled", True) and (
                    not wechat_only or studio_wechat.is_source(src)
                ):
                    planned.setdefault(catalog.channel(src), src)
            for done, src in enumerate(planned.values()):
                if self.cancel():
                    self.log("收到退出请求，保留已完成的渠道记录")
                    return
                paused = web_limits.until(src["url"])
                if (
                    paused
                    and self.q(
                        "select 1 from source_health where uid=? and errors>0",
                        (source_watch.identity(src),),
                    ).fetchone()
                ):
                    self.log(
                        source_watch.label(src, done + 1)[:46]
                        + " · "
                        + str(web_limits.Paused(paused))
                    )
                    continue
                monitor = source_watch.Round(self, src, stamp)
                if self.web_progress:
                    self.web_progress(
                        dict(
                            checked=done,
                            count=len(planned),
                            current=monitor.ref.name,
                            single=bool(only),
                        )
                    )
                try:
                    self.log("正在检查 " + monitor.ref.name[:65])
                    web_limits.check(src["url"])
                    sources.online(
                        src,
                        min(90, max(1, int(src.get("days", c["来源有效天数"])))),
                        monitor.seen,
                        lambda s, u, r, current=monitor: current.receive(s, u, r, c),
                        monitor.report,
                        monitor.issue,
                    )
                    paused = web_limits.until(src["url"])
                    if paused:
                        note = str(web_limits.Paused(paused))
                        if not monitor.errors:
                            monitor.issue(monitor.target, note)
                        monitor.problem = note
                        self.log(monitor.ref.name[:40] + " · " + note)
                    monitor.finish(False)
                    if not paused and key(src["url"]) not in monitor.errors:
                        self.issue(monitor.target)
                except Exception as e:
                    paused = web_limits.until(src["url"])
                    detail = source_watch.clean_diagnostic(
                        str(web_limits.Paused(paused)) if paused else describe(e)
                    )
                    monitor.finish(True, detail)
                    self.issue(monitor.target, detail)
                    self.log("采集异常 " + monitor.ref.name[:65] + " " + detail)
            if self.web_progress:
                self.web_progress(None)
            if only or wechat_only:
                return
            self.value("net", now().timestamp())
            if self.has_articles():
                self.article_batch(c)

    def due(self, k, minutes):
        elapsed = now().timestamp() - float(self.value(k) or 0)
        return elapsed >= 60 * minutes or elapsed < -60

    def scan_incomplete(self):
        return self.value("mail_incomplete") == "1" or float(
            self.value("attempt") or 0
        ) > float(self.value("scan") or 0)

    def mail_ready(self, c, t=None):
        last = float(self.value("scan") or 0)
        age = (t or now()).timestamp() - last
        return bool(
            last and not self.scan_incomplete() and 0 <= age < 60 * (c["查信分钟"] + 5)
        )

    def edit(
        self,
        id,
        addr,
        sub,
        file,
        body,
        state="待发",
        *,
        expected=None,
        cache_key=None,
        material_key="",
    ):
        c = config(self.root)
        if state == "待发":
            if c["接收通知"] and c["接收通知"].lower() in post.recipients(addr):
                raise ValueError("该地址已设为助理邮箱")
            record = work_flow.lookup(self, id)
            raw = record["raw"]
            blocked = studio_terms.hold(self, c, record, now()) or letter_arrival.hold(
                self,
                c,
                record,
                now().date(),
                dict(subject=sub, filename=file, body=body),
            )
            if blocked:
                raise ValueError(blocked)
            blocked = application_links.hold(self, record, addr, manual=True)
            if blocked:
                raise ValueError(blocked)
            cv, extra = materials.assemble(
                self, record, (self.root / "简历.pdf").read_bytes(), file
            )
            if "," in addr or carbon_copy(raw):
                parsed = analyze(raw, c, now().date())
                if set(post.recipients(addr)) != set(post.recipients(parsed["addr"])):
                    raise ValueError("请按原文核对明确要求的两个地址，包括必要的抄送")
            addr = ",".join(post.recipients(addr))
            post.compose(
                c,
                addr,
                sub,
                body,
                cv,
                file,
                paired=True,
                cc=carbon_copy(raw),
                extras=extra,
            )
            if "待填" in sub + file + body:
                raise ValueError("还有待填字段")
        self.q("begin immediate")
        try:
            if (
                expected is not None
                and self.q("select * from jobs where id=?", (id,)).fetchone()
                != expected
            ):
                raise ValueError(
                    "其他窗口已经改动该岗位，请关闭并重新打开核对，避免覆盖新内容"
                )
            if state == "待发":
                cur = self.q(
                    "select due,raw,created from jobs where id=?", (id,)
                ).fetchone()
                if cur:
                    blocked = closing_time.hold_reason(
                        closing_time.for_job(cur), now(), True
                    )
                    if blocked:
                        raise ValueError(blocked)
                if contact_choices.lookup(self, addr, id)["未决"]:
                    raise ValueError(
                        "同一收件地址还有结果未明的邮件，请先核对已发送并处理待核实记录"
                    )
                contact = contact_choices.primary(addr)
                self.q(
                    "update jobs set state='备选',reason='同一邮箱已人工改选其他岗位' where state='待发' and (lower(addr)=? or lower(substr(addr,1,instr(addr,',')-1))=?) and id<>?",
                    (contact, contact, id),
                )
            if (
                self.q(
                    "update jobs set addr=?,subject=?,filename=?,body=?,state=?,reason='人工处理',manual=1,profile=? where id=? and state not in ('已投','发送中')",
                    (addr.lower(), sub, file, body, state, self.profile(c), id),
                ).rowcount
                != 1
            ):
                raise ValueError("状态已变化，请刷新")
            if (
                state == "待发"
                and materials.record(self, work_flow.lookup(self, id)) != material_key
            ):
                raise ValueError(
                    "此岗位有补充材料，或附件已变化。请到工作台核对附件清单。"
                )
            if state == "待发":
                warning = materials.separate_warning(self, work_flow.lookup(self,id))
                if warning:
                    raise ValueError(warning)
            self.value(materials.key(id), material_key if state == "待发" else "")
            if state == "已手投":
                self.q(
                    "insert or ignore into hand_dates(job_id,day) values(?,?)",
                    (id, now().date().isoformat()),
                )
            else:
                self.q("delete from hand_dates where job_id=?", (id,))
            if cache_key is not None:
                work_flow.forget(self, id, cache_key)
            self.q("update job_flags set later='' where job_id=?", (id,))
            work_flow.event(self, id, state, now())
            self.q("commit")
        except BaseException:
            self.q("rollback")
            raise
        self.log(f"人工更新 #{id} → {state}")

    def prior_mail(self, msg, c, manual=False):
        sub = clean(str(msg.get("Subject", "")))
        if (
            not sub
            or "【投递助手】" in sub
            or sub.upper().startswith(("[JD]", "【JD】"))
        ):
            return 0
        if not manual and not re.search(
            "实习|应聘|求职|申请|简历|行研|投研|" + re.escape(c["姓名"]), sub
        ):
            return 0
        recipients = list(
            dict.fromkeys(
                a.lower()
                for _, a in getaddresses(msg.get_all("To", []) + msg.get_all("Cc", []))
                if post.valid(a)
                and a.lower() not in (c["邮箱"].lower(), c["接收通知"].lower())
            )
        )
        if not recipients:
            return 0
        address = ",".join(recipients)
        mid = str(msg.get("Message-ID") or key(sub + address))
        role = sub
        for value in (c["电话"], c["邮箱"], c["姓名"]):
            if value:
                role = role.replace(value, "")
        role = re.sub(r"[A-Za-z0-9_.+-]+@\S+|1[3-9]\d{9}", "", role).strip(" -+_|【】")
        if not re.search("实习|应聘|求职|申请|简历|行研|投研|研究|金融", role):
            role = "历史投递，请核对原信"
        return self.q(
            "insert or ignore into history values(?,?,?,?)",
            (mid, address, sub, role[:56]),
        ).rowcount

    def history_before_send(self, c):
        """每次投递窗口首次发信前同步历史，持续有任务时每五分钟再同步。"""
        t = now()
        if not in_window(c, t):
            return False
        minute = t.hour * 60 + t.minute
        start = max(
            int(s[:2]) * 60 + int(s[3:])
            for s in c["发送时刻"]
            if int(s[:2]) * 60 + int(s[3:]) <= minute
        )
        opened = t.replace(hour=start // 60, minute=start % 60, second=0, microsecond=0)
        checked = float(self.value("hist_checked") or 0)
        return (
            bool(self.value("hist_retry"))
            or checked < opened.timestamp()
            or self.due("hist_checked", 5)
        )

    def sync_sent(self, c, client, refresh=False):
        folder = post.sent_folder(client)
        if folder and (refresh or self.due("hist", 360) or self.value("hist_retry")):
            count = 0
            for msg in post.headers(client, folder, 120, 0, self.value):
                count += self.prior_mail(msg, c)
            self.log("已发送文件夹新增历史记录 " + str(count))
            self.value("hist", now().timestamp())
            self.value("hist_checked", now().timestamp())
            self.value("hist_retry", "")
        if not folder:
            self.value("hist", "")
            self.value("hist_checked", now().timestamp())
            self.value("hist_retry", "")
            if not self.value("history_ack"):
                self.log("未发现已发送目录，自动投递暂停。可手动导入历史记录后确认。")

    def scan(self, c, client, *, refresh_sent=False):
        self.sync_sent(c, client, refresh_sent)
        history = post.ReplyHistory(
            self.q(
                """select id as job_id,mid,addr,subject,role from jobs where state in ('已投','待核实','已手投')
                   union all select 0 as job_id,mid,addr,subject,role from history"""
            )
        )
        n = 0
        retry_jd = False

        def sync_point(k, v=None):
            if v is not None and retry_jd:
                return
            return self.value(k, v)

        for msg in post.headers(
            client,
            "INBOX",
            (
                30
                if not self.value("scan")
                else max(
                    3, int((now().timestamp() - float(self.value("scan"))) / 86400) + 2
                )
            ),
            0,
            sync_point,
        ):
            uid = key(str(msg.get("Message-ID") or msg))
            sender = parseaddr(str(msg.get("From", "")))[1].lower()
            title = clean(str(msg.get("Subject", "")))
            if (
                sender
                and sender in (c["邮箱"].lower(), c["接收通知"].lower())
                and title.upper().startswith(("[JD]", "【JD】"))
            ):
                if not self.value("jd" + uid):
                    try:
                        body, warnings = post.supplement(client, msg)
                        if not body:
                            raise ValueError(warnings or "未读到 JD 文字")
                        self.add(
                            (title[4:].strip() + "\n" + body).strip(),
                            "邮箱补充",
                            "邮箱补充，请核对招聘地址和原文",
                            c,
                        )
                        self.value("jd" + uid, "ok")
                        self.issue("补充邮件 " + uid[:10], warnings)
                    except Exception as e:
                        self.log("补充邮件读取失败 " + describe(e))
                        self.issue(
                            "补充邮件 " + uid[:10], describe(e) + "。可粘贴原文补录。"
                        )
                        if not isinstance(e, ValueError):
                            retry_jd = True
                continue
            if self.q("select 1 from alerts where uid=?", (uid,)).fetchone():
                continue
            result = post.classify(msg, history, c["邮箱"], detailed=True)
            if not result:
                continue
            kind, role, summary, matched, job_id, method = result
            mail_date = post.header_time(msg, now())
            self.q("begin immediate")
            try:
                added = self.q(
                    "insert or ignore into alerts values(?,?,?,?,?,?)",
                    (
                        uid,
                        stamp(),
                        kind,
                        role,
                        summary,
                        "待通知"
                        if (matched or kind == "待核对 · 面试或进度")
                        and followup.contact(c)
                        else "仅本机",
                    ),
                ).rowcount
                if added:
                    reply_links.bind(self, uid, c)
                    self.q(
                        "insert into reply_meta values (?,?,?,?)",
                        (uid, job_id, mail_date, method),
                    )
                self.q("commit")
            except BaseException:
                self.q("rollback")
                raise
            n += added
        self.value("scan", now().timestamp())
        self.log("收件箱检查完成，新增提醒 " + str(n))

    def notify(self, c, conn):
        if config(self.root) != c:
            return
        reply_links.stop_misdirected(self, c)
        if not c["接收通知"]:
            return
        pending = self.q("""select uid,kind,role,created,job_id,mail_date from alerts
                           left join reply_meta using(uid) where state='待通知'
                           order by case when kind like '%面试%' then 0 when kind like '%退信%' then 1
                           when kind='自动回复' then 3 else 2 end,
                           coalesce(nullif(mail_date,''),replace(substr(created,1,16),'T',' ')) desc,uid limit 25""").fetchall()
        if not pending:
            return
        lead = pending[0]
        count = len(pending)
        suffix = post.notice_role(lead["role"], c) or "请核对收件箱"
        title = (
            "【投递助手】"
            + lead["kind"]
            + (" · " + suffix if count == 1 else f"等 {count} 条回信提醒")
        )
        # 不传递原始邮件标题、邮件正文、附件、链接或联系方式。
        body = [
            "请提醒申请人登录邮箱查看原信，尤其注意面试时间、材料和截止要求。",
            "以下为北京时间。来信时间取自邮件头，具体安排请以原信为准。",
        ]
        for i, a in enumerate(pending, 1):
            role = post.notice_role(a["role"], c) or "尚未匹配岗位，请在本机核对"
            ref = f"申请 #{a['job_id']}  " if a["job_id"] else ""
            detection = a["created"][:16].replace("T", " ")
            reported = f"来信 {a['mail_date']}  ·  " if a["mail_date"] else ""
            body.append(f"{i}. {a['kind']}    {ref}{role}\n{reported}检测 {detection}")
        msg = post.compose(c, c["接收通知"], title, "\n\n".join(body))
        if config(self.root) != c:
            return
        self.q("begin immediate")
        try:
            for a in pending:
                if not self.q(
                    "update alerts set state='通知待核实' where uid=? and state='待通知'",
                    (a["uid"],),
                ).rowcount:
                    self.q("rollback")
                    return
            self.q("commit")
        except BaseException:
            self.q("rollback")
            raise
        if conn.send_message(msg):
            raise RuntimeError("助理邮箱被拒收，请核对地址及通知状态")
        self.q(
            "update alerts set state='已通知' where state='通知待核实' and uid in ("
            + ",".join("?" for _ in pending)
            + ")",
            tuple(a["uid"] for a in pending),
        )
        self.log(f"助理通知已交 SMTP，共 {count} 条")

    def may_send(self, c):
        if self.cancel():
            return False
        if not c["自动投递"] or not in_window(c, now()) or self.pause.exists():
            return False
        if self.scan_incomplete() or self.value("hist_retry"):
            return False
        if not self.value("hist") and not self.value("history_ack"):
            if self.due("hist_error", 60):
                self.log("历史去重未初始化，暂停投递")
                self.value("hist_error", now().timestamp())
            return False
        if not self.due("lastsend", 0.9):
            return False
        return (
            self.q(
                "select count(*) from jobs where sent like ? and state in ('已投','待核实','发送中')",
                (now().date().isoformat() + "%",),
            ).fetchone()[0]
            < c["单日上限"]
        )

    def ranked(self):
        """先按意向匹配程度，再按可识别的截止时间，其次按录入顺序。"""
        rows = self.q("select * from jobs where state='待发'").fetchall()
        return sorted(
            ((j, closing_time.for_job(j)) for j in rows),
            key=lambda item: (
                -finance_rank(item[0]["role"], item[0]["score"]),
                item[1].key(),
                item[0]["created"],
                item[0]["id"],
            ),
        )

    def pending_reason(self, c, j, current, t, cut, additional=(), *, preparing=False):
        timing = studio_terms.hold(self, c, j, t) or letter_arrival.hold(
            self, c, j, t.date()
        )
        if timing:
            return timing
        if j["profile"] != current:
            return "简历或设置已变动，请重新核对"
        blocked = application_links.hold(self, j, j["addr"], manual=bool(j["manual"]))
        if blocked:
            return blocked
        if not preparing:
            missing = materials.verify(self, j)
            if missing:
                return missing
        if c.get("仅自动投优先岗") and j["score"] < 100 and not j["manual"]:
            return "当前仅自动投优先岗"
        if not j["manual"]:
            linked = self.q(
                "select channel from job_sources where job_id=? and channel like 'web/%'",
                (j["id"],),
            ).fetchone()
            if linked and not any(
                s.get("enabled", True) and catalog.channel(s) == linked[0]
                for s in c["来源"]
            ):
                return "采集来源已停用或移除，请重新核对"
        signature = self.value("route/" + j["uid"])
        if not j["manual"] and (signature or j["reason"] == trusted_routes.APPROVED):
            if not signature or not trusted_routes.current(c, signature, j):
                return "补充放行规则或来源已移除，请重新核对"
        if (
            not j["manual"]
            and not signature
            and j["addr"] not in c.get("已确认收件地址", [])
            and j["addr"].split("@")[-1] not in c["允许自动投递域名"]
        ):
            return "地址不在当前名单"
        recipients = post.recipients(j["addr"])
        if c["接收通知"].lower() in recipients:
            return "与助理地址相同"
        blocked = closing_time.hold_reason(cut, t, j["manual"])
        if blocked:
            return blocked
        if not j["manual"]:
            issue = department_conflict(j["role"], j["subject"], j["filename"])
            if issue:
                return issue
            age = public_posts.age_note(j["raw"], t.date(), c["来源有效天数"])
            if age:
                return age
        if (
            j["created"][:10]
            < (t.date() - timedelta(days=c["来源有效天数"])).isoformat()
            and not j["manual"]
        ):
            return "排队过久"
        prior = list(additional)
        if j["manual"] and contact_choices.lookup(self, j["addr"], j["id"])["未决"]:
            return "该地址还有发送结果未明的记录，请先核对"
        for address in recipients:
            prior.extend(
                self.q(
                    "select role,subject from jobs where (addr=? or (instr(addr,',')>0 and instr(','||addr||',',','||?||',')>0)) and state in ('已投','待核实','已手投') and id<>? union all select role,subject from history where addr=? or (instr(addr,',')>0 and instr(','||addr||',',','||?||',')>0)",
                    (address, address, j["id"], address, address),
                ).fetchall()
            )
        if any(
            j["subject"] == r["subject"] or compact(j["role"]) == compact(r["role"])
            for r in prior
        ):
            return "已有相同投递，请勿重复"
        if prior and not j["manual"]:
            return "曾向同一邮箱投递过，请核对岗位"
        return ""

    def send(self, c, conn):
        if not self.may_send(c):
            return
        pdf = (self.root / "简历.pdf").read_bytes()
        current = self.profile(c, pdf)
        for j, cut in self.ranked():

            def hold(reason, job_id=j["id"]):
                self.q(
                    "update jobs set state='待勘误',reason=? where id=? and state='待发'",
                    (reason, job_id),
                )

            # A target is reversible. A held job stays put until the target changes or is confirmed.
            if studio_terms.hold(self, c, j, now()):
                continue
            blocked = self.pending_reason(c, j, current, now(), cut)
            if blocked:
                hold(blocked)
                continue
            try:
                cv, extras = materials.assemble(self, j, pdf, j["filename"])
                msg = post.compose(
                    c,
                    j["addr"],
                    j["subject"],
                    j["body"],
                    cv,
                    j["filename"],
                    paired=bool(j["manual"]),
                    cc=carbon_copy(j["raw"]),
                    extras=extras,
                )
            except ValueError as e:
                hold(str(e))
                continue
            if (
                self.cancel()
                or self.pause.exists()
                or config(self.root) != c
                or not in_window(c, now())
                or studio_terms.hold(self, c, j, now())
                or current != self.profile(c)
                or closing_time.hold_reason(cut, now(), j["manual"])
            ):
                return
            if not self.q(
                """update jobs set state='发送中',mid=?,sent=? where id=? and state='待发'
                and addr=? and profile=? and filename=? and subject=? and body=?""",
                (
                    str(msg["Message-ID"]),
                    stamp(),
                    j["id"],
                    j["addr"],
                    j["profile"],
                    j["filename"],
                    j["subject"],
                    j["body"],
                ),
            ).rowcount:
                return
            self.value("lastsend", now().timestamp())
            try:
                refused = conn.send_message(msg)
                if refused:
                    raise RuntimeError("部分地址被拒收，其他地址可能已收到，请核实")
            except Exception as e:
                self.q(
                    "update jobs set state='待核实',reason=? where id=?",
                    ("请核对已发送，禁止盲重发 " + describe(e), j["id"]),
                )
                self.log("SMTP 异常，停止本轮并暂停后续投递")
                self.pause.touch()
                raise
            self.q(
                "update jobs set state='已投',reason='SMTP 已接受' where id=?",
                (j["id"],),
            )
            self.log("已投 #" + str(j["id"]) + " " + j["role"])
            return

    def run(self, mode="tick"):
        if mode.startswith("watch_"):
            import wx_watch

            kind, sep, version = mode[6:].partition("/")
            if kind=="one":
                version,separator,value=version.partition("/")
                if not separator or not re.fullmatch(r"(?:0|[1-9]|1[0-9]|2[0-3])", value):
                    raise ValueError("请从来源状态选择需要补查的名称。")
                wx_watch.run(self,kind,version=version,index=int(value))
            else:
                wx_watch.run(self, kind, version=version if sep else None)
            return
        if mode == "tick":
            # 收发优先。本地文件和网页不占用邮件锁，新岗位下轮参加投递。
            try:
                self.run("pulse")
            finally:
                try:
                    self.collect(config(self.root), False, False)
                finally:
                    try:
                        self.online(config(self.root))
                    finally:
                        import wx_watch

                        if wx_watch.due(self, now()):
                            self.run("watch_auto")
            return
        if mode == "chats_wx":
            studio_wechat.pull(self, config(self.root))
            return
        if mode == "web_wx":
            with self.lock("web.lock"), web_limits.session(self):
                self.article_batch(config(self.root), wechat_only=True)
            return
        if mode in ("files", "files_now", "chats"):
            with self.lock("chats.lock" if mode == "chats" else "files.lock"):
                c = config(self.root)
                if mode == "chats":
                    self.chats(c)
                else:
                    self.files(c, mode == "files_now")
            return
        if mode.startswith("web_one/"):
            self.online(config(self.root), only=mode[len("web_one/") :])
            return
        if mode in ("web", "web_now"):
            self.online(config(self.root), mode == "web_now")
            return
        if mode in ("collect", "drop"):
            with self.lock():
                self.recover()
            self.collect(config(self.root), True, mode == "collect")
            return
        if mode not in ("pulse", "mail", "test"):
            raise ValueError("未知运行方式")
        with self.lock():
            c = config(self.root)
            self.recover()
            reply_links.stop_misdirected(self, c)
            if not self.secret.exists():
                if mode != "pulse":
                    raise ValueError("尚未配置授权码")
                return
            token = post.secret(self.secret)
            if mode == "test":
                self.value("auth_test", "")
                with mail_guard.session(self, "IMAP", c, token, now) as m:
                    post.ok(m.select("INBOX", readonly=True))
                with mail_guard.session(self, "SMTP", c, token, now):
                    pass
                self.value("auth_test", now().timestamp())
                self.log("IMAP 和 SMTP 登录成功，未发信")
                return
            imap_problem = mail_guard.blocked(self, "IMAP", now(), mode == "mail")
            smtp_problem = mail_guard.blocked(self, "SMTP", now(), mode == "mail")
            if imap_problem and mode == "mail":
                raise ValueError(imap_problem)
            queued = (
                mode == "pulse"
                and not imap_problem
                and not smtp_problem
                and c["自动投递"]
                and not self.pause.exists()
                and in_window(c, now())
                and self.q("select 1 from jobs where state='待发'").fetchone()
                is not None
            )
            refresh_sent = queued and self.history_before_send(c)
            if not imap_problem and (
                mode == "mail"
                or (self.scan_incomplete() or self.due("scan", c["查信分钟"]))
                and self.due("attempt", 5)
            ):
                # 先持久化未完成状态，异常或进程中断都不能借用上轮成功时间放行。
                self.value("mail_incomplete", "1")
                self.value("attempt", now().timestamp())
                with mail_guard.session(self, "IMAP", c, token, now) as m:
                    self.scan(c, m, refresh_sent=refresh_sent or mode == "mail")
                self.value("mail_incomplete", "")
            elif refresh_sent and self.mail_ready(c) and self.due("hist_retry", 5):
                # 保留原收件箱节奏。单独刷新已发送，不将其误记为完成查信。
                self.value("hist_retry", now().timestamp())
                with mail_guard.session(self, "IMAP", c, token, now) as m:
                    self.sync_sent(c, m, True)
            notify = (
                c["接收通知"]
                and self.q("select 1 from alerts where state='待通知'").fetchone()
            )
            send = (
                queued
                and self.mail_ready(c)
                and not self.history_before_send(c)
                and self.may_send(c)
            )
            digest = (
                mode == "pulse" and daily.due(self, c, now()) and self.mail_ready(c)
            )
            remind = bool(followup.due_rows(self, c, now()))
            if self.cancel():
                return
            if notify or send or digest or remind:
                if smtp_problem:
                    if mode == "mail":
                        raise ValueError("收件箱已检查。" + smtp_problem)
                    return
                if (
                    not self.secret.exists()
                    or post.secret(self.secret) != token
                    or config(self.root) != c
                ):
                    self.log("授权或设置已变更，结束本轮邮件任务")
                    return
                with mail_guard.session(self, "SMTP", c, token, now) as conn:
                    if not self.secret.exists() or post.secret(self.secret) != token:
                        self.log("授权已变更，停止发送")
                        return
                    if notify:
                        self.notify(c, conn)
                    if remind:
                        followup.deliver(self, c, now(), conn)
                    if send:
                        self.send(c, conn)
                    if digest:
                        daily.deliver(self, c, now(), conn)

    def recover(self):
        if self.q(
            "update jobs set state='待核实',reason='运行中断，请核对已发送' where state='发送中'"
        ).rowcount:
            self.pause.touch()
            self.log("发现上次中断的邮件，已暂停。请核对已发送。")
