"""浙江大学就业网公开单岗。只读指定链接及同一家单位的一层实习岗位，不访问登录或投递功能。"""

import re
from datetime import date
from difflib import SequenceMatcher
from urllib.error import HTTPError
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import web_limits

from letters import MAIL, clean, key, norm

ZJU = "https://www.career.zju.edu.cn/"
PREFIX = ZJU + "jyxt/sczp/zpztgl/ckZpgwXq.zf?zpxxbh="
PATTERN = re.escape(PREFIX) + r"[A-Fa-f0-9]{32}"
DETAIL = re.compile(PATTERN)
CARD = re.compile(PATTERN + r"(?![A-Za-z0-9_-])")
PICKS = [
    PREFIX + "4A8713A7CAFFF07CE0653A68DD0E9B18",
    PREFIX + "5B2EBFFF475D92E0E0653A68DD0E9B18",
    PREFIX + "4A975B6AE1ADD92AE0653A68DD0E9B18",
    PREFIX + "5C9B594F52F56000E0653A68DD0E9B18",
    PREFIX + "5C827120E7FF7B4FE0653A68DD0E9B18",
]
NOTE = "浙大选定岗位，请核对时效、校外申请权限和投递入口"


def validate(src):
    links = src.get("tracked")
    if (
        src.get("url") != ZJU
        or not isinstance(links, list)
        or not 1 <= len(links) <= 25
        or any(
            not isinstance(link, str) or not DETAIL.fullmatch(link) for link in links
        )
        or len(set(links)) != len(links)
        or src.get("trusted")
    ):
        raise ValueError(
            "浙大跟踪须提供 1 至 25 个不同的公开岗位详情链接，仅供人工核对"
        )


def field(el):
    return norm(clean(el.get_text(" ", strip=True))) if el else ""


def read(html, url, day, *, expected=""):
    if not DETAIL.fullmatch(url):
        raise ValueError("请提供浙大就业网单个公开岗位的原始链接")
    doc = BeautifulSoup(html, "html.parser")
    dept = field(doc.select_one(".zp-dept h3"))
    title = field(doc.select_one(".zp-info-left h4"))
    cells = [field(v) for v in doc.select(".zp-info-left-detail span")]
    post = field(doc.select_one(".zp-info-right-time"))[:10]
    body = field(doc.select_one(".zwms .zpgwms"))
    if (
        not dept
        or not title
        or len(dept) > 65
        or len(title) > 65
        or "@" in dept + title
        or len(cells) != 6
        or not cells[1]
        or len(body) < 16
    ):
        raise ValueError("未找到浙大公开岗位详情，请核对原文")
    if expected and expected != dept:
        raise ValueError("相关职位的招聘单位不同，跳过该链接")
    try:
        due = date.fromisoformat(cells[-1])
        posted = date.fromisoformat(post)
        if due < posted or posted > day:
            raise ValueError()
    except ValueError:
        raise ValueError("请核对该岗位的发布日期和截止日") from None
    others = []
    for a in doc.select(".zp-gdzw a[href]"):
        link = urljoin(url, a["href"])
        if (
            "实习" in field(a)
            and DETAIL.fullmatch(link)
            and link not in others
            and link != url
        ):
            others.append(link)
    if cells[2] != "实习" or due < day:
        return "", dept, others[:5]
    # 校方及单位侧栏联系方式不属于岗位说明。即使正文列出地址，也不会自动放行。
    button = any(
        field(a) in ("投递简历", "申请职位", "立即申请") for a in doc.select("button")
    )
    method = (
        "\n网申入口：请在原站核对投递简历按钮及申请权限"
        if button and not re.search(MAIL, body)
        else ""
    )
    raw = (
        f"{dept} · {title}\n公司名称：{dept}\n工作性质：实习\n"
        f"工作地点：{cells[1]}\n学历要求：{cells[3]}\n发布时间：{post}\n截止日期：{due}\n"
        f"{body}{method}"
    )
    return raw, dept, others[:5]


def single(html, url, day):
    raw, *_ = read(html, url, day)
    if not raw:
        raise ValueError("公开岗位已过期或未明确标为实习，请核对原文")
    return raw


def duplicate(left, right):
    """同一单位、职位、地点、学历的跨期转贴。不同工作内容或寄件方式保留两条。"""
    a = left.split("\n", 7)
    b = right.split("\n", 7)
    if min(len(a), len(b)) < 8:
        return False

    def role(s):
        return re.sub(r"[(（](?:有留用机会|可留用|有转正机会)[)）]$", "", s).strip()

    if role(a[0]) != role(b[0]) or a[1:5] != b[1:5] or a[5] == b[5] or a[6] < b[6]:
        return False
    first, second = a[-1], b[-1]
    if first == second:
        return True
    if (
        min(len(first), len(second)) < 140
        or max(len(first), len(second)) > 2500
        or first[:110] != second[:110]
        or re.search(MAIL + "|https?://", first + second)
    ):
        return False
    return SequenceMatcher(None, first, second).ratio() >= 0.965


def collect(src, day, save, report, seen, fetch, issue):
    validate(src)
    planned = [(u, "") for u in src["tracked"]]
    urls = set(src["tracked"])
    opened = active = new = failed = repeats = 0
    found = []
    for url, expected in planned:
        try:
            raw, dept, extra = read(fetch(url), url, day, expected=expected)
            opened += 1
            if not expected:
                for link in extra:
                    if link not in urls and len(planned) < 32:
                        planned.append((link, dept))
                        urls.add(link)
            if raw:
                found.append((raw, url))
            issue(url, "")
        except Exception as error:
            failed += 1
            issue(
                url,
                f"HTTP {error.code}，请核对网页状态或稍后重试"
                if isinstance(error, HTTPError)
                else str(error)[:98]
                if isinstance(error, ValueError)
                else type(error).__name__ + "，请核对源网页",
            )
            if isinstance(error, web_limits.Paused) or (
                isinstance(error, HTTPError) and web_limits.delay(error)
            ):
                break
    accepted = []
    for raw, url in sorted(
        found, key=lambda it: it[0].split("\n", 7)[5:7], reverse=True
    ):
        uid = "浙大单岗:" + key(url + raw)
        if any(duplicate(prior, raw) for prior in accepted):
            repeats += 1
            if not seen(uid):
                seen(uid, "归并较新公告")
            continue
        active += 1
        if not seen(uid):
            new += save(raw, url, NOTE) or 0
            seen(uid, "1")
        accepted.append(raw)
    report(
        f"浙大跟踪 {len(src['tracked'])} 个选定链接，连同关联岗位读到 {opened} 页，未过期实习 {active} 个，归并旧公告 {repeats} 个，新增 {new} 个，失败 {failed} 页"
    )
