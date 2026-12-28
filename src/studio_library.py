"""统一岗位库。分类、收藏视图与投递状态独立，切换和校正都不改队列。"""

import json
import re

import opportunity as op
import outcomes
import work_flow

VIEWS = ("cards", "list", "board", "calendar")
FILTERS = (
    *op.DIMENSIONS,
    "company",
    "stage",
    "via",
    "channel",
    "level",
    "window",
    "arrivalType",
    "arrivalWindow",
)
STAGES = ("待核对", "需网申", "待发", "已申请", "有进展", "备选", "需核实", "已结束")
HIDES = ("排除", "忽略", "历史群消息", "重复", "已过期")
ACTIVE = ("待勘误", "待发", "备选")


def progress(j, case):
    if case:
        if case.stage == "明确未通过" or not case.stage and case.label == "收到拒信":
            return "已结束"
        if case.label == "疑似退信":
            return "需核实"
        if case.stage or case.label in ("进度提示", "有招聘回信") or case.tasks:
            return "有进展"
        return "已申请"
    if j["state"] in HIDES or j["lane"] == "已过期":
        return "已结束"
    if j["state"] in ("待核实", "发送中"):
        return "需核实"
    if j["state"] == "待发":
        return "待发"
    if j["state"] == "备选":
        return "备选"
    if j["lane"] == "需要网申":
        return "需网申"
    return "待核对"


def via(j, row):
    if j.get("teaser") and not row["addr"]:
        return "公开线索"
    if j["lane"] == "需要网申":
        return "网申"
    if row["addr"]:
        return "邮箱"
    return "待确认"


def guessed(row):
    text = row["raw"]
    return op.classify(
        row["role"], text if len(text) <= 9000 else text[:7000] + "\n" + text[-2000:]
    )


def edit_values(data):
    if not isinstance(data, dict) or not set(data) <= set(op.DIMENSIONS):
        raise ValueError("无法识别分类选项")
    result = {}
    for key, v in data.items():
        if key in ("industry", "city"):
            if (
                not isinstance(v, list)
                or not 1 <= len(v) <= 12
                or not all(isinstance(s, str) for s in v)
            ):
                raise ValueError("请核实地点或行业")
            if key == "city":
                if any(
                    not re.fullmatch(r"[A-Za-z0-9 \u4e00-\u9fff·/（）()-]{1,22}", n)
                    or not n.strip()
                    for n in v
                ):
                    raise ValueError("每个城市请使用简短名称")
            elif not set(v) <= set(op.OPTIONS[key]):
                raise ValueError("请从给出的行业中选择")
            if len(v) > 1 and set(v) & {"未指定", "未注明"}:
                raise ValueError("选择了具体地点或行业后请取消空项")
            result[key] = list(dict.fromkeys(n.strip() for n in v))
        elif v not in op.OPTIONS[key]:
            raise ValueError("请从给出的类别中选择")
        else:
            result[key] = v
    return result


def read_json(s, fn):
    try:
        return fn(json.loads(s))
    except (TypeError, KeyError, AttributeError, ValueError):
        return {}


def parse_query(s):
    if not isinstance(s, dict):
        raise ValueError("请检查筛选条件")
    out = {}
    for k in ("mode", "group", "sort", "q", "scope"):
        v = s.get(k, "")
        if not isinstance(v, str) or len(v) > 128 or re.search(r"[\x00-\x1f]", v):
            raise ValueError("请缩短搜索词后再保存")
        out[k] = v
    if out["mode"] not in VIEWS or out["group"] not in (
        *op.DIMENSIONS,
        "company",
        "channel",
    ):
        raise ValueError("视图模式已更新，请重选")
    values = s.get("filters", {})
    if not isinstance(values, dict) or not set(values) <= set(FILTERS):
        raise ValueError("筛选项目不支持")
    out["filters"] = {}
    for k, v in values.items():
        if (
            not isinstance(v, list)
            or len(v) > 60
            or any(
                not isinstance(x, str) or len(x) > 210 or re.search(r"[\x00-\x1f]", x)
                for x in v
            )
        ):
            raise ValueError("筛选项过多或格式不正确")
        if v:
            out["filters"][k] = list(dict.fromkeys(v))
    return out


def views(d):
    return [
        dict(
            id=row["id"],
            name=row["name"],
            pinned=bool(row["pinned"]),
            version=row["updated"],
            query=q,
        )
        for row in d.q("select * from saved_views order by pinned desc,id")
        if (q := read_json(row["query"], parse_query))
    ]


def view_action(d, action, p, t):
    stamp = work_flow.stamp(t)
    with d.lock():
        uid = p.get("id")
        row = (
            d.q("select * from saved_views where id=?", (uid,)).fetchone()
            if uid
            else None
        )
        if uid and (not row or row["updated"] != p.get("version")):
            raise ValueError("视图刚有变化，请刷新")
        if action == "view-save":
            name = p.get("name", "").strip()
            if not name or len(name) > 22 or re.search(r"[\x00-\x1f]", name):
                raise ValueError("请给视图起一个 22 字以内的名字")
            search = parse_query(p.get("query"))
            encoded = json.dumps(search, ensure_ascii=False)
            if d.q(
                "select 1 from saved_views where name=? and id!=?", (name, uid or -1)
            ).fetchone():
                raise ValueError("已有同名视图，请换个名字")
            if row:
                d.q(
                    "update saved_views set name=?,query=?,updated=? where id=?",
                    (name, encoded, stamp, uid),
                )
            else:
                if d.q("select count(*) from saved_views").fetchone()[0] >= 24:
                    raise ValueError("最多保存 24 组，请先整理常用视图")
                pinned = (
                    d.q("select count(*) from saved_views where pinned=1").fetchone()[0]
                    < 3
                    and p.get("pinned") is True
                )
                uid = d.q(
                    "insert into saved_views(name,query,pinned,updated) values(?,?,?,?)",
                    (name, encoded, int(pinned), stamp),
                ).lastrowid
        elif action == "view-drop" and row:
            d.q("delete from saved_views where id=?", (uid,))
        elif action == "view-pin" and row:
            if (
                not row["pinned"]
                and d.q("select count(*) from saved_views where pinned=1").fetchone()[0]
                >= 3
            ):
                raise ValueError("工作台最多固定三组，可以先取消一组")
            d.q(
                "update saved_views set pinned=?,updated=? where id=?",
                (int(not row["pinned"]), stamp, uid),
            )
        else:
            raise ValueError("请重新选择要修改的视图")
    return dict(saved=views(d), id=uid)


def info(d, uid):
    row = work_flow.lookup(d, uid)
    pred = guessed(row)
    changes = d.q("select * from class_edits where job_id=?", (uid,)).fetchone()
    patch = read_json(changes["payload"], edit_values) if changes else {}
    return dict(
        id=uid,
        values={**pred, **patch},
        base=pred,
        manual=list(patch),
        revision=changes["updated"] if changes else "",
        version=work_flow.version(row),
    )


def save_classes(d, p, t):
    changes = edit_values(p["values"])
    uid = p["id"]
    with d.lock():
        prior = info(d, uid)
        if prior["revision"] != p.get("revision") or prior["version"] != p.get(
            "version"
        ):
            raise ValueError("岗位有更新，重新打开后再试")
        changes = {k: v for k, v in changes.items() if v != prior["base"][k]}
        if not changes:
            d.q("delete from class_edits where job_id=?", (uid,))
        else:
            d.q(
                "insert or replace into class_edits values(?,?,?)",
                (uid, json.dumps(changes, ensure_ascii=False), work_flow.stamp(t)),
            )
    return info(d, uid)


def library(d, b):
    queue = {row["id"]: i for i, (row, _) in enumerate(d.ranked(), 1)}
    cases = {r.id: r for r in outcomes.collect(d, b)}
    changes = {
        r[0]: read_json(r[1], edit_values)
        for r in d.q("select job_id,payload from class_edits")
    }
    tasks = {}
    for item in b.schedule.values():
        uid = item["job_id"]
        if uid and item["state"] == "进行中":
            tasks.setdefault(uid, []).append(
                dict(id=item["id"], due=item["due"][:16], label=item["step"][:28])
            )
    rows = []
    for row in d.q("select id,role,raw,addr from jobs order by id"):
        uid = row["id"]
        j = b.jobs.get(uid)
        if not j:
            continue
        guess = guessed(row)
        feature = {k: guess[k] for k in (*op.DIMENSIONS, "company")}
        feature.update(changes.get(uid, {}))
        case = cases.get(uid)
        rows.append(
            dict(
                id=uid,
                **feature,
                corrected=bool(changes.get(uid)),
                stage=(
                    "需网申"
                    if j.get("teaser")
                    and not row["addr"]
                    and j["state"] == "待勘误"
                    and j["lane"] != "已过期"
                    else progress(j, case)
                ),
                queue=queue.get(uid, 0),
                status=case.stage or case.label
                if case
                else j["lane"]
                if j["state"] == "待勘误"
                else j["state"],
                latest=case.mails[0]["uid"] if case and case.mails else "",
                applied=case.day if case else "",
                replied=len(case.mails) if case else 0,
                via=via(j, row),
                tasks=tasks.get(uid, []),
            )
        )
    return dict(
        dimensions=op.DIMENSIONS,
        choices=op.OPTIONS,
        tracks=op.TRACKS,
        stages=STAGES,
        rows=rows,
        saved=views(d),
        mode=d.value("studio.mode") or "cards",
        group=d.value("studio.group") or "track",
    )


def run(s, action, p, t):
    if action == "library":
        return library(s.d, s.view)
    if action == "class-info":
        return {
            **info(s.d, p["id"]),
            "choices": op.OPTIONS,
            "dimensions": op.DIMENSIONS,
        }
    if action == "class-edit":
        return save_classes(s.d, p, t)
    if action == "view-pref":
        if p.get("mode") not in VIEWS or p.get("group") not in (
            *op.DIMENSIONS,
            "company",
            "channel",
        ):
            raise ValueError("未知展示方式")
        s.d.value("studio.mode", p["mode"])
        s.d.value("studio.group", p["group"])
        return True
    if action == "view-list":
        return views(s.d)
    if action.startswith("view-"):
        return view_action(s.d, action, p, t)
    raise ValueError("未知岗位操作")
