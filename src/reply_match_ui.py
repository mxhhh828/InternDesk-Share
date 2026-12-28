"""核对回信归属。不修改邮箱内容，没有自动回复或转发操作。"""

from tkinter import messagebox, ttk

import board_detail
import contact_choices
import followup
import reply_links
from desk import config, describe, now


class Relink(board_detail.Detail):
    def __init__(self, app, uid):
        self.before = reply_links.read(app.d, uid)
        super().__init__(app.home, "回信匹配", "核对回信归属", 1025, 615)
        m = self.before
        self.metric.configure(text=m.kind + "   ·   " + (m.date or "时间未提供"))
        ttk.Label(self.tools, text="查找申请").pack(side="left", padx=(0, 7))
        self.query = ttk.Entry(self.tools, width=19)
        self.query.pack(side="left", padx=(0, 7))
        self.query.bind("<Return>", lambda _: self.refresh())
        self.button("搜索", self.refresh)
        self.open_btn = self.button("原申请", self.open_row)
        self.link_btn = self.button("关联选中项", self.attach, True)
        self.unlink_btn = self.button("暂不关联", self.detach)
        self.undo_btn = self.button("恢复初始", self.restore)
        self.undo_btn.configure(state="normal" if m.original else "disabled")
        self.unlink_btn.configure(state="normal" if m.job_id or m.role else "disabled")
        self.table(
            {
                "申请": 67,
                "投递日期": 110,
                "岗位": 250,
                "类型": 87,
                "招聘邮箱": 216,
                "渠道": 178,
            }
        )
        self.rows = {}
        self.refresh()
        self.query.focus_set()

    def refresh(self):
        m = self.before
        ref = ("#" + str(m.job_id) + "   " if m.job_id else "") + (
            m.role or "无对应申请"
        )
        self.summary.configure(
            text=f"当前匹配   {ref[:63]}   ·   {m.method or '暂无依据'}   ·   搜索 #编号、岗位、邮箱、渠道或日期。请先在本人邮箱核对来信。"
        )
        self.rows = {
            str(r["id"]): r for r in reply_links.roles(self.app.d, self.query.get())
        }
        data = []
        for k, r in self.rows.items():
            values = (
                "#" + k,
                r["day"] or "日期待补",
                r["role"],
                r["state"],
                contact_choices.masked((r["addr"] or "").split(",")[0]),
                r["channel"] or "原记录",
            )
            data.append((k, values, "可投" if r["id"] == m.job_id else "常规"))
        self.fill(data)

    def describe(self):
        row = self.rows.get(self.selected())
        self.open_btn.configure(state="normal" if row else "disabled")
        self.link_btn.configure(
            state="normal" if row and row["id"] != self.before.job_id else "disabled"
        )
        if row:
            self.tip.configure(
                text=f"共 {len(self.rows)} 份   ·   #{row['id']}   {row['role'][:55]}   ·   双击核对原申请，不会直接改动匹配。"
            )
        else:
            self.tip.configure(
                text="没有匹配到已投或已手投的申请。可清空搜索后重试，或先在岗位队列登记手投。"
            )

    def open_row(self):
        item = self.rows.get(self.selected())
        if item:
            return self.app.edit(item["id"], "人工核对")

    def attach(self):
        row = self.rows.get(self.selected())
        if row:
            self.change(row["id"], f"关联到申请 #{row['id']}　{row['role']}", row)

    def detach(self):
        self.change(0, "暂时取消岗位关联")

    def restore(self):
        if self.before.original:
            job, _, role, *_ = self.before.original
            self.change(
                None,
                "恢复初始匹配　" + (f"#{job} " if job else "") + (role or "未匹配"),
            )

    def change(self, target, label, row=None):
        lines = [
            label + "？",
            "已发出的通知不会改变，仍待发送的提醒将按修正后的记录处理。操作不会向招聘方回信。",
        ]
        if self.before.tasks:
            lines.append(
                f"一并调整此回信下的 {len(self.before.tasks)} 项跟进。岗位变动后，原定的邮件提醒关闭，需要时请重新设置。"
            )
        if not messagebox.askyesno("确认归属", "\n\n".join(lines), parent=self):
            return
        try:
            reply_links.move(self.app.d, self.before, target, now(), selected=row)
        except Exception as exc:
            messagebox.showerror("未能更改", describe(exc), parent=self)
            return
        self.destroy()
        self.app.refresh()


def remind(app, uid, owner):
    if not uid:
        return
    current = reply_links.read(app.d, uid)
    c = config(app.root)
    dest = followup.contact(c)
    if not dest:
        messagebox.showinfo(
            "未设置助理邮箱", "请先在邮箱与投递里设置接收提醒的助理。", parent=owner
        )
        return
    if current.state not in reply_links.RETRYABLE:
        messagebox.showinfo(
            "已在处理",
            f"当前为{current.state}。只能选择仅本机、对象已变更或通知待核实的提醒。",
            parent=owner,
        )
        return
    if not messagebox.askyesno(
        "核实后通知",
        f"确认助理尚未收到此条提醒？将在下次邮件巡检时向 {c['接收通知']} 发送一条通知，包含类别、申请编号、岗位和时间。",
        parent=owner,
    ):
        return
    try:
        reply_links.requeue(app.d, current, dest)
    except Exception as exc:
        messagebox.showerror("无法安排提醒", describe(exc), parent=owner)
        return
    app.refresh()
