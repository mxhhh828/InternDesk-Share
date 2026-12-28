"""批量更新未人工修改的草稿。预览不写库，提交时核对快照并统一回到待勘误。"""

from dataclasses import dataclass

import letters
from desk import config, now, source_config

ALLOWED = ("待发", "待勘误", "备选")


@dataclass(frozen=True)
class Change:
    before: dict
    after: dict
    changed: tuple
    profile: str
    date: str


def eligible(j):
    return j["state"] in ALLOWED and not j["manual"] and not j["sent"] and not j["mid"]


def preview(d, ids):
    """每次迭代最多处理一条，界面可在两条间让出事件循环。"""
    c = config(d.root)
    fp = d.profile(c)
    day = now().date()
    for job_id in dict.fromkeys(ids):
        record = d.q("select * from jobs where id=?", (job_id,)).fetchone()
        if (
            not record
            or not eligible(record)
            or d.q("select 1 from review_work where job_id=?", (job_id,)).fetchone()
        ):
            yield None
            continue
        old = dict(record)
        proposal = letters.analyze(old["raw"], source_config(c, old["src"]), day)
        if (
            proposal["state"] == "排除"
            or proposal["addr"] != old["addr"]
            or proposal["role"] != old["role"]
            or proposal["due"] != old["due"]
        ):
            # 若变更了收件人、时效或岗位识别，必须逐条核对。
            yield None
            continue
        changes = tuple(
            name
            for key, name in (
                ("subject", "标题"),
                ("filename", "附件名"),
                ("body", "正文"),
            )
            if old[key] != proposal[key]
        )
        if not changes and old["profile"] == fp:
            yield None
            continue
        yield Change(old, proposal, changes or ("资料或 PDF",), fp, day.isoformat())


def apply(d, changes):
    chosen = list(changes)
    if not chosen:
        return 0
    with d.lock():
        current = config(d.root)
        fp = d.profile(current)
        today = now().date().isoformat()
        d.q("begin immediate")
        try:
            for p in chosen:
                before = p.before
                row = d.q("select * from jobs where id=?", (before["id"],)).fetchone()
                if p.profile != fp or p.date != today:
                    raise ValueError("资料、PDF 或日期已变化。本轮未写入，请重新预览。")
                if (
                    not row
                    or not eligible(row)
                    or dict(row) != before
                    or d.q(
                        "select 1 from review_work where job_id=?", (before["id"],)
                    ).fetchone()
                ):
                    raise ValueError(
                        f"申请 #{before['id']} 的状态或文字已变化。本轮未写入，请重新预览。"
                    )
                a = p.after
                notes = "批量重写，需核对"
                if a["reason"]:
                    notes += "。" + a["reason"]
                old_reason = before["reason"] or ""
                if (
                    old_reason
                    and not old_reason.startswith("批量重写")
                    and old_reason != a["reason"]
                ):
                    notes += "。此前提示：" + old_reason[:140]
                d.q(
                    """update jobs set subject=?,filename=?,body=?,profile=?,score=?,state='待勘误',reason=?
                    where id=?""",
                    (
                        a["subject"],
                        a["filename"],
                        a["body"],
                        fp,
                        a["score"],
                        notes,
                        before["id"],
                    ),
                )
            if config(d.root) != current or d.profile(current) != fp:
                raise ValueError("保存过程中设置或 PDF 变动。本轮未写入。")
            d.log(f"按已保存的资料批量重写 {len(chosen)} 条，全部转入待勘误")
            d.q("commit")
        except BaseException:
            d.q("rollback")
            raise
    return len(chosen)
