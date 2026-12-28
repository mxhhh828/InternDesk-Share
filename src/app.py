"""投递台，桌面常驻和 --once 共用同一套状态机。"""

import asyncio
import ctypes
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import board_detail
import catalog
import contact_choices
import daily
import follow_ui
import local_launch
import mail_guard
import move_ui
import planner
import post
import preferences
import public_urls
import redraft_ui
import reply_links
import reply_match_ui
import resumes
import review
import review_chain
import routing_ui
import source_watch
import status
import studio_host
import triage
import windows_io
import wx_watch
import workbench
from desk import BASE, Desk, config, describe, now, source_config, stamp
from letters import analyze, carbon_copy, key


def execute(mode, root=BASE, stop=None, progress=None, *, owner_pid=0):
    d = Desk(root)
    d.web_progress = progress
    if mode.split("/")[0] in ("watch_all", "watch_discover","watch_one"):
        d.watch_owner_pid = owner_pid
    if stop is not None:
        d.cancel = stop.is_set
    try:
        if mode == "tick":
            local_launch.single(d, stamp)
        else:
            d.run(mode)
    except Exception as e:
        d.log("运行异常 · " + describe(e))
        raise
    finally:
        d.close()


def setup_style(w):
    w.tk.call("tk", "scaling", min(1.42, float(w.tk.call("tk", "scaling"))))
    w.option_add("*Font", ("Microsoft YaHei UI", 10))
    s = ttk.Style(w)
    s.theme_use("clam")
    s.configure(
        ".", font=("Microsoft YaHei UI", 10), background="#f3f6f8", foreground="#182f45"
    )
    s.configure("TButton", padding=(12, 7), borderwidth=0, background="#e1e8ef")
    s.map("TButton", background=[("active", "#cddde8")])
    s.configure("Go.TButton", foreground="white", background="#087666")
    s.map("Go.TButton", background=[("active", "#075747")])
    s.configure("Warn.TButton", background="#fbe6de", foreground="#9b3721")
    s.configure("TNotebook.Tab", padding=(10, 8))
    s.map(
        "TNotebook.Tab",
        background=[("selected", "#fff")],
        foreground=[("selected", "#087666")],
    )
    s.configure(
        "Treeview",
        rowheight=34,
        background="white",
        fieldbackground="white",
        borderwidth=0,
    )
    s.configure("Treeview.Heading", padding=(4, 6), background="#e7edf3")
    s.map(
        "Treeview",
        background=[("selected", "#116b65")],
        foreground=[("selected", "white")],
    )
    s.configure("TEntry", padding=5)
    w.configure(bg="#f3f6f8")


def btn(frame, label, func, style=""):
    b = ttk.Button(frame, text=label, command=func, width=-4, style=style or "TButton")
    b.pack(side="left", padx=(0, 7))
    return b


def line(parent, fill="x", expand=False):
    f = ttk.Frame(parent)
    f.pack(fill=fill, expand=expand, pady=5)
    return f


def box(parent, h):
    t = ScrolledText(
        parent,
        wrap="word",
        height=h,
        relief="flat",
        padx=12,
        pady=9,
        undo=True,
        font=("Microsoft YaHei UI", 10),
        fg="#152f48",
    )
    t.pack(fill="both", expand=True)
    return t


def table(parent, cols):
    frame = line(parent, "both", True)
    t = ttk.Treeview(frame, show="headings", columns=list(cols), selectmode="browse")
    for k, v in cols.items():
        t.heading(k, text=k)
        t.column(k, width=v, minwidth=50, stretch=v >= 160)
    sb = ttk.Scrollbar(frame, command=t.yview)
    sb.pack(side="right", fill="y")
    t.configure(yscrollcommand=sb.set)
    t.pack(fill="both", expand=True)
    for k, color in [
        ("待发", "#06735c"),
        ("待勘误", "#a85215"),
        ("待核实", "#bf2831"),
        ("需处理", "#bf2831"),
        ("需核实", "#bf2831"),
        ("已暂停", "#bf2831"),
        ("请检查", "#a85215"),
        ("需初始化", "#a85215"),
        ("需配置", "#a85215"),
        ("正常", "#06735c"),
        ("已开启", "#06735c"),
        ("备选", "#536982"),
        ("排除", "#84929c"),
        ("重复", "#84929c"),
        ("忽略", "#84929c"),
        ("历史群消息", "#84929c"),
    ]:
        t.tag_configure(k, foreground=color)
    return t


def size(w, width, height):
    w.geometry(
        f"{min(width, w.winfo_screenwidth() - 55)}x{min(height, w.winfo_screenheight() - 95)}"
    )


class App:
    def __init__(self, w, root=BASE, auto=True):
        self.w = w
        self.d = Desk(root)
        self.root = root
        self.events = queue.Queue()
        self.stopping = threading.Event()
        self.studio = None
        self.busy = False
        self.web_busy = False
        self.web_step = None
        self.files_busy = False
        self.chats_busy = False
        self.watch_busy = False
        w.report_callback_exception = lambda t, e, tb: messagebox.showerror(
            "操作未完成", describe(e)
        )
        w.title("投递台  |  金融实习")
        size(w, 1320, 845)
        w.minsize(
            min(980, w.winfo_screenwidth() - 45), min(645, w.winfo_screenheight() - 90)
        )
        setup_style(w)
        top = tk.Frame(w, bg="#142e45", padx=22, pady=11)
        top.pack(fill="x")
        tk.Button(
            top,
            text="‹  工作台",
            bg="#142e45",
            fg="white",
            font=("Microsoft YaHei UI", 15, "bold"),
            activebackground="#275065",
            activeforeground="#C5F7EF",
            cursor="hand2",
            relief="flat",
            borderwidth=0,
            command=lambda: self.home.show(),
        ).pack(side="left")
        self.status = tk.Label(
            top, bg="#142e45", fg="#a5e6d7", font=("Microsoft YaHei UI", 11)
        )
        self.status.pack(side="right")
        main = ttk.Frame(w, padding=(18, 8))
        main.pack(fill="both", expand=True)
        tools = line(main)
        btn(tools, "＋ 补充 JD", self.paste, "Go.TButton")
        btn(tools, "扫描文件和网络", lambda: self.work("collect"))
        btn(tools, "检查回信", lambda: self.work("mail"))
        btn(tools, "打开补充目录", lambda: os.startfile(self.d.drop))
        btn(tools, "查看简历", lambda: os.startfile(self.root / "简历.pdf"))
        btn(tools, "简历版本", self.resume_version)
        self.stop = btn(tools, "暂停投递", self.toggle, "Warn.TButton")
        self.web_status = ttk.Label(tools, text="")
        self.web_status.pack(side="right")
        self.info = ttk.Label(main, text="就绪", wraplength=1050)
        self.info.pack(anchor="w", pady=5)
        tabs = self.tabs = ttk.Notebook(main)
        tabs.pack(fill="both", expand=True, pady=6)
        self.pages = []
        for name in [
            "岗位队列",
            "回信与通知",
            "邮箱与投递",
            "采集渠道",
            "运行日志",
            "采集异常",
            "运行检查",
            "写信偏好",
            "备份与换机",
        ]:
            p = ttk.Frame(tabs, padding=11)
            tabs.add(p, text=name)
            self.pages.append(p)
        p = self.pages[0]
        bar = line(p)
        self.fil = ttk.Combobox(
            bar,
            width=12,
            state="readonly",
            values=[
                "全部",
                *triage.LANES,
                "待勘误",
                "待发",
                "已投",
                "待核实",
                "已手投",
                "备选",
                "排除",
                "重复",
                "忽略",
            ],
        )
        self.fil.current(0)
        self.fil.pack(side="left", padx=(0, 10))
        self.fil.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        self.query = ttk.Entry(bar, width=19)
        self.query.pack(side="left", padx=(0, 9))
        self.query.bind("<Return>", lambda e: self.refresh())
        btn(bar, "筛选 / 刷新", self.refresh)
        btn(bar, "清空筛选", self.clear_search)
        btn(bar, "查看并修改", self.edit, "Go.TButton")
        btn(bar, "导入历史 .eml", self.history)
        btn(bar, "导出核对页", self.export)
        btn(bar, "批量重写", lambda: redraft_ui.show(self, btn, line, box, table, size))
        self.jobs = table(
            p,
            {
                "编号": 53,
                "状态": 83,
                "优先级": 65,
                "岗位": 235,
                "投递邮箱": 198,
                "截止": 100,
                "备注": 222,
            },
        )
        self.jobs.bind("<Double-1>", lambda e: self.edit())
        self.job_details = ttk.Label(p, wraplength=900, foreground="#075b53")
        self.job_details.pack(
            side="bottom", before=self.jobs.master, anchor="w", pady=(0, 3)
        )
        self.jobs.bind("<<TreeviewSelect>>", self.show_job_details)
        self.jobs.bind("<Return>", lambda e: self.edit())
        p = self.pages[1]
        bar = line(p)
        btn(bar, "定位原申请", self.open_reply, "Go.TButton")
        btn(bar, "核对归属", self.link_reply)
        btn(bar, "添加跟进", self.follow_reply)
        btn(bar, "跟进日程", lambda: self.home.run("跟进/进行中"))
        btn(bar, "标记已处理", self.done)
        btn(bar, "核实后通知", self.retry)
        btn(bar, "助理日报", self.digest)
        self.include_done = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bar, text="显示已处理", variable=self.include_done, command=self.refresh
        ).pack(side="left", padx=8)
        ttk.Label(
            p,
            text="双击定位原申请。来信时间取自邮件头，均为北京时间。助理只接收类别、岗位、申请编号和时间，不转发原信。",
        ).pack(anchor="w", pady=3)
        self.alerts = table(
            p,
            {
                "来信时间": 140,
                "类别": 140,
                "申请": 62,
                "岗位": 182,
                "邮件主题或提示": 192,
                "通知": 102,
                "检测时间": 140,
            },
        )
        self.alerts.bind("<Double-1>", lambda e: self.open_reply())
        self.alerts.bind("<Return>", lambda e: self.open_reply())
        self.reply_details = ttk.Label(p, wraplength=900, foreground="#075b53")
        self.reply_details.pack(
            side="bottom", before=self.alerts.master, anchor="w", pady=(0, 3)
        )
        self.alerts.bind("<<TreeviewSelect>>", self.show_reply_details)
        self.options()
        self.channels()
        self.logs = table(self.pages[4], {"北京时间": 184, "记录（最近 300 条）": 800})
        p = self.pages[5]
        bar = line(p)
        btn(bar, "查看来源", self.open_issue)
        btn(bar, "粘贴原文补录", self.paste, "Go.TButton")
        btn(bar, "标记已处理", self.dismiss_issue)
        btn(bar, "重新采集", lambda: self.work("collect"))
        ttk.Label(
            p,
            text="验证页、采集失败及无法解析的文件会列在这里。补录后可标记已处理，原始文件仍保留。",
        ).pack(anchor="w")
        self.issues = table(p, {"检测时间": 175, "来源或文件": 470, "处理提示": 365})
        self.issues.bind("<Double-1>", lambda e: self.open_issue())
        p = self.pages[6]
        bar = line(p)
        btn(bar, "刷新检查", self.refresh, "Go.TButton")
        btn(bar, "投递预演", self.queue_plan)
        btn(bar, "各来源进度", self.channel_progress)
        btn(bar, "导出无个人信息的诊断", self.health_export)
        btn(bar, "邮箱与投递", lambda: self.tabs.select(2))
        btn(bar, "采集渠道", lambda: self.tabs.select(3))
        if (self.root / "使用手册.html").is_file():
            btn(bar, "使用手册", lambda: os.startfile(self.root / "使用手册.html"))
        ttk.Label(
            p,
            text="此页使用本机记录，不登录邮箱，也不会触发发信。投递开关与各项检查请一起核对。",
        ).pack(anchor="w")
        self.health = table(p, {"检查项": 128, "状态": 100, "说明": 830})
        preferences.screen(self, self.pages[7], btn, line, box)
        move_ui.screen(self, self.pages[8], btn, line)
        self.refresh()
        self.w.protocol("WM_DELETE_WINDOW", self.quit)
        self.home = workbench.Home(self)
        self.home.show()
        w.bind("<Control-Home>", lambda e: self.home.show())
        self.auto = auto
        if auto:
            w.after(600, self.timer)
            w.after(350, self.poll)

    def quit(self):
        if (
            self.busy
            or self.web_busy
            or self.chats_busy
            or self.files_busy
            or self.watch_busy
        ):
            if not self.stopping.is_set() and not messagebox.askyesno(
                "准备退出", "还有任务正在进行。等当前邮件或采集步骤完成后自动退出？"
            ):
                return
            self.stopping.set()
            self.info.config(text="正在保存本轮结果，完成后自动退出…")
            self.w.after(300, self.quit)
            return
        self.d.close()
        self.w.destroy()

    def open_issue(self):
        for row in self.issues.selection():
            target = self.issue_targets.get(row, "")
            if not target:
                continue
            if target.startswith("https://"):
                if public_urls.private_feed(target, config(self.root)):
                    self.home.navigate(3)
                else:
                    board_detail.go(target, self.w)
            elif Path(target).is_file():
                os.startfile(Path(target).parent)

    def dismiss_issue(self):
        for row in self.issues.selection():
            self.d.q(
                "update issues set handled=1 where target=?",
                (self.issue_targets.get(row, ""),),
            )
        self.refresh()

    def timer(self):
        if self.stopping.is_set():
            return
        try:
            c = config(self.root)
            if not self.busy:
                self.work("pulse")
            if not self.files_busy:
                self.web("files")
            if not self.watch_busy and wx_watch.due(self.d, now()):
                self.web("watch_auto")
            if not self.chats_busy and (
                c["独立群窗口"]
                or c["读取系统通知"]
                and c["微信通知名单"]
                or self.d.q(
                    "select 1 from issues where target='微信通知' or target like '独立群窗口%'"
                ).fetchone()
            ):
                self.web("chats")
            if not self.web_busy and (
                self.d.has_articles() or self.d.due("net", c["抓取分钟"])
            ):
                self.web("web")
        except Exception as e:
            self.info.config(text="后台检查暂停 · " + describe(e))
        finally:
            self.w.after(60000, self.timer)

    def web(self, mode):
        if self.stopping.is_set():
            return
        lane = mode.split("_")[0]
        if getattr(self, lane + "_busy"):
            return
        setattr(self, lane + "_busy", True)
        self.show_workers()

        def bg():
            try:
                # 工作线程只整体替换一份进度快照，不从后台访问 UI。
                execute(
                    mode,
                    self.root,
                    self.stopping,
                    lambda s: setattr(self, "web_step", s),
                    owner_pid=getattr(
                        getattr(getattr(self, "studio", None), "proc", None), "pid", 0
                    ),
                )
                self.events.put((mode, ""))
            except Exception as e:
                self.events.put((mode, describe(e)))

        threading.Thread(target=bg, daemon=True).start()

    def show_workers(self):
        active = [
            label
            for is_busy, label in (
                (self.web_busy, "网页"),
                (self.files_busy, "文件"),
                (self.chats_busy, "微信"),
                (self.watch_busy, "微信主窗口"),
            )
            if is_busy
        ]
        self.web_status.config(text="采集中 · " + " / ".join(active) if active else "")

    def work(self, mode):
        if self.stopping.is_set():
            return
        if mode == "collect":
            self.web("web_now")
            self.web("files_now")
            self.web("chats")
            return
        if self.busy:
            self.info.config(text="正在处理上一轮任务，请稍候")
            return
        self.busy = True
        self.info.config(
            text="处理中…  "
            + {
                "pulse": "后台巡检",
                "test": "验证 163 登录，不发送邮件",
                "mail": "检查收件箱及发送助理提醒",
            }.get(mode, "")
        )

        def bg():
            try:
                execute(mode, self.root, self.stopping)
                self.events.put((mode, ""))
            except Exception as e:
                self.events.put((mode, describe(e)))

        threading.Thread(target=bg, daemon=True).start()

    def poll(self):
        self.w.after(400, self.poll)
        results = []
        while not self.events.empty():
            mode, err = self.events.get()
            results.append((mode, err))
            lane = mode.split("_")[0]
            if lane in ("web", "files", "chats", "watch"):
                setattr(self, lane + "_busy", False)
                if lane == "web":
                    self.web_step = None
            else:
                self.busy = False
        if results:
            self.show_workers()
            if self.stopping.is_set():
                return
            if self.studio:
                for mode, err in results:
                    self.studio.result(mode, err)
                if self.w.state() == "withdrawn" and not self.home.popup:
                    return
            try:
                self.refresh()
            except Exception as e:
                self.info.config(text="请检查设置 · " + describe(e))
                return
            for mode, err in results:
                if err:
                    self.info.config(text=err + "  ·  请查看运行日志")
                if not self.studio and (
                    mode == "test"
                    or err
                    and mode not in ("pulse", "web", "files", "chats")
                ):
                    messagebox.showinfo(
                        "结果", err or "IMAP 和 SMTP 登录成功，未发送邮件。"
                    )

    def health_export(self):
        dest = filedialog.asksaveasfilename(
            title="导出运行检查",
            initialfile="运行检查-" + now().strftime("%Y%m%d-%H%M") + ".txt",
            defaultextension=".txt",
            filetypes=[("文本文件", "*.txt")],
        )
        if dest:
            status.save(self.d, config(self.root), dest)
            os.startfile(dest)

    def clear_search(self):
        self.query.delete(0, "end")
        self.fil.current(0)
        self.refresh()

    def show_job_details(self, event=None):
        default = "输入 #编号、岗位或邮箱后按回车。双击查看原文和完整邮件。已投仅表示 SMTP 已接受。"
        sel = self.jobs.selection()
        if not sel:
            self.job_details.configure(text=default)
            return
        row = self.d.q(
            "select id,state,role,addr from jobs where id=?", (sel[0],)
        ).fetchone()
        if row:
            self.job_details.configure(
                text=f"#{row['id']}   {row['state']}    {row['role']}\n收件人   {row['addr'] or '未提取到唯一招聘邮箱'}"
            )

    def show_reply_details(self, event=None):
        sel = self.alerts.selection()
        if not sel:
            self.reply_details.configure(
                text="选中记录查看岗位和完整提示，面试时间与材料请到申请人邮箱确认。"
            )
            return
        row = self.d.q(
            "select role,summary,match_type from alerts left join reply_meta using(uid) where uid=?",
            (sel[0],),
        ).fetchone()
        if row:
            self.reply_details.configure(
                text=f"{row['match_type'] or '旧版记录'}    {row['role'] or '未匹配岗位'}\n{row['summary']}"
            )

    def refresh(self):
        c = config(self.root)
        state = (
            "已暂停"
            if self.d.pause.exists()
            else ("自动投递" if c["自动投递"] else "仅生成草稿")
        )
        if now().date().isoformat() > c["有效至"]:
            state = "到岗信息已过期，停止投递"
        self.status.config(
            text=c["姓名"]
            + "    /    "
            + state
            + "    /    北京时间  "
            + "  ·  ".join(c["发送时刻"])
        )
        self.stop.config(text="解除暂停" if self.d.pause.exists() else "暂停投递")
        counts = dict(self.d.q("select state,count(*) from jobs group by state"))
        alerts = self.d.q(
            "select count(*) from alerts where state<>'已处理'"
        ).fetchone()[0]
        self.tabs.tab(1, text="回信与通知  " + str(alerts))
        warnings = mail_guard.notices(self.d, now())
        self.info.config(
            text="     ".join(
                f"{k}  {counts.get(k, 0)}" for k in ["待勘误", "待发", "已投", "待核实"]
            )
            + "      |      "
            + (
                " · ".join(warnings)
                if warnings
                else "已保存本机授权码"
                if self.d.secret.exists()
                else "未绑定邮箱，先在「邮箱与投递」配置"
            )
            + "      |      "
            + ("通知至 " + c["接收通知"] if c["接收通知"] else "未设置助理邮箱")
        )
        sel = self.jobs.selection()
        pos = self.jobs.yview()
        reply_sel = self.alerts.selection()
        reply_pos = self.alerts.yview()
        for t in [self.alerts, self.logs, self.issues, self.health]:
            t.delete(*t.get_children())
        for topic, level, action in status.check(self.d, c):
            self.health.insert("", "end", tags=(level,), values=(topic, level, action))
        self.issue_targets = {}
        for item in self.d.q("select * from issues where handled=0 order by t desc"):
            uid = self.issues.insert(
                "",
                "end",
                values=(
                    item["t"][:19],
                    public_urls.caption(item["target"], c),
                    item["detail"],
                ),
            )
            self.issue_targets[uid] = item["target"]
        self.tabs.tab(5, text="采集异常  " + str(len(self.issues.get_children())))
        today = now().date()
        selected, query = self.fil.get(), self.query.get().strip()
        fields = (
            "*"
            if query
            else """id,state,score,due,role,addr,reason,
             case when state='待勘误' and coalesce(addr,'')='' then raw else '' end as raw"""
        )
        queue = []
        for j in self.d.q(
            f"""select {fields} from jobs order by case state when '待核实' then 0 when '待勘误' then 1 when '待发' then 2 when '已投' then 3 else 4 end,score desc,id desc"""
        ):
            if not triage.matches(j, selected, today) or (
                query and not triage.search(j, query)
            ):
                continue
            queue.append(
                (
                    str(j["id"]),
                    j["state"],
                    (
                        j["id"],
                        triage.lane(j, today),
                        "优先" if j["score"] >= 100 else "一般",
                        j["role"],
                        j["addr"],
                        j["due"],
                        j["reason"],
                    ),
                )
            )
        if getattr(self, "displayed_jobs", None) != queue:
            self.jobs.delete(*self.jobs.get_children())
            for ident, row_state, values in queue:
                self.jobs.insert("", "end", iid=ident, tags=(row_state,), values=values)
            self.displayed_jobs = queue
        if sel and self.jobs.exists(sel[0]):
            self.jobs.selection_set(sel[0])
        if pos:
            self.jobs.yview_moveto(pos[0])
        for a in self.d.q(
            """select * from alerts left join reply_meta using(uid)
                    where ? or state<>'已处理'
                    order by (state='已处理'),(kind like '%面试%') desc,
                    coalesce(nullif(mail_date,''),replace(substr(created,1,16),'T',' ')) desc,uid""",
            (self.include_done.get(),),
        ):
            tag = (
                "忽略"
                if a["state"] == "已处理"
                else "需核实"
                if "面试" in a["kind"] or a["state"] == "通知待核实"
                else "待勘误"
                if "退信" in a["kind"]
                else ""
            )
            self.alerts.insert(
                "",
                "end",
                iid=a["uid"],
                tags=(tag,),
                values=(
                    a["mail_date"] or "未提供",
                    a["kind"],
                    "#" + str(a["job_id"]) if a["job_id"] else "—",
                    a["role"],
                    a["summary"],
                    a["state"],
                    a["created"][:16].replace("T", " "),
                ),
            )
        if reply_sel and self.alerts.exists(reply_sel[0]):
            self.alerts.selection_set(reply_sel[0])
            if reply_pos:
                self.alerts.yview_moveto(reply_pos[0])
        self.show_job_details()
        self.show_reply_details()
        for a in self.d.q("select t,msg from logs order by rowid desc limit 300"):
            self.logs.insert("", "end", values=(a[0][:19], a[1]))
        if hasattr(self, "home"):
            self.home.refresh()

    def digest(self):
        c = config(self.root)
        dialog = tk.Toplevel(self.w)
        dialog.title("助理日报  |  本地预览")
        size(dialog, 790, 635)
        p = ttk.Frame(dialog, padding=16)
        p.pack(fill="both", expand=True)
        ttk.Label(
            p,
            text="日报只汇总数量和岗位编号。时刻留空表示关闭，已设置的回信通知仍会单独发送。",
            wraplength=690,
        ).pack(anchor="w")
        bar = line(p)
        ttk.Label(bar, text="北京时间  ").pack(side="left")
        value = ttk.Entry(bar, width=8)
        value.insert(0, c.get("助理日报时刻", ""))
        value.pack(side="left", padx=(0, 12))

        def save():
            current = config(self.root)
            clock = value.get().strip()
            if clock and not current["接收通知"]:
                messagebox.showerror(
                    "未配置", "先在邮箱与投递里保存助理邮箱。", parent=dialog
                )
                return
            if (
                clock
                and clock != current["助理日报时刻"]
                and not messagebox.askyesno(
                    "开启日报",
                    "从每天 "
                    + clock
                    + " 起首次符合条件的巡检会将下列统计发送给已登记的助理。即使暂停简历投递仍会发送，确认启用？",
                    parent=dialog,
                )
            ):
                return
            current["助理日报时刻"] = clock
            if self.save_config(current):
                dialog.destroy()

        btn(bar, "保存日报设置", save, "Go.TButton")
        btn(bar, "清空时刻", lambda: value.delete(0, "end"))
        ttk.Label(bar, text="可填 17:30，每天至多一封。").pack(side="left")
        title, body = daily.overview(self.d, now())
        preview = box(p, 14)
        preview.insert("1.0", title + "\n\n" + body)
        preview.configure(state="disabled")

    def done(self):
        if self.alerts.selection() and not messagebox.askyesno(
            "标记处理",
            "确认已转达或处理选中的回信？未发送的回信提醒会停止，已登记的跟进日程保留。",
        ):
            return
        for uid in self.alerts.selection():
            self.d.q("update alerts set state='已处理' where uid=?", (uid,))
        self.refresh()

    def retry(self):
        chosen = self.alerts.selection()
        if chosen:
            return reply_match_ui.remind(self, chosen[0], self.w)

    def link_reply(self):
        chosen = self.alerts.selection()
        if chosen:
            return reply_match_ui.Relink(self, chosen[0])

    def toggle(self):
        if self.d.pause.exists():
            if not messagebox.askyesno(
                "解除暂停", "若已启用自动投递，窗口内将继续发送。确认恢复？"
            ):
                return
            self.d.pause.unlink()
        else:
            self.d.pause.touch()
        self.refresh()

    def paste(self):
        w = tk.Toplevel(self.w)
        w.title("补充 JD")
        size(w, 730, 530)
        f = ttk.Frame(w, padding=17)
        f.pack(fill="both", expand=True)
        ttk.Label(
            f, text="首行写机构和岗位名，下方粘贴原文。多条之间用单独一行 --- 分隔。"
        ).pack(anchor="w", pady=7)
        t = box(f, 14)
        t.focus_set()

        def accept():
            raw = t.get("1.0", "end").strip()
            if not raw:
                return
            if raw.startswith("https://") and not any(x.isspace() for x in raw):
                (self.d.drop / (key(raw)[:16] + ".txt")).write_text(
                    raw, encoding="utf8"
                )
                w.destroy()
                self.work("collect")
                return
            self.d.add(raw)
            w.destroy()
            self.fil.current(0)
            self.query.delete(0, "end")
            self.refresh()
            self.home.hide()
            self.tabs.select(0)

        btn(line(f), "加入队列", accept, "Go.TButton")

    def export(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".html",
            initialfile="投递核对-" + now().strftime("%Y%m%d-%H%M") + ".html",
            filetypes=[("离线网页", "*.html")],
        )
        if path:
            review.report(self.d, path)
            os.startfile(path)

    def history(self):
        files = filedialog.askopenfilenames(filetypes=[("以前发送的求职邮件", "*.eml")])
        for f in files:
            m = BytesParser(policy=policy.default).parsebytes(
                Path(f).read_bytes(), headersonly=True
            )
            self.d.prior_mail(m, config(self.root), manual=True)
        if files:
            self.d.log("导入历史文件 " + str(len(files)))
            self.refresh()

    def follow_reply(self):
        selected = self.alerts.selection()
        if selected:
            return follow_ui.editor(self, reply_uid=selected[0])

    def open_reply(self):
        sel = self.alerts.selection()
        if not sel:
            return
        reply = self.d.q(
            "select * from alerts left join reply_meta using(uid) where uid=?",
            (sel[0],),
        ).fetchone()
        if not reply:
            return
        if reply["job_id"]:
            return self.edit(reply["job_id"], reply["match_type"] or "历史记录")
        method = reply["match_type"] or "旧版记录"
        messagebox.showinfo(
            "未能定位到唯一的本机申请",
            f"匹配情况  {method}\n岗位  {reply['role'] or '请核对原信'}\n"
            f"检测时间  {reply['created'][:16].replace('T', ' ')}\n\n"
            "本机只有历史邮件头、候选申请有多条或缺少有关记录。请在申请人邮箱中核实原信。",
            parent=self.w,
        )

    def edit(self, record_id=None, method="", *, chain=None):
        sel = (record_id,) if record_id else self.jobs.selection()
        if not sel:
            return
        j = self.d.q("select * from jobs where id=?", sel).fetchone()
        if not j:
            return
        w = tk.Toplevel(self.w)
        read_only = bool(method) or j["state"] in ("已投", "发送中")
        w.title(("查看" if read_only else "核对") + f" #{j['id']}  ·  {j['role']}")
        size(w, 1120, 750)
        f = ttk.Frame(w, padding=14)
        f.pack(fill="both", expand=True)
        if method:
            ttk.Label(
                f,
                text=f"通过{method}匹配  ·  {j['state']}  {j['sent'][:16].replace('T', ' ')}   请在本人邮箱核对原信和时间。手动投递仅显示保存的草稿。",
                foreground="#095c52",
            ).pack(anchor="w", pady=(0, 5))
        elif chain:
            ttk.Label(
                f,
                text=chain.progress
                + "   ·   保存后自动打开下一份，跳过保留原状态。关闭窗口结束本轮。",
                foreground="#075b53",
            ).pack(anchor="w", pady=(0, 6))
        ttk.Label(
            f,
            text=(
                triage.explain(j, now().date())
                + "  "
                + (j["reason"] or "请核对岗位、收件人、正文和附件名称")
            )[:180],
            wraplength=940,
            foreground="#984c18",
        ).pack(anchor="w")
        b = line(f)
        link = j["src"]
        visible = public_urls.caption(link, config(self.root))
        ttk.Label(
            b, text="来源  " + visible[:52] + ("…" if len(visible) > 52 else "")
        ).pack(side="left", padx=(0, 8))
        if board_detail.public_link(link) and not public_urls.private_feed(
            link, config(self.root)
        ):
            btn(b, "打开原文 ↗", lambda: board_detail.go(link, w))
        primary = contact_choices.primary(j["addr"])
        if (
            primary
            and self.d.q(
                """select count(*) from jobs where state in ('待发','待勘误','备选')
               and (lower(addr)=? or lower(substr(addr,1,instr(addr,',')-1))=?)""",
                (primary, primary),
            ).fetchone()[0]
            > 1
        ):
            btn(b, "同邮箱对比", lambda: self.home.run("同邮箱/" + str(j["id"])))
        urls = [url for url in triage.links(j["raw"]) if board_detail.public_link(url)]
        if urls:

            def open_jd_link():
                choice = tk.Toplevel(w)
                choice.title("JD 提供的网址，请核对后打开")
                for url in urls:
                    ttk.Button(
                        choice,
                        text=url[:91],
                        command=lambda v=url: board_detail.go(v, choice),
                    ).pack(fill="x", pady=3)

            btn(b, "JD 内链接", open_jd_link)
        btn(b, "岗位跟进", lambda: follow_ui.job_schedule(self, j["id"], w))

        def update(state):
            if read_only:
                return
            if (
                j["state"] == "已手投"
                and state != "已手投"
                and not messagebox.askyesno(
                    "移出已手投",
                    "申请已经标记为手动投递。请确认这条标记有误，改回其他状态可能造成重复投递。确认修改？",
                    parent=w,
                )
            ):
                return
            if (
                j["state"] == "待核实"
                and state not in ("已手投", "待核实")
                and not messagebox.askyesno(
                    "核实历史",
                    "这份申请的上次结果不明。是否已在网易已发送和回执中确认没有发出？",
                    parent=w,
                )
            ):
                return
            address = fields[0].get().strip()
            warning = (
                contact_choices.note(contact_choices.lookup(self.d, address, j["id"]))
                if state == "待发"
                else ""
            )
            if state == "待发" and not messagebox.askyesno(
                "确认加入待发",
                (warning + "\n请确认没有重复投递。\n\n" if warning else "")
                + "请确认收件人、岗位和格式正确。同一主收件人的其他待发岗位会转为备选。开启投递后将按时发送至 "
                + address,
                parent=w,
            ):
                return
            try:
                with self.d.lock():
                    self.d.edit(
                        j["id"],
                        *[e.get().strip() for e in fields],
                        body.get("1.0", "end-1c").strip(),
                        state,
                        expected=j,
                    )
            except Exception as e:
                messagebox.showerror("无法保存", describe(e), parent=w)
                return
            w.destroy()
            self.refresh()
            if chain:
                chain.advance(True)

        bar = ttk.Frame(f)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        if not read_only:
            btn(bar, "核对完成，加入待发", lambda: update("待发"), "Go.TButton")
            btn(bar, "保存待勘误", lambda: update("待勘误"))
            btn(bar, "标记已手投", lambda: update("已手投"))
            btn(bar, "忽略", lambda: update("忽略"))

            def regenerate():
                if not messagebox.askyesno(
                    "重新生成",
                    "将按最新资料重新生成当前草稿，覆盖窗口中尚未保存的修改。",
                    parent=w,
                ):
                    return
                item = analyze(
                    j["raw"], source_config(config(self.root), j["src"]), now().date()
                )
                for e, k in zip(fields, ["addr", "subject", "filename"]):
                    e.delete(0, "end")
                    e.insert(0, item[k])
                body.delete("1.0", "end")
                body.insert("1.0", item["body"])

            btn(bar, "按新资料重写", regenerate)

            def remember():
                addr = fields[0].get().strip().lower()
                if not post.valid(addr):
                    messagebox.showerror("地址无效", "请先核对收件人", parent=w)
                    return
                if not messagebox.askyesno(
                    "信任此地址",
                    "将 "
                    + addr
                    + " 加入已核实名单？后续符合其他条件的新岗位可向此地址自动投递，当前草稿仍需核对。",
                    parent=w,
                ):
                    return
                c = config(self.root)
                c["已确认收件地址"] = sorted(set(c.get("已确认收件地址", []) + [addr]))
                self.save_config(c)

            btn(bar, "记住此邮箱", remember)
            w.bind("<Control-s>", lambda e: update("待勘误"))
            w.bind("<Control-Return>", lambda e: update("待发"))
        layout = line(f, "both", True)
        left = ttk.Frame(layout)
        left.place(relx=0, rely=0, relwidth=0.39, relheight=1)
        right = ttk.Frame(layout)
        right.place(relx=0.405, rely=0, relwidth=0.595, relheight=1)
        raw = box(left, 14)
        raw.insert("1.0", j["raw"])
        review_chain.highlight(raw, j["raw"])
        raw.configure(state="disabled")
        fields = []
        for label, k in [
            ("收/抄" if carbon_copy(j["raw"]) else "收件人", "addr"),
            ("标题", "subject"),
            ("附件", "filename"),
        ]:
            row = line(right)
            ttk.Label(row, text=label, width=7).pack(side="left")
            e = ttk.Entry(row)
            e.insert(0, j[k])
            e.pack(fill="x", expand=True)
            fields.append(e)
        body = box(right, 9)
        body.insert("1.0", j["body"])
        if read_only:
            body.config(state="disabled")
            for e in fields:
                e.config(state="readonly")

        def leave(skip=False):
            changed = tuple(e.get() for e in fields) + (
                body.get("1.0", "end-1c"),
            ) != tuple(j[k] for k in ("addr", "subject", "filename", "body"))
            if (
                changed
                and not read_only
                and not messagebox.askyesno(
                    "尚未保存", "放弃本窗口中未保存的修改？", parent=w
                )
            ):
                return
            w.destroy()
            if skip and chain:
                chain.advance(False)

        if chain and not read_only:
            btn(bar, "跳过本条", lambda: leave(True))
        w.protocol("WM_DELETE_WINDOW", leave)
        w.bind("<Escape>", lambda e: leave())
        return w

    def options(self):
        p = self.pages[2]
        c = config(self.root)
        self.entries = {}
        ttk.Label(
            p,
            text="网易 163  ·  网页邮箱 → 设置 → POP3/SMTP/IMAP → 开启 IMAP/SMTP，生成客户端授权码。",
        ).pack(anchor="w", pady=5)
        row = line(p)
        ttk.Label(row, text="授权码", width=12).pack(side="left")
        token = ttk.Entry(row, show="●", width=23)
        token.pack(side="left", padx=(0, 10))

        def save_token():
            try:
                if self.busy:
                    self.info.config(
                        text="正在查收或发送邮件，请等本轮结束再保存授权码"
                    )
                    return
                if token.get():
                    post.set_secret(self.d.secret, token.get().strip())
                    self.d.value("auth_test", "")
                    token.delete(0, "end")
                self.work("test")
            except Exception as e:
                messagebox.showerror("配置失败", describe(e))

        btn(row, "本机保存并测试登录", save_token)

        def revoke():
            if messagebox.askyesno(
                "移除本机授权",
                "会暂停发信并移除本机密文。要吊销授权还需在网易设置里删除对应授权码。",
            ):
                self.d.pause.touch()
                self.d.secret.unlink(missing_ok=True)
                self.d.value("auth_test", "")
                self.refresh()

        btn(row, "移除本机授权", revoke)
        for pair in [
            ("接收通知", "每周"),
            ("发送时刻", "单日上限"),
            ("有效至", "到岗"),
            ("时长", "城市"),
        ]:
            row = line(p)
            for k in pair:
                ttk.Label(
                    row,
                    text={"接收通知": "助理邮箱", "每周": "每周出勤"}.get(k, k),
                    width=12,
                ).pack(side="left")
                e = ttk.Entry(row, width=26)
                e.insert(0, ",".join(c[k]) if isinstance(c[k], list) else str(c[k]))
                e.pack(side="left", padx=(0, 21))
                self.entries[k] = e
        ttk.Label(
            p,
            text="时刻用英文逗号分隔。出勤填“4天”等真实信息，留空时遇到要求会提示勘误。仅修改设置不会重写旧草稿。",
        ).pack(anchor="w", pady=6)
        self.enable = tk.BooleanVar(value=c["自动投递"])
        self.priority = tk.BooleanVar(value=c.get("仅自动投优先岗", False))
        choices = line(p)
        ttk.Checkbutton(
            choices,
            text="开启自动投递（只在工作日窗口发送）",
            variable=self.enable,
        ).pack(side="left", padx=(0, 24))
        ttk.Checkbutton(
            choices, text="仅自动投优先岗，其他岗位须人工放行", variable=self.priority
        ).pack(side="left")

        def save():
            c = config(self.root)
            for k, e in self.entries.items():
                v = e.get().strip()
                if k == "发送时刻":
                    v = [t.strip() for t in v.replace("，", ",").split(",")]
                if k == "单日上限":
                    if not v.isdigit():
                        messagebox.showerror("设置", "请使用正整数")
                        return
                    v = int(v)
                c[k] = v
            if self.enable.get() and not self.d.secret.exists():
                messagebox.showerror("尚未配置", "请先保存授权码并测试登录")
                return
            if (
                self.enable.get()
                and not c["自动投递"]
                and not messagebox.askyesno(
                    "开启实投",
                    "待发邮件将按时自动发送，附件为同目录的简历.pdf。已确认简历、个人资料和岗位范围？",
                )
            ):
                return
            c["自动投递"] = self.enable.get()
            c["仅自动投优先岗"] = self.priority.get()
            self.save_config(c)

        bar = line(p)
        btn(bar, "保存投递设置", save, "Go.TButton")
        btn(bar, "确认历史已补齐", self.ack)
        btn(
            bar,
            "打开完整设置",
            lambda: subprocess.Popen(["notepad.exe", str(self.root / "设置.json")]),
        )
        ttk.Label(
            p,
            text="只有未找到“已发送”目录时才需确认历史。授权码用 Windows 当前用户加密，不能随包转移。",
        ).pack(anchor="w", pady=3)

    def ack(self):
        if messagebox.askyesno(
            "历史去重",
            "已导入过去的投递，或确认没有需要去重的记录？这将允许在未发现已发送文件夹时实投。",
        ):
            self.d.value("history_ack", 1)
            self.d.log("人工确认历史已补齐")

    def save_config(self, c, *, quiet=False):
        try:
            prior = config(self.root)
            contact_changed = (
                prior.get("接收通知", "").lower()
                != c.get("接收通知", "").strip().lower()
            )
            if contact_changed:
                dest = c.get("接收通知", "").strip()
                if dest:
                    note = f"将向 {dest} 发送之后的新回信提醒。"
                    if c.get("助理日报时刻"):
                        note += "已开启的助理日报也将发往此地址。"
                    if not messagebox.askyesno(
                        "核对助理邮箱",
                        note
                        + "\n\n旧地址的待发回信与日程提醒会停止，需另行确认。请核对邮箱拼写。",
                        parent=self.w,
                    ):
                        return False
                else:
                    c["助理日报时刻"] = ""
            with tempfile.TemporaryDirectory(dir=self.root) as t:
                tmp = Path(t) / "设置.json"
                tmp.write_text(
                    json.dumps(c, ensure_ascii=False, indent=2), encoding="utf8"
                )
                config(Path(t))
                if contact_changed:
                    with self.d.lock():
                        os.replace(tmp, self.root / "设置.json")
                        reply_links.stop_misdirected(self.d, c, include_unbound=True)
                else:
                    os.replace(tmp, self.root / "设置.json")
            self.refresh()
            if not quiet:
                messagebox.showinfo("已保存", "本机设置已更新。")
            return True
        except Exception as e:
            messagebox.showerror("保存失败", describe(e))
            return False

    def resume_version(self):
        w = tk.Toplevel(self.w)
        w.title("简历版本  |  先核对再切换")
        size(w, 700, 420)
        p = ttk.Frame(w, padding=18)
        p.pack(fill="both", expand=True)
        try:
            fp = resumes.fingerprint(resumes.current(self.d))[:10] or "未找到"
        except Exception as e:
            messagebox.showerror("读取失败", describe(e), parent=w)
            w.destroy()
            return
        ttk.Label(
            p, text=f"现用文件   简历.pdf      版本   {fp}", foreground="#075b53"
        ).pack(anchor="w")
        ttk.Label(
            p,
            text="切换只影响投递台自己的简历副本。旧文件会保存在运行记录内。不会改动你选取的文件或此前已投记录。",
            wraplength=630,
        ).pack(anchor="w", pady=(6, 14))
        selected = None
        info = ttk.Label(p, text="尚未选取新版本。", wraplength=620)

        def choose(source=None):
            nonlocal selected
            if not source:
                source = filedialog.askopenfilename(
                    parent=w,
                    title="选取要使用的简历",
                    filetypes=[("PDF 简历", "*.pdf")],
                )
            if not source:
                return
            try:
                selected = resumes.prepare(self.d, source)
            except Exception as e:
                selected = None
                info.configure(text="请重新选取新版本。")
                commit.configure(state="disabled")
                view.configure(state="disabled")
                messagebox.showerror("无法切换", describe(e), parent=w)
                return
            info.configure(
                text=f"{selected.source.name}     {selected.pages} 页     版本 {selected.digest[:10]}\n"
                + (
                    "首页已找到设置中的姓名，请核对其余信息。"
                    if selected.name_seen
                    else "未从首页读到设置中的姓名。请打开 PDF 确认文件属于本人。"
                )
            )
            view.configure(state="normal")
            commit.configure(state="normal")

        def save():
            if not selected or not messagebox.askyesno(
                "确认切换",
                "请确认已核对所选 PDF 及申请人。切换后将暂停新投递，并把待发草稿转入待勘误。",
                parent=w,
            ):
                return
            try:
                n, old = resumes.switch(self.d, selected)
            except Exception as e:
                self.refresh()
                messagebox.showerror(
                    "请检查简历",
                    describe(e) + "。请核对当前 PDF 和暂停状态。",
                    parent=w,
                )
                return
            w.destroy()
            self.refresh()
            messagebox.showinfo(
                "切换完成",
                f"已暂停投递，{n} 份待发转入待勘误。请核对正文和简历，再决定是否解除暂停。"
                + ("\n原件已保存到“运行记录/简历留档”。" if old else ""),
            )

        buttons = line(p)
        btn(buttons, "选择本机 PDF", choose)
        alternative = self.root / "可选简历" / "仅修正两处笔误.pdf"
        if alternative.is_file():
            btn(buttons, "选择校对副本", lambda: choose(alternative))
        archive = self.d.data / "简历留档"
        if archive.is_dir():
            btn(buttons, "打开本机留档", lambda: os.startfile(archive))
        info.pack(anchor="w", pady=(5, 10))
        ttk.Label(
            p,
            text="更换后新投递将暂停，待发记录转入待勘误。正文中的经历仍按当前写信资料生成，若经历有变，请同时修改写信偏好。",
            foreground="#984c18",
            wraplength=622,
        ).pack(anchor="w")
        actions = line(p)
        view = btn(actions, "打开所选 PDF", lambda: os.startfile(selected.source))
        commit = btn(actions, "确认使用此版本", save, "Go.TButton")
        view.configure(state="disabled")
        commit.configure(state="disabled")
        btn(actions, "取消", w.destroy)

    def queue_plan(self):
        w = tk.Toplevel(self.w)
        w.title("投递预演  |  北京时间")
        size(w, 1050, 585)
        pane = ttk.Frame(w, padding=16)
        pane.pack(fill="both", expand=True)
        bar = line(pane)
        header = ttk.Label(bar, foreground="#075b53")
        header.pack(side="left", padx=(0, 16))
        hint = ttk.Label(pane, foreground="#805019", wraplength=880)
        hint.pack(anchor="w", pady=(9, 3))
        ttk.Label(
            pane,
            text="按投递偏好和截止时间排序。假设登录、网络、历史去重均正常，每分钟一封。预演本身不会发信。",
            wraplength=890,
        ).pack(anchor="w", pady=(0, 8))
        detail = ttk.Label(pane, wraplength=890, foreground="#075b53")
        detail.pack(side="bottom", anchor="w", pady=(6, 0))
        rows = table(
            pane,
            {
                "序号": 50,
                "最早时段": 132,
                "类别": 62,
                "编号": 56,
                "投递岗位": 310,
                "截止时间": 150,
                "说明": 235,
            },
        )

        def explain(event=None):
            selected = rows.selection()
            if selected:
                r = rows.item(selected[0], "values")
                detail.config(text=f"#{r[3]}  {r[4]}　·　{r[6]}")

        def open_job(event=None):
            selected = rows.selection()
            if selected:
                self.edit(int(selected[0]))

        def refresh():
            try:
                t = now()
                c = config(self.root)
                items = planner.estimate(self.d, c, t)
                prior = rows.selection()
                rows.delete(*rows.get_children())
                seq = 0
                for r in items:
                    seq += int(bool(r.when))
                    rows.insert(
                        "",
                        "end",
                        iid=str(r.id),
                        values=(
                            seq if r.when else "—",
                            r.when.strftime("%m-%d %H:%M") if r.when else "无可用时段",
                            r.priority,
                            r.id,
                            r.role,
                            r.cutoff,
                            r.note,
                        ),
                        tags=("待发" if r.when else "待勘误",),
                    )
                header.config(
                    text=f"待发 {len(items)}   /   可排入 {seq}   /   需核对 {len(items) - seq}"
                )
                hint.config(text=planner.summary(self.d, c, t))
                detail.config(
                    text="双击一条记录可核对原始岗位与邮件。"
                    if items
                    else "暂无待发申请。先采集岗位或将核对过的申请加入待发。"
                )
                if prior and rows.exists(prior[0]):
                    rows.selection_set(prior[0])
                    rows.see(prior[0])
            except Exception as exc:
                messagebox.showerror("预演未完成", describe(exc), parent=w)

        rows.bind("<<TreeviewSelect>>", explain)
        rows.bind("<Double-1>", open_job)
        rows.bind("<Return>", open_job)
        btn(bar, "刷新预演", refresh, "Go.TButton")
        btn(bar, "核对选中申请", open_job)
        btn(bar, "关闭", w.destroy)
        refresh()
        return w

    def channel_progress(self):
        w = tk.Toplevel(self.w)
        w.title("各来源进度")
        size(w, 1020, 635)
        frame = ttk.Frame(w, padding=14)
        frame.pack(fill="both", expand=True)
        action = line(frame)
        title = ttk.Label(action, text="", foreground="#095c52")
        title.pack(side="left", padx=(0, 18))

        def issues():
            w.destroy()
            self.home.navigate(5)

        btn(action, "查看采集异常", issues)
        btn(action, "来源管理", lambda: (w.destroy(), self.home.run("来源管理")))
        btn(action, "立即检查所有来源", lambda: self.work("collect"))
        hint = ttk.Label(
            frame,
            wraplength=910,
            text="每 3 秒刷新。新增指新入台账的记录，含需核对的岗位。缓存、相同原文和不符合关键词的内容不会增加数量。时间按北京当地时间显示。",
        )
        hint.pack(anchor="w", pady=(2, 5))
        overview = table(
            frame,
            {
                "来源": 242,
                "类型": 60,
                "状态": 90,
                "本次新增": 75,
                "累计新增": 75,
                "连续异常": 75,
                "本次开始": 118,
                "最近成功": 118,
            },
        )

        def display(value):
            return value[5:16].replace("T", " ") if value else "—"

        timer = None

        def stop_poll(e):
            if e.widget == w and timer:
                w.after_cancel(timer)

        w.bind("<Destroy>", stop_poll, add="+")

        def refresh_watch():
            nonlocal timer
            current = self.root
            try:
                entries = list(source_watch.rows(self.d, config(current), now()))
            except Exception as e:
                title.configure(text=describe(e))
                timer = w.after(3000, refresh_watch)
                return
            okay = sum(r["status"] == "正常" for r in entries)
            paused = sum(r["status"] == "已停用" for r in entries)
            title.configure(
                text=f"网页与订阅    {okay} / {len(entries) - paused} 正常"
                + (f" · {paused} 停用" if paused else "")
            )
            old = overview.selection()
            offset = overview.yview()
            overview.delete(*overview.get_children())
            for i, r in enumerate(entries):
                state = r["status"]
                tag = (
                    "正常"
                    if state == "正常"
                    else "备选"
                    if state in ("检查中", "尚未检查", "已停用")
                    else "需核实"
                    if r["streak"] > 1
                    else "待勘误"
                )
                overview.insert(
                    "",
                    "end",
                    iid=str(i),
                    tags=(tag,),
                    values=(
                        r["name"],
                        r["mode"],
                        state,
                        r["added"],
                        r["total"],
                        r["streak"],
                        display(r["started"]),
                        display(r["success"]),
                    ),
                )
            if old and overview.exists(old[0]):
                overview.selection_set(old[0])
            if offset:
                overview.yview_moveto(offset[0])
            timer = w.after(3000, refresh_watch)

        refresh_watch()

    def channels(self):
        c = config(self.root)
        p = self.pages[3]
        bar = ttk.Frame(p)
        bar.pack(side="bottom", fill="x", pady=4)
        ttk.Label(
            p,
            text="每行一个 HTTPS 公众号订阅源（RSS / Atom）或文章链接。普通公众号主页无法直接列出全部历史推文。",
        ).pack(anchor="w")
        urls = box(p, 2)
        urls.insert(
            "1.0",
            "\n".join(
                s["mode"] + " " + s["url"]
                for s in c["来源"]
                if s["mode"] in ("订阅", "文章") and s.get("simple")
            ),
        )
        ttk.Label(
            p,
            text="写法为「订阅 https://…」或「文章 https://…」。另保留完整设置中的高校招聘列表及自定义源。",
        ).pack(anchor="w", pady=6)
        row = line(p)
        ttk.Label(row, text="群消息导出目录   ").pack(side="left")
        folder = ttk.Entry(row)
        folder.insert(0, c["群聊导出目录"])
        folder.pack(side="left", fill="x", expand=True, padx=4)

        def browse():
            x = filedialog.askdirectory()
            if x:
                folder.delete(0, "end")
                folder.insert(0, x)

        btn(row, "选择目录", browse)
        ttk.Label(
            p,
            text="微信渠道选填，每行一个完整标题。请只填写有权处理的招聘来源。通知或窗口未显示的内容可能漏收。",
        ).pack(anchor="w", pady=6)
        both = line(p, "both", True)
        both.columnconfigure(0, weight=1, uniform="channels")
        both.columnconfigure(1, weight=1, uniform="channels")
        both.rowconfigure(0, weight=1)
        left, right = ttk.Frame(both), ttk.Frame(both)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        use_notices = tk.BooleanVar(value=c["读取系统通知"])
        use_windows = tk.BooleanVar(value=c["独立群窗口"])
        ttk.Checkbutton(
            left, text="读取这些微信系统通知 · 群聊或公众号", variable=use_notices
        ).pack(anchor="w", pady=(0, 5))
        ttk.Checkbutton(
            right, text="读取这些独立群窗口的可见文字 · 试验性", variable=use_windows
        ).pack(anchor="w", pady=(0, 5))
        groups = box(left, 2)
        groups.insert("1.0", "\n".join(c["微信通知名单"]))
        names = box(right, 2)
        names.insert("1.0", "\n".join(c["独立群窗口名单"]))

        def save():
            c = config(self.root)
            try:
                c["来源"] = catalog.text_sources(c, urls.get("1.0", "end"))
            except ValueError as e:
                messagebox.showerror("来源格式", str(e))
                return
            c["群聊导出目录"] = folder.get().strip()
            c["微信通知名单"] = [
                l.strip() for l in groups.get("1.0", "end").splitlines() if l.strip()
            ]
            c["读取系统通知"] = use_notices.get()
            c["独立群窗口名单"] = [
                s.strip() for s in names.get("1.0", "end").splitlines() if s.strip()
            ]
            c["独立群窗口"] = use_windows.get()
            self.save_config(c)

        def allow():
            try:
                asyncio.run(windows_io.notices([], True))
                messagebox.showinfo(
                    "通知", "已允许读取系统通知，仅处理名单中的微信消息。"
                )
            except Exception as e:
                messagebox.showerror("通知不可用", describe(e))

        btn(bar, "保存采集渠道", save, "Go.TButton")
        btn(bar, "来源管理", lambda: self.home.run("来源管理"))
        btn(bar, "各来源进度", self.channel_progress)
        btn(bar, "检查系统通知权限", allow)
        btn(
            bar,
            "完整文字放行规则",
            lambda: routing_ui.editor(self, btn, line, box, size),
        )


if __name__ == "__main__":
    try:
        if "--ai-doctor" in sys.argv or "--ai-codex-check" in sys.argv:
            from assistant_service import diagnostic

            diagnostic(BASE, connection=sys.argv[1:] == ["--ai-codex-check"])
        elif sys.argv[1:] == ["--wechat-only"]:
            # Optional single tick. Needs a locally approved, enabled roster and
            # a due slot, and cannot reach the inbox / SMTP / web / AI lanes.
            execute("watch_auto")
        elif "--once" in sys.argv:
            execute("tick")
        elif "--doctor" in sys.argv:
            current = Desk(BASE)
            try:
                status.save(current, config(BASE), BASE / "运行检查.txt")
            finally:
                current.close()
        elif "--collect" in sys.argv:
            execute("collect")
        elif "--check" in sys.argv:
            execute("mail")
        elif "--self-test" in sys.argv:
            from selftest import verify

            verify(BASE)
        else:
            tray = "--tray" in sys.argv
            modern = "--classic" not in sys.argv
            with local_launch.WindowGuard(BASE) as session:
                if not session.first:
                    if not tray:
                        session.show()
                else:
                    ctypes.windll.user32.SetProcessDPIAware()
                    w = tk.Tk()
                    if modern:
                        w.withdraw()
                    app = App(w)
                    if not modern or not studio_host.start(app, tray=tray):
                        w.deiconify()
                    session.watch(app)
                    w.mainloop()
    except Exception as exc:
        if len(sys.argv) > 1:
            (BASE / "最近错误.txt").write_text(
                stamp() + " " + describe(exc), encoding="utf8"
            )
        else:
            messagebox.showerror("无法打开投递台", describe(exc))
        sys.exit(1)
