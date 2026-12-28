"""Independent, read-only WeChat collection lane and its dashboard."""

from __future__ import annotations

import json

import article_flow
import catalog
import intake
import source_watch
import web_limits
import wechat_articles


def is_source(source):
    return (
        source.get("wechat") is True
        or intake.host(source.get("url", "")) == "mp.weixin.qq.com"
    )


def subscribe(d, c, p):
    import studio_settings

    url = str(p.get("url", "")).strip()
    if wechat_articles.article_url(url):
        raise ValueError("这是一篇文章。请用「粘贴微信内容」收取原文。")
    album = wechat_articles.album_url(url)
    if not album and intake.host(url) == "mp.weixin.qq.com":
        raise ValueError("请复制公开合集地址，或把单篇文章链接粘贴到收件台。")
    if not album and not url.startswith("https://"):
        raise ValueError("请输入公开合集或已获授权的 HTTPS 订阅地址。")
    return studio_settings.source_editor(
        d,
        c,
        {
            "action": "new",
            "version": p.get("version"),
            "wechat": True,
            "mode": "列表" if album else "订阅",
            "url": album or url,
            "name": str(p.get("name", "")).strip(),
        },
    )


def update_reading(d, ref, at, count, added):
    d.value("wx/read/" + ref.channel, json.dumps(dict(at=at, read=count, added=added)))


def summary(d, c, b):
    sources = [s for s in c["来源"] if is_source(s)]
    feeds = [catalog.channel(s) for s in sources]
    windows = c["独立群窗口名单"] if c.get("独立群窗口") else []
    notices = c["微信通知名单"] if c.get("读取系统通知") else []
    selected = [intake.group(n).channel for n in windows] + [
        intake.group(n, True).channel for n in notices
    ]
    if c["群聊导出目录"]:
        selected.append(intake.GROUP.channel)
    keys = {
        intake.WECHAT.channel,
        intake.GROUP.channel,
        intake.WX_PASTE.channel,
        *feeds,
        *selected,
    }
    keys.update(
        k
        for k, row in b.channels.items()
        if row.kind in {"群窗口", "微信通知", "公众号"}
    )
    ids = [uid for uid, j in b.jobs.items() if j["channel"] in keys]
    today = [
        uid
        for uid in ids
        if b.jobs[uid]["arrived"][:10] == b.day
        and b.jobs[uid]["state"] not in {"排除", "重复", "历史群消息"}
    ]
    articles = d.q(
        """
        with wx as (
            select state, retry, coalesce(i.handled,0)=0 as active
            from articles a left join issues i on i.target=a.url
            where a.url like 'https://mp.weixin.qq.com/%'
        )
        select count(*),
               count(case when active and state='待采集' then 1 end),
               count(case when active and state not in ('待采集','完成') then 1 end),
               count(case when active and state='待采集' and retry>:now then 1 end),
               min(case when active and state='待采集' and retry>:now then retry end)
        from wx
    """,
        {"now": b.time.timestamp()},
    ).fetchone()
    available = selected + [
        catalog.channel(s) for s in sources if s.get("enabled", True)
    ]
    return dict(
        feeds=feeds,
        windows=len(windows),
        notices=len(notices),
        folder=bool(c["群聊导出目录"]),
        selected=selected,
        active=len(available),
        ids=ids,
        today=today,
        latest=max(
            (b.channels[x].success or "" for x in available if x in b.channels),
            default="",
        ),
        articles=articles[0],
        pending=articles[1],
        needs=articles[2],
        waiting=articles[3],
        nextRetry=web_limits.label(articles[4]) if articles[4] else "",
        paste=intake.WX_PASTE.channel,
        public=intake.WECHAT.channel,
    )


def panel(d, c):
    import studio_settings

    errors = {
        r[0]: source_watch.clean_diagnostic(r[1])
        for r in d.q(
            "select target,detail from issues where handled=0 and (target='微信通知' or target like '独立群窗口%')"
        )
    }
    readings = {}
    for notice, names in [(False, c["独立群窗口名单"]), (True, c["微信通知名单"])]:
        for name in names:
            ref = intake.group(name, notice)
            try:
                reading = json.loads(d.value("wx/read/" + ref.channel) or "{}")
            except ValueError:
                reading = {}
            if not isinstance(reading, dict):
                reading = {}
            problem = (
                errors.get("微信通知", "")
                if notice
                else errors.get("独立群窗口") or errors.get("独立群窗口 · " + name, "")
            )
            readings[ref.channel] = {**reading, "error": problem}
    for src in c["来源"]:
        if not is_source(src) or not src.get("enabled", True):
            continue
        uid = catalog.channel(src)
        failure = d.q(
            """
            select x.problem from source_health h
            join scan_batches b on b.started=h.started
            join scan_details x on b.batch=x.batch
            where h.uid=? and b.channel=? and h.errors>0 and b.errors>0
            order by b.rowid desc limit 1
        """,
            (source_watch.identity(src), uid),
        ).fetchone()
        if failure and failure[0]:
            readings[uid] = {"error": source_watch.clean_diagnostic(failure[0])}
    articles = article_flow.entries(d, c, wechat_only=True)
    return dict(
        version=studio_settings.version(c),
        readings=readings,
        articles=articles,
        connect={k: c[k] for k in studio_settings.SECTIONS["connect"]},
    )


def pull(d, c):
    """Only named windows, notifications, dedicated exports, WeChat links and subscriptions."""
    with d.lock("chats.lock"):
        d.chats(c)
    pending = []
    if c["群聊导出目录"] and not d.cancel():
        try:
            with d.lock("files.lock"):
                d.files(c, group_only=True)
        except RuntimeError:
            pending.append("群聊导出")
    if not d.cancel():
        try:
            d.online(c, force=True, wechat_only=True)
        except RuntimeError as exc:
            if "另一轮操作" not in str(exc):
                raise
            pending.append("文章和订阅")
    if pending:
        raise RuntimeError(
            "已检查微信窗口。" + "、".join(pending) + "正在后台处理，请稍后查看。"
        )
