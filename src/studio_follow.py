"""回信、归属和日程共用同一份申请记录。通知对象与编辑版本都在实际写入前再核对。"""

from dataclasses import asdict

import desk
import followup
import reply_links
import studio_settings
import work_flow


def visible_task(row):
    return {k: v for k, v in dict(row).items() if k not in ("receiver", "note")}


def alert_marker(row):
    return work_flow.version(
        {
            k: row[k]
            for k in (
                "uid",
                "state",
                "kind",
                "role",
                "job_id",
                "mail_date",
                "match_type",
                "created",
            )
        }
    )


def inbox(d, c, b, t):
    alerts = [dict(a, version=alert_marker(a)) for a in b.alerts.values()]
    sections = {k: v for k, v in b.replies.items() if v}
    sections["已处理"] = [a["uid"] for a in alerts if a["state"] == "已处理"]
    return dict(
        alerts=alerts,
        sets=sections,
        steps=followup.STEPS,
        leads=followup.LEADS,
        config=studio_settings.version(c),
        calendar=[visible_task(r) for r in followup.listing(d, t, c, True)],
    )


def alert(d, p, *, guard=True):
    row = reply_links.read(d, p["uid"])
    version = work_flow.version(asdict(row))
    if guard and p.get("version") != version:
        raise ValueError("回信或对应日程有更新，请重新打开")
    return row, version


def one(d, c, b, p):
    row, v = alert(d, p, guard=False)
    extra = d.q("select created,summary from alerts where uid=?", (row.uid,)).fetchone()
    retry = row.state in reply_links.RETRYABLE
    cleared = row.state == "已处理"
    return dict(
        uid=row.uid,
        state=row.state,
        method=row.method,
        kind=row.kind,
        job=row.job_id,
        version=v,
        role=row.role,
        at=extra["created"],
        summary=extra["summary"],
        date=row.date,
        original=row.original[2] if row.original else "",
        canUndo=bool(row.original),
        related=[q[0] for q in row.tasks],
        done=cleared,
        retry=retry,
        config=studio_settings.version(c),
        step=followup.default_step(row.kind),
    )


def change(d, p, t):
    action = p.get("action")
    before, _ = alert(d, p)
    if action == "move":
        if "target" not in p:
            raise ValueError("请先选择原申请")
        picked = None
        if p["target"]:
            selected = list(reply_links.roles(d, "#" + str(p["target"])))
            if not selected or p.get("selected") != work_flow.version(selected[0]):
                raise ValueError("目标申请已变化，请重新选择")
            picked = selected[0]
        reply_links.move(d, before, p["target"], t, selected=picked)
    elif action == "remind":
        c = desk.config(d.root)
        studio_settings.match(p | {"version": p.get("config")}, c)
        if not p.get("confirmed") is True:
            raise ValueError("请确认助理收件地址")
        reply_links.requeue(d, before, followup.contact(c))
    elif action in ("done", "reopen"):

        def perform():
            row, _ = alert(d, p)
            if (row.state == "已处理") != (action == "reopen"):
                raise ValueError("请刷新后再操作")
            dest = "已处理" if action == "done" else "仅本机"
            d.q("update alerts set state=? where uid=?", (dest, row.uid))
            d.log("工作台 · " + ("处理回信" if action == "done" else "重新打开回信"))

        followup._commit(d, perform)
    else:
        raise ValueError("未识别的回信操作")


def clear_auto(d, p):
    picks = p.get("items")
    if (
        not isinstance(picks, list)
        or not picks
        or len(picks) > 500
        or p.get("confirmed") is not True
    ):
        raise ValueError("每次至多确认 500 条自动回复")

    def perform():
        for pick in picks:
            row = d.q(
                """select a.uid,a.state,kind,role,job_id,mail_date,match_type,created
                  from alerts a left join reply_meta using(uid) where a.uid=?""",
                (pick["uid"],),
            ).fetchone()
            if (
                not row
                or row["kind"] != "自动回复"
                or row["state"] == "已处理"
                or alert_marker(row) != pick["version"]
                or followup.linked(d, row["uid"])
                or row["state"] == "通知待核实"
            ):
                raise ValueError("含已变化或仍需跟进的回信，请重新选择")
            d.q("update alerts set state='已处理' where uid=?", (row["uid"],))
        d.log(f"已批量处理 {len(picks)} 条自动回复")

    followup._commit(d, perform)


def current(d, p, guard=True):
    row = followup.get(d, p["id"])
    if not row or guard and work_flow.version(row) != p.get("version"):
        raise ValueError("日程已变更，请重新打开")
    return row


def appointment(d, c, p):
    ref = p.get("uid", "")
    job = p.get("job", 0)
    row = current(d, p, False) if p.get("id") else followup.linked(d, ref)
    if row:
        ref = row["reply_uid"]
        job = row["job_id"]
    a = reply_links.read(d, ref) if ref else None
    if a:
        job = a.job_id
    role = work_flow.lookup(d, job)["role"] if job else a.role if a else ""
    if not job and not ref:
        raise ValueError("请先选择一份申请或回信")
    result = dict(
        job=job,
        uid=ref,
        role=role or "待核对的回信",
        replyKind=a.kind if a else "",
        config=studio_settings.version(c),
        steps=followup.STEPS,
        leads=followup.LEADS,
        version=work_flow.version(row) if row else "",
        id=row["id"] if row else 0,
        alertVersion=work_flow.version(asdict(a)) if a else "",
    )
    if row:
        result.update(
            step=row["step"],
            due=row["due"],
            note=row["note"],
            lead=row["lead"],
            relayed=row["relayed"],
            state=row["state"],
            notice=row["notice"],
            remind=bool(
                row["notice"] == followup.PENDING
                and row["receiver"]
                and row["receiver"] == followup.contact(c)
            ),
        )
    else:
        result.update(
            step=followup.default_step(a.kind) if a else "跟进回复",
            due="",
            note="",
            lead=30,
            relayed="",
            state="新增",
            notice=followup.LOCAL,
            remind=False,
        )
    return result


def write_task(d, c, t, p):
    old = current(d, p) if p.get("id") else None
    if p.get("mail") is True:
        studio_settings.match({"version": p.get("config")}, c)
        if not p.get("confirmed") is True:
            raise ValueError("请先确认助理邮箱与时间")
    uid = p["uid"]
    if uid:
        hit, _ = alert(d, {"uid": uid, "version": p["alertVersion"]})
        if hit.job_id != p["job"]:
            raise ValueError("请重新核对回信与原申请的关联")
    return followup.save(
        d,
        t,
        step=p["step"],
        due=p["due"],
        note=p["note"],
        job_id=p["job"],
        reply_uid=uid,
        old=old,
        relayed=p.get("relayed") is True,
        mail=p.get("mail") is True,
        lead=p["lead"],
        verified=p.get("verified") is True,
        expected_contact=followup.contact(c),
        expected_match=p.get("alertVersion", ""),
    )


def actions(s, op, p, t, c):
    d, b = s.d, s.view
    target = None
    if op == "inbox":
        return inbox(d, c, b, t)
    if op == "alert":
        return one(d, c, b, p)
    if op == "alert-candidates":
        return [
            dict(row, version=work_flow.version(row)) for row in reply_links.roles(d)
        ]
    if op == "alert-edit":
        change(d, p, t)
    elif op == "alert-clear":
        clear_auto(d, p)
    elif op == "appointment":
        return appointment(d, c, p)
    elif op == "appointment-save":
        target = write_task(d, c, t, p)
    elif op == "appointment-finish":
        followup.finish(d, current(d, p), t)
    else:
        raise ValueError("未知回信操作")
    return dict(target=target, snapshot=s.refresh())
