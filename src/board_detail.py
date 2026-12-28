"""工作台钻取、原文导航和口径说明。不会在渲染时访问任何网站。"""

import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

import board
import review_chain
from desk_art import BLUE, INK, LINE, MINT, MUTED, ORANGE, RED, TEXT, WHITE, Panel
from public_urls import public_link


def can_open(ch):
    return bool(ch.web and ch.kind != "订阅" and public_link(ch.url))


def go(url, parent, known=False):
    if not public_link(url):
        messagebox.showinfo(
            "没有直接跳转地址",
            "此条记录可能来自群聊、文件或私有订阅。请打开记录检查原始内容。",
            parent=parent,
        )
        return
    if not known and not messagebox.askyesno(
        "前往招聘原文",
        "即将使用默认浏览器打开外部页面，请核对域名。\n\n" + url[:380],
        parent=parent,
    ):
        return
    try:
        if not webbrowser.open(url, new=2):
            raise OSError("请检查默认浏览器")
    except Exception:
        messagebox.showerror(
            "打开失败", "请检查默认浏览器设置，然后使用来源地址访问。", parent=parent
        )


def open_channel(home, ch):
    if can_open(ch):
        return go(ch.url, home.app.w, True)


def setup(root):
    s = ttk.Style(root)
    s.configure(
        "Sheet.Treeview",
        rowheight=39,
        font=("Microsoft YaHei UI", -14),
        background=WHITE,
        fieldbackground=WHITE,
        foreground=TEXT,
        borderwidth=0,
    )
    s.configure(
        "Sheet.Treeview.Heading",
        padding=(6, 9),
        background="#E6EEF4",
        foreground=INK,
        font=("Microsoft YaHei UI", -13, "bold"),
        borderwidth=0,
    )
    s.map(
        "Sheet.Treeview",
        background=[("selected", "#D8F1EB")],
        foreground=[("selected", "#095C50")],
    )


class Detail(tk.Toplevel):
    def __init__(self, home, target, title, w=1080, h=665):
        super().__init__(home.app.w)
        self.home = home
        self.app = home.app
        self.target = target
        self.title("工作台  /  " + title)
        self.geometry(
            f"{min(w, self.winfo_screenwidth() - 50)}x{min(h, self.winfo_screenheight() - 100)}"
        )
        self.minsize(
            min(850, self.winfo_screenwidth() - 60),
            min(445, self.winfo_screenheight() - 110),
        )
        self.configure(bg="#F3F6F9")
        self.heading = tk.Frame(self, bg="#112D42", padx=22, pady=14)
        self.heading.pack(fill="x")
        self.cap = tk.Label(
            self.heading,
            text=title,
            bg="#112D42",
            fg=WHITE,
            font=("Microsoft YaHei UI", -20, "bold"),
        )
        self.cap.pack(side="left")
        self.metric = tk.Label(
            self.heading, bg="#112D42", fg="#8DE2CD", font=("Microsoft YaHei UI", -14)
        )
        self.metric.pack(side="right")
        pane = self.pane = ttk.Frame(self, padding=(19, 13, 19, 15))
        pane.pack(fill="both", expand=True)
        self.tools = ttk.Frame(pane)
        self.tools.pack(fill="x", pady=(0, 9))
        self.summary = ttk.Label(
            pane,
            text="",
            foreground=MUTED,
            font=("Microsoft YaHei UI", -13),
            wraplength=w - 60,
        )
        self.summary.pack(fill="x", pady=(0, 10))
        self.summary.bind(
            "<Configure>",
            lambda e: (
                self.summary.configure(wraplength=max(180, e.width - 5))
                if int(self.summary.cget("wraplength")) != max(180, e.width - 5)
                else None
            ),
        )
        self.tip = ttk.Label(
            pane,
            text="",
            foreground="#096757",
            font=("Microsoft YaHei UI", -13),
            wraplength=w - 60,
        )
        self.tip.pack(side="bottom", fill="x", pady=(10, 0))
        self.tip.bind(
            "<Configure>",
            lambda e: (
                self.tip.configure(wraplength=max(180, e.width - 5))
                if int(self.tip.cget("wraplength")) != max(180, e.width - 5)
                else None
            ),
        )
        self.bind("<Escape>", lambda _: self.destroy())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Destroy>", self.on_close, add="+")
        self.bind("<F5>", lambda _: self.home.refresh())
        setup(self)

    def on_close(self, e):
        if e.widget == self and self.home.popup is self:
            self.home.popup = None

    def button(self, title, fn, strong=False):
        b = ttk.Button(
            self.tools,
            text=title,
            command=fn,
            width=-4,
            style="Go.TButton" if strong else "TButton",
        )
        b.pack(side="left", padx=(0, 8))
        return b

    def table(self, columns):
        f = ttk.Frame(self.pane)
        f.pack(fill="both", expand=True)
        f.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        t = self.tableview = ttk.Treeview(
            f,
            show="headings",
            columns=list(columns),
            selectmode="browse",
            style="Sheet.Treeview",
        )
        for k, width in columns.items():
            t.heading(k, text=k, anchor="w")
            t.column(
                k,
                width=width,
                minwidth=width if width < 150 else max(135, width - 100),
                stretch=width >= 150,
                anchor="w",
            )
        vert = ttk.Scrollbar(f, command=t.yview)
        hor = ttk.Scrollbar(f, orient="horizontal", command=t.xview)
        t.configure(yscrollcommand=vert.set, xscrollcommand=hor.set)
        t.grid(row=0, column=0, sticky="nsew")
        vert.grid(row=0, column=1, sticky="ns")
        hor.grid(row=1, column=0, sticky="ew")
        for tag, color in [
            ("常规", TEXT),
            ("可投", MINT),
            ("注意", ORANGE),
            ("紧急", RED),
            ("次要", MUTED),
        ]:
            t.tag_configure(tag, foreground=color)
        t.tag_configure("even", background="#F8FAFC")
        t.bind("<Double-1>", lambda e: self.open_row() if t.identify_row(e.y) else None)
        t.bind("<Return>", lambda _: self.open_row())
        t.bind("<<TreeviewSelect>>", lambda _: self.describe())
        return t

    def fill(self, items):
        t = self.tableview
        prior = t.selection()
        y = t.yview()
        old = t.get_children()
        t.delete(*old)
        first = None
        for i, (uid, values, style) in enumerate(items):
            row = t.insert(
                "",
                "end",
                iid=str(uid),
                values=values,
                tags=(style, "even" if i % 2 else "odd"),
            )
            if first is None:
                first = row
        if first:
            if prior and t.exists(prior[0]):
                t.selection_set(prior[0])
                t.focus(prior[0])
                if y:
                    t.yview_moveto(y[0])
            else:
                t.selection_set(first)
                t.focus(first)
                t.see(first)
        else:
            self.tip.config(text="这里还没有对应记录。可以返回首页或切换筛选范围。")
        self.describe()

    def selected(self):
        selected = self.tableview.selection()
        return selected[0] if selected else None

    def describe(self):
        pass


class Jobs(Detail):
    def __init__(self, home, target):
        kind, value = target.split("/", 1)
        self.kind = kind
        self.value = value
        self.chid = value if kind in ("来源", "本轮", "新增", "勘误", "优先") else ""
        ch = home.model.channels.get(self.chid)
        self.heading0 = ch.name if ch else value.replace("分类/", "")
        if kind == "岗" and value in ("新增", "已投"):
            self.heading0 = home.model.title + value
        if kind == "日":
            self.heading0 = value + " 的岗位"
        if kind == "批次":
            r = home.app.d.q(
                "select channel,started from scan_batches where batch=?", (value,)
            ).fetchone()
            current = home.model.channels.get(r["channel"]) if r else None
            self.heading0 = (
                (current.name if current else "本次检查")
                + "   /   "
                + (r["started"][5:16].replace("T", " ") if r else "")
                + " 新增"
            )
            self.parent_channel = r["channel"] if r else ""
        super().__init__(home, target, self.heading0)
        scopes = [
            "全部入库",
            "本轮新增",
            home.model.title + "新增",
            "优先新增",
            "待勘误",
            "待投递",
            home.model.title + "已投",
        ]
        self.scope = ttk.Combobox(self.tools, state="readonly", values=scopes, width=11)
        if self.chid:
            self.scope.pack(side="left", padx=(0, 10))
            self.scope.current(
                {"来源": 0, "本轮": 1, "新增": 2, "优先": 3, "勘误": 4}[kind]
            )
            self.scope.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        self.search = ttk.Entry(self.tools, width=18)
        self.search.pack(side="left", padx=(0, 7))
        self.search.bind("<Return>", lambda _: self.refresh())
        self.button("搜索", self.refresh)
        self.button("清空", self.clear)
        self.button("查看并核对", self.open_row, True)
        self.batch = self.button("连续勘误", self.chain)
        self.original = self.button("招聘原文 ↗", self.open_source)
        if ch and can_open(ch):
            self.button("渠道首页 ↗", self.channel_link)
        self.compare = self.button("同邮箱", self.same_address)
        if kind == "批次" and self.parent_channel:
            self.button("返回历史", lambda: home.run("采集历史/" + self.parent_channel))
        self.table(
            {
                "编号": 59,
                "处理方式": 104,
                "优先级": 70,
                "岗位": 266,
                "首次入库": 115,
                "截止时间": 153,
                "采集来源": 199,
            }
        )
        self.refresh()

    def clear(self):
        self.search.delete(0, "end")
        self.refresh()

    def channel_link(self):
        r = self.home.model.channels.get(self.chid)
        if r:
            open_channel(self.home, r)

    def dataset(self, b):
        if self.chid:
            ch = b.channels.get(self.chid)
            if not ch:
                return []
            return (
                ch.total,
                ch.latest,
                ch.added,
                ch.priority,
                ch.check,
                ch.ready,
                ch.sent,
            )[self.scope.current()]
        if self.kind == "批次":
            return [
                k
                for k, v in b.jobs.items()
                if v["batch"] == self.value
                and v["initial"] not in board.SKIP
                and v["state"] != "重复"
            ]
        if self.kind == "日":
            return [
                k
                for k, v in b.jobs.items()
                if v["arrived"][:10] == self.value
                and v["initial"] not in board.SKIP
                and v["state"] != "重复"
            ]
        return b.segments[self.value]

    def current(self):
        uid = self.selected()
        return self.home.model.jobs.get(int(uid)) if uid else None

    def refresh(self):
        b = self.home.model
        ids = self.dataset(b)
        text = self.search.get().strip().casefold()
        view = []
        for i in ids:
            j = b.jobs[i]
            ch = b.channels[j["channel"]]
            line = (
                i,
                j["lane"],
                "优先" if j["priority"] else "一般",
                j["role"],
                j["arrived"][5:16].replace("T", " "),
                j["due"] or "—",
                ch.name,
            )
            if text:
                if text.startswith("#"):
                    if text[1:] != str(i):
                        continue
                elif not any(text in str(v).casefold() for v in (*line, j["reason"])):
                    continue
            tag = {
                "待发": "可投",
                "待核实": "紧急",
                "待勘误": "注意",
                "备选": "次要",
                "排除": "次要",
            }.get(j["state"], "常规")
            view.append((i, line, tag))
        self.metric.configure(text=f"显示 {len(view)} / {len(ids)} 个岗位")
        if self.chid and self.chid in b.channels:
            ch = b.channels[self.chid]
            at = ch.at[:16].replace("T", " ") or "尚无记录"
            self.summary.config(
                text=f"{ch.kind}   ·   {ch.status}   ·   上次检查 {at}    |    {b.title}新增 {ch.count_label}，其中优先 {len(ch.priority)}    |    当前待勘误 {len(ch.check)}，待发 {len(ch.ready)}"
            )
        else:
            self.summary.config(
                text="双击打开原始 JD、邮件和附件名称。可按岗位、来源、备注或 #编号 搜索。统计按北京时间。"
            )
        self.fill(view)

    def describe(self):
        j = self.current()
        self.compare.configure(
            state="normal"
            if j and j["primary"] in self.home.model.contacts
            else "disabled"
        )
        self.original.configure(
            state="normal" if j and public_link(j["src"]) else "disabled"
        )
        if j:
            why = j["reason"] or j["state"]
            self.tip.config(
                text=("#" + str(j["id"]) + "   " + j["role"] + "   ·   " + why)[:185]
            )

    def open_row(self):
        j = self.current()
        if j:
            self.app.edit(j["id"])

    def same_address(self):
        j = self.current()
        if j:
            self.home.run("同邮箱/" + str(j["id"]))

    def open_source(self):
        j = self.current()
        if j:
            go(j["src"], self)

    def chain(self):
        ids = [
            int(i)
            for i in self.tableview.get_children()
            if self.home.model.jobs[int(i)]["state"] == "待勘误"
        ]
        if not ids:
            messagebox.showinfo("连续勘误", "当前列表里没有待勘误记录。", parent=self)
            return
        review_chain.Chain(self, ids).open()


class Channels(Detail):
    def __init__(self, home, which):
        super().__init__(home, which, "渠道明细", 1160, 720)
        self.group = ttk.Combobox(
            self.tools,
            width=12,
            state="readonly",
            values=["全部", "网页", "微信与补充", "需留意"],
        )
        self.group.pack(side="left", padx=(0, 9))
        self.group.set(home.channel_group)
        self.group.bind("<<ComboboxSelected>>", lambda _: self.refresh())
        self.sort = "新增"
        self.button("查看岗位", self.open_row, True)
        self.button("查看本轮", lambda: self.drill("本轮/"))
        self.button("当前待勘误", lambda: self.drill("勘误/"))
        self.website = self.button("打开原站 ↗", self.open_source)
        self.button("来源管理", self.manage)
        self.button("群聊与订阅", lambda: self.route("页/3"))
        w = self.table(
            {
                "渠道": 225,
                "类型": 78,
                "状态": 90,
                "本轮新增": 90,
                home.model.title + "新增": 104,
                "优先新增": 89,
                "待勘误": 85,
                "待发": 65,
                "累计": 74,
                "最近成功": 126,
            }
        )
        for caption, sort in (
            ("本轮新增", "本轮"),
            (home.model.title + "新增", "新增"),
            ("优先新增", "优先岗"),
            ("待勘误", "待处理"),
        ):
            w.heading(caption, command=lambda s=sort: self.order(s))
        self.refresh()

    def order(self, sort):
        self.sort = sort
        self.refresh()

    def current(self):
        return self.home.model.channels.get(self.selected())

    def refresh(self):
        b = self.home.model
        channels = b.channels_for(self.sort, self.group.get())
        self.metric.config(
            text=f"启用网站与订阅 {len(b.online)} 个   ·   {b.total_ok} 正常"
            + (f"   ·   {b.disabled} 停用" if b.disabled else "")
        )
        self.summary.config(
            text="双击看该渠道岗位，可点数字列名排序。优先新增包含本期优先方向岗位，待勘误和待发是全部当前值。横杠表示无检查记录。"
        )
        view = []
        for ch in channels:
            line = (
                ch.name,
                ch.kind,
                ch.status,
                ch.latest_label,
                ch.count_label,
                len(ch.priority) if ch.scanned or ch.added else "—",
                len(ch.check),
                len(ch.ready),
                len(ch.total),
                ch.success[5:16].replace("T", " ") if ch.success else "—",
            )
            view.append(
                (
                    ch.uid,
                    line,
                    "紧急"
                    if ch.attention
                    else "可投"
                    if ch.status == "正常"
                    else "常规",
                )
            )
        self.fill(view)

    def describe(self):
        ch = self.current()
        self.website.configure(state="normal" if ch and can_open(ch) else "disabled")
        if ch:
            self.tip.config(
                text=ch.name
                + "   ·   "
                + (
                    f"本轮处理 {ch.processed} 篇，原始入库 {ch.count} 条，采集异常 {ch.errors} 项。统计已剔除重复和历史群消息。"
                    if ch.web and ch.at
                    else "只显示已接入或有台账记录的数据。"
                )
            )

    def drill(self, prefix):
        ch = self.current()
        if ch:
            self.home.run(prefix + ch.uid)

    def route(self, target):
        self.destroy()
        self.home.run(target)

    def open_row(self):
        self.drill("来源/")

    def open_source(self):
        ch = self.current()
        if ch:
            open_channel(self.home, ch)

    def manage(self):
        ch = self.current()
        self.route("来源管理" + ("/" + ch.uid if ch and ch.web else ""))


class Actions(Detail):
    def __init__(self, home, target):
        super().__init__(home, target, "助理待办", 970, 635)
        self.button("处理选中项", self.open_row, True)
        self.button("刷新待办", home.refresh)
        self.button("查看日报", self.app.digest)
        self.table(
            {"顺序": 65, "类别": 71, "要做的事": 225, "涉及数量": 91, "处理建议": 420}
        )
        self.summary.config(
            text="面试、退信和投递结果不确定的申请排在前面。一份申请可能同时需要多项核对，数量无需相加。"
        )
        self.refresh()

    def refresh(self):
        b = self.home.model
        self.metric.config(text=f"共 {len(b.actions)} 类操作")
        self.mapping = {}
        items = []
        for i, a in enumerate(b.actions, 1):
            k = a.target + "|" + a.title
            self.mapping[k] = a.target
            items.append(
                (
                    k,
                    (
                        f"{i:02}",
                        a.level,
                        a.title,
                        a.amount if a.amount is not None else "—",
                        a.detail,
                    ),
                    {"急": "紧急", "设置": "注意"}.get(a.level, "常规"),
                )
            )
        self.fill(items)
        self.tip.config(text="双击记录前往对应岗位、回信或设置。")

    def open_row(self):
        target = self.mapping.get(self.selected())
        if target:
            self.destroy()
            self.home.run(target)


class Alerts(Detail):
    def __init__(self, home, target):
        self.scope = target.split("/", 1)[1]
        super().__init__(home, target, "回信 · " + self.scope)
        self.button("定位原申请", self.open_row, True)
        self.button("核对归属", self.relink)
        self.button("添加跟进", self.follow)
        self.button("跟进日程", lambda: self.home.run("跟进/进行中"))
        self.button("已转达或处理", self.done)
        self.button("核实后通知", self.remind)
        self.button("全部回信", self.open_tab)
        self.button("刷新", home.refresh)
        self.table(
            {
                "优先处理": 176,
                "申请": 73,
                "投递岗位": 310,
                "来信时间": 155,
                "发现时间": 156,
                "助理提醒": 116,
            }
        )
        self.summary.config(
            text="时间为北京时间。仅根据邮件头分类，具体安排请登录邮箱查看原信。标记处理只改本机台账。"
        )
        self.refresh()

    def refresh(self):
        b = self.home.model
        ids = b.replies[self.scope]
        self.metric.config(text=f"共 {len(ids)} 条线索")
        result = []
        for uid in ids:
            a = b.alerts[uid]
            line = (
                a["kind"],
                ("#" + str(a["job_id"])) if a["job_id"] else "—",
                a["role"] or "待匹配",
                a["mail_date"] or "未提供",
                a["created"][:16].replace("T", " "),
                a["state"],
            )
            tag = (
                "紧急"
                if "面试" in a["kind"] or "退信" in a["kind"]
                else "次要"
                if "自动" in a["kind"]
                else "常规"
            )
            result.append((uid, line, tag))
        self.fill(result)

    def describe(self):
        a = self.home.model.alerts.get(self.selected())
        if a:
            self.tip.config(
                text=(a["role"] or "尚无唯一匹配的本地申请")
                + "   ·   "
                + (a["match_type"] or "暂无匹配依据")
            )

    def relink(self):
        from reply_match_ui import Relink

        if self.selected():
            return Relink(self.app, self.selected())

    def remind(self):
        from reply_match_ui import remind

        return remind(self.app, self.selected(), self)

    def follow(self):
        from follow_ui import editor

        if self.selected():
            return editor(self.app, parent=self, reply_uid=self.selected())

    def done(self):
        uid = self.selected()
        if not uid:
            return
        if messagebox.askyesno(
            "标记处理",
            "确认这条回信已经转达或处理？标记后不再发送这条提醒。",
            parent=self,
        ):
            self.app.d.q("update alerts set state='已处理' where uid=?", (uid,))
            self.app.refresh()

    def open_row(self):
        a = self.home.model.alerts.get(self.selected())
        if a and a["job_id"]:
            self.app.edit(a["job_id"], a["match_type"] or "历史记录")
        else:
            self.open_tab()

    def open_tab(self):
        uid = self.selected()
        self.destroy()
        self.home.navigate(1)
        if uid and self.app.alerts.exists(uid):
            self.app.alerts.selection_set(uid)
            self.app.alerts.see(uid)


class Definitions(Detail):
    def __init__(self, home, target):
        super().__init__(home, target, "工作台统计口径", 925, 675)
        self.button("返回工作台", self.destroy, True)
        self.button("渠道明细", lambda: home.run("渠道"))
        self.summary.config(
            text="数据来自本机 SQLite 台账。首次使用的空白记录不会被填充为示例数据。"
        )
        scroll = ttk.Scrollbar(self.pane)
        scroll.pack(side="right", fill="y")
        text = tk.Text(
            self.pane,
            bg=WHITE,
            fg=TEXT,
            padx=19,
            pady=15,
            spacing2=4,
            spacing3=10,
            wrap="word",
            font=("Microsoft YaHei UI", -14),
            borderwidth=0,
            yscrollcommand=scroll.set,
        )
        text.pack(fill="both", expand=True)
        scroll.config(command=text.yview)
        text.tag_configure(
            "heading", font=("Microsoft YaHei UI", -15, "bold"), foreground=MINT
        )
        for title, detail in board.HELP:
            text.insert("end", title + "   ", "heading")
            text.insert("end", detail + "\n")
        text.config(state="disabled")
        self.refresh()

    def refresh(self):
        b = self.home.model
        self.metric.config(text=f"{b.time.strftime('%Y-%m-%d %H:%M')}  北京时间")
        self.tip.config(
            text=f"当前区间 {b.since} ～ {b.day}   ·   渠道新增合计 {sum(len(x.added) for x in b.channels.values())}   ·   首页新增 {len(b.segments['新增'])}"
        )


class TrendPanel(Panel):
    def __init__(self, root, home):
        super().__init__(root)
        self.home = home
        self.metric = "new"

    def redraw(self):
        self.onresize = None
        b = self.home.model
        w, h = self.begin()
        if w < 260 or h < 100:
            return
        self.panel(0, 0, w, h, WHITE, LINE, 10)
        x, y = 48, 29
        lower = h - 40
        step = (w - x - 20) / 30
        k = self.metric
        color = {"new": MINT, "sent": BLUE, "reply": ORANGE}[k]
        top = max(2, max((counts[k] for counts in b.trend.values()), default=0))
        if top % 2:
            top += 1
        for n in (0, top // 2, top):
            yy = lower - (lower - y) * n / top
            self.rule(x, yy, w - 18, yy, LINE)
            self.text(x - 10, yy, n, 12, MUTED, False, "e", number=True)
        for i, (day, count) in enumerate(b.trend.items()):
            cx = x + (i + 0.5) * step
            v = count[k]
            active = v > 0 or (k == "new" and count["checked"])
            if not active:
                self.text(cx, lower - 8, "–", 12, "#ADBAC6", False, "center")
            else:
                height = v * (lower - y) / top
                if v:
                    self.panel(
                        cx - step * 0.27,
                        lower - height,
                        step * 0.54,
                        height,
                        color,
                        radius=3,
                    )
                self.text(
                    cx, lower - height - 10, v, 12, color, True, "center", number=True
                )
                if k == "new":
                    self.hit(
                        "day/" + day,
                        cx - step * 0.45,
                        12,
                        step * 0.9,
                        h - 35,
                        lambda s=day: self.home.run("日/" + s),
                        day + "  新增 " + str(v),
                    )
            if i % 5 == 0 or i == 29:
                self.text(
                    cx,
                    lower + 19,
                    day[5:].replace("-", "/"),
                    12,
                    MUTED,
                    False,
                    "center",
                    number=True,
                )
        self.end()


class Trends(Detail):
    def __init__(self, home, target):
        super().__init__(home, target, "近 30 天记录", 1110, 710)
        self.plot = TrendPanel(self.pane, home)
        for k, label in (
            ("new", "新增岗位"),
            ("sent", "已投申请"),
            ("reply", "发现回信"),
        ):
            self.button(label, lambda k=k: self.choose(k))
        self.button("查看当日新增", self.open_row, True)
        self.plot.config(height=216)
        self.plot.pack(fill="x", pady=(1, 12))
        self.table(
            {
                "日期": 154,
                "新增 JD": 150,
                "已投申请": 152,
                "发现回信": 160,
                "已完成网页批次": 208,
            }
        )
        self.refresh()

    def choose(self, k):
        self.plot.metric = k
        self.refresh()

    def refresh(self):
        b = self.home.model
        total = sum(r[self.plot.metric] for r in b.trend.values())
        name = {"new": "新增岗位", "sent": "已投申请", "reply": "发现回信"}[
            self.plot.metric
        ]
        self.metric.config(text=f"{name}   ·   合计 {total}")
        self.summary.config(
            text=name
            + "   /   含今天，按北京时间统计。无记录且无法确认当日覆盖时显示横杠。可点新增柱或双击下表查看当天的新增岗位。"
        )
        self.plot.redraw()
        self.fill(
            [
                (
                    day,
                    (
                        day,
                        r["new"] if r["new"] or r["checked"] else "—",
                        r["sent"] or "—",
                        r["reply"] or "—",
                        r["checked"] or "—",
                    ),
                    "可投" if r["new"] else "次要",
                )
                for day, r in reversed(list(b.trend.items()))
            ]
        )
        self.tip.config(
            text="已完成批次包含成功和部分异常，按来源分别计数。回信按程序发现日期计算。"
        )

    def open_row(self):
        if self.selected():
            self.home.run("日/" + self.selected())


def open_view(home, target):
    if target == "反馈":
        from outcome_ui import Feedback

        return Feedback(home, target)
    if target.startswith("跟进/"):
        from follow_ui import Schedule

        return Schedule(home, target)
    if target.startswith("采集历史/"):
        from source_manager import Timeline

        return Timeline(home, target)
    if target == "同邮箱" or target.startswith("同邮箱/"):
        from compare_ui import ContactView

        return ContactView(home, target)
    if target == "来源管理" or target.startswith("来源管理/"):
        from source_manager import Manager

        return Manager(home, target)
    if target == "任务":
        return Actions(home, target)
    if target == "渠道":
        return Channels(home, target)
    if target == "口径":
        return Definitions(home, target)
    if target == "趋势":
        return Trends(home, target)
    if target.startswith("信/"):
        return Alerts(home, target)
    return Jobs(home, target)
