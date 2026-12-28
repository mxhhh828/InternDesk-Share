"""Check the actual mail fields as well as the candidate's current availability."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from functools import lru_cache

import studio_terms

# Only a calendar date attached to an availability phrase, or an isolated date field
# in a naming template. Graduations, work samples and research dates have no role here.
_MONTH = r"(?:1[012]|0?[1-9]|十[一二]?|[一二三四五六七八九])"
_DAY = r"(?:[0-3]?\d[号日]|中下旬|中上旬|上中旬|[上中下]旬|月初|月末|初|底|末)"
_POINT = rf"(?:20\d\d年)?(?:{_MONTH}月(?:份)?{_DAY}?|[寒暑]假|暑期|春季|秋季|冬季|夏季)|20\d{{2}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
_DATE = re.compile(
    rf"(?<![\d一二三四五六七八九十])(?:{_POINT})(?:(?:至|到|[-–—~～])(?:{_POINT}|[0-3]?\d日))?"
)
_NAME_DATE = re.compile(rf"(?<![\d一二三四五六七八九十])(?:{_POINT})")
_TAIL = re.compile(
    r"^(?:(?:起|开始|左右|最早|即可|起可|可以|能够|能|可|正式|开始|前|后|前后)){0,3}(?:到岗|入职|报到|开始实习)"
)
_HEAD = re.compile(
    r"(?:到岗|入职|报到|实习开始)(?:时间|日期)?(?:为|是|在|于|预计|定于|最早|可|：|:){0,4}$"
)
_PLAIN = re.compile(
    rf"(?:20\d\d年)?{_MONTH}月(?:份)?{_DAY}?|20\d{{2}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
)
_SEP = frozenset("-_－—+＋、｜|/\\，, ,;；[]【】（）()：:")
_FIELDS = {"subject": "邮件标题", "filename": "附件名", "body": "正文"}
_TIGHT = re.compile(r"\s+")


def _hits(value, field, graduation):
    # Keep the exact character offsets so edits never touch surrounding prose.
    offsets = []
    chars = []
    for i, ch in enumerate(value):
        if ch in " \u3000\t\u00a0":
            continue
        n = unicodedata.normalize("NFKC", ch)
        offsets.extend([i] * len(n))
        chars.append(n)
    text = "".join(chars)
    for hit in (_DATE if field == "body" else _NAME_DATE).finditer(text):
        lo, hi = offsets[hit.start()], offsets[hit.end() - 1] + 1
        left = value[:lo]
        right = value[hi:]
        if field == "filename" and right.lower() == ".pdf":
            right = ""
        before = _TIGHT.sub("", left[-20:])
        after = _TIGHT.sub("", right[:22])
        labelled = _TAIL.search(after) or _HEAD.search(before)
        standalone = (
            field != "body"
            and (not left or left[-1] in _SEP)
            and (not right or right[0] in _SEP)
        )
        if not (labelled or standalone):
            continue
        if not labelled and (
            graduation
            and hit[0].startswith(graduation + "年")
            or re.search(r"(?:毕业|学校|入学|研究|项目|样稿).{0,2}$", before)
        ):
            continue
        if field == "body" and (
            re.search(
                r"曾(?:于|在)?$|(?:去年|前年|上一份|实习经历|从前|过去).{0,8}$", before
            )
            or re.search(r"^\w{0,3}(?:加入过|入职过)", after)
        ):
            continue
        yield lo, hi, value[lo:hi]


def overlap(left, right):
    return tuple(
        (max(a, x), min(b, y)) for a, b in left for x, y in right if x <= b and a <= y
    )


@lru_cache(maxsize=1024)
def _windows(phrase, a, b, when):
    return studio_terms._promise(unicodedata.normalize("NFKC", phrase), a, b, when)


def plan(c, mail, when, info=None):
    goal = studio_terms.target(c)
    active = c.get("到岗", "").strip()
    graduation = re.search(r"20\d\d", str(c.get("毕业", "")))
    year = graduation[0] if graduation else ""
    start, end = goal["start"], goal["end"]
    moment = when if start else None
    start = start or date(when.year, 1, 1).isoformat()
    end = end or date(when.year + 1, 12, 31).isoformat()
    bad, expected = _windows(active, start, end, moment)
    if bad:
        return {}  # the profile warning on the same form takes priority
    expected = expected or ((start, end),)
    if (
        goal["start"]
        and info
        and not info.get("confirmed")
        and info.get("status") == "match"
        and info["ranges"]
    ):
        slots = [(p["start"] or start, p["end"] or end) for p in info["ranges"]]
        expected = overlap(expected, slots)
        if not expected:
            return {}
    out = {}
    changes = []
    candidates = []
    joint = expected
    for field, name in _FIELDS.items():
        try:
            source = mail[field] or ""
        except (KeyError, IndexError):
            continue
        for i, j, old in _hits(source, field, year):
            problem, actual = _windows(old, start, end, moment)
            if not actual and not problem:
                continue
            if not problem and actual:
                shared = overlap(expected, actual)
                if shared:
                    joint = overlap(joint, shared)
            else:
                shared = ()
            candidates.append((field, name, i, j, old, not shared))
    for field in _FIELDS:
        edits = []
        for key, name, i, j, old, invalid in candidates:
            if key != field or (not invalid and joint):
                continue
            if _TIGHT.sub("", active) == _TIGHT.sub("", old):
                continue
            changes.append({"field": name, "old": old, "new": active})
            edits.append((i, j))
        if edits:
            updated = mail[field]
            for i, j in reversed(edits):
                updated = updated[:i] + active + updated[j:]
            out[field] = updated
    if not changes:
        return {}
    old = "、".join(dict.fromkeys(x["old"] for x in changes))
    parts = "、".join(dict.fromkeys(x["field"] for x in changes))
    return dict(
        changes=changes,
        edits=out if _PLAIN.fullmatch(active) else {},
        note=f"{parts}仍写着「{old[:56]}」，与到岗安排不符。请更新日期或重写邮件。",
    )


def hold(d, c, row, when, mail=None):
    info = (
        studio_terms.describe(d, c, row, when)
        if c.get(studio_terms.FIELD, {}).get("start")
        else None
    )
    return plan(c, mail if mail is not None else row, when, info).get("note", "")
