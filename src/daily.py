"""可选的助理日报。仅汇总数字和本机编号，不附带简历、原文、邮箱或原信。"""


def overview(d, when):
    # 日报与首页使用同一笔只读快照。只发送数量、编号和时间，不发岗位原文、邮件或本机备注。
    import board
    from desk import config

    b = board.snapshot(d, config(d.root), when, 1)
    day = b.day

    def numbers(ids):
        return (
            ("、".join("#" + str(x) for x in ids[:8]) + (" 等" if len(ids) > 8 else ""))
            if ids
            else "无"
        )

    nnew = len(b.segments["新增"])
    leads = sum(bool(b.jobs[x].get("teaser")) for x in b.segments["新增"])
    detail = f"（{nnew - leads} 份 JD，{leads} 条公开线索需查原站）" if leads else ""
    sent = len(b.segments["已投"])
    replies = len(b.replies["新增"])
    important = len(b.replies["面试"])
    failure = len(b.replies["退信"])
    uncertain = len(b.segments["待核实"])
    ready = len(b.segments["待发"])
    manual = len(b.segments["待勘误"])
    issues = b.issues
    near = numbers(b.segments["临近截止"])
    focus = numbers(b.segments["优先勘误"])
    pending = numbers(b.segments["待核实"])
    overdue = [x["id"] for x in b.schedule.values() if x["bucket"] == "已逾期"]
    today = [x["id"] for x in b.schedule.values() if x["bucket"] == "今天"]
    nextweek = [x["id"] for x in b.schedule.values() if x["bucket"] == "七天内"]
    checks = [
        x["id"]
        for x in b.schedule.values()
        if x["bucket"] in ("对象已变更", "结果待核实", "时间待定")
    ]
    agenda = (
        f"跟进日程（跟进编号）\n逾期 {numbers(overdue)}，今天 {numbers(today)}，未来七天 {numbers(nextweek)}。\n"
        f"待确认时间或提醒状态 {numbers(checks)}。\n\n"
        if b.schedule
        else ""
    )
    title = f"【投递助手】{day} 日报 · 已投 {sent}，待勘误 {manual}"
    body = (
        f"截至北京时间 {when.strftime('%Y-%m-%d %H:%M')}\n"
        f"今日新增 {nnew} 个岗位{detail}，服务器已接收 {sent} 份申请，发现 {replies} 条回信提醒。\n\n"
        f"先看回信\n面试或进度 {important} 条，疑似退信 {failure} 条，均为仍未标记处理的记录。\n"
        "有面试、测评或补材料要求，请及时联系申请人，回到原信确认截止时间。\n\n"
        f"再核对投递\n投递结果不明 {uncertain} 条，编号 {pending}。先核实已发送，避免重复投递。\n"
        f"三天内截止（含今天）　{near}\n"
        f"优先岗位待勘误　{focus}\n"
        f"当前待发 {ready} 个，待勘误 {manual} 个，未处理的采集异常 {issues} 项。\n\n"
        f"{agenda}"
        "除跟进日程外，编号对应投递台的岗位队列。各项可能重叠。已投表示邮件服务器已接受。"
    )
    return title, body


def due(d, c, t):
    threshold = c.get("助理日报时刻", "")
    return bool(
        c["接收通知"]
        and threshold
        and t.strftime("%H:%M") >= threshold
        and not d.value("digest-" + t.date().isoformat())
    )


def deliver(d, c, t, conn):
    import post
    from desk import config

    if not due(d, c, t) or c != config(d.root):
        return
    k = "digest-" + t.date().isoformat()
    title, body = overview(d, t)
    msg = post.compose(c, c["接收通知"], title, body)
    if not d.q("insert or ignore into kv values(?,?)", (k, "待核实")).rowcount:
        return
    try:
        if conn.send_message(msg):
            raise RuntimeError("日报地址被拒收")
    except Exception:
        d.log("助理日报结果未确认，当天不会自动重发。请核对已发送。")
        raise
    d.value(k, "已通知")
    d.log("助理日报已交 SMTP")
