"""Local source evidence for a reviewer. Never merge differing recipients."""

import difflib
import re
import unicodedata
import letters
import seasons
import wx_entries


def stable(text):
    cleaned = unicodedata.normalize("NFKC", text).casefold()
    paragraphs = [
        re.sub(r"(?:[a-z0-9%+_.-]+@[a-z0-9.-]+|[^\w])", "", v)
        for v in cleaned.splitlines()
        if not wx_entries._DATE.fullmatch(v)
    ]
    return "".join(paragraphs)[:2400]


def mails(raw):
    return list(
        dict.fromkeys(v.lower() for v in re.findall(letters.MAIL, raw, re.ASCII))
    )[:12]


def summary(d, row):
    history = wx_entries.traces(d, row["id"])
    stamp = history[0] if history else {}
    return dict(
        id=row["id"],
        state=row["state"],
        raw=row["raw"],
        contacts=mails(row["raw"]),
        role=row["role"],
        channel=stamp.get("name", ""),
        day=stamp.get("observed", ""),
        time=row["created"],
    )


def compare(d, j, today):
    """A common title and very similar duties justify a warning, never a merge."""
    if not j["role"] or not wx_entries.traces(d, j["id"]):
        return []
    seed = stable(j["raw"])
    if len(seed) < 90:
        return []
    dest = set(mails(j["raw"]))
    out = []
    for r in d.q(
        """select j.* from jobs j where j.id<>? and j.role=? and j.state not in
        ('重复','排除','历史群消息') and exists (select 1 from wx_entry_sources w where w.job_id=j.id)
        order by case when j.state in ('已投','已手投','需核实','待发','发送中') then 0 else 1 end,
        j.id desc limit 100""",
        (j["id"], j["role"]),
    ):
        if set(mails(r["raw"])) == dest:
            continue
        candidate = stable(r["raw"])
        if min(len(seed), len(candidate)) < 90 or abs(
            len(candidate) - len(seed)
        ) > 0.25 * len(seed):
            continue
        match = difflib.SequenceMatcher(None, seed, candidate, autojunk=False)
        if match.quick_ratio() < 0.86 or match.ratio() < 0.86:
            continue
        if seasons.distinct(r, j["raw"], today):
            continue
        out.append(summary(d, r))
        if len(out) >= 4:
            break
    return [summary(d, j), *out] if out else []


def tip(rows):
    if not rows:
        return ""
    active = any(
        x["state"] in ("待发", "已投", "已手投", "发送中", "需核实") for x in rows[1:]
    )
    if active:
        return "疑似同岗已有投递记录或正在队列中，请核对收件人，避免重复申请"
    return "疑似同岗有不同收件人，请对照招聘原文确认邮箱"
