"""粘贴 JD、中转文件的离线提取与入库前预览。提取与预览不读取互联网。"""

import base64
import re
import secrets
import tempfile
from pathlib import Path

import application_links
import article_flow
import chat_export
import desk
import intake
import jd_matches
import public_urls
import sources
import studio_terms
import wechat_articles
import work_flow as wf
from letters import key, split_jobs

EXTENSIONS = (
    ".txt",
    ".md",
    ".url",
    ".png",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".pdf",
    ".eml",
    ".html",
    ".htm",
    ".docx",
    ".xlsx",
    ".csv",
    ".tsv",
    ".json",
    ".jsonl",
)
LIMIT = 155000


def extract(p, when, age):
    name = str(p["name"])
    ext = Path(name).suffix.lower()
    if ext not in EXTENSIONS:
        raise ValueError("暂不支持这种文件，可以改用文字或截图。")
    data = base64.b64decode(p["content"], validate=True)
    if not data or len(data) > sources.MAX:
        raise ValueError("文件为空或超过 5 MB，请拆开后再导入")
    if ext in (".csv", ".tsv", ".json", ".jsonl"):
        notes = []
        entries = list(
            chat_export.batches(sources.decode(data), ext, when.date(), age, notes)
        )
        recent = [x for _, err, x in entries if not err]
        skipped = len(entries) - len(recent)
        if not recent:
            raise ValueError(
                "没有可直接读取的近期职位。请把原文件放在补充目录，以便保留历史消息。"
            )
        text = "\n---\n".join(recent)
        note = "群聊记录。" + (
            f"未带入 {skipped} 条日期过早或不完整的消息。" if skipped else ""
        )
        if notes:
            note += "；".join(notes)[:160]
    else:
        with tempfile.TemporaryDirectory(prefix="InternDesk-") as temp:
            path = Path(temp) / ("input" + ext)
            path.write_bytes(data)
            text, note = sources.read_file(path, desk.ASSETS, defer=True)
    if len(text) > LIMIT:
        raise ValueError("全文较长，请放在补充 JD 目录，程序会分批提取")
    if not text.strip():
        raise ValueError("未识别到正文，请换清晰截图或粘贴文字")
    return dict(text=text.strip(), note=note, source=ext)


def split(text):
    if not isinstance(text, str) or not text.strip() or len(text) > LIMIT:
        raise ValueError("请粘贴岗位原文，单次最多 15.5 万字")
    parts = []
    for piece in re.split(r"(?m)^[ \t]*(?:---+|===+|###+)[ \t]*$", text):
        lines = [x.strip() for x in piece.splitlines() if x.strip()]
        if lines and all(re.fullmatch(r"https?://\S+", x, re.I) for x in lines):
            for link in lines:
                link = wechat_articles.article_url(link) or link
                if not public_urls.public_link(link):
                    raise ValueError(
                        "链接需为不含访问令牌的公开 HTTPS 页面，可以直接粘贴正文。"
                    )
                parts.append((True, link))
            continue
        if wechat_articles.links_only(piece):
            entries = wechat_articles.links(piece, limit=101)
            if entries:
                parts.extend((True, u) for u in entries)
                continue
        parts.extend((False, raw) for raw in split_jobs(piece) if raw.strip())
    if not parts or len(parts) > 100:
        raise ValueError("每次可预览 1 至 100 条，更多岗位请放入补充 JD 目录。")
    if any(len(x) > 40000 for link, x in parts if not link):
        raise ValueError("有一条正文超过四万字，请按岗位在单独一行写 --- 分段")
    return parts


class Inbox:
    def __init__(self):
        self.batch = None
        self.article = None

    def preview(self, d, c, p):
        self.batch = None
        self.article = p.get("article")
        self.wechat = p.get("wechat") is True
        parts = split(p["text"])
        held = bool(p.get("held"))
        reason = "文件与截图提取，请核对邮箱和格式" if held else ""
        channel = intake.MANUAL if not held else intake.DROP
        src = "手动补充" if not held else "文件预览导入"
        if self.wechat:
            channel = intake.WX_PASTE
            src = "微信粘贴"
            reason = "微信转发，请核对邮箱、时间和格式" if not held else reason
        if self.article is not None:
            src, reason, channel = article_flow.context(d, c, self.article, parts)
        return self.stage(d, c, parts, src, reason, channel, {})

    def stage(self, d, c, parts, src, reason, channel, decisions):
        trial = inspect(d, c, parts, src, reason, channel, False, choices=decisions)
        nonce = secrets.token_urlsafe(12)
        self.batch = (
            nonce,
            parts,
            src,
            reason,
            channel,
            d.profile(c),
            trial,
            decisions,
        )
        return dict(items=trial, nonce=nonce)

    def revise(self, d, c, p, op):
        if not self.batch or p.get("nonce") != self.batch[0]:
            raise ValueError("本次导入已结束，请重新预览。")
        _, parts, src, reason, channel, profile, trial, choices = self.batch
        i = p.get("index")
        if type(i) is not int or not 0 <= i < len(trial) or profile != d.profile(c):
            raise ValueError("本次导入有变化，请重新预览。")
        changes = dict(choices)
        if op == "intake-unlink":
            changes.pop(i, None)
        elif op == "intake-distinct":
            if not trial[i].get("candidates"):
                raise ValueError("该条没有待区分的岗位。")
            changes[i] = dict(separate=True)
        else:
            uid = p.get("id")
            if type(uid) is not int or not any(
                uid == x["id"] for x in trial[i].get("candidates", [])
            ):
                raise ValueError("请选择列表中的原岗位。")
            match = jd_matches.details(d, c, desk.now(), parts[i][1], uid)
            if op == "intake-match":
                match.pop("request")
                return match
            if op != "intake-link" or match["delta"]["token"] != p.get("token"):
                raise ValueError("差异预览有变化，请重新核对。")
            changes[i] = dict(
                request=dict(match["request"], token=p["token"], use=p.get("use"))
            )
        return self.stage(d, c, parts, src, reason, channel, changes)

    def commit(self, d, c, p):
        if not self.batch or p.get("nonce") != self.batch[0]:
            raise ValueError("预览已经过期，请重新识别")
        _, parts, src, reason, channel, profile, trial, choices = self.batch
        if any(
            item.get("candidates") and i not in choices for i, item in enumerate(trial)
        ):
            raise ValueError("请先区分可能相同的岗位，再确认导入。")
        self.batch = None
        if profile != d.profile(c):
            raise ValueError("个人资料已变化，请重新预览")
        with d.lock():
            if desk.config(d.root) != c:
                raise ValueError("设置刚有改动，请重新预览")
            return inspect(
                d, c, parts, src, reason, channel, True, trial, choices, self.article
            )


def inspect(
    d, c, parts, src, reason, channel, commit, previous=None, choices=None, article=None
):
    info = []
    known = set()
    choices = choices or {}
    t = desk.now()
    d.q("begin immediate")
    try:
        pool = jd_matches.index(d, t)
        joined = set()
        pending = {url for (url,) in d.q("select url from articles")}
        for i, (link, raw) in enumerate(parts):
            if link:
                if public_urls.private_feed(raw, c):
                    raise ValueError("私人订阅请在采集渠道中添加")
                existed = raw in pending
                d.q(
                    "insert or ignore into articles(url,source,added) values(?,?,?)",
                    (raw, src, desk.stamp()),
                )
                info.append(
                    dict(
                        role=public_urls.display(raw),
                        state="文章已登记" if existed else "待采集",
                        id=None,
                        exists=existed,
                        addr="",
                        priority=False,
                        link=True,
                    )
                )
                pending.add(raw)
                continue
            sig = key(re.sub(r"\s+", "", raw).lower())
            selection = choices.get(i, {})
            if selection.get("request"):
                job_id = jd_matches.apply(d, c, t, selection, raw, src)
                if job_id in joined:
                    raise ValueError("一个岗位每批只补充一次，请先合并文字。")
                joined.add(job_id)
                info.append(dict(id=job_id, exists=False, link=False, merged=True))
                continue
            linked = wf.supplement_id(d, sig)
            if linked:
                info.append(dict(id=linked, exists=True, link=False))
                continue
            row = d.q(
                "select id,state,profile from jobs where uid=?", (sig,)
            ).fetchone()
            d._add(raw, src, reason, c, tracking=channel)
            job = d.q(
                "select id,state,role,addr,score from jobs where uid=?", (sig,)
            ).fetchone()
            if (not job or job["state"] == "历史群消息") and (
                linked := application_links.lookup(d, sig)
            ):
                info.append(dict(id=linked, exists=True, link=False, sameOpening=True))
            elif job:
                old = bool(row and row["state"] == job["state"])
                info.append(dict(id=job["id"], exists=old or sig in known, link=False))
                known.add(sig)
            else:
                links = sources.article_links(raw)
                if links:
                    info.append(
                        dict(
                            role="正文中的公开招聘链接",
                            state="待采集" if set(links) - pending else "文章已登记",
                            id=None,
                            addr="",
                            exists=not bool(set(links) - pending),
                            priority=False,
                            link=True,
                        )
                    )
                    pending.update(links)
                    continue
                raise ValueError("未识别出独立岗位，请按机构和岗位标题分段后重试")
        for i, item in enumerate(info):
            if item["link"]:
                continue
            rec = d.q(
                "select id,role,addr,score,state,reason,raw,created,src from jobs where id=?",
                (item["id"],),
            ).fetchone()
            timing = studio_terms.describe(d, c, rec, t.date())
            item.update(
                role=rec["role"],
                state=rec["state"],
                addr=rec["addr"],
                priority=rec["score"] >= 100,
                reason=studio_terms.live_note(rec["reason"], timing)
                if rec["state"] in studio_terms.SCOPE
                else rec["reason"],
                arrival=timing,
            )
            if item.get("merged") or item["exists"] or rec["state"] in ("排除", "重复"):
                continue
            suggestions = jd_matches.suggest(pool, rec["role"], parts[i][1], t.date())
            possible = [x for x in suggestions if x["id"] not in joined]
            if possible:
                item.update(
                    candidates=possible,
                    separate=bool(choices.get(i, {}).get("separate")),
                )
        if commit:
            if (
                not previous
                or len(previous) != len(info)
                or any(
                    any(
                        a.get(k) != b.get(k)
                        for k in (
                            "role",
                            "addr",
                            "state",
                            "exists",
                            "priority",
                            "reason",
                            "merged",
                            "sameOpening",
                            "candidates",
                            "separate",
                        )
                    )
                    for a, b in zip(previous, info)
                )
            ):
                raise ValueError("这批岗位的状态刚有变化，请重新预览。没有写入新岗位。")
            if article is not None:
                article_flow.manual(d, article, src, info)
            d.q("commit")
        else:
            d.q("rollback")
        return info
    except BaseException:
        d.q("rollback")
        raise
