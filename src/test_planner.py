"""截止时间、真实调度与只读预演的对应关系。"""

import json
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import closing_time
import desk
import planner
from selftest import JD, FakeSMTP
from sources import CN


class Timing(unittest.TestCase):
    def setUp(self):
        self.t = datetime(2027, 1, 4, 9, 0, tzinfo=CN)
        self.cfg = desk.config(desk.BASE)
        self.cfg.update(
            姓名="小周",
            邮箱="test@163.com",
            接收通知="",
            有效至="2027-01-31",
            自动投递=True,
            来源=[],
            允许自动投递域名=["company.local"],
            发送时刻=["09:00", "14:05"],
            窗口分钟=45,
            单日上限=30,
            来源有效天数=14,
            休息日=[],
            补班日=[],
        )
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)
        self.save()
        (self.p / "简历.pdf").write_bytes(b"%PDF-1.7\nTEST\n%%EOF")
        d = self.d = desk.Desk(self.p)
        self.addCleanup(d.close)
        self.sink = FakeSMTP()
        d.value("hist", self.t.timestamp())
        mocked = patch("desk.now", side_effect=lambda: self.t)
        mocked.start()
        self.addCleanup(mocked.stop)

    def save(self):
        (self.p / "设置.json").write_text(json.dumps(self.cfg), encoding="utf8")

    def add(self, code, deadline=""):
        self.d.add(
            JD.replace("sandbox@", code + "@")
            + ("\n截止时间：" + deadline if deadline else "")
        )

    def preview(self):
        return planner.estimate(self.d, self.cfg, self.t)

    def test_unsaved_schedule_is_read_only(self):
        for i in range(7):
            self.add("trial" + str(i))
        plan = planner.preview(self.d, self.cfg, self.t, dict(单日上限=3))
        self.assertEqual(
            plan["days"], [("2027-01-04", 3), ("2027-01-05", 3), ("2027-01-06", 1)]
        )
        self.assertEqual(self.cfg["单日上限"], 30)
        self.assertEqual(desk.config(self.p)["单日上限"], 30)
        self.assertEqual(len(self.preview()), 7)
        opts = dict(发送时刻=["09:00", "09:01"], 窗口分钟=2)
        merged = planner.preview(self.d, self.cfg, self.t, opts)
        self.assertEqual(merged["capacity"], 3)
        self.assertTrue(merged["overlap"])
        for bad in (dict(自动投递=True), dict(发送时刻=["24:01"]), dict(单日上限=-1)):
            with self.assertRaises(ValueError):
                planner.preview(self.d, self.cfg, self.t, bad)

    def test_finance_tiers_affect_order_without_rejecting(self):
        for ix, role in enumerate(
            ("人力资源", "数据开发工程师", "债券承做", "新能源行研", "综合")
        ):
            self.d.add(
                JD.replace("新能源行研", role).replace("sandbox@", f"group{ix}@")
            )
        self.assertEqual([r.id for r in self.preview()], [4, 3, 5, 2, 1])
        self.assertEqual(
            [r.priority for r in self.preview()],
            ["优先", "金融业务", "其他金融", "技术与数据", "综合职能"],
        )
        self.d.q("update jobs set score=70 where score<100")
        self.d.q("update jobs set manual=1 where id=2")
        writes = self.d.db.total_changes
        self.assertEqual([r.id for r in self.preview()], [4, 3, 5, 2, 1])
        simulated = planner.preview(self.d, self.cfg, self.t, dict(仅自动投优先岗=True))
        self.assertEqual(
            (simulated["priority_only"], simulated["preferred"], simulated["held"]),
            (3, 1, 3),
        )
        self.assertEqual(self.d.db.total_changes, writes)
        with self.assertRaises(ValueError):
            planner.preview(self.d, self.cfg, self.t, dict(仅自动投优先岗="1"))
        self.assertTrue(all(r.when for r in self.preview()))

    def test_department_conflict_preserves_published_code(self):
        sample = JD.replace("新能源行研", "股权投资部-").replace(
            "姓名+学校+年级+到岗时间+实习时长", "研究院实习+姓名+学校+年级"
        )
        self.d.add(sample)
        j = self.d.q("select * from jobs").fetchone()
        self.assertEqual(j["state"], "待勘误")
        self.assertIn("股权投资", j["reason"])
        self.assertTrue(j["subject"].startswith("研究院实习+"))
        self.assertTrue(j["filename"].startswith("研究院实习+"))
        self.assertFalse(self.preview())
        self.assertFalse(
            desk.department_conflict("某基金 · 研究院实习生", "研究院实习+小周")
        )
        self.assertFalse(
            desk.department_conflict("某基金 · 股权投资部实习生", "投资实习+小周")
        )

    def test_date_not_fused_to_time(self):
        today = date(2026, 12, 28)
        for line, want in [
            ("截止时间：2027-01-04 17:00", "17:00"),
            ("投递截止至2027年1月4日17时30分", "17:30"),
            ("DDL：2027.01.04 12:30:00", "12:30"),
            ("截止日期：2027年1月4日 下午5点半", "17:30"),
            ("2027年1月4日（周一）下午 2:20前", "14:20"),
            ("即日起至2027年1月4日 24:00", "24:00"),
            ("申请截止日期 20270104 11:30", "11:30"),
            ("投递截止时间（北京时间）：2027-01-04 09:00", "09:00"),
            ("1月4日 17:00截止", "17:00"),
            ("DDL 2027-1-4 12:00 am", "00:00"),
        ]:
            self.assertEqual(
                closing_time.parse(line, today).label, "2027-01-04 " + want, line
            )
        for raw in [
            "1月15日前到岗",
            "工作时间：1月4日前后",
            "实习时间：2026.12-2027.4",
            "需在12月26日前入职",
        ]:
            self.assertEqual(closing_time.parse(raw, today).day, "", raw)
        for raw in [
            "截止日期：2027-02-29",
            "截止时间：2027-01-04 11:00-14:00",
            "截止时间：2027-01-04 24:30",
            "报名截止：2027/1/4 17:00（美东时间）",
            "截止时间 2027-1-4 晚上十二点",
            "截止日期：2027-01-04\n另一个岗位截止：2027-01-09",
        ]:
            self.assertEqual(closing_time.parse(raw, today).day, "?", raw)

    def test_today_deadline_applies_after_manual_approval(self):
        self.add("early", "2027-01-04 09:01")
        j = self.d.q("select * from jobs").fetchone()
        self.assertEqual(j["state"], "待发")
        self.d.edit(j["id"], j["addr"], j["subject"], j["filename"], j["body"])
        self.t += timedelta(minutes=1)
        self.assertIn("已过截止时刻", self.preview()[0].note)
        with self.assertRaisesRegex(ValueError, "已过截止时刻"):
            self.d.edit(j["id"], j["addr"], j["subject"], j["filename"], j["body"])
        self.d.send(self.cfg, self.sink)
        self.assertFalse(self.sink.letters)
        self.assertEqual(self.d.q("select state from jobs").fetchone()[0], "待勘误")

    def test_same_day_unknown_time_or_past_held(self):
        self.add("one", "2027-01-04")
        self.add("two", "2027-01-04 08:30")
        self.add("three", "2027-01-04 09:00")
        self.add("four", "2027-01-04 09:30")
        self.assertEqual(
            [r["state"] for r in self.d.q("select * from jobs order by id")],
            ["待勘误"] * 3 + ["待发"],
        )

    def test_actual_queue_matches_readonly_plan(self):
        self.cfg.update(单日上限=3, 窗口分钟=2, 休息日=["2027-01-05"])
        self.save()
        self.add("unbounded")
        self.add("next", "2027-1-7")
        self.add("near", "2027-1-4 09:30")
        self.add("late", "2027-1-4 14:00")
        self.add("evening", "2027-1-4 15:00")
        writes = self.d.db.total_changes
        with (
            patch("post.smtp", side_effect=AssertionError("必须离线")),
            patch("post.imap", side_effect=AssertionError("必须离线")),
        ):
            result = self.preview()
        self.assertEqual(self.d.db.total_changes, writes)
        self.assertEqual([r.id for r in result], [3, 4, 5, 2, 1])
        self.assertEqual(
            [r.when.strftime("%d %H:%M") if r.when else None for r in result],
            ["04 09:00", "04 09:01", "04 14:05", "06 09:00", "06 09:01"],
        )
        for row in result:
            self.t = row.when
            self.d.send(self.cfg, self.sink)
            self.assertEqual(
                self.d.q(
                    "select id from jobs where state='已投' order by sent desc limit 1"
                ).fetchone()[0],
                row.id,
            )
        self.assertEqual(len(self.sink.letters), 5)
        self.assertFalse(self.preview())

    def test_collision_slots_expiry_and_prior(self):
        self.cfg.update(
            窗口分钟=2, 发送时刻=["09:00", "09:01", "09:02"], 有效至="2027-01-04"
        )
        self.save()
        self.add("history")
        self.d.q(
            "insert into history values('id','history@company.local','先前申请','模拟岗位')"
        )
        self.d.value("lastsend", self.t.replace(second=35).timestamp())
        for i in range(5):
            self.add("t" + str(i))
        result = self.preview()
        self.assertIn("同一邮箱", result[0].note)
        self.assertEqual([item.when.minute for item in result if item.when], [1, 2, 3])
        self.assertEqual([item.note for item in result[-2:]], ["有效期内已无时段"] * 2)
        self.assertIn("预演", planner.summary(self.d, self.cfg, self.t))
        self.assertFalse(self.sink.letters)

    def test_personal_documents_changed(self):
        self.add("invest")
        (self.p / "简历.pdf").write_bytes(b"%PDF-1.7\nTEST2\n%%EOF")
        row = self.preview()[0]
        self.assertIsNone(row.when)
        self.assertIn("简历或设置", row.note)
        self.assertEqual(self.d.q("select state from jobs").fetchone()[0], "待发")
