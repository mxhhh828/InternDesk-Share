"""向原职位追加投递要求。不能借此更换岗位、翻转自动发送开关或清除原有截止限制。"""

import json
import re

import desk
import work_flow as wf

KEEP = (*wf.FIELDS, "manual", "profile", "reason", "due")


def latest(d, row):
    entry = d.q(
        "select a.seq,a.at,a.after_key,s.source origin from jd_changes a left join jd_supplements s on a.seq=s.seq where a.job_id=? order by a.seq desc limit 1",
        (row["id"],),
    ).fetchone()
    if not entry:
        return None
    return dict(
        at=entry["at"],
        source=entry["origin"] or "补充信息",
        seq=entry["seq"],
        canUndo=row["state"] in wf.OPEN_STATE
        and entry["after_key"] == wf.version(row)
        and not wf.saved(d, row["id"]),
    )


def source_text(d, row):
    # 补录不等于信任来源。用户填的地址仍要在最终预览里提示。
    first = d.q(
        "select old_length from jd_changes where job_id=? order by seq limit 1",
        (row["id"],),
    ).fetchone()
    raw = row["raw"] or ""
    return raw[: first[0]] if first else raw


def editable(d, p):
    row = wf.lookup(d, p["id"], p["version"])
    if row["state"] not in wf.OPEN_STATE:
        raise ValueError("只有待核对和备选岗位能补充内容，待发邮件请先取回。")
    draft = wf.saved(d, row["id"])
    if (
        (draft["updated"] if draft else "") != p.get("at", "")
        or draft
        and draft["base"] != p["version"]
    ):
        raise ValueError("暂存内容有变化，请先检查并保存现有草稿。")
    return row, draft


def combine(row, p):
    extra = p.get("text")
    if not isinstance(extra, str) or not extra.strip():
        raise ValueError("请粘贴同一岗位的补充要求。")
    extra = extra.strip().replace("\r\n", "\n").replace("\r", "\n")
    if re.search(r"[\x00-\x08\x0b-\x1f]", extra):
        raise ValueError("补充文字中有异常字符，请重新粘贴纯文本。")
    if len(extra) > 12000 or len(extra) + len(row["raw"]) + 20 > 40000:
        raise ValueError("补充文字过长，请只保留发生变动的段落。")
    if (
        re.sub(r"\s+", "", extra).casefold()
        in re.sub(r"\s+", "", row["raw"]).casefold()
    ):
        raise ValueError("原文已包含这段信息，保留现有记录。")
    if len(list(desk.split_jobs(extra))) > 1 or re.search(
        r"(?m)^\s*(?:-{3,}|={3,})\s*$", extra
    ):
        raise ValueError("似乎有多份岗位，请单独补充当前这一份。")
    return row["raw"] + "\n\n【补充信息】\n" + extra


def preview(d, c, t, p):
    row, draft = editable(d, p)
    full = combine(row, p)
    proposed = desk.analyze(full, desk.source_config(c, row["src"]), t.date())
    saved = (
        wf.values(json.loads(draft["content"]))
        if draft
        else {k: row[k] for k in wf.FIELDS}
    )
    new = wf.values(proposed)
    if proposed["role"] != row["role"]:
        # 抬头沿用录入时识别出的招聘主体，补充只影响资料及申请字段。
        if desk.compact(proposed["role"]) != desk.compact(row["role"]):
            raise ValueError(
                "补充后识别到另一份岗位。请只补充本岗的要求，新职位单独导入。"
            )
    if proposed["state"] == "排除":
        raise ValueError(
            "补充后识别为排除行业，已保留原文，请检查是否为同一机构的岗位。"
        )
    due = proposed.get("due") or row["due"] or ""
    if row["due"] and row["due"] != "?" and (not due or due == "?" or row["due"] < due):
        due = row["due"]
    # 明确改过的字段、非空地址和模板冲突都不自动替换。
    changed = [k for k in wf.FIELDS if saved[k] != new[k]]
    chosen = [
        k
        for k in changed
        if not saved[k]
        and new[k]
        or (
            not row["manual"]
            and saved[k] == row[k]
            and k != "addr"
            and new[k]
            and "待填" not in new[k]
            and not re.search("模板|格式|多个岗位|缺少", proposed["reason"])
        )
    ]
    profile = d.profile(c)
    reason = proposed["reason"]
    token = wf.version(
        dict(
            id=row["id"],
            version=p["version"],
            before=saved,
            at=p.get("at", ""),
            proposed=new,
            due=due,
            raw=full,
            profile=profile,
            reason=reason,
        )
    )
    return dict(
        saved=saved,
        new=new,
        changed=changed,
        chosen=chosen,
        due=due,
        reason=reason,
        token=token,
        previousDue=row["due"] or "",
        paired=bool(desk.carbon_copy(full)),
    )


def restore(d, row, draft, p):
    entry = d.q(
        "select * from jd_changes where job_id=? order by seq desc limit 1",
        (row["id"],),
    ).fetchone()
    if (
        not entry
        or entry["seq"] != p.get("seq")
        or draft
        or entry["after_key"] != wf.version(row)
    ):
        raise ValueError("岗位或草稿已有变化，不能直接撤销。现有内容已保留。")
    prior = json.loads(entry["prior"])
    if set(prior) != set(KEEP) or not 0 < entry["old_length"] < len(row["raw"]):
        raise ValueError("缺少原来的记录，不能撤销。")
    old = row["raw"][: entry["old_length"]]
    d.q(
        "update jobs set raw=?," + ",".join(k + "=?" for k in KEEP) + " where id=?",
        (old, *[prior[k] for k in KEEP], row["id"]),
    )
    if entry["draft"]:
        before = json.loads(entry["draft"])
        if wf.version(wf.lookup(d, row["id"])) != before["base"]:
            raise ValueError("原有暂存版本发生变化，无法完整恢复。")
        d.q(
            "insert into review_work values(?,?,?,?)",
            (row["id"], before["base"], before["content"], before["updated"]),
        )
    d.q("delete from jd_changes where seq=?", (entry["seq"],))
    d.q("delete from jd_supplements where seq=?", (entry["seq"],))


def apply(d, row, draft, c, t, p, *, source="核对页补充", bound=False):
    result = preview(d, c, t, p)
    selected = p.get("use", [])
    if not isinstance(selected, list) or not all(
        isinstance(k, str) and k in result["changed"] for k in selected
    ):
        raise ValueError("请选择预览里列出的字段。")
    if result["token"] != p.get("token") or desk.config(d.root) != c:
        raise ValueError("预览已变化，请再次核对。")
    mail = {k: result["new" if k in selected else "saved"][k] for k in wf.FIELDS}
    previous = json.dumps({k: row[k] for k in KEEP}, ensure_ascii=False)
    cache = json.dumps(dict(draft), ensure_ascii=False) if draft else ""
    wf.forget(d, row["id"], p.get("at", ""))
    full = combine(row, p)
    caution = result["reason"] or "请核对新增要求和收件地址"
    # 保留原始 uid、来源、状态、发布时间和评分。重抓原文时仍可去重。
    d.q(
        "update jobs set raw=?,addr=?,subject=?,filename=?,body=?,due=?,manual=1,reason=? where id=?",
        (
            full,
            *[mail[k] for k in wf.FIELDS],
            result["due"],
            "已补充原文 · " + caution,
            row["id"],
        ),
    )
    after = wf.version(wf.lookup(d, row["id"]))
    record = d.q(
        "insert into jd_changes(job_id,at,old_length,prior,draft,after_key) values(?,?,?,?,?,?)",
        (row["id"], wf.stamp(t), len(row["raw"]), previous, cache, after),
    )
    body = re.sub(r"\s+", "", p["text"]).lower()
    signature = desk.key(body)
    detailed = bool(
        len(body) >= 45
        and re.search(
            r"主要任务|岗位说明|任职|职责|实习内容|工作内容|主要工作|负责|职位描述|岗位描述|requirements|responsibilities",
            body,
        )
    )
    if bound and (
        wf.supplement_id(d, signature)
        or d.q("select id from jobs where uid=?", (signature,)).fetchone()
    ):
        raise ValueError("这份原文已登记，请刷新后查看。")
    d.q(
        "insert into jd_supplements values(?,?,?,?,?,?)",
        (record.lastrowid, row["id"], signature, source, int(detailed), int(bound)),
    )


def change(d, c, t, p, undo=False):
    with d.lock():
        d.q("begin immediate")
        try:
            row, draft = editable(d, p)
            if undo:
                restore(d, row, draft, p)
            else:
                apply(d, row, draft, c, t, p)
            wf.event(d, row["id"], "撤销补充" if undo else "补充原文", t)
            d.q("commit")
        except BaseException:
            d.q("rollback")
            raise
