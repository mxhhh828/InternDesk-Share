"""与原岗位或回信关联的跟进日程。提醒信息不包含本机备注。"""

import tkinter as tk
from datetime import timedelta
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import board_detail
import calendar_file
import contact_choices
import followup
from desk import config, describe, now

SCOPES = ("进行中", "今天", "已逾期", "七天内", "时间待定", "需核实", "已完成", "全部")
URGENT = ("已逾期", "结果待核实", "对象已变更")


def job_schedule(app, job_id, owner):
    if app.d.q("select 1 from followups where job_id=? limit 1", (job_id,)).fetchone():
        app.home.run(f"跟进/岗位/{job_id}")
        return app.home.popup
    return editor(app, parent=owner, job_id=job_id)


def editor(app, *, parent=None, job_id=0, reply_uid="", uid=0):
    owner = parent or app.w
    old = followup.get(app.d, uid) if uid else followup.linked(app.d, reply_uid)
    if old:
        if old["state"] != followup.ACTIVE:
            messagebox.showinfo(
                "已完成", "可在跟进日程里重新开启这项安排。", parent=owner
            )
            return
        job_id, reply_uid = old["job_id"], old["reply_uid"]
    elif uid:
        messagebox.showerror("未找到", "事项已变化，请刷新。", parent=owner)
        return
    reply = (
        app.d.q(
            "select * from alerts left join reply_meta using(uid) where uid=?",
            (reply_uid,),
        ).fetchone()
        if reply_uid
        else None
    )
    if reply:
        job_id = reply["job_id"] or job_id
    role = (
        app.d.q("select role from jobs where id=?", (job_id,)).fetchone()
        if job_id
        else None
    )
    if not reply and not role:
        messagebox.showinfo("选择来源", "请先选择一条回信或一份申请。", parent=owner)
        return
    settings = config(app.root)
    contact = followup.contact(settings)
    dest = (
        contact_choices.masked(settings.get("接收通知", "")) if contact else "尚未设置"
    )
    w = tk.Toplevel(app.w)
    w.title("跟进日程  /  " + ("编辑安排" if old else "添加安排"))
    w.transient(owner)
    width = min(755, w.winfo_screenwidth() - 54)
    height = min(624, w.winfo_screenheight() - 96)
    w.geometry(f"{width}x{height}")
    w.minsize(min(width, 685), min(height, 512))
    w.configure(bg="#F3F6F9")
    head = tk.Frame(w, bg="#112D42", padx=18, pady=12)
    head.pack(fill="x")
    name = role[0] if role else reply["role"] or "尚未匹配申请"
    prefix = f"申请 #{job_id}   " if job_id else "回信   "
    tk.Label(
        head,
        text=prefix + name,
        font=("Microsoft YaHei UI", -17, "bold"),
        wraplength=width - 50,
        justify="left",
        fg="white",
        bg="#112D42",
    ).pack(anchor="w")
    if reply:
        tk.Label(
            head,
            text=reply["kind"]
            + "   ·   "
            + (reply["mail_date"] or reply["created"][:16].replace("T", " "))
            + "   ·   请回到原信确认具体时间",
            bg="#112D42",
            fg="#8DE2CD",
            font=("Microsoft YaHei UI", -13),
        ).pack(anchor="w", pady=(5, 0))
    frame = ttk.Frame(w, padding=(18, 12))
    frame.pack(fill="both", expand=True)

    def line(bottom=False):
        f = ttk.Frame(frame)
        f.pack(side="bottom" if bottom else "top", fill="x", pady=4)
        return f

    bar = line(True)
    basic = line()
    ttk.Label(basic, text="下一步").pack(side="left", padx=(0, 8))
    step = ttk.Combobox(basic, values=followup.STEPS, state="readonly", width=13)
    step.set(
        old["step"]
        if old
        else followup.default_step(reply["kind"])
        if reply
        else "跟进回复"
    )
    step.pack(side="left")
    ttk.Label(basic, text="北京时间").pack(side="left", padx=(24, 8))
    due = ttk.Entry(basic, width=22)
    due.insert(0, old["due"] if old else "")
    due.pack(side="left")
    ttk.Label(basic, text="可留空", foreground="#637888").pack(side="left", padx=6)
    ttk.Label(
        frame,
        text="格式  2027-01-08 14:30    ·    时间留空会进入“时间待定”，只在本机显示。",
        foreground="#576E7C",
    ).pack(anchor="w", pady=2)
    picks = line()

    def put(t):
        due.delete(0, "end")
        if t:
            due.insert(0, followup.minute(t))
        due.focus_set()

    def when(hours=0, days=0):
        t = followup.local(now()) + timedelta(hours=hours, days=days)
        return t.replace(hour=9, minute=0) if days else t

    for label, fn in (
        ("30 分钟后", lambda: put(now() + timedelta(minutes=30))),
        ("1 小时后", lambda: put(when(hours=1))),
        ("明早 9 点", lambda: put(when(days=1))),
        ("后天 9 点", lambda: put(when(days=2))),
        ("清空时间", lambda: put(None)),
    ):
        ttk.Button(picks, text=label, command=fn, width=-4).pack(
            side="left", padx=(0, 6)
        )
    forwarded = tk.BooleanVar(value=bool(old and old["relayed"]))
    relay = ttk.Checkbutton(
        line(),
        variable=forwarded,
        text="已转达申请人"
        + (
            "，同时关闭这条回信待办。跟进事项继续保留。"
            if reply
            else "。请在实际告知申请人后再勾选。"
        ),
    )
    relay.pack(anchor="w")
    if forwarded.get():
        relay.configure(state="disabled", text="已转达申请人  " + old["relayed"])
    notify = tk.BooleanVar(
        value=bool(
            contact
            and old
            and old["notice"] == followup.PENDING
            and old["receiver"] == contact
        )
    )
    channels = line()
    notify_btn = ttk.Checkbutton(channels, text="另发到期提醒给助理", variable=notify)
    notify_btn.pack(side="left")
    lead = ttk.Combobox(
        channels, values=list(followup.LEADS), state="readonly", width=14
    )
    lead.set(
        next(
            (k for k, v in followup.LEADS.items() if old and old["lead"] == v),
            "提前 30 分钟",
        )
    )
    lead.pack(side="left", padx=10)
    lead.configure(state="readonly" if notify.get() else "disabled")
    notify.trace_add(
        "write",
        lambda *_: lead.configure(state="readonly" if notify.get() else "disabled"),
    )
    ttk.Label(channels, text="助理  " + dest, foreground="#096757").pack(side="left")
    if not contact:
        notify_btn.configure(state="disabled")
    note_text = "仅在程序运行且邮箱可用时发送。只含编号、事项和时间，不发原信及备注。"
    if old and old["notice"] in (followup.UNSURE, followup.NOTIFIED):
        note_text = f"此前提醒状态为“{old['notice']}”。请先核对已发送，仅在确实需要再次提醒时勾选。"
    elif old and old["notice"] == followup.PENDING and old["receiver"] != contact:
        note_text = "助理地址已经变化，原提醒已被拦截。保存前请核对地址，按需重新勾选。"
    elif not contact:
        note_text = "未设助理邮箱，当前只在工作台提醒。可在“邮箱与投递”中配置。"
    ttk.Label(
        frame,
        text=note_text,
        foreground="#885015",
        wraplength=width - 68,
        justify="left",
    ).pack(anchor="w", pady=3)
    checked = tk.BooleanVar(value=False)
    if old and old["notice"] == followup.UNSURE:
        ttk.Checkbutton(
            frame, variable=checked, text="已核对上次提醒结果，解除“结果待核实”标记"
        ).pack(anchor="w")
    ttk.Label(
        frame,
        text="本机备注   ·   只存台账与加密换机备份，请勿填写密码、授权码或会议口令。",
    ).pack(anchor="w", pady=(8, 4))
    note = ScrolledText(
        frame,
        height=4,
        wrap="word",
        undo=True,
        padx=10,
        pady=7,
        relief="flat",
        font=("Microsoft YaHei UI", 10),
    )
    note.pack(fill="both", expand=True)
    if old:
        note.insert("1.0", old["note"])

    def values():
        return (
            step.get(),
            due.get().strip(),
            note.get("1.0", "end-1c").strip(),
            forwarded.get(),
            notify.get(),
            lead.get(),
            checked.get(),
        )

    original = values()

    def close():
        if values() != original and not messagebox.askyesno(
            "尚未保存", "放弃刚才的修改？", parent=w
        ):
            return
        w.destroy()

    def submit():
        prompt = []
        item, when_str, notes, relayed, mail, lead_str, resolved = values()
        if mail:
            prompt.append(
                "将给 "
                + dest
                + " 另发一次到期提醒。若提前时点已过，将在最近一次有效巡检时提醒。"
            )
            if old and old["notice"] in (followup.UNSURE, followup.NOTIFIED):
                prompt.append("请确认已经检查过已发送，确实需要再次提醒。")
        if relayed and reply and not original[3]:
            prompt.append(
                "确认已转达申请人。对应回信将标成已处理，未发的这条回信提醒将停止。"
            )
        if not mail and old and old["notice"] == followup.PENDING:
            prompt.append("本次保存将关闭此前设置的到期邮件提醒。")
        if not mail and resolved:
            prompt.append("将保留本机日程，不会再次向助理发邮件。")
        if prompt and not messagebox.askyesno(
            "确认跟进安排", "\n\n".join(prompt) + "\n\n确认保存？", parent=w
        ):
            return
        try:
            task_id = followup.save(
                app.d,
                now(),
                step=item,
                due=when_str,
                note=notes,
                relayed=relayed,
                mail=mail,
                lead=followup.LEADS[lead_str],
                verified=bool(mail and prompt) or resolved,
                old=old,
                job_id=job_id,
                reply_uid=reply_uid,
                expected_contact=contact,
            )
        except Exception as err:
            messagebox.showerror("无法保存", describe(err), parent=w)
            return
        w.destroy()
        app.refresh()
        if isinstance(owner, Schedule) and owner.winfo_exists():
            owner.pick(task_id)

    ttk.Button(bar, text="保存跟进", style="Go.TButton", command=submit).pack(
        side="left", padx=(0, 8)
    )
    ttk.Button(bar, text="取消", command=close).pack(side="left")
    ttk.Label(
        bar, text="Ctrl + S 保存   ·   记录不会代你回复招聘方", foreground="#577084"
    ).pack(side="right")
    w.protocol("WM_DELETE_WINDOW", close)
    w.bind("<Escape>", lambda _: close())
    w.bind("<Control-s>", lambda _: submit())
    w.controls = dict(
        step=step,
        due=due,
        relayed=relay,
        mail=notify_btn,
        lead=lead,
        note=note,
        save=submit,
        checked=checked,
    )
    due.focus_set()
    return w


class Schedule(board_detail.Detail):
    def __init__(self, home, target):
        self.job_id = (
            int(target.split("/")[-1]) if target.startswith("跟进/岗位/") else 0
        )
        heading = f"申请 #{self.job_id} 的跟进" if self.job_id else "跟进日程"
        super().__init__(home, target, heading, 1150, 690)
        self.scope = ttk.Combobox(self.tools, values=SCOPES, width=11, state="readonly")
        self.scope.set("全部" if self.job_id else target.partition("/")[2] or "进行中")
        self.scope.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        self.scope.pack(side="left", padx=(0, 7))
        self.open_btn = self.button("查看并修改", self.open_row, True)
        self.finish_btn = self.button("标记完成", self.finish)
        self.job_btn = self.button("原申请", self.application)
        self.ics_btn = self.button("导出日历", self.export_calendar)
        if self.job_id:
            self.button("加下一项", self.add)
            self.button("所有日程", lambda: home.run("跟进/进行中"))
        else:
            self.button("回信待办", lambda: home.run("信/待办"))
            self.button("岗位队列", self.jobs)
        self.button("刷新", home.refresh)
        self.table(
            {
                "时间状态": 108,
                "北京时间": 156,
                "下一步": 115,
                "申请": 68,
                "岗位或回信": 277,
                "已转达": 80,
                "到期提醒": 114,
                "编号": 59,
            }
        )
        self.rows = {}
        self.refresh()

    def pick(self, uid):
        if self.tableview.exists(str(uid)):
            self.tableview.selection_set(uid)
            self.tableview.focus(uid)
            self.tableview.see(uid)
            self.describe()

    def jobs(self):
        self.destroy()
        self.home.navigate(0)

    def add(self):
        return editor(self.app, parent=self, job_id=self.job_id)

    def export_calendar(self):
        r = self.current()
        if not r or not r["due"] or r["state"] != followup.ACTIVE:
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            title="保存单项日历文件 · 选用新文件名",
            defaultextension=".ics",
            filetypes=[("日历文件", "*.ics")],
            initialfile=f"跟进-{r['id']}-v{r['version']}.ics",
            confirmoverwrite=False,
        )
        if not path:
            return
        try:
            calendar_file.write(self.app.d, r, now(), path)
        except Exception as exc:
            messagebox.showerror("未生成日历", describe(exc), parent=self)
            return
        messagebox.showinfo(
            "已生成单项日历",
            "文件只含事项类型、编号和时间。请用日历应用导入，按需设置闹钟。日程有变动时请修改或移除旧事件，避免重复。",
            parent=self,
        )

    def refresh(self):
        scope = self.scope.get()
        c = config(self.app.root)
        items = list(
            followup.listing(
                self.app.d, now(), c, scope in ("已完成", "全部"), job_id=self.job_id
            )
        )
        today = sum(r["bucket"] == "今天" for r in items)
        late = sum(r["bucket"] == "已逾期" for r in items)
        self.rows = {}
        output = []
        for r in items:
            bucket = r["bucket"]
            if scope == "需核实" and bucket not in ("对象已变更", followup.UNSURE):
                continue
            if scope not in ("全部", "进行中", "需核实") and scope != bucket:
                continue
            uid = r["id"]
            self.rows[uid] = r
            ref = "#" + str(r["job_id"]) if r["job_id"] else "—"
            values = (
                bucket,
                r["due"] or "—",
                r["step"],
                ref,
                r["role"],
                "是" if r["relayed"] else "未登记",
                r["notice"],
                "#" + str(uid),
            )
            tag = (
                "紧急"
                if bucket in URGENT
                else "注意"
                if bucket == "今天"
                else "次要"
                if bucket == "已完成"
                else "常规"
            )
            output.append((uid, values, tag))
        self.metric.configure(
            text=f"显示 {len(output)} 项    ·    今天 {today}    ·    已逾期 {late}"
        )
        self.summary.configure(
            text=(
                "选中一项可以修改或导出日历。另有笔试、复试等安排时，点“加下一项”。"
                if self.job_id
                else "从岗位详情点“岗位跟进”，或从回信点“添加跟进”。完成后会关闭未发的到期提醒，重新开启默认只在本机显示。"
            )
        )
        self.fill(output)

    def current(self):
        uid = self.selected()
        if not uid:
            return None
        full = followup.get(self.app.d, int(uid))
        prior = self.rows.get(int(uid))
        if not full or not prior or full["version"] != prior["version"]:
            self.home.refresh()
            messagebox.showinfo("记录已变化", "请重新核对更新后的事项。", parent=self)
            return None
        return full

    def describe(self):
        row = self.rows.get(int(self.selected() or 0))
        self.open_btn.configure(
            state="normal" if row else "disabled",
            text="查看并修改"
            if not row or row["state"] == followup.ACTIVE
            else "查看备注",
        )
        self.finish_btn.configure(
            state="normal" if row else "disabled",
            text="标记完成"
            if not row or row["state"] == followup.ACTIVE
            else "重新开启",
        )
        self.job_btn.configure(state="normal" if row and row["job_id"] else "disabled")
        self.ics_btn.configure(
            state="normal"
            if row and row["due"] and row["state"] == followup.ACTIVE
            else "disabled"
        )
        if row:
            self.tip.configure(
                text=f"跟进 #{row['id']}   ·   {row['role']}   ·   {row['step']}   ·   更新于 {row['modified']}"[
                    :170
                ]
            )
        else:
            self.tip.configure(
                text="当前范围没有安排。可以从回信或岗位详情登记面试、补交材料和其他跟进。"
            )

    def open_row(self):
        row = self.current()
        if row and row["state"] == followup.ACTIVE:
            return editor(self.app, parent=self, uid=row["id"])
        if row:
            messagebox.showinfo(
                "已完成的跟进",
                row["step"] + "\n" + (row["note"] or "无备注"),
                parent=self,
            )

    def finish(self):
        r = self.current()
        if not r:
            return
        active = r["state"] == followup.ACTIVE
        text = (
            "确认已完成？本项未发的到期提醒会停止。回信处理状态不会改变。"
            if active
            else "确认重新开启？原时间将保留，不会自动重发提醒。"
        )
        if not messagebox.askyesno("跟进日程", text, parent=self):
            return
        try:
            followup.finish(self.app.d, r, now())
        except Exception as err:
            messagebox.showerror("未完成", describe(err), parent=self)
        self.app.refresh()

    def application(self):
        r = self.current()
        if r and r["job_id"]:
            self.app.edit(r["job_id"], "跟进日程")
