"""白名单企业的公开实习摘要。仅供本地核对，企业网站只作为人工网申链接。

由调用方传入单次 HTTPS、禁止跳转且限制正文大小的 fetch(url)。本模块不登录、
不执行浏览器脚本，也不会请求网申网站。四家单位使用同一个限速和退避时钟。
"""

import json
import math
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from fnmatch import fnmatchcase
from urllib.error import HTTPError
from urllib.parse import unquote

from bs4 import BeautifulSoup
from letters import clean, key, norm

HOST = "www.ruyuejian.com"
BASE = "https://" + HOST
ROBOTS = BASE + "/robots.txt"
LISTS = {
    BASE + "/company/cicc-social": "中金公司",
    BASE + "/company/guosen-intern/campus": "国信证券",
    BASE + "/company/b3-gffund-campus": "广发基金",
    BASE + "/company/xyzq-social": "兴业证券",
}
DAYS = 21
CARDS = 30
DETAILS = 4
INTERVAL = 2.0
NOTE = "如约见公开岗位摘要，仅供人工网申。请到企业原帖核对在招状态、地点与材料。"
CN = timezone(timedelta(hours=8))

_UUID = r"[a-fA-F0-9]{8}-(?:[a-fA-F0-9]{4}-){3}[a-fA-F0-9]{12}"
_JOB = re.compile(re.escape(BASE) + r"/job/(" + _UUID + r")")
# 公共招聘平台必须同时匹配机构、租户、单岗路径和参数，不接收任意附加参数。
_TARGETS = {
    "中金公司": re.compile(
        r"https://(cicc\.zhiye\.com)/(?:custom/(?:projectxq\?hideMenu=1&jc=3|summerxq\?hideMenu=1&jc=4)&|social/detail\?)jobAdId=("
        + _UUID
        + r")"
    ),
    "国信证券": re.compile(
        r"https://(guosen\.zhiye\.com)/intern/detail\?jobAdId=(" + _UUID + r")"
    ),
    "广发基金": re.compile(
        r"https://(gffunds\.jobs\.feishu\.cn)/833056/position/([0-9]{19})/detail"
    ),
    "兴业证券": re.compile(
        r"https://(wecruit\.hotjob\.cn)/SU68fb2499b7da1347a9dd852c/pb/posDetail\.html\?postId=([a-fA-F0-9]{24})&postType=campus"
    ),
}


def defaults():
    return [
        {
            "mode": "列表",
            "url": url,
            "alias": "如约见 · " + name,
            "days": DAYS,
            "trusted": False,
            "enabled": True,
        }
        for url, name in LISTS.items()
    ]


def validate(src):
    if (
        not isinstance(src, dict)
        or src.get("mode") != "列表"
        or not isinstance(src.get("url"), str)
        or src["url"] not in LISTS
        or src.get("trusted", False) is not False
        or type(src.get("enabled", True)) is not bool
        or type(src.get("days", DAYS)) is not int
        or not 1 <= src.get("days", DAYS) <= 90
    ):
        raise ValueError("如约见仅支持已核验企业的公开列表、1 至 90 天窗口和人工网申")


def allowed_url(url):
    """只有规则文件、固定列表、本站岗位单页可交给网络读取层。"""
    return (
        isinstance(url, str)
        and len(url) <= 160
        and (url == ROBOTS or url in LISTS or bool(_JOB.fullmatch(url)))
    )


def _target(url):
    if not isinstance(url, str) or not 1 <= len(url) <= 260:
        return "", ""
    path, sep, query = url.partition("?")
    link = path + sep + "&".join(sorted(query.split("&")))
    for company, pattern in _TARGETS.items():
        match = pattern.fullmatch(link)
        if match:
            return company, match[1] + ":" + match[2].lower()
    return "", ""


def canonical(url):
    """统一企业岗位键。中金两个项目入口共用同一 jobAdId。非已核验入口返回空串。"""
    return _target(url)[1]


def company_for(url):
    """校验域名、租户和路径后返回机构简称，无法校验时返回空串。"""
    return _target(url)[0]


class _Paused(ValueError):
    pass


class _Mismatch(ValueError):
    """仅携带固定核对提示。不能将页面内容或回调异常原文写入日志。"""


def _matches(path, pattern):
    pattern = unquote(pattern)
    return fnmatchcase(path, pattern[:-1] if pattern.endswith("$") else pattern + "*")


def _policy(text):
    """仅接受明确开放的路径。通用组和本客户端专属组有任一限制即从严处理。"""
    if (
        not isinstance(text, str)
        or not 0 < len(text) <= 64000
        or "<html" in text.lower()
    ):
        raise _Paused("没有可核对的 robots 规则，本轮暂停")
    agents = []
    has_rules = False
    allows = []
    blocks = []
    delay = INTERVAL
    for line in text.lstrip("\ufeff").splitlines():
        field, _, val = line.partition("#")[0].partition(":")
        field, val = field.lower().strip(), val.strip()
        if field == "user-agent":
            if has_rules:
                agents = []
                has_rules = False
            agents.append(val.lower())
            continue
        if field not in ("allow", "disallow", "crawl-delay", "request-rate"):
            continue
        has_rules = True
        if not any(a == "*" or a.partition("/")[0] == "interndesk" for a in agents):
            continue
        if field in ("allow", "disallow"):
            if val:
                (blocks if field == "disallow" else allows).append(val)
            continue
        try:
            if field == "request-rate":
                count, seconds = val.split("/")
                value = float(seconds) / int(count)
            else:
                value = float(val)
            if not math.isfinite(value) or value < 0 or value > 30:
                raise ValueError
            delay = max(delay, value)
        except (ValueError, ZeroDivisionError, OverflowError):
            raise _Paused("站点要求的访问间隔已变更，请人工确认后再检查") from None
    if not allows:
        raise _Paused("robots 未明确开放内容页，本轮暂停")
    return allows, blocks, delay


def _retry_after(exc):
    value = str((exc.headers or {}).get("Retry-After", "")).strip()
    if re.fullmatch("[0-9]{1,10}", value):
        return int(value)
    try:
        return parsedate_to_datetime(value).timestamp() - time.time()
    except (ValueError, OverflowError, OSError, TypeError, IndexError):
        return 0


class _Gate:
    """同一个进程只允许一个在途请求。上次返回后等待至少两秒。"""

    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.lock = threading.Lock()
        self.clock = clock
        self.sleep = sleep
        self.ready = self.until = self.recheck = 0
        self.delay = INTERVAL
        self.rules = None

    def _get(self, url, fetch):
        wait = self.ready - self.clock()
        if wait > 0:
            self.sleep(wait)
        try:
            page = fetch(url)
        except HTTPError as exc:
            if exc.code in (401, 403, 407, 429, 451, 503):
                self.until = self.clock() + max(3600, _retry_after(exc))
                raise _Paused(f"HTTP {exc.code}，已暂停全站检查，不重试") from None
            raise
        finally:
            self.ready = self.clock() + self.delay
        if isinstance(page, bytes):
            page = page.decode("utf-8-sig")
        if not isinstance(page, str) or not page or len(page) > 5 * 1024 * 1024:
            raise ValueError("未取得有效的公开页面")
        return page

    def read(self, url, fetch):
        if not allowed_url(url) or url == ROBOTS:
            raise ValueError("不是允许读取的公开职位地址")
        with self.lock:
            if self.clock() < self.until:
                raise _Paused("如约见尚在退避期，本轮不再请求")
            if self.clock() >= self.recheck or self.rules is None:
                try:
                    allows, blocks, self.delay = _policy(self._get(ROBOTS, fetch))
                except _Paused:
                    self.until = max(self.until, self.clock() + 3600)
                    raise
                except Exception as exc:  # noqa: BLE001 任何规则页错误均禁止继续访问。
                    self.until = self.clock() + 3600
                    why = (
                        f"HTTP {exc.code}" if isinstance(exc, HTTPError) else "读取失败"
                    )
                    raise _Paused("robots " + why + "，未访问列表或岗位详情") from None
                self.ready = max(self.ready, self.clock() + self.delay)
                self.recheck = self.clock() + 3600
                self.rules = allows, blocks
            allows, blocks = self.rules
            path = url[len(BASE) :]
            if not any(_matches(path, p) for p in allows) or any(
                _matches(path, p) for p in blocks
            ):
                raise _Paused("站点当前不允许该内容路径，本轮暂停")
            page = self._get(url, fetch)
            doc = BeautifulSoup(page, "html.parser")
            if any(
                re.search(
                    r"登录后|请先登录|访问受限|访问验证|安全验证|人机验证|验证码|captcha|access denied|too many requests|just a moment",
                    _text(t),
                    re.IGNORECASE,
                )
                for t in doc.select("title, h1")
            ) or doc.select_one('form input[type="password"]'):
                self.until = self.clock() + 3600
                raise _Paused("页面需登录或验证，已暂停全站检查")
            return doc


_GATE = _Gate()
_INTERNSHIP = re.compile(r"实习|\bintern(?:ship)?s?\b", re.IGNORECASE)
_RESEARCH = re.compile(
    r"研究|投研|行研|量化|分析师|策略|基本面|research|quant", re.IGNORECASE
)
_FINANCE = re.compile(
    r"权益|证券|基金|资管|资产管理|股权|投资|投行|并购|融资|固收|债券|信用|交易|金融|衍生品|风险管理|承销|自营|期货|资本市场|investment|trading|portfolio",
    re.IGNORECASE,
)
_OTHER = re.compile(
    r"人力资源|薪酬|招聘运营|客服|行政助理|法务|文秘|美团|互联网公司|软件开发|前端开发"
)
_CLOSED = re.compile(
    r"已下架|已结束|已关闭|已过期|已招满|已截止|停止招聘|停止投递|暂停招聘|不再接受申请"
)
_CUTOFF = re.compile(
    r"(?:投递|网申|报名|申请)截止(?:日期|时间|日)?\s*[:为至]?\s*(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)"
)
_CONTACT = re.compile(
    r"[@＠]|(?:https?://|www\.|mailto:)|微信|邮箱|QQ\s*\d|二维码|联系方式|1[3-9]\d{9}|保证金|付费|收费|验证码",
    re.IGNORECASE,
)
_DATE = re.compile(r"(?<!\d)(20\d{2}/\d{2}/\d{2})(?!\d)")


def _text(node):
    return clean(norm(node.get_text(" ", strip=True))) if node else ""


def _field(value, size):
    if not isinstance(value, str):
        raise _Mismatch("岗位标题或地点的格式无法核对")
    text = clean(norm(value))
    if (
        not text
        or len(text) > size
        or re.search(r"[\x00-\x1f<>\\]", text)
        or _CONTACT.search(text)
    ):
        raise _Mismatch("岗位标题或地点含联系方式或格式异常")
    return text


@dataclass(frozen=True)
class Card:
    company: str
    title: str
    detail: str
    original: str
    identity: str
    updated: date

    def priority(self):
        return (
            not bool(_RESEARCH.search(self.title)),
            "/summerxq?" in self.original,
            -self.updated.toordinal(),
        )


def _card(link, company, day, days):
    title = _text(link)
    if (
        not _INTERNSHIP.search(title)
        or _OTHER.search(title)
        or not (_RESEARCH.search(title) or _FINANCE.search(title))
    ):
        return None
    title = _field(title, 105)
    card = link.find_parent("li")
    if not card or len(card.select("h3 a[href]")) != 1:
        raise ValueError("单条列表记录无法定位")
    if _CLOSED.search(_text(card)):
        return None
    dates = set(_DATE.findall(_text(card)))
    if len(dates) != 1:
        raise ValueError("列表更新日期缺失或不唯一")
    updated = date.fromisoformat(dates.pop().replace("/", "-"))
    if not 0 <= (day - updated).days <= days:
        return None
    path = link.get("href", "")
    detail = BASE + path if path.startswith("/job/") else path
    if not _JOB.fullmatch(detail):
        raise ValueError("岗位详情路径不符合白名单")
    buttons = [a["href"] for a in card.select("a[href]") if _text(a) == "查看原帖"]
    if len(buttons) != 1:
        raise ValueError("没有唯一的企业原帖")
    employer, identity = _target(buttons[0])
    if employer != company:
        raise ValueError("原帖与招聘企业不一致")
    return Card(company, title, detail, buttons[0], identity, updated)


def _posting(doc):
    rows = []
    for tag in doc.select('script[type="application/ld+json"]'):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, RecursionError):
            continue
        entries = data if isinstance(data, list) else [data]
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            entries += data["@graph"]
        rows.extend(
            x for x in entries if isinstance(x, dict) and x.get("@type") == "JobPosting"
        )
    if len(rows) != 1:
        raise _Mismatch("岗位结构化记录缺失或不唯一")
    return rows[0]


def _posted(value):
    if not isinstance(value, str):
        raise _Mismatch("岗位缺少发布日期")
    try:
        if re.fullmatch(r"20\d\d-\d\d-\d\d", value):
            return date.fromisoformat(value)
        if re.fullmatch(
            r"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)", value
        ):
            return datetime.fromisoformat(value).astimezone(CN).date()
    except ValueError:
        pass
    raise _Mismatch("岗位发布日期格式不明")


_OTHER_JOBS = re.compile(r"其他岗位|相关岗位|推荐岗位|其他在招岗位|同类在招岗位")
_HEADING = re.compile(
    r"(?:^|[。;【\[\s])(?:主要职责|岗位职责|工作职责|实习职责|职位职责|职责描述|职位描述|工作内容|实习内容|(?:job )?responsibilities)\s*[:】\]]",
    re.IGNORECASE,
)
_STOP = re.compile(
    r"任职|岗位要求|资格要求|职位要求|实习要求|申请条件|应聘条件|学历要求|招聘要求|公司简介|公司介绍|企业简介|投递方式|申请方式|联系方式|职位类别|\b(?:qualifications|requirements|how to apply)\b",
    re.IGNORECASE,
)
_QUALIFICATIONS = re.compile(
    r"学历|毕业|学位|每周|本科|硕士|博士|优先|全日制|研究生|大[一二三四]|个月|在读|在校生|熟练|熟悉|具备|要求|能力|擅长|掌握|为佳|经验者|兴趣|应聘|简历|截止|招聘人数|网址|^(?:良好|较强|优秀|能独立|能够|具有|拥有)|\b(?:degree|bachelor|master|undergraduate|graduate|pursuing|available|months?|proficient|familiar(?:ity)?|deadline|resume|skills?|ability|experience|excellent|able to)\b",
    re.IGNORECASE,
)
_INTRO = re.compile(
    r"创立于|成立于|(?:本司|我司|公司|团队)(?:是|为一家|专注|主营|致力|总部|成立|提供|从事)|[<>]"
)
_WORK = re.compile(
    r"协助|负责|支持|参与|整理|收集|搜集|汇总|跟踪|分析|统计|搭建|调研|撰写|编写|复盘|维护|构建|归因|遴选|选股|验证|回测|建模|评估|筛选|更新|测算|挖掘|执行"
)
_TOPIC = re.compile(
    r"证券|基金|行业|市场|投资|策略|宏观|权益|上市|个股|基本面|财务|模型|数据|资料|报告|研报|企业|公司|调研|研究|风险|投行|承销|融资|尽调|信用|债券|交易|定价|组合|金融|归因|回归|项目|资产|指数|产[业品]"
)
_EN_WORK = re.compile(
    r"\b(?:track|monitor|assist|support|prepare|conduct|review|collect|compile|update|maintain|analy[sz]e|build|perform|model|evaluate|develop|backtest)\b",
    re.IGNORECASE,
)
_EN_TOPIC = re.compile(
    r"\b(?:macroeconomics?|macro|assets?|financial|investments?|markets?|funds?|equities|equity|transactions?|trading|industr(?:y|ies)|data|reports?|research|models?|portfolios?|due diligence|risk|strateg(?:y|ies)|valuations?|credit|bonds?|indicators?)\b",
    re.IGNORECASE,
)
_DIRECT_RESEARCH = re.compile(
    r"(?:^|,)\s*(?:深入|开展|重点|持续)?研究(?![生员所部岗])[^。;]{0,18}(?:金融|证券|市场|个股|行业|人工智能|投资|资产|策略|基金|宏观|公司|产业|债券|权益|指数)"
)


def _fragments(text):
    for section in re.split(
        r"[。;•\n]|(?:^|(?<=[。;•\s]))(?:[1-9]\d?|[一二三四五六七八九十])(?:、|\.(?!\d))\s*",
        text,
    ):
        if _CONTACT.search(section) or _INTRO.search(section):
            continue
        # 一句话偶尔混有年级或时长，只剥离该分句，保留可独立核对的职责。
        clauses = section.split(",") if _QUALIFICATIONS.search(section) else [section]
        for clause in clauses:
            clause = clause.strip()
            if len(clause) < 7 or _QUALIFICATIONS.search(clause):
                continue
            if len(clause) > 50:
                end = max(clause.rfind(c, 18, 49) for c in (",", "、", " "))
                clause = clause[: end if end > 0 else 49] + "…"
            # 中英文各自核对动作与金融对象。原文摘取，不翻译或补写。
            if (
                _DIRECT_RESEARCH.search(clause)
                or (_WORK.search(clause) and _TOPIC.search(clause))
                or (_EN_WORK.search(clause) and _EN_TOPIC.search(clause))
            ):
                yield clause


def _duties(text):
    """取可核对的短职责片段，绝不把任职资格当作申请人信息或自动淘汰条件。"""
    heading = _HEADING.search(text)
    if heading:
        text = text[heading.end() :]
    text = _STOP.split(text, maxsplit=1)[0]
    pieces = []
    for section in _fragments(text):
        if pieces and len(pieces[0]) + len(section) >= 64:
            break
        if section not in pieces:
            pieces.append(section)
        if len(pieces) == 2:
            break
    if not pieces:
        raise _Mismatch("未核到明确的实习职责")
    return "；".join(pieces)


def _detail(doc, card, day, days):
    posting = _posting(doc)
    names = doc.select("h1")
    org = posting.get("hiringOrganization")
    identifier = posting.get("identifier")
    if (
        len(names) != 1
        or _text(names[0]) != card.title
        or _field(posting.get("title"), 105) != card.title
        or not isinstance(org, dict)
        or org.get("name") != card.company
        or posting.get("url") != card.detail
        or not isinstance(identifier, dict)
        or identifier.get("value") != card.detail.rsplit("/", 1)[-1]
    ):
        raise _Mismatch("详情和列表的标题、企业或岗位编号不一致")
    employment = posting.get("employmentType")
    if not isinstance(employment, str) or not employment.strip():
        raise _Mismatch("岗位详情缺少工作性质，无法确认实习")
    if employment != "INTERN":
        return ""
    stamp = _posted(posting.get("datePosted"))
    if not 0 <= (day - stamp).days <= days:
        return ""
    headings = [t for t in doc.select("h2") if _text(t) == "岗位描述"]
    block = headings[0].find_next_sibling() if len(headings) == 1 else None
    desc = posting.get("description")
    if (
        not block
        or block.name != "div"
        or block.select_one("footer,aside,h1,h2,h3,form")
        or not isinstance(desc, str)
    ):
        raise _Mismatch("没有独立的岗位描述")
    body = _text(block)
    if not 16 <= len(body) <= 12000 or re.sub(r"\s+", "", body) != re.sub(
        r"\s+", "", norm(desc)
    ):
        raise _Mismatch("可见职责与结构化描述不符")
    body = _OTHER_JOBS.split(body, maxsplit=1)[0]
    if _CLOSED.search(body):
        return ""
    # 只对正文中明确写出的唯一网申截止日期判断是否已经过期。
    cutoffs = set(_CUTOFF.findall(body))
    if len(cutoffs) == 1:
        try:
            if date(*map(int, cutoffs.pop())) < day:
                return ""
        except ValueError:
            raise _Mismatch("正文中的网申截止日期无法核对") from None
    targets = [
        a["href"]
        for a in doc.select("a[href]")
        if not a.find_parent(["footer", "nav"])
        and _text(a).startswith("查看原帖并投递")
    ]
    if targets != [card.original] or canonical(targets[0]) != card.identity:
        raise _Mismatch("没有与列表一致的唯一企业网申入口")
    raw = [
        f"{card.company} · {card.title}",
        f"公司名称：{card.company}",
        "工作性质：实习",
        f"发布日期：{stamp.isoformat()}",
    ]
    loc = posting.get("jobLocation")
    address = loc.get("address") if isinstance(loc, dict) else None
    if isinstance(address, dict) and address.get("addressLocality"):
        raw.append("工作地点：" + _field(address["addressLocality"], 90))
    # 聚合页的 validThrough 在多家样本中为同一个滚动日期，不是企业截止日。
    raw.extend(["岗位职责摘要：" + _duties(body), "网申入口：" + card.original])
    return "\n".join(raw)


def collect(src, day, days, save, report, seen, fetch, issue):
    """一个固定企业首屏，最多四个未读单岗。仅成功处理后写入历史。"""
    validate(src)
    if not src.get("enabled", True):
        report("该企业公开列表已关闭")
        return
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("请检查来源有效天数")
    url = src["url"]
    company = LISTS[url]
    doc = _GATE.read(url, fetch)
    links = [
        link
        for link in doc.select("li h3 a[href]")
        if not link.find_parent(["footer", "nav", "aside"])
        and link["href"].startswith(("/job/", BASE + "/job/"))
    ][:CARDS]
    if not links:
        raise ValueError("未找到公开岗位列表，请核对页面结构")
    candidates = []
    owners = {}
    invalid = duplicates = 0
    for link in links:
        try:
            card = _card(link, company, day, days)
        except (ValueError, TypeError, KeyError, AttributeError):
            invalid += 1
            continue
        if not card:
            continue
        candidates.append(card)
        owners.setdefault(card.detail, set()).add((card.identity, card.title))
    unique = {}
    for card in candidates:
        # 同一详情页若被标为不同的企业岗位，不选其一，也不重复访问。
        if len(owners[card.detail]) != 1:
            invalid += 1
            continue
        prior = unique.get(card.identity)
        if prior:
            duplicates += 1
            if prior.priority() <= card.priority():
                continue
        unique[card.identity] = card
    if invalid:
        issue(url, f"有 {invalid} 条实习摘要的日期、标题或企业入口无法核对，已跳过")
    opened = skipped = added = failed = 0
    unread = []
    for card in sorted(unique.values(), key=lambda c: c.priority()):
        token = "如约见:" + key(card.identity)
        filtered = f"跳过:{card.updated}:{days}"
        try:
            previous = seen(token)
        except Exception:  # noqa: BLE001 查重失效的单条不能重复入库。
            failed += 1
            issue(card.detail, "本地历史读取失败，本条暂缓")
            continue
        if previous and (not str(previous).startswith("跳过:") or previous == filtered):
            skipped += 1
            continue
        unread.append((card, token, filtered))
    for card, token, filtered in unread[:DETAILS]:
        opened += 1
        stage = "详情读取失败"
        try:
            page = _GATE.read(card.detail, fetch)
            stage = "详情结构核对失败"
            raw = _detail(page, card, day, days)
            stage = "本地入库或历史记录失败"
            if raw:
                added += save(raw, card.detail, NOTE) or 0
            seen(token, "1" if raw else filtered)
        except _Paused as exc:
            failed += 1
            issue(card.detail, str(exc))
            break
        except _Mismatch as exc:
            failed += 1
            issue(card.detail, f"{exc}，请打开原页核对")
        except Exception as exc:  # noqa: BLE001 单个岗位的解析和入库回调失败不影响其余记录。
            failed += 1
            if isinstance(exc, HTTPError):
                stage = f"详情读取失败，HTTP {exc.code}"
            issue(card.detail, stage + "，下轮重新核对")
        else:
            issue(card.detail, "")
    note = f"{company} 首屏 {len(links)} 条，近 {days} 天实习候选 {len(unique)} 条，合并 {duplicates} 条，已读 {skipped} 条，核对详情 {opened} 页，新增 {added} 条，异常 {invalid + failed} 条"
    if len(unread) > opened:
        note += f"，余下 {len(unread) - opened} 条待下轮核对"
    report(note)
