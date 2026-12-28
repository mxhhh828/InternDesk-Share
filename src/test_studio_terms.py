"""Synthetic profile + in-memory job queue. No files, credentials or outbound sends."""

import json
import sqlite3
import sys
import unittest
from contextlib import nullcontext
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import studio_terms as st

NOW = datetime(2026, 12, 27, 11, 36)
CREATED = NOW.isoformat()
WINTER = st.preset("winter", 2027)


def config(arrival="一月中下旬", pick=None):
    return {
        "到岗": arrival,
        st.FIELD: {**(pick or WINTER), "version": "f" * 24},
        "自动投递": False,
    }


def moment(t=NOW):
    return SimpleNamespace(time=t, day=t.date().isoformat())


class Queue:
    """Exercise real SQL transactions without touching the workstation's database."""

    root = None
    lock = staticmethod(nullcontext)

    def __init__(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.q = self.db.execute
        self.q("create table jobs (id integer primary key,role,raw,created,state,src)")
        self.q("create table kv (k primary key,v)")
        self.log = Mock()

    def value(self, k, v=None):
        if v is not None:
            self.q("insert or replace into kv values (?,?)", (k, v))
        row = self.q("select v from kv where k=?", (k,)).fetchone()
        return row[0] if row else ""

    def add(self, raw, role="金融研究助理", state="待发", created=CREATED):
        uid = self.q(
            "insert into jobs(role,raw,created,state) values (?,?,?,?)",
            (role, raw, created, state),
        ).lastrowid
        return self.q("select * from jobs where id=?", (uid,)).fetchone()


class Targets(unittest.TestCase):
    def test_defaults_roll_and_leap_day(self):
        self.assertEqual(st.defaults(NOW.date())[0], WINTER)
        self.assertEqual(st.defaults(date(2028, 2, 29))[0]["end"], "2028-02-29")
        self.assertEqual(st.defaults(date(2028, 3, 1))[0]["end"], "2029-02-28")
        custom = {"mode": "custom", "start": "2026-12-21", "end": "2027-02-15"}
        self.assertEqual(st.choice(custom)["end"], custom["end"])
        self.assertFalse(st.target({})["saved"])

    def test_invalid_and_stale_targets(self):
        for edit in (
            {"mode": "spring"},
            {"mode": "other"},
            {"end": "2027-02-29"},
            {"mode": "custom", "end": "2026-12-20"},
            {"start": "20270101"},
            {"version": "not-a-version"},
        ):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                st.target({st.FIELD: {**WINTER, "version": "d" * 24, **edit}})

    def test_save_requires_current_version_and_explicit_auto_switch(self):
        d = SimpleNamespace(log=Mock())
        store = Mock()
        c = {**config(), "自动投递": True}
        new = {**st.preset("summer", 2027), "version": "f" * 24}
        with patch.dict(sys.modules, studio_settings=SimpleNamespace(store=store)):
            for proposal in (
                new,
                {**new, "version": "a" * 24, "confirmed": True},
                {**new, "confirmed": 1},
                {**new, **st.preset("summer", 2026), "confirmed": True},
            ):
                with self.assertRaises(ValueError):
                    st.save(d, c, NOW, proposal)
            st.save(d, c, NOW, c[st.FIELD])
            store.assert_not_called()
            st.save(d, c, NOW, {**new, "confirmed": True})
        saved = store.call_args.args[2]
        self.assertNotEqual(st.target(saved)["version"], new["version"])
        self.assertEqual(st.target(saved)["mode"], "summer")
        self.assertEqual(c["到岗"], saved["到岗"])
        self.assertEqual(st.target(c)["mode"], "winter")


class ArrivalQueue(unittest.TestCase):
    def setUp(self):
        self.d = Queue()
        self.addCleanup(self.d.db.close)

    def check_job(self, raw, status, *, c=None, conflict=False, at=NOW):
        c = c or config()
        row = self.d.add(raw)
        info = st.describe(self.d, c, row, at.date())
        self.assertEqual(info["status"], status, raw)
        self.assertIs(info["conflict"], conflict, raw)
        self.assertIs(bool(info["warning"]), conflict, raw)
        blocked = conflict or status in {"check", "miss"}
        self.assertIs(bool(st.hold(self.d, c, row, at)), blocked, raw)
        self.assertIs(bool(st.auto_reason(c, row["role"], raw, at)), blocked, raw)
        if conflict:
            self.assertIn("个人资料", info["warning"])
        return info

    def test_goal_filter_and_profile_are_independent(self):
        self.check_job("2027寒假实习，每周5天，6个月以上，研二", "match")
        self.check_job("请于1月10日到岗", "match", conflict=True)
        self.check_job("请于1月11日到岗", "match")
        self.check_job("1月31日上岗", "match")
        self.check_job("2月1日入职", "match", conflict=True)
        self.check_job("1月上旬或2月下旬入职", "match", conflict=True)
        self.check_job("1月中旬或2月下旬入职", "match")
        self.check_job("2027暑期实习，1月15日投递截止", "miss")
        self.check_job("1月中旬网申，硕士优先", "check")
        self.check_job("尽快到岗", "check")
        self.check_job("最晚1月10日入职", "match", conflict=True)
        self.check_job("最早1月25日入职", "match")
        self.check_job("1月31日后到岗", "match", conflict=True)

    def test_update_profile_resolves_block_without_job_override(self):
        row = self.d.add("2027年2月2日入职")
        old, updated = config(), config("2月上旬")
        before = st.describe(self.d, old, row, NOW.date())
        self.assertTrue(st.hold(self.d, old, row, NOW))
        after = st.describe(self.d, updated, row, NOW.date())
        self.assertFalse(st.hold(self.d, updated, row, NOW))
        self.assertNotEqual(before["revision"], after["revision"])
        self.assertFalse(after["confirmed"])
        self.assertEqual(before["status"], after["status"])
        self.assertEqual(before["ranges"], after["ranges"])
        self.assertFalse(after["warning"])

    def test_profile_outside_target_and_past_promise(self):
        for value in ("五月底", "2027年7月", "暑假", "2027-07-15", "1月1日前"):
            self.check_job("寒假实习", "match", conflict=True, c=config(value))
            self.assertTrue(st.conflict(config(value), WINTER))
        self.check_job("寒假实习", "match", at=datetime(2027, 1, 31))
        for at, value in [
            (datetime(2027, 2, 1), "一月中下旬"),
            (NOW, "2025年1月1日"),
            (datetime(2027, 1, 12), "1月11日"),
            (datetime(2027, 1, 15), "最晚1月14日"),
        ]:
            a = self.check_job(
                "寒假实习", "match", conflict=True, at=at, c=config(value)
            )
            self.assertIn("已过", a["warning"])

    def test_custom_clipping_cross_year_and_invalid_day(self):
        for value in (
            "一月中下旬",
            "1月10日到1月20日",
            "明年1月中旬",
            "2027-01-18",
            "12月下旬至次年1月下旬",
            "一月中旬或二月上旬",
            "随时",
        ):
            self.check_job("2027年1月18日到岗", "match", c=config(value))
        self.check_job("寒假实习", "match", conflict=True, c=config("2月29日"))
        leap = config("2月29日", st.preset("winter", 2028))
        self.check_job("2028年2月29日到岗", "match", c=leap)
        crossed = {"mode": "custom", "start": "2026-12-29", "end": "2027-01-15"}
        self.check_job("2027年1月12日到岗", "match", c=config(pick=crossed))
        self.check_job(
            "2026年12月30日到岗", "match", conflict=True, c=config(pick=crossed)
        )
        self.check_job("2027年1月18日到岗", "miss", c=config(pick=crossed))

    def test_legacy_and_inactive_window_do_not_filter(self):
        for c in ({"到岗": "一月中下旬"}, config(pick=st.choice({"mode": "all"}))):
            info = self.check_job("2027暑期项目", "all", c=c)
            self.assertEqual(info["kind"], "summer")
            self.assertFalse(info["confirmed"])

    def test_relative_holidays_and_safe_warning_copy(self):
        info = self.check_job("寒假实习", "match", c=config("春节后"), conflict=True)
        self.assertIn("无法换算", info["warning"])
        info = self.check_job("2月1日到岗", "match", conflict=True)
        self.assertIn("一月中下旬", info["warning"])
        info = self.check_job(
            "2月1日到岗", "match", c=config("一月中下旬，编辑备注"), conflict=True
        )
        self.assertNotIn("编辑备注", info["warning"])

    def test_live_note_replaces_only_prior_timing_messages(self):
        valid = self.check_job("1月15日到岗", "match")
        no_goal = self.check_job("7月1日到岗", "all", c={"到岗": "一月中下旬"})
        old = "到岗时间不符，请核对入职要求"
        for incoming, expected in (
            (old, ""),
            ("批量重写，需核对。此前提示：" + old, "批量重写，需核对。"),
            ("请核对接收人；" + old + "；成绩单缺失", "请核对接收人；成绩单缺失"),
            (old + "。请先更新个人资料。", "请先更新个人资料。"),
            ("· 需补英文简历；", "· 需补英文简历；"),
            (
                "信中到岗时间「七月初」与目标时段不同。请先更新个人资料中的到岗时间。",
                "",
            ),
            ("信中到岗时间为“一月中下旬”，与目标时段不同。请先更新个人资料。", ""),
            ("到岗窗口已结束，请先更新到岗目标", ""),
            (
                "标题需注明到岗时间。请先更新个人资料。",
                "标题需注明到岗时间。请先更新个人资料。",
            ),
            ("到岗时间不符时可向招聘方咨询", "到岗时间不符时可向招聘方咨询"),
        ):
            for state in (valid, no_goal):
                with self.subTest(incoming=incoming, state=state["status"]):
                    self.assertEqual(st.live_note(incoming, state), expected)

    def test_live_note_tracks_hold_confirm_and_release(self):
        note = "符合当前自动化规则。请复核简历。"
        for text, status, conflict, message in (
            ("暑期实习", "miss", False, "到岗时间不符"),
            ("日常实习", "check", False, "到岗时间待确认"),
            ("尽快入职", "check", False, "到岗时间待确认"),
            ("入职要求未说明", "check", False, "到岗时间待确认"),
            ("2月1日到岗", "match", True, "信中到岗时间"),
        ):
            info = self.check_job(text, status, conflict=conflict)
            rendered = st.live_note(note, info)
            self.assertNotIn("符合当前自动化规则", rendered)
            self.assertIn("请复核简历", rendered)
            self.assertIn(message, rendered)
            self.assertEqual(st.live_note(rendered, info), rendered)
            self.assertEqual(st.live_note(rendered, {"status": "all"}), "请复核简历。")
        confirmed = {"status": "match", "confirmed": True, "rawStatus": "miss"}
        self.assertIn(
            "单独确认", st.live_note("到岗时间不符，请核对入职要求", confirmed)
        )
        ended = {"status": "miss", "reason": "选择的到岗日期已经过去，请更新目标。"}
        self.assertIn("窗口已结束", st.live_note(note, ended))

    def test_ai_check_uses_live_goal_and_retains_other_risks(self):
        import assistant_tasks

        row = dict(self.d.add("7月15日到岗", state="待勘误"))
        row["reason"] = (
            "到岗时间不符，请核对入职要求；请核对收件人 example@synthetic.invalid"
        )
        mail = {"subject": "示例", "filename": "示例.pdf", "body": "简短示例"}

        def preview(c):
            with patch.object(
                assistant_tasks, "_draft", return_value=(row, "", "", mail)
            ):
                ticket = assistant_tasks.prepare(
                    self.d, c, NOW, {"task": "check", "id": row["id"]}
                )
            return json.loads(ticket.content)["本机提示"]

        current = preview(config("七月中旬", st.preset("summer", 2027)))
        self.assertIn("暑假", current)
        self.assertIn("7月15日", current)
        self.assertNotIn("到岗时间不符", current)
        self.assertIn("核对收件人", current)
        self.assertNotIn("synthetic.invalid", current)
        self.assertIn("到岗时间不符", preview(config()))
        self.assertNotIn("到岗时间不符", preview({"到岗": "一月中下旬"}))
        self.assertIn("到岗时间不符", row["reason"])

    def test_published_date_and_role_used_without_leaking_cache(self):
        c = config()
        row = self.d.add("发布于：2025-12-12\n1月15日入职")
        self.assertEqual(st.describe(self.d, c, row, NOW.date())["status"], "miss")
        row = self.d.add("申请截止日期1月1日", role="2027寒假实习助理")
        info = st.describe(self.d, c, row, NOW.date())
        info["ranges"][0]["start"] = "2027-10-01"
        info = st.describe(self.d, c, row, NOW.date())
        self.assertEqual(info["status"], "match")
        self.assertEqual(info["ranges"][0]["start"], "2027-01-01")
        self.assertEqual(st._published("", "bad-format"), None)

    def test_source_calendar_and_forwarded_wechat(self):
        for text in (
            "一周内入职",
            "下周到岗",
            "下个月中旬到岗",
            "1月或下月入职",
            "明年一月中旬到岗",
        ):
            info = self.check_job(text, "check")
            self.assertIn("发布日期", info["reason"])
            self.assertTrue(info["evidence"])
        for header in (
            "发布于：2026-12-25",
            "发布时间 2026年12月25日 18:30",
            "发布日期：2026/12/25",
            "原文发布时间：2026.12.25",
        ):
            info = self.check_job(header + "\n下月中旬到岗", "match")
            self.assertIn("2026-12-25", info["reason"])
            self.assertIn("下月中旬", info["evidence"])
        info = self.check_job("1月15日入职", "match")
        self.assertIn("收录日期", info["reason"])
        self.check_job("发布于：2027-01-01\n下周到岗", "check")
        self.check_job("发布于：2026-02-30\n下周到岗", "check")
        self.check_job("网申截止：2026-12-25\n下周到岗", "check")
        self.check_job("发布于：2026-12-25\n明年一月中旬到岗", "match")

    def test_chat_export_date_in_every_gate(self):
        cfg = config()
        row = self.d.add("下月中旬到岗")
        src = "示例群.csv · 消息日期 2026-12-23"
        self.d.q("update jobs set src=? where id=?", (src, row["id"]))
        j = {**row, "src": src}
        details = st.describe(self.d, cfg, j, NOW.date())
        self.assertEqual(details["status"], "match")
        self.assertIn("2026-12-23", details["reason"])
        self.assertNotIn("示例群", json.dumps(details, ensure_ascii=False))
        self.assertFalse(st.hold(self.d, cfg, j, NOW))
        self.assertFalse(st.auto_reason(cfg, j["role"], j["raw"], NOW, src=src))
        self.assertTrue(st.auto_reason(cfg, j["role"], j["raw"], NOW))
        rows = [{"id": row["id"], "state": "待发", "lane": "可投"}]
        self.assertEqual(st.summary(self.d, cfg, moment(), rows)["counts"]["match"], 1)
        earlier = {**j, "raw": "发布于：2026-11-30\n下月中旬到岗"}
        self.assertEqual(
            st.describe(self.d, cfg, earlier, NOW.date())["status"], "miss"
        )
        fallback = dict(j)
        del fallback["src"]
        self.assertEqual(
            st.describe(self.d, cfg, fallback, NOW.date())["status"], "check"
        )

    def test_summary_count_conflicts_and_filter_only_open_jobs(self):
        rows = []
        for raw, state, lane in (
            ("1月15日入职", "待发", "可投"),
            ("2月10日入职", "待发", "可投"),
            ("暑假实习", "待发", "可投"),
            ("尽快到岗", "待发", "可投"),
            ("寒假实习", "备选", "待处理"),
            ("未定", "待勘误", "待处理"),
            ("寒假实习", "待发", "已过期"),
            ("1月1日到岗", "已投", "可查"),
        ):
            j = self.d.add(raw, state=state)
            rows.append({"id": j["id"], "state": state, "lane": lane})
        c = config()
        board = st.summary(self.d, c, moment(), rows)
        self.assertEqual(board["counts"], {"match": 3, "miss": 1, "check": 2, "all": 0})
        self.assertEqual(board["queuedHeld"], 3)
        self.assertEqual(board["total"], 6)
        self.assertFalse(board["warning"])
        self.assertTrue(rows[1]["arrival"]["conflict"])
        self.assertFalse(rows[0]["arrival"]["conflict"])
        json.dumps([rows, board])
        expired = st.summary(self.d, c, moment(datetime(2027, 2, 1)), rows)
        self.assertIn("已过", expired["warning"])
        self.assertEqual(expired["queuedHeld"], 4)
        self.assertFalse(expired["ended"])
        ended = st.summary(self.d, c, moment(datetime(2027, 3, 1)), rows)
        self.assertTrue(ended["ended"])
        self.assertEqual(ended["queuedHeld"], 4)

    def test_confirm_and_revoke_is_scoped(self):
        c = config()
        row = self.d.add("春节后，具体到岗日期另议")
        uid = row["id"]
        rev = st.describe(self.d, c, row, NOW.date())["revision"]
        p = {"id": uid, "confirmed": True, "revision": rev, "allow": True}
        self.assertTrue(st.hold(self.d, c, row, NOW))
        with patch.dict(sys.modules, desk=SimpleNamespace(config=lambda root: c)):
            for bad in ({"confirmed": False}, {"allow": "yes"}, {"revision": "stale"}):
                with self.assertRaises(ValueError):
                    st.decide(self.d, c, NOW, {**p, **bad})
            st.decide(self.d, c, NOW, p)
            self.assertFalse(st.hold(self.d, c, row, NOW))
            self.assertTrue(st.describe(self.d, c, row, NOW.date())["confirmed"])
            self.assertTrue(st.hold(self.d, config("1月20日"), row, NOW))
            self.assertTrue(st.hold(self.d, c, {**row, "raw": "2027暑期实习"}, NOW))
            self.assertIn("已过", st.hold(self.d, c, row, datetime(2027, 2, 1)))
            self.assertIn("已结束", st.hold(self.d, c, row, datetime(2027, 3, 1)))
            with self.assertRaises(ValueError):
                st.decide(self.d, c, NOW, p)
            st.decide(self.d, c, NOW, {**p, "allow": False})
        self.assertTrue(st.hold(self.d, c, row, NOW))
        self.assertFalse(self.d.db.in_transaction)

    def test_single_job_conflict_not_removed_by_generic_override(self):
        c = config()
        row = self.d.add("2月1日到岗")
        info = st.describe(self.d, c, row, NOW.date())
        p = {
            "id": row["id"],
            "confirmed": True,
            "revision": info["revision"],
            "allow": True,
        }
        with (
            patch.dict(sys.modules, desk=SimpleNamespace(config=lambda root: c)),
            self.assertRaises(ValueError),
        ):
            st.decide(self.d, c, NOW, p)
        self.assertTrue(st.hold(self.d, c, row, NOW))


if __name__ == "__main__":
    unittest.main()
