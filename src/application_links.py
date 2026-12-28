"""按企业单岗编号精确归并，不覆盖已有草稿。后续发现禁发条件时暂停自动发送。"""

import re

import mail_purpose
import market_jobs
import opportunity
import triage

# 混合列表、其他机构同名岗位、多个岗位编号冲突都不能只凭相似标题合并。
_COMPANY_CODES = re.compile(r"(?<![A-Z])J\d{4,8}(?!\d)", re.I)


def target(role, raw, source=""):
    if not any(
        host in raw or host in source
        for host in ("zhiye.com", "jobs.feishu.cn", "wecruit.hotjob.cn")
    ):
        return None
    found = {}
    for url in triage.links(raw, limit=None) + [source]:
        identifier = market_jobs.canonical(url)
        if identifier:
            found[identifier] = market_jobs.company_for(url)
    if len(found) != 1:
        return None
    identifier, firm = next(iter(found.items()))
    declared = {
        item.strip()
        for item in re.findall(
            r"(?m)^[ \t]*(?:公司名称|机构名称|招聘单位|用人单位|所属公司|雇主)[ \t]*[:：][ \t]*([^\n;；]{1,90})",
            raw,
        )
    }
    if (
        not firm
        or (declared and declared != {firm})
        or (firm not in role and not declared)
    ):
        return None
    if any(other in role for other in market_jobs.LISTS.values() if other != firm):
        return None
    codes = set(_COMPANY_CODES.findall(role.upper()))
    if len(codes) > 1:
        return None
    return identifier, next(iter(codes), "")


def same(left, right):
    return bool(
        left
        and right
        and left[0] == right[0]
        and (not left[1] or not right[1] or left[1] == right[1])
    )


def existing(d, identity, *, except_id=None, submitted=False):
    if not identity:
        return None
    # 先用企业唯一编号筛选，最后重新解析原始链接。兼容旧台账和 JD 勘误与撤销。
    query = "%" + identity[0].rsplit(":", 1)[-1] + "%"
    for row in d.q(
        """select id,role,raw,src,state from jobs
           where state not in ('排除','重复','历史群消息') and (raw like ? or src like ?)
           order by case when state in ('已投','待核实','发送中','已手投') then 0 else 1 end,id""",
        (query, query),
    ):
        if (
            row["id"] == except_id
            or submitted
            and row["state"] not in ("已投", "待核实", "发送中", "已手投")
        ):
            continue
        if same(identity, target(row["role"], row["raw"], row["src"])):
            return row
    return None


def remember(d, posting, source, origin, digest, when):
    if posting["state"] in ("排除", "重复", "历史群消息"):
        return None
    identity = target(posting["role"], posting["raw"], source)
    match = existing(d, identity)
    if not match:
        return None
    # 转载不能自动把邮件联系人并入原申请，也不能重置草稿和已投标志。
    # 仅保留阅读需要的文字。私有订阅/群转发的内部来源地址不作为跳转入口。
    external = source if market_jobs.allowed_url(source) else ""
    channel = origin.name if origin.kind == "列表" and external else "其他渠道补充"
    cur = d.q(
        """insert or ignore into application_refs(job_id,digest,identity,channel,url,raw,at)
           values(?,?,?,?,?,?,?)""",
        (match["id"], digest, identity[0], channel, external, posting["raw"], when),
    )
    if cur.rowcount:
        d.log(f"按企业岗位编号合并到 #{match['id']}，保留原稿")
        if match["state"] == "待发" and mail_purpose.exclusive(posting["raw"]):
            d.q(
                "update jobs set state='待勘误',reason=? where id=? and state='待发'",
                ("同岗补充限制邮件投递，请先核对企业原站", match["id"]),
            )
    d.q(
        "insert or ignore into application_credits(job_id,digest,channel,batch,at) values(?,?,?,?,?)",
        (match["id"], digest, origin.channel, origin.batch, when),
    )
    return match["id"]


def hold(d, row, addr, *, manual):
    note = mail_purpose.block(row["raw"], addr, manual)
    if note:
        return note
    identity = target(row["role"], row["raw"], row["src"])
    if identity:
        previous = existing(d, identity, except_id=row["id"], submitted=True)
        if previous:
            return (
                f"同一企业申请编号已有提交或待核实记录 #{previous['id']}，请勿重复申请"
            )
        if not manual and any(
            mail_purpose.exclusive(other["raw"]) for other in attached(d, row)
        ):
            return "同岗补充限制邮件投递，请先核对企业原站"
    return ""


def credits(d, since):
    """同一岗位同一渠道在区间内只计一次，并与首次收录完全分开。"""
    seen = set()
    for info in d.q(
        """select a.job_id,a.channel,a.at,a.batch,s.identity,j.role,j.raw,j.src
           from application_credits a join jobs j on j.id=a.job_id
           join application_refs s on s.job_id=a.job_id and s.digest=a.digest
           where a.at>=? order by a.at desc,a.job_id""",
        (since,),
    ):
        key = info["channel"], info["job_id"]
        if key in seen:
            continue
        parent = target(info["role"], info["raw"], info["src"])
        if parent and parent[0] == info["identity"]:
            seen.add(key)
            yield info


def attached(d, row):
    refs = list(
        d.q(
            "select identity,channel,url,raw,at from application_refs where job_id=? order by at desc limit 24",
            (row["id"],),
        )
    )
    if not refs:
        return []
    identity = target(row["role"], row["raw"], row["src"])
    return [r for r in refs if identity and r["identity"] == identity[0]]


def lookup(d, digest):
    for row in d.q(
        """select j.id,j.role,j.raw,j.src,a.identity from application_refs a
           join jobs j on j.id=a.job_id where a.digest=?""",
        (digest,),
    ):
        identity = target(row["role"], row["raw"], row["src"])
        if identity and identity[0] == row["identity"]:
            return row["id"]
    return None


def excerpt(text):
    """可供并列阅读的原句，不能把截短的二手资料当成完整资格要求。"""
    lines = text.splitlines()
    title = lines[0] if lines else ""

    def section(pattern, limit):
        match = re.search(
            r"(?m)^\s*(?:" + pattern + r")[】\] :：]+([^\n]{1,1500})", text
        )
        if not match:
            return ""
        value = match[1].strip()
        return value[:limit] + ("…" if len(value) > limit else "")

    return dict(
        locations=[
            s for s in opportunity.cities(title, text) if s not in ("未注明", "未指定")
        ],
        duties=section(
            "岗位职责摘要|岗位职责|工作职责|工作内容|实习职责|职位描述", 220
        ),
        conditions=section(
            "原文条件|任职要求|任职资格|岗位要求|实习要求|招聘条件|任职条件|职位要求|申请条件",
            140,
        ),
        posted=section("发布日期|公开记录|发布时间|更新日期", 24),
    )
