"""桌面设置，保存前使用主程序的校验规则。密文、私人订阅 URL 不会回传给页面。"""

import json
import os
import re
import tempfile
from copy import deepcopy
from pathlib import Path

import article_flow
import catalog
import desk
import local_launch
import public_urls
import reply_links
import source_watch
import status
import web_limits
import work_flow
from letters import key

SECTIONS = {
    "profile": (
        "姓名",
        "学校",
        "专业",
        "年级",
        "毕业",
        "电话",
        "到岗",
        "时长",
        "城市",
        "每周",
        "有效至",
    ),
    "friend": ("接收通知", "助理日报时刻"),
    "plan": (
        "发送时刻",
        "窗口分钟",
        "单日上限",
        "查信分钟",
        "抓取分钟",
        "来源有效天数",
        "自动投递",
        "仅自动投优先岗",
    ),
    "connect": (
        "群聊导出目录",
        "独立群窗口名单",
        "微信通知名单",
        "独立群窗口",
        "读取系统通知",
    ),
}


def store(d, old, c):
    dest = d.root / "设置.json"
    changed = old["接收通知"].lower() != c["接收通知"].lower()
    with tempfile.TemporaryDirectory(dir=d.root) as td:
        tmp = Path(td) / "设置.json"
        tmp.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf8")
        check = desk.config(Path(td))
        with d.lock():
            if desk.config(d.root) != old:
                raise ValueError("设置已在其他窗口修改，请刷新后再保存")
            os.replace(tmp, dest)
            if changed:
                reply_links.stop_misdirected(d, check, include_unbound=True)
    return check


def version(c):
    return work_flow.version(c)


def match(p, c):
    if p.get("version") != version(c):
        raise ValueError("本机配置有变化，请重新打开设置后再试")


COMPANION = {
    "practice": Path("助理资料") / "岗位库互动样例.html",
    "handover": Path("开始交接.html"),
}


def companion(d, name):
    """Only offer the local, packaged walkthroughs. A restored runtime may not have them."""
    if not isinstance(name, str) or name not in COMPANION:
        return None
    root = d.root.resolve()
    path = root / COMPANION[name]
    try:
        if (
            path.is_file()
            and not path.is_symlink()
            and path.resolve(strict=True) == path
        ):
            return path
    except (OSError, RuntimeError):
        pass
    return None


def load(d, c):
    common = {k: c[k] for sub in SECTIONS.values() for k in sub}
    common["邮箱"] = c["邮箱"]
    return dict(
        version=version(c),
        data=common,
        health=status.check(d, c),
        startup=local_launch.options(d),
        history=d.q("select count(distinct mid) from history").fetchone()[0],
        manual=bool(d.value("history_ack")),
        stamp=d.value("auth_test") or "",
        groups=len(c.get("补充放行规则", [])),
        noFolder=bool(
            d.value("hist_checked")
            and not d.value("hist")
            and not d.value("hist_retry")
        ),
        histStamp=d.value("hist_checked") or "",
        historyRetry=bool(d.value("hist_retry")),
        logs=[dict(x) for x in d.q("select * from logs order by rowid desc limit 160")],
        optional=(d.root / "可选简历/仅修正两处笔误.pdf").is_file(),
        pdf=(d.root / "简历.pdf").stat().st_size
        if (d.root / "简历.pdf").is_file()
        else 0,
    )


def update(d, c, p):
    match(p, c)
    fields = p.get("data")
    section = p["section"]
    if (
        section not in SECTIONS
        or not isinstance(fields, dict)
        or not fields
        or not set(fields) <= set(SECTIONS[section])
    ):
        raise ValueError("请先核对编辑范围")
    current = deepcopy(c)
    for name, entry in fields.items():
        if type(entry) != type(c[name]):
            raise ValueError("请检查 " + name)
        if isinstance(entry, str):
            if len(entry) > 360 or "\0" in entry:
                raise ValueError(name + " 内容过长或含特殊符号")
            entry = entry.strip()
        elif isinstance(entry, list):
            if len(entry) > 120 or not all(isinstance(t, str) for t in entry):
                raise ValueError("请检查 " + name)
            entry = list(dict.fromkeys(v.strip() for v in entry if v.strip()))
        current[name] = entry
    if section == "friend":
        if not current["接收通知"]:
            current["助理日报时刻"] = ""
        if (
            current["接收通知"]
            and (
                c["接收通知"] != current["接收通知"]
                or c["助理日报时刻"] != current["助理日报时刻"]
            )
            and p.get("confirmed") is not True
        ):
            raise ValueError("请先确认助理邮箱和通知时刻")
        if (
            current["接收通知"]
            and d.q(
                "select 1 from jobs where state in ('待发','发送中') and instr(','||lower(addr)||',',','||lower(?)||',')>0",
                (current["接收通知"],),
            ).fetchone()
        ):
            raise ValueError("助理邮箱与待投岗位的收件人相同，请先核对")
    if section == "plan":
        if (
            not c["自动投递"]
            and current["自动投递"]
            and (
                p.get("confirmed") is not True
                or not d.secret.is_file()
                or not d.value("auth_test")
            )
        ):
            raise ValueError("请先连接 163 邮箱并完成登录测试，再确认开启实投")
        current["发送时刻"] = sorted(current["发送时刻"])
        if current["窗口分钟"] > 1440:
            raise ValueError("窗口长度不能超过一天")
    if (
        section == "profile"
        and c.get("到岗窗口")
        and current.get("到岗") != c.get("到岗")
    ):
        import secrets

        current["到岗窗口"]["version"] = secrets.token_hex(12)
    store(d, c, current)
    d.log(
        "已更新"
        + dict(
            profile="个人资料", plan="投递安排", friend="助理提醒", connect="微信接入"
        )[section]
    )


def extras(d, c):
    issues = [
        dict(
            id=r["rowid"],
            at=r["t"],
            article=r["article_id"],
            key=key(r["target"] + "|" + r["t"]),
            source=public_urls.caption(r["target"], c),
            error=r["detail"],
            open=public_urls.public_link(r["target"])
            and not public_urls.private_feed(r["target"], c),
        )
        for r in d.q(
            "select i.rowid,i.*,a.rowid as article_id from issues i left join articles a on i.target=a.url and a.state<>'完成' where i.handled=0 order by i.t desc"
        )
    ]
    articles = article_flow.entries(d, c)
    missing = [
        dict(
            id=catalog.channel(s),
            name=source_watch.label(s, k + 1).split("  ", 1)[-1],
            kind=s["mode"],
            desc=catalog.describe(s),
        )
        for k, s in enumerate(catalog.missing(c))
    ]
    return dict(
        version=version(c),
        issues=issues,
        articles=articles,
        missing=missing,
        connect={k: c[k] for k in SECTIONS["connect"]},
    )


def source_editor(d, c, p):
    match(p, c)
    n = deepcopy(c)
    k = p.get("action")
    result = None
    if k in ("toggle", "rename"):
        source = catalog.entry(n, p["id"])
        if k == "toggle":
            source["enabled"] = not source.get("enabled", True)
        else:
            source["alias"] = catalog.title(str(p["name"]).strip())
    elif k == "restore":
        selected = set(p.get("ids", []))
        candidates = [x for x in catalog.missing(c) if catalog.channel(x) in selected]
        if not candidates:
            raise ValueError("请选择要接入的来源")
        n["来源"].extend(candidates)
    elif k == "new":
        url = p.get("url", "").strip()
        name = catalog.title(p.get("name", "").strip())
        mode = p.get("mode", "")
        if (
            mode not in ("文章", "列表", "订阅")
            or not isinstance(url, str)
            or len(url) > 2000
        ):
            raise ValueError("请检查渠道类型和网址")
        if mode == "订阅":
            trial = catalog.text_sources({"来源": []}, mode + " " + url)[0]
            if trial["url"] != url or not public_urls.public_link(url.split("?")[0]):
                raise ValueError("请检查授权订阅的 HTTPS 地址")
        elif not public_urls.public_link(url):
            raise ValueError("公开网页请使用 HTTPS 地址，不要附带口令")
        new = {"url": url, "mode": mode, "alias": name, "trusted": False}
        if p.get("wechat") is True:
            new["wechat"] = True
        if mode == "列表":
            raw = p.get("include", "").strip()
            keywords = [w.strip() for w in re.split(r"[，,、\n]", raw) if w.strip()]
            if len(keywords) > 30 or any(len(i) > 48 for i in keywords):
                raise ValueError("关键词最多 30 个，每个不超过 48 字")
            if keywords:
                new["match"] = "|".join(map(re.escape, keywords))
        else:
            new["simple"] = True
        if any(s["url"] == url for s in c["来源"]):
            raise ValueError("这个地址已接入，可在渠道列表调整或重查")
        result = catalog.channel(new)
        n["来源"].append(new)
    else:
        raise ValueError("请选择有效操作")
    store(d, c, n)
    d.log("已保存采集渠道")
    return result


def detail(d, c, b, uid, t):
    ch = b.channels.get(uid)
    if not ch:
        raise ValueError("来源刚有变化，请刷新")
    record = dict(
        version=version(c),
        kind=ch.kind,
        description="",
        alias="",
        history=[],
        adjustable=ch.web,
    )
    if ch.web:
        s = catalog.entry(c, uid)
        record.update(
            description=catalog.describe(s),
            cooldown=web_limits.description(d, s["url"]),
            alias=s.get("alias", ""),
            history=list(source_watch.batches(d, uid, t)),
        )
    return record


def resolve(d, c, params):
    row = d.q(
        "select * from issues where rowid=? and handled=0", (params["id"],)
    ).fetchone()
    if not row or params.get("key") != key(row["target"] + "|" + row["t"]):
        raise ValueError("这条异常已更新，请刷新")
    d.q("update issues set handled=1 where target=? and t=?", (row["target"], row["t"]))
