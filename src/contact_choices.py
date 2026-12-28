"""按主收件人比较候选岗位。收起/恢复只在自动草稿与备选之间流转，不会放行申请。"""

import re
from collections import defaultdict

import closing_time
import post

PENDING = ("待发", "待勘误", "备选")
HISTORY = ("已投", "已手投", "待核实", "发送中")
FOLD = re.compile(r"^同组收起，优先看 #\d+ · ")


def primary(value):
    addr = post.recipients(value or "")[0]
    return addr if post.valid(addr) else ""


def masked(addr):
    if not addr or "@" not in addr:
        return "未明确"
    name, domain = addr.split("@", 1)
    return name[:2] + "…@" + domain


def rank(row):
    return (
        -row["score"],
        row["due"] if row["due"] and row["due"] != "?" else "9999",
        row["id"],
    )


def grouped(jobs):
    choices = defaultdict(list)
    for rec in jobs:
        if rec["state"] not in PENDING or rec["lane"] == "已过期":
            continue
        addr = rec.get("primary", "")
        if addr:
            choices[addr].append(rec)
    result = [
        (a, sorted(items, key=rank)) for a, items in choices.items() if len(items) > 1
    ]
    result.sort(
        key=lambda x: (
            -sum(j["state"] == "待勘误" for j in x[1]),
            -len(x[1]),
            -x[1][0]["score"],
            x[0],
        )
    )
    return {a: tuple(j["id"] for j in records) for a, records in result}


def lookup(d, addr, exclude=0):
    """不在工作台公开历史主题。只统计重合的目标地址和需先核实的发送。"""
    current = set()
    uncertain = set()
    queued = set()
    history = set()
    for target in set(post.recipients(addr)):
        if not post.valid(target):
            continue
        for j in d.q(
            """select id,state from jobs where id<>? and state in ('待发','已手投','已投','发送中','待核实')
                and (lower(addr)=? or instr(','||lower(addr)||',',','||?||',')>0)""",
            (exclude, target, target),
        ):
            if j["state"] == "待发":
                queued.add(j["id"])
            elif j["state"] in ("发送中", "待核实"):
                uncertain.add(j["id"])
            else:
                current.add(j["id"])
        for h in d.q(
            "select mid from history where lower(addr)=? or instr(','||lower(addr)||',',','||?||',')>0",
            (target, target),
        ):
            history.add(h[0])
    return {
        "已投": len(current),
        "未决": len(uncertain),
        "历史": len(history),
        "待发": sorted(queued),
    }


def note(rec):
    details = []
    if rec["未决"]:
        details.append(f"有 {rec['未决']} 份正在发送或结果未明，请先查已发送")
    if rec["已投"]:
        details.append(f"有 {rec['已投']} 份本机已投或已手投")
    if rec["历史"]:
        details.append(f"已发送记录命中 {rec['历史']} 封")
    if rec["待发"]:
        details.append("待发 " + "、".join("#" + str(i) for i in rec["待发"][:5]))
    return "  ·  ".join(details)


def details(d, addr, ids):
    wanted = set(ids)
    return {
        j["id"]: j
        for j in d.q(
            """select * from jobs where lower(addr)=? or lower(substr(addr,1,instr(addr,',')-1))=?""",
            (addr, addr),
        )
        if j["id"] in wanted and j["state"] in PENDING
    }


def eligible(rows, chosen, undo=False):
    if undo:
        return [
            r
            for r in rows.values()
            if not r["manual"] and r["state"] == "备选" and FOLD.match(r["reason"])
        ]
    if chosen not in rows or rows[chosen]["state"] not in ("待发", "待勘误"):
        return []
    return [
        r
        for k, r in rows.items()
        if k != chosen and r["state"] == "待勘误" and not r["manual"]
    ]


def change(d, addr, expected, chosen, now, undo=False):
    """按可见快照校验所有涉及的草稿。在写锁内重复检查，绝不改变待发、发送中、已投或人工核对状态。"""
    with d.lock():
        d.q("begin immediate")
        try:
            rows = details(d, addr, expected.keys())
            if rows != expected or not addr or not post.valid(addr):
                raise ValueError("同组内容已变化，请刷新再选择")
            affected = eligible(rows, chosen, undo)
            if not affected:
                raise ValueError("当前没有可操作的自动草稿")
            if not undo:
                cut = closing_time.for_job(rows[chosen])
                reason = closing_time.hold_reason(cut, now, True)
                if reason:
                    raise ValueError(reason)
            for rec in affected:
                state = "待勘误" if undo else "备选"
                reason = (
                    FOLD.sub("", rec["reason"], count=1)
                    if undo
                    else f"同组收起，优先看 #{chosen} · " + rec["reason"]
                )
                d.q(
                    "update jobs set state=?,reason=? where id=?",
                    (state, reason, rec["id"]),
                )
            d.log(
                ("恢复同组待勘误" if undo else f"保留 #{chosen}，同组转备选")
                + f" {len(affected)} 份"
            )
            d.q("commit")
            return len(affected)
        except BaseException:
            d.q("rollback")
            raise
