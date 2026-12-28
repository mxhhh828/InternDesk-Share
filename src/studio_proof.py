"""在本机把招聘启事中的投递要求与实际邮件逐项并排展示。"""

import json
import re

import desk
import letter_size
import letters
import work_flow

CUES = {
    "subject": r"邮件(?:主题|标题|题目|名称|名|格式)|标题|主题|信件名|投递格式|邮件及附件|邮件与简历|邮件和简历|邮件(?:与|及|和)附件|subject\s*[:：]",
    "filename": r"简历(?:文件)?(?:与|和|命名|名)|邮件(?:及|与|和)(?:附件|简历)|附件名|文件名|命名.{0,6}(简历|附件)|附件(?:与|及|和)邮件|简历及邮件|filename|file name",
    "body": r"正文|在邮件中|邮件中(?:请|需|须)?(?:注明|标明|说明|写明|包含|备注|写清)|邮件内容|邮件内|邮件里|求职信|cover letter",
    "extra": r"成绩单|作品集|写作样本|英文简历|英语简历|中英文(?:简历|申请)|推荐信|提交.{0,8}(?:研报|报告|照片)|请?附(?:上|件中)?.{0,8}(?:报告|成绩|照片|研报|证件|材料|作品)|证件照|字以内|字左右|须回答|需回答|请回答|仅投|限投|抄送|仅可通过|不接受邮件|请勿投递|[Cc][Cc]\s*:",
}
FIELDS = (
    "姓名",
    "学校",
    "专业",
    "年级",
    "毕业",
    "到岗",
    "时长",
    "每周",
    "城市",
    "组别",
    "岗位",
    "信息来源",
    "电话",
    "邮箱",
)


def examples(raw):
    """只取提示词附近的原文，不把未找到的规则当作已通过。"""
    compiled = {k: re.compile(pattern, re.I) for k, pattern in CUES.items()}
    out = {k: [] for k in compiled}
    lines = [v.strip() for v in raw.splitlines() if v.strip()]
    for i, line in enumerate(lines):
        for k, pat in compiled.items():
            if len(out[k]) >= 4:
                continue
            m = pat.search(line)
            if not m:
                continue
            start = (
                0
                if m.start() < 120
                else max(line.rfind("。", 0, m.start()) + 1, m.start() - 58)
            )
            text = ("…" if start else "") + line[start : start + 224]
            if start + 224 < len(line):
                text += "…"
            if i + 1 < len(lines) and (
                line.endswith((":", "：", "如下")) or len(line) - m.end() < 4
            ):
                text += "\n" + lines[i + 1][:160]
                if k == "body" and re.search("模板|格式|分行列明", line):
                    for pair in lines[i + 2 : i + 17]:
                        if not re.fullmatch(
                            r"[\u4e00-\u9fff]{2,15}\s*[:：]\s*(?:[Xx×_]{1,20}|待填|填写)?[;； ]*",
                            pair,
                        ):
                            break
                        text += "\n" + pair
            if text not in out[k]:
                out[k].append(text)
    return out


def placeholders(source, details, issues, template):
    """用另一次渲染还原缺失字段的顺序。未识别或多套格式不参与替换。"""
    if not issues or any(not item.startswith("缺少") for item in issues):
        return {}
    keys = {item[2:] for item in issues}
    if any(k not in details or details[k] for k in keys):
        return {}
    marks = {k: "\x1c" + k + "\x1e" for k in keys}
    if "\x1c" in source or "\x1e" in source:
        return {}
    check = []
    sample = letters.formats(source, {**details, **marks}, check)
    if check:
        return {}
    output = {}
    for k, text in sample.items():
        seq = re.findall(r"\x1c([^\x1e]+)\x1e", text)
        if not seq or not set(seq) <= keys:
            continue
        if len(seq) != template.get(k, "").count("待填"):
            continue
        if re.sub(r"\x1c([^\x1e]+)\x1e", "待填", text) == template[k]:
            output[k] = seq
    return output


def applicant_questions(d, c, board):
    """Turn unfilled template fields into one optional, privacy-safe chat question."""
    items = []
    needs = {"城市": "意向城市", "每周": "每周出勤"}
    rows = d.q(
        """select * from jobs where state='待勘误' and
          (instr(subject,'待填') or instr(filename,'待填') or instr(body,'待填'))
          order by score desc, id desc"""
    )
    for row in rows:
        ident = board.jobs.get(row["id"])
        if not ident or ident["teaser"] or ident["lane"] == "已过期":
            continue
        mail = row
        saved = work_flow.saved(d, row["id"])
        if saved:
            if saved["base"] != work_flow.version(row):
                continue
            try:
                mail = work_flow.values(json.loads(saved["content"]))
            except (ValueError, TypeError):
                continue
        if not any("待填" in mail[k] for k in ("subject", "filename", "body")):
            continue
        profile = desk.source_config(c, row["src"])
        source = letters.message_layout(letters.norm(row["raw"]).strip())
        details = letters.fields(profile, row["role"])
        warnings = []
        template = letters.formats(source, details, warnings)
        slots = placeholders(source, details, warnings, template)
        pending = set()
        for part, names in slots.items():
            key = "filename" if part == "file" else part
            text = mail[key]
            # A partial manual edit can change the meaning of an individual blank.
            if text.count("待填") == len(names) and text.startswith(template[part]):
                pending.update(names)
        confirmed = [needs[k] for k in needs if k in pending]
        if confirmed:
            items.append(dict(id=row["id"], title=row["role"], needs=confirmed))
    # Titles, personal data and notes never enter the text that can be copied.
    n = len(items)
    questions = [
        ask
        for name, ask in [
            ("意向城市", "你目前可以在哪些城市实习？"),
            ("每周出勤", "每周能到岗几天？"),
        ]
        if any(name in item["needs"] for item in items)
    ]
    text = ""
    if n:
        text = f"有 {n} 份申请还需要你确认一下。" + "".join(questions)
        if len(questions) > 1:
            text += "如果各地的出勤安排不同，分开告诉我就好。"
    return dict(items=items, question=text)


def inspect(d, c, t, p):
    row = work_flow.lookup(d, p["id"], p["version"])
    profile = desk.source_config(c, row["src"])
    source = letters.message_layout(letters.norm(row["raw"]).strip())
    found = letters.analyze(row["raw"], profile, t.date())
    details = letters.fields(profile, found["role"])
    issues = []
    template = letters.formats(source, details, issues)
    fills = placeholders(source, details, issues, template)
    conflict = letters.department_conflict(
        found["role"], template.get("subject"), template.get("file")
    )
    if conflict:
        issues.insert(0, conflict)
    cues = examples(row["raw"])
    rule = letter_size.parse(row["raw"])
    if rule and rule["quote"] not in cues["body"]:
        cues["body"].append(rule["quote"])
    addresses = list(dict.fromkeys(a.lower() for a in re.findall(letters.MAIL, source)))
    result = {}
    for field, k in (("subject", "subject"), ("filename", "file"), ("body", "body")):
        specific = k in template
        kind = "default"
        expected = found[field]
        if specific:
            kind = "strict"
            if field == "body" and not expected:
                kind = "empty"
            if (
                field == "body"
                and template[k]
                and expected.startswith(template[k] + "\n\n")
            ):
                kind = "prefix"
                expected = template[k]
        elif cues[field]:
            kind = "check"
        bad = "待填" in expected or (field == "filename" and not valid_file(expected))
        result[field] = dict(
            mode=kind,
            value=expected if specific or field != "body" else "",
            safe=bool(specific and not issues and not bad),
            quotes=cues[field],
            slots=fills.get(k, []),
            conflict=bool(conflict and k in ("subject", "file")),
        )
    return dict(
        fields=result,
        extra=cues["extra"],
        sizeRule=rule,
        warnings=list(dict.fromkeys(issues)),
        departmentWarning=conflict or "",
        addresses=addresses[:25],
        cc=letters.carbon_copy(source),
        known=found["addr"],
        tokens=[(k, details[k]) for k in FIELDS if details[k]],
        role=found["role"],
        id=p["id"],
    )


def valid_file(name):
    return (
        4 < len(name) <= 112
        and name.lower().endswith(".pdf")
        and not re.search(r'[<>:"/\\|?*\x00-\x1f]', name)
    )
