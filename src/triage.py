"""为助理归类，不改变是否允许自动发送。"""

import re
from datetime import date
from urllib.parse import urlsplit

import mail_purpose
from letters import MAIL

LANES = [
    "优先岗位",
    "核对机构",
    "三天内截止",
    "可直接投",
    "核对邮箱",
    "确认时效",
    "核对格式",
    "需要网申",
    "补全原文",
    "已过期",
    "历史群消息",
]


def lane(j, today):
    state = j["state"]
    if state not in ("待发", "待勘误"):
        return state
    due = j["due"]
    if due and due != "?" and due < today.isoformat():
        return "已过期"
    if state == "待发":
        return "可直接投"
    raw = j["raw"]
    if re.search("金融机构身份待确认|非典型金融机构|核对主体", j["reason"]):
        return "核对机构"
    if not j["addr"]:
        if mail_purpose.exclusive(raw) and mail_purpose.ONLINE.search(raw):
            return "需要网申"
        if len(set(re.findall(MAIL, mail_purpose.without_urls(raw)))) > 1:
            return "核对邮箱"
        if mail_purpose.ONLINE.search(raw):
            return "需要网申"
        if re.search(r"wetalent\.|/campus/|/positionDetail\b", raw, re.I):
            return "需要网申"
        if re.search(
            "网申|官网.{0,15}投递|(?:官方|线上)渠道|线上申请|二维码|扫描.{0,16}投递|(?:zh[iy]ye|zhiye|hotjob|mokahr|wecruit|campus|talent|job|join)\\.",
            raw,
            re.I,
        ):
            return "需要网申"
        return "补全原文"
    if re.search(
        "缺少|额外|格式|模板|命名|截止|多个岗位|待填|篇幅|分段|材料|字数", j["reason"]
    ):
        return "核对格式"
    if re.search(
        "官网未列明有效期|请核对是否在招|文章发布于|请核实发布时间", j["reason"]
    ) and not re.search("收件|邮箱|多个地址|抄送|域名|地址不明", j["reason"]):
        return "确认时效"
    return "核对邮箱"


def matches(j, selected, today):
    if selected in ("全部", j["state"]):
        return True
    if selected == "优先岗位":
        return j["score"] >= 100 and j["state"] in ("待发", "待勘误")
    if selected == "三天内截止":
        if not j["due"] or j["due"] == "?" or j["state"] not in ("待发", "待勘误"):
            return False
        return 0 <= (date.fromisoformat(j["due"]) - today).days <= 3
    return selected == lane(j, today)


def search(j, query):
    query = query.strip().casefold()
    if not query:
        return True
    match = re.fullmatch(r"(?:申请\s*)?[#＃]\s*(\d+)", query)
    if match:
        return str(j["id"]) == match[1].lstrip("0")
    return any(
        query in (j[k] or "").casefold()
        for k in ("role", "raw", "addr", "subject", "filename", "reason", "src")
    )


def links(raw, *, limit=8):
    # 只列出明确可见的公开 HTTPS 目标。打开前仍需人工点击和确认。
    found = {}
    for part in re.findall(r"https://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]+", raw):
        addr = part.rstrip(".,;)]")
        try:
            target = urlsplit(addr)
            if (
                target.hostname
                and "." in target.hostname
                and not target.username
                and not target.password
                and target.port in (443, None)
            ):
                found[addr] = None
                if limit and len(found) >= limit:
                    break
        except ValueError:
            continue
    return list(found)


def explain(j, today):
    action = lane(j, today)
    return {
        "补全原文": "暂无可靠投递邮箱。打开来源检查正文、海报或公众号链接，有新内容时用“补充 JD”重新导入。",
        "需要网申": "请走招聘页面指定的网申入口，完成后标记已手投。不要发给咨询邮箱。",
        "核对邮箱": "核对机构、收件人及一岗一投要求，再决定是否放行。",
        "确认时效": "官网列出了投递地址，但没有注明截止日期。请查看最新招聘公告，确认岗位仍在招。多岗位共用同一邮箱时可先对比。",
        "核对格式": "请逐项检查格式、日期和补充材料。只能通过人工确认后进入队列。",
        "核对机构": "暂时无法确认招聘单位属于目标金融机构。请核验招聘主体，确认值得投递后再放行。",
        "已过期": "截止日期已过，原记录不再自动投递。若招聘方延期，请按最新公告重新录入。",
        "历史群消息": "消息日期早于当前有效范围。保留原文供查询，核实仍在招聘后再处理。",
        "待核实": "先查网易已发送记录和回执，确认未发送后才能重新入队。",
        "可直接投": "符合当前自动化规则。请在开启实投前核对个人资料和岗位。",
    }.get(action, "")
