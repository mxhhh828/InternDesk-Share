"""有限的公开机构官网适配。只解析招聘区域，忽略页脚咨询、客服或技术支持地址。"""

import re
from datetime import date
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup

from letters import MAIL, clean, key, norm

SQHY = "https://www.sqhyfund.com/join/internship.html"
MYCAPITAL = "https://www.mycapital.net/cn/careers"
HONGDE = "https://www-hongde.hongdefund.com/aboutus/job/index.html"
AXQ = "https://www.axqcap.cn/careers"
JIUMING = "https://www.jiumingfunds.com/j_job.php"
SOURCECODE = "https://sourcecodecap.com/jobs/"
GOKU = "https://goku-tech.com/careers.html"
GINTON = "https://www.gintoncapital.com/about/recruit"
GORTUNE = "https://www.gortune.com/join.html"
SEASTAR = "https://www.seastarasset.com/contact/"
HONGTAI = "https://www.apluscap.com/join/"
MCG = "https://www.bmcg.com.cn/column/23.html"
SINOVATION = "https://chuangxin.com/career"
CMVENTURE = "https://cmventure.net/zh/careers/"
SIMPLEWAY = "https://www.simplewayrm.com/zh/page/166"
SIMPLEWAY_NOTICE = (
    "https://finance.sina.com.cn/money/smjj/smdt/2026-12-04/doc-inkaxxmn9694046.shtml"
)
RESEARCH = {
    GINTON: "金鼎资本",
    GORTUNE: "广东民营投资",
    SEASTAR: "海宸投资",
    HONGTAI: "洪泰基金",
    MCG: "望华联合",
    SINOVATION: "创新工场",
    CMVENTURE: "遨问创投",
    SIMPLEWAY: "信璞投资",
}
NAMES = {SQHY: "盛泉恒元", MYCAPITAL: "茂源量化", HONGDE: "泓德基金", AXQ: "安贤投资"}
NAMES.update({JIUMING: "久铭投资", SOURCECODE: "源码资本", GOKU: "念空科技"})
NAMES.update(RESEARCH)
HOSTS = {urlsplit(u).hostname for u in NAMES}
NO_DATE = "机构官网未列明有效期，请核对是否在招"
WEB_ONLY = "招聘网站要求在线申请，请通过原文投递"
FORMAT_ERROR = "机构招聘页未匹配到有效岗位，请核对页面或本期是否有实习"


def content(el):
    if not el:
        return ""
    return norm(clean(el.get_text(" ", strip=True)))


def require_el(root, css):
    el = root.select_one(css)
    if el is None:
        raise ValueError("招聘页结构变动，缺少岗位或联系方式")
    return el


def employer_card(source, title, description):
    title = clean(title)
    if not title or len(title) > 48 or "@" in title or "实习" not in title:
        raise ValueError("岗位名称异常")
    return (
        f"{NAMES[source]} · {title}\n公司名称：{NAMES[source]}\n工作性质：实习\n"
        + description
    )


def sqhy(doc):
    footer = content(require_el(doc, ".join-info"))
    matches = re.findall(r"简历邮箱\s*:\s*(" + MAIL + ")", footer)
    if len(matches) != 1 or len(set(re.findall(MAIL, footer))) != 1:
        raise ValueError("无法确认统一简历邮箱")
    for item in doc.select(".jobContent .item"):
        role = content(require_el(item, ".th"))
        if "实习" not in role:
            continue
        duties = content(require_el(item, ".td"))
        if len(duties) < 30:
            raise ValueError("未读取完整职责")
        data = employer_card(SQHY, role, duties + "\n简历邮箱：" + matches[0])
        yield data, SQHY, NO_DATE


def hongde(doc, today):
    for card in doc.select("table.details-table"):
        info = {}
        for tr in card.select("tr"):
            cells = [content(i) for i in tr.find_all(["th", "td"], recursive=False)]
            if len(cells) % 2:
                raise ValueError("岗位表格结构变更")
            info.update(zip(cells[::2], cells[1::2]))
        role = info.get("职位名称", "")
        if "实习" not in role:
            continue
        if not all(
            info.get(k)
            for k in ("工作地点", "主要职责", "应聘要求", "应聘方式", "有效期至")
        ):
            raise ValueError("缺少招聘要求或有效期")
        due = info["有效期至"]
        detail = "\n".join(k + "：" + v for k, v in info.items() if k != "职位名称")
        if due != "长期有效":
            try:
                date_due = date(*(int(i) for i in due.split("-")))
            except ValueError:
                raise ValueError("招聘有效期格式变化") from None
            if date_due < today:
                continue
            detail += "\n截止日期：" + date_due.isoformat()
        recipients = set(a.lower() for a in re.findall(MAIL, info["应聘方式"]))
        if len(recipients) != 1:
            raise ValueError("应聘方式没有明确唯一的邮件地址")
        data = employer_card(HONGDE, role, detail)
        yield (
            data,
            HONGDE,
            "" if recipients == {"hr@hongdefund.com"} else "官网招聘地址有变动，请核对",
        )


def mycapital(doc):
    roles = {}
    for text in doc.find_all(string=re.compile(r"实习生\s*$")):
        title = norm(clean(text))
        if (
            len(title) > 32
            or not title.endswith("实习生")
            or text.parent.name in ("script", "style", "title")
        ):
            continue
        values = [content(v) for v in text.parent.parent.find_all(recursive=False)]
        if (
            len(values) == 2
            and values[0] == title
            and re.fullmatch(r"[\u4e00-\u9fff]{2,10}", values[1])
        ):
            roles.setdefault(title, [])
            if values[1] not in roles[title]:
                roles[title].append(values[1])
    contact = set()
    for text in doc.find_all(string=re.compile("邮件主题")):
        if text.parent.name in ("script", "style"):
            continue
        instruction = content(text.parent.parent.parent)
        if re.fullmatch(
            r"发送简历至邮箱\s*" + MAIL + r"\s*邮件主题.{1,120}", instruction
        ):
            contact.add(instruction)
    if len(contact) != 1:
        raise ValueError("未找到明确的官网邮件投递格式")
    note = re.sub(r"\s*邮件主题", "\n邮件主题", contact.pop())
    for role, cities in roles.items():
        yield (
            employer_card(
                MYCAPITAL, role, "可选地点：" + "、".join(cities) + "\n" + note
            ),
            MYCAPITAL,
            NO_DATE,
        )


def axq(doc, fetch_page, issue):
    # 投递入口为官网表单。页脚故障求助邮箱不用于收简历。
    rows = {}
    for link in doc.select("a.job-row__link[href]"):
        title = content(link.select_one(".job-row__title"))
        if "实习" not in title:
            continue
        url = urljoin(AXQ, link["href"])
        if not re.fullmatch(r"https://www\.axqcap\.cn/careers/\d+\.html", url):
            raise ValueError("网申地址变化，请核对")
        rows[url] = title
    for url, title in list(rows.items())[:10]:
        source = f"网申入口：{url}\n"
        try:
            page = BeautifulSoup(fetch_page(url), "html.parser")
            actual = content(require_el(page, ".job__header h1"))
            if actual != title:
                raise ValueError("官网职位名称不符")
            desc = content(require_el(page, ".job__description"))
            if len(desc) < 40:
                raise ValueError("职位正文过短")
            source += re.sub(MAIL, "[见官网]", desc)
            issue(url)
        except Exception:
            source += "官网详情未读取完整，请核对工作要求。"
            issue(url, "未读到完整网申说明，点击来源查看，下一轮重试")
        yield employer_card(AXQ, title.replace("|", " · "), source), url, WEB_ONLY


def jiuming(doc):
    block = content(require_el(doc, ".info-text.siteText"))
    labels = list(
        re.finditer(
            r"实习岗位\s*[0-9一二三四五六七八九十]+\s*:\s*(.+?)\s*工作地点\s*:", block
        )
    )
    if (
        len(labels)
        != len(re.findall(r"实习岗位\s*[0-9一二三四五六七八九十]+\s*:", block))
        or not labels
    ):
        raise ValueError("实习岗位数量或地点栏不完整")
    footer = re.search(
        r"有意者请将(?:个人)?简历[^。]{0,20}?发送至\s*("
        + MAIL
        + r")\s*,\s*(邮件主题[^。]{4,110})",
        block,
    )
    if (
        not footer
        or footer.start() <= labels[-1].end()
        or not footer[1].lower().endswith("@jiumingfunds.com")
    ):
        raise ValueError("未找到官网简历收件地址和邮件标题说明")
    for n, label in enumerate(labels):
        title = clean(label[1])
        if "实习" not in title:
            title += "(实习生)"
        end = labels[n + 1].start() if n + 1 < len(labels) else footer.start()
        desc = block[label.end() : end].strip()
        if len(desc) < 38 or re.search(MAIL, desc):
            raise ValueError("实习岗位职责不完整或出现多个收件人")
        item = employer_card(
            JIUMING,
            title,
            "工作地点：" + desc + "\n简历投递：" + footer[1] + "\n" + footer[2],
        )
        yield item, JIUMING, NO_DATE


def sourcecode(doc):
    for item in doc.select(".ae-article-inner"):
        title = content(require_el(item, "h3.ae-element-custom-field"))
        if "实习" not in title:
            continue
        text = content(item)
        match = re.search(
            r"投递简历\s*:\s*(" + MAIL + r")\s*邮件标题\s*:\s*(.{4,108})$", text
        )
        if (
            not match
            or len(set(re.findall(MAIL, text))) != 1
            or not match[1].lower().endswith("@sourcecodecap.com")
        ):
            raise ValueError("实习卡片内投递地址或标题不明确")
        desc = text[len(title) : match.start()].strip()
        if len(desc) < 45 or not text.startswith(title):
            raise ValueError("缺少独立的岗位职责")
        title = title.replace("/实习生", "(实习生)")
        data = employer_card(
            SOURCECODE,
            title,
            desc + "\n投递简历：" + match[1] + "\n邮件标题：" + match[2],
        )
        yield data, SOURCECODE, NO_DATE


def goku(doc):
    """招聘区按钮供同一批校招岗位共用。只采纳题头指向的招聘地址。"""
    area = require_el(doc, "#section2")
    links = [
        a["href"][7:].strip()
        for a in area.select('a.btn[href^="mailto:"]')
        if content(a) == "投递简历"
    ]
    if (
        len(links) != 1
        or not re.fullmatch(MAIL, links[0])
        or links[0].lower().rsplit("@", 1)[1] != "gokudata.com"
    ):
        raise ValueError("官网投递按钮缺失或域名变化，请核对招聘入口")
    for row in area.select(".scroll_box .item"):
        title = content(require_el(row, ".d1 .pt"))
        if "实习" not in title or "社招" in title:
            continue
        title = re.sub(r"^\s*(?:校招|实习)\s*[-–—]\s*", "", title)
        duties = content(require_el(row, ".d2 .html"))
        topic = content(require_el(row, ".d2 .topic"))
        m = re.fullmatch(
            r"点击上方投递简历按钮\s*(?:邮箱|邮件)主题\s*:\s*([^@\n]{3,110})", topic
        )
        if (
            not m
            or "岗位职责" not in duties
            or len(duties) < 48
            or re.search(MAIL, duties)
        ):
            raise ValueError("招聘说明发生变化，请核对官网投递要求")
        item = employer_card(
            GOKU, title, duties + "\n简历投递：" + links[0] + "\n邮件主题：" + m[1]
        )
        anchor = row.get("id") or ""
        yield (
            item,
            GOKU + ("#" + anchor if re.fullmatch(r"item\d+", anchor) else ""),
            NO_DATE,
        )


def address(text, mark, domain):
    candidates = re.findall(MAIL, text)
    marked = re.findall(mark + r"\s*:?\s*(" + MAIL + ")", text)
    if (
        len(marked) != 1
        or candidates != marked
        or marked[0].lower().rsplit("@", 1)[-1] != domain
    ):
        raise ValueError("仅接受岗位明确标出的唯一机构招聘邮箱，请核对投递说明")
    return marked[0].lower()


def ginton(doc):
    contact = content(require_el(doc, ".contact"))
    email = address(contact, r"简历发送至", "jindingcapital.com.cn")
    if not re.search(
        r"【邮件主题】及【简历附件名称】设置为\s*[“\"']应聘岗位名称\+姓名[”\"']",
        contact,
    ):
        raise ValueError("邮件和附件格式有变，请核对官网")
    for row in doc.select(".content_list .item_block"):
        title = content(require_el(row, ".header .title"))
        if "实习" not in title:
            continue
        duties = content(require_el(row, ".content"))
        city = content(row.select_one(".header .location"))
        if "岗位职责" not in duties or len(duties) < 45 or "@" in duties + city:
            raise ValueError("请核对金鼎实习岗位正文与联系方式")
        body = f"{city}\n{duties}\n简历发送至 {email}\n邮件主题及附件命名：{title}+姓名"
        yield employer_card(GINTON, title, body), GINTON, NO_DATE


def gortune(doc):
    unique = {}
    for row in doc.select(".u-item.teaser"):
        header = require_el(row, ".u-buttom")
        title = content(require_el(header, ".u-td"))
        if "实习" not in title:
            continue
        box = require_el(row, ".u-sub")
        body = content(box)
        email = address(body, r"投递邮箱", "gortune.com")
        links = [e["href"].strip().lower() for e in box.select("a[href^='mailto:']")]
        if (
            not links
            or set(links) != {"mailto:" + email}
            or "岗位职责" not in body
            or len(body) < 55
        ):
            raise ValueError("投递按钮与岗位邮箱不符，或未读到职责")
        spec = content(header).removeprefix(title).strip()
        location = re.match(r"^([\u4e00-\u9fa5]{2,6})(?:[- ·]|$)", spec)
        desc = (
            content(header)
            + "\n"
            + ("工作地点:" + location[1] + "\n" if location else "")
            + body
        )
        # 同一招聘区同时发布了“实习生”和更具体的职位名。只有条件、正文、联系人均一致，才省略笼统标题。
        ident = (spec, body)
        unique.setdefault(ident, {})[title] = desc
    for entry in unique.values():
        for title, desc in entry.items():
            if title == "实习生" and len(entry) > 1:
                continue
            yield employer_card(GORTUNE, title, desc), GORTUNE, NO_DATE


def seastar(doc):
    for row in doc.select("tr.table-item"):
        fields = [content(x) for x in row.select("td")]
        if len(fields) != 4 or "实习" not in fields[2]:
            continue
        details = row.find_next_sibling("tr")
        body = content(require_el(details, ".job-box")) if details else ""
        address(body, r"请将简历投递至公司专用邮箱", "seastarasset.com")
        if not body.startswith(fields[0]) or "岗位职责" not in body or len(body) < 50:
            raise ValueError("职位详情和岗位行不匹配")
        title = fields[1] + " · " + fields[0] + " · " + fields[2]
        yield (
            employer_card(
                SEASTAR, title, fields[1] + "\n工作地点:" + fields[3] + "\n" + body
            ),
            SEASTAR,
            NO_DATE,
        )


def hongtai(doc, fetch_page):
    links = {
        urljoin(HONGTAI, x["href"])
        for x in doc.select("a[href]")
        if "校园招聘" in content(x)
    }
    if len(links) != 1 or not re.fullmatch(
        r"https://www\.apluscap\.com/news/\d+\.html", next(iter(links))
    ):
        raise ValueError("校园招聘详情链接发生变化，请查看洪泰官网")
    link = links.pop()
    article = BeautifulSoup(fetch_page(link), "html.parser")
    parts = []
    active = False
    for p in require_el(article, ".wenben").select("p"):
        text = content(p)
        if not text:
            continue
        if re.match(r"^[一二三四五六七八九十]+、", text):
            active = bool(re.fullmatch(r"[一二三四五六七八九十]+、\s*日常实习", text))
            continue
        if not active:
            continue
        m = re.match(r"^\([一二三四五六七八九十]+\)\s*(.+)", text)
        if m:
            parts.append([m[1], []])
        elif parts:
            parts[-1][1].append(text)
    for title, lines in parts:
        if "实习" not in title:
            continue
        raw = "\n".join(lines)
        address(raw, r"请投递至", "apluscap.com")
        if "岗位职责" not in raw or len(raw) < 50 or "邮件主题及简历命名" not in raw:
            raise ValueError("未能提取完整岗位和命名要求")
        yield (
            employer_card(HONGTAI, title, raw),
            link,
            NO_DATE + "，并按原文核对工作地和每周可实习天数",
        )


def mcg(doc):
    main = require_el(doc, ".main-content")
    head = content(require_el(main, "h2.main-title"))
    job = content(main).partition("职位名称")[2].split("声明:", 1)[0].strip()
    title, sep, desc = job.partition("工作地点")
    if (
        not sep
        or "实习" not in head
        or "职位描述" not in desc
        or len(desc) < 80
        or "邮件标题" not in desc
    ):
        raise ValueError("未能确认本季实习与投递要求")
    address(desc, r"发至", "bmcg.com.cn")
    body = (
        head
        + "\n工作地点"
        + desc.replace("请将 中英文简历", "\n请将 中英文简历")
        .replace("邮件标题请注明 ", "\n邮件标题：")
        .split(";或者", 1)[0]
    )
    yield (
        employer_card(MCG, title, body),
        MCG,
        "核对本季全职日期、中英文简历与证件照要求，仅保留为待勘误",
    )


def sinovation(doc):
    for section in doc.select(".s-kit-collapse-item"):
        role = content(section.select_one(".s-kit-collapse-header"))
        if not re.search(r"实习(?:生|岗)", role):
            continue
        lines = [content(p) for p in section.select("p") if content(p)]
        if lines and lines[0] == role:
            lines = lines[1:]
        description = "\n".join(lines)
        mails = re.findall(MAIL, description)
        if (
            len(mails) != 1
            or not mails[0].lower().endswith("@chuangxin.com")
            or not re.search("职位描述|主要职责|工作内容", description)
        ):
            raise ValueError("请核对创新工场实习岗位与投递方式")
        yield employer_card(SINOVATION, role, description), SINOVATION, NO_DATE


def cmventure(doc):
    instructions = content(require_el(doc, ".careers-apply p"))
    published = re.findall(MAIL, instructions)
    for item in doc.select(".jobs-list details.job"):
        title = content(item.select_one("summary h3")).removeprefix("遨问创投").strip()
        if title != "投资实习生":
            continue
        button = require_el(item, "a.job-email[href]")
        address = urlsplit(button["href"])
        if (
            address.scheme != "mailto"
            or published != [address.path]
            or not address.path.lower().endswith("@cmventure.net")
        ):
            raise ValueError("遨问创投招聘按钮与公开投递地址不一致")
        query = parse_qs(address.query, keep_blank_values=True, max_num_fields=5)
        title_field = query.get("subject", [])
        body = query.get("body", [])
        # 只接受已识别的表单，网页不能增加其他地址或控制邮件头。
        if (
            set(query) != {"subject", "body"}
            or title_field != ["Application — Investment Intern"]
            or len(body) != 1
            or not all(
                label in body[0]
                for label in (
                    "Role: Investment Intern",
                    "Name:",
                    "Phone:",
                    "Why I am interested in this role:",
                    "Relevant experience:",
                    "Past work example (attachment or link):",
                )
            )
            or "@" in body[0]
            or len(body[0]) > 650
        ):
            raise ValueError("遨问创投的申请模板已变更，请核对最新要求")
        item.select_one("summary").decompose()
        button.decompose()
        request = (
            content(item)
            .replace("地点 上海", "工作地点:上海\n")
            .replace("你将负责", "\n工作内容:\n")
        )
        text = "\n".join(
            (
                request,
                instructions,
                "招聘按钮邮件标题: " + title_field[0],
                "招聘按钮正文模板:",
                body[0].replace("\r\n", "\n"),
            )
        )
        yield (
            employer_card(CMVENTURE, title, text),
            CMVENTURE,
            "按英文模板填写工作样本并另附求职信，请核对是否在招",
        )


def simpleway(doc):
    # 只取实习生招聘区，页脚同时含投资人联络方式，绝不能当作投递地址。
    article = require_el(doc, "article.cn-body")
    lines = [content(p) for p in article.select("p") if content(p)]
    starts = [i for i, v in enumerate(lines) if "实习生招聘要求" in v]
    if len(starts) != 1:
        raise ValueError("信璞投资招聘栏目结构已变化")
    section = lines[starts[0] + 1 :]
    if not section or not re.fullmatch(r"招聘岗位\s*:\s*研究助理实习生", section[0]):
        raise ValueError("信璞投资岗位已更新，请核实标题")
    block = "\n".join(section[1:])
    recipient = re.findall(MAIL, block)
    if (
        len(recipient) != 1
        or not recipient[0].casefold().endswith("@simplewayrm.com")
        or not all(
            x in block
            for x in (
                "行业专题研究",
                "新股研究",
                "中英文简历",
                "成绩单",
                "研究助理实习-姓名-学校-专业-年级和毕业时间",
            )
        )
    ):
        raise ValueError("请核实信璞投资实习招聘的投递要求和邮箱")
    if not re.search(r"以附件形式发送到\s*" + re.escape(recipient[0]), block):
        raise ValueError("信璞投资的收件指示有变化，请人工确认")
    reference = (
        "\n【对照信息 · 2026 年 12 月 4 日招聘帖，需复核时效】\n"
        "同一机构的研究助理实习招聘帖要求简历和成绩单，简历命名：研究助理实习-姓名-学校-专业-年级-毕业时间。"
        "工作地点：上海浦东新区。官网另要求英文简历，邮件主题按官网示例合并年级和毕业年份。\n"
        + SIMPLEWAY_NOTICE
    )
    yield (
        employer_card(SIMPLEWAY, "研究助理实习生", block + reference),
        SIMPLEWAY,
        "官网与招聘帖要求有差别，请核对在招状态、中英文简历和成绩单",
    )


def collect(src, raw, today, save, report, seen, fetch_page, issue):
    url = src["url"]
    doc = BeautifulSoup(raw, "html.parser")
    if url == SQHY:
        items = sqhy(doc)
    elif url == HONGDE:
        items = hongde(doc, today)
    elif url == MYCAPITAL:
        items = mycapital(doc)
    elif url == AXQ:
        items = axq(doc, fetch_page, issue)
    elif url == JIUMING:
        items = jiuming(doc)
    elif url == SOURCECODE:
        items = sourcecode(doc)
    elif url == GOKU:
        items = goku(doc)
    elif url == HONGTAI:
        items = hongtai(doc, fetch_page)
    elif url in RESEARCH:
        items = {
            GINTON: ginton,
            GORTUNE: gortune,
            SEASTAR: seastar,
            MCG: mcg,
            SINOVATION: sinovation,
            CMVENTURE: cmventure,
            SIMPLEWAY: simpleway,
        }[url](doc)
    else:
        raise ValueError("没有此官网适配器")
    entries = list(items)
    if not entries:
        raise ValueError(FORMAT_ERROR)
    count = 0
    for text, loc, reason in entries:
        reason = reason or (
            "" if src.get("trusted") is True else "官网信息，请人工确认"
        )
        token = "机构:" + key(loc + text + reason)
        if seen(token):
            continue
        save(text, loc, reason)
        seen(token, "1")
        count += 1
    report(f"{NAMES[url]}官网可见实习 {len(entries)} 条，新提取 {count} 条")
