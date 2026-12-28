"""公开招聘文章正文。校招和社招合发时只复用明确写给校招的格式。"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

SINA = re.compile(
    r"https://finance\.sina\.com\.cn/(?:[a-zA-Z0-9_-]+/){1,5}(20\d{2}-\d\d-\d\d)/doc-[a-z0-9]+\.shtml"
)
CAMPUS = re.compile(
    r"(?m)^[\s【〖]*(应届生招聘|应届生实习招聘|校招实习生招聘)[】〗\s]*$"
)
CAMPUS_FORMAT = re.compile(
    r'(?m)^[ \t]*(?:校招|应届生)[:：][ \t]*(?:请)?(?:简历|附件)(?:请)?(?:采用|使用|按照|按)[“「" ]*([^\n”，,"」]{4,60})[”」" ]*(?:格式)?命名[^\n]*$'
)
TEAM = re.compile(r"(?:【|〖|\[)国联民生策略(?:】|〗|\])\s*招聘帖")
CUT = re.compile(
    r"(?m)^(?:投资者适当性说明|免责声明|风险提示声明|海量资讯|广告声明)[：:\s]*$"
)


def campus_section(text):
    """只对题头、分隔和申请方式均能对应的招聘文章自动摘取。其他情况保留全文。"""
    if len(text) > 120000 or not TEAM.search(text[:210]):
        return text
    titles = list(CAMPUS.finditer(text))
    if len(titles) != 1:
        return text
    head = text[: titles[0].start()]
    tail = CUT.split(text[titles[0].end() :], maxsplit=1)[0]
    if not re.search("策略分析师|社招|有工作经验", head):
        return text
    if not all(
        token in tail
        for token in (
            "行业研究",
            "实习任务",
            "策略研究",
            "实习地点",
            "应聘方式",
            "校招",
            "社招",
        )
    ):
        return text
    # 如果招聘页改变了分隔方式或出现第二个地址，不截取或猜测收件人。
    if len(re.findall(r"[\w.+'-]+@[\w.-]+\.[a-zA-Z]{2,}", tail)) != 1:
        return text
    names = list(CAMPUS_FORMAT.finditer(tail))
    if len(names) != 1:
        return text
    stamp = re.search(
        r"(?:发布于?|发布时间)[:： ]*(20\d{2}[.年-]\d{1,2}[.月-]\d{1,2}日?)", head
    )
    cleaned = re.sub(r"(?m)^[ \t]*社招[:：][^\n]*\n?", "", tail).strip()
    return "\n".join(
        filter(
            None,
            [
                "国联民生证券研究所 · 策略研究实习生（校招）",
                "原帖：" + TEAM.search(text)[0],
                "发布于：" + stamp[1] if stamp else "",
                "原文节选：应届生招聘。已略去有工作经验岗位，校招部分请按原文核实。",
                cleaned,
            ],
        )
    )


def recognize_naming(s):
    hits = list(CAMPUS_FORMAT.finditer(s))
    if len(hits) != 1 or not re.search(r"实习|应届生招聘", s):
        return None
    m = hits[0]
    fmt = m[1].strip()
    if not all(w in fmt for w in ("姓名", "学校", "毕业")):
        return None
    example = m[0].split("例如", 1)
    if len(example) > 1 and re.search(r"[_\-+]20\d\d(?:[。\s;,]|$)", example[1]):
        fmt = fmt.replace("毕业时间", "毕业年份")
    return fmt


def sina(doc, url):
    match = SINA.fullmatch(url.split("?", 1)[0].split("#", 1)[0])
    if not match:
        return ""
    root = doc.select_one("#artibody")
    title = doc.select_one("h1.main-title")
    if not root or not title:
        raise ValueError("未读取到公开文章，请粘贴招聘原文")
    for unwanted in root.select(
        "script,style,iframe,noscript,.article-to-weixin,.sina-comment-wrap"
    ):
        unwanted.decompose()
    heading = title.get_text("", strip=True)
    if not re.search(r"招聘|招募|实习|招人|招贤|诚聘|岗位|内推", heading):
        raise ValueError("未确认是招聘文章，请补充具体职位")
    stamp = date.fromisoformat(match[1])
    visible = doc.select_one(".date")
    if visible:
        when = re.search(
            r"(20\d\d)年(\d{1,2})月(\d{1,2})日", visible.get_text(strip=True)
        )
        if when and date(*map(int, when.groups())) != stamp:
            raise ValueError("文章日期存在差异，请核对原文")
    lines = []
    for p in root.select("p"):
        line = unicodedata.normalize("NFKC", p.get_text("", strip=True)).strip()
        if not line or line.startswith(("炒股就看金麒麟", "新浪声明", "责任编辑:")):
            continue
        if CUT.fullmatch(line):
            break
        lines.append(line)
    body = "\n".join(lines)
    if len(body) < 50:
        raise ValueError("招聘正文不完整，请补充原文或海报截图")
    return campus_section(heading + "\n发布于：" + stamp.isoformat() + "\n" + body)


def posted(raw):
    hit = re.search(r"(?m)^发布于[:：]\s*(20\d{2}-\d{2}-\d{2})$", raw[:400])
    if hit:
        try:
            return date.fromisoformat(hit[1])
        except ValueError:
            pass
    return None


def age_note(raw, today, days):
    stamp = posted(raw)
    if stamp and (today - stamp).days > days:
        return f"文章发布于 {stamp.isoformat()}，已超过 {days} 天，请确认仍在招"
    if stamp and stamp > today:
        return "文章标注为未来日期，请核实发布时间"
    return ""
