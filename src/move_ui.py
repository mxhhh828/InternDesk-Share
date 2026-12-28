"""助理换机对话框。密钥只向操作人展示，不自动复制、写日志或保存。"""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import transfer
from desk import describe, now


def export(app):
    if app.busy:
        messagebox.showinfo("稍候", "请等本轮邮箱检查结束后再导出。")
        return
    path = filedialog.asksaveasfilename(
        title="导出加密台账，不覆盖旧文件",
        defaultextension=".fjd",
        initialfile="投递台备份-" + now().strftime("%Y%m%d-%H%M%S") + ".fjd",
        filetypes=[("投递台加密备份", "*.fjd")],
    )
    if not path:
        return
    try:
        secret = transfer.export(app.d, Path(path))
    except Exception as e:
        messagebox.showerror("备份失败", describe(e))
        return
    win = tk.Toplevel(app.w)
    win.title("已导出加密备份")
    win.transient(app.w)
    panel = ttk.Frame(win, padding=20)
    panel.pack(fill="both", expand=True)
    ttk.Label(
        panel, text="单独保存这份恢复码", font=("Microsoft YaHei UI", 14, "bold")
    ).pack(anchor="w")
    ttk.Label(
        panel,
        text="仅显示这一次，遗失后无法找回。请把恢复码和 .fjd 文件分开保管。",
        wraplength=550,
    ).pack(anchor="w", pady=8)
    code = ttk.Entry(panel, font=("Consolas", 12), width=49)
    code.insert(0, secret)
    code.configure(state="readonly")
    code.pack(fill="x")
    code.focus_set()
    code.select_range(0, "end")
    ttk.Label(
        panel,
        text="备份含私人简历、岗位原文、邮件标题和投递记录。未导出授权码。换机前请先停止旧设备的投递任务。",
        wraplength=520,
    ).pack(anchor="w", pady=12)
    ttk.Button(panel, text="已另行保存，关闭", command=win.destroy).pack(anchor="e")
    win.grab_set()


def restore(app):
    path = filedialog.askopenfilename(
        title="只打开本人信任的备份", filetypes=[("投递台加密备份", "*.fjd")]
    )
    if not path:
        return
    target = filedialog.askdirectory(
        title="选择存放新投递台的位置，不要选当前程序文件夹"
    )
    if not target:
        return
    destination = Path(target) / ("投递台-恢复-" + now().strftime("%Y%m%d-%H%M%S"))
    text = simpledialog.askstring(
        "恢复到新目录",
        "请输入该备份对应的恢复码。现有台账会保留。",
        show="●",
        parent=app.w,
    )
    if not text:
        return
    try:
        counts = transfer.restore(app.root, Path(path), text, destination)
    except Exception as e:
        messagebox.showerror("恢复失败", describe(e))
        return
    messagebox.showinfo(
        "已恢复，未发送",
        f"已恢复 {counts['jobs']} 个岗位、{counts['history']} 条历史和 {counts['alerts']} 条提醒。\n{destination}\n\n请关闭旧程序并停用旧任务，再打开新目录。重新配置渠道和授权，核对近期已发送，处理待核实后再启用。",
    )


def screen(app, p, btn, line):
    ttk.Label(p, text="备份和换机", font=("Microsoft YaHei UI", 14, "bold")).pack(
        anchor="w", pady=(10, 6)
    )
    ttk.Label(
        p,
        text="可在本机备份，也可交给受托助理迁移。在同一时间只运行一份正式投递台。",
        wraplength=870,
    ).pack(anchor="w", pady=4)
    for label, notes, caption, fn in [
        (
            "1    从原电脑导出",
            "导出投递历史、岗位及草稿、回信标题、设置中的个人安排、已确认地址和简历 PDF。不会带走授权码、助理邮箱、群名单、运行日志或补充目录。换机时应先暂停旧设备投递。",
            "导出加密台账",
            export,
        ),
        (
            "2    在新电脑恢复",
            "新电脑先解压干净的便携版，再用此按钮选择备份，并输入单独保管的恢复码。程序会创建新文件夹，保留当前目录。仅使用来自本人的备份。",
            "恢复到新目录",
            restore,
        ),
        (
            "3    完成交接",
            "退出旧程序并停用旧计划。在恢复出的目录重新授权、检查回信并同步已发送。恢复后默认关闭自动投递，保留暂停标记。旧待发转待勘误，未完成的投递转待核实，历史待通知仅留本机。请检查个人安排，再设置助理、新渠道和开关。",
            "查看运行检查",
            lambda a: a.tabs.select(6),
        ),
    ]:
        row = line(p)
        ttk.Label(row, text=label, font=("Microsoft YaHei UI", 11, "bold")).pack(
            side="left", padx=(0, 15)
        )
        btn(row, caption, lambda action=fn: action(app))
        ttk.Label(p, text=notes, wraplength=900, justify="left").pack(
            anchor="w", pady=(0, 10)
        )
