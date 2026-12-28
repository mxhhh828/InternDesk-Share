"""助理日常核对。收藏和稍后只影响处理列表。临时编辑不改变实际投递稿。"""

import hashlib
import json
from datetime import timedelta
from functools import lru_cache

SCHEMA = """
create table if not exists job_flags(
    job_id integer primary key,star integer not null default 0,
    later text not null default '',note text not null default '',updated text not null default '');
create table if not exists review_work(
    job_id integer primary key,base text not null,content text not null,updated text not null);
create table if not exists review_events(
    seq integer primary key, job_id integer not null, action text not null, at text not null);
create index if not exists daily_reviews on review_events(at);
create table if not exists class_edits(
    job_id integer primary key, payload text not null, updated text not null);
create table if not exists saved_views(
    id integer primary key, name text not null unique, query text not null,
    pinned integer not null default 0, updated text not null);
create table if not exists jd_changes(
    seq integer primary key, job_id integer not null, at text not null,
    old_length integer not null, prior text not null, draft text not null, after_key text not null);
create index if not exists job_changes on jd_changes(job_id, seq);
create table if not exists jd_supplements(
seq integer primary key, job_id integer not null, digest text not null,
source text not null, detailed integer not null, bound integer not null);
create index if not exists linked_origins on jd_supplements(digest,bound);
create table if not exists application_refs(
    job_id integer not null, digest text not null, identity text not null,
    channel text not null, url text not null, raw text not null, at text not null,
    primary key(job_id, digest));
create index if not exists matching_refs on application_refs(digest);
create table if not exists application_credits(
    job_id integer not null, digest text not null, channel text not null, batch text not null, at text not null,
    primary key(job_id,digest,channel));
create index if not exists recent_credits on application_credits(at,channel);
create table if not exists documents(
    digest text primary key, byte_count integer not null, content text not null);
create table if not exists job_documents(
    job_id integer not null, kind text not null, filename text not null,
    digest text not null, pages integer not null, at text not null,
    primary key(job_id,kind));
"""
TABLES = (
    "job_flags",
    "review_work",
    "review_events",
    "class_edits",
    "saved_views",
    "jd_changes",
    "jd_supplements",
    "application_refs",
    "application_credits",
    "documents",
    "job_documents",
)
FIELDS = ("addr", "subject", "filename", "body")
MAX_LENGTH = (1024, 1200, 480, 32000)
OPEN_STATE = ("待勘误", "备选")
MUTABLE = ("待勘误", "备选", "忽略", "排除", "历史群消息")


def stamp(t):
    return t.isoformat(timespec="microseconds")


def event(d, uid, action, t):
    cur = d.q(
        "insert into review_events(job_id,action,at) values(?,?,?)",
        (uid, action, stamp(t)),
    )
    if cur.lastrowid % 500 == 0:
        d.q("delete from review_events where seq < ?", (cur.lastrowid - 30000,))


def version(row):
    raw = json.dumps(dict(row), sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf8")).hexdigest()


def values(payload):
    result = {}
    if not isinstance(payload, dict):
        raise ValueError("请检查草稿内容")
    for k, n in zip(FIELDS, MAX_LENGTH):
        s = payload.get(k)
        if (
            not isinstance(s, str)
            or len(s) > n
            or "\0" in s
            or (k != "body" and ("\r" in s or "\n" in s))
        ):
            raise ValueError("字段包含换行或超出长度，请精简后重试")
        result[k] = s
    return result


def flags(d):
    return {x["job_id"]: dict(x) for x in d.q("select * from job_flags")}


def supplement_id(d, digest):
    hit = d.q(
        "select s.job_id from jd_supplements s join jobs j on s.job_id=j.id join jd_changes a on a.seq=s.seq and a.job_id=s.job_id where s.digest=? and s.bound=1 limit 1",
        (digest,),
    ).fetchone()
    return hit[0] if hit else None


def lookup(d, uid, expected=None):
    row = d.q("select * from jobs where id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("岗位已不存在，请刷新列表")
    if expected is not None and version(row) != expected:
        raise ValueError("这份申请已在别处更新。请重新打开核对，不会覆盖新版本。")
    return row


def saved(d, uid):
    return d.q("select * from review_work where job_id=?", (uid,)).fetchone()


def forget(d, uid, cache_key):
    prev = saved(d, uid)
    if (prev["updated"] if prev else "") != cache_key:
        raise ValueError("暂存内容已在其他窗口修改，请重新打开这份申请")
    if prev:
        d.q("delete from review_work where job_id=?", (uid,))


def scratch(d, uid, base, content, cache_key, t):
    d.q("begin immediate")
    try:
        row = lookup(d, uid, base)
        if row["state"] not in MUTABLE:
            raise ValueError("这份申请已锁定，请刷新查看状态")
        forget(d, uid, cache_key)
        key = ""
        if content is not None:
            changed = values(content)
            if any(changed[k] != row[k] for k in FIELDS):
                key = stamp(t)
                d.q(
                    "insert into review_work values(?,?,?,?)",
                    (uid, base, json.dumps(changed, ensure_ascii=False), key),
                )
        d.q("commit")
        return key
    except BaseException:
        d.q("rollback")
        raise


def flag(d, uids, action, t, note=None):
    ids = list(dict.fromkeys(uids))
    if not ids or len(ids) > 300:
        raise ValueError("请选择 1 到 300 条岗位")
    if action not in ("star", "unstar", "tomorrow", "return", "note"):
        raise ValueError("未知标记")
    if action == "note" and (
        len(ids) != 1 or not isinstance(note, str) or len(note) > 500 or "\0" in note
    ):
        raise ValueError("便签仅用于本条岗位，最多 500 个字")
    d.q("begin immediate")
    try:
        for i in ids:
            j = lookup(d, i)
            if action == "tomorrow":
                if j["state"] not in OPEN_STATE:
                    raise ValueError(
                        "只能稍后处理待勘误和备选岗位，待发邮件请先移出队列"
                    )
                if j["due"] and j["due"] != "?" and j["due"] <= t.date().isoformat():
                    raise ValueError("包含今天截止或已过期的岗位，未推迟这批记录")
            d.q("insert or ignore into job_flags(job_id) values(?)", (i,))
            if action in ("star", "unstar"):
                d.q(
                    "update job_flags set star=?,updated=? where job_id=?",
                    (int(action == "star"), stamp(t), i),
                )
            elif action in ("return", "tomorrow"):
                date = (
                    (t.date() + timedelta(days=1)).isoformat()
                    if action == "tomorrow"
                    else ""
                )
                d.q(
                    "update job_flags set later=?,updated=? where job_id=?",
                    (date, stamp(t), i),
                )
            else:
                d.q(
                    "update job_flags set note=?,updated=? where job_id=?",
                    (note.strip(), stamp(t), i),
                )
        d.q("commit")
    except BaseException:
        d.q("rollback")
        raise


def summary(d, b):
    done = {}
    for item in d.q(
        "select job_id,action from review_events where at>=? and at<? order by seq",
        (b.day, (b.time.date() + timedelta(days=1)).isoformat()),
    ):
        done[item["job_id"]] = item["action"]
    return done


@lru_cache(maxsize=512)
def _needs(raw):
    import materials

    return frozenset(x["kind"] for x in materials.requirements(raw))


def batches(d, b, active):
    """每份申请只进入一个工作分组，不影响正式状态、偏好分或投递顺序。"""
    groups = {k: [] for k in ("mail", "materials", "web", "info", "listing")}
    if not active:
        return groups
    # 以编辑中的草稿和实际已选的文件为准；旧版解析备注只是辅助信息。
    attached = {}
    for job, kind in d.q("select job_id,kind from job_documents"):
        attached.setdefault(job, set()).add(kind)
    issues = {}
    ids = set(active)
    scratch_ids = {r[0] for r in d.q("select job_id from review_work")}
    for row in d.q("""select * from jobs where state='待勘误'"""):
        uid = row["id"]
        if uid not in ids:
            continue
        mail = row
        if uid in scratch_ids:
            draft = saved(d, uid)
            if draft and draft["base"] == version(row):
                mail = json.loads(draft["content"])
        remaining = _needs(row["raw"]) - attached.get(uid, set())
        if remaining or "补充材料" in row["reason"] or "核对附件" in row["reason"]:
            issues[uid] = "materials"
        elif any("待填" in mail[k] for k in FIELDS) or not all(
            mail[k].strip() for k in ("addr", "subject", "filename")
        ):
            issues[uid] = "info"
        elif mail["addr"].strip() and "@" in mail["addr"]:
            issues[uid] = "mail"
    for i in active:
        j = b.jobs[i]
        if j.get("teaser") and not j["primary"]:
            group = "listing"
        elif j["lane"] == "核对机构":
            group = "info"
        elif j["lane"] == "需要网申":
            group = "web"
        elif issues.get(i):
            group = issues[i]
        elif j["primary"]:
            group = "mail"
        else:
            group = "info"
        groups[group].append(i)
    return groups


def work_set(d, b):
    prior = flags(d)
    active = set(b.segments["待勘误"])
    starred = {k for k in prior if prior[k]["star"]}
    unfinished = {r[0] for r in d.q("select job_id from review_work")}

    def rank(i):
        j = b.jobs[i]
        return (
            i not in soon,
            i not in unfinished,
            i not in starred,
            j.get("teaser", False),
            not j["priority"],
            j["lane"] == "需要网申",
            -j["score"],
            j["due"] if j["due"] and j["due"] != "?" else "9999",
            -i,
        )

    soon = set(b.segments["临期勘误"])
    # 三天内截止仍可稍后，今天截止的岗位始终留在工作列表。
    later = {
        k
        for k, v in prior.items()
        if v["later"] > b.day and k in active and b.jobs[k]["due"][:10] != b.day
    }
    ids = sorted(active - later, key=rank)
    return {
        "tasks": ids,
        "focus": [i for i in ids if b.jobs[i]["priority"]],
        "marked": sorted(starred, reverse=True),
        "later": sorted(later, reverse=True),
        "drafts": sorted(unfinished, reverse=True),
        "notes": [k for k, v in prior.items() if v["note"]],
        "handled": summary(d, b),
    }
