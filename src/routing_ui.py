"""对已配置的完整文字来源逐条绑定机构和招聘地址。"""

import tkinter as tk
from tkinter import messagebox, ttk

import trusted_routes
from desk import config, describe


def editor(app, btn, line, box, size):
    c = config(app.root)
    win = tk.Toplevel(app.w)
    size(win, 890, 650)
    win.title("完整文字的自动放行规则")
    panel = ttk.Frame(win, padding=16)
    panel.pack(fill="both", expand=True)
    ttk.Label(
        panel,
        text="只放行你核实过的招聘联系方式",
        font=("Microsoft YaHei UI", 14, "bold"),
    ).pack(anchor="w")
    ttk.Label(
        panel,
        wraplength=800,
        text="先保存采集渠道，再从下方选择一个受信任的来源。每条规则绑定一个机构和一个确切邮箱。空名单不放行。请先通过机构官网核实该地址。",
    ).pack(anchor="w", pady=7)
    sources = [("群窗口", x) for x in c["独立群窗口名单"] if c["独立群窗口"]]
    if c["群聊导出目录"]:
        sources.append(("导出", c["群聊导出目录"]))
    sources.extend(("订阅", s["url"]) for s in c["来源"] if s["mode"] == "订阅")
    select = ttk.Combobox(
        panel, values=[k + "  ·  " + src for k, src in sources], state="readonly"
    )
    select.pack(fill="x", pady=3)
    if sources:
        select.current(0)
    else:
        select.set("尚未保存可用来源。仅支持指定独立群窗口、专用导出目录、订阅源。")
    bar = line(panel)
    ttk.Label(bar, text="机构名  ").pack(side="left")
    company = ttk.Entry(bar, width=18)
    company.pack(side="left")
    ttk.Label(bar, text="    招聘邮箱  ").pack(side="left")
    address = ttk.Entry(bar, width=27)
    address.pack(side="left", padx=(0, 9))
    footer = ttk.Frame(panel)
    footer.pack(side="bottom", fill="x", pady=6)
    ttk.Label(
        panel,
        text="每行一条，删除整行即可撤销。改动不会自动放行旧稿。已排队的关联申请在发信前还会再核对。",
        wraplength=810,
    ).pack(anchor="w", pady=6)
    rules = box(panel, 5)

    def show(items):
        rules.delete("1.0", "end")
        if items:
            rules.insert("1.0", "\n".join(" | ".join(v) for v in items) + "\n")

    show(c["补充放行规则"])

    def candidate(extra=None):
        data = config(app.root)
        items = trusted_routes.parse(rules.get("1.0", "end"))
        if extra:
            items.append(extra)
        data["补充放行规则"] = items
        trusted_routes.validate(data)
        return data

    def add():
        ix = select.current()
        if ix < 0:
            messagebox.showerror(
                "请先选择来源", "在采集渠道添加并保存匹配的来源。", parent=win
            )
            return
        try:
            row = [*sources[ix], company.get().strip(), address.get().strip().lower()]
            show(candidate(row)["补充放行规则"])
        except Exception as exc:
            messagebox.showerror("规则无效", describe(exc), parent=win)
            return
        rules.see("end")
        address.delete(0, "end")
        company.delete(0, "end")

    def save():
        try:
            data = candidate()
            for k, src, _, _ in data["补充放行规则"]:
                if not trusted_routes.active(data, k, src):
                    raise ValueError("名单存在已停用或未保存的来源，请先移除对应整行")
            new = [r for r in data["补充放行规则"] if r not in c["补充放行规则"]]
            if new and not messagebox.askyesno(
                "保存放行规则",
                f"新增 {len(new)} 个绑定。即使同域名未列入通用名单，匹配的完整文字也能进入待发。启用自动投递后将把个人简历发到指定地址，确认已逐项核实？",
                parent=win,
            ):
                return
            if app.save_config(data):
                win.destroy()
        except Exception as exc:
            messagebox.showerror("保存失败", describe(exc), parent=win)

    btn(bar, "添加一行", add)
    ttk.Label(
        footer,
        wraplength=820,
        text="仍要求有具体职责、明确的申请邮箱和含年份的有效截止日（未来 1 至 120 天）。截图、群通知、补充邮件、抄送、多地址和特殊材料照常勘误。来源被冒用或转发信息有误仍有风险。",
        foreground="#8b4b18",
    ).pack(anchor="w", pady=8)
    btn(footer, "保存放行规则", save, "Go.TButton")
    btn(footer, "关闭", win.destroy)
