"""在本机试写求职信、调整个人偏好与批量更新旧稿。JD 中指定的主题和正文优先。"""

import re
import secrets
from copy import deepcopy
from email import policy
from email.parser import BytesParser
from pathlib import Path

import desk
import letters
import redraft
import studio_settings
import style_samples
import work_flow

TRAITS = ("称呼", "结尾", "信件篇幅", "写信偏好")
PREFS = ("优先", "金融机构", "排除", "同邮箱排序")
PARTS = ("动机", "个人经历", "想做的工作")
DEFAULTS = {"称呼": "", "结尾": "", "信件篇幅": "标准", "写信偏好": []}


def visible(c):
    result = {k: c.get(k, DEFAULTS.get(k, "")) for k in TRAITS}
    for k in PREFS:
        value = c.get(k)
        result[k] = value if k == "同邮箱排序" else splitpattern(value)
    return result


def splitpattern(value):
    if not value:
        return []
    if "(?" in value or r"\|" in value or "(" in value:
        return [value]
    return value.split("|")


def field(v, max_chars=160, required=False):
    if (
        not isinstance(v, str)
        or len(v.strip()) > max_chars
        or re.search(r"[\x00-\x1f\x7f]", v)
    ):
        raise ValueError(f"单项限 {max_chars} 字，请去除多余换行或特殊符号")
    if required and not v.strip():
        raise ValueError("请填写对应的关键词")
    return v.strip()


def pattern(x):
    # 新增关键词作为普通文本。允许照原样保留之前在高级设置里提供的表达式。
    return re.escape(x) if re.search(r"[\[\]()*+.^$?{}\\|]", x) else x


def keywords(v, prior):
    if not isinstance(v, list) or len(v) > 160 or not v:
        raise ValueError("请保留至少一个关键词，每类最多 160 项")
    result = []
    for word in v:
        if word in prior:
            token = word
        else:
            token = pattern(field(word, 40, True))
        if token not in result:
            result.append(token)
    return result


def update(c, p):
    studio_settings.match(p, c)
    cfg = deepcopy(c)
    section = p.get("mode")
    data = p.get("data")
    if section not in ("voice", "direction") or not isinstance(data, dict):
        raise ValueError("请选择写信或筛选偏好")
    if section == "voice":
        first = field(data.get("称呼", ""), 50)
        last = field(data.get("结尾", ""), 180)
        flavor = data.get("信件篇幅", "标准")
        if flavor not in ("标准", "精简"):
            raise ValueError("请选择标准或精简")
        cfg.update(称呼=first, 结尾=last, 信件篇幅=flavor)
        items = data.get("写信偏好")
        if not isinstance(items, list) or len(items) > 80:
            raise ValueError("最多设置 80 组经历")
        old = {r["匹配"] for r in c.get("写信偏好", [])}
        rules = []
        for proposal in items:
            if not isinstance(proposal, dict):
                raise ValueError("请核对个人经历")
            text = field(proposal.get("匹配"), 150, True)
            if text not in old:
                words = [x.strip() for x in re.split(r"[,，、;；|]", text) if x.strip()]
                if not words or len(words) > 18:
                    raise ValueError("匹配岗位请填 1 至 18 个关键词")
                text = "|".join(keywords(words, []))
            rule = {k: field(proposal.get(k, ""), 450) for k in PARTS}
            if not any(rule.values()):
                raise ValueError("请至少写一项动机、经历或愿意承担的工作")
            if rule["想做的工作"]:
                rule["想做的工作"] = re.sub(
                    r"^(?:我愿意|愿意)", "", rule["想做的工作"]
                ).rstrip("。！？!?. ")
                if not rule["想做的工作"]:
                    raise ValueError("请补充具体工作内容")
            if any(r["匹配"] == text for r in rules):
                raise ValueError("有相同匹配词，请合并在一组")
            rule["匹配"] = text
            rules.append(rule)
        cfg["写信偏好"] = rules
    else:
        prior = visible(c)
        for k in PREFS[:3]:
            cfg[k] = "|".join(keywords(data.get(k), prior[k]))
        ranking = data.get("同邮箱排序")
        if not isinstance(ranking, list) or len(ranking) > 40:
            raise ValueError("同邮箱偏好请限制在 40 组内")
        if len(ranking) != len(set(ranking)) or any(
            x not in prior["同邮箱排序"] for x in ranking
        ):
            raise ValueError("同邮箱分组已变化，请重新打开")
        if set(ranking) != set(prior["同邮箱排序"]):
            raise ValueError("请保留原有分组，再调整顺序")
        cfg["同邮箱排序"] = ranking
    return cfg


def trial(d, c, p, t):
    cfg = update(c, p)
    raw = p.get("sample")
    if p.get("id"):
        job = work_flow.lookup(d, p["id"])
        raw = job["raw"]
        cfg = desk.source_config(cfg, job["src"])
    else:
        raw = field(raw, 130, True)
    item = letters.analyze(raw, cfg, t.date())
    role = item["role"]
    exact = next(
        (
            r["匹配"]
            for r in cfg.get("写信偏好", [])
            if re.search(r["匹配"], role, re.I)
        ),
        "",
    )
    choice = (
        "排除行业"
        if item["state"] == "排除"
        else "优先岗位"
        if item["score"] >= 100
        else "金融机构"
        if item["score"] >= 70
        else "核对机构"
    )
    matched = {}
    for k in PREFS[:3]:
        matched[k] = [x for x in splitpattern(cfg[k]) if re.search(x, role, re.I)]
    return dict(
        role=role,
        subject=item["subject"],
        body=item["body"],
        filename=item["filename"],
        source=exact,
        addr=item["addr"],
        reason=item["reason"],
        choice=choice,
        matched=matched,
        score=item["score"],
        strict=not item["body"] or cfg["姓名"] not in item["body"],
    )


def samples(files, c):
    def items():
        for path in files[:30]:
            with Path(path).open("rb") as f:
                yield BytesParser(policy=policy.default).parsebytes(f.read(256 * 1024))

    return style_samples.common(items(), c)


def snapshot(s, c):
    d = s.d
    tags = visible(c)
    try:
        fp = d.profile(c)
    except OSError:
        fp = ""
    rows = list(
        d.q("""select id,role,score,profile,state,manual,sent,mid,exists(select 1 from review_work w where w.job_id=j.id) as cached
        from jobs j where state in ('待发','待勘误','备选') order by score desc,id desc""")
    )
    return dict(
        version=studio_settings.version(c),
        data=tags,
        outdated=[r["id"] for r in rows if r["profile"] != fp],
        mutable=[r["id"] for r in rows if redraft.eligible(r) and not r["cached"]],
        sample=next(
            (r["id"] for r in rows if r["state"] == "待发" and r["score"] >= 100),
            rows[0]["id"] if rows else None,
        ),
    )


def dispatch(s, op, p, t, c):
    d = s.d
    if op == "writing-template":
        return snapshot(s, c)
    if op == "writing-trial":
        return trial(d, c, p, t)
    if op == "writing-update":
        updated = update(c, p)
        studio_settings.store(d, c, updated)
        d.log("保存投递方向偏好" if p["mode"] == "direction" else "保存写信偏好")
        return s.refresh()
    if op == "bulk-start":
        ids = p.get("ids")
        if (
            not isinstance(ids, list)
            or not ids
            or len(ids) > 150
            or not all(type(i) is int and i > 0 for i in ids)
        ):
            raise ValueError("每次请选 1 至 150 个岗位")
        studio_settings.match(p, c)
        s.bulk = dict(
            nonce=secrets.token_urlsafe(14),
            pending=list(dict.fromkeys(ids)),
            changes={},
            version=p["version"],
            total=len(set(ids)),
        )
        return dict(nonce=s.bulk["nonce"])
    state = s.bulk
    if not state or p.get("nonce") != state["nonce"]:
        raise ValueError("批量预览已更新，请重新打开")
    if op == "bulk-cancel":
        s.bulk = None
        return True
    studio_settings.match(state, c)
    changes = state["changes"]
    if op == "bulk-slice":
        chunk = state["pending"][:6]
        for choice in redraft.preview(d, chunk):
            if choice:
                changes[choice.before["id"]] = choice
        del state["pending"][: len(chunk)]
        return dict(
            total=state["total"],
            remaining=len(state["pending"]),
            items=[
                dict(
                    id=i,
                    role=item.before["role"],
                    state=item.before["state"],
                    changed=item.changed,
                )
                for i, item in changes.items()
            ],
        )
    if op == "bulk-pair":
        choice = changes.get(p["id"])
        if not choice:
            raise ValueError("这份草稿无可更新项")
        return [
            {k: v[k] for k in work_flow.FIELDS} for v in (choice.before, choice.after)
        ]
    if op == "bulk-apply":
        ids = list(dict.fromkeys(p.get("ids", [])))
        if (
            not ids
            or not set(ids) <= set(changes)
            or state["pending"]
            or p.get("confirmed") is not True
        ):
            raise ValueError("请先预览并选择需要更新的申请")
        updated = redraft.apply(d, [changes[i] for i in ids])
        s.bulk = None
        return dict(changed=updated, snapshot=s.refresh())
    raise ValueError("未识别的写信操作")
