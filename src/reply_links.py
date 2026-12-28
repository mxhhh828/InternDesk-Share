"""在原邮箱核对后修正回信归属。保留原匹配，避免更换助理时向新地址补发旧通知。"""

from dataclasses import dataclass

import followup as follow
from outcomes import APPLIED

SCHEMA = """
create table if not exists reply_original(
  uid text primary key, job_id integer, kind text, role text, method text, had_meta integer);
create table if not exists alert_targets(uid text primary key, receiver text not null);
create index if not exists by_reply_job on reply_meta(job_id);
"""
HOLD = "对象已变更"
LOCAL = "仅本机"
RETRYABLE = (HOLD, LOCAL, "通知待核实")
MANUAL = "人工关联"
UNLINK = "人工取消关联"


@dataclass(frozen=True)
class Match:
    uid: str
    kind: str
    role: str
    state: str
    date: str
    job_id: int
    method: str
    had_meta: bool
    tasks: tuple
    original: tuple | None


def read(d, uid):
    row = d.q(
        """select a.uid,a.kind,a.role,a.state,a.created,m.match_type,m.job_id,m.mail_date,m.uid as joined
              from alerts a left join reply_meta m using(uid) where a.uid=?""",
        (uid,),
    ).fetchone()
    if not row:
        raise ValueError("未找到这条回信，请刷新")
    original = d.q(
        "select job_id,kind,role,method,had_meta from reply_original where uid=?",
        (uid,),
    ).fetchone()
    tasks = tuple(
        tuple(r)
        for r in d.q(
            "select id,version,job_id,step,due,state,notice from followups where reply_uid=? order by id",
            (uid,),
        )
    )
    return Match(
        uid,
        row["kind"] or "",
        row["role"] or "",
        row["state"],
        row["mail_date"] or "",
        row["job_id"] or 0,
        row["match_type"] or "",
        bool(row["joined"]),
        tasks,
        tuple(original) if original else None,
    )


def roles(d, query=""):
    q = query.strip().casefold()
    rows = d.q("""select j.id,j.role,j.state,j.addr,s.name as channel,
             case when j.state='已手投' then coalesce(h.day,'') else substr(j.sent,1,10) end as day
             from jobs j left join hand_dates h on h.job_id=j.id left join job_sources s on s.job_id=j.id
             where j.state in ('已投','已手投') order by day desc,j.id desc""")
    return [
        dict(r)
        for r in rows
        if not q
        or q == f"#{r['id']}"
        or any(
            q in (r[field] or "").casefold()
            for field in ("role", "channel", "addr", "day")
        )
    ]


def move(d, before, target, t, *, selected=None):
    """target=None 恢复最初匹配，0 暂不关联。连带相关日程在一个事务内完成。"""
    if target is not None and (type(target) != int or target < 0):
        raise ValueError("请核对申请编号")
    uid = before.uid

    def change():
        if read(d, uid) != before:
            raise ValueError("回信或日程已变化，请关闭后重新打开")
        if target is None:
            if before.original is None:
                raise ValueError("没有可恢复的匹配")
            job, kind, role, method, had = before.original
            job = job or 0
            d.q("delete from reply_original where uid=?", (uid,))
        else:
            if target == before.job_id and (target or not before.role):
                raise ValueError("当前已经是这一匹配结果")
            job = target
            kind = before.kind.removeprefix("待核对 · ")
            had = True
            if job:
                r = d.q(
                    "select role,state,addr from jobs where id=?", (job,)
                ).fetchone()
                if not r or r["state"] not in APPLIED:
                    raise ValueError("只能关联到已投或已手投的本机申请")
                if selected is not None and (
                    selected["id"] != job
                    or any(selected[k] != r[k] for k in ("addr", "state", "role"))
                ):
                    raise ValueError("申请内容已变化，请关闭后重新打开")
                role, method = r["role"], MANUAL
            else:
                role, method = "", UNLINK
                kind = "待核对 · " + kind
            d.q(
                "insert or ignore into reply_original values(?,?,?,?,?,?)",
                (
                    uid,
                    before.job_id,
                    before.kind,
                    before.role,
                    before.method,
                    int(before.had_meta),
                ),
            )
        if had:
            d.q(
                "insert or replace into reply_meta values(?,?,?,?)",
                (uid, job, before.date, method),
            )
        else:
            d.q("delete from reply_meta where uid=?", (uid,))
        d.q(
            """update alerts set kind=?,role=?,state=case when ?=0 and state='待通知' then '仅本机' else state end where uid=?""",
            (kind, role, job, uid),
        )
        for i, version, prev, step, due, state, notice in before.tasks:
            if prev == job:
                continue
            if state == follow.ACTIVE:
                follow.reject_duplicate(d, job, step, due, i)
            d.q(
                """update followups set job_id=?,version=version+1,modified=?,receiver='',
                 notice=case when notice=? then notice else ? end where id=? and version=?""",
                (job, follow.minute(t), follow.UNSURE, follow.LOCAL, i, version),
            )
        d.log(
            f"核对回信归属 · 原申请 #{before.job_id} · 当前 #{job} · 同步 {len(before.tasks)} 项跟进"
        )

    return follow._commit(d, change)


def bind(d, uid, c):
    d.q("insert or replace into alert_targets values(?,?)", (uid, follow.contact(c)))


def stop_misdirected(d, c, *, include_unbound=False):
    """已绑定的旧提醒不会跟随设置自动发往新邮箱。"""
    changed = d.q(
        """update alerts set state=? where state='待通知'
                   and (uid in (select uid from alert_targets where receiver<>?)
                   or (? and uid not in (select uid from alert_targets)))""",
        (HOLD, follow.contact(c), include_unbound),
    ).rowcount
    if changed:
        d.log(f"助理邮箱发生变化，{changed} 条旧通知保留在工作台，需重新选择")
    return changed


def requeue(d, before, expected_contact):
    from desk import config

    def change():
        c = config(d.root)
        if not expected_contact or follow.contact(c) != expected_contact:
            raise ValueError("助理地址为空或已变化，请重新核对")
        if before.state not in RETRYABLE or read(d, before.uid) != before:
            raise ValueError("该通知已处理、已发送或发生变化，请刷新")
        bind(d, before.uid, c)
        d.q("update alerts set state='待通知' where uid=?", (before.uid,))
        d.log("人工确认将一条回信提醒加入通知队列")

    follow._commit(d, change)
