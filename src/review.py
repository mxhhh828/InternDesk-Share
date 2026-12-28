"""可离线查看的助理交接页。所有 JD 文本转义，不加载外部资源。"""

from collections import Counter
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

import letter_size
import listing_cards
import materials
import opportunity
import public_urls
import studio_library
import triage
from letters import carbon_copy
from sources import now

LANES = (
    "全部",
    "优先岗位",
    "可直接投",
    "核对格式",
    "核对邮箱",
    "确认时效",
    "核对机构",
    "需要网申",
    "补全原文",
    "公开线索",
    "备选",
    "三天内截止",
    "已过期",
    "历史群消息",
    "待核实",
    "已投",
    "已手投",
)
DISPLAY = {"可直接投": "待发", "需要网申": "需网申", "待勘误": "待核对"}
STYLES = Path(__file__).with_name("studio") / "report.css"


def esc(s):
    return escape(str(s), quote=True)


def letterpress():
    """自包含的矢量纸叠，仅用固定几何参数。离线预览不读取用户目录的媒体文件。"""
    import math

    cuts = []
    for i in range(73):
        t = i / 72
        x = round(90 + 34 * math.sin(t * math.pi * 1.16), 2)
        y = round(84 - 45 * t, 2)
        angle = round(-18 + 31 * t, 2)
        cuts.append(
            f'<g transform="translate({x} {y}) rotate({angle} 110 64)"><rect width="220" height="128" rx="4" fill="url(#sheet)" stroke="#657993" stroke-width=".55"/><path d="M4 5 110 82 216 5 M2 126 83 63 M218 126 137 63" fill="none" stroke="#8ba0b9" stroke-width=".66"/><path d="M3 4 110 80 217 4" fill="none" stroke="white" stroke-width="1.9"/></g>'
        )
    return (
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 440 260" role="presentation">
        <defs>
          <radialGradient id="air"><stop stop-color="#415374" stop-opacity=".27"/><stop offset="1" stop-color="#526782" stop-opacity="0"/></radialGradient>
          <linearGradient id="sheet" gradientTransform="rotate(40 .5 .5)"><stop stop-color="#fff"/><stop offset=".4" stop-color="#f4f7fb"/><stop offset=".73" stop-color="#d4deeb"/><stop offset="1" stop-color="#fafbfd"/></linearGradient>
        </defs><ellipse cx="211" cy="219" rx="204" ry="28" fill="url(#air)"/><g transform="matrix(1 -.06 .16 .8 -18 22)">"""
        + "".join(cuts)
        + "</g></svg>"
    )


def facets(groups, markers, styles):
    """离线组合筛选。所有选择器只用生成的序号，不将招聘文字拼进 CSS。"""
    menus = []
    for column, key in enumerate(("track", "side", "market", "org")):
        counts = Counter(row[key] or "未注明" for row in groups)
        if len(counts) < 2:
            continue
        caption = esc(opportunity.DIMENSIONS[key])
        options = [f'<option value="" selected>全部{caption}</option>']
        for n, (value, size) in enumerate(counts.most_common()):
            code = f"x{column}_{n}"
            options.append(
                f'<option id="{code}" value="{code}">{esc(value)} · {size}</option>'
            )
            styles.append(
                f".slices:has(#{code}:checked) ~ details:not(.{code})"
                + "{display:none}"
            )
            for i, row in enumerate(groups):
                if (row[key] or "未注明") == value:
                    markers[i] += " " + code
        menus.append(f'<select aria-label="{caption}">{"".join(options)}</select>')
    if not menus:
        return ""
    return (
        '<div class="slices">'
        + "".join(menus)
        + "<small>各分类显示总量，右上角为筛选结果。</small></div>"
    )


def report(d, path):
    rows = list(
        d.q(
            """select * from jobs order by case state when '待核实' then 0 when '待发' then 1 when '待勘误' then 2 when '已投' then 3 else 4 end,score desc,id desc"""
        )
    )
    counts = dict(d.q("select state,count(*) from jobs group by state"))
    completed = {
        r[0] for r in d.q("select job_id from jd_supplements where detailed=1")
    }
    tips = {
        row["id"]
        for row in rows
        if listing_cards.is_summary(row["src"]) and row["id"] not in completed
    }
    moment = now()
    today = moment.date()
    head = "".join(
        f"<div><b>{counts.get(k, 0)}</b>{DISPLAY.get(k, k)}</div>"
        for k in ("待勘误", "待发", "已投", "待核实")
    )

    def lane(row):
        return "公开线索" if row["id"] in tips else triage.lane(row, today)

    def matches(row, kind):
        if kind in (
            "公开线索",
            "需要网申",
            "补全原文",
            "核对机构",
            "核对邮箱",
            "核对格式",
            "确认时效",
        ):
            return kind == lane(row)
        return triage.matches(row, kind, today)

    choices, styles = [], []
    for i, kind in enumerate(LANES):
        count = sum(matches(row, kind) for row in rows)
        if count:
            choices.append(
                f'<input type="radio" aria-label="{DISPLAY.get(kind, kind)}" name="lane" id="f{i}" {"checked" if not i else ""}><label for="f{i}">{DISPLAY.get(kind, kind)} <span>{count}</span></label>'
            )
            styles.append(f"#f{i}:checked ~ details:not(.f{i})" + "{display:none}")
    styles.append(STYLES.read_text(encoding="utf-8"))
    markers = [
        " ".join("f" + str(n) for n, name in enumerate(LANES) if matches(row, name))
        for row in rows
    ]
    groups = [studio_library.info(d, j["id"])["values"] for j in rows]
    menus = facets(groups, markers, styles)
    style = "\n".join(styles)
    stamp = esc(moment.strftime("%Y-%m-%d　%H:%M"))
    scope = (
        f"共 {len(rows)} 条记录 · {len(tips)} 条仅有公开线索"
        if tips
        else f"共 {len(rows)} 条申请记录"
    )
    page = [
        f"""<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
<title>金融实习 · 投递核对</title><style>{style}</style></head>
<body id="top"><main><nav><a href="#top" class="brand">{(STYLES.parent / "mark.svg").read_text(encoding="utf8")} 投递台</a><small>本地快照　{stamp}　北京时间</small></nav>
<header><div class="hero"><small>申请核对　/　{scope}</small><h1>岗位与邮件预览</h1><p>点开一条核对邮件，前往招聘原文查看要求。<br>本页仅供查看，发送以投递台的队列为准。</p></div>
<div class="stamp" aria-hidden="true">{letterpress()}</div>
<section>{head}</section></header>
<p class="aside">包含个人联系方式和申请文案，请仅交给受托的助理。按 Ctrl + F 可以查找机构名称或岗位编号。</p>"""
    ]
    alerts = list(
        d.q("select * from alerts where state<>'已处理' order by created desc")
    )
    if alerts:
        page.append("<h2>待处理回信</h2>")
        for a in alerts:
            page.append(
                "<p>"
                + esc(a["created"][:16])
                + "　"
                + esc(a["kind"])
                + "　"
                + esc(a["role"])
                + "　"
                + esc(a["state"])
                + "</p>"
            )
    page.append('<div class="records"><h2>岗位和草稿</h2>' + menus + "".join(choices))
    for i, j in enumerate(rows):
        item = lane(j)
        tip = j["id"] in tips
        link = esc(j["src"])
        if public_urls.public_link(j["src"]):
            label = "查看完整岗位" if tip else "查看招聘原文"
            link = f'<a class="jump" rel="noopener noreferrer" target="_blank" href="{link}">{label} ↗</a>'
        elif j["src"].startswith("https://"):
            link = "私有链接已隐藏"
        extra = " ".join(
            f'<a class="jump" rel="noopener noreferrer" target="_blank" href="{esc(url)}">文内链接 · {esc(urlsplit(url).hostname)} ↗</a>'
            for url in triage.links(j["raw"])
            if url != j["src"] and public_urls.public_link(url)
        )
        targets = esc(j["addr"] or "未确定，暂不发送")
        if carbon_copy(j["raw"]) and "," in j["addr"]:
            targets = targets.replace(",", "　抄送　")
        values = groups[i]
        tags = (
            [values[k] for k in ("track", "org", "side", "market")]
            + values["industry"]
            + values["city"]
        )
        chips = "".join(
            f"<span>{esc(v)}</span>"
            for v in dict.fromkeys(tags)
            if v and v not in ("待判断", "未注明", "未指定", "暂无")
        )
        title = esc(j["role"])
        cue = (
            triage.explain(j, today)
            if not tip
            else "当前只收录公开标题和入口。请到原站查看完整说明，回到这份岗位补入原文。"
        )
        if j["state"] == "待发":
            cue = "已进入排队。发送前仍会核验邮箱、历史投递、资料和截止时间。"
        priority = "优先" if j["score"] >= 100 else "一般"
        theme = (
            "green"
            if item == "可直接投"
            else "plain"
            if tip or item in ("排除", "忽略", "备选")
            else "purple"
            if item == "需要网申"
            else "amber"
        )
        saved = materials.metadata(d, j["id"])
        needs = materials.requirements(j["raw"])
        names = [
            j["filename"]
            + ("（本岗专用）" if any(x["kind"] == "resume" for x in saved) else "")
        ] + [x["filename"] for x in saved if x["kind"] != "resume"]
        requirement = "、".join(n["label"] for n in needs)
        limit = letter_size.parse(j["raw"])
        alert = "".join(
            '<p class="note">' + esc(v) + "</p>"
            for v in dict.fromkeys(
                [
                    j["reason"],
                    "指定材料　" + requirement if requirement else "",
                    "篇幅要求　" + limit["label"] if limit else "",
                ]
            )
            if v
        )
        profile = f'<div class="meta"><span>#{j["id"]}</span><span>截止 {esc(j["due"] or "未注明")}</span><span>记录于 {esc(j["created"][:10])}</span></div>'
        if tip:
            mail = (
                '<p class="none">尚未取得全文。请勿根据标题猜测收件人或材料要求。</p>'
            )
        else:
            caption = "网申文案参考" if item == "需要网申" else "申请邮件"
            mail = f"""<article><h3>{caption}</h3><dl><dt>收件人</dt><dd>{targets}</dd>
<dt>标题</dt><dd>{esc(j["subject"])}</dd><dt>附件</dt><dd>{"<br>".join(esc(n) for n in names)}</dd></dl>
<pre>{esc(j["body"] or "按要求正文留空")}</pre></article>"""
        page.append(f"""<details class="{markers[i]}" {"open" if i == 0 else ""}>
<summary><div class="name"><em class="{theme}">{esc(DISPLAY.get(item, item))}</em><strong>{title}</strong></div>
<div class="headinfo"><small>{"优先" if priority == "优先" else ""}</small><i>＋</i></div></summary>
<div class="tags">{chips}</div>
<div class="notearea">{profile}<div class="links">{link} {extra}</div></div>
<p class="tip">{esc(cue)}</p>{alert}{mail}</details>""")
    page.append(
        '<div class="shown">当前显示 <b></b> 条</div></div>'
        '<a class="back" href="#top" aria-label="返回筛选">↑</a><footer>已投表示邮件服务器已接收。退信和面试安排以原邮箱为准。</footer></main></body></html>'
    )
    Path(path).write_text("\n".join(page), encoding="utf8")
