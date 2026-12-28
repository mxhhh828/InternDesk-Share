"""投递进展与渠道表现。采集按入库日，投递后结果按投递日归组。"""

from datetime import timedelta

import outcomes
import work_flow


def slim_case(r):
    return dict(
        id=r.id,
        day=r.day,
        channel=r.channel,
        role=r.role,
        state=r.state,
        priority=r.priority,
        metrics=sorted(r.metrics),
        last=r.last,
        stage=r.stage,
        label=r.label,
        mails=len(r.mails),
        tasks=len(r.tasks),
    )


def summary(d, b, t, p):
    days = p.get("days", 30)
    if days not in (7, 30, 90, 0):
        raise ValueError("请选择有效时段")
    today = t.date().isoformat()
    first = (t.date() - timedelta(days=days - 1)).isoformat() if days else ""
    cases = outcomes.collect(d, b)
    subset = outcomes.select(cases, t, days)
    check = set(b.segments["待勘误"])
    ready = set(b.segments["待发"])
    eligible = [i for ch in b.channels.values() for i in ch.total]
    source_rows = [
        dict(
            id=i,
            date=j["arrived"][:10],
            priority=j["priority"] and j["state"] != "排除",
            check=i in check,
            ready=i in ready,
            channel=j["channel"],
        )
        for i in eligible
        for j in (b.jobs[i],)
        if first <= j["arrived"][:10] <= today
    ]
    return dict(
        cases=[slim_case(r) for r in subset],
        leads=source_rows,
        noDay=sum(1 for r in cases if not r.day),
        noWatch=not b.last_check,
        first=first,
        day=today,
        days=days,
        total=len(cases),
        notes=outcomes.NOTES,
        headings=outcomes.METRICS,
        more=outcomes.MORE,
    )


def record(d, b, p):
    item = next((r for r in outcomes.collect(d, b) if r.id == p.get("id")), None)
    if not item:
        raise ValueError("此岗位尚未完成投递，暂不能登记进展")
    j = work_flow.lookup(d, item.id)
    return dict(
        **slim_case(item),
        choices=outcomes.MARKS,
        subject=j["subject"],
        addr=j["addr"],
        sent=j["sent"],
        records=item.marks,
        replies=[
            {k: a[k] for k in ("uid", "kind", "mail_date", "created", "state")}
            for a in item.mails
        ],
        agenda=[{k: a[k] for k in ("id", "step", "due", "bucket")} for a in item.tasks],
    )


def dispatch(s, op, p, t):
    d = s.d
    if op == "analysis":
        return summary(d, s.view, t, p)
    if op == "result":
        return record(d, s.view, p)
    if op == "result-log":
        outcomes.record(d, p["id"], p["kind"], p["day"], t)
    elif op == "result-undo":
        if p.get("id") != p["item"].get("job_id"):
            raise ValueError("请重新核对申请与进展")
        outcomes.remove(d, p["item"])
    elif op == "result-date":
        outcomes.hand_date(d, p["id"], p["before"], p["day"], t)
    else:
        raise ValueError("不支持的进展操作")
    return s.refresh()
