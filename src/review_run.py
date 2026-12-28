"""按日保留核对进度与来源视图。搜索只留匹配编号，不在导航状态保存原文。"""

import json
import re
from datetime import date

KEY = "studio.round"
REST = "studio.revisit"
ACTIONS = {"跳过", "暂留", "明天看", "待发", "已手投", "忽略", "备选"}
MAX_SIZE = 5000


def _source_view(value, b, ids):
    """旧轮次无需此字段。恢复视图失败不会影响原有进度或操作记录。"""
    if not isinstance(value, dict) or value.get("q"):
        return {}
    import studio_library

    try:
        view = studio_library.parse_query(value)
    except (ValueError, TypeError):
        return {}
    if view["scope"] not in ("all", "research", "pending", "today", "favorite"):
        return {}
    if not re.fullmatch(r"rec|-?(?:new|due|org|type|role|stage)", view["sort"]):
        return {}
    # 不接受完整网址、地址、隐形控制字符或不属于已知分类的内容。
    choices = {
        **studio_library.op.OPTIONS,
        "level": ("优先岗", "其他"),
        "window": ("今天", "近 7 天", "近 30 天", "更早"),
        "via": ("网申", "邮箱", "公开线索", "待确认"),
        "stage": studio_library.STAGES,
    }
    for field, items in view["filters"].items():
        for item in items:
            if field in choices:
                if item not in choices[field]:
                    return {}
            elif field == "channel":
                if not re.fullmatch(
                    r"local/(?:paste|files|mail|groups|links|weixin)|(?:web|legacy|微信通知|群窗口)/[0-9a-f]{64}",
                    item,
                ):
                    return {}
            elif field == "city":
                if not re.fullmatch(r"[A-Za-z0-9 \u4e00-\u9fff·/（）()-]{1,22}", item):
                    return {}
            elif field != "company" or not re.fullmatch(
                r"[\w\u4e00-\u9fff .·&＆'（）()、-]{1,80}", item
            ):
                return {}
    if view["mode"] == "calendar":
        month, day = value.get("month"), value.get("date")
        if not isinstance(day, str) or not isinstance(month, str):
            return {}
        try:
            if date.fromisoformat(month + "-01").isoformat()[:7] != month:
                return {}
            if day != "open" and (
                date.fromisoformat(day).isoformat() != day or day[:7] != month
            ):
                return {}
        except ValueError:
            return {}
        view.update(month=month, date=day)
    if "matches" in value:
        raw = value["matches"]
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_SIZE:
            return {}
        if any(type(i) is not int or not 0 < i <= 2**53 - 1 for i in raw):
            return {}
        hits = dict.fromkeys(i for i in raw if i in b.jobs)
        if not all(i in hits for i in ids):
            return {}
        view["matches"] = list(hits)
    saved = value.get("saved")
    if type(saved) is int and 0 < saved <= 2**53 - 1:
        view["saved"] = saved
    return view


def normalize(value, b):
    """保留当日的一批固定编号，过滤无效或已删除的记录。"""
    if not isinstance(value, dict) or value.get("day") != b.day:
        return {}
    raw, log = value.get("ids"), value.get("passed", {})
    if not isinstance(raw, list) or not isinstance(log, dict):
        return {}
    ids = list(
        dict.fromkeys(i for i in raw[:MAX_SIZE] if type(i) is int and i in b.jobs)
    )
    if not ids:
        return {}
    actions = {}
    for i in ids:
        mark = log.get(str(i))
        if isinstance(mark, str) and mark in ACTIONS:
            actions[str(i)] = mark
    name = value.get("name", "")
    source = value.get("library")
    if not isinstance(name, str) or (isinstance(source, dict) and source.get("q")):
        name = ""
    result = {
        "day": b.day,
        "ids": ids,
        "passed": actions,
        "name": " ".join(name.split())[:36] or "待核对",
        "at": value.get("at")
        if type(value.get("at")) is int and value.get("at") in ids
        else ids[0],
    }
    if view := _source_view(source, b, ids):
        result["library"] = view
    return result


def remaining(run, work):
    available = set(work["tasks"])
    return [
        i for i in run.get("ids", ()) if i in available and str(i) not in run["passed"]
    ]


def get(d, b, work):
    try:
        run = normalize(json.loads(d.value(KEY) or "{}"), b)
    except (ValueError, RecursionError):
        return {}
    ids = remaining(run, work)
    if not ids:
        return {}
    if run["at"] not in ids:
        run["at"] = ids[0]
    return run


def revisits(d, b):
    try:
        saved = json.loads(d.value(REST) or "{}")
        if not isinstance(saved, dict) or saved.get("day") != b.day:
            return []
        ids = saved.get("ids", [])
        return (
            [
                i
                for i in ids
                if type(i) is int and i in b.jobs and b.jobs[i]["state"] == "待勘误"
            ][:MAX_SIZE]
            if isinstance(ids, list)
            else []
        )
    except (ValueError, RecursionError):
        return []


def put(d, b, work, run, *, undo=None):
    # 跨夜关闭旧页面时，过期检查点不应抹掉当天新一轮的进度。
    if isinstance(run, dict) and run.get("day") and run["day"] != b.day:
        return False
    saved = normalize(run, b)
    if saved:
        daily = set(revisits(d, b))
        for k, action in saved["passed"].items():
            if action in ("跳过", "暂留"):
                daily.add(int(k))
            else:
                daily.discard(int(k))
        if (
            type(undo) is int
            and undo in saved["ids"]
            and str(undo) not in saved["passed"]
        ):
            daily.discard(undo)
        d.value(
            REST,
            json.dumps(
                {"day": b.day, "ids": sorted(daily)[-MAX_SIZE:]}, separators=(",", ":")
            ),
        )
    if not saved or not remaining(saved, work):
        d.value(KEY, "")
        return False
    d.value(KEY, json.dumps(saved, ensure_ascii=False, separators=(",", ":")))
    return True
