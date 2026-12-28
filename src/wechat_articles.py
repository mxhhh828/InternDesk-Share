"""公众号单篇、公开合集与已授权订阅中的静态文章。

只从公开 URL、可见 HTML 和调用者提供的订阅正文读取。域名、链接类型和
参与定位的字段均限定在本模块。不访问账户、登录页面、私有接口或页面脚本。
"""

from __future__ import annotations

import html
import http.client
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from letters import MAIL, clean, norm, split_jobs

HOST = "mp.weixin.qq.com"
BASE = "https://" + HOST
CHINA = timezone(timedelta(hours=8))
_MAX_URL = 4096
_BIZ = re.compile(r"[a-zA-Z0-9_+/-]{1,176}={0,2}")
_SLUG = re.compile(r"[a-zA-Z0-9_-]{6,128}")
_ZERO = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
_ILLEGAL = re.compile(
    r"[\x00-\x20\x7f\\]|%(?:0[0-9a-f]|1[0-9a-f]|7f|5c)", re.IGNORECASE
)
_CANDIDATE = re.compile(
    r"(?<![a-z0-9@#_/?=.&%-])(?:https?(?:://|%3a%2f%2f))?mp\.weixin\.qq\.com"
    r"(?::443)?(?:/s[/?]|%2fs%(?:2f|3f))[a-z0-9._~!$%&*+/:=?#-]{1,4080}"
    r"(?![a-z0-9._~!$%&*+/:=?#-])",
    re.IGNORECASE | re.ASCII,
)
_CONTACT = re.compile(MAIL, re.ASCII)
_REQUIREMENTS = re.compile(
    r"工作内容|职位职责|岗位职责|工作职责|任职资格|任职要求|岗位要求|投递方式|申请方式"
    r"|到岗时间|实习时长|工作地点|每周(?:至少)?[一二三四五六七八九\d]"
)


def _clean_links(value):
    """微信富文本、JSON 导出或网页复制的常见转义形式。"""
    value = _ZERO.sub("", value).replace("\\/", "/")
    value = re.sub(r"\\(?:u0026|x26)(?=[\w%_]+=)", "&", value, flags=re.IGNORECASE)
    # 只转换地址中合法的分隔符，避免把 &copy=、&not= 一类字段误解为 HTML 名称。
    return re.sub(
        r"&(?:amp|#0*38|#x0*26|colon|sol|quest|equals);",
        lambda hit: html.unescape(hit[0]),
        value.replace("&amp;amp;", "&amp;"),
        flags=re.IGNORECASE,
    )


def _parts(raw):
    if not isinstance(raw, str) or len(raw) > _MAX_URL:
        return None
    value = _clean_links(raw.strip())
    if re.match(r"(?:https?%3a%2f%2f)?mp\.weixin\.qq\.com%2f", value, re.IGNORECASE):
        value = _clean_links(unquote(value))
    if re.match(r"(?:\/\/)?mp\.weixin\.qq\.com/", value, re.IGNORECASE):
        value = "https://" + value.removeprefix("//")
    if _ILLEGAL.search(value) or len(value) > _MAX_URL:
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme not in ("https", "http") or parts.netloc.lower() not in (
        HOST,
        HOST + ":443",
    ):
        return None
    return parts


def _query(parts):
    # 部分复制出的 __biz 使用原始 '+'，它是定位符的一部分。
    try:
        return parse_qs(
            parts.query.replace("+", "%2B"), keep_blank_values=True, max_num_fields=100
        )
    except ValueError:
        return {}


def _field(fields, name, pattern):
    options = fields.get(name, [])
    if len(options) != 1 or not re.fullmatch(pattern, options[0]):
        return ""
    return options[0]


def article_url(raw):
    """原文链接的稳定 HTTPS 形式，不保留追踪、用户或会话字段。"""
    parts = _parts(raw)
    if parts is None:
        return ""
    path = unquote(parts.path)
    if path.startswith("/s/") and _SLUG.fullmatch(path[3:]):
        return BASE + path
    if path != "/s":
        return ""
    fields = _query(parts)
    allowed = {
        "__biz": _field(fields, "__biz", _BIZ),
        "mid": _field(fields, "mid", r"[0-9]{1,24}"),
        "idx": _field(fields, "idx", r"[0-9]{1,6}"),
        "sn": _field(fields, "sn", r"[a-zA-Z0-9_-]{1,180}"),
    }
    return BASE + "/s?" + urlencode(allowed) if all(allowed.values()) else ""


def album_url(raw):
    """只标记已有公开合集地址，不拼接或推测未公开的页面编号。"""
    parts = _parts(raw)
    if parts is None or parts.path != "/mp/appmsgalbum":
        return ""
    fields = _query(parts)
    if fields.get("action", ["getalbum"]) != ["getalbum"]:
        return ""
    allowed = {
        "__biz": _field(fields, "__biz", _BIZ),
        "action": "getalbum",
        "album_id": _field(fields, "album_id", r"[0-9]{1,32}"),
    }
    return (
        BASE + "/mp/appmsgalbum?" + urlencode(allowed) if all(allowed.values()) else ""
    )


def _message_text(text):
    # 全角分号和带圈数字经过上游 NFKC 转换后，可能紧贴下一条 URL。
    return re.sub(
        r"(?<![a-z0-9@#_/?=.&%-])(?:岗位|职位|链接|文章|内推|招聘)?[0-9]{1,3}\.?"
        r"(?=https?(?:://|%3a%2f%2f)mp\.weixin\.qq\.com)",
        r"\g<0> ",
        _clean_links(text),
        flags=re.IGNORECASE | re.ASCII,
    )


def _candidates(text):
    for hit in _CANDIDATE.finditer(text):
        url = article_url(hit[0].rstrip(".;!"))
        if url:
            yield hit, url


def links(text, limit=30):
    result = {}
    if isinstance(text, str) and limit > 0:
        for _, url in _candidates(_message_text(text)):
            result[url] = None
            if len(result) >= min(100, limit):
                break
    return list(result)


def clean_article_text(text):
    """可见正文中也不保留微信分享参数，避免它们进入岗位记录或摘要。"""
    if "mp.weixin.qq.com" not in text.lower():
        return text
    return _CANDIDATE.sub(
        lambda hit: article_url(hit[0].rstrip(".;!")) or "[公众号链接已省略]",
        _message_text(text),
    )


def links_only(text):
    """转发附题头、分隔符或短说明时，避免把链接本身另存成一份职位。"""
    if not isinstance(text, str):
        return False
    cleaned = _message_text(text)
    remains = []
    last = 0
    for match, _ in _candidates(cleaned):
        remains.append(cleaned[last : match.start()])
        last = match.end()
    if not last:
        return False
    remains.append(cleaned[last:])
    body = norm(" ".join(remains))
    return not (
        _CONTACT.search(body)
        or re.search(r"https?://|mp\.weixin\.qq\.com/", body, re.IGNORECASE)
        or _REQUIREMENTS.search(body)
    )


_RESTRICTED = re.compile(
    r"请(?:先)?(?:使用|在)微信(?:客户端|中)?打开|环境异常|访问(?:过于频繁|被拦截|异常)"
    r"|请(?:先)?(?:(?:进行|完成|通过)(?:身份|安全|滑动)?验证|登录)|安全验证|需要验证|滑动验证|验证后(?:再|继续)"
    r"|登录后(?:可|查看)|请扫码(?:访问|登录)|验证身份|验证码|captcha|too many requests",
    re.IGNORECASE,
)
_GONE = re.compile(
    r"(?:该|本|此)?(?:内容|文章|链接|图文|页面|消息).{0,8}(?:已删除|被(?:发布者|作者)?删除|不可见|不存在|已过期|已被移除|已屏蔽|无法查看|已下架|已失效|已停止访问)|作者已删除|内容因违规无法查看"
)
_HIDDEN = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)(?:\s|;|!|$)",
    re.IGNORECASE,
)
_ROLE = re.compile(
    r"实习|研究助理|行研|投研|分析师|研究员|研究岗|交易岗|intern(?:ship)?\b",
    re.IGNORECASE,
)
_ORG = re.compile(
    r"证券|基金|资管|创投|资本|信托|银行|研究所|公司|保险|期货|私募|投行|投资|券商|资管|财富|理财|股份|金融|集团|投研部"
)
_NOISE = re.compile(
    r"职责|内容|工作地点|投递(?!岗位)|简历|标题|命名|要求|附件|邮件|格式|待遇"
    r"|每周|实习经历|实习经验|实习时间|实习时长|优先|申请方式|具备|工作时间|到岗时间|曾在|经验|欢迎关注"
    r"|相关专业|岗位福利|证明|补贴|元/|推荐阅读|往期|免责声明|信息汇总|合集|汇总|一览|合辑|精选|清单"
)
_NUMBERED = re.compile(
    r"^\s*(?:【|\[|第)?(?:岗位|职位|实习岗位|实习职位)?(?:[一二三四五六七八九十]{1,3}|\d{1,2})"
    r"(?:[】\]\.\-、:)]|\s+)(?!\d)\s*"
)
_MULTI = re.compile(
    r"合集|汇总|一览|精选|合辑|清单|[0-9一二三四五六七八九十]+[家个条份]实习"
)
_ENDS = re.compile(
    r"^(?:【)?(?:往期推荐|精彩回顾|往期回顾|更多往期|往期文章|推荐阅读|猜你喜欢|免责声明|版权声明|投稿与合作|商务合作)(?:】)?(?:$|[：:\s])"
)
_RECRUITMENT = re.compile(
    r"招聘|实习|内推|简历|行研|投研|研究助理|暑招|春招|秋招|招募|投递|intern(?:ship)?\b",
    re.IGNORECASE,
)
_JOB = re.compile(
    r"职位|岗[位名]|投递|岗位职责|工作内容|任职要求|简历|网申|申请|研究助理|实习生|intern(?:ship)?\b",
    re.IGNORECASE,
)
_APPLY = re.compile(r"网申|申请|投递|应聘|报名|招聘入口|职位详情|加入我们")
_MARKETING = re.compile(
    r"二维码|广告|关注|公众号名片|微信号|logo|头像|扫码|入群|赞赏|分享海报",
    re.IGNORECASE,
)
_POSTER = re.compile(r"海报|招聘|实习|内推|申请|岗位|行研|投研")
_OMISSION = re.compile(
    r"\.{3,}|…|阅读全文|点击查看|查看原文|全文请见|详情请见|仅为摘要|查看详情|原文链接"
)


def _clear_invisible(doc):
    for item in doc.select(
        "script, style, iframe, noscript, template, nav, footer, form, svg, canvas"
    ):
        if item.parent:
            item.decompose()
    for element in doc.select("[hidden], [aria-hidden], [style]"):
        if element.parent and (
            "hidden" in element.attrs
            or element.get("aria-hidden", "").lower() == "true"
            or _HIDDEN.search(element.get("style", ""))
        ):
            element.decompose()


def _missing(doc, *, album=False):
    message = clean(doc.get_text(" ", strip=True)[:1200])
    if _GONE.search(message):
        raise ValueError("公众号内容已失效或被删除，请找仍可查看的原文或截图")
    if _RESTRICTED.search(message):
        raise ValueError("公众号页面需要验证或登录。请在微信查看后补充原文或截图")
    if album:
        raise ValueError(
            "合集未提供可公开读取的文章链接。请复制单篇链接，或添加已授权的 RSS / Atom 订阅"
        )
    raise ValueError("公众号未返回文章正文，请在微信查看后粘贴原文或截图")


def published_date(value, today=None):
    """仅供明确标注的发布字段使用，时区不同则换算至北京时间。"""
    raw = str(value or "").strip()[:100]
    if not raw:
        return None
    if today:
        relative = re.fullmatch(r"(今天|昨天|前天)(?:\s*\d{1,2}:\d{2})?", raw)
        if relative:
            return today - timedelta(days=("今天", "昨天", "前天").index(relative[1]))
    try:
        stamp = datetime.fromisoformat(raw)
    except ValueError:
        try:
            stamp = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError, OverflowError):
            match = re.search(
                r"(?<!\d)(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)", raw
            )
            if match:
                try:
                    return date(*map(int, match.groups()))
                except ValueError:
                    return None
            return None
    try:
        return (stamp.astimezone(CHINA) if stamp.tzinfo else stamp).date()
    except (ValueError, OverflowError):
        return None


def _publication(doc, today):
    for node in doc.select(
        '#publish_time,meta[property="article:published_time"],meta[name="publishdate"],'
        'meta[itemprop="datePublished"],time[pubdate],time[itemprop="datePublished"]'
    ):
        value = (
            node.get("content")
            or node.get("datetime")
            or node.get_text(" ", strip=True)
        )
        stamp = published_date(value, today)
        if stamp:
            return stamp
    return None


def _caption(element, max_length=120):
    if not element:
        return ""
    text = clean(element.get_text(" ", strip=True) or element.get("content", ""))
    return "" if "://" in text or "@" in text else text[:max_length]


def album_items(data, url):
    """只跟进这一页上明确显示的公众号文章，不翻页或拼凑文档地址。"""
    doc = BeautifulSoup(data, "html.parser")
    _clear_invisible(doc)
    visited = set()
    for card in doc.select(
        "a[href],[data-link],[data-url],[data-href],[data-article-url]"
    ):
        title = (
            _caption(card)
            or clean(card.get("aria-label", "") or card.get("title", ""))[:120]
        )
        if not title:
            continue
        for attr in ("href", "data-link", "data-url", "data-href", "data-article-url"):
            href = card.get(attr, "")
            if not href or _ILLEGAL.search(href):
                continue
            try:
                link = article_url(urljoin(url, href))
            except ValueError:
                continue
            if link and link not in visited:
                visited.add(link)
                yield title, link, "", ""
                break
        if len(visited) >= 300:
            break
    if not visited:
        _missing(doc, album=True)


def feed_content(raw, html_text):
    """提取订阅里可见的正文和明确列出的原文，忽略脚本、隐藏链接和跳转服务。"""
    doc = BeautifulSoup(raw, "html.parser")
    _clear_invisible(doc)
    candidates = {}
    for anchor in doc.select("a[href]"):
        url = article_url(anchor["href"])
        if url and (anchor.get_text(strip=True) or anchor.get("title")):
            anchor["href"] = url
            candidates[url] = None
        else:
            try:
                if urlsplit(anchor["href"]).hostname == HOST:
                    del anchor["href"]
            except ValueError:
                del anchor["href"]
    text = clean_article_text(html_text(str(doc)))
    for link in links(text):
        candidates[link] = None
    return text, list(candidates)[:30]


def _has_route(text):
    return bool(_CONTACT.search(norm(text))) or bool(
        _APPLY.search(text) and "https://" in text
    )


def listing(text):
    """订阅或合集中只采集带招聘信息的文章，避免把一般研究文章入库。"""
    return bool(_RECRUITMENT.search(text) and (_JOB.search(text) or _has_route(text)))


def complete_summary(text):
    meaningful = re.sub(r"https?://\S+", "", text)
    return (
        len(meaningful.strip()) >= 100
        and _has_route(text)
        and _REQUIREMENTS.search(meaningful) is not None
        and not _OMISSION.search(meaningful)
    )


def _poster_url(node, has_text):
    caption = (node.get("alt", "") + " " + node.get("title", "")).strip()
    url = (node.get("data-src") or node.get("src") or "").strip()
    if _MARKETING.search(caption) or _ILLEGAL.search(url) or len(url) > 2048:
        return ""
    try:
        parts = urlsplit(url)
        query = parse_qs(parts.query, max_num_fields=50)
    except ValueError:
        return ""
    if (
        parts.scheme != "https"
        or parts.netloc.lower() not in ("mmbiz.qpic.cn", "mmbiz.qlogo.cn")
        or not parts.path.startswith("/")
        or parts.path.startswith("//")
    ):
        return ""
    fmt = (
        node.get("data-type", "") or _field(query, "wx_fmt", r"[a-zA-Z]{1,8}")
    ).lower()
    if fmt and fmt not in ("jpg", "jpeg", "png", "bmp", "tiff"):
        return ""
    width = node.get("data-w") or node.get("width", "")
    pixels = int(width) if re.fullmatch(r"[0-9]{1,6}", width) else None
    if pixels is not None and pixels < 300:
        return ""
    if has_text and not (_POSTER.search(caption) or (pixels or 0) >= 480):
        return ""
    # 微信分享与统计参数、分发签名和会话令牌不在图片请求中保留。
    return f"https://{parts.netloc.lower()}{parts.path}" + (
        "?wx_fmt=" + fmt if "wx_fmt" in query and fmt else ""
    )


def _heading(line):
    raw = norm(line)
    if len(raw) > 85 or _NOISE.search(raw) or re.search(r"@|https?://|。", raw):
        return False
    return _ROLE.search(raw) and bool(
        _ORG.search(raw)
        or _NUMBERED.match(raw)
        or raw.startswith(("【", "岗位", "职位"))
    )


def _trim_footer(lines):
    contact = False
    for i, line in enumerate(lines):
        if contact and _ENDS.search(line):
            return lines[:i]
        if _has_route(line):
            contact = True
    return lines


_ISSUER = re.compile(
    "证券|基金|资管|创投|资本|信托|银行|研究所|公司|保险|期货|私募|投行|券商|财富|理财|股份|集团"
)
_SHARED_MAIL = re.compile(
    r"^(?:【)?(?:统一|全部岗位|所有岗位|以上岗位|各岗位)(?:均|统一)?(?:请)?"
    r"(?:投递方式|简历投递|投递邮箱|申请方式|报名方式|投递至|发送|联系邮箱|邮箱|投递)"
)
_CONDITIONS = re.compile(
    "截止|标题|命名|到岗|每周|毕业|统一|工作地点|实习时长|地点|格式|附件|主题|正文"
)
_SEASON = re.compile("寒假|暑假|寒期|暑期|冬季|夏季")


def _headings(lines):
    """机构与岗位可能各占一行，也可能是同一行，连续题头只算一个岗位。"""
    heads = []
    skip = -1
    for i, line in enumerate(lines):
        if i <= skip or _NOISE.search(line):
            continue
        if _heading(line):
            heads.append(i)
        elif i + 1 < len(lines) and len(line) <= 45 and _ISSUER.search(line):
            following = lines[i + 1]
            if (
                len(following) <= 55
                and _ROLE.search(following)
                and not _NOISE.search(following)
                and not re.search(r"@|https?://|。", line + following)
                and not _ISSUER.search(following)
                and not _NUMBERED.match(norm(following))
            ):
                heads.append(i)
                skip = i + 1
                continue
            continue
        else:
            continue
        if (
            i + 1 < len(lines)
            and _heading(lines[i + 1])
            and lines[i + 1].startswith(("岗位", "职位"))
        ):
            skip = i + 1
    return heads


def _with_common(chunk, prefix, footer):
    heading, _, detail = chunk.partition("\n")
    # 仅继承真实写在共享区域中的单位和条件，不把一个岗位的邮箱分给下一个。
    if (
        prefix
        and len(prefix[0]) <= 42
        and _ISSUER.search(prefix[0])
        and not _ISSUER.search(heading)
        and not _ROLE.search(prefix[0])
        and not _NOISE.search(prefix[0])
    ):
        heading = prefix[0] + " · " + heading
    rules = [
        line
        for line in prefix
        if _CONDITIONS.search(line) or _REQUIREMENTS.search(line)
    ]
    return "\n".join(filter(None, [heading, *rules, detail, footer]))


def _blocks(text):
    """每段有自己的申请方式才以标题切分；共用联系方式交由既有规则处理。"""
    lines = _trim_footer([line.strip() for line in text.splitlines() if line.strip()])
    if not lines:
        return []
    heads = _headings(lines)
    if 1 < len(heads) <= 100:
        prefix = lines[: heads[0]]
        chunks = [
            "\n".join(lines[i:j]) for i, j in zip(heads, heads[1:] + [len(lines)])
        ]
        if not _has_route("\n".join(prefix)):
            if all(_has_route(block) for block in chunks):
                return [_with_common(block, prefix, "") for block in chunks]
            # 当且仅当明确说明统一投递，且所有岗位中都没有单独的收件方式，才共享邮箱。
            start = next(
                (
                    i
                    for i in range(heads[-1] + 1, len(lines))
                    if _SHARED_MAIL.match(lines[i])
                ),
                None,
            )
            if start is not None:
                footer = "\n".join(lines[start:])
                chunks[-1] = "\n".join(lines[heads[-1] : start])
                if len(set(_CONTACT.findall(norm(footer)))) == 1 and all(
                    not _has_route(block) and "\n" in block for block in chunks
                ):
                    return [_with_common(block, prefix, footer) for block in chunks]
    whole = "\n".join(lines)
    parts = list(split_jobs(whole))
    if len(parts) > 1:
        return parts
    return [whole]


def prepare_body(title, text, published=None):
    """每个岗位保留自己的入职要求，发文时间只写入有专门标签的行。"""
    portions = []
    for segment in re.split(r"(?m)^\s*(?:-{3,}|={3,}|#{3,})\s*$", text):
        portions.extend(_blocks(segment))
    result = []
    title_seasons = set(_SEASON.findall(title))
    common_season = len(title_seasons) == 1 and not (
        set(_SEASON.findall(text)) - title_seasons
    )
    for body in portions:
        first = body.splitlines()[0]
        if (
            len(portions) == 1
            and title
            and title != first
            and not _MULTI.search(title)
            and (not _heading(first) or _ORG.search(title) and not _ORG.search(first))
        ):
            body = title + "\n" + body
        elif common_season and not _SEASON.search(body):
            line, _, rest = body.partition("\n")
            body = f"{line}\n原帖：{title}\n{rest}".rstrip()
        if published:
            line, _, rest = body.partition("\n")
            if not re.search(r"(?m)^发布于[:：]\s*20\d{2}-\d{2}-\d{2}$", body[:400]):
                body = f"{line}\n发布于：{published.isoformat()}\n{rest}".rstrip()
        if body and body not in result:
            result.append(body)
    return "\n---\n".join(result)


def read(doc, url, *, today, html_text, fetch, ocr, metadata):
    """按图片在正文中的位置插入本机 OCR，避免两张海报共用最后一个邮箱。"""
    _clear_invisible(doc)
    root = doc.select_one("#js_content")
    if root is None:
        _missing(doc)
    preview = clean(root.get_text(" ", strip=True)[:350])
    if (
        len(preview) < 180
        and not _has_route(preview)
        and (_GONE.search(preview) or _RESTRICTED.search(preview))
    ):
        _missing(root)
    title = _caption(doc.select_one("#activity-name,h1")) or _caption(
        doc.select_one('meta[property="og:title"]')
    )
    published = _publication(doc, today)
    author = _caption(doc.select_one("#js_name,.rich_media_meta_nickname"), 50)
    metadata.update(
        title=title, author=author, published=published.isoformat() if published else ""
    )
    for anchor in root.select("a[href]"):
        href = anchor.get("href", "").strip()
        try:
            target = urljoin(url, href)
            if urlsplit(target).hostname == HOST:
                cleaned = article_url(target)
                if cleaned:
                    anchor["href"] = cleaned
                else:
                    del anchor["href"]
        except ValueError:
            del anchor["href"]
    try:
        text = html_text(str(root), "#js_content", url)
    except ValueError:
        _missing(root)
    has_text = _has_route(text)
    seen = set()
    bad_images = 0
    for image in root.select("img"):
        link = _poster_url(image, has_text)
        if not link or link in seen:
            continue
        if len(seen) >= 4:
            metadata["extra_posters"] = True
            break
        seen.add(link)
        try:
            result = ocr(fetch(link))
        except (
            ValueError,
            OSError,
            RuntimeError,
            ImportError,
            http.client.HTTPException,
        ):
            bad_images += 1
            continue
        if not isinstance(result, str) or not result.strip() or result.strip() in text:
            continue
        if _RECRUITMENT.search(result) or _has_route(result):
            para = doc.new_tag("p")
            para.string = "\n" + result.strip() + "\n"
            image.replace_with(para)
            metadata["ocr"] = True
    if metadata.get("ocr"):
        text = html_text(str(root), "#js_content", url)
    if bad_images:
        metadata["failed_posters"] = bad_images
    if (
        seen
        and not has_text
        and not metadata.get("ocr")
        and not _REQUIREMENTS.search(text)
    ):
        raise ValueError("公众号海报未识别出岗位，请另存清晰截图后导入")
    if len(text.strip()) < 20 and not _has_route(text):
        raise ValueError("公众号正文过短或只有图片，请补充原文或截图")
    if len(text) > 200_000:
        raise ValueError("公众号正文过长，请按招聘机构分段补充")
    result = prepare_body(title, clean_article_text(text), published)
    if not result:
        raise ValueError("未找到公众号职位正文，请补充原文或截图")
    metadata["jobs"] = 1 + result.count("\n---\n")
    return result
