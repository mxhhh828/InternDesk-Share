"""公开入口预设。只存网站与抽取规则，不随用户目录迁移私人订阅。"""

import re
from copy import deepcopy
from urllib.parse import urlsplit

import intake
import listing_cards
import market_jobs
import picks
from company_sites import GOKU, RESEARCH

PUBLIC = [
    {
        "mode": "官网",
        "url": "https://www.sqhyfund.com/join/internship.html",
        "trusted": False,
    },
    {"mode": "官网", "url": "https://www.mycapital.net/cn/careers", "trusted": False},
    {
        "mode": "官网",
        "url": "https://www-hongde.hongdefund.com/aboutus/job/index.html",
        "trusted": True,
    },
    {"mode": "官网", "url": "https://www.axqcap.cn/careers", "trusted": False},
    {
        "mode": "列表",
        "url": "https://career.cuhk.edu.cn/job/search/d_category/102",
        "links": "a[href*='/job/view/']",
        "selector": ".article",
        "match": "证券|券商|基金|资本|创投|投资实习|投资管理|量派投资|研究所|投研|行研|量化|银行|保险|人寿|期货|信托|资管|中金公司|资产管理|深圳资产|汇丰中国|私募市场|交易系统|金融管培",
        "trusted": True,
        "pages": 7,
        "limit": 24,
    },
    {
        "mode": "列表",
        "url": "https://career.cuhk.edu.cn/job/search?domain=careercuhk&d_category=100&title=%E5%AE%9E%E4%B9%A0&title_type=1",
        "links": "a[href*='/job/view/']",
        "selector": ".article",
        "match": "证券|券商|基金|资本|创投|投资助理|投资实习|投资管理|研究所|投研|行研|量化|银行|保险|期货|信托|资管|中金公司",
        "trusted": True,
        "mixed_internship": True,
    },
    {
        "mode": "列表",
        "url": "https://career.nankai.edu.cn/correcruit/index/type/2.html",
        "links": "a[href*='/correcruit/content/']",
        "selector": ".zpnr",
        "match": "证券|券商|基金|资本|创投|投资实习|投资管理|量派投资|研究所|投研|行研|量化|银行|保险|人寿|期货|信托|资管|中金公司",
        "trusted": True,
    },
    {
        "mode": "列表",
        "url": "https://bs-cdc.ecust.edu.cn/about/sxzp",
        "links": "div.article-list a.title",
        "selector": ".entry-content",
        "match": "证券|券商|基金|资本|创投|投资实习|投资管理|量派投资|研究所|投研|行研|量化|银行|保险|人寿|期货|信托|资管|中金公司|安联投资",
        "trusted": False,
    },
    {
        "mode": "列表",
        "url": "https://www.kysec.cn/index.php?m=content&c=index&a=lists&catid=851",
        "links": "a[href*='a=showjob'][href*='recruitType=12']",
        "selector": ".tx-center.tx-joinc",
        "company": "开源证券",
        "match": "实习|研究所|投研|行研",
        "days": 30,
        "trusted": False,
    },
    {"mode": "官网", "url": "https://www.jiumingfunds.com/j_job.php", "trusted": False},
    {"mode": "官网", "url": "https://sourcecodecap.com/jobs/", "trusted": False},
    {
        "mode": "列表",
        "url": "https://job.hust.edu.cn/searchJob.do?type=4&fbsj=",
        "links": "ul.zplist a[href*='/zpinfo3/']",
        "selector": ".content .txt",
        "match": "证券|券商|基金|资本|创投|投资实习|投资管理|研究所|投研|行研|量化|银行|保险|期货|信托|资管|中金公司|理财",
        "days": 21,
        "trusted": False,
    },
]
PUBLIC.extend(
    [
        {"mode": "官网", "url": GOKU, "trusted": False},
        {"mode": "跟踪", "url": picks.ZJU, "tracked": picks.PICKS, "trusted": False},
    ]
)


PUBLIC.extend({"mode": "官网", "url": url, "trusted": False} for url in RESEARCH)
PUBLIC.append(
    {
        "mode": "列表",
        "url": listing_cards.URL,
        "trusted": False,
        "match": listing_cards.MATCH,
    }
)
PUBLIC.extend(market_jobs.defaults())


def defaults():
    return deepcopy(PUBLIC)


def channel(src):
    return intake.web(src, "").channel


def entry(c, uid):
    for source in c["来源"]:
        if channel(source) == uid:
            return source
    raise ValueError("找不到所选来源，请刷新后重试")


def title(text):
    if (
        not isinstance(text, str)
        or len(text) > 26
        or text != text.strip()
        or re.search(r"[\x00-\x1f\\/@?#]|://", text)
    ):
        raise ValueError("显示名称限 26 字，请勿填写网址、账号或密钥")
    return text


def only_public(c):
    # 换机沿用本机已选的内置来源，不复制旧机的私有订阅、别名和带参数链接。
    public = {channel(s): s for s in defaults()}
    rows = []
    for s in c["来源"]:
        item = public.pop(channel(s), None)
        if item is not None:
            if not s.get("enabled", True):
                item["enabled"] = False
            if not s.get("trusted"):
                item["trusted"] = False
            rows.append(item)
    return rows


def missing(c):
    keys = {channel(s) for s in c["来源"]}
    return [s for s in defaults() if channel(s) not in keys]


def text_sources(c, text):
    """只替换手工录入的简易源，保留未改地址的别名、停用标志和高级源。"""
    prior = {channel(s): s for s in c["来源"] if s.get("simple")}
    kept = [s for s in c["来源"] if not s.get("simple")]
    used = {channel(s) for s in kept}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 2 or parts[0] not in ("订阅", "文章"):
            raise ValueError(f"第 {n} 行请按「订阅 https://…」或「文章 https://…」填写")
        kind, url = parts
        try:
            u = urlsplit(url)
            if (
                not url.startswith("https://")
                or not u.hostname
                or u.port not in (None, 443)
                or u.username is not None
                or u.password is not None
                or re.search(r"[\x00-\x20\\]", url)
                or len(url) > 2000
            ):
                raise ValueError()
        except ValueError:
            raise ValueError(
                f"第 {n} 行请检查 HTTPS 地址，不要包含用户名和密码"
            ) from None
        item = {"mode": kind, "url": url, "simple": True}
        uid = channel(item)
        if uid in used:
            raise ValueError(f"第 {n} 行与已有来源重复")
        kept.append(prior.get(uid, item))
        used.add(uid)
    return kept


def describe(source):
    url = source["url"]
    if url in market_jobs.LISTS:
        return (
            f"如约见公开列表，按{market_jobs.LISTS[url]}的企业申请编号合并。"
            f"每轮读取首屏和最多 {market_jobs.DETAILS} 个新岗位，研究岗优先。"
            "需到企业原站完成网申。"
        )
    if url == picks.ZJU and source["mode"] == "跟踪":
        return f"从 {len(source['tracked'])} 个选定岗位出发，只跟踪同单位的一层实习链接。请到原站核对资格和时效。"
    if source["mode"] == "订阅":
        return "检查已授权的 RSS 或 Atom 订阅。工作台隐藏订阅地址，防止泄露凭据。"
    if source["mode"] == "文章":
        return "仅此篇文章。受限正文或图片识别不清时，补充原文或截图。"
    if source["mode"] == "列表":
        return "在指定公开列表内查找金融实习，再按机构与岗位偏好筛选。"
    return "只提取官网招聘区的实习岗位，不使用页脚咨询地址。"
