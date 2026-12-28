"""按当前列表顺序逐条核对。队列只保存岗位编号，每次打开时重新检查状态。"""

import re
from tkinter import messagebox

from letters import MAIL


class Chain:
    def __init__(self, view, ids):
        self.view = view
        self.app = view.app
        self.ids = tuple(dict.fromkeys(ids))
        self.index = 0
        self.skipped = 0
        self.saved = 0

    @property
    def progress(self):
        return f"第 {self.index}/{len(self.ids)} 份"

    def open(self):
        while self.index < len(self.ids):
            uid = self.ids[self.index]
            self.index += 1
            current = self.app.d.q(
                "select state from jobs where id=?", (uid,)
            ).fetchone()
            if not current or current["state"] != "待勘误":
                self.skipped += 1
                continue
            self.app.edit(uid, chain=self)
            return
        text = f"本轮核对结束，已保存 {self.saved} 份，跳过或状态已变更 {self.skipped} 份。"
        if self.view.winfo_exists():
            self.view.refresh()
            self.view.tip.config(text=text)
            self.view.lift()
        else:
            messagebox.showinfo("本轮核对结束", text, parent=self.app.w)

    def advance(self, saved):
        self.saved += int(saved)
        self.skipped += int(not saved)
        self.app.w.after_idle(self.open)


def highlight(widget, text):
    """仅标记可见的标题/附件要求、日期和收件地址。保留 JD 原文。"""
    for tag, pat, background, foreground in (
        (
            "fmt",
            r"(?:主题|邮件标题|邮件名称|正文|附件|简历命名|命名格式|邮件名|投递格式)[^\n]{0,115}",
            "#EAF0FB",
            "#0D4A85",
        ),
        ("ddl", r"(?:截止|截至|DDL|deadline)[^\n]{0,36}", "#FEEDD4", "#894018"),
        ("address", MAIL, "#D9F4E9", "#075849"),
        (
            "material",
            r"成绩单|写作样本|作品集|附上.{1,10}报告|研究样本|抄送|中英文简历",
            "#FBE5E3",
            "#992938",
        ),
    ):
        widget.tag_configure(tag, background=background, foreground=foreground)
        for m in re.finditer(pat, text, re.I):
            widget.tag_add(tag, f"1.0 + {m.start()} chars", f"1.0 + {m.end()} chars")
