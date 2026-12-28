"""从渠道追溯到单份申请的工作台。邮件分类与助理手工登记分开显示。"""

import tkinter as tk
from tkinter import messagebox, ttk

import board_detail
import outcomes
import public_urls
from desk import describe, now
from desk_art import BLUE, LINE, MINT, MUTED, ORANGE, TEXT, WHITE, Panel

OVERVIEW = {
    "渠道": 263,
    "已申请": 82,
    "招聘回信": 96,
    "回信占比": 103,
    "面试": 65,
    "录用": 65,
    "疑似退信": 98,
    "七天未回": 100,
    "仅自动回复": 113,
}
DETAIL = {
    "申请": 66,
    "岗位": 220,
    "投递日": 115,
    "方式": 78,
    "来信概况": 112,
    "人工进展": 117,
    "在跟进": 75,
    "最近来信": 113,
    "来源": 180,
}


def choice(box, values, default, fn, width=10):
    item = ttk.Combobox(box, state="readonly", values=list(values), width=width)
    item.set(default)
    item.pack(side="left", padx=(0, 7))
    item.bind("<<ComboboxSelected>>", lambda e: fn())
    return item


class Stats(Panel):
    def __init__(self, pane, view):
        super().__init__(pane, height=88)
        self.view = view
        self.counts = {}

    def redraw(self):
        self.onresize = None
        w, h = self.begin()
        if w < 350 or not self.counts:
            return
        step = (w + 9) / len(outcomes.METRICS)
        total = self.counts["已申请"]
        colors = [BLUE, MINT, "#4166A0", "#6F59AE", ORANGE]
        for i, name in enumerate(outcomes.METRICS):
            count = self.counts[name]
            color = colors[i]
            left = step * i
            width = step - 9
            active = self.view.scope.get() == name
            self.panel(left, 0, width, h - 1, WHITE, color if active else LINE, 8)
            self.text(left + 13, 18, name, 13, color if active else TEXT, True)
            self.text(left + 13, 47, count, 23, color, True, number=True)
            if i:
                self.text(
                    left + width - 12,
                    47,
                    outcomes.rate(count, total),
                    12,
                    MUTED,
                    False,
                    "e",
                    number=True,
                )
            else:
                self.text(left + width - 12, 47, "份", 12, MUTED, False, "e")
            self.panel(left + 13, h - 15, width - 26, 4, "#E8EFF4", radius=2)
            if count and total:
                self.panel(
                    left + 13,
                    h - 15,
                    max(2, (width - 26) * count / total),
                    4,
                    color,
                    radius=2,
                )
            self.hit(
                "metric/" + name,
                left,
                0,
                width,
                h,
                lambda scope=name: self.view.filter_by(scope),
                outcomes.NOTES[name],
            )
        self.end()


class Feedback(board_detail.Detail):
    def __init__(self, home, target):
        super().__init__(home, target, "投递反馈", 1160, 715)
        self.mode = "按渠道"
        self.channel = ""
        self.all = []
        self.lookup = {}
        self.scope_channel = {}
        self.rows = {}
        self.period = choice(self.tools, outcomes.PERIODS, "近 30 天", self.refresh, 9)
        self.scope = choice(
            self.tools,
            outcomes.METRICS + outcomes.MORE,
            "已申请",
            self.change_metric,
            12,
        )
        self.only = tk.BooleanVar(self, False)
        ttk.Checkbutton(
            self.tools, text="仅优先", variable=self.only, command=self.refresh
        ).pack(side="left", padx=(0, 8))
        self.open_btn = self.button("查看岗位", self.open_row, True)
        self.switch_btn = self.button("全部申请", self.switch)
        self.src_btn = self.button("打开来源 ↗", self.source)
        self.button("刷新", home.refresh)
        self.stats = Stats(self.pane, self)
        self.stats.pack(fill="x", pady=(0, 9), before=self.summary)
        self.table(OVERVIEW)
        self.refresh()

    def filter_by(self, scope):
        self.scope.set(scope)
        self.change_metric()

    def change_metric(self):
        if self.scope.get() == "手投日期待补":
            self.period.set("全部时间")
        if self.mode == "按渠道":
            self.mode = "看岗位"
        self.refresh()

    def switch(self):
        self.channel = ""
        self.mode = "看岗位" if self.mode == "按渠道" else "按渠道"
        self.scope.set("已申请")
        self.refresh()

    def columns(self, spec):
        t = self.tableview
        if tuple(t["columns"]) == tuple(spec):
            return
        t.delete(*t.get_children())
        t.configure(columns=list(spec))
        for title, n in spec.items():
            t.heading(title, text=title, anchor="w")
            t.column(
                title,
                width=n,
                minwidth=n if n < 150 else 130,
                stretch=n >= 150,
                anchor="w",
            )

    def refresh(self):
        b = self.home.model
        self.all = outcomes.collect(self.app.d, b)
        days = outcomes.PERIODS[self.period.get()]
        base = outcomes.select(self.all, b.time, days, self.channel, self.only.get())
        metric = self.scope.get()
        self.lookup = {r.id: r for r in base if metric in r.metrics}
        self.rows = {}
        self.scope_channel = {}
        overview = self.mode == "按渠道"
        self.columns(OVERVIEW if overview else DETAIL)
        self.stats.counts = outcomes.counts(base)
        self.stats.redraw()
        self.switch_btn.configure(text="全部申请" if overview else "返回渠道")
        self.open_btn.configure(text="查看岗位" if overview else "申请进展")
        missing = sum(r.state == "已手投" and not r.day for r in self.all)
        unlinked = sum(
            not a["job_id"] and a["state"] != "已处理" for a in b.alerts.values()
        )
        head = self.period.get() + "投递"
        if missing:
            head += f"   ·   {missing} 份手投日期待补"
        if unlinked:
            head += f"   ·   {unlinked} 封待办未关联"
        self.metric.configure(text=head)
        data = []
        if overview:
            groups = outcomes.grouped(base)
            ordered = sorted(
                groups,
                key=lambda u: (
                    -groups[u]["招聘回信"],
                    -groups[u]["已申请"],
                    b.channels[u].name,
                ),
            )
            for i, u in enumerate(ordered):
                nums = groups[u]
                idx = "src" + str(i)
                self.scope_channel[idx] = u
                row = (
                    b.channels[u].name,
                    nums["已申请"],
                    nums["招聘回信"],
                    outcomes.rate(nums["招聘回信"], nums["已申请"]),
                    nums["面试"],
                    nums["录用"],
                    nums["疑似退信"],
                    nums["七天未回"],
                    nums["仅自动回复"],
                )
                tag = (
                    "可投"
                    if nums["录用"] or nums["面试"]
                    else "注意"
                    if nums["疑似退信"]
                    else "常规"
                )
                data.append((idx, row, tag))
            self.summary.configure(
                text=f"{len(groups)} 个渠道   ·   按投递日选取申请，回信按岗位去重。面试与录用取自人工登记。点数字看岗位，双击行看渠道明细。"
            )
        else:
            for r in self.lookup.values():
                self.rows[str(r.id)] = r
                row = (
                    "#" + str(r.id),
                    r.role,
                    r.day or "待补",
                    "手投" if r.state == "已手投" else "邮件",
                    r.label,
                    r.stage or "尚未登记",
                    len(r.tasks),
                    r.last or "—",
                    b.channels[r.channel].name,
                )
                tag = (
                    "注意"
                    if "疑似退信" in r.metrics or "七天未回" in r.metrics
                    else "可投"
                    if "录用" in r.metrics
                    else "常规"
                )
                data.append((r.id, row, tag))
            channel = (
                b.channels[self.channel].name
                if self.channel and self.channel in b.channels
                else "所有渠道"
            )
            self.summary.configure(
                text=f"{channel}   ·   {metric} {len(data)} 份   ·   {outcomes.NOTES[metric]}"
            )
        self.fill(data)

    def current_channel(self):
        key = self.selected()
        r = self.rows.get(key)
        uid = r.channel if r else self.scope_channel.get(key)
        return self.home.model.channels.get(uid)

    def describe(self):
        row = self.rows.get(self.selected())
        ch = self.current_channel()
        link = self.home.model.jobs[row.id]["src"] if row else ""
        self.link = (
            link
            if link
            and public_urls.public_link(link)
            and not public_urls.private_feed(link, self.home.settings)
            else ""
        )
        self.open_btn.configure(state="normal" if row or ch else "disabled")
        self.src_btn.configure(
            state="normal"
            if self.link or (ch and board_detail.can_open(ch))
            else "disabled"
        )
        if row:
            suffix = (
                "已过七天，可人工评估是否跟进"
                if "七天未回" in row.metrics
                else "双击查看时间线并登记进展"
            )
            self.tip.configure(
                text=f"申请 #{row.id}   ·   {row.role[:42]}   ·   匹配 {len(row.mails)} 封来信   ·   {suffix}"
            )
        elif ch:
            self.tip.configure(
                text=ch.name
                + "   ·   自动回复、退信不算招聘回信。各项可重叠，回信占比以该渠道已申请岗位为分母。"
            )
        else:
            self.tip.configure(
                text="当前范围没有申请。可切换到全部时间，或到岗位队列标记已经手投的岗位。"
            )

    def source(self):
        ch = self.current_channel()
        if self.link:
            board_detail.go(self.link, self)
        elif ch:
            board_detail.open_channel(self.home, ch)

    def open_row(self):
        if self.mode == "按渠道":
            key = self.scope_channel.get(self.selected())
            if key:
                self.channel = key
                self.mode = "看岗位"
                self.refresh()
            return
        row = self.rows.get(self.selected())
        if row:
            return Timeline(self, row.id)


class Timeline(board_detail.Detail):
    def __init__(self, view, job_id):
        self.job_id = job_id
        self.view = view
        super().__init__(
            view.home, "进展/" + str(job_id), f"申请 #{job_id} 的进展", 1000, 623
        )
        self.events = {}
        self.case = None
        ttk.Label(self.tools, text="已确认").pack(side="left", padx=(0, 8))
        self.kind = choice(self.tools, outcomes.MARKS, "获邀面试", lambda: None, 11)
        self.day = ttk.Entry(self.tools, width=12)
        self.day.pack(side="left", padx=(0, 7))
        self.day.insert(0, now().date().isoformat())
        self.save_btn = self.button("登记进展", self.save, True)
        self.undo_btn = self.button("撤销选中", self.undo)
        self.button("原申请", self.application)
        self.button("岗位跟进", self.tasks)
        self.button("刷新", self.refresh)
        self.hand = ttk.Frame(self.pane)
        ttk.Label(self.hand, text="手动投递日").pack(side="left", padx=(0, 8))
        self.hand_day = ttk.Entry(self.hand, width=12)
        self.hand_day.pack(side="left", padx=(0, 8))
        ttk.Button(self.hand, text="更正日期", width=-4, command=self.correct).pack(
            side="left"
        )
        ttk.Label(
            self.hand,
            text="   默认标记当天。按实际投递日修改，旧记录可在这里补填。",
            foreground=MUTED,
        ).pack(side="left")
        self.table({"日期或时间": 160, "环节": 113, "事件": 189, "说明": 317})
        self.refresh()

    def refresh(self):
        self.home.refresh(force=True)
        b = self.home.model
        fresh = next(
            (r for r in outcomes.collect(self.app.d, b) if r.id == self.job_id), None
        )
        if fresh is None:
            messagebox.showinfo("申请状态已变化", "请从投递反馈重新打开。", parent=self)
            self.destroy()
            return
        hand_when = self.hand_day.get()
        if not self.case or hand_when == self.case.day:
            self.hand_day.delete(0, "end")
            self.hand_day.insert(0, fresh.day)
        self.case = r = fresh
        self.metric.configure(
            text=f"{r.state}    ·    {len(r.mails)} 封来信    ·    {r.stage or '尚未登记进展'}"
        )
        self.summary.configure(
            text=f"{b.channels[r.channel].name}   ·   {r.role[:65]}   ·   按发生时间查看。只登记已核实的事实，记录不会触发发信。"
        )
        if r.state == "已手投":
            self.hand.pack(fill="x", before=self.summary, pady=(0, 8))
        else:
            self.hand.pack_forget()
        job = b.jobs[r.id]
        data = [
            (
                "arrived",
                (
                    job["arrived"][:16].replace("T", " "),
                    "收录",
                    "首次入库",
                    b.channels[r.channel].name,
                ),
                "次要",
            )
        ]
        data.append(
            (
                "applied",
                (
                    (job["sent"][:16].replace("T", " ") if r.state == "已投" else r.day)
                    or "日期待补",
                    "投递",
                    "SMTP 已接收" if r.state == "已投" else "已手投",
                    "请查看原申请和已发送记录",
                ),
                "常规",
            )
        )
        for a in r.mails:
            data.append(
                (
                    "mail" + a["uid"],
                    (
                        a["mail_date"] or a["created"][:16].replace("T", " "),
                        "匹配来信",
                        a["kind"],
                        (a["match_type"] or "原始记录") + "   ·   " + a["state"],
                    ),
                    "注意" if "退信" in a["kind"] else "常规",
                )
            )
        self.events = {}
        for item in r.marks:
            key = "event" + str(item["id"])
            self.events[key] = item
            data.append(
                (
                    key,
                    (
                        item["day"],
                        "人工登记",
                        item["kind"],
                        "登记于 " + item["recorded"],
                    ),
                    "可投",
                )
            )
        for f in self.app.d.q(
            "select id,step,due,state from followups where job_id=?", (r.id,)
        ):
            data.append(
                (
                    "task" + str(f["id"]),
                    (
                        f["due"] or "时间待定",
                        "跟进日程",
                        f["step"],
                        f["state"] + "   ·   跟进 #" + str(f["id"]),
                    ),
                    "次要",
                )
            )
        data.sort(key=lambda item: item[1][0])
        self.fill(data)

    def describe(self):
        self.undo_btn.configure(
            state="normal" if self.selected() in self.events else "disabled"
        )
        self.tip.configure(
            text="进度提示可能是笔试或补材料，只有人工登记的面试与录用会计入统计。选中一条人工登记可撤销。"
        )

    def update_record(self, fn, *args):
        try:
            fn(self.app.d, *args)
        except Exception as exc:
            messagebox.showerror("未保存", describe(exc), parent=self)
            return
        self.app.refresh()
        self.refresh()

    def correct(self):
        self.update_record(
            outcomes.hand_date,
            self.job_id,
            self.case.day,
            self.hand_day.get().strip(),
            now(),
        )

    def save(self):
        self.update_record(
            outcomes.record, self.job_id, self.kind.get(), self.day.get().strip(), now()
        )

    def undo(self):
        item = self.events.get(self.selected())
        if item and messagebox.askyesno(
            "撤销人工登记",
            f"确认撤销 {item['day']} 的“{item['kind']}”记录？来信与跟进日程将保留。",
            parent=self,
        ):
            self.update_record(outcomes.remove, item)

    def application(self):
        self.app.edit(self.job_id, "投递记录")

    def tasks(self):
        from follow_ui import job_schedule

        return job_schedule(self.app, self.job_id, self)

    def open_row(self):
        if (self.selected() or "").startswith("task"):
            self.tasks()
        else:
            self.application()
