"""程序内置工作台。所有点击从当前用户的本机台账定位，工作台本身不会提交申请。"""

import os
import tkinter as tk
from pathlib import Path

import board
import board_detail
from desk import config, describe, now
from desk_art import (
    BLUE,
    INK,
    LINE,
    MINT,
    MUTED,
    NAVY,
    ORANGE,
    RED,
    TEXT,
    WHITE,
    Panel,
)

SECTIONS = [
    ("工作台", "home", "首页"),
    ("岗位队列", "jobs", "页/0"),
    ("回信与通知", "mail", "页/1"),
    ("采集渠道", "channels", "页/3"),
    ("采集异常", "alert", "页/5"),
    ("跟进日程", "calendar", "跟进/进行中"),
    ("邮箱与投递", "config", "页/2"),
    ("写信偏好", "pen", "页/7"),
    ("运行检查", "monitor", "页/6"),
    ("运行日志", "clock", "页/4"),
    ("备份与换机", "case", "页/8"),
]


class Home(Panel):
    def __init__(self, app):
        super().__init__(app.w)
        self.app = app
        self.active = False
        self.model = None
        self.offset = 0
        self.rows = 6
        self.days = 1
        self.channel_group = "全部"
        self.sort = "新增"
        self.watch_job = None
        self.version = None
        self.popup = None
        self.bind("<MouseWheel>", self.wheel)
        self.bind("<Next>", lambda e: self.page(1))
        self.bind("<Prior>", lambda e: self.page(-1))
        self.bind("<Destroy>", self.stop_watch, add="+")

    def stop_watch(self, event):
        if event.widget == self and self.watch_job:
            self.after_cancel(self.watch_job)
            self.watch_job = None

    def watch(self):
        self.watch_job = None
        if not self.active:
            return
        try:
            current = self.fingerprint()
            if current != self.version:
                self.refresh()
        except Exception as exc:
            self.error(exc)
        self.watch_job = self.after(2800, self.watch)

    def fingerprint(self):
        a = self.app
        p = Path(a.root) / "设置.json"
        return (
            a.d.q("pragma data_version").fetchone()[0],
            a.d.db.total_changes,
            now().strftime("%Y%m%d%H%M"),
            p.stat().st_mtime_ns,
            a.d.pause.exists(),
            a.d.secret.exists(),
            a.busy,
            a.web_busy,
            a.chats_busy,
            a.files_busy,
        )

    def error(self, exc):
        self.delete("fault")
        self.create_rectangle(
            0, 0, self.winfo_width(), 46, fill="#FEF2E6", outline="", tags="fault"
        )
        self.create_text(
            20,
            22,
            text="工作台更新未完成，请检查设置或台账。" + describe(exc),
            fill=RED,
            anchor="w",
            font=self.font(13),
            tags="fault",
        )
        self.tag_raise("fault")

    def show(self):
        self.active = True
        self.place(x=0, y=0, relwidth=1, relheight=1)
        tk.Misc.tkraise(self)
        self.focus_set()
        self.refresh()
        if not self.watch_job:
            self.watch_job = self.after(2800, self.watch)
        return "break"

    def hide(self):
        self.active = False
        self.place_forget()
        self.clear_cursor()
        if self.watch_job:
            self.after_cancel(self.watch_job)
            self.watch_job = None

    def refresh(self, force=False):
        if not force and not self.active and not self.popup:
            return
        try:
            marker = self.fingerprint()
            self.settings = config(self.app.root)
            self.model = board.snapshot(self.app.d, self.settings, now(), self.days)
            self.version = marker
            if self.active:
                self.redraw()
            if self.popup and self.popup.winfo_exists():
                self.popup.refresh()
        except Exception as exc:
            self.error(exc)

    def navigate(self, index):
        self.hide()
        self.app.tabs.select(index)
        self.app.refresh()
        self.app.tabs.focus_set()

    def run(self, target):
        if target == "首页":
            self.refresh()
        elif target.startswith("页/"):
            self.navigate(int(target[2:]))
        elif target == "补充":
            self.app.paste()
        elif target == "采集":
            self.app.work("collect")
            self.refresh()
        elif target == "预演":
            self.app.queue_plan()
        elif target == "日报":
            self.app.digest()
        elif target == "暂停":
            self.app.toggle()
            self.refresh()
        elif target == "手册":
            path = self.app.root / "使用手册.html"
            if path.is_file():
                os.startfile(path)
            else:
                self.run("口径")
        elif target == "列表":
            self.app.channel_progress()
        elif target == "重试":
            self.app.work("mail")
        else:
            if self.popup and self.popup.winfo_exists():
                self.popup.destroy()
            if not self.active:
                self.refresh(force=True)
            self.popup = board_detail.open_view(self, target)

    def period(self, days):
        self.days = days
        self.offset = 0
        self.refresh()

    def change(self, group=None, sort=None):
        if group:
            self.channel_group = group
        if sort:
            self.sort = sort
        self.offset = 0
        self.redraw()

    def page(self, delta):
        self.offset = max(0, self.offset + delta * self.rows)
        self.redraw()
        return "break"

    def wheel(self, e):
        if self.model:
            if self.channels_x <= e.x <= self.channels_stop and e.y > self.channel_y:
                self.offset = max(0, self.offset + (-2 if e.delta > 0 else 2))
                self.redraw()
        return "break"

    def command(self, key, target, x, y, w, h, hint=""):
        self.hit(key, x, y, w, h, lambda: self.run(target), hint)

    def button(self, x, y, w, h, label, cmd, icon="", accent=False, tooltip="", key=""):
        self.panel(
            x, y, w, h, MINT if accent else WHITE, "" if accent else "#D3DFE8", 8
        )
        color = WHITE if accent else TEXT
        if icon:
            self.glyph(icon, x + 19, y + h / 2, color, 0.88)
            self.text(x + w / 2 + 10, y + h / 2, label, 13, color, True, "center")
        else:
            self.text(x + w / 2, y + h / 2, label, 13, color, True, "center")
        self.command(key or cmd, cmd, x, y, w, h, tooltip)

    def sidebar(self, x, w, h):
        b = self.model
        self.panel(0, 0, w, h, NAVY, radius=0)
        self.panel(19, 22, 34, 34, "#27B498", radius=10)
        self.glyph("plane", 36, 39, WHITE, 1.08)
        self.text(64, 38, "投递台", 21, WHITE, True)
        self.rule(18, 75, w - 18, 75, "#2A4055")
        space = min(47, max(35, (h - 228) // len(SECTIONS)))
        y = 105 if h >= 710 else 97
        for i, (label, icon, dest) in enumerate(SECTIONS):
            if dest == "页/2":
                self.rule(18, y - 12, w - 18, y - 12, "#2A4055")
                y += 19
                self.text(23, y - 6, "设置与维护", 12, "#8DABBF")
                y += 24
            tint = "#D3DFEA" if i != 0 else WHITE
            left = 22 if w < 159 else 26
            if i == 0:
                self.panel(11, y - 17, w - 22, 37, "#1D4C53", radius=8)
                self.panel(11, y - 9, 3, 22, "#5BE2BF", radius=2)
            self.glyph(icon, left + 5, y, tint, 0.84)
            self.text(left + 26, y, label, 14 if w >= 158 else 13, tint, i == 0)
            badge = (
                len(b.replies["待办"])
                if dest == "页/1"
                else b.issues
                if dest == "页/5"
                else (
                    sum(
                        item["bucket"] in ("已逾期", "今天", "结果待核实", "对象已变更")
                        for item in b.schedule.values()
                    )
                    if dest.startswith("跟进/")
                    else 0
                )
            )
            if badge:
                tag = str(badge) if badge <= 99 else "99+"
                self.panel(w - 40, y - 10, 25, 20, "#AF4146", radius=9)
                self.text(w - 27, y, tag, 11, WHITE, True, "center", number=True)
            self.command("nav/" + dest, dest, 11, y - 17, w - 22, 36, label)
            y += space
        if h - y > 68:
            self.rule(18, h - 63, w - 18, h - 63, "#2A4055")
        self.glyph("book", 30, h - 34, "#ABBDCB", 0.9)
        self.text(51, h - 34, "使用手册", 13, "#D9E5EE")
        self.command("guide", "手册", 11, h - 52, w - 22, 35, "打开本机使用说明")

    def header(self, x, z, y):
        b = self.model
        compact = z - x < 880
        wd = "一二三四五六日"[b.time.weekday()]
        self.text(x, y + 18, "工作台", 24, INK, True)
        self.text(
            x + 94, y + 20, f"{b.time.month} 月 {b.time.day} 日  周{wd}", 14, MUTED
        )
        st = b.state
        color = MINT if st == "自动投递已开" else ORANGE if st == "仅生成草稿" else RED
        tint = (
            "#E1F5EE" if color == MINT else "#FCEDD9" if color == ORANGE else "#FBE3E4"
        )
        badge = max(92, self.font(12, True).measure(st) + 31)
        left = x + (208 if compact else 223)
        self.panel(left, y + 5, badge, 28, tint, radius=14)
        self.dot(left + 13, y + 19, 3, color)
        self.text(left + 23, y + 19, st, 12, color, True)
        self.command(
            "mode", "页/6", left, y + 4, badge, 30, "查看投递开关、授权码和查信状态"
        )
        self.button(
            z - 105, y, 105, 37, "补充 JD", "补充", "plus", True, "粘贴文字或公众号链接"
        )
        active = self.app.web_busy or self.app.chats_busy or self.app.files_busy
        self.button(
            z - 226,
            y,
            110,
            37,
            "采集中" if active else "立即采集",
            "列表" if active else "采集",
            "refresh",
            False,
            "查看本轮进度" if active else "检查网站、补充文件及已接入的微信渠道",
        )
        self.button(
            z - 350,
            y,
            113,
            37,
            "投递预演",
            "预演",
            "clock",
            False,
            "按当前时段和名额预测，不发送邮件",
        )

    def ranges(self, x, z, y):
        self.panel(x, y, 220, 32, "#E4EBF1", radius=8)
        for i, (n, label) in enumerate(((1, "今日"), (7, "近 7 天"), (30, "近 30 天"))):
            a = x + 3 + 72 * i
            if self.days == n:
                self.panel(a, y + 3, 70, 26, WHITE, radius=6)
            self.text(
                a + 35,
                y + 16,
                label,
                13,
                MINT if self.days == n else MUTED,
                self.days == n,
                "center",
            )
            self.hit(
                "period/" + str(n),
                a,
                y + 2,
                70,
                28,
                lambda d=n: self.period(d),
                "切换新增岗位和已投数的统计范围，待办仍显示全部",
            )
        if z - x >= 835:
            self.text(x + 235, y + 16, "待办始终显示当前未处理项", 12, MUTED)
        self.glyph("check", z - 313, y + 16, MINT, 0.84)
        self.text(z - 296, y + 16, "投递反馈", 13, MINT, True)
        self.command(
            "results",
            "反馈",
            z - 325,
            y,
            100,
            32,
            "按渠道查看每份申请的回信、面试和录用进展",
        )
        self.rule(z - 218, y + 8, z - 218, y + 24, "#CFDAE4")
        self.glyph("bars", z - 197, y + 15, BLUE, 0.76)
        self.text(z - 180, y + 16, "近 30 天", 13, BLUE, True)
        self.command("trend", "趋势", z - 212, y, 94, 32, "查看每天新增、投递和回信")
        self.rule(z - 109, y + 8, z - 109, y + 24, "#CFDAE4")
        self.glyph("info", z - 85, y + 16, MUTED, 0.8)
        self.text(z - 70, y + 16, "统计口径", 13, MUTED)
        self.command("help", "口径", z - 99, y, 99, 32, "了解每个数字的来源与计算方式")

    def cards(self, x, z, y, h):
        b = self.model
        seg = b.segments
        rep = b.replies
        v = [
            (
                b.title + "新增 JD",
                len(seg["新增"]),
                "优先岗 " + str(len(seg["优先新增"])),
                "岗/新增",
                "jobs",
                MINT,
                "#E1F4EF",
            ),
            (
                "待勘误",
                len(seg["待勘误"]),
                "需网申 " + str(len(seg["分类/需要网申"])),
                "岗/待勘误",
                "pen",
                ORANGE,
                "#FDF0DC",
            ),
            (
                "待投递",
                len(seg["待发"]),
                "今日余量 " + str(b.left),
                "岗/待发",
                "plane",
                BLUE,
                "#E9F0FC",
            ),
            (
                b.title + "已投",
                len(seg["已投"]),
                "结果待核实 " + str(len(seg["待核实"])),
                "岗/已投",
                "check",
                "#485D91",
                "#E9EDF7",
            ),
            (
                "回信待办",
                len(rep["待办"]) if b.last_check or rep["待办"] else None,
                "面试或进度 " + str(len(rep["面试"]))
                if b.last_check or rep["待办"]
                else "尚无查信记录",
                "信/待办",
                "mail",
                RED if rep["面试"] else MINT,
                "#FBE8ED" if rep["面试"] else "#E1F4EF",
            ),
        ]
        space = 10 if z - x < 930 else 14
        cw = (z - x - space * 4) / 5
        for i, (label, count, caption, action, icon, tint, bg) in enumerate(v):
            a = x + (cw + space) * i
            self.panel(a, y, cw, h, WHITE, LINE, 12)
            self.text(a + 15, y + 20, label, 13, TEXT, True, limit=cw - 52)
            if cw >= 145:
                self.panel(a + cw - 38, y + 9, 26, 26, bg, radius=7)
                self.glyph(icon, a + cw - 25, y + 22, tint, 0.78)
            self.text(
                a + 15,
                y + h / 2 + 1,
                f"{count:,}" if count is not None else "—",
                28 if h < 104 else 31,
                INK,
                True,
                number=True,
                limit=cw - 27,
            )
            self.text(a + 15, y + h - 16, caption, 12, MUTED, limit=cw - 36)
            self.glyph("arrow", a + cw - 16, y + h - 16, tint, 0.72)
            self.command("card/" + action, action, a, y, cw, h, "打开" + label + "明细")

    def redraw(self):
        self.onresize = None
        if not self.active or not self.model:
            return
        w, h = self.begin()
        if w < 800 or h < 435:
            return
        small = w < 1120 or h < 703
        side = min(200, max(146, int(w * 0.143)))
        margin = 16 if small else 25
        gap = 12 if small else 18
        x, z = side + margin, w - margin
        self.sidebar(0, side, h)
        self.header(x, z, 15 if small else 22)
        self.ranges(x, z, 63 if small else 78)
        card_y = 106 if small else 124
        card_h = 91 if small else 110
        self.cards(x, z, card_y, card_h)
        y = card_y + card_h + gap
        bottom = h - 37
        right = min(398, max(262, int((z - x - gap) * 0.342)))
        mid = z - right
        self.channels_x = x
        self.channels_stop = mid - gap
        self.channel_y = y
        self.sources(x, mid - gap, y, bottom)
        self.tasks(mid, z, y, bottom)
        self.footer(x, z, h - 18)
        self.end()

    def sources(self, x, z, y, bottom):
        b = self.model
        self.panel(x, y, z - x, bottom - y, WHITE, LINE, 12)
        small = z - x < 580
        header = y + 26
        self.text(x + 17, header, "渠道动态", 17, INK, True)
        self.text(
            x + 103,
            header + 1,
            f"{b.total_ok}/{len(b.online)} 正常",
            12,
            MINT if not any(r.attention for r in b.online) else ORANGE,
        )
        self.text(z - 86, header, "全部渠道", 13, BLUE, True)
        self.glyph("arrow", z - 20, header, BLUE, 0.7)
        self.command(
            "all-channels",
            "渠道",
            z - 98,
            header - 16,
            89,
            33,
            "查看所有入口、最近检查时间、历史总数及原网页",
        )
        opts = [
            ("全部", "全部"),
            ("网页", "网页"),
            ("微信与补充", "微信与补充"),
            ("需留意", "需留意"),
        ]
        start = x + 16
        cy = y + 64
        for group, label in opts:
            active = self.channel_group == group
            span = self.font(12, True).measure(label) + 21
            if active:
                self.panel(start, cy - 13, span, 26, "#E2F3EF", radius=7)
            self.text(
                start + span / 2,
                cy,
                label,
                12,
                MINT if active else MUTED,
                active,
                "center",
            )
            self.hit(
                "scope/" + group,
                start,
                cy - 13,
                span,
                26,
                lambda g=group: self.change(group=g),
                "筛选" + group + "来源",
            )
            start += span + 4
        if not small:
            self.text(z - 15, cy, "点来源看记录，点箭头去原站", 12, MUTED, anchor="e")
        top = y + 89 if bottom - y >= 440 else y + 84
        header_h = 30
        self.panel(x + 1, top, z - x - 2, header_h, "#F5F8FA", radius=0)
        status_x = z - 48
        check_x = z - 119 if not small else z - 106
        add_x = check_x - (91 if not small else 73)
        last_x = add_x - (82 if not small else 66)
        self.text(x + 17, top + 15, "来源", 12, MUTED)
        self.text(status_x, top + 15, "状态", 12, MUTED, False, "center")
        for left, caption, order in [
            (last_x, "本轮", "本轮"),
            (add_x, b.title + "新增", "新增"),
            (check_x, "待勘误", "待处理"),
        ]:
            active = self.sort == order
            self.text(
                left,
                top + 15,
                caption + (" ↓" if active else ""),
                12,
                MINT if active else MUTED,
                active,
                "center",
            )
            self.hit(
                "sort/" + order,
                left - 32,
                top + 1,
                64,
                28,
                lambda o=order: self.change(sort=o),
                "按" + caption + "排序",
            )
        channels = b.channels_for(self.sort, self.channel_group)
        available = bottom - top - header_h - 41
        self.rows = max(1, int(available / (40 if available > 325 else 35)))
        row_h = min(49, available / self.rows)
        self.offset = min(
            self.offset, max(0, ((len(channels) - 1) // self.rows) * self.rows)
        )
        limit = min(len(channels), self.offset + self.rows)
        maximum = max([len(c.added) for c in channels] + [1])
        if not channels:
            self.text(
                (x + z) / 2, top + 78, "没有符合条件的来源", 14, MUTED, anchor="center"
            )
        for i, ch in enumerate(channels[self.offset : limit]):
            line = top + header_h + i * row_h
            cy = line + row_h / 2
            self.rule(x + 14, line + row_h, z - 15, line + row_h, "#EDF1F4")
            name_stop = last_x - 53
            lead = x + 17
            if z - x >= 665:
                self.panel(x + 16, cy - 11, 42, 22, "#EEF3F7", radius=6)
                self.text(x + 37, cy, ch.kind, 11, MUTED, True, "center", limit=40)
                lead += 51
            self.text(lead, cy, ch.name, 13, TEXT, False, limit=name_stop - lead - 1)
            self.command(
                "row/" + ch.uid,
                "来源/" + ch.uid,
                x + 10,
                line + 2,
                name_stop - x - 9,
                row_h - 3,
                ch.name + " · 查看该渠道岗位与原始链接",
            )
            if board_detail.can_open(ch):
                self.glyph("link", name_stop + 11, cy, BLUE, 0.78)
                self.hit(
                    "jump/" + ch.uid,
                    name_stop - 1,
                    line + 3,
                    25,
                    row_h - 6,
                    lambda r=ch: board_detail.open_channel(self, r),
                    "打开 " + ch.name + " 的原网页",
                )
            self.text(
                last_x, cy, ch.latest_label, 14, MUTED, False, "center", number=True
            )
            if ch.batch:
                self.command(
                    "latest/" + ch.uid,
                    "本轮/" + ch.uid,
                    last_x - 22,
                    line + 2,
                    44,
                    row_h - 3,
                    "本轮新增 " + ch.latest_label + " 份",
                )
            if ch.added:
                self.panel(add_x - 26, cy + 10, 52, 3, "#E7F1EF", radius=1)
                self.panel(
                    add_x - 26,
                    cy + 10,
                    max(2, 52 * len(ch.added) / maximum),
                    3,
                    "#24A58D",
                    radius=1,
                )
            self.text(
                add_x,
                cy - 2 if ch.added else cy,
                ch.count_label,
                15,
                MINT if ch.added else MUTED,
                True,
                "center",
                number=True,
            )
            self.command(
                "news/" + ch.uid,
                "新增/" + ch.uid,
                add_x - 30,
                line + 1,
                60,
                row_h - 2,
                b.title + "新增明细",
            )
            self.text(
                check_x,
                cy,
                len(ch.check),
                14,
                ORANGE if ch.check else MUTED,
                bool(ch.check),
                "center",
                number=True,
            )
            self.command(
                "checks/" + ch.uid,
                "勘误/" + ch.uid,
                check_x - 25,
                line + 2,
                50,
                row_h - 3,
                "该来源全部待勘误",
            )
            color = (
                RED
                if ch.attention
                else MINT
                if ch.status in ("正常", "已检查")
                else BLUE
                if ch.status == "检查中"
                else MUTED
            )
            self.dot(status_x - 21, cy, 3, color)
            self.text(status_x + 6, cy, ch.status, 12, color, False, "center", limit=56)
            self.command(
                "health/" + ch.uid,
                "来源/" + ch.uid,
                status_x - 29,
                line + 1,
                66,
                row_h - 2,
                "最近检查 " + (ch.at[5:16].replace("T", " ") if ch.at else "暂无"),
            )
        fy = bottom - 21
        self.text(
            x + 17,
            fy,
            f"{self.offset + 1 if channels else 0}–{limit} / {len(channels)} 个入口",
            12,
            MUTED,
        )
        self.text(z - 141, fy, "上一页", 12, BLUE if self.offset else "#A2AFBC")
        self.text(
            z - 67, fy, "下一页", 12, BLUE if limit < len(channels) else "#A2AFBC"
        )
        if self.offset:
            self.hit("back", z - 153, fy - 14, 62, 29, lambda: self.page(-1), "上一页")
        if limit < len(channels):
            self.hit("next", z - 78, fy - 14, 62, 29, lambda: self.page(1), "下一页")

    def tasks(self, x, z, y, bottom):
        b = self.model
        h = bottom - y
        w = z - x
        short = h < 468
        last_h = 123 if short else 150
        gap = 12 if short else 16
        floor = bottom - last_h - gap
        self.panel(x, y, w, floor - y, WHITE, LINE, 12)
        self.text(x + 17, y + 26, "下一步", 17, INK, True)
        self.text(z - 82, y + 26, "全部待办", 13, BLUE, True)
        self.glyph("arrow", z - 19, y + 26, BLUE, 0.72)
        self.command(
            "alltasks", "任务", z - 94, y + 11, 86, 31, "按紧急程度查看所有操作"
        )
        area = floor - y - 57
        number = max(1, min(len(b.actions), int(area / (55 if short else 62))))
        each = min(83, area / number)
        for i, task in enumerate(b.actions[:number]):
            cy = y + 50 + each * (i + 0.5)
            if i:
                self.rule(x + 18, cy - each / 2, z - 18, cy - each / 2, "#EDF1F4")
            color, bg = (
                (RED, "#FCE8EB")
                if task.level == "急"
                else (ORANGE, "#FCF0DA")
                if task.level == "设置"
                else (MINT, "#E4F4EF")
            )
            icon = (
                "alert"
                if task.level == "急"
                else "config"
                if task.level == "设置"
                else "pen"
                if task.target.startswith("岗/")
                else "mail"
                if task.target.startswith("信/")
                else "clock"
            )
            self.panel(x + 16, cy - 16, 32, 32, bg, radius=9)
            self.glyph(icon, x + 32, cy, color, 0.84)
            title = task.title + (
                f" · {task.amount}" if task.amount is not None else ""
            )
            self.text(x + 59, cy - 10, title, 14, INK, True, limit=w - 90)
            self.text(x + 59, cy + 11, task.detail, 12, MUTED, limit=w - 80)
            self.glyph("arrow", z - 18, cy, MUTED, 0.78)
            self.command(
                "action/" + str(i),
                task.target,
                x + 9,
                cy - each / 2 + 2,
                w - 18,
                each - 3,
                title + "\n" + task.detail,
            )
        base = bottom - last_h
        self.panel(x, base, w, last_h, "#153B47", radius=12)
        self.text(x + 18, base + 23, "发信安排", 15, WHITE, True)
        self.text(z - 16, base + 23, "查看预演  ›", 12, "#7DE0C7", True, "e")
        self.command(
            "calendar", "预演", z - 103, base + 6, 98, 35, "计算最早投递时间和顺序"
        )
        self.text(x + 18, base + 47, "下个窗口", 12, "#B9D5D7")
        self.text(z - 16, base + 47, b.next_window, 14, WHITE, True, "e", limit=w - 100)
        self.text(x + 18, base + 70, "最后查信", 12, "#B9D5D7")
        check = b.last_check[5:16].replace("T", " ") if b.last_check else "尚无记录"
        self.text(z - 16, base + 70, check, 13, WHITE, True, "e")
        self.command(
            "mailcheck",
            "页/6",
            x + 10,
            base + 59,
            w - 20,
            23,
            "核对最近一次成功查信和登录状态",
        )
        if not short:
            self.text(x + 18, base + 93, "助理提醒", 12, "#B9D5D7")
            self.text(
                z - 16,
                base + 93,
                "已配置" if self.settings["接收通知"] else "未设邮箱",
                13,
                WHITE,
                True,
                "e",
            )
            self.command(
                "assistant",
                "页/2",
                x + 10,
                base + 82,
                w - 20,
                23,
                "设置助理邮箱和投递时段",
            )
        self.rule(x + 18, bottom - 37, z - 16, bottom - 37, "#315864")
        self.text(x + 18, bottom - 19, "助理日报", 12, "#BDE9DD", True)
        self.command(
            "digest", "日报", x + 11, bottom - 34, 85, 30, "查看汇总，不会立即发信"
        )
        self.text(
            z - 16,
            bottom - 19,
            "解除暂停" if self.app.d.pause.exists() else "暂停投递",
            12,
            "#FFD09E",
            True,
            "e",
        )
        self.command(
            "pause", "暂停", z - 91, bottom - 34, 82, 30, "只改变投递的暂停状态"
        )

    def footer(self, x, z, y):
        b = self.model
        self.dot(x + 5, y, 3, MINT)
        self.text(
            x + 16,
            y,
            "本机台账   ·   北京时间 " + b.time.strftime("%H:%M") + " 更新",
            12,
            MUTED,
        )
        if b.issues:
            self.text(
                z - 16, y, f"{b.issues} 项采集异常需要处理  ›", 12, RED, True, "e"
            )
            self.command("problems", "页/5", z - 200, y - 15, 198, 30)
        elif b.warnings:
            self.text(z - 16, y, b.warnings[0], 12, RED, True, "e", limit=z - x - 245)
            self.command("problems", "页/6", z - 300, y - 15, 300, 30)
        else:
            self.text(
                z - 4,
                y,
                "最近完整采集  "
                + (b.last_scan[5:16].replace("T", " ") if b.last_scan else "尚无记录"),
                12,
                MUTED,
                False,
                "e",
            )
