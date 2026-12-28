"""为已接入的补充来源建立精确放行规则，私有订阅地址始终由本机配置保管。"""

import re
from copy import deepcopy

import catalog
import intake
import letters
import post
import studio_settings
import trusted_routes
import work_flow
from letters import key


def option_rows(c):
    active = {}

    def add(kind, source, label, channel):
        if trusted_routes.active(c, kind, source):
            active[key(kind + "\n" + source)] = (kind, source, label, channel)

    for name in c["独立群窗口名单"]:
        add("群窗口", name, name, intake.group(name).channel)
    if c.get("群聊导出目录"):
        add("导出", c["群聊导出目录"], "群聊导出目录", intake.GROUP.channel)
    for item in c["来源"]:
        if item["mode"] == "订阅":
            desc = item.get("alias") or "订阅源 " + str(len(active) + 1)
            add("订阅", item["url"], desc, catalog.channel(item))
    return active


def expose(c):
    channels = option_rows(c)
    options = [
        dict(id=ident, label=item[2], kind=item[0], channel=item[3])
        for ident, item in channels.items()
    ]
    routes = []
    for row in c["补充放行规则"]:
        kind, source, company, addr = row
        choice = channels.get(key(kind + "\n" + source))
        routes.append(
            dict(
                id=trusted_routes.fingerprint(row),
                kind=kind,
                source=choice[2] if choice else "入口已停用或移除",
                company=company,
                addr=addr,
                active=bool(choice),
            )
        )
    return dict(
        version=studio_settings.version(c),
        options=options,
        routes=routes,
        emails=c.get("已确认收件地址", []),
        domains=c.get("允许自动投递域名", []),
    )


def update(d, c, p):
    studio_settings.match(p, c)
    future = deepcopy(c)
    action = p.get("action")
    rules = future["补充放行规则"]
    emails = future.setdefault("已确认收件地址", [])
    if p.get("confirmed") is not True:
        raise ValueError("先确认要调整的投递范围")
    if action in ("route", "remember"):
        addr = p.get("addr", "").strip().lower()
        if not post.valid(addr) or addr in (c["邮箱"].lower(), c["接收通知"].lower()):
            raise ValueError("请核实招聘邮箱")
        if action == "route":
            possible = option_rows(c)
            if p.get("source") not in possible:
                raise ValueError("请先接入可用的补充来源")
            kind, source, _, _ = possible[p["source"]]
            name = p.get("company", "").strip()
            rules.append([kind, source, name, addr])
            trusted_routes.validate(future)
        elif action == "remember":
            if addr in emails or addr.split("@")[-1] in c["允许自动投递域名"]:
                raise ValueError("这个收件人已经在已确认范围内，无需重复添加")
            if len(emails) >= 500:
                raise ValueError("已记录 500 个收件人，请先整理此前的地址")
            if p.get("job"):
                old = work_flow.lookup(d, p["job"], p["jobVersion"])
                if addr != old["addr"].lower() or {
                    s.lower() for s in re.findall(letters.MAIL, old["raw"])
                } != {addr}:
                    raise ValueError(
                        "从申请记住收件人时，必须与招聘原文和保存的唯一地址一致"
                    )
            emails.append(addr)
    elif action == "forget":
        if p.get("addr") not in emails:
            raise ValueError("邮箱已变更，请刷新")
        emails.remove(p["addr"])
    elif action == "drop":
        item = next(
            (r for r in rules if trusted_routes.fingerprint(r) == p.get("id")), None
        )
        if not item:
            raise ValueError("规则已变更，请刷新")
        rules.remove(item)
    else:
        raise ValueError("请选择要调整的放行方式")
    studio_settings.store(d, c, future)
    d.log("已更新补充来源规则" if action in ("route", "drop") else "已更新确认收件人")
