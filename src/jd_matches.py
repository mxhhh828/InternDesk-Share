"""为导入预览找可补全的旧岗位。只提供候选，必须逐条确认，绝不决定自动发送。"""

import re
import unicodedata
from datetime import timedelta

import jd_changes
import listing_cards
import opportunity
import work_flow as wf


def plain(value):
    return re.sub(
        r"[^a-z0-9\u4e00-\u9fff]", "", unicodedata.normalize("NFKC", value).casefold()
    )


def normalize_role(raw, firm):
    # 留下部门、行业和方向，去掉年级、地点、是否远程等通用词。
    first = re.split(r"[(（]", raw, 1)[0]
    first = plain(first).replace(firm, "")
    first = re.sub(
        r"20\d\d(?:届|年)?|日常|长期|寒假|暑期|短期|秋招|春招|招聘|招募|实习(?:生|岗位|岗)?|急招|可转正|招聘信息|助理|全职|兼职|远程|线上|可留用|internship|offcycle|intern",
        "",
        first,
    )
    return re.sub("行业研究", "行研", re.sub("投资研究", "投研", first))


def index(d, t):
    start = (t.date() - timedelta(days=62)).isoformat()
    completed = {
        r[0] for r in d.q("select job_id from jd_supplements where detailed=1")
    }
    result = []
    for row in d.q(
        """select j.id,j.role,j.created,substr(j.raw,1,540) raw,j.src,j.due,s.name 
        from jobs j left join job_sources s on j.id=s.job_id
        where j.state in ('待勘误','备选') and j.created>=? and coalesce(j.addr,'')=''
        order by j.id desc limit 3600""",
        (start,),
    ):
        if row["id"] in completed or (
            row["due"] and row["due"] != "?" and row["due"] < t.date().isoformat()
        ):
            continue
        if not listing_cards.is_summary(row["src"]) and len(row["raw"]) > 450:
            continue
        name = opportunity.company_name(row["role"], row["raw"])
        firm = plain(name)
        if len(firm) < 3 or re.search(
            r"某|头部|知名|大型|top\d|国内|一线|公司待确认|机构待确认", firm
        ):
            continue
        focus = normalize_role(row["role"], firm)
        if not focus or focus in {
            "研究所",
            "研究部",
            "研究",
            "机构",
            "分析师",
            "分析",
            "销售",
            "实习",
        }:
            continue
        result.append((row, firm, focus))
    return result


def suggest(pool, role, raw, today=None):
    import seasons

    if len(raw) > 12000 or len(raw.strip()) < 22:
        return []
    declared = plain(opportunity.company_name(role, raw))
    title = plain(role)
    matches = []
    for row, firm, focus in pool:
        if firm not in title and firm != declared:
            continue
        other = normalize_role(role, firm)
        if not other:
            continue
        if other == focus:
            score = 4
        elif len(focus) >= 4 and focus in other:
            score = 3
        elif len(other) >= 4 and other in focus:
            score = 2
        else:
            continue
        if today and seasons.distinct(row, raw, today):
            continue
        before = opportunity.classify(row["role"], row["raw"])
        after = opportunity.classify(role, raw[:1500])

        def present(x):
            return set(x) - {"未指定", "未注明", "全国 / 不限", "远程"}

        mismatch = False
        for field in ("industry", "city"):
            a, b = present(before[field]), present(after[field])
            if a and b and not a & b:
                mismatch = True
        if mismatch:
            continue
        matches.append(
            dict(
                id=row["id"],
                role=row["role"],
                origin=row["name"] or "已收录",
                date=row["created"][:10],
                match=score,
                why="机构与岗位一致" if score == 4 else "同机构，方向相近",
            )
        )
    return sorted(matches, key=lambda x: x["match"], reverse=True)[:3]


def details(d, c, t, raw, uid):
    row = wf.lookup(d, uid)
    draft = wf.saved(d, uid)
    request = dict(
        id=uid, version=wf.version(row), at=draft["updated"] if draft else "", text=raw
    )
    delta = jd_changes.preview(d, c, t, request)
    return dict(
        previous=row["raw"],
        title=row["role"],
        incoming=raw,
        delta=delta,
        request=request,
    )


def apply(d, c, t, selection, raw, source):
    req = dict(selection["request"])
    if req["text"] != raw:
        raise ValueError("原文已变化，请再次核对。")
    row, draft = jd_changes.editable(d, req)
    if row["addr"]:
        raise ValueError("岗位已补全邮箱，请刷新后重新识别。")
    jd_changes.apply(d, row, draft, c, t, req, source=source, bound=True)
    wf.event(d, row["id"], "导入并补全原文", t)
    return row["id"]
