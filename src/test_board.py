"""本机工作台取数口径、按来源归属以及异常时的显示。不访问邮箱或网站。"""

import json
import tempfile
import unittest
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import board
import board_detail
import contact_choices as choices
import desk
import followup
import intake
import outcomes
import source_watch
import transfer
from selftest import JD
from sources import CN


class Workbench(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        ctx.enter_context(
            patch("socket.socket", side_effect=AssertionError("不访问网络"))
        )
        self.p = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        cfg = self.cfg = desk.config(desk.BASE)
        self.listing = {"mode": "列表", "url": "https://example.org/jobs?type=1"}
        self.second = {"mode": "列表", "url": "https://example.org/jobs?type=2"}
        cfg.update(
            姓名="测试同学",
            学校="示例高校",
            邮箱="student@163.com",
            电话="000",
            来源=[self.listing, self.second],
            允许自动投递域名=["company.local"],
            自动投递=False,
            独立群窗口=False,
            群聊导出目录="",
            微信通知名单=[],
            接收通知="",
            助理日报时刻="",
            补充放行规则=[],
        )
        (self.p / "设置.json").write_text(json.dumps(cfg), encoding="utf-8")
        (self.p / "简历.pdf").write_bytes(b"%PDF-1.7\nTEST\n%%EOF")
        self.t = datetime(2027, 1, 4, 9, 1, tzinfo=CN)
        ctx.enter_context(patch("desk.now", side_effect=lambda: self.t))
        self.db = ctx.enter_context(closing(desk.Desk(self.p)))

    def take(self, days=1):
        before = self.db.db.total_changes
        b = board.snapshot(self.db, self.cfg, self.t, days)
        self.assertEqual(self.db.db.total_changes, before)
        self.assertFalse(self.db.db.in_transaction)
        return b

    def test_feedback_distinct_and_dates(self):
        d = self.db
        self.scan(
            self.listing, *(JD.replace("sandbox", "one" + str(i)) for i in range(1, 6))
        )
        self.scan(
            self.second, *(JD.replace("sandbox", "two" + str(i)) for i in range(6, 11))
        )
        self.assertEqual(d.q("select count(*) from jobs").fetchone()[0], 10)
        day = self.t - timedelta(days=7, hours=1)
        d.q("update jobs set state='已投',sent=? where id<=8", (day.isoformat(),))
        d.q("update jobs set state='已手投' where id=9")
        for i, (jid, kind) in enumerate(
            (
                (1, "招聘回信"),
                (1, "面试或进度"),
                (1, "面试或进度"),
                (2, "自动回复"),
                (3, "疑似退信"),
                (4, "未通过"),
                (0, "待核对 · 面试或进度"),
                (9, "招聘回信"),
            )
        ):
            d.q(
                "insert into alerts values(?,?,?,?,?,?)",
                (str(i), desk.stamp(), kind, "测试岗位", "原信", "已处理"),
            )
            d.q("insert into reply_meta values(?,?,?,?)", (str(i), jid, "", "邮件线程"))
        followup.save(d, self.t, job_id=8, step="面试")
        for step in ("获邀面试", "参加面试", "获得录用", "接受录用"):
            outcomes.record(d, 6, step, self.t.date().isoformat(), self.t)
        total = d.db.total_changes
        all_rows = outcomes.collect(d, self.take())
        self.assertEqual(total, d.db.total_changes)
        self.assertEqual(len(all_rows), 9)
        self.assertEqual(len(outcomes.select(all_rows, self.t, 0)), 9)
        self.assertEqual(len(outcomes.select(all_rows, self.t, 7)), 0)
        items = outcomes.select(all_rows, self.t, 30)
        self.assertEqual(len(items), 8)

        def ids(metric):
            return {r.id for r in outcomes.select(all_rows, self.t, 30, metric=metric)}

        self.assertEqual(ids("招聘回信"), {1, 4})
        self.assertEqual(ids("疑似退信"), {3})
        self.assertEqual(ids("有进度提示"), {1})
        self.assertEqual(ids("面试"), {6})
        self.assertEqual(ids("录用"), {6})
        self.assertEqual(ids("七天未回"), {2, 5, 7})
        self.assertEqual(ids("仅自动回复"), {2})
        by = outcomes.grouped(items)
        self.assertEqual(len(by), 2)
        for channel, count in by.items():
            self.assertEqual(
                count, outcomes.counts(outcomes.select(all_rows, self.t, 30, channel))
            )
        self.assertEqual(outcomes.rate(0, 0), "—")
        self.assertEqual(outcomes.rate(2, 8), "25.0%")
        self.assertEqual(outcomes.counts(all_rows)["手投日期待补"], 1)
        self.assertEqual(outcomes.counts(all_rows)["招聘回信"], 3)

    def test_manual_confirmation_correction_and_restore(self):
        d = self.db
        d.add(JD)
        row = d.q("select * from jobs").fetchone()
        args = [row[k] for k in ("id", "addr", "subject", "filename", "body")]
        with self.assertRaises(ValueError):
            outcomes.record(d, 1, "获得录用", "2027-01-03", self.t)
        d.edit(*args, "已手投")
        self.assertEqual(outcomes.collect(d, self.take())[0].day, "2027-01-04")
        outcomes.hand_date(d, 1, "2027-01-04", "2026-12-30", self.t)
        d.edit(*args, "已手投")
        self.assertEqual(outcomes.collect(d, self.take())[0].day, "2026-12-30")
        with self.assertRaisesRegex(ValueError, "变化"):
            outcomes.hand_date(d, 1, "2027-01-04", "2026-12-31", self.t)
        outcomes.record(d, 1, "参加面试", "2027-01-02", self.t)
        for value in ("2027-01-05", "2027-02-29", "1月3日", "2026-12-29", "2027-01-02"):
            with self.assertRaises(ValueError):
                outcomes.record(d, 1, "参加面试", value, self.t)
        with self.assertRaises(ValueError):
            outcomes.hand_date(d, 1, "2026-12-30", "2027-01-03", self.t)
        outcomes.record(d, 1, "明确未通过", "2027-01-04", self.t)
        rec = outcomes.collect(d, self.take())[0]
        self.assertTrue({"面试", "明确未通过"}.issubset(rec.metrics))
        snap = transfer.snapshot(d)
        new_root = self.p / "交接"
        new_root.mkdir()
        with closing(desk.Desk(new_root)) as moved:
            transfer.transfer_rows(moved, snap)
            new = outcomes.collect(moved, board.snapshot(moved, self.cfg, self.t))[0]
            self.assertEqual(new.marks, rec.marks)
            self.assertEqual(new.day, rec.day)
        outcomes.remove(d, rec.marks[-1])
        self.assertEqual(outcomes.collect(d, self.take())[0].stage, "参加面试")
        with self.assertRaisesRegex(ValueError, "记录已变化"):
            outcomes.remove(d, rec.marks[-1])

    def scan(self, source, *items, fail=False):
        m = source_watch.Round(self.db, source, desk.stamp)
        for text in items:
            m.receive(text, "https://example.org/records/1", "", self.cfg)
        m.finish(fail)

    def test_single_channel_does_not_postpone_full_scan_or_pick_articles(self):
        expected = intake.web(self.second, "").channel
        steps = []
        self.db.web_progress = steps.append
        self.db.value("net", "195")
        with (
            patch("sources.online") as fn,
            patch.object(self.db, "article_batch") as articles,
        ):
            self.db.run("web_one/" + expected)
            self.assertEqual(fn.call_count, 1)
            self.assertEqual(fn.call_args.args[0], self.second)
            self.assertTrue(steps[0]["single"])
            self.assertEqual(steps[0]["count"], 1)
            self.assertIsNone(steps[-1])
            self.assertEqual(self.db.value("net"), "195")
            articles.assert_not_called()
        self.assertEqual(self.take().total_ok, 1)
        self.second["enabled"] = False
        with patch("sources.online") as fn:
            self.db.online(self.cfg, True)
            self.assertEqual(fn.call_count, 1)
            with self.assertRaises(ValueError):
                self.db.online(self.cfg, only=expected)
        b = self.take()
        self.assertEqual(b.disabled, 1)
        self.assertEqual(len(b.online), 1)
        self.assertEqual(b.channels[expected].status, "已停用")

    def test_live_progress_includes_failed_and_deduplicates(self):
        steps = []
        self.db.web_progress = steps.append
        c = self.cfg.copy()
        c["来源"] = [
            dict(self.listing, url="https://other.example.org/jobs"),
            self.second,
            self.second.copy(),
        ]
        with patch("sources.online", side_effect=[TimeoutError(), None]):
            self.db.online(c, True)
        self.assertEqual(
            [(v["checked"], v["count"], v["single"]) for v in steps if v],
            [(0, 2, False), (1, 2, False)],
        )
        self.assertEqual(
            [step["current"] for step in steps if step],
            ["other.example.org", "example.org"],
        )
        self.assertIsNone(steps[-1])

    def test_history_of_zero_duplicate_and_failure(self):
        r = source_watch.Round(self.db, self.listing, desk.stamp)
        uid = r.ref.channel
        self.assertEqual(
            next(source_watch.batches(self.db, uid, self.t))["status"], "检查中"
        )
        r.seen("key-a", "1")
        self.assertTrue(r.seen("key-a"))
        self.assertFalse(r.seen("key-b"))
        r.receive(JD, "https://example.org/1", "", self.cfg)
        r.receive(JD, "https://example.org/1", "", self.cfg)
        r.receive(
            JD.replace("sandbox", "other"), "https://example.org/2", "核对", self.cfg
        )
        r.report(
            "2 条。详见 https://example.org/?secret=notshown 支持 help@company.local"
        )
        self.t += timedelta(seconds=71)
        r.finish(False)
        r2 = source_watch.Round(self.db, self.listing, desk.stamp)
        r2.finish(True, "网络异常 token=ignoreme")
        failed, good = list(source_watch.batches(self.db, uid, self.t))
        self.assertEqual(failed["status"], "采集异常")
        self.assertNotIn("ignoreme", failed["problem"])
        self.assertNotIn("notshown", good["note"])
        self.assertNotIn("@", good["note"])
        self.assertEqual(
            [
                good[k]
                for k in (
                    "seconds",
                    "examined",
                    "cached",
                    "posts",
                    "nd",
                    "priority",
                    "held",
                )
            ],
            [71, 2, 1, 3, 2, 2, 1],
        )
        self.assertEqual(self.take().jobs[1]["batch"], good["batch"])

    def test_private_feed_is_not_public_jd_source(self):
        feed = {"mode": "订阅", "url": "https://example.org/private/hiddenfeed"}
        r = source_watch.Round(self.db, feed, desk.stamp)
        r.receive(JD, feed["url"], "网络来源，核对时间、机构及投递方式", self.cfg)
        self.assertNotIn("hiddenfeed", self.db.q("select src from jobs").fetchone()[0])
        self.assertNotIn("hiddenfeed", r.target)

    def test_paused_site_holds_unreviewed_draft(self):
        self.scan(self.listing, JD)
        j, cut = self.db.ranked()[0]
        self.listing["enabled"] = False
        cause = self.db.pending_reason(
            self.cfg, j, self.db.profile(self.cfg), self.t, cut
        )
        self.assertIn("停用", cause)
        self.assertEqual(
            len(self.take().channels[intake.web(self.listing, "").channel].added), 1
        )
        self.listing.update(enabled=True, alias="行业研究组")
        self.assertEqual(
            self.db.pending_reason(self.cfg, j, self.db.profile(self.cfg), self.t, cut),
            "",
        )
        self.assertEqual(self.take().online[0].name, "行业研究组")

    def test_compare_pending_only_and_restore(self):
        for n in range(5):
            self.db.add(JD.replace("新能源", str(n) + "号"), reason="请对照原文")
        self.db.q("update jobs set manual=1 where id=3")
        self.db.q("update jobs set state='待发' where id=4")
        self.db.q("update jobs set state='备选' where id=5")
        b = self.take()
        [addr] = list(b.contacts)
        self.assertIn("同邮箱", {a.target for a in b.actions})
        before = choices.details(self.db, addr, b.contacts[addr])
        self.assertEqual(len(before), 5)
        self.assertEqual(choices.change(self.db, addr, before, 1, self.t), 1)
        middle = choices.details(self.db, addr, b.contacts[addr])
        self.assertEqual(middle[2]["state"], "备选")
        self.assertEqual(
            [middle[i]["state"] for i in (1, 3, 4, 5)],
            ["待勘误", "待勘误", "待发", "备选"],
        )
        self.assertEqual(self.take().segments["待勘误"], [3, 1])
        with self.assertRaises(ValueError):
            choices.change(self.db, addr, before, 1, self.t)
        self.assertEqual(choices.change(self.db, addr, middle, 1, self.t, True), 1)
        self.assertEqual(choices.details(self.db, addr, b.contacts[addr]), before)

    def test_overlap_includes_cc_and_uncertain(self):
        addr = "sandbox@company.local"
        self.db.add(JD)
        self.db.add(JD.replace("新能源", "生物医药") + "\n请抄送至 copy@company.local")
        self.db.edit(2, addr + ",copy@company.local", "主题", "附件.pdf", "正文")
        self.assertEqual(choices.lookup(self.db, addr)["待发"], [2])
        self.assertEqual(choices.lookup(self.db, "copy@company.local")["待发"], [2])
        self.db.q("update jobs set state='待核实' where id=2")
        with self.assertRaisesRegex(ValueError, "未明"):
            self.db.edit(1, addr, "主题2", "简历.pdf", "正文")
        self.db.q("insert into history values('abc',?,'测试标题','实习')", (addr,))
        self.assertEqual(choices.lookup(self.db, addr)["历史"], 1)
        self.assertEqual(choices.lookup(self.db, addr)["未决"], 1)
        self.assertNotIn(addr, choices.note(choices.lookup(self.db, addr)))

    def test_new_today_vs_rescan_vs_stale(self):
        t = self.t
        self.scan(self.listing, JD, JD)
        self.scan(self.second, JD, JD.replace("sandbox", "second"))
        b = self.take()
        self.assertEqual([ch.added for ch in b.online], [[1], [2]])
        self.assertEqual([ch.latest for ch in b.online], [[1], [2]])
        self.assertEqual(b.total_ok, 2)
        self.t += timedelta(minutes=15)
        self.scan(self.listing, JD, JD + "\n另一个来源的转发")
        self.scan(self.second, fail=True)
        b = self.take()
        self.assertEqual(len(b.jobs), 3)
        self.assertEqual([ch.latest_label for ch in b.online], ["0", "—"])
        self.assertEqual([len(ch.added) for ch in b.online], [1, 1])
        self.assertEqual(b.total_ok, 1)
        self.assertEqual(b.online[1].status, "采集异常")
        self.assertEqual(len(b.segments["新增"]), 2)
        self.t = t + timedelta(days=2)
        b = self.take()
        self.assertEqual([ch.count_label for ch in b.online], ["—", "—"])
        self.assertFalse(b.segments["新增"])
        self.assertEqual(len(b.segments["待发"]), 2)
        self.assertEqual(b.online[0].status, "记录过期")
        b = self.take(7)
        self.assertEqual([len(ch.added) for ch in b.online], [1, 1])
        self.assertEqual(
            sum(len(ch.added) for ch in b.channels.values()), len(b.segments["新增"])
        )
        self.assertEqual(b.trend["2027-01-04"]["new"], 2)

    def test_different_sources_initial_state_and_week_boundary(self):
        self.t = self.t.replace(hour=23, minute=59)
        d = self.db
        d.add(JD)
        d.add(JD.replace("sandbox", "supp"), "文件.txt")
        d.add(
            JD.replace("sandbox", "msg"),
            "微信通知 · 行研组",
            "通知可能截断，请核对原文",
        )
        d.add(
            JD.replace("sandbox", "mail"), "邮箱补充", "邮箱补充，请核对招聘地址和原文"
        )
        self.t += timedelta(minutes=1)
        d.add(JD.replace("sandbox", "file"), "导出.txt", tracking=intake.GROUP)
        d.add(
            JD.replace("sandbox", "stale"),
            "导出.txt",
            desk.chat_export.OLD_NOTE,
            tracking=intake.GROUP,
        )
        b = self.take()
        self.assertEqual(b.segments["新增"], [5])
        self.assertEqual(b.channels[intake.GROUP.channel].added, [5])
        for n, expected in ((1, 1), (7, 5), (30, 5)):
            snap = self.take(n)
            self.assertEqual(
                sum(len(ch.added) for ch in snap.channels.values()), expected
            )
            self.assertEqual(len(snap.segments["新增"]), expected)
        d.q("update jobs set state='重复' where id=1")
        b = self.take(7)
        self.assertEqual(len(b.segments["新增"]), 4)
        self.t += timedelta(days=6)
        self.assertEqual(self.take(7).segments["新增"], [5])

    def test_today_journal_manual_ack_and_reply_is_not_email_body(self):
        d = self.db
        d.add(JD)
        d.add(JD.replace("sandbox", "more"))
        self.t += timedelta(days=1)
        d.q("update jobs set state='已投',sent=? where id=1", (desk.stamp(),))
        d.q("update jobs set state='待核实',sent=? where id=2", (desk.stamp(),))
        for i, (kind, state) in enumerate(
            [
                ("面试或进度", "已通知"),
                ("自动回复", "已处理"),
                ("疑似退信", "通知待核实"),
            ]
        ):
            d.q(
                "insert into alerts values(?,?,?,?,?,?)",
                (str(i), desk.stamp(), kind, "模拟岗位", "DO_NOT_DISPLAY", state),
            )
        b = self.take()
        self.assertEqual(b.segments["已投"], [1])
        self.assertEqual(b.segments["待核实"], [2])
        self.assertEqual(len(b.replies["待办"]), 2)
        self.assertEqual(len(b.replies["新增"]), 3)
        self.assertEqual(b.replies["面试"], ["0"])
        self.assertEqual(b.actions[0].target, "信/面试")
        self.assertEqual(b.quota - b.left, 2)
        self.assertNotIn("DO_NOT_DISPLAY", str(b.alerts))
        self.assertEqual(sum(r["sent"] for r in b.trend.values()), 1)

    def test_current_period_deadlines(self):
        d = self.db
        for i, cut in enumerate(
            ["2027-01-04 09:00", "2027-01-05", "2027-01-07", "2027-01-08"]
        ):
            d.add(
                JD.replace("sandbox", "cut" + str(i)) + "\n截止时间：" + cut,
                "邮箱补充",
                "原文待核对",
            )
        b = self.take()
        self.assertEqual(b.segments["已过期"], [1])
        self.assertEqual(b.segments["临期勘误"], [2, 3])
        self.assertEqual(len(b.segments["待勘误"]), 3)
        self.assertTrue(all(j in b.segments["待勘误"] for j in b.segments["临期勘误"]))

    def test_display_cache_check_all_deadline_inputs(self):
        import closing_time

        d = self.db
        d.add(JD + "\n截止日期 2027-01-04 09:20", "邮箱补充", "检查")
        d.q("update jobs set state='待发'")
        with patch("board.closing_time.for_job", wraps=closing_time.for_job) as parse:
            b = self.take()
            self.assertNotIn(1, b.segments["已过期"])
            self.assertEqual(b.jobs[1]["due"], "2027-01-04 09:20")
            self.take()
            self.assertEqual(parse.call_count, 1)
            self.t = self.t.replace(minute=20)
            self.assertIn(1, self.take().segments["已过期"])
            self.assertEqual(parse.call_count, 1)
            with closing(desk.Desk(self.p)) as other:
                other.q("update jobs set raw=replace(raw,'09:20','09:35')")
            b = self.take()
            self.assertNotIn(1, b.segments["已过期"])
            self.assertEqual(b.jobs[1]["due"], "2027-01-04 09:35")
            self.assertEqual(parse.call_count, 2)
            self.assertEqual(d.ranked()[0][1].label, "2027-01-04 09:35")
            self.assertEqual(parse.call_count, 3)
            d.q("update jobs set created='2026-12-29 08:30:00'")
            self.take()
            self.assertEqual(parse.call_count, 4)
            d.q("update jobs set due='2027-01-05'")
            self.assertEqual(self.take().jobs[1]["due"], "?")
            self.assertEqual(parse.call_count, 5)
        self.assertNotIn("新能源", str(d.display_deadlines))

    def test_unseen_and_legacy_and_feed(self):
        feed = {"mode": "订阅", "url": "https://private.example.org/rss?token=secret"}
        self.cfg["来源"].append(feed)
        self.scan(self.listing)
        b = self.take()
        self.assertEqual([r.count_label for r in b.online], ["0", "—", "—"])
        self.assertFalse(board_detail.can_open(b.online[2]))
        d = self.db
        d.add(JD, "https://example.org/records/12")
        d.q("delete from job_sources")
        b = self.take()
        self.assertEqual([len(r.total) for r in b.online], [0, 0, 0])
        self.assertTrue(b.jobs[1]["channel"].startswith("legacy/"))
        self.assertEqual(len(b.segments["新增"]), 1)
        self.assertEqual(sum(len(ch.added) for ch in b.channels.values()), 1)
        self.assertFalse(d.q("select 1 from job_sources").fetchone())

    def test_web_navigation_restricted_to_selected_https(self):
        for url in (
            "file:///C:/secret",
            "http://example.org",
            "https://localhost/s",
            "https://127.0.0.1",
            "https://example.org:999/a",
            "https://example.org@evil.net/",
            "https://evil.net/?auth=secret",
            "https://test.local",
            "javascript:alert(1)",
            "https://example.org/ok\nbad",
            "https://[::1]/x",
        ):
            self.assertFalse(board_detail.public_link(url), url)
        good = "https://career.example.org/search?category=1"
        self.assertTrue(board_detail.public_link(good))
        with (
            patch("webbrowser.open", return_value=True) as op,
            patch("tkinter.messagebox.askyesno", return_value=False),
        ):
            board_detail.go(good, None)
            op.assert_not_called()
            board_detail.go(good, None, known=True)
            op.assert_called_once_with(good, new=2)
