"""投递工作台的本地矢量控件，支持鼠标、方向键、Tab 与回车。"""

import re
import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont

NAVY = "#112438"
INK = "#122B43"
TEXT = "#284259"
MUTED = "#596F84"
FAINT = "#74899D"
LINE = "#E2E9EF"
WHITE = "#FFFFFF"
MINT = "#0A826C"
BLUE = "#265DAD"
ORANGE = "#A9561B"
RED = "#B43542"
BACK = "#F3F6F9"


@dataclass
class Control:
    key: str
    box: tuple
    command: object
    label: str


class Panel(tk.Canvas):
    def __init__(self, root, **kwargs):
        super().__init__(
            root, background=BACK, highlightthickness=0, takefocus=1, **kwargs
        )
        self.fonts = {}
        self.buttons = {}
        self.current = ""
        self.hover = ""
        self.tip_id = None
        self.current_tip = ""
        self.outline = ""
        self.onresize = None
        self.bind("<Motion>", self.move)
        self.bind("<Leave>", lambda _: self.clear_cursor())
        self.bind("<Button-1>", self.click)
        for seq in ("<Tab>", "<Right>", "<Down>"):
            self.bind(seq, lambda e: self.cycle(1))
        for seq in ("<Shift-Tab>", "<Left>", "<Up>"):
            self.bind(seq, lambda e: self.cycle(-1))
        self.bind("<Home>", lambda _: self.cycle(0))
        self.bind("<End>", lambda _: self.cycle(-2))
        self.bind("<Return>", self.enter)
        self.bind("<space>", self.enter)
        self.bind("<Escape>", lambda _: self.focus_button(""))
        self.bind("<FocusOut>", lambda _: self.focus_button(""))
        self.bind("<Configure>", self.layout_event)
        self.bind("<Destroy>", self.closed, add="+")

    def closed(self, e):
        if e.widget == self:
            for job in (self.tip_id, self.onresize):
                if job:
                    self.after_cancel(job)
            self.onresize = self.tip_id = None
            self.buttons.clear()
            self.fonts.clear()

    def layout_event(self, event):
        if self.onresize:
            self.after_cancel(self.onresize)
        self.onresize = self.after_idle(self.redraw)

    def redraw(self):
        self.onresize = None

    def begin(self):
        self.delete("all")
        self.buttons.clear()
        self.clear_cursor()
        return self.winfo_width(), self.winfo_height()

    def end(self):
        if self.current in self.buttons:
            self.focus_button(self.current)
        else:
            self.current = ""

    def font(self, px, bold=False, number=False):
        k = (px, bold, number)
        if k not in self.fonts:
            face = "Segoe UI" if number else "Microsoft YaHei UI"
            self.fonts[k] = tkfont.Font(
                root=self, family=face, size=-px, weight="bold" if bold else "normal"
            )
        return self.fonts[k]

    def text(
        self,
        x,
        y,
        s,
        px=14,
        color=TEXT,
        bold=False,
        anchor="w",
        limit=None,
        number=False,
    ):
        f = self.font(px, bold, number)
        s = re.sub(r"[\r\n\t]+", " ", str(s))
        if limit is not None and f.measure(s) > limit:
            lo, hi = 0, len(s)
            while lo < hi:
                n = (lo + hi + 1) // 2
                if f.measure(s[:n] + "…") <= limit:
                    lo = n
                else:
                    hi = n - 1
            s = s[:lo] + "…" if limit >= f.measure("…") else ""
        return self.create_text(
            round(x), round(y), text=s, font=f, fill=color, anchor=anchor
        )

    def panel(self, x, y, w, h, color=WHITE, edge="", radius=10, tags=()):
        x, y, w, h = map(round, (x, y, w, h))
        x2, y2 = x + w, y + h
        r = min(radius, w // 2, h // 2)
        if not r:
            return self.create_rectangle(
                x, y, x2, y2, fill=color, outline=edge, tags=tags
            )
        pts = (
            x + r,
            y,
            x2 - r,
            y,
            x2,
            y,
            x2,
            y + r,
            x2,
            y2 - r,
            x2,
            y2,
            x2 - r,
            y2,
            x + r,
            y2,
            x,
            y2,
            x,
            y2 - r,
            x,
            y + r,
            x,
            y,
        )
        return self.create_polygon(
            *pts, smooth=True, splinesteps=24, fill=color, outline=edge, tags=tags
        )

    def rule(self, x, y, x2, y2, color=LINE, width=1):
        self.create_line(
            round(x), round(y), round(x2), round(y2), fill=color, width=width
        )

    def dot(self, x, y, r, fill):
        self.create_oval(x - r, y - r, x + r, y + r, outline="", fill=fill)

    def glyph(self, kind, x, y, color=TEXT, scale=1.0):
        def points(ps):
            return tuple(
                x + (coord * scale) if i % 2 == 0 else y + (coord * scale)
                for i, coord in enumerate(ps)
            )

        def path(*p, width=1.6):
            self.create_line(
                *points(p),
                width=width,
                joinstyle=tk.ROUND,
                capstyle=tk.ROUND,
                fill=color,
            )

        def box(a, b, c, d):
            self.create_rectangle(*points((a, b, c, d)), width=1.5, outline=color)

        def circle(a, b, r):
            self.create_oval(
                *points((a - r, b - r, a + r, b + r)), outline=color, width=1.5
            )

        if kind == "home":
            for a in (-8, 2):
                for b in (-8, 2):
                    box(a, b, a + 6, b + 6)
        elif kind == "jobs":
            box(-8, -5, 8, 7)
            path(-4, -5, -4, -8, 4, -8, 4, -5)
            path(-8, 0, 8, 0)
            path(-1, -1, 1, -1, 1, 2, -1, 2, -1, -1)
        elif kind == "mail":
            box(-8, -6, 8, 6)
            path(-8, -5, 0, 1, 8, -5)
        elif kind == "channels":
            path(0, -3, 0, 0, -6, 0, -6, 3)
            path(0, 0, 6, 0, 6, 3)
            box(-2.5, -8, 2.5, -3)
            box(-8.5, 3, -3.5, 8)
            box(3.5, 3, 8.5, 8)
        elif kind == "alert":
            path(0, -8, 9, 7, -9, 7, 0, -8)
            path(0, -2, 0, 1)
            self.dot(x, y + 4 * scale, 1, color)
        elif kind == "config":
            for p, y0 in [(-3, -6), (4, 0), (-2, 6)]:
                path(-8, y0, p - 2, y0)
                path(p + 2, y0, 8, y0)
                circle(p, y0, 2)
        elif kind == "pen":
            path(-8, 8, -7, 3, 4, -8, 8, -4, -3, 7, -8, 8)
            path(2, -6, 6, -2)
            path(0, 8, 8, 8)
        elif kind == "monitor":
            path(-9, 0, -5, 0, -2, -7, 2, 7, 5, 0, 9, 0)
        elif kind == "clock":
            circle(0, 0, 8)
            path(0, -5, 0, 0, 4, 2)
        elif kind == "calendar":
            box(-8, -6, 8, 8)
            path(-8, -2, 8, -2)
            path(-4, -8, -4, -4)
            path(4, -8, 4, -4)
            path(-4, 3, -1, 5, 4, 1)
        elif kind == "case":
            path(-8, 6, -8, -6, -3, -6, -1, -4, 8, -4, 8, 6, -8, 6)
            path(-7, -1, 7, -1)
        elif kind == "link":
            path(-6, -4, -6, 6, 5, 6, 5, 2)
            path(-1, -7, 7, -7, 7, 1)
            path(-2, 2, 7, -7)
        elif kind == "arrow":
            path(-3, -5, 2, 0, -3, 5)
        elif kind == "prev":
            path(3, -5, -2, 0, 3, 5)
        elif kind == "check":
            path(-6, 0, -2, 4, 6, -5, width=2)
        elif kind == "more":
            for dx in (-6, 0, 6):
                self.dot(x + dx * scale, y, 1.6 * scale, color)
        elif kind == "plus":
            path(-6, 0, 6, 0, width=2)
            path(0, -6, 0, 6, width=2)
        elif kind == "bars":
            for i, h in enumerate((4, 10, 15)):
                path(-6 + 6 * i, 7 - h, -6 + 6 * i, 7, width=3)
        elif kind == "refresh":
            self.create_arc(
                *points((-7, -7, 7, 7)),
                start=33,
                extent=295,
                style=tk.ARC,
                width=1.7,
                outline=color,
            )
            path(6, -8, 6, -3, 1, -3)
        elif kind == "book":
            path(
                -8,
                -6,
                -4,
                -6,
                0,
                -4,
                4,
                -6,
                8,
                -6,
                8,
                6,
                4,
                6,
                0,
                8,
                -4,
                6,
                -8,
                6,
                -8,
                -6,
            )
            path(0, -4, 0, 8)
        elif kind == "info":
            circle(0, 0, 8)
            path(0, -1, 0, 4)
            self.dot(x, y - 4 * scale, 1, color)
        elif kind == "plane":
            path(-9, -1, 9, -8, 2, 9, -1, 2, -9, -1, width=1.9)
            path(-1, 2, 8, -7, width=1.9)
        elif kind == "pause":
            path(-3, -6, -3, 6, width=3)
            path(3, -6, 3, 6, width=3)
        elif kind == "stop":
            box(-6, -6, 6, 6)

    def hit(self, key, x, y, w, h, command, label=""):
        if key in self.buttons:
            raise ValueError("按钮重复 " + key)
        self.buttons[key] = Control(key, (x, y, x + w, y + h), command, label)

    def at(self, x, y):
        for btn in reversed(tuple(self.buttons.values())):
            a, b, c, d = btn.box
            if a <= x < c and b <= y < d:
                return btn
        return None

    def cycle(self, step):
        keys = list(self.buttons)
        if not keys:
            return "break"
        if step == 0:
            pos = 0
        elif step == -2:
            pos = len(keys) - 1
        elif self.current not in keys:
            pos = 0 if step > 0 else len(keys) - 1
        else:
            pos = (keys.index(self.current) + step) % len(keys)
        self.focus_button(keys[pos])
        return "break"

    def focus_button(self, key):
        self.delete("focusrect")
        self.current = key
        if key in self.buttons:
            a, b, c, d = self.buttons[key].box
            self.panel(
                a + 1,
                b + 1,
                c - a - 2,
                d - b - 2,
                "",
                "#159A87",
                radius=5,
                tags="focusrect",
            )

    def enter(self, _):
        key = self.current
        if key and key in self.buttons:
            self.buttons[key].command()
        else:
            self.cycle(1)
        return "break"

    def clear_cursor(self):
        if self.tip_id:
            self.after_cancel(self.tip_id)
            self.tip_id = None
        self.delete("hot")
        self.delete("tip")
        self.hover = ""
        self.config(cursor="")

    def click(self, e):
        btn = self.at(e.x, e.y)
        self.focus_set()
        self.focus_button("")
        self.clear_cursor()
        if btn:
            btn.command()
        return "break"

    def move(self, e):
        btn = self.at(e.x, e.y)
        if btn and btn.key == self.hover:
            return
        self.clear_cursor()
        if not btn:
            return
        self.config(cursor="hand2")
        self.hover = btn.key
        x, y, z, w = btn.box
        self.panel(
            x + 1, y + 1, z - x - 2, w - y - 2, "", "#58B7A5", radius=5, tags="hot"
        )
        if btn.label:
            self.tip_id = self.after(540, lambda: self.tooltip(btn, e.x, e.y))

    def tooltip(self, btn, x, y):
        self.tip_id = None
        if btn.key != self.hover or not self.winfo_viewable():
            return
        s = btn.label[:120]
        font = self.font(13)
        width = min(440, self.winfo_width() - 35, font.measure(s) + 22)
        x = max(8, min(x + 8, self.winfo_width() - width - 12))
        t = self.create_text(
            x + 10,
            0,
            text=s,
            anchor="nw",
            width=width - 20,
            fill=WHITE,
            font=font,
            tags="tip",
        )
        h = self.bbox(t)[3] + 14
        y = y + 18 if y + h + 24 < self.winfo_height() else y - h - 13
        self.move_item(t, 0, y + 6)
        shade = self.panel(x, y, width, h, NAVY, radius=6, tags="tip")
        self.tag_lower(shade, t)

    def move_item(self, item, x, y):
        return super().move(item, x, y)
