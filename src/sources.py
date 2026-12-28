import gzip
import http.client
import io
import ipaddress
import re
import socket
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib import parse, request

from bs4 import BeautifulSoup

import chat_export
import company_sites
import listing_cards
import market_jobs
import picks
import public_posts
import sheets
import web_limits
import wechat_articles as wechat
import windows_io
from letters import MAIL, clean, key, norm

MAX = 5 * 1024 * 1024
CN = timezone(timedelta(hours=8))


def now():
    return datetime.now(CN)


def check_url(url):
    u = parse.urlsplit(url)
    # 这两个入口只保留原文跳转和人工补录，不经脚本读取，也不跟随到这些域名的跳转。
    if any(
        (u.hostname or "").rstrip(".") == domain
        or (u.hostname or "").rstrip(".").endswith("." + domain)
        for domain in ("jinliqiuzhi.com", "qzzyd.com")
    ):
        raise ValueError("此站仅作原文跳转。请在浏览器查看，并补充可用的岗位文字。")
    if (u.hostname or "").rstrip(".") == wechat.HOST and url not in (
        wechat.article_url(url),
        wechat.album_url(url),
    ):
        raise ValueError("只读取公众号公开文章或合集，请去掉登录和分享参数")
    if u.hostname == market_jobs.HOST and not market_jobs.allowed_url(url):
        raise ValueError("请使用已核验的公开列表，其他地址只支持人工查看")
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username
        or u.password
        or u.port not in (None, 443)
    ):
        raise ValueError("只支持公开 HTTPS 地址")
    # Some local DNS proxies resolve to the benchmark range. Only accept that
    # range for the built-in hosts, still requiring a valid HTTPS certificate.
    for a in socket.getaddrinfo(u.hostname, 443):
        ip = ipaddress.ip_address(a[4][0])
        if ip.is_global:
            continue
        if ip not in ipaddress.ip_network("198.18.0.0/15"):
            raise ValueError("非公网地址")
        # 该站只能处理解析器明确定义的 HTTPS 单篇新闻地址，包括重定向的落点。
        if public_posts.SINA.fullmatch(url) or market_jobs.allowed_url(url):
            continue
        if u.hostname in (
            *company_sites.HOSTS,
            "streetintern.com",
            "career.cuhk.edu.cn",
            "career.nankai.edu.cn",
            "mp.weixin.qq.com",
            "mmbiz.qpic.cn",
            "mmbiz.qlogo.cn",
            "itf.sjtu.edu.cn",
            "bs-cdc.ecust.edu.cn",
            "career.muc.edu.cn",
            "ejob.dhu.edu.cn",
            "job.hust.edu.cn",
            "www.kysec.cn",
            "www.career.zju.edu.cn",
        ):
            continue
        raise ValueError("非公网地址")
    return u


class Redirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        origin = parse.urlsplit(req.full_url).hostname
        target = parse.urlsplit(newurl).hostname
        if origin in ("mmbiz.qpic.cn", "mmbiz.qlogo.cn"):
            raise ValueError("海报地址已变更，请直接补充截图")
        if origin == wechat.HOST or target == wechat.HOST:
            # 不跟进登录、验证、跳转服务，公开文章只能跳到公开文章。
            canonical = (
                wechat.album_url(newurl)
                if wechat.album_url(req.full_url)
                else wechat.article_url(newurl)
            )
            if not canonical:
                raise ValueError(
                    "公众号页面需要验证或登录，请在微信查看后粘贴原文或截图"
                )
            newurl = canonical
        if target == market_jobs.HOST:
            raise ValueError("该列表请从已配置的公开入口读取")
        web_limits.check(newurl)
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def market_page(url):
    if not market_jobs.allowed_url(url):
        raise ValueError("请核对企业和公开列表地址")
    return decode(fetch_once(url, fixed=True))


def fetch(url):
    for attempt in range(3):
        try:
            return fetch_once(url)
        except request.HTTPError as e:
            if e.code not in (502, 503, 504) or attempt == 2 or web_limits.delay(e):
                raise
        except (OSError, ConnectionError, http.client.IncompleteRead):
            if attempt == 2:
                raise
        time.sleep(1 + attempt)


def fetch_once(url, *, fixed=False):
    with web_limits.request(url):
        return _open_page(url, fixed=fixed)


def _open_page(url, *, fixed):
    host = check_url(url).hostname
    if fixed != (host == market_jobs.HOST):
        raise ValueError("请从已配置的公开列表读取岗位")
    req = request.Request(
        url,
        headers={
            "User-Agent": "InternDesk/1.0 Personal RSS Reader",
            "Accept-Encoding": "gzip",
        },
    )
    with request.build_opener(
        request.ProxyHandler({}), NoRedirect() if fixed else Redirect()
    ).open(req, timeout=15) as r:
        if fixed and (r.geturl() != url or r.status != 200):
            raise ValueError("公开列表未返回预期页面")
        data = r.read(MAX + 1)
        if len(data) > MAX:
            raise ValueError("网页过大")
        if data.startswith(b"\x1f\x8b"):
            data = gzip.GzipFile(fileobj=io.BytesIO(data)).read(MAX + 1)
        if len(data) > MAX:
            raise ValueError("解压超限")
        return data


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("gb18030", errors="replace")


def html_text(raw, selector="", base_url=""):
    soup = BeautifulSoup(raw, "html.parser")
    if selector and soup.select_one(selector) is None:
        raise ValueError("未找到指定的正文区域，请查看来源页")
    root = (
        soup.select_one(
            selector
            or "#js_content,article,main,.actdetail,.article-content,.v_news_content,.wp_articlecontent"
        )
        or soup
    )
    for e in root.select("script,style,iframe,noscript,nav,footer,form"):
        e.decompose()
    for a in root.select("a[href]"):
        label = a.get_text(" ", strip=True)
        href = a["href"].strip()
        if href.lower().startswith("mailto:"):
            address = parse.unquote(href[7:].split("?")[0])
            if re.fullmatch(MAIL, address) and address.lower() not in label.lower():
                a.append(" " + address + " ")
        elif re.search("报名|应聘|投递|申请|网申|在线简历|职位详情|加入我们", label):
            href = parse.urljoin(base_url, href)
            if href.startswith("https://") and href not in label and len(href) <= 800:
                a.append(" " + href + " ")
    for e in root.select("p,br,li,h1,h2,h3,h4,tr,div,section"):
        e.insert_after("\n")
    result = "\n".join(clean(x) for x in root.get_text("").splitlines() if x.strip())
    if re.search(
        "访问被拦截|环境异常|请完成验证|需要验证|访问过于频繁|请在微信客户端打开|滑动验证|安全验证",
        result[:300],
    ):
        raise ValueError("页面受限，请粘贴原文")
    return result


def message_text(msg):
    p = msg.get_body(preferencelist=("plain", "html"))
    if not p:
        return ""
    try:
        t = p.get_content()
    except (LookupError, UnicodeError):
        t = decode(p.get_payload(decode=True))
    return html_text(t) if p.get_content_type() == "text/html" else t


def message_jobs(msg):
    """从明确提交的招聘信读取正文和有限的安全格式，不打开外部资源。"""
    import tempfile

    body = message_text(msg).strip()
    parts = []
    warnings = []
    files = 0
    uploads = 0
    with tempfile.TemporaryDirectory(prefix="InternDesk-") as temp:
        for item in msg.walk():
            if item.get_content_type() == "message/rfc822":
                for forwarded in item.get_payload()[:3]:
                    part = message_text(forwarded)
                    if part:
                        parts.append(part.strip())
                continue
            if item.is_multipart():
                continue
            disposition = item.get_content_disposition()
            if (
                disposition != "attachment"
                and not item.get_filename()
                and not (
                    item.get_content_maintype() == "image" and disposition == "inline"
                )
            ):
                continue
            files += 1
            if files > 8:
                warnings.append("单封只读前 8 个附件")
                break
            ext = Path(item.get_filename() or "").suffix.lower()
            if not ext:
                ext = {
                    "image/png": ".png",
                    "image/jpeg": ".jpg",
                    "application/pdf": ".pdf",
                }.get(item.get_content_type(), "")
            if ext not in (
                ".txt",
                ".md",
                ".pdf",
                ".docx",
                ".xlsx",
                ".png",
                ".jpg",
                ".jpeg",
                ".bmp",
            ):
                warnings.append("存在不支持的附件格式")
                continue
            raw = item.get_payload(decode=True) or b""
            if disposition == "inline" and len(raw) < 3500 and body:
                continue
            uploads += len(raw)
            if not raw or uploads > MAX:
                warnings.append("附件为空或累计超过 5 MB")
                continue
            # 仅使用生成的序号，禁止外来文件名或相对路径。
            path = Path(temp) / (str(files) + ext)
            try:
                path.write_bytes(raw)
                text, _ = read_file(path, None, defer=True)
                if text.strip():
                    parts.append(text)
                else:
                    warnings.append("附件中未识别到文字")
            except Exception:
                warnings.append("附件解析失败，请单独导入")
    if body and (
        not parts
        or re.search(
            r"投递|岗位职责|简历|职位描述|研究助理|实习生|@|mp\.weixin\.qq\.com/s", body
        )
    ):
        parts.insert(0, body)
    return "\n---\n".join(dict.fromkeys(parts)), "，".join(dict.fromkeys(warnings))


def article_links(text):
    """补充消息只发现已适配的公开文章或单岗，忽略短链、登录链接和追踪参数。"""
    out = wechat.links(text)
    for m in picks.CARD.finditer(text):
        if len(out) >= 30:
            break
        if m[0] not in out:
            out.append(m[0])
    if re.search("实习|校招|招聘|内推|投研|行研|招募", text):
        for m in public_posts.SINA.finditer(text):
            if len(out) >= 30:
                break
            if m[0] not in out:
                out.append(m[0])
    return out


def read_article(url, article_data=None, *, metadata=None):
    """只获取公开的页面正文，不执行页面脚本，不尝试其他身份。"""
    canonical = wechat.article_url(url)
    if canonical or parse.urlsplit(url).hostname == wechat.HOST:
        url = canonical
        if not url:
            raise ValueError("请从微信复制完整的公众号文章链接，或直接补充正文和截图")
    if article_data is None:
        try:
            article_data = fetch(url)
        except request.HTTPError as exc:
            if parse.urlsplit(url).hostname == wechat.HOST:
                if exc.code in (404, 410):
                    raise ValueError(
                        "公众号文章已失效，请补充仍可查看的原文或截图"
                    ) from exc
                if exc.code in (401, 403):
                    raise ValueError(
                        "公众号页面需要验证或登录，请在微信查看后粘贴原文或截图"
                    ) from exc
            raise
    data = decode(article_data) if isinstance(article_data, bytes) else article_data
    if parse.urlsplit(url).hostname == "www.career.zju.edu.cn":
        return picks.single(data, url, now().date())
    doc = BeautifulSoup(data, "html.parser")
    public = public_posts.sina(doc, url)
    if public:
        return public
    if parse.urlsplit(url).hostname == wechat.HOST:
        from local_ocr import read

        return wechat.read(
            doc,
            url,
            today=now().date(),
            html_text=html_text,
            fetch=fetch,
            ocr=read,
            metadata=metadata if metadata is not None else {},
        )
    text = html_text(data, base_url=url)
    if len(text) < 20:
        raise ValueError("正文过短，请补充原文或截图")
    return text


def to_date(s):
    m = re.search(r"(20\d{2})[./年-](\d{1,2})[./月-](\d{1,2})", s)
    try:
        if m:
            return datetime(*map(int, m.groups())).date()
        return parsedate_to_datetime(s).date()
    except Exception:
        return None


def recent(stamp, days):
    d = to_date(stamp)
    return not d or 0 <= (now().date() - d).days <= days


def _feed_value(entry, *tags):
    for tag in tags:
        node = entry.find(tag)
        if node is None:
            continue
        # Atom content type="xhtml" 的正文位于嵌套节点中。
        raw = (node.text or "") + "".join(
            ET.tostring(child, encoding="unicode") for child in node
        )
        if raw.strip():
            return raw.strip()
    return ""


def _feed_links(entry):
    for node in entry.findall("link"):
        rel = node.get("rel", "alternate").lower()
        if rel not in ("alternate", ""):
            continue
        kind = node.get("type", "").partition(";")[0].strip().lower()
        if kind and kind not in ("text/html", "application/xhtml+xml"):
            continue
        href = (node.get("href") or node.text or "").strip()
        if href:
            yield href
    guid = entry.find("guid")
    if guid is not None and guid.get("isPermaLink", "true").lower() != "false":
        link = wechat.article_url((guid.text or "").strip())
        if link:
            yield link


def feed_items(data):
    """解析 RSS 2 / RSS 1 / Atom；不要把订阅自身或附件地址当文章链接。"""
    if isinstance(data, str):
        data = data.encode()
    if len(data) > MAX:
        raise ValueError("订阅文件过大，请减少单次返回篇数")
    if re.search(rb"<!DOCTYPE|<!ENTITY", data.replace(b"\0", b""), re.IGNORECASE):
        raise ValueError("不支持带外部声明的订阅")
    try:
        root = ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as exc:
        raise ValueError("没有收到可读的 RSS / Atom，请检查订阅地址和授权状态") from exc
    depth = [(root, 1)]
    while depth:
        node, level = depth.pop()
        if level > 80:
            raise ValueError("订阅层级过深，请更换来源")
        node.tag = node.tag.split("}")[-1]
        depth.extend((child, level + 1) for child in node)
    if root.tag not in ("rss", "RDF", "feed", "channel"):
        raise ValueError("该页面不是 RSS / Atom，请提供已授权的订阅地址")
    for entry in root.findall(".//item") + root.findall(".//entry"):
        title = wechat.clean_article_text(clean(_feed_value(entry, "title")))
        stamp = _feed_value(entry, "pubDate", "published", "updated", "date")
        raw = _feed_value(entry, "encoded", "content", "description", "summary")
        try:
            summary, embedded = wechat.feed_content(raw, html_text)
        except ValueError:
            # 摘要若仅包含平台验证提示，也不要拖累其他条目。
            summary, embedded = "", []
        hrefs = list(_feed_links(entry))
        primary = next((u for h in hrefs if (u := wechat.article_url(h))), "")
        if primary:
            yield title, primary, stamp, summary
        elif embedded and not wechat.complete_summary(summary):
            for link in embedded:
                yield title, link, stamp, summary if len(embedded) == 1 else ""
        else:
            yield title, hrefs[0] if hrefs else "", stamp, summary


def listing_pages(soup, url, src, issue):
    yield soup
    host = parse.urlsplit(url).hostname
    max_pages = max(1, min(15, int(src.get("pages", 1))))
    if max_pages < 2:
        return
    pages = {}
    for a in soup.select("a[href]"):
        text = a.get_text(strip=True)
        if (
            not text.isascii()
            or not text.isdigit()
            or len(text) > 2
            or not 2 <= int(text) <= max_pages
        ):
            continue
        link = parse.urljoin(url, a["href"])
        p = parse.urlsplit(link)
        if p.hostname != host or p.scheme != "https":
            continue
        if host == "career.cuhk.edu.cn" and (
            p.path != "/job/search"
            or parse.parse_qs(p.query).get("d_category") != ["102"]
        ):
            continue
        if not re.search(
            r"page[=/._-]?\d+|index[_-]?\d+|/\d+\.html", link, re.IGNORECASE
        ):
            continue
        pages[int(text)] = link
    if not pages:
        raise ValueError("未识别分页链接，请核对网页结构")
    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = [
            (url, pool.submit(copy_context().run, fetch, url))
            for _, url in sorted(pages.items())
        ]
        for page, job in pending:
            try:
                doc = BeautifulSoup(decode(job.result()), "html.parser")
                if not doc.select_one(src.get("links") or "a[href]"):
                    raise ValueError("无岗位列表")
                issue(page)
                yield doc
            except Exception as e:
                issue(page, "分页读取失败 · " + type(e).__name__)
                if web_limits.until(page):
                    return


def mixed_internship(title, summary, doc, link):
    """部分校园公告放在全职栏目。只抽取明确标为实习的段落，保留其共同投递方法。"""
    content = norm(summary)
    org = re.search(r"公司名称:\s*([^\n]+)", content)
    short = (
        re.match(r"(.{2,20}?(?:资本|证券|基金|资产管理|银行|人寿|信托))", org[1])
        if org
        else None
    )
    employer = short[1] if short else ""
    rows = content.split("工作内容描述")[-1].strip()
    matches = list(
        re.finditer(
            r"(?m)^[ \t]*([^\s:|、,。/]{1,20}\(实习生\)|实习(?:投资|投研|研究|行业|分析|产品|金融|交易|债券)[^\s:|、,。/]{1,12}|[^\s:|、,。/]{2,20}实习生)[ \t]*(?=\||$)",
            rows,
        )
    )
    reason = ""
    if len(matches) == 1 and employer:
        match = matches[0]
        title = employer + " · " + match[1]
        remaining = rows[match.end() :].strip(" |")
        if re.search(
            r"(?m)^(?:[^ \n]{1,24}全职|投资经理|全职|资深|高级).{0,25}(?:\||岗位职责)",
            remaining,
        ):
            reason = "公告混合全职与实习，请核对具体职责"
        footer = re.search(r"(?m)^(?:投递方式|应聘方式|投递邮箱|报名方式)", rows)
        if footer and footer.start() < match.start():
            reason = "投递说明在实习段之前，请核对原文"
        summary = "公告分类:全职(含实习)\n" + remaining
    else:
        result = re.search(r"[:：|｜]\s*([^|｜、:：\s]{2,24}实习生)", title)
        if result and employer:
            title = employer + " · " + result[1]
        reason = "全职栏目含实习，请确认岗位及投递方式"
    attachment = [
        a
        for a in doc.select(".article a[href]")
        if "实习" in a.get_text(strip=True) and a["href"].lower().endswith(".pdf")
    ]
    if len(attachment) == 1:
        url = parse.urljoin(link, parse.quote(attachment[0]["href"], safe=":/%"))
        p = parse.urlsplit(url)
        if p.hostname != parse.urlsplit(link).hostname or not p.path.startswith(
            "/attachment/"
        ):
            reason = "请人工核对附件链接"
        else:
            try:
                from pypdf import PdfReader

                pdf = PdfReader(io.BytesIO(fetch(url)))
                if pdf.is_encrypted or not 1 <= len(pdf.pages) <= 8:
                    raise ValueError("需人工检查附件")
                text = "\n".join(x.extract_text() or "" for x in pdf.pages).strip()
                if len(text) < 60 or "实习" not in text:
                    raise ValueError("实习附件无明确正文")
                summary += "\n【实习附件】\n" + text
            except Exception:
                reason = "实习简章未读到，请查看原文附件"
    elif re.search("请见附件|详见附件|具体见附件", summary):
        reason = "请核对原文附件"
    return title, summary, reason


def hust_posts(title, article, link):
    """以华科大需求岗位表中的实习名称为准，避免把校招全职岗带入。"""
    doc = BeautifulSoup(article, "html.parser")
    block = company_sites.require_el(doc, ".content .txt")
    names = []
    for table in block.find_all("table"):
        rows = table.find_all("tr")
        if not rows or "需求岗位" not in clean(rows[0].get_text()):
            continue
        for row in rows[1:]:
            cell = row.find(["th", "td"])
            label = company_sites.content(cell)
            if "实习" in label and 2 < len(label) <= 50:
                names.append(label)
        table.decompose()
    if not names:
        if "实习" in title:
            return [(title, html_text(str(block), base_url=link))]
        raise ValueError("未核实独立的实习岗位，请核对校招原文")
    company = re.split(r"[-·| ]*(?:20[0-9]{2}届?|校园招聘|校招公告|实习生招聘)", title)[
        0
    ].strip(" -")
    company = re.sub(r"(?:股份|有限责任)?公司$", "", company)
    if not company:
        raise ValueError("无法核对招聘主体")
    detail = html_text(str(block), base_url=link)
    if len(detail) < 35:
        raise ValueError("未核实完整实习说明")
    return [(company + " · " + name, detail) for name in dict.fromkeys(names)]


def _wechat_entry(title, link, stamp, summary, days):
    """RSS、Atom、合集共用一条处理路径。仅依据发布字段判断新旧。"""
    today = now().date()
    published = wechat.published_date(stamp, today)
    meta = {}
    if wechat.complete_summary(summary):
        text = wechat.prepare_body(title, summary, published)
    elif link:
        text = read_article(link, metadata=meta)
        article_stamp = public_posts.posted(text)
        if article_stamp:
            published = article_stamp
        elif published:
            text = wechat.prepare_body("", text, published)
    else:
        raise ValueError(
            "订阅仅有摘要，缺少可公开读取的公众号文章链接，请粘贴正文或截图"
        )
    if published and not 0 <= (today - published).days <= days:
        return "", "", ""
    if not wechat.listing(text):
        return "", "", ""
    # 海报或来源不明的正文不能仅凭发布日期自动放行。
    reason = "网络来源，核对时间、机构及投递方式"
    problem = ""
    if meta.get("ocr"):
        reason = "公众号海报识别，请人工核对邮箱和原文"
    if meta.get("failed_posters") or meta.get("extra_posters"):
        reason = problem = "部分公众号海报未读取，请在微信核对并补充缺少的截图"
    return text, reason, problem


def online(src, days, seen, save, report, issue=lambda *args: None):
    url = src["url"].strip()
    if parse.urlsplit(url).hostname == market_jobs.HOST:
        market_jobs.validate(src)
        return market_jobs.collect(
            src, now().date(), days, save, report, seen, market_page, issue
        )
    if src["mode"] == "跟踪":
        picks.collect(
            src, now().date(), save, report, seen, lambda u: decode(fetch(u)), issue
        )
        return
    mode = src["mode"]
    album = False
    if parse.urlsplit(url).hostname == wechat.HOST:
        album = mode == "列表"
        url = (
            wechat.album_url(url)
            if album
            else wechat.article_url(url)
            if mode == "文章"
            else ""
        )
        if not url:
            raise ValueError(
                "请提供公众号单篇原文、公开合集或已授权的 RSS / Atom 订阅地址"
            )
    host = check_url(url).hostname
    if host == wechat.HOST and not album:
        meta = {}
        text = read_article(url, metadata=meta)
        if public_posts.age_note(text, now().date(), days):
            report(host + " 文章未在选定的发布日期范围内")
            return
        reason = (
            "公众号海报识别，请人工核对邮箱和原文"
            if meta.get("ocr")
            else "来源为公开文章，请确认时效与收件人"
        )
        save(text, url, reason)
        if meta.get("failed_posters") or meta.get("extra_posters"):
            issue(url, "部分公众号海报未读取，请在微信核对并补充缺少的截图")
        return
    data = fetch(url)
    if mode == "列表" and url == listing_cards.URL:
        return listing_cards.collect(
            src, decode(data), now().date(), save, report, seen, issue
        )
    if mode == "官网":
        company_sites.collect(
            src,
            decode(data),
            now().date(),
            save,
            report,
            seen,
            lambda u: decode(fetch(u)),
            issue,
        )
        return
    if mode == "文章":
        text = (
            read_article(url, decode(data))
            if host == "www.career.zju.edu.cn" or public_posts.SINA.fullmatch(url)
            else html_text(decode(data), src.get("selector", ""), url)
        )
        if len(text) < 20:
            raise ValueError("正文缺失，请改用文章原文或截图")
        if not recent(text[:120], days):
            report(host + " 文章已过期")
            return
        save(text, url, "来源为公开文章，请确认时效与收件人")
        return
    if mode == "订阅":
        items = feed_items(data)
    elif album:
        items = wechat.album_items(decode(data), url)
    else:
        soup = BeautifulSoup(decode(data), "html.parser")

        def page_entries(doc):
            links = doc.select(src.get("links") or "a[href]")
            if not links:
                raise ValueError("没有匹配链接，请检查页面结构")
            for a in links:
                row = (
                    a.find_parent(class_="article-list")
                    or a.find_parent("li")
                    or a.parent
                )
                title = (
                    a.get_text("", strip=True)
                    if src.get("mixed_internship")
                    else a.get_text(" ", strip=True)
                )
                stamp = row.get_text(" ", strip=True)[:240]
                if src.get("company") and src["company"] not in title:
                    title = src["company"] + " · " + title
                if host == "career.cuhk.edu.cn":
                    company = row.select_one('a[href*="company/"]')
                    if company and company.get_text(strip=True) not in title:
                        stamp += " " + company.get_text(strip=True)
                if host == "career.nankai.edu.cn" and row.select_one(".company a"):
                    title = row.select_one(".company a").get_text(strip=True) + title
                    stamp = (
                        row.select_one(".year").text + "." + row.select_one(".day").text
                    )
                yield title, parse.urljoin(url, a.get("href", "")), stamp, ""

        items = (
            entry
            for page in listing_pages(soup, url, src, issue)
            for entry in page_entries(page)
        )
    count = 0
    failures = 0
    ignored = 0
    attempted = set()
    for title, link, stamp, summary in items:
        if count + failures + ignored >= min(40, int(src.get("limit", 12))):
            break
        article = wechat.article_url(link) if mode == "订阅" or album else ""
        if (
            album
            or mode == "订阅"
            and (
                src.get("wechat")
                or article
                or re.search(
                    r"^(?:https?:)?//mp\.weixin\.qq\.com(?:[:/]|$)", link, re.IGNORECASE
                )
            )
        ):
            # 不跟进订阅中的中转页、广告或认证链接；保留配置名作为来源。
            if src.get("match") and not re.search(src["match"], title + summary[:100]):
                continue
            if not article and not wechat.listing(title + "\n" + summary):
                continue
            published = wechat.published_date(stamp, now().date())
            if published and not 0 <= (now().date() - published).days <= days:
                continue
            uid = key(url + "|" + (article or title + summary))
            if uid in attempted or seen(uid):
                continue
            attempted.add(uid)
            try:
                text, reason, problem = _wechat_entry(
                    title, article, stamp, summary, days
                )
                if text:
                    save(text, article or url, reason)
                    count += 1
                else:
                    ignored += 1
                if problem:
                    issue(article or url, problem)
                elif article:
                    issue(article)
                seen(uid, True)
            except (
                ValueError,
                OSError,
                RuntimeError,
                ImportError,
                http.client.HTTPException,
            ) as exc:
                failures += 1
                detail = (
                    str(exc)[:88] if isinstance(exc, ValueError) else type(exc).__name__
                )
                issue(article or url, "公众号读取失败 · " + detail)
                report(host + " 公众号读取失败 " + detail)
                if web_limits.until(article or url) or web_limits.until(url):
                    break
            continue
        if not re.search(
            src.get("match") or "实习|行研|投研|研究助理",
            title + summary[:100] + (stamp if host == "career.cuhk.edu.cn" else ""),
        ):
            continue
        end = re.search(r"结束时间[：:]\s*(\d{4}-\d\d-\d\d)", stamp)
        if end and end[1] < now().date().isoformat():
            continue
        if not end and not recent(stamp, days):
            continue
        if mode == "订阅" and link:
            link = parse.urljoin(url, link)
            if parse.urlsplit(link).scheme != "https":
                link = ""
        if not link and not summary:
            continue
        uid = key(url + "|" + (link or title + summary))
        if seen(uid):
            continue
        joint_reason = ""
        metadata = {}
        try:
            if not re.search(MAIL, norm(summary)) and link:
                if mode != "订阅" and parse.urlsplit(link).hostname != host:
                    continue
                article = decode(fetch(link))
                if host == "job.hust.edu.cn":
                    for job, detail in hust_posts(title, article, link):
                        save(
                            job
                            + "\n公司名称："
                            + job.split(" · ")[0]
                            + "\n工作性质：实习\n"
                            + detail,
                            link,
                            "学校发布的校招与实习信息，请核对投递方式及有效期",
                        )
                    seen(uid, True)
                    issue(link)
                    count += 1
                    continue
                summary = (
                    read_article(link, article, metadata=metadata)
                    if parse.urlsplit(link).hostname == "mp.weixin.qq.com"
                    else html_text(article, src.get("selector", ""), link)
                )
                if host == "career.cuhk.edu.cn":
                    doc = BeautifulSoup(article, "html.parser")
                    if src.get("mixed_internship"):
                        title, summary, joint_reason = mixed_internship(
                            title, summary, doc, link
                        )
                    company = re.search(r"公司名称[：:][ \t]*([^\n]+)", summary)
                    if company:
                        org = company[1].strip()
                        if not re.search(
                            r"投资|证券|基金|公司|资产|保险|银行|资本|创投|人寿|汇丰|私募|宇斯",
                            title,
                        ) and re.search(
                            "证券|基金|资产管理|银行|资本|创投|保险|投资管理", org
                        ):
                            title = (
                                re.sub("(?:股份)?有限公司$", "", org) + " · " + title
                            )
                    sheet = (
                        doc.select_one('.article a[href$=".xlsx"]')
                        if not src.get("mixed_internship")
                        else None
                    )
                    if sheet:
                        attachment = parse.urljoin(
                            link, parse.quote(sheet["href"], safe=":/%")
                        )
                        if parse.urlsplit(attachment).hostname == host:
                            company = re.split(r"实习|招聘", title)[0]
                            try:
                                rows = sheets.table(fetch(attachment), company)
                                if end:
                                    rows = "\n---\n".join(
                                        part + "\n截止日期：" + end[1]
                                        for part in rows.split("\n---\n")
                                    )
                                for part in rows.split("\n---\n"):
                                    clear = bool(
                                        end
                                        and src.get("trusted")
                                        and re.search(
                                            r"简历(?:投递|接收)(?:邮箱)?[:：]\s*"
                                            + MAIL,
                                            part,
                                        )
                                    )
                                    save(
                                        part,
                                        link,
                                        (
                                            ""
                                            if clear
                                            else "招聘表格，请确认岗位与联系方式"
                                        ),
                                    )
                                seen(uid, True)
                                issue(link)
                                count += 1
                                continue
                            except Exception as exc:
                                report("附件需人工查看 " + type(exc).__name__)
            if len(summary) < 20:
                raise ValueError("无有效正文")
            if not end and not recent(summary[:100], days):
                continue
            reason = joint_reason or (
                ""
                if src.get("trusted") and to_date(stamp)
                else "网络来源，核对时间、机构及投递方式"
            )
            if metadata.get("ocr"):
                reason = "公众号海报识别，请人工核对邮箱和原文"
            save(
                title + "\n" + summary + ("\n截止日期：" + end[1] if end else ""),
                link or url,
                reason,
            )
            seen(uid, True)
            if link:
                issue(link)
        except Exception as e:
            failures += 1
            if link:
                issue(
                    link,
                    "详情读取失败 · "
                    + (str(e)[:82] if isinstance(e, ValueError) else type(e).__name__),
                )
            report(
                host
                + " 详情读取失败 "
                + (str(e)[:82] if isinstance(e, ValueError) else type(e).__name__)
            )
            if web_limits.until(url):
                break
            continue
        count += 1
    report(
        host + " 已扫描，新增处理 " + str(count) + " 篇，失败 " + str(failures) + " 篇"
    )


def job_messages(raw, is_json=False, is_csv=False):
    kind = ".jsonl" if is_json else ".csv" if is_csv else ".txt"
    return "\n---\n".join(body for _, body in chat_export.messages(raw, kind))


def read_file(path, assets, *, defer=False):
    if path.stat().st_size > MAX:
        raise ValueError("输入大于 5 MB")
    ext = path.suffix.lower()
    if ext in (".jpg", ".jpeg", ".png", ".bmp"):
        return windows_io.ocr(path), "截图识别，请核对邮箱及格式"
    data = path.read_bytes()
    if ext == ".pdf":
        from pypdf import PdfReader

        doc = PdfReader(io.BytesIO(data))
        if doc.is_encrypted or len(doc.pages) > 30:
            raise ValueError("仅支持未加密且不超过 30 页的 JD")
        raw = windows_io.pdf_text(
            path, [page.extract_text() or "" for page in doc.pages]
        )
        return raw, "PDF 提取，请核对邮箱和分页"
    if ext == ".xlsx":
        return sheets.table(data), "请核对表格中的邮箱"
    if ext == ".docx":
        return sheets.document(data), "Word 导入，请对照原文检查表格与联系方式"
    if ext == ".eml":
        m = BytesParser(policy=policy.default).parsebytes(data)
        jobs, warnings = message_jobs(m)
        if not jobs and warnings:
            raise ValueError(warnings)
        return jobs, "转发邮件，核对实际招聘邮箱" + (
            "；" + warnings if warnings else ""
        )
    raw = decode(data)
    if ext in (".html", ".htm"):
        return html_text(raw), ""
    if ext == ".url":
        raw = next(
            (line[4:] for line in raw.splitlines() if line.startswith("URL=")), ""
        )
    if re.fullmatch(r"https://\S+", raw.strip()):
        return (
            raw.strip() if defer else read_article(raw.strip())
        ), "文章链接，请核对时间和邮箱"
    if ext in (".json", ".tsv"):
        return "\n---\n".join(
            body for _, body in chat_export.messages(raw, ext)
        ), "群消息导入，请核对邮箱"
    if ext == ".jsonl":
        return job_messages(raw, True), "群消息导入，请核对邮箱"
    if ext == ".csv":
        return job_messages(raw, is_csv=True), "群聊 CSV，核对原文与邮箱"
    return raw, ""
