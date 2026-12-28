"""同一主要投递地址下的职位对照，展示岗位偏好、状态及重合历史。"""

import re
from tkinter import messagebox, ttk

import board_detail
import contact_choices as choices
from desk import describe, now


def location(text):
    result = re.search(
        r"(?:工作地(?:点)?|实习地点|工作城市|实习城市|工作地址|base)[\s:：]+([^，,;；。\n｜|]{1,25})",
        text,
        re.I,
    )
    if not result:
        return "—"
    return re.split(r"\s+(?:投递|招聘|任职|工作|岗位|实习要求)", result[1])[0].strip()[
        :16
    ]


class ContactView(board_detail.Detail):
    def __init__(self, home, target):
        super().__init__(home, target, "同邮箱岗位对比", 1130, 695)
        self.picker = ttk.Combobox(self.tools, width=33, state="readonly")
        self.picker.pack(side="left", padx=(0, 6))
        self.picker.bind(
            "<<ComboboxSelected>>", lambda e: self.jump(self.picker.current())
        )
        self.prev = self.button("上一组", lambda: self.jump(self.picker.current() - 1))
        self.next = self.button("下一组", lambda: self.jump(self.picker.current() + 1))
        self.button("刷新", home.refresh)
        self.addr = ""
        self.ids = []
        self.rows = {}
        self.wanted = int(target.partition("/")[2] or 0)
        self.actionbar = ttk.Frame(self.pane)
        self.actionbar.pack(side="bottom", fill="x", pady=(10, 0))

        def act(text, fn, style="TButton"):
            b = ttk.Button(self.actionbar, text=text, command=fn, width=-4, style=style)
            b.pack(side="left", padx=(0, 8))
            return b

        self.choose = act("核对选中岗位", self.open_row, "Go.TButton")
        self.hide = act("收起其余待勘误", self.fold)
        self.undo = act("恢复本组收起项", lambda: self.fold(True))
        self.link = act("招聘原文 ↗", self.open_link)
        act("关闭", self.destroy)
        self.table(
            {
                "编号": 56,
                "队列状态": 96,
                "方向": 65,
                "岗位名称": 315,
                "所在地": 137,
                "截止": 136,
                "来源": 171,
            }
        )
        self.refresh()

    def jump(self, where):
        if 0 <= where < len(self.ids):
            self.addr = self.ids[where]
            self.draw()

    def refresh(self):
        b = self.home.model
        self.ids = list(b.contacts)
        first = b.jobs.get(self.wanted, {}).get("primary", "")
        if first in b.contacts:
            self.addr = first
        if self.addr not in b.contacts:
            self.addr = self.ids[0] if self.ids else ""
        self.picker.configure(
            values=[
                f"{n:02d}   {choices.masked(a)}   ·   {len(b.contacts[a])} 岗"
                for n, a in enumerate(self.ids, 1)
            ]
        )
        self.draw()
        if self.wanted and self.tableview.exists(str(self.wanted)):
            self.tableview.focus(self.wanted)
            self.tableview.selection_set(self.wanted)
            self.tableview.see(self.wanted)
            self.describe()
        self.wanted = 0

    def draw(self):
        b = self.home.model
        idx = self.ids.index(self.addr) if self.addr else -1
        if idx >= 0:
            self.picker.current(idx)
        else:
            self.picker.set("")
        self.prev.configure(state="normal" if idx > 0 else "disabled")
        self.next.configure(state="normal" if idx + 1 < len(self.ids) else "disabled")
        ids = b.contacts.get(self.addr, ())
        self.rows = choices.details(self.app.d, self.addr, ids) if ids else {}
        self.metric.config(
            text=f"第 {idx + 1} / {len(self.ids)} 组   ·   {len(ids)} 个岗位   ·   {sum(b.jobs[i]['priority'] for i in ids)} 个优先方向"
        )
        history = choices.lookup(self.app.d, self.addr) if self.addr else {}
        note = choices.note(history) if history else ""
        self.summary.configure(
            text=(
                "按主收件人分组，先列意向更高的岗位。同组收起仅影响未人工修改的待勘误草稿。\n"
                + (note or "当前台账未查到已投或待发记录，请结合邮箱历史核对。")
            )
            if ids
            else "没有同一主收件人的多个可选岗位。已明确过期的记录不在此处列出。"
        )
        view = []
        for uid in ids:
            if uid not in self.rows:
                continue
            job = self.rows[uid]
            info = b.jobs[uid]
            state = job["state"]
            tag = "可投" if state == "待发" else "注意" if state == "待勘误" else "次要"
            if choices.FOLD.match(job["reason"]):
                state = "已收起"
            if job["manual"]:
                state += " · 手动"
            cells = (
                "#" + str(uid),
                state,
                "优先" if info["priority"] else "金融",
                job["role"],
                location(job["raw"]),
                info["due"] or "未标明",
                b.channels[info["channel"]].name,
            )
            view.append((uid, cells, tag))
        self.fill(view)

    def row(self):
        return self.rows.get(int(self.selected() or 0))

    def describe(self):
        row = self.row()
        uid = int(self.selected() or 0)
        count = len(choices.eligible(self.rows, uid))
        undo = len(choices.eligible(self.rows, uid, True))
        self.hide.configure(
            state="normal" if count else "disabled",
            text=f"其余 {count} 份转备选" if count else "收起其余待勘误",
        )
        self.undo.configure(
            state="normal" if undo else "disabled",
            text=f"恢复 {undo} 份待勘误" if undo else "恢复本组收起项",
        )
        self.choose.configure(state="normal" if row else "disabled")
        self.link.configure(
            state="normal"
            if row and board_detail.public_link(row["src"])
            else "disabled"
        )
        if row:
            self.tip.configure(
                text=(
                    f"#{uid}   {row['role']}   ·   {row['reason'] or row['state']}\n邮件标题   {row['subject'] or '请补齐'}"
                )[:224]
            )

    def open_row(self):
        if self.row():
            self.app.edit(int(self.selected()))

    def open_link(self):
        if self.row():
            board_detail.go(self.row()["src"], self)

    def fold(self, undo=False):
        uid = int(self.selected() or 0)
        rows = self.rows.copy()
        addr = self.addr
        amount = len(choices.eligible(rows, uid, undo))
        if not amount:
            return
        text = (
            f"将本组收起的 {amount} 份恢复为待勘误，保留原核对提示。"
            if undo
            else f"保留 #{uid} 的当前状态，把同组另外 {amount} 份未人工修改的待勘误转为备选。之后可在本页恢复。\n\n其他已待发或人工修改的记录保持不变。"
        )
        if not messagebox.askyesno(
            "确认整理同组草稿", text + "\n\n此操作不会发信，确认继续？", parent=self
        ):
            return
        try:
            n = choices.change(self.app.d, addr, rows, uid, now(), undo)
            self.app.refresh()
            self.tip.configure(
                text=f"已{'恢复' if undo else '收起'} {n} 份。待发队列未改变。"
            )
        except Exception as err:
            messagebox.showerror("未完成整理", describe(err), parent=self)
            self.home.refresh()
