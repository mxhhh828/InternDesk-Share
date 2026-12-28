"""不访问网络的就绪检查，导出结果不含账号、姓名、招聘正文和授权内容。"""

from datetime import datetime, timedelta
from pathlib import Path

import mail_guard
import source_watch
from desk import in_window
from sources import CN, now


def next_window(c, t):
    if in_window(c, t):
        return "当前在窗口内"
    for n in range(366):
        day = t + timedelta(days=n)
        if day.date().isoformat() > c["有效至"]:
            break
        for label in sorted(c["发送时刻"]):
            when = day.replace(
                hour=int(label[:2]), minute=int(label[3:]), second=0, microsecond=0
            )
            if when > t and in_window(c, when):
                return when.strftime("%m 月 %d 日 %H:%M")
    return "有效期内无下一时段"


def check(d, c, t=None):
    t = t or now()
    stamp = t.date().isoformat()
    rows = []
    add = lambda topic, state, action: rows.append((topic, state, action))

    def last(k):
        value = d.value(k)
        if not value:
            return "暂无记录"
        return datetime.fromtimestamp(float(value), CN).strftime("%m-%d %H:%M")

    try:
        file = (d.root / "简历.pdf").read_bytes()
        good = (
            file.startswith(b"%PDF-")
            and b"%%EOF" in file[-2048:]
            and len(file) <= 15 * 1024 * 1024
        )
    except OSError:
        good = False
    add(
        "简历附件",
        "正常" if good else "需处理",
        "PDF 文件可读，发送时只改附件名。请在首次使用和更新后打开核对。"
        if good
        else "检查投递台同目录的简历.pdf，文件应完整且不超过 15 MB。",
    )
    date_ok = c["有效至"] >= stamp
    add(
        "个人安排",
        "正常" if date_ok else "需处理",
        f"当前到岗安排适用至 {c['有效至']}。过期后暂停申请，继续查收回信。",
    )
    if not d.secret.exists():
        add(
            "网易授权",
            "需配置",
            "在邮箱与投递中输入客户端授权码，点本机保存并测试登录。",
        )
    elif d.value("auth_test"):
        add(
            "网易授权",
            "已测试",
            "最近一次登录测试 " + last("auth_test") + "。如果已撤销或换码请重新测试。",
        )
    else:
        add("网易授权", "请检查", "已保存密文，尚无登录测试通过的记录。")
    for note in mail_guard.notices(d, t):
        add("邮箱连接", "请检查", note + "。待办保存在本机。")
    verified = bool(d.value("hist") or d.value("history_ack")) and not d.value(
        "hist_retry"
    )
    add(
        "投递去重",
        "已就绪" if verified else "需初始化",
        "本轮已发送记录同步中断，投递暂停。5 分钟后将重试，也可点击检查回信。"
        if d.value("hist_retry")
        else "已发送索引更新于 " + last("hist")
        if d.value("hist")
        else "已人工确认历史记录。"
        if verified
        else "请先检查回信，同步已发送记录。若未识别已发送目录，请导入历史再确认。",
    )
    alertcount = d.q("select count(*) from alerts where state='通知待核实'").fetchone()[
        0
    ]
    if alertcount:
        add(
            "助理通知",
            "需核实",
            f"有 {alertcount} 条待核实通知。请在回信与通知页内确认结果再重试。",
        )
    else:
        add(
            "助理通知",
            "已配置" if c["接收通知"] else "仅本机",
            "已填助理邮箱，匹配来信会发送简短提醒。"
            if c["接收通知"]
            else "填写助理邮箱后才会外发提醒。未填写时回信保存在本机列表中。",
        )
    if c.get("助理日报时刻"):
        state = d.value("digest-" + stamp)
        add(
            "助理日报",
            state or ("已设置" if c["接收通知"] else "缺邮箱"),
            "北京时间 "
            + c["助理日报时刻"]
            + " 后当日首次有效巡检汇总，待核实表示请核对发送结果。",
        )
    pending = d.q("select count(*) from jobs where state='待核实'").fetchone()[0]
    if pending:
        add(
            "异常投递",
            "需核实",
            f"有 {pending} 封结果不确定，请先查已发送，再处理待核实岗位。",
        )
    active = c["自动投递"] and not d.pause.exists() and date_ok
    total = d.q(
        "select count(*) from jobs where sent like ? and state in ('已投','发送中','待核实')",
        (stamp + "%",),
    ).fetchone()[0]
    add(
        "投递开关",
        "已暂停" if d.pause.exists() else ("已开启" if active else "未开启"),
        f"今日已占用 {total}/{c['单日上限']} 个名额，待发岗位还需通过去重与时效检查。",
    )
    add(
        "计划窗口",
        "北京时间",
        next_window(c, t) + "。电脑须保持开机、联网，程序常驻或由计划任务唤起。",
    )
    fresh = d.mail_ready(c, t)
    add(
        "查收回信",
        "正常" if fresh else "请检查",
        (
            f"上轮未完成，最近成功 {last('scan')}。已暂缓新申请，请检查邮箱连接。"
            if d.scan_incomplete()
            else f"最近成功 {last('scan')}，每 {c['查信分钟']} 分钟检查一次。逾期时会暂缓发信。"
        ),
    )
    problems = d.q("select count(*) from issues where handled=0").fetchone()[0]
    n = d.q("select count(*) from articles where state='待采集'").fetchone()[0]
    all_channels = list(source_watch.rows(d, c, t))
    channels = [r for r in all_channels if r["status"] != "已停用"]
    paused = len(all_channels) - len(channels)
    okay = sum(r["status"] == "正常" for r in channels)
    active = sum(r["status"] == "检查中" for r in channels)
    attention = sum(r["status"] not in ("正常", "检查中", "尚未检查") for r in channels)
    add(
        "网页采集",
        "请检查" if problems or attention else "记录",
        f"上轮结束 {last('net')}，{okay}/{len(channels)} 个来源正常，已停用 {paused} 个，正在检查 {active} 个，待处理链接 {n} 个，未处理异常 {problems} 项。",
    )
    # 主窗口名单单独保存在本机台账。运行检查只读配置，不启动微信或导出名称。
    import wx_watch

    watch = wx_watch.config(d)
    groups, accounts = len(watch["groups"]), len(watch["accounts"])
    notices = len(c["微信通知名单"]) if c.get("读取系统通知", True) else 0
    windows = len(c.get("独立群窗口名单", [])) if c.get("独立群窗口") else 0
    folder = bool(c["群聊导出目录"])
    if groups or accounts:
        primary = f"微信主窗口已选 {groups} 个群、{accounts} 个公众号。"
        primary += (
            "空闲巡检已开启，需保持登录、未锁屏，检查时会切换前台。"
            if watch["enabled"]
            else "仅手动检查，空闲巡检未开启。"
        )
    else:
        primary = "微信主窗口尚未设置名单，空闲巡检未开启。"
    supplements = []
    if notices:
        supplements.append(f"{notices} 个通知标题")
    if windows:
        supplements.append(f"{windows} 个独立群窗口")
    if folder:
        supplements.append("导出目录")
    add(
        "微信渠道",
        "已设置" if groups or accounts or supplements else "未设置",
        primary + ("补充来源有" + "、".join(supplements) + "。" if supplements else ""),
    )
    if c.get("补充放行规则"):
        import trusted_routes

        bindings = c["补充放行规则"]
        enabled = sum(1 for k, s, _, _ in bindings if trusted_routes.active(c, k, s))
        add(
            "文字放行",
            "已设置" if enabled == len(bindings) else "请检查",
            f"{enabled}/{len(bindings)} 条规则的来源已启用。仅对新采集的完整文字核对机构和收件地址。",
        )
    return rows


def save(d, c, path):
    content = (
        "金融实习投递台 · 本机检查\n北京时间 " + now().strftime("%Y-%m-%d %H:%M") + "\n"
    )
    content += "\n".join(
        f"\n【{status}】{area}\n{message}" for area, status, message in check(d, c)
    )
    Path(path).write_text(content + "\n", encoding="utf-8-sig")
