"""后续事项与最小化到期提醒。仅桌面程序运行或命令行巡检时执行，不注册后台任务。"""

import re
from datetime import datetime, timedelta, timezone

import post
from letters import key

CN = timezone(timedelta(hours=8))
STEPS = (
    "转达申请人",
    "确认时间",
    "补交材料",
    "测评或笔试",
    "面试",
    "跟进回复",
    "核对退信",
    "录用沟通",
    "入职准备",
    "检查网申",
    "其他跟进",
)
LEADS = {
    "到点": 0,
    "提前 15 分钟": 15,
    "提前 30 分钟": 30,
    "提前 1 小时": 60,
    "提前 2 小时": 120,
    "提前 1 天": 1440,
}
ACTIVE = "进行中"
LOCAL = "仅本机"
PENDING = "待提醒"
UNSURE = "结果待核实"
NOTIFIED = "已提醒"
SCHEMA = """
create table if not exists followups(
 id integer primary key, job_id integer not null default 0, reply_uid text not null default '',
 step text not null, due text not null default '', note text not null default '',
 state text not null, relayed text not null default '', notice text not null, receiver text not null default '',
 lead integer not null default 0, created text not null, modified text not null, version integer not null default 1);
create index if not exists followup_due on followups(state,notice,due);
create index if not exists by_application on followups(job_id,state);
create unique index if not exists open_reply_task on followups(reply_uid) where reply_uid<>'' and state='进行中';
create table if not exists calendar_keys(task integer primary key, uid text not null unique);
"""


def local(t):
    return t.astimezone(CN)


def minute(t):
    return local(t).strftime("%Y-%m-%d %H:%M")


def parse(when):
    if not when:
        return None
    try:
        if not re.fullmatch(r"20\d\d-\d\d-\d\d \d\d:\d\d", when):
            raise ValueError()
        return datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=CN)
    except (ValueError, TypeError):
        raise ValueError(
            "时间按北京时间填写，如 2027-01-08 14:30。尚未确定时可以留空。"
        ) from None


def default_step(kind):
    if "退信" in kind:
        return "核对退信"
    if "面试" in kind or "进度" in kind:
        return "确认时间"
    if "自动" in kind:
        return "跟进回复"
    return "转达申请人"


def contact(c):
    addr = c.get("接收通知", "").strip().lower()
    return key(addr) if addr and post.valid(addr) and addr != c["邮箱"].lower() else ""


def get(d, uid):
    return d.q("select * from followups where id=?", (uid,)).fetchone()


def linked(d, reply_uid):
    if not reply_uid:
        return None
    return d.q(
        "select * from followups where reply_uid=? and state=?", (reply_uid, ACTIVE)
    ).fetchone()


def _commit(d, fn):
    with d.lock():
        d.q("begin immediate")
        try:
            value = fn()
            d.q("commit")
            return value
        except BaseException:
            d.q("rollback")
            raise


def check_current(d, old):
    current = get(d, old["id"])
    if not current or dict(current) != dict(old):
        raise ValueError("此事项已在别处更新，请刷新后重新打开")


def reject_duplicate(d, job_id, step, due, skip=0):
    if not job_id:
        return
    same = d.q(
        """select id from followups where job_id=? and state=? and step=? and due=? and id<>? limit 1""",
        (job_id, ACTIVE, step, due, skip),
    ).fetchone()
    if same:
        raise ValueError(
            f"申请 #{job_id} 已有相同时间的“{step}”安排（跟进 #{same['id']}）。"
            "请从跟进日程修改原事项，或为下一轮填写不同时间。"
        )


def save(
    d,
    t,
    *,
    step,
    due="",
    note="",
    job_id=0,
    reply_uid="",
    old=None,
    relayed=False,
    mail=False,
    lead=30,
    verified=False,
    expected_contact="",
    expected_match="",
):
    """同一条回信至多保留一项正在处理的安排。关联申请和回信一旦保存不可悄悄更换。"""
    from desk import config

    if step not in STEPS or type(lead) != int or lead not in LEADS.values():
        raise ValueError("请从列表选择事项类型和提醒时间")
    if (
        not isinstance(note, str)
        or len(note) > 600
        or re.search(r"[\x00-\x08\x0b-\x1f\x7f]", note)
    ):
        raise ValueError("本机备注最多 600 字，不能包含控制字符")
    if (
        type(job_id) != int
        or job_id < 0
        or not isinstance(reply_uid, str)
        or len(reply_uid) > 260
    ):
        raise ValueError("请核对关联的申请编号或回信")
    when = parse(due)
    if due is None:
        raise ValueError("时间未确定时请将时间框留空")
    stamp = minute(t)
    if mail and (not when or when <= local(t)):
        raise ValueError("邮件提醒需要填写尚未到达的时间")
    if not job_id and not reply_uid:
        raise ValueError("请从一份申请或回信创建跟进")
    if old is not None:
        if (
            old["job_id"] != job_id
            or old["reply_uid"] != reply_uid
            or old["state"] != ACTIVE
        ):
            raise ValueError("关联或事项状态已变化，请重新核对")
        if mail and old["notice"] in (UNSURE, NOTIFIED) and not verified:
            raise ValueError("该事项之前可能已经提醒，请先核对已发送，再确认重新设置")

    def write():
        if old is not None:
            check_current(d, old)
        if job_id and not d.q("select 1 from jobs where id=?", (job_id,)).fetchone():
            raise ValueError("找不到关联申请")
        if reply_uid:
            if expected_match:
                from dataclasses import asdict

                import reply_links
                import work_flow

                if (
                    work_flow.version(asdict(reply_links.read(d, reply_uid)))
                    != expected_match
                ):
                    raise ValueError("回信或日程已在别处更新，请重新打开")
            r = d.q(
                "select a.uid,m.job_id from alerts a left join reply_meta m using(uid) where a.uid=?",
                (reply_uid,),
            ).fetchone()
            if not r or (r["job_id"] and r["job_id"] != job_id):
                raise ValueError("请核对回信和原申请的对应关系")
            other = linked(d, reply_uid)
            if other and (old is None or other["id"] != old["id"]):
                raise ValueError("这条回信已有进行中的跟进，请打开原事项更新")
        reject_duplicate(d, job_id, step, due, old["id"] if old else 0)
        dest = contact(config(d.root)) if mail else ""
        if mail and (not dest or dest != expected_contact):
            raise ValueError("助理邮箱未设置或已改变，请重新核对提醒对象")
        held = old["relayed"] if old is not None else ""
        if relayed and not held:
            held = stamp
            if reply_uid:
                d.q("update alerts set state='已处理' where uid=?", (reply_uid,))
        status = PENDING if mail else LOCAL
        if not mail and old is not None:
            if old["notice"] == UNSURE and not verified:
                status = UNSURE
            elif (
                old["notice"] == NOTIFIED and old["step"] == step and old["due"] == due
            ):
                status = NOTIFIED
        if old is None:
            ident = d.q(
                """insert into followups(job_id,reply_uid,step,due,note,state,relayed,notice,receiver,lead,created,modified)
                values(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    job_id,
                    reply_uid,
                    step,
                    due,
                    note.strip(),
                    ACTIVE,
                    held,
                    status,
                    dest,
                    lead,
                    stamp,
                    stamp,
                ),
            ).lastrowid
        else:
            ident = old["id"]
            d.q(
                """update followups set step=?,due=?,note=?,relayed=?,notice=?,receiver=?,lead=?,modified=?,version=version+1 where id=?""",
                (step, due, note.strip(), held, status, dest, lead, stamp, ident),
            )
        d.log(f"更新跟进 #{ident} · " + step + " · " + status)
        return ident

    return _commit(d, write)


def finish(d, row, t):
    def write():
        check_current(d, row)
        new_state = "已完成" if row["state"] == ACTIVE else ACTIVE
        if new_state == ACTIVE and linked(d, row["reply_uid"]):
            raise ValueError("该回信已有另一项跟进，请先查看进行中事项")
        if new_state == ACTIVE:
            reject_duplicate(d, row["job_id"], row["step"], row["due"], row["id"])
        d.q(
            """update followups set state=?,notice=case when notice=? then ? else notice end,receiver='',
            modified=?,version=version+1 where id=?""",
            (new_state, PENDING, LOCAL, minute(t), row["id"]),
        )
        d.log(f"跟进 #{row['id']} · {new_state}")

    _commit(d, write)


def status(r, t, c):
    if r["state"] != ACTIVE:
        return "已完成"
    if r["notice"] == PENDING and r["receiver"] != contact(c):
        return "对象已变更"
    if r["notice"] == UNSURE:
        return UNSURE
    if not r["due"]:
        return "时间待定"
    if r["due"] < minute(t):
        return "已逾期"
    if r["due"][:10] == minute(t)[:10]:
        return "今天"
    if r["due"] <= minute(t + timedelta(days=7)):
        return "七天内"
    return "稍后"


def listing(d, t, c, include_done=False, *, job_id=0):
    query = """select f.id,f.job_id,f.reply_uid,f.step,f.due,f.state,f.relayed,f.notice,f.receiver,f.lead,
          f.modified,f.version,j.role as job_role,a.kind as reply_kind,a.role as mail_role
          from followups f left join jobs j on j.id=f.job_id left join alerts a on a.uid=f.reply_uid"""
    clauses, params = [], []
    if not include_done:
        clauses.append("f.state='进行中'")
    if job_id:
        clauses.append("f.job_id=?")
        params.append(job_id)
    if clauses:
        query += " where " + " and ".join(clauses)
    query += " order by f.state='进行中' desc, f.due='',f.due asc,f.id desc"
    for r in d.q(query, params):
        yield dict(
            r,
            bucket=status(r, t, c),
            role=r["job_role"] or r["mail_role"] or "回信待核实",
        )


def due_rows(d, c, t):
    dest = contact(c)
    if not dest:
        return []
    ready = []
    for row in d.q(
        """select * from followups where state=? and notice=? and receiver=?
             and due<>'' and due<=? order by due,id""",
        (ACTIVE, PENDING, dest, minute(t + timedelta(days=1))),
    ):
        if row["step"] not in STEPS or row["lead"] not in LEADS.values():
            continue
        when = parse(row["due"])
        if when - timedelta(minutes=row["lead"]) <= local(t):
            ready.append(row)
        if len(ready) == 25:
            break
    return ready


def notice_text(rows, t):
    title = f"【投递助手】跟进提醒 · {len(rows)} 项安排"
    lines = ["按你在工作台填写的北京时间提醒。请核对原信，并及时联系申请人。"]
    for r in rows:
        ref = f"申请 #{r['job_id']}" if r["job_id"] else "未关联申请"
        late = "　已过原定时间，请尽快核对" if r["due"] < minute(t) else ""
        lines.append(f"跟进 #{r['id']}　{ref}　{r['step']}　{r['due']}" + late)
    lines.append("请在投递台的“跟进日程”查看记录。此邮件不包含原信、备注、地址或附件。")
    return title, "\n\n".join(lines)


def deliver(d, c, t, conn):
    """调用者已经持有邮件锁。SMTP 确认前落盘，意外中断后不自动重发。"""
    from desk import config

    if c != config(d.root):
        return
    rows = due_rows(d, c, t)
    if not rows:
        return
    msg = post.compose(c, c["接收通知"], *notice_text(rows, t))
    d.q("begin immediate")
    try:
        for r in rows:
            if (
                d.q(
                    """update followups set notice=?,modified=?,version=version+1
                   where id=? and version=? and notice=? and state=? and receiver=?""",
                    (
                        UNSURE,
                        minute(t),
                        r["id"],
                        r["version"],
                        PENDING,
                        ACTIVE,
                        contact(c),
                    ),
                ).rowcount
                != 1
            ):
                raise ValueError("跟进安排发生变化，已停止本轮提醒")
        d.q("commit")
    except BaseException:
        d.q("rollback")
        raise
    try:
        if config(d.root) != c:
            raise ValueError("助理设置有变化，已停止跟进提醒")
        if conn.send_message(msg):
            raise RuntimeError("助理地址被拒收")
    except Exception:
        d.log("跟进提醒结果未确认，请核对已发送，不会自动重发")
        raise
    marks = ",".join("?" for _ in rows)
    d.q(
        f"update followups set notice=?,version=version+1 where notice=? and id in ({marks})",
        (NOTIFIED, UNSURE, *(r["id"] for r in rows)),
    )
    d.log(f"跟进到期提醒已交 SMTP，共 {len(rows)} 项")
