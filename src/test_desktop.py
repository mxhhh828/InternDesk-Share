"""Windows GUI 冒烟测试。仅操作本测试自己创建的屏幕外窗口和模拟资料。"""

import gc
import json
import tempfile
import tkinter as tk
import unittest
from contextlib import ExitStack
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

import app
import selftest


def widgets(w):
    for item in w.winfo_children():
        yield item
        yield from widgets(item)


def button(w, text):
    return next(
        a for a in widgets(w) if isinstance(a, ttk.Button) and a.cget("text") == text
    )


class Windows(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        gc.collect()

    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(gc.collect)
        self.addCleanup(ctx.close)
        self.root = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        c = app.config(app.BASE)
        c.update(
            {
                "姓名": "测试同学",
                "电话": "000",
                "邮箱": "student@163.com",
                "学校": "示例大学",
                "允许自动投递域名": ["company.local"],
                "来源": [],
                "自动投递": False,
                "接收通知": "",
                "助理日报时刻": "",
                "微信通知名单": [],
                "补充放行规则": [],
                "独立群窗口": False,
                "独立群窗口名单": [],
                "群聊导出目录": "",
            }
        )
        (self.root / "设置.json").write_text(json.dumps(c), encoding="utf8")
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7 \n test\n%%EOF")
        self.smtp = ctx.enter_context(
            patch("post.smtp", side_effect=AssertionError("不允许发信"))
        )
        self.imap = ctx.enter_context(
            patch("post.imap", side_effect=AssertionError("不允许取信"))
        )
        self.fatal = ctx.enter_context(patch("tkinter.messagebox.showerror"))
        ctx.enter_context(patch("tkinter.messagebox.showinfo"))
        ctx.enter_context(patch("tkinter.messagebox.askyesno", return_value=True))
        w = self.w = tk.Tk()
        w.geometry("1150x775+25000+25000")
        self.a = app.App(w, self.root, auto=False)
        ctx.callback(self.a.quit)
        w.update()

    def test_manage_sources_and_single_refresh(self):
        import catalog
        import picks

        a = self.a
        a.home.run("来源管理")
        v = a.home.popup
        v.geometry("1010x602+25000+25000")
        self.w.update()
        self.assertFalse(v.tableview.get_children())
        v.add.invoke()
        self.w.update()
        self.assertEqual(len(v.tableview.get_children()), len(catalog.defaults()))
        first = v.selected()
        with patch("tkinter.simpledialog.askstring", return_value="示例站"):
            v.alias.invoke()
        self.assertEqual(catalog.entry(app.config(self.root), first)["alias"], "示例站")
        with patch.object(a, "web") as web:
            v.one.invoke()
            web.assert_called_once_with("web_one/" + first)
            v.toggle_btn.invoke()
            v.one.invoke()
            self.assertEqual(web.call_count, 1)
        self.assertEqual(a.home.model.disabled, 1)
        v.toggle_btn.invoke()
        self.assertEqual(a.home.model.disabled, 0)
        selected = catalog.channel(
            next(s for s in catalog.defaults() if s["url"] == picks.ZJU)
        )
        v.tableview.selection_set(selected)
        self.w.update()
        editor = v.tracked()
        editor.geometry("+25000+25000")
        self.w.update()
        text = next(u for u in widgets(editor) if isinstance(u, tk.Text))
        text.delete("1.0", "end")
        text.insert("1.0", picks.PICKS[0])
        button(editor, "保存跟踪列表").invoke()
        self.assertEqual(
            catalog.entry(app.config(self.root), selected)["tracked"], [picks.PICKS[0]]
        )
        self.w.update()
        v.open_row()
        self.w.update()
        self.assertEqual(a.home.popup.chid, selected)
        self.assertFalse(self.fatal.called)
        a.home.popup.destroy()

    def test_compare_view_fold_recover(self):
        a = self.a
        for name in ("新能源", "机械", "消费"):
            a.d.add(selftest.JD.replace("新能源", name), reason="请核对原文")
        a.home.refresh()
        a.home.run("同邮箱/2")
        v = a.home.popup
        v.geometry("850x480+25000+25000")
        self.w.update()
        self.assertEqual(v.selected(), "2")
        self.assertEqual(len(v.rows), 3)
        v.hide.invoke()
        self.w.update()
        self.assertEqual(a.home.model.segments["待勘误"], [2])
        v.undo.invoke()
        self.w.update()
        self.assertEqual(len(a.home.model.segments["待勘误"]), 3)
        self.assertFalse(a.home.model.segments["待发"])
        self.assertFalse(self.fatal.called)
        v.destroy()

    def test_timeline_to_first_batch(self):
        import catalog
        import desk
        import source_watch

        a = self.a
        c = app.config(self.root)
        c["来源"] = [catalog.defaults()[0]]
        self.assertTrue(a.save_config(c, quiet=True))
        r = source_watch.Round(a.d, c["来源"][0], desk.stamp)
        r.receive(selftest.JD, "https://example.org/1", "请核对", c)
        r.finish(False)
        r2 = source_watch.Round(a.d, c["来源"][0], desk.stamp)
        r2.finish(False)
        a.home.refresh()
        a.home.run("来源管理")
        a.home.popup.records.invoke()
        v = a.home.popup
        v.geometry("850x480+25000+25000")
        self.w.update()
        self.assertEqual(len(v.rows), 2)
        self.assertTrue(v.jobs.instate(["disabled"]))
        v.tableview.selection_set(r.ref.batch)
        self.w.update()
        v.jobs.invoke()
        self.w.update()
        self.assertEqual(a.home.popup.dataset(a.home.model), [1])
        self.assertFalse(self.fatal.called)
        a.home.popup.destroy()

    def test_queue_and_drafts(self):
        a = self.a
        for i, page in enumerate(a.pages):
            a.tabs.select(i)
            self.w.update()
            self.assertGreater(page.winfo_width(), 500)
            self.assertGreater(page.winfo_height(), 320)
        a.tabs.select(0)
        a.paste()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        w.geometry("750x520+25000+25000")
        text = next(t for t in widgets(w) if isinstance(t, tk.Text))
        text.insert("1.0", selftest.JD)
        button(w, "加入队列").invoke()
        self.w.update()
        self.assertEqual(len(a.jobs.get_children()), 1)
        a.jobs.selection_set("1")
        button(a.pages[0], "查看并修改").invoke()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        w.geometry("1120x715+25000+25000")
        self.w.update()
        button(w, "按新资料重写").invoke()
        button(w, "保存待勘误").invoke()
        self.assertEqual(a.d.q("select state from jobs").fetchone()[0], "待勘误")
        a.toggle()
        self.assertTrue(a.d.pause.exists())
        a.toggle()
        self.assertFalse(a.d.pause.exists())
        self.fatal.assert_not_called()
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_plan_is_local_and_read_only(self):
        a = self.a
        a.d.add(selftest.JD)
        a.tabs.select(6)
        changes = a.d.db.total_changes
        button(a.pages[6], "投递预演").invoke()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        w.geometry("970x530+25000+25000")
        self.w.update()
        view = next(v for v in widgets(w) if isinstance(v, ttk.Treeview))
        self.assertEqual(len(view.get_children()), 1)
        view.selection_set("1")
        button(w, "刷新预演").invoke()
        self.assertEqual(a.d.db.total_changes, changes)
        self.assertEqual(view.selection(), ("1",))
        with patch.object(a, "edit") as edit:
            button(w, "核对选中申请").invoke()
            edit.assert_called_once_with(1)
        self.smtp.assert_not_called()
        self.imap.assert_not_called()
        self.fatal.assert_not_called()

    def test_home_controls_at_widths(self):
        a = self.a
        home = a.home
        a.d.add(selftest.JD)
        a.home.refresh()
        for size in ("980x645", "1150x740", "1320x845", "1560x960"):
            self.w.geometry(size + "+25000+25000")
            self.w.update()
            self.assertTrue(home.active)
            self.assertTrue(home.winfo_viewable())
            for key, c in home.buttons.items():
                x, y, z, w = c.box
                self.assertTrue(
                    x >= 0
                    and y >= 0
                    and z <= home.winfo_width() + 1
                    and w <= home.winfo_height() + 1,
                    (size, key, c.box),
                )
                self.assertEqual(
                    home.at((x + z) / 2, (y + w) / 2).key, key, (size, key)
                )
            btn = home.buttons["card/岗/新增"]
            x, y, z, w = btn.box
            home.event_generate("<Button-1>", x=int((x + z) / 2), y=int((y + w) / 2))
            self.w.update()
            self.assertEqual(home.popup.tableview.get_children(), ("1",))
            home.popup.destroy()
        home.cycle(0)
        self.assertEqual(home.current, "nav/首页")
        home.cycle(1)
        home.enter(None)
        self.assertFalse(home.active)
        self.assertEqual(a.tabs.index(a.tabs.select()), 0)
        button0 = next(
            v
            for v in self.w.winfo_children()[0].winfo_children()
            if isinstance(v, tk.Button)
        )
        button0.invoke()
        self.assertTrue(home.active)
        self.fatal.assert_not_called()

    def test_home_drill_to_edit_and_next(self):
        a = self.a
        for v in ["one", "two", "three"]:
            a.d.add(selftest.JD.replace("sandbox", v), "邮箱补充", "核对地址")
        home = a.home
        home.refresh()
        home.run("岗/待勘误")
        view = home.popup
        self.assertEqual(len(view.tableview.get_children()), 3)
        view.search.insert(0, "#2")
        button(view, "搜索").invoke()
        self.assertEqual(view.tableview.get_children(), ("2",))
        button(view, "清空").invoke()
        ids = list(map(int, view.tableview.get_children()))

        def current():
            self.w.update()
            return next(
                v
                for v in self.w.winfo_children()
                if isinstance(v, tk.Toplevel) and v.title().startswith("核对 #")
            )

        button(view, "连续勘误").invoke()
        first = current()
        entries = [v for v in widgets(first) if isinstance(v, ttk.Entry)]
        self.assertEqual(len(entries), 3)
        self.assertTrue(all("readonly" not in e.state() for e in entries))
        entries[1].insert("end", "-已核对")
        button(first, "核对完成，加入待发").invoke()
        second = current()
        self.assertNotEqual(first, second)
        button(second, "跳过本条").invoke()
        third = current()
        button(third, "保存待勘误").invoke()
        self.w.update()
        states = [
            a.d.q("select state,subject,manual from jobs where id=?", (i,)).fetchone()
            for i in ids
        ]
        self.assertEqual([r["state"] for r in states], ["待发", "待勘误", "待勘误"])
        self.assertTrue(states[0]["subject"].endswith("-已核对"))
        self.assertEqual([r["manual"] for r in states], [1, 0, 1])
        self.assertEqual(len(view.tableview.get_children()), 2)
        self.smtp.assert_not_called()
        self.imap.assert_not_called()
        self.fatal.assert_not_called()

    def test_concurrent_edits_will_not_overwrite(self):
        a = self.a
        a.d.add(selftest.JD)
        first = a.edit(1)
        late = a.edit(1)
        button(first, "忽略").invoke()
        button(late, "核对完成，加入待发").invoke()
        self.assertEqual(
            a.d.q("select state from jobs where id=1").fetchone()[0], "忽略"
        )
        self.fatal.assert_called_once()
        self.assertIn("其他窗口", str(self.fatal.call_args))

    def test_drill_navigation_and_empty_states(self):
        a = self.a
        h = a.home
        for n in (7, 30, 1):
            h.period(n)
            self.assertEqual(h.model.days, n)
        for selection in (
            "任务",
            "渠道",
            "口径",
            "趋势",
            "信/待办",
            "岗/待发",
            "岗/待勘误",
        ):
            h.run(selection)
            self.w.update()
            self.assertTrue(h.popup.winfo_viewable())
            h.refresh()
            self.w.update()
            h.popup.destroy()
        h.run("趋势")
        for metric in ("new", "sent", "reply"):
            h.popup.choose(metric)
            self.assertEqual(len(h.popup.tableview.get_children()), 30)
        h.popup.open_row()
        self.w.update()
        self.assertFalse(h.popup.tableview.get_children())
        self.fatal.assert_not_called()

    def test_small_screen_controls_remain_visible(self):
        self.w.geometry("980x645+25000+25000")
        for i, p in enumerate(self.a.pages):
            self.a.tabs.select(i)
            self.w.update()
            for item in widgets(p):
                if isinstance(item, (ttk.Button, ttk.Checkbutton, tk.Text, ttk.Entry)):
                    self.assertTrue(item.winfo_ismapped(), (i, item))
                    if isinstance(item, tk.Text):
                        self.assertGreaterEqual(item.winfo_height(), 25, (i, item))
                    elif isinstance(item, (ttk.Button, ttk.Checkbutton)):
                        self.assertGreaterEqual(
                            item.winfo_height() + 4,
                            item.winfo_reqheight(),
                            (i, item.cget("text")),
                        )
        self.fatal.assert_not_called()

    def test_reference_lookup_and_long_address(self):
        a = self.a
        for i in range(1, 4):
            a.d.add(selftest.JD.replace("sandbox", f"long-recruiting-department{i}"))
        a.query.insert(0, "申请 #2")
        a.refresh()
        self.assertEqual(a.jobs.get_children(), ("2",))
        a.jobs.selection_set("2")
        self.w.update()
        self.assertIn(
            "long-recruiting-department2@company.local", str(a.job_details.cget("text"))
        )
        button(a.pages[0], "清空筛选").invoke()
        self.assertEqual(len(a.jobs.get_children()), 3)
        self.assertEqual(a.query.get(), "")

    def test_source_status_no_network(self):
        self.a.tabs.select(3)
        with patch("sources.online") as online:
            button(self.a.pages[3], "各来源进度").invoke()
            self.w.update()
            w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
            self.assertIn("各来源进度", w.title())
            self.assertTrue(button(w, "查看采集异常").winfo_ismapped())
            button(w, "查看采集异常").invoke()
            self.w.update()
            self.assertEqual(self.a.tabs.index(self.a.tabs.select()), 5)
            online.assert_not_called()
            self.smtp.assert_not_called()

    def test_bulk_compare_without_mail(self):
        a = self.a
        for name in ["sandbox", "other"]:
            a.d.add(selftest.JD.replace("sandbox", name))
        c = app.config(self.root)
        c["到岗"] = "三月上旬"
        a.save_config(c)
        button(a.pages[0], "批量重写").invoke()
        self.w.update()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        self.assertIn("批量重写", w.title())
        button(w, "全选可重写项").invoke()
        button(w, "保存所选为待勘误").invoke()
        self.w.update()
        self.fatal.assert_not_called()
        records = a.d.q("select body,state from jobs").fetchall()
        self.assertEqual(len(records), 2)
        self.assertTrue(
            all("三月上旬" in r["body"] and r["state"] == "待勘误" for r in records)
        )
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_resume_version_uses_explicit_confirmation(self):
        from unittest.mock import patch

        from pypdf import PdfWriter

        a = self.a
        a.d.add(selftest.JD)
        source = self.root / "可选简历" / "仅修正两处笔误.pdf"
        source.parent.mkdir()
        writer = PdfWriter()
        writer.add_blank_page(595, 842)
        writer.write(source)
        a.resume_version()
        self.w.update()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        button(w, "选择校对副本").invoke()
        original = (self.root / "简历.pdf").read_bytes()
        with patch("tkinter.messagebox.askyesno", return_value=False):
            button(w, "确认使用此版本").invoke()
        self.assertFalse(a.d.pause.exists())
        self.assertEqual((self.root / "简历.pdf").read_bytes(), original)
        button(w, "确认使用此版本").invoke()
        self.assertTrue(a.d.pause.exists())
        self.assertEqual((self.root / "简历.pdf").read_bytes(), source.read_bytes())
        self.fatal.assert_not_called()
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_channel_switches(self):
        self.a.tabs.select(3)
        self.w.update()
        p = self.a.pages[3]
        checks = [v for v in widgets(p) if isinstance(v, ttk.Checkbutton)]
        boxes = [v for v in widgets(p) if isinstance(v, tk.Text)]
        self.assertEqual(len(checks), 2)
        self.assertEqual(len(boxes), 3)
        checks[0].invoke()
        checks[1].invoke()
        boxes[-1].insert("1.0", "模拟投研组")
        button(p, "保存采集渠道").invoke()
        self.fatal.assert_not_called()
        c = app.config(self.root)
        self.assertFalse(c["读取系统通知"])
        self.assertTrue(c["独立群窗口"])
        self.assertEqual(c["独立群窗口名单"], ["模拟投研组"])
        self.assertEqual(c["微信通知名单"], [])
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_routing_editor_and_revoke(self):
        p = self.a.pages[3]
        self.a.tabs.select(3)
        self.w.update()
        controls = [v for v in widgets(p) if isinstance(v, ttk.Checkbutton)]
        controls[1].invoke()
        names = [v for v in widgets(p) if isinstance(v, tk.Text)][-1]
        names.insert("1.0", "模拟投研群")
        button(p, "保存采集渠道").invoke()
        button(p, "完整文字放行规则").invoke()
        self.w.update()
        w = next(x for x in self.w.winfo_children() if isinstance(x, tk.Toplevel))
        entries = [v for v in widgets(w) if type(v) == ttk.Entry]
        entries[0].insert(0, "示例证券")
        entries[1].insert(0, "recruit@company.local")
        button(w, "添加一行").invoke()
        button(w, "保存放行规则").invoke()
        self.fatal.assert_not_called()
        self.assertEqual(
            app.config(self.root)["补充放行规则"],
            [["群窗口", "模拟投研群", "示例证券", "recruit@company.local"]],
        )
        button(p, "完整文字放行规则").invoke()
        self.w.update()
        w = next(x for x in self.w.winfo_children() if isinstance(x, tk.Toplevel))
        next(v for v in widgets(w) if isinstance(v, tk.Text)).delete("1.0", "end")
        button(w, "保存放行规则").invoke()
        self.assertEqual(app.config(self.root)["补充放行规则"], [])
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_schedule_after_hand_off(self):
        a = self.a
        a.d.add(selftest.JD)
        a.d.q("update jobs set state='已手投' where id=1")
        a.d.q(
            "insert into alerts values ('meeting','2027-01-04T09:00','面试或进度','测试组','面试','已通知')"
        )
        a.d.q(
            "insert into reply_meta values ('meeting',1,'2027-01-04 08:36','邮件线程')"
        )
        a.home.refresh()
        a.home.run("信/待办")
        self.w.update()
        view = a.home.popup
        edit = view.follow()
        edit.geometry("685x512+25000+25000")
        self.w.update()
        controls = edit.controls
        self.assertTrue(controls["mail"].instate(["disabled"]))
        self.assertEqual(controls["step"].get(), "确认时间")
        controls["step"].set("面试")
        controls["note"].insert("1.0", "仅本机可见")
        controls["relayed"].invoke()
        button(edit, "明早 9 点").invoke()
        controls["save"]()
        self.w.update()
        self.assertEqual(a.d.q("select state from alerts").fetchone()[0], "已处理")
        self.assertEqual(len(a.home.model.schedule), 1)
        self.assertEqual(len(view.tableview.get_children()), 0)
        a.home.run("跟进/进行中")
        view = a.home.popup
        view.geometry("850x490+25000+25000")
        self.w.update()
        self.assertEqual(len(view.rows), 1)
        self.assertEqual(view.current()["note"], "仅本机可见")
        self.assertNotIn("仅本机可见", str(view.rows))
        view.finish_btn.invoke()
        self.w.update()
        self.assertEqual(len(view.rows), 0)
        view.scope.set("已完成")
        view.refresh()
        view.finish_btn.invoke()
        self.w.update()
        self.assertEqual(len(a.home.model.schedule), 1)
        self.assertFalse(self.fatal.called)
        view.destroy()

    def test_lightweight_refresh_still_tracks_queue_and_full_text(self):
        a = self.a
        a.d.add(selftest.JD)
        a.d.q(
            "update jobs set raw=raw||' 仅在JD中出现的字样',filename='测试缓存附件.pdf'"
        )
        a.refresh()
        a.jobs.selection_set("1")
        with patch.object(a.jobs, "insert", wraps=a.jobs.insert) as changes:
            a.refresh()
            changes.assert_not_called()
            self.assertEqual(a.jobs.selection(), ("1",))
            a.d.q("update jobs set role='本机微调名称' where id=1")
            a.refresh()
            self.assertEqual(changes.call_count, 1)
            self.assertIn("本机微调名称", a.jobs.item("1")["values"])
        for text in (
            "仅在JD中出现的字样",
            "测试缓存附件",
            "本机微调名称",
            "#1",
            "不存在的检索词",
        ):
            a.query.delete(0, "end")
            a.query.insert(0, text)
            a.refresh()
            self.assertEqual(bool(a.jobs.get_children()), "不存在" not in text)
        a.query.delete(0, "end")
        a.d.q(
            "update jobs set addr='',state='待勘误',raw='岗位需网申',reason='人工补充'"
        )
        a.fil.set("需要网申")
        a.refresh()
        self.assertEqual(a.jobs.get_children(), ("1",))
        self.assertFalse(self.fatal.called)

    def test_reassign_missed_reply_in_gui(self):
        a = self.a
        a.d.add(selftest.JD)
        a.d.q("update jobs set state='已手投'")
        a.d.q(
            "insert into alerts values ('unknown','2027-01-04T11:03','待核对 · 面试或进度','','测试','仅本机')"
        )
        a.home.refresh()
        a.home.run("信/待办")
        view = a.home.popup
        view.geometry("850x490+25000+25000")
        match = view.relink()
        match.geometry("850x490+25000+25000")
        self.w.update()
        self.assertEqual(len(match.rows), 1)
        for dialog in (match, view):
            for b in dialog.tools.winfo_children():
                self.assertTrue(b.winfo_ismapped(), str(b))
                self.assertLessEqual(
                    b.winfo_x() + b.winfo_reqwidth(),
                    dialog.tools.winfo_width() + 2,
                    str(b),
                )
        match.query.insert(0, "#1")
        match.refresh()
        match.link_btn.invoke()
        self.w.update()
        self.assertEqual(a.home.model.alerts["unknown"]["job_id"], 1)
        c = app.config(self.root)
        c["接收通知"] = "someone@company.local"
        self.assertTrue(a.save_config(c, quiet=True))
        view.remind()
        self.w.update()
        self.assertEqual(a.home.model.alerts["unknown"]["state"], "待通知")
        c["接收通知"] = "someone2@company.local"
        self.assertTrue(a.save_config(c, quiet=True))
        self.assertEqual(a.home.model.alerts["unknown"]["state"], "对象已变更")
        match = view.relink()
        match.undo_btn.invoke()
        self.w.update()
        self.assertFalse(a.home.model.alerts["unknown"]["job_id"])
        self.assertFalse(self.fatal.called)
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_feedback_cards_and_timeline(self):
        a = self.a
        a.home.run("反馈")
        view = a.home.popup
        view.geometry("850x485+25000+25000")
        self.w.update()
        self.assertEqual(view.stats.counts["已申请"], 0)
        self.assertEqual(len(view.stats.buttons), 5)
        self.assertTrue(view.open_btn.instate(["disabled"]))
        a.d.add(selftest.JD)
        j = a.d.q("select * from jobs").fetchone()
        a.d.edit(1, j["addr"], j["subject"], j["filename"], j["body"], "已手投")
        a.home.refresh()
        self.w.update()
        self.assertEqual(view.stats.counts["已申请"], 1)
        view.open_row()
        self.w.update()
        self.assertEqual(view.mode, "看岗位")
        timeline = view.open_row()
        timeline.geometry("850x490+25000+25000")
        self.w.update()
        timeline.kind.set("参加面试")
        timeline.save_btn.invoke()
        self.w.update()
        self.assertEqual(view.stats.counts["面试"], 1)
        self.assertEqual(len(timeline.events), 1)
        self.assertEqual(timeline.case.stage, "参加面试")
        timeline.tableview.selection_set(next(iter(timeline.events)))
        self.w.update()
        timeline.undo_btn.invoke()
        self.w.update()
        self.assertEqual(view.stats.counts["面试"], 0)
        self.assertEqual(timeline.case.stage, "")
        view.switch_btn.invoke()
        self.w.update()
        self.assertEqual(view.mode, "按渠道")
        view.stats.buttons["metric/招聘回信"].command()
        self.w.update()
        self.assertEqual(view.mode, "看岗位")
        self.assertFalse(view.rows)
        for dialog in (view, timeline):
            for b in dialog.tools.winfo_children():
                self.assertTrue(b.winfo_ismapped(), str(b))
                self.assertLessEqual(
                    b.winfo_x() + b.winfo_reqwidth(),
                    dialog.tools.winfo_width() + 2,
                    str(b),
                )
        self.assertFalse(self.fatal.called)
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_multiple_job_followups_and_calendar(self):
        a = self.a
        a.d.add(selftest.JD)
        a.d.q("update jobs set state='已手投' where id=1")
        a.home.refresh()
        a.edit(1)
        self.w.update()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        opener = button(w, "岗位跟进")
        opener.invoke()
        self.w.update()
        first = next(
            v
            for v in self.w.winfo_children()
            if isinstance(v, tk.Toplevel) and hasattr(v, "controls")
        )
        first.controls["step"].set("面试")
        button(first, "明早 9 点").invoke()
        first.controls["save"]()
        self.w.update()
        opener.invoke()
        self.w.update()
        view = a.home.popup
        self.assertEqual(view.job_id, 1)
        view.geometry("850x490+25000+25000")
        self.w.update()
        self.assertEqual(len(view.rows), 1)
        self.assertEqual(view.scope.get(), "全部")
        nxt = view.add()
        nxt.controls["step"].set("面试")
        button(nxt, "后天 9 点").invoke()
        nxt.controls["save"]()
        self.w.update()
        self.assertEqual(len(view.rows), 2)
        self.assertEqual(view.current()["id"], 2)
        p = self.root / "meeting.ics"
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(p)):
            view.ics_btn.invoke()
        self.w.update()
        self.assertIn("跟进 #2", p.read_text(encoding="utf8"))
        self.assertFalse(self.fatal.called)
        for b in view.tools.winfo_children():
            self.assertTrue(b.winfo_ismapped(), str(b))
            self.assertLessEqual(
                b.winfo_x() + b.winfo_reqwidth(), view.tools.winfo_width() + 2, str(b)
            )
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_reply_detail_is_read_only_and_searchable(self):
        a = self.a
        a.d.add(selftest.JD)
        a.d.q("update jobs set state='已手投' where id=1")
        a.d.q(
            "insert into alerts values ('mail','2027-01-04T09:00','面试或进度','研究组','面试','已通知')"
        )
        a.d.q("insert into reply_meta values ('mail',1,'2027-01-04 08:36','邮件线程')")
        a.tabs.select(1)
        a.refresh()
        a.alerts.selection_set("mail")
        self.w.update()
        a.refresh()
        self.assertEqual(a.alerts.selection(), ("mail",))
        self.assertEqual(a.alerts.set("mail", "申请"), "#1")
        button(a.pages[1], "定位原申请").invoke()
        self.w.update()
        w = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        self.assertIn("#1", w.title())
        self.assertFalse(
            any(
                isinstance(v, ttk.Button) and "待发" in v.cget("text")
                for v in widgets(w)
            )
        )
        self.assertTrue(
            all(
                str(v.cget("state")) == "readonly"
                for v in widgets(w)
                if isinstance(v, ttk.Entry)
            )
        )
        w.destroy()
        a.done()
        self.assertFalse(a.alerts.get_children())
        a.include_done.set(True)
        a.refresh()
        self.assertEqual(a.alerts.get_children(), ("mail",))
        self.smtp.assert_not_called()
        self.imap.assert_not_called()

    def test_daily_preview_is_local(self):
        self.a.tabs.select(1)
        button(self.a.pages[1], "助理日报").invoke()
        self.w.update()
        dialog = next(v for v in self.w.winfo_children() if isinstance(v, tk.Toplevel))
        self.assertTrue(
            any(
                isinstance(v, tk.Text) and "优先岗位待勘误" in v.get("1.0", "end")
                for v in widgets(dialog)
            )
        )
        button(dialog, "清空时刻").invoke()
        button(dialog, "保存日报设置").invoke()
        self.smtp.assert_not_called()
        self.imap.assert_not_called()
        self.fatal.assert_not_called()

    def test_preview_and_safeguards(self):
        a = self.a
        a.tabs.select(7)
        self.w.update()
        prefs = a.pages[7]
        editor = next(
            v
            for v in widgets(prefs)
            if isinstance(v, ttk.Entry) and "示例证券" in v.get()
        )
        editor.delete(0, "end")
        editor.insert(0, "示例基金量化研究实习生")
        button(prefs, "试写").invoke()
        self.assertTrue(
            any(
                isinstance(v, tk.Text) and "示例基金量化研究" in v.get("1.0", "end")
                for v in widgets(prefs)
            )
        )
        button(prefs, "保存偏好").invoke()
        self.fatal.assert_not_called()
        a.enable.set(True)
        button(a.pages[2], "保存投递设置").invoke()
        self.fatal.assert_called_once()
        self.assertFalse(app.config(self.root)["自动投递"])
        self.assertFalse(a.d.secret.exists())
        self.assertEqual(a.d.q("select count(*) from jobs").fetchone()[0], 0)
        self.smtp.assert_not_called()
        self.imap.assert_not_called()


if __name__ == "__main__":
    unittest.main()
