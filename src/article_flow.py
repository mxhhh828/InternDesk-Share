"""把每次补充文章和实际入库记录连起来，连同失败后的手动补录一起提交。"""

from __future__ import annotations

import re
from collections import defaultdict

import intake
import public_urls
import source_watch
import web_limits
import work_flow as wf
from letters import key, split_jobs

# 与 articles 一样只保留在本机。不把私人链接写入迁移包的附加表。
SCHEMA = """
create table if not exists article_jobs (
 source_key text not null, job_id integer not null, origin text not null,
 primary key (source_key,job_id)
);
create index if not exists source_exact_jobs on jobs(src);
"""


def get(d, article, required=True):
    if not isinstance(article, dict) or type(article.get("id")) is not int:
        raise ValueError("请从原文章记录补录。")
    row = d.q("select rowid,* from articles where rowid=?", (article["id"],)).fetchone()
    if not row or wf.version(row) != article.get("version"):
        raise ValueError("这篇文章的读取状态刚有变化，请刷新再试。")
    if required and row["state"] == "完成":
        raise ValueError("这篇文章已读取，请直接查看结果。")
    return row


def context(d, c, article, parts):
    row = get(d, article)
    target = row["url"]
    if not public_urls.public_link(target) or public_urls.private_feed(target, c):
        raise ValueError("此链接不适合写入岗位来源，请直接手动添加岗位。")
    if any(
        is_url or len(re.sub(r"https?://\S+", "", raw).strip()) < 12
        for is_url, raw in parts
    ):
        raise ValueError("请补充该文章的实际职位文字或截图，不要只填链接。")
    return target, "手动补录文章，请核实邮件、时效与内容", intake.identify(target)


def finish(d, url, ids, origin, *, partial=""):
    if not ids:
        raise ValueError("未找到可关联的岗位，请粘贴正文。")
    d.q(
        "update articles set state=?,retry=0 where url=?",
        ("待补录" if partial else "完成", url),
    )
    if partial:
        d.issue(url, partial)
    else:
        d.issue(url)
    for uid in set(ids):
        d.q(
            "insert or replace into article_jobs values(?,?,?)", (key(url), uid, origin)
        )


def manual(d, article, target, info):
    row = get(d, article)
    if (
        row["url"] != target
        or not info
        or any(x.get("link") or not x.get("id") for x in info)
    ):
        raise ValueError("补录与原文章不一致，请检查后重新预览。")
    finish(d, target, [x["id"] for x in info], "补录")


def store(d, c, job, raw, *, partial=""):
    url = job["url"]
    d.q("begin immediate")
    try:
        current = d.q("select * from articles where url=?", (url,)).fetchone()
        if not current or dict(current) != dict(job) or current["state"] == "完成":
            d.q("rollback")
            return False
        d._add(raw, url, "公开文章，请核对时间、机构和邮箱", c)
        ids = []
        for portion in split_jobs(raw):
            fingerprint = key(re.sub(r"\s+", "", portion[:40000]).lower())
            uid = wf.supplement_id(d, fingerprint)
            if not uid:
                match = d.q(
                    "select id from jobs where uid=?", (fingerprint,)
                ).fetchone()
                uid = match[0] if match else None
            if uid:
                ids.append(uid)
        finish(d, url, ids, "读取", partial=partial)
        d.q("commit")
        return True
    except BaseException:
        d.q("rollback")
        raise


def entries(d, c, *, wechat_only=False):
    if wechat_only:
        # 未解决的文章始终在前，其他网站和已读文章都不能挤掉待办。
        records = list(
            d.q("""
            select a.rowid,a.*,i.detail as problem
            from articles a left join issues i on i.target=a.url
            where a.url like 'https://mp.weixin.qq.com/%'
            and ((a.state<>'完成' and coalesce(i.handled,0)=0)
              or a.rowid in (
                select rowid from articles
                where url like 'https://mp.weixin.qq.com/%' and state='完成'
                order by rowid desc limit 200
              ))
            order by (a.state='完成'),a.rowid desc
        """)
        )
    else:
        records = list(
            d.q("select rowid,* from articles order by rowid desc limit 200")
        )
    links = defaultdict(dict)
    if records:
        for row in d.q("""select aj.source_key,j.id,j.role,j.state,j.score,aj.origin
                      from article_jobs aj join jobs j on j.id=aj.job_id order by j.id"""):
            links[row[0]][row[1]] = row
    out = []
    for record in records:
        # 版本校验只包含 articles 本身，与 get() 读取的列完全一致。
        r = dict(record)
        problem = r.pop("problem", "")
        url = r["url"]
        ids = links[key(url)]
        if not ids and r["state"] == "完成":
            for match in d.q(
                "select '',id,role,state,score,'读取' from jobs where src=? order by id",
                (url,),
            ):
                ids[match[1]] = match
        detail = sorted(
            ids.values(),
            key=lambda x: (x[3] != "待勘误", x[3] in ("排除", "重复"), -x[4], x[1]),
        )
        ready = r["state"] == "完成"
        safe = public_urls.public_link(url) and not public_urls.private_feed(url, c)
        out.append(
            dict(
                id=r["rowid"],
                at=r["added"],
                source=public_urls.caption(url, c),
                state=r["state"],
                attempts=r["attempts"],
                open=safe,
                version=wf.version(r),
                manual=any(x[5] == "补录" for x in detail),
                first=detail[0][2] if detail else "",
                ids=[x[1] for x in detail],
                priority=sum(
                    x[4] >= 100 and x[3] not in ("排除", "重复") for x in detail
                ),
                todo=sum(x[3] == "待勘误" for x in detail),
                fillable=not ready and safe,
            )
        )
        if wechat_only:
            src = r["source"] or ""
            retry = r["retry"] if r["state"] == "待采集" else 0
            out[-1].update(
                via=src
                if src.startswith(("微信通知 · ", "微信独立窗口 · ", "微信主窗口 · ", "公众号阅读器 · "))
                or src == "微信粘贴"
                else "公众号链接",
                error=source_watch.clean_diagnostic(problem or "") if not ready else "",
                retryAt=web_limits.label(retry) if retry else "",
            )
    return out


def related(d, c, job):
    known = {
        x[0]: x[1]
        for x in d.q(
            "select source_key,origin from article_jobs where job_id=?", (job["id"],)
        )
    }
    if not known:
        return []
    items = []
    for row in d.q(
        "select rowid,url,added from articles where state in ('完成','待补录') order by rowid desc"
    ):
        url = row["url"]
        origin = known.get(key(url))
        if (
            not origin
            or url == job["src"]
            or not public_urls.public_link(url)
            or public_urls.private_feed(url, c)
        ):
            continue
        items.append(
            dict(
                id=row["rowid"],
                at=row["added"],
                source=public_urls.display(url),
                origin=origin,
            )
        )
    return items
