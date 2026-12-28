"""可视化调整个人措辞。只预览、保存设置，不写入投递队列。"""

import queue
import re
import threading
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import letters
import post
import style_samples
from desk import config, describe


def screen(app, p, btn, line, box):
    c = config(app.root)
    ttk.Label(
        p,
        text="用自己的经历改写新邮件。招聘方指定的标题、附件名和正文模板优先。已生成的草稿须在岗位页重新核对。",
    ).pack(anchor="w")
    row = line(p)
    ttk.Label(row, text="称呼　").pack(side="left")
    welcome = ttk.Entry(row, width=27)
    welcome.insert(0, c.get("称呼", ""))
    welcome.pack(side="left", padx=(0, 14))
    ttk.Label(row, text="结尾　").pack(side="left")
    farewell = ttk.Entry(row)
    farewell.insert(0, c.get("结尾", ""))
    farewell.pack(side="left", fill="x", expand=True)
    toolbar = line(p)

    def offer(result):
        first, last, count = result
        if not count:
            messagebox.showinfo(
                "没有通用措辞", "未发现明确的通用称呼或结尾，原设置不变。"
            )
            return
        if messagebox.askyesno(
            "从过去邮件提取",
            f"识别到 {count} 封可供参考的邮件，请核对是否适合其他团队。\n\n称呼　{first or '保留现有设置'}\n结尾　{last or '保留现有设置'}\n\n将措辞填入上方输入框？点击保存才会生效。",
        ):
            for entry, value in [(welcome, first), (farewell, last)]:
                if value:
                    entry.delete(0, "end")
                    entry.insert(0, value)

    def from_local():
        files = filedialog.askopenfilenames(
            title="选择自己过去发送的求职邮件", filetypes=[("已发邮件", "*.eml")]
        )
        if files:

            def items():
                for f in files[:30]:
                    with Path(f).open("rb") as handle:
                        yield BytesParser(policy=policy.default).parsebytes(
                            handle.read(256 * 1024)
                        )

            offer(style_samples.common(items(), config(app.root)))

    replies = queue.Queue()

    def finish():
        try:
            ok, result = replies.get_nowait()
        except queue.Empty:
            app.w.after(250, finish)
            return
        pull.configure(state="normal")
        if ok:
            offer(result)
        else:
            messagebox.showerror("未提取措辞", result)

    def online():
        if not app.d.secret.exists():
            messagebox.showinfo(
                "未绑定邮箱",
                "可直接选择自己保存的已发 EML，也可先在邮箱与投递中配置授权码。",
            )
            return
        if not messagebox.askyesno(
            "只读查阅旧信",
            "读取过去 120 天内最近 200 封已发信的邮件头，从中最多选 8 封本人发出的求职信，各读取前 64 KB。仅在本机提取通用称呼和结尾，不保存旧信正文，也不会发信。继续？",
        ):
            return

        def background():
            try:
                data = config(app.root)
                with post.imap(data, post.secret(app.d.secret)) as client:
                    result = style_samples.online(client, data)
                replies.put((True, result))
            except Exception as e:
                replies.put((False, describe(e)))

        pull.configure(state="disabled")
        threading.Thread(target=background, daemon=True).start()
        app.w.after(250, finish)

    btn(toolbar, "从本地 EML 参考措辞", from_local)
    pull = btn(toolbar, "从网易已发送参考措辞", online)
    ttk.Label(toolbar, text="　结尾留空时按岗位选择。旧信只在主动点击后读取。").pack(
        side="left"
    )
    panes = line(p, "both", True)
    left = ttk.Frame(panes)
    left.place(relx=0, y=0, relwidth=0.48, relheight=1)
    right = ttk.Frame(panes)
    right.place(relx=0.50, y=0, relwidth=0.50, relheight=1)
    presets = list(c.get("写信偏好", []))
    rule = line(left)
    ttk.Label(rule, text="写信偏好　").pack(side="left")
    selection = ttk.Combobox(rule, state="readonly", width=21)
    selection.pack(side="left", padx=(0, 6))

    def reset(index=0):
        selection.config(values=["新增规则"] + [x["匹配"] for x in presets])
        selection.current(index)
        load()

    def remove():
        idx = selection.current() - 1
        if idx >= 0 and messagebox.askyesno("移除规则", "移除本条？保存后生效。"):
            presets.pop(idx)
            reset()

    btn(rule, "移除", remove)
    row = line(left)
    ttk.Label(row, text="匹配岗位　").pack(side="left")
    pattern = ttk.Entry(row)
    pattern.pack(side="left", fill="x", expand=True)
    ttk.Label(left, text="例如“新能源|储能”。可用正则，留空只保存称呼、结尾。").pack(
        anchor="w"
    )
    custom = {}
    storypane = ttk.Frame(left)
    storypane.pack(fill="both", expand=True)
    storypane.columnconfigure(0, weight=1)
    for idx, (k, label) in enumerate(
        [
            ("动机", "为什么想申请（完整句）"),
            ("个人经历", "本人实际做过的事（完整段落）"),
            ("想做的工作", "可承担的具体工作（接在“我愿意”之后，不加句号）"),
        ]
    ):
        storypane.rowconfigure(idx, weight=1, uniform="stories")
        slot = ttk.Frame(storypane)
        slot.grid(row=idx, column=0, sticky="nsew")
        ttk.Label(slot, text=label).pack(anchor="w", pady=(2, 1))
        custom[k] = box(slot, 1)
        custom[k].configure(pady=3)

    def load(event=None):
        idx = selection.current() - 1
        rule = presets[idx] if idx >= 0 else {}
        pattern.delete(0, "end")
        pattern.insert(0, rule.get("匹配", ""))
        for k, t in custom.items():
            t.delete("1.0", "end")
            t.insert("1.0", rule.get(k, ""))

    selection.bind("<<ComboboxSelected>>", load)
    reset()
    row = line(right)
    ttk.Label(row, text="试写岗位　").pack(side="left")
    role = ttk.Entry(row, width=11)
    role.insert(0, "示例证券新能源行研实习生")
    role.pack(side="left", fill="x", expand=True)
    output = box(right, 8)

    def values():
        new = config(app.root)
        new["称呼"] = welcome.get().strip()
        new["结尾"] = farewell.get().strip()
        items = presets.copy()
        expr = pattern.get().strip()
        rule = {k: v.get("1.0", "end").strip() for k, v in custom.items()}
        if expr:
            if len(expr) > 150 or not any(rule.values()):
                raise ValueError("请缩短表达式或填写至少一段内容")
            try:
                re.compile(expr)
            except re.error:
                raise ValueError("匹配表达式无效")
            rule["匹配"] = expr
            idx = selection.current() - 1
            if idx < 0:
                if any(x["匹配"] == expr for x in items):
                    raise ValueError("已存在相同规则，请从下拉框选择后修改")
                items.insert(0, rule)
            else:
                items[idx] = rule
        elif any(rule.values()):
            raise ValueError("请填写匹配的岗位关键词")
        new["写信偏好"] = items
        return new

    def preview():
        try:
            cfg = values()
            pos = role.get().strip() or "示例证券研究助理实习生"
            message = letters.letter(pos, pos, letters.fields(cfg, pos), cfg)
            output.config(state="normal")
            output.delete("1.0", "end")
            output.insert("1.0", message)
            output.config(state="disabled")
        except Exception as e:
            messagebox.showerror("不能试写", describe(e))

    def save():
        try:
            cfg = values()
        except Exception as e:
            messagebox.showerror("无法保存", describe(e))
            return
        if app.save_config(cfg):
            presets[:] = cfg["写信偏好"]
            reset()
            preview()

    btn(row, "试写", preview)
    btn(row, "保存偏好", save, "Go.TButton")
    preview()
