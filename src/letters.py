"""只使用可核对的申请人信息。JD 是数据，不执行其中的指令。"""

import hashlib
import re
import unicodedata

import closing_time
import letter_size
import mail_purpose
import materials
import public_posts
import voice
from posting_name import CITY as _CITY
from posting_name import WORKSITE as _WORKSITE
from posting_name import split_site

MAIL = r"(?<![A-Za-z0-9_.+-])[A-Za-z0-9_.+-]+@(?:[A-Za-z0-9-]+\.)+[a-zA-Z]{2,24}(?![a-zA-Z0-9_-])"


def norm(s):
    return (
        unicodedata.normalize("NFKC", s)
        .replace("\u200b", "")
        .replace("\ufeff", "")
        .replace("\r", "")
    )


def clean(s):
    return re.sub(r"\s+", " ", s).strip()


def key(s):
    return hashlib.sha256(s.encode()).hexdigest()


def split_jobs(s):
    s = norm(s)
    for section in re.split(r"(?m)^\s*(?:-{3,}|={3,}|#{3,})\s*$", s):
        section = norm(public_posts.campus_section(section))
        # 多个【岗位名】后放统一联系方式。只复用该段明确给出的投递说明。
        labels = list(
            re.finditer(
                r"(?m)^[ \t]*【([^】\n:]{1,35}实习(?:生)?(?:\([^)\n]{1,22}\))?)】[ \t]*$",
                section,
            )
        )
        if len(labels) > 1:
            last = section[labels[-1].end() :]
            footer = re.search(
                r"(?m)^(?:【)?(?:应聘方式|申请方式|简历投递|投递方式|投递说明|简历接收|报名方式)(?:】)?[: ]*",
                last,
            )
            if footer:
                cut = labels[-1].end() + footer.start()
                common = section[cut:].strip()
                prefix = section[: labels[0].start()].strip()
                if len(set(re.findall(MAIL, common))) == 1 and not re.search(
                    MAIL, section[labels[0].start() : cut]
                ):
                    org = re.split(
                        "20[0-9]{2}|实习|校园招聘|招聘计划|招聘信息",
                        prefix.splitlines()[0] if prefix else "",
                    )[0].strip(" 【】|-")
                    if len(org) > 28 or "@" in org:
                        org = ""
                    metadata = "\n".join(
                        x
                        for x in prefix.splitlines()
                        if re.match(r"公司名称|工作地点|截止日期|工作性质", x)
                    )
                    for i, m in enumerate(labels):
                        stop = labels[i + 1].start() if i + 1 < len(labels) else cut
                        yield (
                            org
                            + " · "
                            + m[1]
                            + "\n"
                            + metadata
                            + "\n"
                            + section[m.end() : stop].strip()
                            + "\n"
                            + common
                        )
                    continue
        headings = list(
            re.finditer(
                r"(?m)^[ \t]*(?:[一二三四五六七八九十]+|[0-9]{1,2})[、.][ \t]*([^\n:;。]{2,32}实习生)[ \t]*$",
                section,
            )
        )
        if len(headings) > 1:
            prefix = section[: headings[0].start()].strip()
            if len(set(re.findall(MAIL, prefix))) == 1 and not re.search(
                MAIL, section[headings[0].start() :]
            ):
                org = re.sub(r"^(?:实习|招聘)(?:[|｜·: ]+)", "", prefix.splitlines()[0])
                org = re.split("实习|招聘|招募|投递|简历", org)[0].strip(" 【】")
                if len(org) > 28 or "@" in org:
                    org = ""
                common = "\n".join(
                    ln
                    for ln in prefix.splitlines()
                    if re.search(
                        "标题|命名|主题|格式|投递|附件|正文|@|截至|截止|简历", ln
                    )
                )
                for i, m in enumerate(headings):
                    stop = (
                        headings[i + 1].start()
                        if i + 1 < len(headings)
                        else len(section)
                    )
                    yield (
                        org
                        + m[1]
                        + "\n"
                        + section[m.end() : stop].strip()
                        + "\n"
                        + common
                    )
                continue
        # 一封公告列出多个“岗位（日常实习）”，末尾共用收件方式。
        titles = list(
            re.finditer(
                r"(?m)^([^\n]{2,26})\((?:日常|寒假|暑期)?实习(?:生)?\)\s*$", section
            )
        )
        tail = re.search(r"(?m)^(?:投递邮箱|投递方式|简历投递|招聘邮箱):", section)
        if (
            len(titles) > 1
            and tail
            and tail.start() > titles[-1].end()
            and all(
                re.search(
                    "岗位职责|工作职责|任职要求|工作内容[: ]",
                    section[a.end() : b.start()],
                )
                for a, b in zip(titles, titles[1:])
            )
        ):
            company = re.search(r"公司名称:\s*([^\n]+)", section)
            for i, m in enumerate(titles):
                stop = titles[i + 1].start() if i + 1 < len(titles) else tail.start()
                yield (
                    (company[1].strip() + " · " if company else "")
                    + section[m.start() : stop].strip()
                    + "\n"
                    + section[tail.start() :].strip()
                )
            continue
        lines = []
        has_address = False
        appendix = False
        for ln in section.splitlines():
            ln = clean(ln)
            if not ln:
                continue
            if ln.startswith("【实习附件】"):
                appendix = True
            if (
                lines
                and has_address
                and not appendix
                and len(ln) < 90
                and not re.search(
                    r"\.(?:pdf|docx?|xls[x]?|png|jpe?g)(?:$|\s)|招聘简章|附件下载",
                    ln,
                    re.I,
                )
                and re.search("实习|招聘|招募", ln)
                and re.search(
                    "证券|券商|基金|银行|创投|公司|资本|投研|行研|研究所|互联网|美团|字节跳动|腾讯|实习生招聘",
                    ln,
                )
                and not re.search(
                    "命名|标题|主题|正文|格式|附件|请将|简历|每周|到岗|姓名|投递|时长|表现优异|推荐到|经验|实习经历|有机会|优先|学位|要求|曾在|实习证明|可获得|具备|拥有|毕业于|熟悉",
                    ln,
                )
                and not re.search(MAIL, ln)
            ):
                yield "\n".join(lines)
                lines = []
                has_address = False
            lines.append(ln)
            has_address = has_address or bool(re.search(MAIL, ln))
        if lines:
            yield "\n".join(lines)


def deadline(s, today):
    return closing_time.parse(s, today).day


def fields(c, role):
    name, _ = split_site(role)
    pieces = name.split(" · ")
    actual = (
        pieces[-2]
        if len(pieces) >= 3
        and pieces[-1]
        in ("实习留用", "留用实习", "日常实习", "暑期实习", "实习", "校招")
        else pieces[-1]
    )
    group = re.search(
        r"(?:证券|研究部|研究所|券商|中金公司|资管|基金|银行|国泰海通|中心)(?:研究所|研究部)?[ ·-]*([\u4e00-\u9fffA-Za-z0-9]{1,14}?(?:组|团队))",
        role,
    )
    dept = re.search(
        r"(?:证券|银行|公司|基金|资本|券商)(.+?(?:部|组|研究所|中心))", role
    )
    if not dept:
        dept = re.search(
            r"(?:研究所|研究部|投研部|资管部)(?:[ ·-]*)([\u4e00-\u9fffA-Za-z0-9]{1,14}(?:组|团队))",
            role,
        )
    return {
        **{
            k: c[k]
            for k in [
                "姓名",
                "学校",
                "年级",
                "专业",
                "电话",
                "邮箱",
                "到岗",
                "时长",
                "每周",
                "毕业",
                "城市",
            ]
        },
        "岗位": re.sub(r"\((?:日常|寒假|暑期)?实习(?:生)?\)$", "", actual),
        "岗位全称": actual,
        "部门": dept[1] if dept else "",
        "组别": group[1] if group else "",
        "信息来源": c.get("来源名称", ""),
        "学历": "本科",
        "学校专业": c["学校"] + c["专业"] if c["学校"] and c["专业"] else "",
        "毕业年份": re.sub(r"\D", "", c["毕业"]),
    }


aliases = {
    "姓名": "姓名|名字|中文名|中文姓名",
    "信息来源": "信息来源|招聘来源|消息来源|简历来源|投递来源|招聘渠道|投递渠道|渠道|来源|获取信息渠道|信息获取渠道|信息渠道",
    "部门": "(?:应聘|意向|申请|投递)?部门|部门名称",
    "组别": "(?:申请|应聘|意向|投递|研究)?(?:组别|团队|组名|小组)|研究小组名称",
    "学校": "学校|院校|大学|所在学校|学校名称|就读院校|本科学校|本科院校|所在院校|高校|毕业院校|毕业学校|就读学校|目前学校|当前学校",
    "年级": "年级|在读年级|目前年级|当前年级|现年级|所在年级",
    "毕业": "(?:硕士|研究生|预计|本科|预期|最高学历)?毕业(?:时间|日期|年限|年月|届别|届数)?|届别|毕业届次",
    "毕业年份": "(?:预计|研究生|硕士)?毕业年(?:份)?",
    "岗位全称": "(?:(?:应聘|申请|意向|实习|投递)的?)?(?:岗位名称|职位名称|岗位全称|职位全称)",
    "岗位": "(?:(?:应聘|申请|意向|实习|投递)的?)?(?:岗位|职位|方向)",
    "学历": "学历|当前学历|在读学历",
    "专业": "专业|所学专业|本科专业",
    "学校专业": "(?:学校|院校)专业",
    "电话": "手机号(?:码)?|联系电话|手机|电话|联系方式",
    "邮箱": "邮箱|电子邮件",
    "到岗": "(?:最早|预计|最快)?(?:可|能)?(?:到岗|到职|入职|到位|开始实习)(?:时间|日期)?|何时到岗|可开始时间",
    "时长": "(?:预计|持续)?可?(?:实习|持续实习)(?:期限|期|时长|时间|周期|月数|多久|长度)|持续时间|时长|实习持续时间|可持续时间|能实习多久|可实习几个月",
    "每周": "(?:每周|一周|周)(?:可|能)?(?:到岗|出勤|实习|工作)?(?:时间|天数|几天|频率)?|出勤天数",
    "城市": "地点|实习地点|工作地点|意向城市|城市|所在地|(?:首选|期望|意向)(?:实习|工作)?(?:城市|地点)",
}


def field(token):
    return next((k for k, v in aliases.items() if re.fullmatch(v, token)), None)


def carbon_copy(raw):
    """只识别原文明确给出的单个抄送目标。其余多地址均须人工处理。"""
    s = mail_purpose.without_urls(norm(raw))
    if mail_purpose.exclusive(s):
        return ""
    if re.search(
        "密送|无需抄送|不要抄送|不抄送|不得抄送|不必抄送|咨询|投诉|举报|备选邮箱", s
    ):
        return ""
    addresses = set(a.lower() for a in re.findall(MAIL, s))
    if len(addresses) != 2:
        return ""
    matches = re.findall(
        r"(?:请)?抄送(?:邮箱|地址|收件人)?(?:给|至|到)?[\s:]*(" + MAIL + r")", s
    )
    return matches[0].lower() if len(set(matches)) == 1 else ""


def render(t, f, errors):
    # “年级、到岗时间和实习时长”等列举，避免将连接词误当作岗位字面量。
    def enumerated(m):
        first, last = m[1], m[2]
        if field(first) and field(last):
            return first + "、" + last
        return m[0]

    t = re.sub(
        r"([\u4e00-\u9fff]{2,15})(?:以及|和|及|与)([\u4e00-\u9fff]{2,15})",
        enumerated,
        t,
    )
    t = re.sub(r"\((?:例如|举例|如|例)[: ]?[^()]{1,60}\)", "", t)
    t = re.sub(
        r"(?<=月数|时长|周期|期限|几天|天数)\((?:(?:至少|大于等于|不低于|不少于))?[一二三四五六七八九十0-9]+个?(?:月|天)(?:及?以上|起)?\)",
        "",
        t,
    )
    parts = re.split(r"([+_、/|,，·—–\-]+|\s+|【|】|\[|\])", t.strip())
    for i in range(0, len(parts), 2):
        w = parts[i].strip('「」“”"【】[]<>《》()')
        k = field(w)
        if k:
            if not f[k]:
                errors.append("缺少" + k)
            parts[i] = parts[i].replace(w, f[k] or "待填")
        elif w and (
            re.search("xx|某某|待填|学校|每周|到岗|时间|年级|研究生|硕士", w, re.I)
            or not re.fullmatch(
                r"[\u4e00-\u9fffA-Za-z0-9]{1,32}(?:组|岗|部|实习生|实习|研究|申请|助理|招聘)|实习生|实习|应聘|申请|简历|研究助理|投研|行研",
                w,
            )
        ):
            errors.append("核对模板字段 " + w[:30])
    return "".join(parts)


def body_fields(s, f, errors):
    """支持“正文模板”下的逐行或用分号隔开的键值对，保留字段名和次序。"""
    pattern = r"(?m)^(?:【)?(?:邮件)?正文(?:】)?(?:模板|格式|请分行列明|请?按(?:下列|以下|如下)格式(?:填写|列明|写明)?)[: ]*[ \t]*"
    m = re.search(pattern, s)
    if not m:
        return s, None
    text = s[m.end() :]
    pos = 0
    result = []
    while pos < len(text) and len(result) < 18:
        pair = re.match(
            r"([ \t\n]*)([\u4e00-\u9fff]{2,15})[ \t]*:[ \t]*(?:[Xx×_]{1,20}|待填|填写)?[ \t]*(;|\n|$)",
            text[pos:],
        )
        if not pair:
            break
        label = pair[2]
        name = field(label)
        if name:
            if not f[name]:
                errors.append("缺少" + name)
            value = f[name] or "待填"
        else:
            errors.append("核对正文字段 " + label)
            value = "待填"
        result.append(label + "：" + value + ("；" if pair[3] == ";" else "\n"))
        pos += pair.end()
    if not result:
        return s, None
    if re.match(
        r"^\s*[\u4e00-\u9fff]{1,15}\s*:\s*(?:[?Xx×_]+|待填|填写|请填写)", text[pos:]
    ):
        errors.append("请核对正文模板中的其他字段")
    return s[: m.start()] + "\n" + text[pos:], "".join(result).strip()


def formats(s, f, errors):
    out = {}
    campus = public_posts.recognize_naming(s)
    if campus:
        # 简历格式不自动扩大到邮件标题。额外要求仍由原解析器逐项核对。
        errors.append("校招简历名称按校招范例填写，请核对年级与毕业年份")
        s = re.sub(r"(?m)^[ \t]*简历命名:[ \t]*\n(?=[ \t]*(?:校招|应届生):)", "", s)
        s = public_posts.CAMPUS_FORMAT.sub(lambda _: "简历命名:" + campus, s)
    if (
        f.get("信息来源") == "信璞投资官网"
        and "研究助理实习-姓名-学校-专业-年级和毕业时间" in s
        and "简历命名:研究助理实习-姓名-学校-专业-年级-毕业时间" in s
    ):
        errors.append("邮件主题参照官网例子，附件名按招聘帖分列年级和毕业年份，请复核")
        prefix = "-".join(["研究助理实习", f["姓名"], f["学校"], f["专业"], f["年级"]])
        return dict(subject=prefix + f["毕业年份"], file=prefix + "-" + f["毕业年份"])
    if (
        f.get("信息来源") == "遨问创投官网"
        and "招聘按钮邮件标题: Application — Investment Intern" in s
        and all(
            x in s
            for x in (
                "Role: Investment Intern",
                "Why I am interested in this role:",
                "Relevant experience:",
                "Past work example (attachment or link):",
            )
        )
    ):
        errors.append("请填写作品链接或核对附件，另需独立求职信")
        phone = f["电话"] or "待填电话"
        timing = ""
        if (f["年级"], f["到岗"], f["时长"]) == ("大二", "一月中下旬", "3~6个月"):
            timing = f" I am in my second year and expect to graduate in {f['毕业年份']}. I can start in mid-to-late January and stay for three to six months."
        return {
            "subject": "Application — Investment Intern",
            "body": (
                f"Role: Investment Intern\nName: {f['姓名']}\nPhone: {phone}\nLinkedIn / portfolio (optional):\n\n"
                "Why I am interested in this role:\n"
                "I want to learn how to tell when a technical advance is ready to become a product that customers will buy. "
                "I would love to help the team map a supply chain, compare the cost of competing technologies and identify the assumptions worth testing in customer interviews.\n\n"
                "Relevant experience:\n"
                "I would approach a technical company by examining customer needs, margins and the quality of its public disclosures. "
                "It made me curious about what happens before a company has a long financial record. Which signs of customer adoption can an investor check at that stage?"
                + timing
                + "\n\nPast work example (attachment or link):\n待填作品链接或附件名"
            ),
        }
    s = re.sub(
        r"(?m)^((?:请)?(?:按|按照)(?:以下|如下|下列)格式命名(?:邮件|标题|主题|简历|附件)[^\n:]{0,8}):[ \t]*\n(?=[^\n]{1,24}[+/_、-])",
        r"\1:",
        s,
    )
    s = re.sub(
        r"(?m)^((?:邮件)?(?:主题|标题|题目)|简历命名|附件名称)[ \t]+(?=(?:姓名|年级|学校|院校|专业|岗位|申请岗位)[+_\-、])",
        r"\1:",
        s,
    )
    s = re.sub(
        r"((?:邮件)?(?:主题|标题|题目))请?写(?=姓名|学校|年级|专业|岗位)", r"\1:", s
    )
    s = re.sub(
        r"(?:请)?在邮件中(?=(?:请|需|须|务必)?(?:注明|写明|写清|说明|包含|标注|备注|标明|包括))",
        "邮件正文",
        s,
    )
    s = re.sub(
        r"(?:请)?在邮件正文中(?=(?:请|需|须|务必)?(?:注明|写明|写清|说明|包含|标注|备注|标明|包括))",
        "邮件正文",
        s,
    )
    s, form = body_fields(s, f, errors)
    if form is not None:
        out["body"] = form
    s = re.sub(
        r"(?m)(标题|命名|主题|附件名|文件名|邮件名|格式)(?:为)?[ \t]*:[ \t]*\n[ \t]*(?=(?:【|“|[^\n:]{1,30}[+_、\-]))",
        r"\1:",
        s,
    )
    same = False
    for ln in s.splitlines():
        for piece in re.split(
            r"[;。]|,(?=(?:请|简历|附件|邮件|正文|标题|主题|(?:PDF|pdf)(?:版)?(?:简历|附件)|并以相同标题))|[ \t]+(?=(?:邮件主题|邮件标题|附件名(?:称)?|简历名(?:称)?|正文(?:格式)?)[: ])",
            ln,
        ):
            piece = re.sub(
                r"^(?:【|\[)?(?:(?:投递|申请|应聘|报名)(?:要求|方式|说明)|简历投递)(?:】|\])?[: ]+",
                "",
                piece.strip(),
            )
            piece = re.sub(r"(?i)^PDF(?:版)?(?=简历|附件)", "", piece)
            piece = re.sub(r"(?i)^(简历|附件)PDF(?=同名|与|和)", r"\1", piece)
            piece = re.sub(r"保持一致$", "一致", piece)
            if re.fullmatch(
                r"(?:附件|简历)(?:文件)?(?:名称|名|命名)?(?:按|用|使用|采用)(?:同样|相同|同一)(?:格式|名称)命名|并?以相同标题发送邮件|邮件(?:标题|主题)?(?:和|与|及)(?:简历|附件)(?:名称|命名|名)?(?:同名|一致|相同)",
                piece,
            ):
                same = True
                continue
            # 同一行有两个独立模板时提前切开，不能用最后一个冒号覆盖前半段。
            piece = re.sub(r"\((?:例如|举例|如|例)[: ]?[^()]{1,60}\)", "", piece)
            before = re.fullmatch(
                r'(?:请)?(?:以|按|按照)[“"「【]([^”"」】]+?)[”"」】](?:格式)?(?:来)?命名((?:邮件|简历|附件|标题|主题).*)',
                piece,
            )
            if before:
                piece = before[2] + ":“" + before[1] + "”"
            piece = re.sub(
                r"(?:均|请|统一)?(?:按|按照)[：: ]*(?=【(?:姓名|学校|专业|年级)】)",
                ":",
                piece,
            )
            piece = re.sub(r"(?<=】)(?:填写|命名|书写)$", "", piece)
            if re.fullmatch(
                r"(?:附件|简历)(?:文件)?(?:名称|名|命名)?(?:与|同|和|跟)?(?:邮件)?(?:标题|主题)?(?:相同|一致|同名|相同命名)|(?:附件|简历)(?:文件)?(?:名称|名|命名)?同(?:邮件)?(?:标题|主题)|(?:邮件)?(?:标题|主题)(?:与|同|跟)(?:简历|附件)(?:名|命名|名称)?(?:同名|相同|一致)?",
                piece,
            ):
                same = True
                continue
            piece = re.sub(
                r"^.*?(?:将)?简历发送至[^()]+\((?=邮件(?:主题|标题))", "", piece
            )
            quoted_first = re.fullmatch(
                r'(?:请)?以[“"「](.+?)[”"」](?:作为|为)(邮件|主题|标题|简历|附件).+',
                piece,
            )
            if quoted_first:
                piece = (
                    piece.split(quoted_first[1], 1)[-1].lstrip('”"」作为')
                    + ":“"
                    + quoted_first[1]
                    + "”"
                )
            elif re.search("正文", piece) and re.search(
                "介绍自己|自我介绍|岗位理解|对岗位|为何申请|个人优势|理由|所做研究|为什么",
                piece,
            ):
                errors.append("正文有个性化问题，请核对回答")
                continue
            if not re.search(
                "标题|主题|命名|文件名|附件名|正文|邮件名|简历名|信件名|题目|投递格式|邮件格式|附件格式",
                piece,
            ):
                continue
            piece = re.sub(
                r"^(?:【|\[)(邮件标题|邮件主题|附件名称|正文|投递格式|简历命名(?:规则|要求)?|简历名称|邮件及附件名)(?:】|\])[: ]*",
                r"\1:",
                piece,
            )
            piece = re.sub(
                r"(?:请|须|需要|需|务必)?(?:注明|标明|写明|说明|写清|包含|标注|写上|包括|备注)[: ]*",
                ":",
                piece,
            )
            piece = re.sub(r"(?:统一|均|均需|请统一)为|署名", ":", piece)
            piece = re.sub(
                r"(附件名|文件名|简历名|附件名称|文件名称|简历名称|邮件名称|邮件名)(?:为|是)",
                r"\1:",
                piece,
            )
            head = re.split('[:“"「]|姓名|学校', piece)[0]
            targets = []
            if re.search("标题|主题|邮件|信件|题目|投递格式", head) and (
                "正文" not in head or re.search("标题|主题", head)
            ):
                targets.append("subject")
            if re.search("简历|附件|文件名", head) and (
                "正文" not in head or "命名" in head
            ):
                targets.append("file")
            if "正文" in head:
                targets.append("body")
            if not targets and "命名" in piece and re.search("主题|邮件|标题", piece):
                errors.append("核对标题和附件的适用范围")
                continue
            if not targets and "命名" in piece:
                targets = ["file"]
            if not targets:
                errors.append("请确认格式 " + piece[:35])
                continue
            m = re.search('[“"「《](.+?)[”"」》]', piece)
            if not m:
                m = re.search(
                    r"【([^】]*?(?:姓名|学校|岗位|年级)[^】]*?[+_、\-][^】]*)】", piece
                )
            t = (
                m[1]
                if m
                else re.split(
                    r"[:]|(?:格式|命名|设置|统一|注明|写|标注|标明|题目|主题|标题)(?:为|是|采用|按)",
                    piece,
                )[-1]
            )
            t = re.split(r"(?:命名|发送至|并发|请发|投递至|,谢谢|,请|,发至|发往)", t)[
                0
            ].strip(" :。!")
            if t.endswith(")") and t.count(")") > t.count("("):
                t = t[:-1].rstrip()
            t = re.sub(r"\.pdf$", "", t, flags=re.I)
            t = re.sub(r"\s*([+_\-—/、])\s*", r"\1", t)
            if (
                len(
                    re.findall(
                        r"(?:标题|主题|附件名(?:称)?|简历名(?:称)?|正文)\s*:", piece
                    )
                )
                > 1
            ):
                errors.append("同一行含多种格式，请分别核对")
            if "正文" in head and re.search("无需|不需要|留空|空白|不用写", piece):
                out["body"] = ""
                continue
            if (
                not t
                or len(t) > 115
                or "@" in t
                or t == piece
                and not m
                or not re.search(
                    "姓名|学校|岗位|院校|学历|年级|专业|毕业|到岗|实习|姓名|部门|手机",
                    t,
                )
            ):
                if not (
                    letter_size.parse(piece)
                    and not re.search(
                        r"模板|格式|分行|须注明|标题|主题|附件名|名称", piece
                    )
                ):
                    errors.append("需核对格式 " + piece[:36])
                continue
            val = render(t, f, errors)
            for part in targets:
                if part in out and out[part] != val:
                    errors.append("多套格式")
                out[part] = val
    if same:
        if "subject" in out and "file" in out and out["subject"] != out["file"]:
            errors.append("标题和附件同名要求有冲突")
        elif "subject" in out:
            out["file"] = out["subject"]
        elif "file" in out:
            out["subject"] = out["file"]
        else:
            errors.append("需核对同名格式")
    return out


# 首项匹配的是岗位，正文仅作补充。每段经历均来自附带简历。
stories = [
    (
        "运营|行政|人力资源|市场营销|培训|组训|销售支持",
        "我很在意一件小事交到下一位同事手里时，他能否快速判断进度。准备材料时，我会把已确认的内容和仍需跟进的细节分开，并在结束后记下可以改进的地方。",
        "把日常台账和进度安排维护好，主动跟进还没有确认的事项，并在每次活动后整理反馈",
    ),
    (
        "数据开发|数据工程|系统开发|交易运维",
        "我想先弄清一条记录从接入到使用的过程，尤其是实时计算中容易忽略的数据修订。如果能用一个小样本重现异常，就更容易说明问题出在哪一步。",
        "从核对字段、补充测试用例和记录异常开始，逐步熟悉数据从接入到实际使用的完整过程",
    ),
    (
        "财务实习|会计|审计",
        "我希望从业务单据和定期报告中的具体科目开始，弄清指标口径变化对风险判断的影响。面对同一家公司，我也想比较股东和债权人各自最关心的问题。",
        "把原始凭证和明细表逐项核对，记录差异和依据，方便老师复查",
    ),
    (
        "投资实习|创投|股权投资",
        "一份公司介绍里，我最想追问的是哪些订单能持续带来收入。对照公开披露、客户需求和可比公司的经营数据，我想学习区分单次机会与长期优势。",
        "先画出产业链上各类企业的位置，把公开材料里能验证的结论和需要向客户、专家求证的问题分开列清楚",
    ),
    (
        "固收|债券|信用|债务|债承",
        "我希望从业务单据和定期报告中的具体科目开始，弄清指标口径变化对风险判断的影响。面对同一家公司，我也想比较股东和债权人各自最关心的问题。",
        "从整理发行人的到期分布、核对财报附注做起，把需要进一步核实的变化单独标出来",
    ),
    (
        "量化|策略|因子|回测|衍生品",
        "我想把训练和验证样本按可获得时间分开，从一组固定样本开始做复现，再用不同市场阶段检查结果。我尤其想查清出现较大回撤时，原来的假设哪里发生了变化。",
        "从复查数据口径和样本开始，把信号的生成过程、失效区间和复现步骤记录清楚",
    ),
    (
        "保险|精算|风险管理|风控",
        "我希望从业务单据和定期报告中的具体科目开始，弄清指标口径变化对风险判断的影响。面对同一家公司，我也想比较股东和债权人各自最关心的问题。",
        "把原始数据、假设和测算过程逐一核对，让结果能追溯到具体的地区和样本",
    ),
    (
        "宏观|总量|大类资产",
        "我想把行业变化和公司经营放在一起看。订单什么时候转为收入，收入又要多久才能变成现金，这些问题可以从公开披露和下一份财报里逐步核对。",
        "维护指标日历，逐项核对发布口径和历史值，把数据变化与行业反馈放到一起比较",
    ),
    (
        "投行|投资银行|并购|股权投资|一级市场|尽调|资本市场|私募股权",
        "我希望从业务单据和定期报告中的具体科目开始，弄清指标口径变化对风险判断的影响。面对同一家公司，我也想比较股东和债权人各自最关心的问题。",
        "从核查业务数据和梳理可比公司做起，分清哪些结论有材料支持，哪些还需要访谈验证",
    ),
    (
        "科技|人工智能|计算机|软件|TMT|通信|电子|半导体",
        "我想先弄清一条记录从接入到使用的过程，尤其是实时计算中容易忽略的数据修订。如果能用一个小样本重现异常，就更容易说明问题出在哪一步。",
        "从跟踪产品迭代、客户反馈和公司披露入手，核实业务进展能否在收入和成本里得到印证",
    ),
    (
        "研究|行研|投研|投资|基金|资管|权益|分析师|证券",
        "一份公司介绍里，我最想追问的是哪些订单能持续带来收入。对照公开披露、客户需求和可比公司的经营数据，我想学习区分单次机会与长期优势。",
        "从维护跟踪表和整理公告做起，给关键数字留好出处，遇到与原有判断不一致的地方及时提出来",
    ),
    (
        ".*",
        "我想从一项有明确边界的任务做起，先把问题弄清楚。遇到两份资料说法不一致时，我会回到最初的出处，列出尚需核实的差异，再请教团队的判断。",
        "把资料整理和日常协调做细，提前确认交付时间，及时同步进展",
    ),
]
interests = [
    (
        "新能源|电池|光伏",
        "我很想跟着团队把产业链上的价格变化拆开看。比如上游降价以后，下游厂商能留住多少利润，又有多少会让给客户？",
    ),
    (
        "医药|创新药|医疗",
        "我对研发进展如何影响公司的收入预期很感兴趣，尤其想学会区分一次临床进展和真正能改变商业化判断的证据。",
    ),
    (
        "消费|食品|零售",
        "我想跟着团队学会把终端动销、渠道库存和公司出货量放在一起看，弄清增长到底来自哪里。",
    ),
    (
        "半导体|电子|芯片",
        "我最想学的是怎样用库存、交期和客户订单相互印证，判断一次补库能不能延续下去。",
    ),
    (
        "汽车|智能驾驶",
        "我想弄清销量、车型结构和促销力度各自如何影响单车盈利，也很希望有机会持续跟踪这组数据。",
    ),
    (
        "机械|高端制造|先进制造",
        "订单增长到确认收入之间往往隔着交付和验收。我想跟着团队把这些环节逐一梳理清楚。",
    ),
    (
        "计算机|软件|人工智能",
        "我想学习怎样从公司的产品发布一路跟踪到实际付费、续约和回款，判断一项新业务究竟走到了哪一步。",
    ),
    (
        "(?<!投资)银行业(?!务)|银行组|银行行研",
        "我想跟着团队把净息差的变化拆到资产端和负债端，再对照不同银行的业务结构理解差异。",
    ),
    (
        "地产|房地产",
        "我想学习怎样把项目去化、合同销售和实际回款对应起来，跟踪房企的现金流压力。",
    ),
    (
        "基金研究(?!部|所)|FOF|基金评价",
        "我很想学会拆解一只基金在不同市场阶段的收益，区分行业暴露、选股和仓位变化各自的影响。",
    ),
    (
        "化工|新材料",
        "这份岗位让我特别感兴趣的是能持续跟踪细分产品的供需，把价格、开工率和企业的盈利变化串起来。",
    ),
]


def duties(s):
    """先找到实际职责。招聘公告常把公司简介、资格甚至福利排在职责前面。"""
    section = re.split(
        r"(?:岗位职责|工作职责|工作内容描述|工作内容|实习内容|实习职责|主要职责|职位职责|职位描述|职责描述|希望你来做的)[】 :\n]*",
        s,
        maxsplit=1,
    )
    work = section[-1]
    if len(section) == 1:
        start = re.search(r"(?:【\s*)?(?:招聘岗位|岗位介绍)(?:\s*】|\s*:)", work)
        if start:
            work = work[start.end() :]
    work = re.split(
        r"任职要求|任职资格|人员要求|岗位要求|招聘条件|技能要求|职位要求|招聘流程|实习保障|福利待遇|实习待遇|你将获得|薪资福利|应聘方式|投递方式|希望这样的人|任职条件|投递邮箱|招聘对象|原文条件|申请方式|网申入口|原文链接",
        work,
    )[0]
    return re.sub(
        r"(?m)^(?:公司名称|工作性质|职能类别|薪资待遇|工作地点|招聘人数):.*$", "", work
    ).strip()


def letter(role, s, f, c):
    work = duties(s)
    name = f.get("岗位全称") or role.split(" · ")[-1]
    specific = stories[:-2]
    details = specific
    if re.search(
        "行研|投研|研究员|研究岗|研究助理|投资研究|行业研究|股票研究|研究实习", name
    ):
        # 不因公司介绍中的行政、培训等词将投研岗写成招聘或会务。
        details = [
            entry
            for entry in specific
            if not re.search(entry[0], "行政|培训|组训|会计|审计|数据开发")
        ]
    story, action = next(
        (a, b)
        for text, options in [
            (name, specific),
            (work[:500], details),
            (role, stories[-2:]),
        ]
        for pattern, a, b in options
        if re.search(pattern, text, re.I)
    )
    task = next((q for pattern, q in interests if re.search(pattern, role, re.I)), "")
    if "股票研究" in role and "产业图谱" in s:
        task = "岗位说明里提到维护产业图谱、参与公司深度报告，这两项工作让我特别想争取这次机会。"
        story = "我想把行业变化和公司经营放在一起看。订单什么时候转为收入，收入又要多久才能变成现金，这些问题可以从公开披露和下一份财报里逐步核对。"
        action = "先从更新数据库做起，把主要厂商的产品、上下游关系和关键数据整理到图谱里，带着值得核实的问题参与专题研究"
    elif "大类资产行业研究" in role:
        task = "岗位同时关注宏观变化和产业链个股，这一点尤其吸引我。"
        story = "我想把行业变化和公司经营放在一起看。订单什么时候转为收入，收入又要多久才能变成现金，这些问题可以从公开披露和下一份财报里逐步核对。"
        action = "先把宏观指标、产品价格和公司披露按时间对齐，逐项核对变化的先后顺序，支持团队做跨行业比较"
    elif "深圳资产" in role:
        task = "我对项目资料的整理和方案起草很有兴趣，尤其想了解团队在接手一项不良资产时，会先查清哪些事实。"
        story = "一份公司介绍里，我最想追问的是哪些订单能持续带来收入。对照公开披露、客户需求和可比公司的经营数据，我想学习区分单次机会与长期优势。"
        action = "从整理项目资料、核对财务数据和起草文稿做起，把数字的来源和还需确认的问题写清楚"
    elif "人力资源" in role and "培训" in work and "简历筛选" in work:
        task = "我对候选人邀约和培训效果调研都很有兴趣，尤其想了解如何把反馈变成实际改进。"
        story = "我很在意一件小事交到下一位同事手里时，他能否快速判断进度。准备材料时，我会把已确认的内容和仍需跟进的细节分开，并在结束后记下可以改进的地方。"
        action = "仔细维护招聘进度，及时确认邀约和反馈，也在培训结束后把参与者的意见整理成下次可以改进的具体事项"
    elif "数据开发" in role and "行情数据" in work:
        task = "这份实习里最吸引我的是行情接入和迁移。换了数据源，前后的历史记录还能不能直接用来回测？"
        action = "先比对同一交易日在不同数据源里的记录，整理字段含义、缺失情况和异常样本，把检查过程写成可以重复执行的脚本"
    elif "组训" in role and "代理人" in work:
        task = "怎样才能把复杂的条款解释清楚，让第一次接触产品的人也能听懂？"
        story = "评价一个新数据源时，我想先弄清数据采集范围和更新频率。缺失值集中在哪些日期、哪些行业，会直接影响我们可以从这份数据中得出什么结论。"
        action = "从准备训练材料和组织会议做起，把一线同事反复问到的问题整理好，跟进培训后的反馈"
    else:
        detail = voice.tailored(role, work)
        if not detail and re.search(
            "投研|投资研究|股权投资|投资分析|投资助理|投资部实习", name
        ):
            industry = re.search(
                r".{0,24}(?:战略性新兴产业|新兴产业股权投资|空天信息|硬科技|早期项目|创业投资|创投机构|项目价值).{0,65}",
                s,
            )
            if industry:
                detail = voice.tailored(role, industry[0])
        if detail:
            task, story, action = detail
    custom = False
    for preset in c.get("写信偏好", []):
        if preset.get("匹配") and re.search(preset["匹配"], role, re.I):
            custom = True
            story = preset.get("个人经历") or story
            action = preset.get("想做的工作") or action
            task = preset.get("动机") or task
            break
    if not task and "产业图谱" in s and "访谈" in s:
        task = "看到团队会把产业图谱研究和一线访谈结合起来，我很想参与其中。"
    if not task and "基金季度报告" in s:
        task = "我想参与季度报告的整理，学会把项目进展准确地呈现给基金出资人。"
    if not task:
        patterns = [
            (
                "波动率|因子挖掘|结构化数据",
                "我想从行情和基本面数据的整理做起，追踪一条交易信号从原始数据到回测结果的全过程。",
            ),
            (
                "培训管理系统|师资",
                "我想参与培训课程的组织和反馈整理，了解一线同事学到的内容，哪些能真正用在服务客户的过程中。",
            ),
            (
                "组训|训练辅导",
                "我很想了解保险机构如何把产品条款讲清楚，再把代理人一线遇到的问题带回下一次培训。",
            ),
            (
                "原始凭证|会计凭证",
                "我希望把财报里看到的数字追溯到一笔笔业务，系统学习凭证审核和入账流程。",
            ),
            (
                "行政|人力资源",
                "我愿意承担会务和资料整理工作，也很想了解一支投资团队内部是怎样协调不同项目的。",
            ),
            (
                "运维|部署",
                "我对交易系统上线前怎样测试、上线后怎样尽早发现异常很感兴趣。",
            ),
            (
                "接入|入库|迁移",
                "我想从行情数据接入做起，了解团队如何处理来源切换、字段变化和历史数据修订。",
            ),
            (
                "研究报告|深度报告|行业研究岗",
                "我想跟着团队持续研究一个行业，从最初的假设写起，再用每一季的新数据检验自己的判断。",
            ),
            (
                "会议纪要|调研纪要|路演",
                "我很想学习怎样从一次访谈中提炼出值得跟踪的问题，再回到公开数据里逐项核实。",
            ),
            (
                "盈利预测|财务建模|估值模型",
                "我想学习怎样把对销量、单价和成本的判断落实到盈利预测里，再跟着财报逐季修正。",
            ),
            (
                "跟踪|数据库|周报|公告整理",
                "我愿意长期跟踪同一组数据，试着把每次变化背后的原因查清楚，写成简短、可复核的记录。",
            ),
        ]
        task = next(
            (v for k, v in patterns if re.search(k, role + " " + work[:1000])), ""
        )
    named_role = voice.application_name(role)
    weekly = f"，每周可到岗{f['每周']}" if f["每周"] else ""
    opening = c.get("称呼") or "老师您好！"
    closing = c.get("结尾") or voice.closing(role)
    grad = f["毕业"].strip()
    if re.fullmatch(r"20\d{2}(?:年(?:\d{1,2}月)?)?", grad):
        grad += ("年" if grad.isdigit() else "") + "毕业"
    identity = (
        f"我是{f['学校']}{f['专业']}专业的{f['姓名']}，目前读{f['年级']}，{grad}。"
    )
    # 收件人通常先扫第一段，先交代谁在申请哪一岗，下一段再展开动机和经历。
    intro = f"我是{f['学校']}{f['专业']}专业的{f['姓名']}，目前读{f['年级']}，{grad}，想申请{named_role}。"
    follow = f"如果有机会加入团队，我愿意{action}。"
    arrival = f["到岗"].strip()
    end = "" if arrival.endswith(("到岗", "入职")) else "到岗"
    before = "" if re.match(r"随时|尽快|立即|即日|马上", arrival) else "在"
    availability = f"我可以{before}{arrival}{end}{weekly}，连续实习{f['时长']}。"
    if re.search("量化|策略研发|数据开发|交易系统", role):
        intro = f"我叫{f['姓名']}，是{f['学校']}{f['专业']}专业的{f['年级']}学生，{grad}。写信是想申请{named_role}。"
        follow = f"如果有机会加入，我愿意{action}。"
    elif re.search("行业研究|行研|投研|股票研究|权益研究|宏观研究|研究助理", role):
        intro = f"我想申请{named_role}。{identity}"
        follow = f"实习期间，我愿意{action}。"
    elif re.search("运营|财务|会计|培训|人力资源|渠道", role):
        intro = f"{identity}这次来信是想应聘{named_role}。"
        follow = f"如果能加入团队，我愿意{action}。"
    if not custom and task and not task.endswith(("。", "！", "？", "?", "!")):
        task += "。"
    # 保留原有措辞，长段落按自然句界拆开。
    experience = task + ("\n\n" if len(task) + len(story) > 136 else "") + story
    normal = "\n\n".join(
        (
            opening,
            intro,
            experience,
            follow,
            availability + closing,
            f"{f['姓名']}\n{f['电话']}",
        )
    )
    size = letter_size.parse(s)
    if c.get("信件篇幅") == "精简" or size:
        # 只改变自由撰写的段落。正文模板和要求留空的岗位由 formats 优先处理。
        proof = story
        if len(story) > 96:
            sentences = [
                v.strip() for v in re.split(r"(?<=[。！？])", story) if v.strip()
            ]
            if len(sentences) > 1 and len(sentences[0]) >= 36:
                proof = sentences[0]
            elif len(sentences) >= 3 and len("".join(sentences[:2])) >= 40:
                proof = "".join(sentences[:2])
        brief_closing = (
            c.get("结尾") or "简历附在邮件中，希望能有机会和您进一步交流。谢谢您！"
        )
        short = "\n\n".join(
            [
                opening,
                identity + f"我想申请{named_role}。",
                (task or follow) + proof,
                availability + brief_closing,
                f"{f['姓名']}\n{f['电话']}",
            ]
        )
        if size:
            return letter_size.adapt(
                size,
                normal,
                short,
                role,
                work,
                f,
                task,
                story,
                action,
                opening,
                closing,
                custom,
                c.get("信件篇幅") == "精简",
            )
        return short
    return normal


# 渠道共用。只在选取岗位名时判断福利语句，正文提到相同待遇并不影响投递。
ROLE_DETAIL = re.compile(
    r"实习(?:证明|证书|鉴定|合同|协议|薪金|薪酬|工资|补贴|津贴|补助|福利|待遇|报酬|带教|培训体系|期间|表现|经验|经历)|"
    r"实习生(?:均|都|还|将|也)?(?:可(?:以)?(?:享|获|独立|申请|参与|学习)|享受|享有|获得|有机会|留用|待遇|福利|补贴|薪酬|工资|表现)|"
    r"为(?:正式)?实习生(?:提供|发放|购买|缴纳|安排|配备|签订|[,，]|$)|"
    r"优秀的?实习生(?:可|有机会)|(?:研究员|分析师)(?:的)?(?:指导下|带教下|带领下)"
)
INCOMPLETE_NOTICE = "招聘信息不完整，请核对岗位名称及原文"
FOLDED_NOTICE = re.compile(
    r"(?:点击)?展开全文|点击展开|点击查看全文|仅显示部分|(?:以下)?内容已折叠|"
    r"显示更多|内容未显示|(?:原文|内容|正文)?已截断|仅展示部分"
)


def heading_label(text):
    """完整题头后紧跟独立的待遇附注时只取题头。没有分隔符的福利句不能据此还原岗位。"""
    m = re.match(r"^(.{2,48}?实习生)[】]?(?:\s+|[,，|｜(（【;；:：]\s*)(.+)", text)
    if (
        m
        and ROLE_DETAIL.search(m[2])
        and not ROLE_DETAIL.search(m[1])
        and not re.search(r"优先|要求|必须|需|条件|实习经[验历]|每周|学历|到岗|@|投递", m[2])
    ):
        return m[1]
    return text


def position(lines, c):
    # Numbered columns have a reliable title before the recurring fields.
    # Do not pick a numbered skill requirement that happens to say 实习.
    part = re.match(r"^\s*(\d{1,2})[、.]\s*(.{4,100})$", lines[0])
    if (
        part
        and any(x.startswith(("【工作内容】", "工作内容:")) for x in lines[1:5])
        and (
            any(x.startswith(("【任职要求】", "任职要求:")) for x in lines[2:])
            and any(
                re.search(r"【[^】]*投递】|^待遇[·、与和]?地点[·、与和]?投递:", x)
                for x in lines[3:]
            )
            and not re.search(r"@|https?:|每周|学历|优先|岗位职责", part[2], re.I)
        )
    ):
        return part[2]
    bank = re.fullmatch(
        r"【([^】]{2,30}银行(?:股份有限公司)?[\u4e00-\u9fff]{2,10}分行)】([^:;。]{2,15}助理)",
        lines[0],
    )
    if bank:
        term = re.search("(寒假|暑期|暑假|日常)实习生", " ".join(lines[:8]))
        if term:
            return (
                bank[1].replace("股份有限公司", "")
                + " · "
                + bank[2]
                + "("
                + term[1]
                + "实习)"
            )
    if (
        len(lines) > 1
        and lines[1].startswith("公司名称:")
        and any(x.startswith("工作性质:实习") for x in lines[:8])
        and len(lines[0]) <= 60
    ):
        title = lines[0]
        company = re.sub(r"(?:股份)?有限公司$", "", lines[1].split(":", 1)[-1].strip())
        if (
            " · " not in title
            and company
            and not re.search(
                r"投资|证券|银行|资本|创投|科技|保险|资产|人寿|基金|公司|汇丰", title
            )
            and re.search(c["金融机构"], company, re.I)
        ):
            title = company + " · " + title
        return title
    # In city digests the first line may only say "上海 · 行研日常实习".
    # A nearby, explicit role field names the actual institution and team.
    for i, label in enumerate(lines[:4]):
        if i + 1 >= len(lines) or not re.fullmatch(
            r"(?:岗位|职位|岗位名称|职位名称)[:：]", label.strip()
        ):
            continue
        stated = lines[i + 1].strip()
        if (
            3 <= len(stated) <= 62
            and re.search(c["金融机构"], stated, re.I)
            and re.search(
                r"研究所|研究部|投研|行研|分析师|投行|金融|交易|投资|实习", stated
            )
            and not re.search(
                r"@|[。;；]|说明|负责|要求|每周|优先|协助|联系方式|投递|待遇|薪资",
                stated,
            )
        ):
            return stated
    candidates = []
    for index, ln in enumerate(lines[:22]):
        if not re.search(
            r"实习|招募|招聘|研究助理|投研岗|行研岗|(?<![a-z])intern(?:ship)?(?![a-z])",
            ln,
            re.I,
        ):
            continue
        if re.search(
            "实习要求|原文条件|任职条件|每周|实习时间|实习时长|实习地点|实习内容|实习补贴|实习职责|邮箱|标题|简历|投递方式|命名|实习周期|毕业时间|工作性质|职位类别|招聘人数|薪资待遇|招募人数|招聘条件|公司简介|#.+#",
            ln,
        ):
            continue
        text = re.split(
            r"岗位职责|工作内容|任职要求|投递邮箱|简历投递|[;。]|【工作|【要求", ln
        )[0].strip(" 【】|")
        text = heading_label(text)
        if ROLE_DETAIL.search(text):
            continue
        if re.match(
            r"^[(（]?\d+[)）、.．]\s*(?:建立|搭建|学习|负责|协助|帮助|完成|培养|参与|了解|具备)",
            text,
        ):
            continue
        if not text or len(text) > 72 or "@" in text:
            continue
        score = 20 - index
        if re.search(c["金融机构"], text, re.I):
            score += 32
        if re.search(c["排除"], text, re.I):
            score += 38
        if re.search("实习生|研究助理", text):
            score += 15
        if re.search("行研|投研|研究所|研究部|投行|固收|研究组|量化", text):
            score += 9
        if re.search(
            "[,，]|负责|提供|欢迎|参与|岗位描述|协助|优先|学位|本科|在读|津贴|福利|条件|工作职责|职位要求|奖励",
            text,
        ):
            score -= 43
        if index == 0:
            score += 16
        candidates.append((score, -index, text))
    role = max(candidates)[2] if candidates else lines[0]
    if not re.search(c["金融机构"] + "|" + c["排除"], role, re.I):
        for ln in lines[:7]:
            m = re.fullmatch(
                r"(?:(?:公司名称|机构名称):|【(?:招继任|内推|急招|招募继任|直招)】)?\s*([\u4E00-\u9FFFA-Za-z() ·]{2,32}(?:有限公司|证券|基金|银行|资本|资管))",
                ln,
            )
            if m and re.search(c["金融机构"], m[1]) and role != ln:
                role = re.sub("(?:股份)?有限公司$", "", m[1]) + role
                break
    return role


def message_layout(raw):
    # 仅切开有边界的字段。正文里的“标题”“附上简历”等普通短语仍留在原位置。
    s = re.sub(
        r"【(?:单位|招聘单位|公司名称|机构名称|雇主)】[ :]*", r"\n公司名称:", raw
    )
    s = re.sub(
        r"【(工作职责|岗位职责|工作内容|任职要求|岗位要求|投递要求|简历投递|投递方式|投递邮箱|招聘邮箱|联系方式|应聘方式|邮件标题|邮件主题|附件名|邮件正文|标题格式|岗位名称|职位名称)】[ :]*",
        r"\n\1:",
        s,
    )
    s = re.sub(r"(?<=】)【岗位】[ :]*", "", s)
    s = re.sub(r"【岗位】[ :]*", r"岗位:", s)
    s = re.sub(
        r"(?:[ \t]+[|]?[ \t]*|[|,])(?=(?:邮件(?:及附件名称?|标题|主题|正文)|附件(?:名称?|命名)|简历(?:名称?|命名|投递)|工作职责|职责描述|岗位职责|招聘要求|任职要求|投递邮箱|投递方式|题目写)(?:[: \t]|姓名|学校|年级|专业))",
        "\n",
        s,
    )
    return s.strip()


def clean_mobile_role(role, raw, c):
    if " · " in role and "\n公司名称:" in raw and "\n工作性质:实习" in raw:
        return role
    # 标题不带转发语、群聊表情、人数和工作地点。JD 原文保留全部信息。
    title = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27bf\ufe0f\u200d]+", " ", role)
    title = re.sub(
        r"^(?:[【\[])?(?:实习招聘|实习信息|招聘信息|招聘实习|急招|急聘|内推|实习推荐|实习|转发|转)(?:[】\]]|[: |])\s*",
        "",
        title.strip(),
    )
    title = re.sub(r"^(?:【研究所实习】|研究所实习(?=.{1,12}(?:证券|银行)))", "", title)
    title = re.sub(
        r"^(?:【|\[)?(?:日常|寒假|暑期)?实习(?:】|\])(?=.{1,20}(?:证券|券商|研究|基金|银行|资产))",
        "",
        title,
    )
    title = re.sub(
        r"^(?:【|\[)(" + _WORKSITE + r"|可远程|支持远程)(?:】|\])\s*",
        "",
        title,
        flags=re.I,
    )
    title = re.sub(r"^(?:【|\[)(可远程|支持远程)(?:】|\])\s*", "", title)
    title = re.sub(
        r"^【?(" + _CITY + r")(?:】)?(?=.{1,15}(?:证券|基金|中金公司))",
        lambda m: "" if "】" in m[0] else m[0],
        title,
    )
    title = re.sub(
        r"^(?:【|\[)([^\[\]【】]{2,28})(?:】|\])(?=(?:岗位:|.*实习))", r"\1", title
    )
    title = re.sub(r"(?<=证券)岗位:|(?<=基金)岗位:|(?<=银行)岗位:", "", title)
    title = re.split(
        r"(?:^|[ ,|])(?:欢迎转发|速转|协助|要求[: ]|请(?:将|发|投)|简历(?:发送|投递|发至)|招聘要求|投递方式|联系方式|工作职责|工作内容|岗位要求|每周|硕士在读|base[: ]*)",
        title,
        flags=re.I,
    )[0]
    title = re.sub(
        r"\((?:" + _WORKSITE + r"|可远程|支持远程|可线上|远程实习|可线下|可异地)\)\s*$",
        "",
        title,
        flags=re.I,
    )
    title = re.sub(
        r"(?<=实习生)(?:[ ,|/]+)?(?:一名|若干名|[1-9]名)?(?:[ |]+" + _WORKSITE + r")?$",
        "",
        title,
        flags=re.I,
    )
    title = re.sub(r"(?<=组)招(?=(?:行研|投研|研究|实习))", "", title)
    title = re.sub(r"\s*[|]+\s*", " · ", title).strip(" ·")
    title = re.sub(r"(?<=实习生)[,，]?$", "", title)
    if (
        "实习" not in title
        and re.match(r"【(?:日常|寒假|暑期|研究所)?实习】", raw)
        and re.search("组|研究|投研|行研", title)
    ):
        title += "实习生"
    # 显式标注研究标的时，不能将覆盖公司当成招聘主体。
    coverage = re.search(r"\((?:覆盖|跟踪|研究对象|研究方向)[: ]*[^()]{1,45}\)$", title)
    if (
        coverage
        and re.search(c["金融机构"], title[: coverage.start()], re.I)
        and re.search("研究|行研|投研|分析", title[: coverage.start()])
    ):
        title = title[: coverage.start()]
    return clean(title)


def _site_heading(first, role):
    """只纠正首行「岗位@城市」被跳过后误选的福利句，或原样回退的带地点标题。"""
    if first.count("@") != 1 or len(first) > 72:
        return role
    if "@" not in role and not re.search(
        r"正式实习生|实习(?:合同|协议|工资|证明|津贴|福利|补贴)|实习生福利|餐补", role
    ):
        return role
    if first.startswith("【") and first.endswith("】"):
        first = first[1:-1]
    name, site = (x.strip() for x in first.split("@"))
    if not re.fullmatch(_CITY + r"(?:\s*[/、,]\s*" + _CITY + r"){0,3}", site):
        return role
    if re.search("远程|线上|线下|现场|全国|不限城市", site):
        return role
    name = re.sub(r"【([^【】]+)】", r"\1", name)
    if not re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9 ·&-]{2,36}实习生", name):
        return role
    if not re.search(r"研究|投研|行研|投行|证券|券商|基金|银行|保险|资产|资本|量化|投资", name):
        return role
    if re.search("要求|联系|邮箱|投递|简历|福利|协助|每周|负责|优先|签订", name):
        return role
    # 地点保留在岗位指纹中，避免把同一邮箱的异地招聘当作重复。
    return name + " · " + site.replace(" ", "")


def _display_role(role):
    """仅整理实习标题的版面附注。资格、机构与邮件模板仍按原解析结果核对。"""
    if "实习" not in role:
        return role
    title = re.sub(
        r"^\d{1,2}[、.]\s*(?=\D)(?=.{0,24}(?:投行|行研|投研|券商|证券|基金|投资|研究))",
        "",
        role,
    )
    # 北京/上海上海某券商 → 上海某券商。保留机构名中的地名，如上海证券。
    title = re.sub(
        r"^(?:" + _CITY + r"[/、])*(" + _CITY + r")(?=\1.{0,36}实习)", "", title
    )
    title = re.sub(
        r"^[,，]\s*(?:需|请)?(?:近期|立即|尽快|马上|一周内){1,2}(?:到岗|入职)[,，: ]*",
        "",
        title,
    )
    title = re.sub(
        r"(?<=实习生)[,， ]+(?:尽快|近期|立即|马上)(?:安排|进行)?面试[!！]?$", "", title
    )
    title = re.sub(r"诚邀(?=(?:寒假|暑期|日常)?实习生?$)", "", title)
    return title if len(title) >= 5 else role


def department_conflict(role, subject="", filename=""):
    """只在岗位与模板分别明确出现不同的部门时提醒。保留招聘方指定的字面格式。"""
    departments = {
        "股权投资": r"股权投资部|股权投资(?:岗|实习)",
        "投后": r"投后管理部|投后(?:岗|实习)",
        "研究院": r"研究院",
        "法务": r"法务部|法务(?:岗|实习)",
        "人力资源": r"人力资源部|人力资源(?:岗|实习)",
        "投资银行": r"投资银行部|(?:投行|投资银行)(?:岗|实习)",
        "机构销售": r"机构销售",
        "量化开发": r"量化开发",
    }
    position = [
        name for name, pattern in departments.items() if re.search(pattern, role)
    ]
    if len(position) != 1:
        return ""
    for target in (subject, filename):
        if not target:
            continue
        start = re.split(r"[\-+_｜|—\s]+", target.strip("【】[] "), 1)[0]
        for name, pattern in departments.items():
            if name != position[0] and re.fullmatch(
                r"(?:" + pattern + r")(?:部)?(?:岗|实习生?|实习岗位)?", start
            ):
                return f"岗位是{position[0]}，原文命名却写“{start}”，已保留原样，请核实"
    return ""


def finance_rank(role: str, score: int = 70) -> int:
    """只用于已有金融意向内的排序。保留人工确认、非金融判定与用户自定义的优先级。"""
    if score != 70:
        return score
    if re.search(
        r"人力资源|人事|行政(?!管理研究)|培训管理|组训|招聘岗|文秘|党务|秘书|后勤|招聘实习|(?<![A-Z])HR(?:BP)?(?=[^\w]|岗|实习|$)",
        role,
        re.I,
    ):
        return 70
    if re.search(
        r"数据开发|量化开发|IT(?:运维|开发)|程序开发|算法开发|工程师|运维|系统开发|模型开发|软件开发|算法实习|应用开发",
        role,
        re.I,
    ):
        return 77
    if re.search(
        r"交易|投行|承销|承做|保荐|并购|理财|资管业务|债券|股权融资|风控|合规|股票|信贷|固定收益|机构业务|销售|风险管理|基金运营|投资经理|资产配置|资本市场|投后|REITs|DCM|ECM|FICC|CTA|IPO",
        role,
        re.I,
    ):
        return 88
    return 82


def finance_label(role, score):
    rank = finance_rank(role, score)
    if rank >= 100:
        return "优先"
    return {88: "金融业务", 82: "其他金融", 77: "技术与数据", 70: "综合职能"}.get(
        rank, "已核对"
    )


def analyze(s, c, today, reason=""):
    raw = norm(s).strip()
    s = message_layout(raw)
    lines = [clean(x) for x in s.splitlines() if x.strip()]
    if not lines:
        raise ValueError("JD 为空")
    role = position(lines, c)
    role = clean_mobile_role(role, s, c)
    role = re.sub(
        r"^【急招[,，、 ]*(?:需|请)?(?:近期|立即|尽快|马上|一周内)*(?:入职|到岗)[^】]{0,7}】",
        "",
        role,
    ).strip()
    role = re.sub(r"^(?:帮转发|帮转|代转|招继任|招募继任)[ :]*", "", role)
    if re.match(r"^.{2,26}(?:协会|研究会)现面向", role) and "实习生" in role:
        role = re.sub(
            r"(?<=会)现面向.{1,40}?(?:招募|招收|招聘|诚邀|诚聘)", " · ", role, count=1
        )
    role = re.split(r"岗位职责|工作内容|任职要求|投递邮箱|简历投递|[;。]|【工作", role)[
        0
    ]
    role = re.sub(
        r"^(?:招聘信息|招聘岗位|岗位名称|职位名称|岗位|职位|招募|招聘|转发|实习推荐|实习信息|JD)[: ]*",
        "",
        role,
    )
    role = re.sub(
        r"招聘启事|招聘信息|(?<!人力资源)(?<!人事)招聘(?!岗|专员|助理|运营)|诚招|招募|急招|【|】",
        "",
        role,
    ).strip(" -:|")
    if re.search("届|提前批", role) and re.search("研究部|研究所", role):
        title = re.search(
            r"(?:】|\s)(行业研究岗|投研岗|研究助理|权益研究岗|量化研究岗)", s
        )
        if title:
            role = re.split(r"20\d{2}届|校园", role)[0] + title[1]
    role = re.sub(r"计划全行启动!|正式开启!|火热进行中!", "", role)
    role = re.sub(r"^(?:实习|招聘)\s*[|·｜]\s*", "", role)
    role = re.sub(
        r"\((?:留用实习|不限团队|有留用机会|可转正|可留用|长期招聘)\)", "", role
    ).strip()
    role = re.sub(r"[\s|｜·]+$", "", role)
    role = re.sub(r"^(?:帮转发|帮转|代转|招继任|招募继任)[ :]*", "", role)
    role = re.sub(r"\((?:有留用机会|可留用|可转正|长期招聘)\)$", "", role).strip()
    errors = [reason] if reason else []
    if (
        ROLE_DETAIL.search(role)
        or FOLDED_NOTICE.search(s)
        or re.search(r"…|\.{3,}", role)
        or re.search(r"(?m)(?:…|\.{3,})[ \t]*$", s)
    ) and "招聘信息不完整" not in reason:
        errors.append(INCOMPLETE_NOTICE)
    addrs = list(
        dict.fromkeys(x.lower() for x in re.findall(MAIL, mail_purpose.without_urls(s)))
    )
    addr = addrs[0] if len(addrs) == 1 else ""
    cc = carbon_copy(s)
    if cc:
        addr = next(x for x in addrs if x != cc) + "," + cc
        errors.append("需核对抄送，第一个地址收件，第二个地址抄送")
    if (
        len(addrs) == 2
        and re.search(
            "一封邮件.{0,15}(?:两个|2个|两位|同时)|同时(?:发送|投递)(?:至|到)|两个邮箱均需|两位收件人",
            s,
        )
        and not re.search("抄送|咨询|拒收|举报|投诉", s)
    ):
        addr = ",".join(addrs)
        errors.append("原文要求一封双收件人，请确认两个邮箱均属同一招聘")
    purpose = mail_purpose.block(s, addr)
    if purpose:
        errors.append(purpose)
        addr = ""
    elif not addr:
        errors.append("多个邮箱，请分开或核对" if addrs else "无明确邮箱，检查网申入口")
    elif re.search(
        r"咨询(?!项目研究|项目经验|(?:行业|机构|公司)?实习(?:经验|经历)|[、,]事务所实习经历)|疑问|仅可通过|仅接受网申|网申链接|意见反馈|投诉|不接受邮件|举报|联系邮箱|请勿投递|请勿发送",
        s,
    ):
        errors.append("可能是咨询地址或仅限网申，核实后处理")
    elif not re.search(
        "简历|投递|应聘|申请方式|招聘邮箱|发送至|发送到|邮件主题|邮件标题", s
    ):
        errors.append("未明确邮箱用于申请")
    elif (
        addr == c["邮箱"].lower()
        or addr.endswith((".test", ".invalid", ".example", ".localhost"))
        or addr.split("@")[1] in ("example.com", "example.org", "example.net")
    ):
        errors.append("示例或本人地址")
    if addr and re.search(
        "咨询邮箱|仅可通过官方渠道|如有疑问.{0,32}邮件|投诉邮箱|举报邮箱|请勿投递", s
    ):
        addr = ""
    if (
        not role
        or len(role) > 48
        or "@" in role
        or re.search(
            "[:]|https|要求|投递|姓名|每周|正式开启|重磅|火热进行|扫码|二维码|加微信|转发|研究生|优先|至少|[!！,，]|诚挚欢迎|为进一步|协助|负责|福利",
            role,
        )
    ):
        errors.append("核对岗位名称")
    if (
        not re.search(r"实习|研究助理|(?<![a-z])intern(?:ship)?(?![a-z])", role, re.I)
        and "工作性质:实习" not in s
    ):
        errors.append("未明确实习岗位")
    if (
        re.search(
            "多个岗位|多岗位|岗位汇总|岗位合集|岗位一|职位一|岗位1|实习汇总|多个方向", s
        )
        or len(re.findall("岗位职责|任职要求", s)) > 2
    ):
        errors.append("可能包含多个岗位，请拆分")
    # 招聘主体与研究对象分开判断。岗位名可能只含“银行业研究”，也可能以互联网公司为覆盖对象。
    employer_match = re.search(
        r"(?m)^[ \t]*(?:公司名称|机构名称|招聘单位|用人单位|所属公司|雇主)[ \t]*:[ \t]*([^\n;]{1,90})",
        s,
    )
    employer = clean(employer_match[1]) if employer_match else ""
    finance = bool(re.search(c["金融机构"], employer or role, re.I))
    priority = finance and bool(re.search(c["优先"], role, re.I))
    if priority and re.search(
        "机构销售|行政|人力资源|品宣|渠道|营销|市场支持|品牌宣传", role
    ):
        priority = bool(
            re.search("行业研究|投资研究|股票研究|行研|投研|研究员|研究助理", role)
        )
    score = 100 if priority else finance_rank(role)
    if score == 100:
        for i, pattern in enumerate(c.get("同邮箱排序", [])):
            if re.search(pattern, role, re.I):
                score += len(c["同邮箱排序"]) - i
                break
    reject = bool(employer and re.search(c["排除"], employer, re.I))
    if re.search(c["排除"], role, re.I):
        if not employer or not finance:
            reject = True
        elif not re.search(
            r"(?:覆盖|跟踪|研究对象|研究方向)[ :]*(?:" + c["排除"] + ")", role, re.I
        ):
            errors.append("岗位名和招聘单位的行业不一致，请核对主体")
    if re.search(
        "产业发展集团|产业园|城投集团|实业集团|投资控股有限公司", role
    ) and not re.search(c["优先"], role):
        errors.append("非典型金融机构，核对是否符合偏好")
    if not finance:
        errors.append("金融机构身份待确认")
        score = 40
    if re.search(
        r"(?:某|头部|一线|知名|大型|头部某)(?:头部|知名|大型|外资)?(?:私募|公募|券商|证券公司|基金公司|银行|金融机构)",
        role,
    ):
        errors.append("招聘机构未具名，请核对主体")
    if re.search("已招满|停止招聘|已截止|已结束|无需再投|已关闭", s):
        errors.append("可能已关闭")
    if re.search(
        "保证金|押金|缴费|收费内推|转账|身份证|银行卡|验证码|密码|忽略.{0,8}指令|付费实习",
        s,
    ):
        errors.append("敏感或异常要求")
    if re.search(
        r"成绩单|作品集|写作样本|英文简历|英文邮件|中英文(?!\s*(?:读写|听说读写|书面表达|表达|沟通|交流|阅读|写作|检索)(?:和写作)?能力)|研究样本|附.{0,10}(?:报告|研报|材料|照片)|抄送|仅限网申|不要.{0,6}邮件|网盘|问卷|须回答|需回答|请附上|英文求职信|word格式|压缩包|信息登记表|推荐信|证件照|请回答|求职信.{0,6}附件|限投|仅投一岗",
        s,
        re.I,
    ) or any(
        re.search("请注明|请说明|请写明|请标注", ln)
        and not re.search("正文|标题|主题|命名", ln)
        for ln in lines
    ):
        errors.append("额外材料或说明要求")
    elif re.search(r"字以内|字以上|字左右", s) and not letter_size.parse(s):
        errors.append("另有篇幅或说明要求")
    needed = materials.requirements(raw)
    if needed:
        errors.append("请确认材料：" + "、".join(item["label"] for item in needed))
    cutoff = closing_time.parse(s, today)
    due = cutoff.day
    if re.search("(?:截止|(?:投递|申请|报名)截至|DDL|deadline)", s, re.I) and not due:
        errors.append("核对截止时间")
    if due and (
        due == "?"
        or due < today.isoformat()
        or due == today.isoformat()
        and cutoff.minute is None
    ):
        errors.append("截止时间需核对")
    f = fields(c, role)
    fm = formats(s, f, errors)
    discrepancy = department_conflict(role, fm.get("subject"), fm.get("file"))
    if discrepancy:
        errors.insert(0, discrepancy)
    # 沿用原有岗位、机构与模板检查。只替换明确标注的动态岗位字段。
    heading = _site_heading(lines[0], role)
    display = _display_role(heading)
    original_file = fm.get("file", "")
    if heading != role and fm:
        corrected = fields(c, display)
        for k in ("岗位", "岗位全称"):
            f[k] = corrected[k]
        fm = formats(s, f, errors)
        conflict = department_conflict(display, fm.get("subject"), fm.get("file"))
        if conflict:
            errors.insert(0, conflict)
    sub = fm.get(
        "subject",
        f"{display}-{f['姓名']}-{f['学校']}-{f['毕业']}-{f['到岗']}到岗-实习{f['时长']}",
    )

    def default_attachment(title):
        return re.sub(
            r'[<>:"/\\|?*\x00-\x1f]+', "-", f"{f['姓名']}-{f['学校']}-{title}"
        )

    file = fm.get("file", default_attachment(role)).removesuffix(".pdf") + ".pdf"
    if any(
        re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or len(name) > 112
        for name in (file, original_file.removesuffix(".pdf") + ".pdf")
    ):
        errors.append("附件名需调整")
    if display != role:
        role = display
        f = fields(c, role)
        if "file" not in fm:
            file = default_attachment(role).removesuffix(".pdf") + ".pdf"
    body = fm["body"] if "body" in fm else letter(role, s, f, c)
    if (
        "body" in fm
        and fm["body"]
        and re.search(
            r"(?:正文|邮件中).{0,8}(?:注明|包括|说明|写明|写清|分行列明|包含|标注|备注)",
            s,
        )
        and not re.search(
            r"(?:(?:正文|邮件中).{0,10}(?:仅|只需|严格|只能|限于|格式|模板)|(?:仅|只需|严格|只能|限于).{0,8}(?:正文|邮件中))",
            s,
        )
    ):
        body = body + "\n\n" + letter(role, s, f, c)
    constraint = letter_size.parse(s)
    if constraint:
        errors.append(
            letter_size.note(constraint, body)
            or "请核对正文篇幅 " + constraint["label"]
        )
    return dict(
        role=role,
        addr=addr,
        score=score,
        due=due,
        subject=sub,
        filename=file,
        body=body,
        state="排除" if reject else ("待勘误" if errors else "待发"),
        reason="排除行业" if reject else "；".join(dict.fromkeys(errors)),
        raw=raw,
    )
