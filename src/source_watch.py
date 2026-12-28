"""采集观察。按来源配置摘要保存上次检查进度，不记录订阅链接或查询令牌。"""

import json
import re
import uuid
from datetime import datetime
from urllib.parse import urlsplit

import company_sites
import intake
from letters import key

LABELS = {
    "streetintern.com": "花街实习 · 公开线索",
    "career.nankai.edu.cn": "南开大学",
    "career.cuhk.edu.cn": "香港中文大学（深圳）",
    "bs-cdc.ecust.edu.cn": "华东理工商学院",
    "www.kysec.cn": "开源证券",
    "job.hust.edu.cn": "华中科技大学",
    "www.career.zju.edu.cn": "浙大 · 选定岗位",
    "mp.weixin.qq.com": "公众号文章",
}


def identity(source):
    stable = {k: v for k, v in source.items() if k not in ("alias", "enabled")}
    return key(json.dumps(stable, sort_keys=True, ensure_ascii=False))


def label(source, number):
    url = source["url"]
    try:
        host = urlsplit(url).hostname or "请检查来源设置"
    except ValueError:
        host = "请检查来源设置"
    name = company_sites.NAMES.get(url) or LABELS.get(host) or host
    if host == "career.cuhk.edu.cn":
        name += " · 综合招聘" if source.get("mixed_internship") else " · 实习"
    name = source.get("alias") or name
    return f"{number:02d}  {name}"


def clean_diagnostic(text):
    text = re.sub(
        r"(?:https?://|www\.)\S+|[\w.%+-]+@[\w.-]+",
        "[地址已隐藏]",
        str(text),
        flags=re.I,
    )
    text = re.sub(
        r"(?i)(?:token|secret|password|authorization|session|api[_-]?key)\s*[:=]\s*\S+",
        "[凭据已隐藏]",
        text,
    )
    return " ".join(text.split())[:165]


class Round:
    def __init__(self, db, source, stamp):
        self.db = db
        self.stamp = stamp
        self.source = source
        self.uid = identity(source)
        self.ref = intake.web(
            source, label(source, 1).split("  ", 1)[1], uuid.uuid4().hex
        )
        self.errors = set()
        self.problem = ""
        self.note = ""
        self.examined = set()
        self.hits = set()
        self.posts = 0
        self.added = 0
        started = stamp()
        db.q(
            "insert into scan_batches(batch,channel,started) values(?,?,?)",
            (self.ref.batch, self.ref.channel, started),
        )
        db.q(
            """insert into source_health(uid,started,finished,success,posts,added,errors,total,streak) values(?,?,'','',0,0,0,0,0)
                on conflict(uid) do update set started=excluded.started,finished='',posts=0,added=0,errors=0""",
            (self.uid, started),
        )

    @property
    def target(self):
        return (
            ("订阅 · " + self.ref.name + " · " + self.ref.channel[-8:])
            if self.source["mode"] == "订阅"
            else self.source["url"]
        )

    def seen(self, k, v=None):
        value = self.db.value(k, v)
        if v is None:
            self.examined.add(k)
            if value:
                self.hits.add(k)
        return value

    def report(self, text):
        self.note = clean_diagnostic(text)
        self.db.log(self.note)

    def _step(self, count):
        self.posts += 1
        self.added += count
        self.db.q(
            "update scan_batches set posts=?,added=? where batch=?",
            (self.posts, self.added, self.ref.batch),
        )
        self.db.q(
            "update source_health set posts=?,added=?,total=total+? where uid=?",
            (self.posts, self.added, count, self.uid),
        )

    def receive(self, text, url, reason, c):
        if self.source["mode"] == "订阅" and url == self.source["url"]:
            url = "订阅正文 · " + self.ref.name
        n = self.db.add(
            text,
            url,
            reason,
            c,
            origin=("订阅", self.source["url"])
            if self.source["mode"] == "订阅"
            else None,
            tracking=self.ref,
        )
        self._step(n)
        return n

    def issue(self, url, reason=""):
        if reason:
            self.errors.add(key(url))
            self.problem = clean_diagnostic(reason)
        else:
            self.errors.discard(key(url))
        if self.source["mode"] == "订阅" and url == self.source["url"]:
            url = self.target
        self.db.issue(url, clean_diagnostic(reason))

    def finish(self, failed, detail=""):
        errors = 1 + len(self.errors) if failed else len(self.errors)
        finished = self.stamp()
        self.db.q(
            """insert or replace into scan_details(batch,examined,cached,note,problem)
               values (?,?,?,?,?)""",
            (
                self.ref.batch,
                len(self.examined),
                len(self.hits),
                self.note,
                clean_diagnostic(detail or self.problem) if errors else "",
            ),
        )
        self.db.q(
            "update scan_batches set finished=?,errors=? where batch=?",
            (finished, errors, self.ref.batch),
        )
        self.db.q(
            """update source_health set finished=?,errors=?,streak=case when ? then streak+1 else 0 end,
             success=case when ? then success else ? end where uid=?""",
            (finished, errors, errors, errors, finished, self.uid),
        )


def batches(d, uid, t, limit=120):
    """每批保存原始采集口径。新增以现在仍能追溯的首录为准，历史和重复另计。"""
    rows = d.q(
        """with recent as (select rowid ordinal,* from scan_batches where channel=? order by rowid desc limit ?)
    select b.*,x.examined,x.cached,x.note,x.problem,
      count(case when s.initial not in ('重复','历史群消息') and j.state<>'重复' then 1 end) nd,
      count(case when s.initial not in ('重复','历史群消息') and j.state not in ('重复','排除') and j.score>=100 then 1 end) priority,
      count(case when s.initial not in ('重复','历史群消息') and j.state='待勘误' then 1 end) held
    from recent b left join scan_details x using(batch)
      left join job_sources s on s.batch=b.batch and s.channel=b.channel
      left join jobs j on j.id=s.job_id group by b.batch order by b.ordinal desc""",
        (uid, max(1, min(500, limit))),
    )
    for row in rows:
        started = datetime.fromisoformat(row["started"])
        end = datetime.fromisoformat(row["finished"]) if row["finished"] else t
        duration = max(0, int((end - started).total_seconds()))
        if not row["finished"]:
            state = "检查中" if duration <= 2400 else "可能中断"
        elif row["errors"]:
            state = "部分异常" if row["posts"] else "采集异常"
        else:
            state = "正常"
        yield dict(row, status=state, seconds=duration)


def rows(d, c, t):
    records = {r["uid"]: r for r in d.q("select * from source_health")}
    for index, source in enumerate(c["来源"], 1):
        row = records.get(identity(source))
        started = finish = success = ""
        errors = added = posts = total = streak = 0
        status = "尚未检查"
        if row:
            started = row["started"]
            finish = row["finished"]
            success = row["success"]
            posts, added, errors, total, streak = (
                row[k] for k in ("posts", "added", "errors", "total", "streak")
            )
            elapsed = (
                t - datetime.fromisoformat(finish or started)
            ).total_seconds() / 60
            if not finish:
                status = "可能中断" if elapsed > 40 else "检查中"
            elif errors:
                status = "部分异常" if posts else "采集异常"
            elif elapsed > max(30, 2 * c["抓取分钟"] + 5):
                status = "记录过期"
            else:
                status = "正常"
        if not source.get("enabled", True):
            status = "已停用"
        yield dict(
            name=label(source, index),
            mode=source["mode"],
            status=status,
            started=started,
            finished=finish,
            success=success,
            posts=posts,
            added=added,
            errors=errors,
            total=total,
            streak=streak,
        )
