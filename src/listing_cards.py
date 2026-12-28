"""只读取公开列表中真实可见的岗位摘要，不访问登录后内容、接口、投递表单或页脚联系人。"""

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import opportunity
from letters import clean, key, norm

URL = "https://streetintern.com/jobs"
PREFIX = URL + "/j_"
MATCH = r"证券|券商|基金|银行|信托|资产管理|资管|资本|期货|保险|人寿|私募|公募|中金公司|申万宏源|中信建投|国泰海通|泰康资产|高毅资产|幻方量化|凯丰投资|广发资管|华泰联合|投资管理|创投|摩根士丹利|摩根大通|中银国际|高盛|光大保德信"
EXCLUDE = r"律师事务所|法律服务|互联网公司|美团|阿里巴巴|腾讯|字节|百度|京东|网易|小红书|蚂蚁集团|拼多多|\bMeituan\b"
NOTE = "公开列表线索，请到原页查看完整岗位及申请入口，可能需要本人登录"
CN = timezone(timedelta(hours=8))


def is_summary(url):
    return (url or "").startswith(PREFIX)


def fragment(raw):
    return norm(clean(raw.get_text(" ", strip=True))) if raw else ""


def read_card(card, today, pattern):
    path = card.get("href", "")
    if not re.fullmatch(r"/jobs/j_[a-zA-Z0-9_-]{6,76}", path):
        raise ValueError("不是岗位详情链接")
    title = fragment(card.select_one(".job-result-row__body h2"))
    bits = [fragment(s) for s in card.select(".job-result-row__meta > span")]
    stamp = card.select_one("time[datetime]")
    if (
        not stamp
        or not title
        or not bits
        or not bits[0]
        or any(
            re.search(r"[\r\n@：]|https?://|扫码|客服|验证码|保证金|缴费|付费", s, re.I)
            or len(s) > 98
            for s in [title, *bits]
        )
    ):
        raise ValueError("公开列表卡片字段不完整")
    dt = datetime.fromisoformat(stamp["datetime"].replace("Z", "+00:00"))
    if dt.tzinfo:
        dt = dt.astimezone(CN)
    age = (today - dt.date()).days
    if (
        age < 0
        or age > 7
        or not re.search(pattern, title, re.I)
        or re.search(EXCLUDE, title, re.I)
    ):
        return None
    name = bits.pop(0)
    if not re.search("实习|intern|off[- ]?cycle|助理", name, re.I):
        return None
    city = next(
        (
            x
            for x in bits
            if not re.search(
                r"每周|\d\s*(?:天|周|个月)|面议|长期|可转正|\d+元|津贴|补贴|福利|薪资|工资",
                x,
            )
            and (
                opportunity.METRO.search(x)
                or re.search(r"远程|线上|不限|全国|\bremote\b", x, re.I)
            )
        ),
        "",
    )
    checks = [
        title + " · " + name,
        "公司名称：" + title,
        "工作性质：实习",
        "发布日期：" + dt.date().isoformat(),
    ]
    if city:
        checks.append("工作地点：" + city)
    conditions = [x for x in bits if x != city]
    if conditions:
        checks.append("列表信息：" + "，".join(conditions))
    checks.append("公开岗位摘要，网申及完整要求请查看招聘原页。")
    return "\n".join(checks), urljoin(URL, path), NOTE


def collect(source, raw, today, save, report, seen, issue):
    cards = BeautifulSoup(raw, "html.parser").select("a.job-result-row[href]")
    if not cards:
        raise ValueError("公开招聘列表暂不可用或结构已调整")
    invalid = chosen = count = 0
    for card in cards[:100]:
        try:
            row = read_card(card, today, source.get("match") or MATCH)
        except (ValueError, KeyError, TypeError, OverflowError):
            invalid += 1
            continue
        if not row:
            continue
        chosen += 1
        token = "卡片:" + key(row[1])
        if seen(token):
            continue
        save(*row)
        seen(token, "1")
        count += 1
    if invalid == min(100, len(cards)):
        raise ValueError("公开列表缺少可核验的招聘卡片，请核对网页")
    if invalid:
        issue("有 " + str(invalid) + " 条摘要的字段不完整，已跳过")
    report(
        f"公开列表 {len(cards)} 条，近 7 天金融岗位摘要 {chosen} 条，新增 {count} 条"
    )
