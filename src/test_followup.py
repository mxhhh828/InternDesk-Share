"""跟进与日报只使用隔离台账和内存 SMTP。"""

import json
import tempfile
import unittest
from contextlib import ExitStack, closing, nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import board
import calendar_file
import daily
import desk
import followup as f
import reply_links
import transfer
from selftest import JD, FakeSMTP


class Follow(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        self.root = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        self.t = datetime(2027, 1, 4, 9, 10, tzinfo=f.CN)
        ctx.enter_context(patch("desk.now", side_effect=lambda: self.t))
        ctx.enter_context(
            patch("socket.socket", side_effect=AssertionError("离线模式"))
        )
        self.out = FakeSMTP()
        self.c = desk.config(desk.BASE)
        self.c.update(
            姓名="测试申请人",
            学校="测试学校",
            电话="000",
            邮箱="student@163.com",
            接收通知="helper@company.local",
            来源=[],
            助理日报时刻="",
            自动投递=False,
            群聊导出目录="",
            微信通知名单=[],
            独立群窗口=False,
            补充放行规则=[],
            允许自动投递域名=["company.local"],
        )
        self.save_settings()
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nmock\n%%EOF")
        self.d = d = ctx.enter_context(closing(desk.Desk(self.root)))
        d.add(JD)
        d.q(
            "insert into alerts values ('a',?,'面试或进度','示例证券','不可外发的原信','已通知')",
            (self.t.isoformat(),),
        )
        d.q("insert into reply_meta values ('a',1,'2027-01-04 09:00','邮件线程')")
        self.when = f.minute(self.t + timedelta(hours=2))
        self.fields = dict(
            job_id=1,
            reply_uid="a",
            step="面试",
            due=self.when,
            note="仅限本机 https://private.example.org/ 会议号 12345",
            lead=30,
            mail=True,
            expected_contact=f.contact(self.c),
        )

    def save_settings(self):
        (self.root / "设置.json").write_text(json.dumps(self.c), encoding="utf8")

    def add(self, **change):
        return f.save(self.d, self.t, **{**self.fields, **change})

    def test_link_and_relay_are_independent_from_completion(self):
        i = self.add()
        self.assertEqual(f.linked(self.d, "a")["id"], i)
        self.assertEqual(self.d.q("select state from alerts").fetchone()[0], "已通知")
        before = f.get(self.d, i)
        self.add(old=before, relayed=True)
        self.assertEqual(self.d.q("select state from alerts").fetchone()[0], "已处理")
        self.assertTrue(f.get(self.d, i)["relayed"])
        self.assertEqual(f.get(self.d, i)["state"], f.ACTIVE)
        with self.assertRaisesRegex(ValueError, "更新"):
            self.add(old=before)
        with self.assertRaises(ValueError):
            self.add()
        with self.assertRaises(ValueError):
            self.add(old=f.get(self.d, i), job_id=0)
        f.finish(self.d, f.get(self.d, i), self.t)
        self.assertFalse(list(f.listing(self.d, self.t, self.c)))
        self.assertEqual(f.get(self.d, i)["notice"], f.LOCAL)
        f.finish(self.d, f.get(self.d, i), self.t)
        self.assertTrue(f.linked(self.d, "a"))
        self.assertFalse(f.due_rows(self.d, self.c, self.t + timedelta(hours=2)))

    def test_reassign_conflict_rejects_all_then_recover(self):
        d = self.d
        d.add(JD.replace("sandbox", "other"))
        d.add(JD.replace("sandbox", "pending"))
        d.q("update jobs set state='已投',sent=? where id=1", (self.t.isoformat(),))
        d.q("update jobs set state='已手投' where id=2")
        attached = self.add()
        clash = self.add(reply_uid="", job_id=2, mail=False)
        original = reply_links.read(d, "a")
        with self.assertRaisesRegex(ValueError, "相同时间"):
            reply_links.move(d, original, 2, self.t)
        self.assertEqual(original, reply_links.read(d, "a"))
        self.assertIsNone(d.q("select 1 from reply_original").fetchone())
        with self.assertRaisesRegex(ValueError, "只能关联"):
            reply_links.move(d, original, 3, self.t)
        f.finish(d, f.get(d, clash), self.t)
        choices = reply_links.roles(d, "#2")
        self.assertEqual(len(choices), 1)
        self.assertEqual(len(reply_links.roles(d, "company.local")), 2)
        reply_links.move(d, original, 2, self.t, selected=choices[0])
        after = reply_links.read(d, "a")
        self.assertEqual(
            (after.job_id, after.method, after.state), (2, reply_links.MANUAL, "已通知")
        )
        self.assertEqual(f.get(d, attached)["job_id"], 2)
        self.assertEqual(f.get(d, attached)["notice"], f.LOCAL)
        self.assertFalse(f.due_rows(d, self.c, self.t + timedelta(days=2)))
        with self.assertRaisesRegex(ValueError, "变化"):
            reply_links.move(d, original, 0, self.t)
        reply_links.move(d, after, 0, self.t)
        loose = reply_links.read(d, "a")
        self.assertEqual(loose.job_id, 0)
        self.assertEqual(loose.role, "")
        self.assertEqual(f.get(d, attached)["job_id"], 0)
        self.assertIn("待核对", loose.kind)
        snapshot = transfer.snapshot(d)
        dest = self.root / "转移匹配"
        dest.mkdir()
        with closing(desk.Desk(dest)) as new:
            transfer.transfer_rows(new, snapshot)
            reply_links.move(new, reply_links.read(new, "a"), None, self.t)
            orig = reply_links.read(new, "a")
            self.assertEqual(
                (orig.job_id, orig.kind, orig.role, orig.method, orig.original),
                (1, original.kind, original.role, original.method, None),
            )
            self.assertEqual(f.get(new, attached)["job_id"], 1)
            self.assertEqual(f.get(new, attached)["notice"], f.LOCAL)

    def test_old_rows_without_meta_recover_and_notification_is_separate(self):
        d = self.d
        d.q("update jobs set state='已投',sent=?", (self.t.isoformat(),))
        d.q("delete from reply_meta")
        d.q("update alerts set state='仅本机',kind='待核对 · 面试或进度',role=''")
        old = reply_links.read(d, "a")
        reply_links.move(d, old, 1, self.t)
        linked = reply_links.read(d, "a")
        self.assertEqual(linked.kind, "面试或进度")
        self.assertEqual(linked.state, "仅本机")
        d.notify(self.c, self.out)
        self.assertFalse(self.out.letters)
        reply_links.move(d, linked, None, self.t)
        self.assertEqual(old, reply_links.read(d, "a"))
        self.assertFalse(d.q("select 1 from reply_meta").fetchone())

    def test_change_helper_and_late_notification(self):
        d = self.d
        d.q("update alerts set state='待通知'")
        original = f.contact(self.c)
        reply_links.bind(d, "a", self.c)
        self.c["接收通知"] = "next@company.local"
        self.save_settings()
        d.notify(self.c, self.out)
        self.assertFalse(self.out.letters)
        blocked = reply_links.read(d, "a")
        self.assertEqual(blocked.state, reply_links.HOLD)
        self.assertEqual(board.snapshot(d, self.c, self.t).replies["对象已变更"], ["a"])
        with self.assertRaisesRegex(ValueError, "地址"):
            reply_links.requeue(d, blocked, original)
        reply_links.requeue(d, blocked, f.contact(self.c))
        with self.assertRaisesRegex(ValueError, "处理"):
            reply_links.requeue(d, blocked, f.contact(self.c))
        d.notify(self.c, self.out)
        d.notify(self.c, self.out)
        self.assertEqual(len(self.out.letters), 1)
        self.assertEqual(str(self.out.letters[0]["To"]), self.c["接收通知"])
        self.assertNotIn("不可外发", self.out.letters[0].get_content())
        d.q("insert into alerts values ('old','','招聘回信','','','待通知')")
        self.assertEqual(
            reply_links.stop_misdirected(d, self.c, include_unbound=True), 1
        )
        self.assertEqual(reply_links.read(d, "old").state, reply_links.HOLD)

    def test_schedule_restarts_and_content(self):
        i = self.add()
        second = self.add(reply_uid="", step="补交材料")
        self.assertFalse(f.due_rows(self.d, self.c, self.t + timedelta(minutes=89)))
        self.t += timedelta(minutes=90)
        self.assertEqual(len(f.due_rows(self.d, self.c, self.t)), 2)
        f.deliver(self.d, self.c, self.t, self.out)
        with closing(desk.Desk(self.root)) as d2:
            f.deliver(d2, self.c, self.t + timedelta(minutes=2), self.out)
        self.assertEqual(len(self.out.letters), 1)
        msg = self.out.letters[0]
        self.assertEqual(str(msg["To"]), self.c["接收通知"])
        self.assertFalse(list(msg.iter_attachments()))
        body = msg.get_content()
        for phrase in (
            "申请 #1",
            "跟进 #" + str(second),
            "补交材料",
            self.when,
            "面试",
        ):
            self.assertIn(phrase, body)
        for phrase in (
            "不可外发",
            "https:",
            "12345",
            "@",
            "示例证券",
            "测试申请人",
            "华泰证券",
            "仅限本机",
        ):
            self.assertNotIn(phrase, body)
        self.assertEqual(f.get(self.d, i)["notice"], f.NOTIFIED)
        with self.assertRaises(ValueError):
            self.add(old=f.get(self.d, i))
        self.add(old=f.get(self.d, i), mail=False, note="修改了备注")
        self.assertEqual(f.get(self.d, i)["notice"], f.NOTIFIED)

    def test_duplicate_guard_and_repeated_interviews(self):
        i = self.add()
        with self.assertRaisesRegex(ValueError, "相同时间"):
            self.add(reply_uid="")
        other = self.add(reply_uid="", due="2027-01-11 12:00")
        with self.assertRaisesRegex(ValueError, "相同时间"):
            self.add(reply_uid="", old=f.get(self.d, other))
        self.assertEqual(
            [r["id"] for r in f.listing(self.d, self.t, self.c, job_id=1)], [i, other]
        )
        self.assertFalse(list(f.listing(self.d, self.t, self.c, job_id=2)))
        f.finish(self.d, f.get(self.d, i), self.t)
        self.add(reply_uid="")
        with self.assertRaisesRegex(ValueError, "相同时间"):
            f.finish(self.d, f.get(self.d, i), self.t)
        with self.assertRaises(ValueError):
            self.add(reply_uid="", step="补交材料", due=None, mail=False)

    def test_ics_is_private_stable_utc_and_cross_machine(self):
        i = self.add(due="2027-01-05 00:03")
        r = f.get(self.d, i)
        p = self.root / "私人日历.ics"
        calendar_file.write(self.d, r, self.t, p)
        data = p.read_bytes()
        for line in data.split(b"\r\n"):
            self.assertLessEqual(len(line), 75)
            line.decode("utf8")
        self.assertIn(b"\r\n ", data)
        text = data.decode().replace("\r\n ", "")
        for key in (
            "SUMMARY:面试 · 跟进 #1",
            "申请 #1",
            "北京时间 2027-01-05 00:03",
            "DTSTART:20270104T160300Z",
            "CLASS:PRIVATE",
            "UID:",
        ):
            self.assertIn(key, text)
        for key in (
            "ATTENDEE",
            "ORGANIZER",
            "URL:",
            "VALARM",
            "会议号",
            "http",
            "example.org",
            "示例证券",
            "测试",
            "@163.com",
            "助理邮箱",
        ):
            self.assertNotIn(key, text)
        for path in (p, p.with_suffix(".exe")):
            with self.assertRaises(ValueError):
                calendar_file.write(self.d, r, self.t, path)
        self.assertEqual(p.read_bytes(), data)
        self.add(old=r, due="2027-01-08 15:00")
        with self.assertRaisesRegex(ValueError, "更新"):
            calendar_file.export_bytes(self.d, r, self.t)
        dest = self.root / "转移"
        dest.mkdir()
        with closing(desk.Desk(dest)) as new:
            transfer.transfer_rows(new, transfer.snapshot(self.d))
            next_row = f.get(new, i)
            updated = calendar_file.export_bytes(new, next_row, self.t)
            self.assertEqual(
                data.split(b"UID:")[1].splitlines()[0],
                updated.split(b"UID:")[1].splitlines()[0],
            )
            self.assertIn(b"DTSTART:20270108T070000Z", updated)
            f.finish(new, next_row, self.t)
            with self.assertRaises(ValueError):
                calendar_file.export_bytes(new, f.get(new, i), self.t)
        with self.assertRaises(ValueError):
            calendar_file.fold("SUMMARY:Hello\r\nATTENDEE:")

    def test_unknown_resolution_and_rescheduled_notice(self):
        i = self.add()
        t = self.t + timedelta(minutes=91)
        with patch.object(self.out, "send_message", side_effect=TimeoutError()):
            with self.assertRaises(TimeoutError):
                f.deliver(self.d, self.c, t, self.out)
        self.add(old=f.get(self.d, i), mail=False, verified=False, note="修订")
        self.assertEqual(f.get(self.d, i)["notice"], f.UNSURE)
        self.add(old=f.get(self.d, i), mail=False, verified=True)
        self.assertEqual(f.get(self.d, i)["notice"], f.LOCAL)
        self.add(old=f.get(self.d, i))
        f.deliver(self.d, self.c, t, self.out)
        self.assertEqual(f.get(self.d, i)["notice"], f.NOTIFIED)
        self.add(old=f.get(self.d, i), mail=False, due="2027-01-05 11:10")
        self.assertEqual(f.get(self.d, i)["notice"], f.LOCAL)

    def test_result_unknown_does_not_repeat(self):
        i = self.add()
        self.t += timedelta(hours=1, minutes=40)
        with patch.object(self.out, "send_message", side_effect=TimeoutError()):
            with self.assertRaises(TimeoutError):
                f.deliver(self.d, self.c, self.t, self.out)
        orig = f.get(self.d, i)
        self.assertEqual(orig["notice"], f.UNSURE)
        f.deliver(self.d, self.c, self.t, self.out)
        self.assertFalse(self.out.letters)
        with self.assertRaisesRegex(ValueError, "核对"):
            self.add(old=orig)
        self.add(old=orig, verified=True)
        f.deliver(self.d, self.c, self.t, self.out)
        self.assertEqual(len(self.out.letters), 1)

    def test_missed_window_and_changed_address(self):
        i = self.add()
        self.t += timedelta(days=3)
        old = self.c.copy()
        self.c["接收通知"] = "new@company.local"
        self.save_settings()
        f.deliver(self.d, self.c, self.t, self.out)
        f.deliver(self.d, old, self.t, self.out)
        self.assertFalse(self.out.letters)
        self.assertEqual(f.status(f.get(self.d, i), self.t, self.c), "对象已变更")
        self.c = old
        self.save_settings()
        self.assertEqual(f.status(f.get(self.d, i), self.t, self.c), "已逾期")
        f.deliver(self.d, self.c, self.t, self.out)
        self.assertIn("已过原定时间", self.out.letters[0].get_content())

    def test_real_pulse_uses_opt_in_only(self):
        self.add()
        self.add(reply_uid="", mail=False, step="补交材料")
        self.t += timedelta(hours=2)
        self.d.secret.write_bytes(b"MOCK")
        self.d.value("scan", self.t.timestamp())
        with (
            patch("post.secret", return_value="test"),
            patch("post.smtp", return_value=nullcontext(self.out)),
            patch("post.imap", side_effect=AssertionError("不应登录")),
        ):
            self.d.run("pulse")
            self.d.run("pulse")
        self.assertEqual(len(self.out.letters), 1)
        self.assertIn("面试", self.out.letters[0].get_content())
        self.assertNotIn("补交材料", self.out.letters[0].get_content())

    def test_time_validation_and_unmatched(self):
        for bad in (
            dict(due="2027-02-29 17:00"),
            dict(due="1/04 11:10"),
            dict(due="2027-01-03 09:12"),
            dict(due=""),
            dict(step="答复\n审查"),
            dict(note="a" * 601),
            dict(job_id=2),
            dict(job_id=0, reply_uid=""),
            dict(expected_contact="invalid"),
        ):
            with self.assertRaises(ValueError):
                self.add(**bad)
        self.d.q(
            "insert into alerts values ('other',?,'待核对 · 面试或进度','','','仅本机')",
            (self.t.isoformat(),),
        )
        i = self.add(reply_uid="other", job_id=0, due="", mail=False)
        self.assertEqual(f.status(f.get(self.d, i), self.t, self.c), "时间待定")
        self.assertEqual(
            f.minute(datetime(2027, 1, 4, 18, 5, tzinfo=timezone.utc)),
            "2027-01-05 02:05",
        )
        self.assertEqual(f.default_step("退信"), "核对退信")

    def test_digest_and_board_use_same_definition(self):
        self.add(relayed=True)
        self.d.add(JD.replace("华泰证券", "美团互联网公司"))
        self.d.add(
            JD.replace("sandbox", "test2") + "\n截止 2027-01-04 09:29", reason="要看"
        )
        self.t += timedelta(minutes=30)
        w = board.snapshot(self.d, self.c, self.t)
        title, body = daily.overview(self.d, self.t)
        self.assertIn(f"今日新增 {len(w.segments['新增'])} 个岗位", body)
        self.assertIn(f"待勘误 {len(w.segments['待勘误'])}", title)
        self.assertIn("今天 #1", body)
        self.assertEqual(len(w.replies["待办"]), 0)
        self.assertIn("跟进/今天", {v.target for v in w.actions})
        self.assertNotIn("会议号", body)
        self.assertNotIn("原信内容", body)

    def test_backup_removes_pending_network_notice(self):
        i = self.add()
        dest = self.root / "恢复"
        dest.mkdir()
        snapshot = transfer.snapshot(self.d)
        with closing(desk.Desk(dest)) as new:
            transfer.transfer_rows(new, snapshot)
            item = f.get(new, i)
            self.assertEqual(item["notice"], f.LOCAL)
            self.assertEqual(item["receiver"], "")
            self.assertEqual(item["note"], self.fields["note"])
            self.assertEqual(item["due"], self.when)
