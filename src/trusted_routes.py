"""只有申请人明确绑定的来源、机构名和投递地址三者同时吻合时，才考虑放行完整文字。"""

import json
import re
from datetime import date

import post
from letters import key

APPROVED = "已按指定来源、机构和邮箱核验"
FOLDED = "通知可能截断，请核对原文"
WINDOW = "仅获取可见消息，请核对岗位、日期和邮箱"
ARCHIVE = "群聊导出，核对消息和邮箱"
FEED = "网络来源，核对时间、机构及投递方式"
EXPECTED = {"群窗口": WINDOW, "订阅": FEED, "导出": ARCHIVE}


def parse(text):
    """界面格式一行一个三元组，目录路径/群名允许空格。"""
    result = []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [x.strip() for x in line.split("|")]
        if len(parts) != 4:
            raise ValueError(f"第 {i} 行应为 渠道 | 来源 | 机构 | 招聘邮箱")
        parts[3] = parts[3].lower()
        result.append(parts)
    return result


def validate(c):
    rows = c.get("补充放行规则", [])
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("补充放行规则须为列表，至多 100 条")
    unique = set()
    for i, row in enumerate(rows, 1):
        if (
            not isinstance(row, list)
            or len(row) != 4
            or any(
                not isinstance(v, str)
                or not v.strip()
                or v.strip() != v
                or re.search(r"[\x00-\x1f|]", v)
                for v in row
            )
        ):
            raise ValueError(f"请核对放行规则第 {i} 行")
        channel, source, company, addr = row
        if (
            channel not in EXPECTED
            or (channel == "订阅" and not source.startswith("https://"))
            or len(source) > 1600
        ):
            raise ValueError(f"第 {i} 行只支持群窗口、导出或 HTTPS 订阅")
        if (
            not 3 <= len(company) <= 40
            or not re.fullmatch(r"[a-zA-Z0-9\u4e00-\u9fff（）()· .\-]+", company)
            or company
            in (
                "证券公司",
                "资产管理",
                "基金公司",
                "金融机构",
                "银行业",
                "投资管理",
                "招聘单位",
                "有限公司",
                "股份有限公司",
                "研究所",
                "私募基金",
                "公募基金",
                "证券研究所",
                "基金管理",
                "金融集团",
            )
        ):
            raise ValueError(f"第 {i} 行请填写可区分的机构名，至少三个字")
        if (
            not post.valid(addr)
            or addr.lower() != addr
            or addr in (c["邮箱"].lower(), c["接收通知"].lower())
            or tuple(row) in unique
        ):
            raise ValueError(f"第 {i} 行请检查邮箱或重复的放行规则")
        unique.add(tuple(row))


def active(c, channel, source):
    if channel == "群窗口":
        return c.get("独立群窗口", False) and source in c.get("独立群窗口名单", [])
    if channel == "订阅":
        return any(
            s.get("mode") == "订阅"
            and s.get("url") == source
            and s.get("enabled", True)
            for s in c.get("来源", [])
        )
    if channel == "导出":
        return bool(source and source == c.get("群聊导出目录"))
    return False


def fingerprint(row):
    return key(json.dumps(row, ensure_ascii=False, separators=(",", ":")))


def matches(row, job):
    name = row[2]
    if row[3] != job["addr"] or name not in job["role"]:
        return False
    employer = re.search(
        r"(?m)^\s*(?:公司名称|机构名称|招聘单位|用人单位|所属公司|雇主)\s*:\s*([^\n;]{1,90})",
        job["raw"],
    )
    if employer and name not in employer[1]:
        return False
    return True


def eligible(c, origin, job, today):
    if not origin or not c.get("补充放行规则"):
        return ""
    channel, source = origin
    if (
        channel not in EXPECTED
        or job["state"] != "待勘误"
        or job["reason"] != EXPECTED[channel]
    ):
        return ""
    if not active(c, channel, source) or not job["due"] or job["due"] == "?":
        return ""
    raw = job["raw"]
    if (
        len(raw) < 65
        or any(
            s in raw
            for s in (
                "...",
                "…",
                "[图片]",
                "点击查看全文",
                "展开全文",
                "内容未显示",
                "已截断",
                "仅展示部分",
                "转发的聊天记录",
            )
        )
        or not re.search(
            "岗位职责|工作职责|实习内容|工作内容|职位描述|工作描述|实习职责|职责描述",
            raw,
        )
        or not re.search(
            r"(?:简历|投递|应聘|招聘|申请|收件).{0,14}(?:邮箱|发送至|请发至|投至|发送到)",
            raw,
        )
        or not re.search(
            r"(?:截止(?:时间|日期)?|截至|DDL)\s*[:为至]?\s*20\d\d[./年-]", raw, re.I
        )
        or not 1 <= (date.fromisoformat(job["due"]) - today).days <= 120
    ):
        return ""
    for row in c["补充放行规则"]:
        if row[:2] == [channel, source] and matches(row, job):
            return fingerprint(row)
    return ""


def current(c, signature, job):
    return any(
        fingerprint(r) == signature and active(c, r[0], r[1]) and matches(r, job)
        for r in c.get("补充放行规则", [])
    )
