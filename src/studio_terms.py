"""An arrival target is independent from recruitment dates and the promise in the letter."""

from __future__ import annotations

import json
import re
import secrets
from calendar import monthrange
from datetime import date, datetime
from functools import lru_cache

import public_posts
from letters import key

FIELD = "到岗窗口"
MODES = {
    "winter": ("寒假", 1, 2),
    "summer": ("暑假", 6, 8),
    "spring": ("春季", 3, 5),
    "autumn": ("秋季", 9, 11),
}
SCOPE = {"待勘误", "备选", "待发"}
NAMES = {
    "match": "时间合适",
    "check": "时间待确认",
    "miss": "时间不符",
    "all": "不限时间",
}


def _iso(value):
    try:
        stamp = date.fromisoformat(value)
        if value != stamp.isoformat() or not 2000 <= stamp.year <= 2099:
            raise ValueError
        return stamp
    except (TypeError, ValueError):
        raise ValueError("请填写完整有效的到岗日期") from None


def preset(mode, year):
    if (
        not isinstance(mode, str)
        or mode not in MODES
        or type(year) is not int
        or not 2000 <= year <= 2099
    ):
        raise ValueError("请选择到岗的年份和时段")
    name, a, b = MODES[mode]
    start, end = date(year, a, 1), date(year, b, monthrange(year, b)[1])
    return {
        "mode": mode,
        "name": str(year) + " 年" + name,
        "start": start.isoformat(),
        "end": end.isoformat(),
    }


def choice(p):
    if not isinstance(p, dict) or "mode" not in p:
        raise ValueError("请重新选择到岗时间")
    mode = p.get("mode")
    if mode == "all":
        return {"mode": mode, "name": "不限时间", "start": "", "end": ""}
    a, b = _iso(p.get("start")), _iso(p.get("end"))
    if b < a:
        raise ValueError("最晚到岗不能早于最早到岗")
    if mode == "custom":
        return {
            "mode": mode,
            "name": "自选日期",
            "start": a.isoformat(),
            "end": b.isoformat(),
        }
    selected = preset(mode, a.year)
    if selected["start"] != a.isoformat() or selected["end"] != b.isoformat():
        raise ValueError("请用自选日期设置这个时间段")
    return selected


def target(c):
    if FIELD not in c:
        return {**choice({"mode": "all"}), "saved": False, "version": ""}
    raw = c[FIELD]
    picked = choice(raw)
    version = raw.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9a-f]{24}", version):
        raise ValueError("请检查到岗窗口版本")
    return {**picked, "saved": True, "version": version}


def defaults(today):
    choices = []
    for mode in ("winter", "summer", "spring", "autumn"):
        year = today.year
        entry = preset(mode, year)
        if entry["end"] < today.isoformat():
            entry = preset(mode, year + 1)
        choices.append(entry)
    return choices


_RELATIVE = re.compile(
    r"今年|明年|后年|去年|[本今下这上](?:周|月|个月|星期)|[今明后]天|[今明]日"
)
_UPDATE = "请先更新个人资料中的到岗时间。"
_DATE_ONLY = re.compile(
    r"[0-9零〇一二三四五六七八九十年月日号中上下旬初底末至到岗入职本明来今后前春夏秋冬寒暑假期\-—./～~或、 ]{1,32}"
)


def _letter_label(value):
    # Warnings can reach activity logs. Only echo short, date-only phrases.
    if _DATE_ONLY.fullmatch(value) and sum(ch.isdigit() for ch in value) <= 8:
        return "信中到岗时间「" + value + "」"
    return "信中到岗时间"


@lru_cache(maxsize=256)
def _promise(value, start, end, when):
    """Compare the existing letter with the selected goal, without rewriting either.

    Unqualified dates belong to the chosen year(s), NOT the next occurrence from
    today. Otherwise on 1 February a January promise would silently roll a year.
    Dates are canonical ISO strings so intersections need no per-row date parsing.
    """
    if not start or not value:
        return "", ()
    import intern_period

    raw = re.sub(r"\s+", "", value).replace("月份", "月")
    raw = re.sub(r"^(?:预计|大约|大概|约|计划|希望|可于|可在|于|在)+", "", raw)
    a, b = _iso(start), _iso(end)
    if _RELATIVE.search(raw):
        if when is None:
            return "", ()
        origins = [when]
    else:
        origins = [date(year, 1, 1) for year in range(a.year, b.year + 1)]
        # A range like "12月下旬至1月中旬" can extend into the selected year.
        if re.search(r"(?:至|到|[-—~～])", raw):
            origins.append(date(a.year - 1, 1, 1))
    windows = set()
    invalid = uncertain = False
    for origin in origins:
        info = intern_period.analyse("入职时间：" + raw, today=origin, published=origin)
        invalid |= info["label"] in {"日期待核", "起止时间待核"}
        uncertain |= info["label"].endswith("待核")
        if info["label"].endswith("待核"):
            continue
        for span in info["ranges"]:
            lo, hi = span["start"], span["end"]
            if (
                origin.year < a.year
                and len(origins) > 1
                and not (lo and hi and lo[:4] < hi[:4])
            ):
                continue
            windows.add((lo, hi))
    if not windows:
        # A genuinely flexible promise ("随时", "可协商") supplies no hard bound.
        if invalid:
            return "求职信里的到岗日期无效。" + _UPDATE, ()
        if uncertain:
            return "信中到岗时间无法换算成具体日期。" + _UPDATE, ()
        return "", ()

    feasible = set()
    today = when.isoformat() if when else ""
    for lo, hi in windows:
        left, right = max(lo, start, today), min(hi or end, end)
        if left <= right:
            feasible.add((left, right))
    if feasible:
        return "", tuple(sorted(feasible))
    if today and all(hi and hi < today for _, hi in windows):
        return _letter_label(value) + "已过，投递已暂停。" + _UPDATE, ()
    return _letter_label(value) + "与目标时段不同。" + _UPDATE, ()


@lru_cache(maxsize=128)
def _letter_day(value, start, end):
    return _promise(value, start, end, None)[0]


def conflict(c, picked):
    return _letter_day(c.get("到岗", ""), picked["start"], picked["end"])


def _warning(c, picked, when, info=None):
    problem, spans = _promise(c.get("到岗", ""), picked["start"], picked["end"], when)
    if problem or not spans or info is None or info["status"] != "match":
        return problem
    # A goal can overlap both sides independently while the actual promise and
    # the vacancy never intersect (e.g. Jan 11–31 vs Feb 1 within one winter).
    if info["ranges"] and not any(
        (not slot["end"] or left <= slot["end"]) and right >= slot["start"]
        for left, right in spans
        for slot in info["ranges"]
    ):
        return _letter_label(c["到岗"]) + "与这个岗位要求的时间不符。" + _UPDATE
    return ""


_MESSAGE_DAY = re.compile(r"(?:^|[·｜|])\s*消息日期[:： ]+\s*(20\d{2}-\d{2}-\d{2})\s*$")
_STAMP = re.compile(
    r"(?m)^[ \t]*((?:原帖|原文|文章)?(?:发布于|发布时间|发布日期|推送时间)|消息日期|消息时间)"
    r"[ \t:：]*(20\d{2})[./年-](\d{1,2})[./月-](\d{1,2})日?"
    r"(?:[ \t]+(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?)?[ \t\r]*$"
)


def _imported(arrived):
    try:
        return date.fromisoformat((arrived or "")[:10])
    except (TypeError, ValueError):
        return None


def _published(raw, arrived):
    # An article can be forwarded to a group on a later day. Prefer the
    # original post over an explicit message date, and both over local import.
    explicit = public_posts.posted(raw)
    if explicit:
        return explicit
    message = None
    for hit in _STAMP.finditer(raw[:600]):
        try:
            day = date(int(hit[2]), int(hit[3]), int(hit[4]))
        except ValueError:
            continue
        if hit[1].startswith("消息"):
            message = day
        else:
            return day
    return message or _imported(arrived)


def _message_day(row):
    # sqlite.Row does not support .get(). Some queue queries omit the source.
    try:
        src = str(row["src"] or "")
    except (KeyError, IndexError):
        return ""
    match = _MESSAGE_DAY.search(src[-96:])
    return match[1] if match else ""


def _text(row):
    role, raw = str(row["role"] or "")[:160], str(row["raw"] or "")
    # Retain seasonal titles and the date metadata of an imported chat without
    # exposing the contact, filename or link as evidence in the public result.
    text = (role + "\n" if role and role not in raw[:300] else "") + raw
    if day := _message_day(row):
        text = "消息日期：" + day + "\n" + text
    # Bound the evaluation cache as well as the parser for long forwarded articles.
    return text if len(text) <= 16000 else text[:11999] + "\n" + text[-4000:]


@lru_cache(maxsize=4096)
def _evaluate(text, arrived, when, start, end):
    import intern_period

    # Do not pass the local paste time as the publication date. An older
    # forwarded message may have said "next week" several weeks ago.
    pub = _published(text, None)
    return intern_period._screen(
        text,
        _iso(start) if start else None,
        _iso(end) if end else None,
        when,
        pub if pub and pub <= when else None,
        _imported(arrived),
    )


def _scope(picked, row, c):
    return key(
        json.dumps(
            [
                picked["version"],
                picked["start"],
                picked["end"],
                row["id"],
                row["role"],
                row["raw"],
                row["created"],
                _message_day(row),
                c.get("到岗", ""),
            ],
            ensure_ascii=False,
        )
    )


def _assess(row, c, when, picked, override=""):
    if isinstance(when, datetime):
        when = when.date()
    info = _evaluate(_text(row), row["created"], when, picked["start"], picked["end"])
    decided = bool(picked["start"] and override and _scope(picked, row, c) == override)
    notice = _warning(c, picked, when, info)
    return info, decided, notice, "match" if decided else info["status"]


def _one(row, c, when, picked, override="", detail=False):
    info, decided, notice, state = _assess(row, c, when, picked, override)
    result = {
        "status": state,
        "label": "已确认可到岗" if decided else info["label"],
        "kind": info["kind"],
        "confirmed": decided,
        "conflict": bool(notice),
    }
    if detail:
        result.update(
            rawStatus=info["status"],
            evidence=info["evidence"],
            reason=info["reason"],
            ranges=[v.copy() for v in info["ranges"]],
            revision=_scope(picked, row, c),
            warning=notice,
            target=picked,
        )
    return result


def describe(d, c, row, when):
    picked = target(c)
    return _one(row, c, when, picked, d.value(f"term-confirm/{row['id']}"), True)


_TIMING_NOTE = re.compile(
    r"(?:此前提示[:：]\s*)?(?:"
    r"到岗时间(?:不符|待确认)，请(?:核对入职要求|先在岗位原文旁核对)|"
    r"到岗窗口已(?:过|结束)，请(?:先)?更新到岗目标|"
    r"本岗位到岗时间已单独确认|求职信里的到岗(?:日期|月份)无效|"
    r"(?:信中到岗时间(?:「[^」]{1,40}」|为“[^”]{1,42}”，)?|求职信里的到岗时间)"
    r"(?:已过，投递已暂停|无法换算成具体日期|与目标时段不同|与这个岗位要求的时间不符)|"
    r"到岗目标合适，但求职信里的到岗时间与这个岗位不符)"
)


def live_note(note, status):
    """Render the latest arrival decision alongside unrelated intake warnings.

    Only replace complete, known messages generated by this module. Free text
    such as “邮件需注明到岗时间” is an independent formatting requirement.
    The historical row stays unchanged, including after a target is cleared.
    """
    state = status.get("status", "all")
    warning = status.get("warning") if state != "all" else ""
    ended = state != "all" and status.get("reason", "").startswith(
        "选择的到岗日期已经过去"
    )
    blocked = ended or bool(warning) or state in {"miss", "check"}
    text = str(note or "").strip()
    parts = re.split(r"([。；;\n]|\s+·\s+)", text)
    retained = []
    follow_up = False
    changed = False
    for i in range(0, len(parts), 2):
        clause = parts[i].strip()
        if _TIMING_NOTE.fullmatch(clause):
            changed = True
            follow_up = "信中到岗时间" in clause or "求职信里" in clause
            continue
        if follow_up and clause in {"请先更新个人资料", _UPDATE.rstrip("。")}:
            follow_up = False
            continue
        follow_up = False
        if blocked and clause == "符合当前自动化规则":
            changed = True
            continue
        retained.extend(parts[i : i + 2])
    original = "".join(retained).strip("；; ·\n") if changed else text
    if state == "all":
        return original
    timing = ""
    if ended:
        timing = "到岗窗口已结束，请先更新到岗目标"
    elif state in {"miss", "check"}:
        timing = "到岗" + NAMES[state] + "，请先在岗位原文旁核对"
    elif status.get("confirmed"):
        timing = "本岗位到岗时间已单独确认"
    prefix = "。".join(
        v.rstrip("。") for v in (timing, warning if not ended else "") if v
    )
    if not prefix:
        return original
    if original:
        return prefix + "。" + original
    return prefix + ("。" if warning and not ended else "")


def summary(d, c, b, rows):
    picked = target(c)
    today = b.time.date()
    amounts = dict.fromkeys(NAMES, 0)
    held = 0
    split = {}
    if picked["start"]:
        split = dict(d.q("select k,v from kv where k glob 'term-confirm/*'"))
    lookup = {j["id"]: j for j in rows}
    problem = _warning(c, picked, today)
    ended = bool(picked["end"] and picked["end"] < b.day)
    for row in d.q("select id,role,raw,created,src from jobs"):
        j = lookup.get(row["id"])
        if j is None:
            continue
        term = _one(row, c, today, picked, split.get(f"term-confirm/{row['id']}"))
        j["arrival"] = term
        if j["state"] not in SCOPE or j["lane"] == "已过期":
            continue
        amounts[term["status"]] += 1
        if j["state"] == "待发" and (
            ended or term["conflict"] or term["status"] in {"miss", "check"}
        ):
            held += 1
    return {
        **picked,
        "presets": defaults(today),
        "counts": amounts,
        "queuedHeld": held,
        "active": bool(picked["start"]),
        "letter": c.get("到岗", ""),
        "warning": problem,
        "ended": ended,
        "total": sum(amounts.values()),
    }


def save(d, c, t, p):
    import studio_settings

    if p.get("version") != target(c)["version"]:
        raise ValueError("到岗目标已在另一处更新，请刷新后再选择")
    pick = choice(p)
    if pick["end"] and pick["end"] < t.date().isoformat():
        raise ValueError("这段到岗日期已过，请选仍能到岗的时间")
    old = target(c)
    if all(old[k] == v for k, v in pick.items()) and old["saved"]:
        return
    if c["自动投递"] and p.get("confirmed") is not True:
        raise ValueError("自动投递运行中，请先确认切换目标")
    value = {**pick, "version": secrets.token_hex(12)}
    studio_settings.store(d, c, {**c, FIELD: value})
    d.log(
        "更新到岗目标 · "
        + value["name"]
        + ((" · " + pick["start"] + " 至 " + pick["end"]) if pick["start"] else "")
    )


def decide(d, c, t, p):
    import desk
    import work_flow

    uid = p.get("id")
    if (
        type(uid) is not int
        or uid < 1
        or type(p.get("allow")) is not bool
        or p.get("confirmed") is not True
    ):
        raise ValueError("请先核对这份岗位的到岗要求")
    with d.lock():
        if desk.config(d.root) != c:
            raise ValueError("目标或设置有变化，请重新打开岗位")
        d.q("begin immediate")
        try:
            row = work_flow.lookup(d, uid)
            info = describe(d, c, row, t.date())
            if (
                not info["target"]["start"]
                or p.get("revision") != info["revision"]
                or row["state"] not in SCOPE
                or info["rawStatus"] not in ("check", "miss")
                or info["confirmed"] == p["allow"]
            ):
                raise ValueError("岗位或目标有变化，请重新打开核对")
            if p["allow"] and info["target"]["end"] < t.date().isoformat():
                raise ValueError("目标时间已过，请更新到岗目标")
            if p["allow"]:
                d.value(f"term-confirm/{uid}", info["revision"])
            else:
                d.q("delete from kv where k=?", (f"term-confirm/{uid}",))
            d.log(("确认符合到岗目标" if p["allow"] else "撤销到岗确认") + f" · #{uid}")
            d.q("commit")
        except BaseException:
            d.q("rollback")
            raise


def hold(d, c, row, moment):
    if not c.get(FIELD, {}).get("start"):
        return ""
    picked = target(c)
    if picked["end"] < moment.date().isoformat():
        return "到岗窗口已结束，请先更新到岗目标"
    _, _, notice, state = _assess(
        row, c, moment.date(), picked, d.value(f"term-confirm/{row['id']}")
    )
    if notice:
        return notice
    if state != "match":
        return "到岗" + NAMES[state] + "，请先在岗位原文旁核对"
    return ""


def auto_reason(c, role, raw, when, *, src=""):
    """A new job with a doubtful start date cannot displace a suitable queued job."""
    if not c.get(FIELD, {}).get("start"):
        return ""
    picked = target(c)
    temp = {
        "id": -1,
        "role": role,
        "raw": raw,
        "src": src,
        "created": when.date().isoformat(),
    }
    if picked["end"] < temp["created"]:
        return "到岗窗口已过，请更新到岗目标"
    _, _, notice, state = _assess(temp, c, when.date(), picked)
    if state != "match":
        return "到岗" + NAMES[state] + "，请核对入职要求"
    return notice
