"""分离职位名和明确标注的地点。原始 JD 与岗位编号保留在台账。"""

import re

CITY = r"(?:北京|上海|深圳|广州|苏州|南京|东莞|杭州|成都|武汉|长沙|天津|厦门|香港|青岛|西安|重庆|宁波|福州|合肥|佛山|雄安|北上深|北上广深|北上广|北上|广深|不限城市|远程|线上|线下|现场|全国)"
WORKSITE = (
    r"(?:(?:base|地点|坐标|工作地点)[: ]*)?"
    + CITY
    + r"(?:[ 、/,|或]+"
    + CITY
    + r")*(?:[ ,/、|]*(?:支持|可|接受|可接受)?(?:远程|线上|异地))?"
)


_TITLE = re.compile(r"实习|岗|研究|行研|投研|分析师|助理|交易员|经理|投行|intern(?:ship)?\b", re.I)
_SITE = re.compile(WORKSITE, re.I)


def split_site(label):
    """只处理独立地点字段，避免把上海证券、北京银行等机构名截断。"""
    raw = label.strip()
    if not re.search(r"[·•｜|]", raw):
        return raw, ""
    pieces = [t.strip() for t in re.split(r"[·•｜|]+", raw) if t.strip()]
    if len(pieces) < 2:
        return raw, ""
    def place(part):
        return bool(_SITE.fullmatch(part.removeprefix("(").removesuffix(")").strip()))

    if not any(place(x) for x in pieces):
        return raw, ""
    functions = [t for t in pieces if not place(t)]
    if not functions or not any(_TITLE.search(t) for t in functions):
        return raw, ""
    locations = list(dict.fromkeys(t for t in pieces if place(t)))
    site = "、".join(re.sub(r"^(?:base|地点|坐标|工作地点)[: ]*", "", t.strip("()"), flags=re.I) for t in locations)
    return " · ".join(functions), site
