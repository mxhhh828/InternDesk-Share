"""按渠道管理采集。站点开关与发信总开关独立，采集仍由 Desk 串行执行。"""

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText
from urllib.parse import urlsplit

import board_detail
import catalog
import picks
import source_watch
import web_limits
from desk import config, describe, now


class Manager(board_detail.Detail):
    def __init__(self, home, target):
        super().__init__(home, target, "来源管理", 1110, 710)
        self.one = self.button("检查本站", self.check, True)
        self.records = self.button("采集历史", self.history)
        self.toggle_btn = self.button("停用采集", self.toggle)
        self.alias = self.button("改名", self.rename)
        self.open_btn = self.button("原站 ↗", self.website)
        self.jobs = self.button("查看岗位", self.open_row)
        self.edit = self.button("跟踪链接", self.tracked)
        self.add = self.button("补齐预设", self.restore)
        self.button("群聊与订阅", lambda: self.route("页/3"))
        self.table(
            {
                "网站或订阅": 222,
                "类型": 65,
                "运行状态": 99,
                "本轮新增": 86,
                "待勘误": 75,
                "待发": 62,
                "异常项": 74,
                "最近成功": 119,
                "公开域名": 201,
            }
        )
        self.byuid = {}
        self.summary.configure(
            text="只检查选中站点不会刷新其他渠道的计时。停用会保留原有记录。双击查看岗位，公众号与群名单点「群聊与订阅」。"
        )
        self.refresh()
        uid = target.partition("/")[2]
        if uid and self.tableview.exists(uid):
            self.tableview.selection_set(uid)
            self.tableview.focus(uid)
            self.tableview.see(uid)
            self.describe()
        self.loop = self.after(3500, self.poll)

    def on_close(self, e):
        if e.widget == self and getattr(self, "loop", None):
            self.after_cancel(self.loop)
            self.loop = None
        super().on_close(e)

    def poll(self):
        self.loop = None
        try:
            if self.winfo_exists():
                self.refresh()
        except Exception as err:
            self.tip.configure(text=describe(err))
        finally:
            if self.winfo_exists():
                self.loop = self.after(3500, self.poll)

    def route(self, path):
        self.destroy()
        self.home.run(path)

    def refresh(self):
        c = config(self.app.root)
        health = list(source_watch.rows(self.app.d, c, now()))
        counts = {
            r["channel"]: r
            for r in self.app.d.q("""select s.channel, sum(j.state='待勘误') as held, sum(j.state='待发') as ready
              from job_sources s join jobs j on j.id=s.job_id where s.channel like 'web/%' group by s.channel""")
        }
        self.byuid = {}
        rows = []
        for src, r in zip(c["来源"], health):
            uid = catalog.channel(src)
            if uid in self.byuid:
                continue
            self.byuid[uid] = src
            state = r["status"]
            count = counts.get(uid, {"held": 0, "ready": 0})
            tag = (
                "次要"
                if state == "已停用"
                else "可投"
                if state == "正常"
                else "紧急"
                if r["errors"]
                else "常规"
            )
            host = urlsplit(src["url"]).hostname or ""
            values = (
                r["name"],
                r["mode"],
                state,
                r["added"] if r["started"] else "—",
                count["held"],
                count["ready"],
                r["errors"] if r["started"] else "—",
                r["success"][5:16].replace("T", " ") or "—",
                host,
            )
            rows.append((uid, values, tag))
        disabled = sum(not x.get("enabled", True) for x in self.byuid.values())
        activity = "采集进行中" if self.app.web_busy else "可以单独检查"
        self.metric.configure(
            text=f"{len(self.byuid) - disabled} 个启用   ·   {disabled} 个停用   ·   {activity}"
        )
        self.add.configure(state="normal" if catalog.missing(c) else "disabled")
        self.fill(rows)

    def describe(self):
        src = self.byuid.get(self.selected())
        enabled = src and src.get("enabled", True)
        cooling = web_limits.description(self.app.d, src["url"]) if src else ""
        for button, ok in [
            (self.toggle_btn, src),
            (self.records, src),
            (self.alias, src),
            (self.jobs, src),
            (self.one, enabled and not self.app.web_busy and not cooling),
            (
                self.open_btn,
                src and src["mode"] != "订阅" and board_detail.public_link(src["url"]),
            ),
            (self.edit, src and src["mode"] == "跟踪"),
        ]:
            button.configure(state="normal" if ok else "disabled")
        self.toggle_btn.configure(text="停用采集" if enabled else "启用采集")
        if src:
            self.tip.configure(
                text=catalog.describe(src)
                + ("  " + cooling if cooling else "")
                + ("  已停用，历史记录仍可查看。" if not enabled else "")
            )

    def current(self):
        uid = self.selected()
        c = config(self.app.root)
        src = catalog.entry(c, uid)
        if src != self.byuid.get(uid):
            self.refresh()
            raise ValueError("来源设置已经变化，请重新选择")
        return c, src

    def check(self):
        uid = self.selected()
        if not uid or self.app.web_busy:
            return
        c, src = self.current()
        if not src.get("enabled", True):
            return
        self.app.web("web_one/" + uid)
        self.refresh()

    def history(self):
        uid = self.selected()
        if uid:
            self.route("采集历史/" + uid)

    def open_row(self):
        uid = self.selected()
        if uid:
            self.home.refresh()
            self.route("来源/" + uid)

    def website(self):
        c, src = self.current()
        if src["mode"] != "订阅":
            board_detail.go(src["url"], self, known=True)

    def toggle(self):
        c, src = self.current()
        before = src.copy()
        turn_off = src.get("enabled", True)
        if turn_off and not messagebox.askyesno(
            "停用这一来源",
            "从下一轮起停止检查该来源，保留历史岗位。已有自动排队的申请在发信前会重新核对来源状态。人工放行和已在发送的申请不受影响。确认停用？",
            parent=self,
        ):
            return
        self.change(before, enabled=not turn_off)

    def change(self, before, **updates):
        c = config(self.app.root)
        item = catalog.entry(c, catalog.channel(before))
        if before != item:
            self.refresh()
            messagebox.showinfo(
                "请重新操作", "来源已在其他窗口修改，请重新核对。", parent=self
            )
            return False
        item.update(updates)
        if self.app.save_config(c, quiet=True):
            self.refresh()
            return True
        return False

    def rename(self):
        _, src = self.current()
        reply = simpledialog.askstring(
            "显示名称",
            "只改变台账显示名，留空恢复原名。限 26 字。",
            parent=self,
            initialvalue=src.get("alias", ""),
        )
        if reply is not None:
            self.change(src, alias=catalog.title(reply.strip()))

    def restore(self):
        c = config(self.app.root)
        items = catalog.missing(c)
        names = "、".join(source_watch.label(s, 1).split("  ", 1)[1] for s in items)
        if items and messagebox.askyesno(
            "添加缺少的内置来源",
            f"将补齐以下 {len(items)} 个来源，保留已有来源、设置及停用状态。\n\n{names}\n\n新增来源默认需人工核对。确认添加？",
            parent=self,
        ):
            c = config(self.app.root)
            for src in catalog.missing(c):
                c["来源"].append({**src, "trusted": False})
            self.app.save_config(c, quiet=True)
            self.refresh()

    def tracked(self):
        _, src = self.current()
        if src["mode"] != "跟踪":
            return
        w = tk.Toplevel(self)
        w.title("浙大就业网 · 选定岗位")
        w.geometry(
            f"{min(890, self.winfo_screenwidth() - 75)}x{min(475, self.winfo_screenheight() - 120)}"
        )
        w.transient(self)
        frame = ttk.Frame(w, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text="每行一个浙大就业网公开职位链接，最多 25 条。只读详情和同单位一层相关实习，不操作账号。",
            wraplength=730,
        ).pack(anchor="w", pady=(0, 10))
        bar = ttk.Frame(frame)
        bar.pack(side="bottom", fill="x", pady=(12, 0))
        text = ScrolledText(
            frame,
            font=("Consolas", 10),
            wrap="none",
            relief="flat",
            padx=8,
            pady=6,
            undo=True,
        )
        text.pack(fill="both", expand=True)
        text.insert("1.0", "\n".join(src["tracked"]))
        x = ttk.Scrollbar(frame, orient="horizontal", command=text.xview)
        text.configure(xscrollcommand=x.set)
        x.pack(fill="x")

        def update():
            lines = [
                ln.strip() for ln in text.get("1.0", "end").splitlines() if ln.strip()
            ]
            try:
                picks.validate({**src, "tracked": lines})
                if self.change(src, tracked=lines):
                    w.destroy()
            except ValueError as e:
                messagebox.showerror("未保存", str(e), parent=w)

        def open_link():
            link = text.get("insert linestart", "insert lineend").strip()
            if not picks.DETAIL.fullmatch(link):
                messagebox.showinfo(
                    "检查链接", "请把光标放在完整的公开职位链接所在行。", parent=w
                )
                return
            board_detail.go(link, w, known=True)

        def add_defaults():
            current = set(text.get("1.0", "end").splitlines())
            for link in picks.PICKS:
                if link not in current:
                    text.insert("end", "\n" + link)

        for caption, fn, style in [
            ("保存跟踪列表", update, "Go.TButton"),
            ("打开当前行 ↗", open_link, "TButton"),
            ("补齐内置链接", add_defaults, "TButton"),
            ("取消", w.destroy, "TButton"),
        ]:
            ttk.Button(bar, text=caption, command=fn, style=style).pack(
                side="left", padx=(0, 8)
            )
        w.bind("<Escape>", lambda _: w.destroy())
        text.focus_set()
        return w


class Timeline(board_detail.Detail):
    def __init__(self, home, target):
        self.uid = target.partition("/")[2]
        ch = home.model.channels.get(self.uid)
        super().__init__(
            home, target, "采集历史  /  " + (ch.name if ch else "已移除来源"), 1070, 660
        )
        self.button("返回管理", lambda: home.run("来源管理/" + self.uid))
        self.jobs = self.button("查看这批新增", self.open_row, True)
        self.button("刷新", home.refresh)
        self.button("查看异常", self.issues)
        self.rows = {}
        self.table(
            {
                "开始时间": 161,
                "状态": 93,
                "用时": 76,
                "查重项": 70,
                "缓存跳过": 84,
                "处理篇数": 81,
                "新增 JD": 79,
                "优先": 60,
                "待勘误": 74,
                "异常项": 76,
            }
        )
        self.summary.configure(
            text="本机最近 120 轮。查重项按内容或链接计，处理篇数按进入解析的正文计，一篇可拆出多个岗位。双击看当轮新增，待勘误显示当前值。"
        )
        self.refresh()

    def issues(self):
        self.destroy()
        self.home.navigate(5)

    def refresh(self):
        self.rows = {
            r["batch"]: r for r in source_watch.batches(self.app.d, self.uid, now())
        }
        rows = []
        for k, r in self.rows.items():
            secs = r["seconds"]
            elapsed = (
                "未结束"
                if not r["finished"]
                else f"{secs // 60}分{secs % 60}秒"
                if secs >= 60
                else f"{secs}秒"
                if secs
                else "<1秒"
            )
            cells = (
                r["started"][:19].replace("T", " "),
                r["status"],
                elapsed,
                r["examined"] if r["examined"] is not None else "—",
                r["cached"] if r["cached"] is not None else "—",
                r["posts"],
                r["nd"],
                r["priority"],
                r["held"],
                r["errors"],
            )
            rows.append(
                (k, cells, "紧急" if r["errors"] else "可投" if r["nd"] else "常规")
            )
        self.metric.configure(
            text=f"{len(rows)} 轮   ·   {sum(r['nd'] for r in self.rows.values())} 份新增   ·   {sum(bool(r['errors']) for r in self.rows.values())} 轮有异常"
        )
        self.fill(rows)

    def describe(self):
        r = self.rows.get(self.selected())
        self.jobs.configure(state="normal" if r and r["nd"] else "disabled")
        if not r:
            self.tip.configure(
                text="本机还未检查过该来源。换机后，旧岗位仍可从渠道明细查看。"
            )
            return
        note = r["note"] or ""
        if r["problem"]:
            reason = "采集提示  " + r["problem"]
        elif r["errors"]:
            reason = "本轮有异常，请到采集异常或原站核对。"
        elif not r["finished"]:
            reason = "检查可能还在进行，完成后再确认本轮新增。"
        elif r["nd"]:
            reason = "已排除重复记录与历史群消息。优先按岗位和机构偏好判断。"
        elif r["cached"] and r["cached"] == r["examined"]:
            reason = "本轮参与查重的条目都已处理，没有新增。"
        elif r["posts"]:
            reason = "本轮处理的正文没有产生新岗位，可能是重复或已有记录。"
        else:
            reason = (
                "该轮未取得符合入口条件的新正文。若长期为零，请核对原站及筛选范围。"
            )
        self.tip.configure(text=reason + ("\n" + note if note else ""))

    def open_row(self):
        r = self.rows.get(self.selected())
        if r and r["nd"]:
            self.home.refresh()
            self.home.run("批次/" + r["batch"])
