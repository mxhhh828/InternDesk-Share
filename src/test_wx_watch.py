"""仅用临时台账、虚构名单、手动时钟和模拟驱动检查微信巡检流程。"""

import json
import shutil
import sys
import tempfile
import unittest
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import desk
import sources
import wx_entries
import wx_watch as watch
from wx_surface import Pause

START = datetime(2027, 1, 4, 8, 20, tzinfo=sources.CN)
GROUP = "虚构金融实习群"
ANOTHER = "模拟投研内推群"
ACCOUNT = "虚构实习日报"
LINK = "https://mp.weixin.qq.com/s/MockWeeklyJobs123"
PRIVATE = "MockPrivateStringNotForAnyOutput"
MAIL = "chips@fiction.local"
FIRST = (
    "星湾证券半导体行研实习生\n"
    "岗位职责：分析半导体财务数据并整理会议纪要。\n"
    "到岗时间：2027年1月20日，实习六个月以上。\n"
    "任职要求：大三、大四或研究生优先，每周五天。\n"
    "投递邮箱：" + MAIL + "\n邮件标题：姓名+学校+毕业时间"
)
SECOND = (
    "海原基金暑期投研实习生\n工作内容：跟踪债券现金流。\n"
    "七月可到岗。\n简历投递：fund@fiction.local"
)


def post(state, body=FIRST, name=GROUP):
    result = state.ingest("group", name, body=body)
    state.record("group", name)
    return result


class Watch(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.now = START
        self.tick = 100.0
        self.forbidden = []
        walk = ModuleType("wx_walk")
        walk.collect = Mock(side_effect=AssertionError("不可调用真实微信驱动"))
        self.forbidden.append(walk.collect)
        self.stack.enter_context(patch.dict(sys.modules, {"wx_walk": walk}))
        self.stack.enter_context(patch.object(watch, "SUGGEST", {}))
        self.stack.enter_context(
            patch.object(watch, "time", SimpleNamespace(monotonic=lambda: self.tick))
        )
        for target in (
            "socket.getaddrinfo",
            "socket.socket",
            "subprocess.run",
            "wx_surface._cmd",
            "wx_lens.read",
            "windows_io.visible_groups",
            "windows_io.notices",
            "sources.fetch",
            "sources.read_article",
            "desk.Desk.send",
            "desk.Desk.online",
            "desk.Desk.article_batch",
            "desk.Desk.chats",
            "desk.Desk.run",
            "post.compose",
        ):
            guard = patch(target, side_effect=AssertionError("越过测试边界 " + target))
            self.forbidden.append(self.stack.enter_context(guard))
        for target in ("desk.now", "sources.now"):
            self.stack.enter_context(patch(target, side_effect=self.clock))
        self.root = Path(
            self.stack.enter_context(tempfile.TemporaryDirectory(prefix="watch-fake-"))
        )
        self.settings = self.root / "设置.json"
        shutil.copyfile(Path(__file__).with_name("sample.json"), self.settings)
        self.profile = desk.config(self.root)
        self.profile.update(
            姓名="模拟申请者",
            学校="模拟高校",
            电话="000",
            接收通知="",
            年级="大二",
            毕业="2030年毕业",
            到岗="一月中下旬",
            时长="3~6个月",
            自动投递=True,
            已确认收件地址=[MAIL],
            允许自动投递域名=["fiction.local"],
            补充放行规则=[["群窗口", GROUP, "星湾证券", MAIL]],
            来源=[],
            独立群窗口=True,
            独立群窗口名单=[GROUP],
            读取系统通知=False,
            群聊导出目录="",
            微信通知名单=[],
        )
        self.write()
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nMock only\n%%EOF")
        self.d = self.stack.enter_context(closing(desk.Desk(self.root)))

    def tearDown(self):
        for target in self.forbidden:
            target.assert_not_called()

    def clock(self):
        return self.now

    def write(self):
        self.settings.write_text(
            json.dumps(self.profile, ensure_ascii=False), encoding="utf8"
        )

    def packet(self, **changes):
        return {
            "groups": [GROUP],
            "accounts": [],
            "enabled": False,
            "times": ["08:30"],
            "confirmed": True,
            "version": watch.config(self.d)["version"],
            **changes,
        }

    def save(self, **changes):
        watch.save(self.d, self.packet(**changes), self.now)
        return watch.config(self.d)

    def summary(self):
        return watch.brief(self.d, self.now)

    def drive(self, callback, mode="page", **options):
        # run() deliberately sanitises driver exceptions. Preserve test failures.
        assertions = []

        def guarded(state):
            try:
                return callback(state)
            except AssertionError as exc:
                assertions.append(exc)
                raise

        result = watch.run(self.d, mode, clock=self.clock, driver=guarded, **options)
        if assertions:
            raise assertions[0]
        return result

    def rows(self, sql):
        return [tuple(row) for row in self.d.q(sql)]

    def dump(self):
        return "\n".join(self.d.db.iterdump())

    def test_single_source_is_narrow_confirmed_and_preserves_full_schedule(self):
        cfg = self.save(accounts=[ACCOUNT], enabled=True)
        before = self.d.value(watch.SLOTS)
        for pos, (kind, name) in enumerate([("group", GROUP), ("account", ACCOUNT)]):
            version = watch.validate_mode(
                self.d, "one", True, self.now, cfg["version"], index=pos
            )

            def task(session):
                self.assertEqual(session.roster, [(kind, name)])
                self.assertEqual(session.cfg[kind + "s"], [name])
                self.assertFalse(session.cancelled())
                with self.assertRaises(ValueError):
                    session.record("account", "不在本次选择内的公众号")
                session.record(kind, name)

            self.drive(task, "one", version=version, index=pos)
            self.assertIn("本次补查 1 个来源", self.summary()["reason"])
            self.assertEqual(watch.config(self.d), cfg)
            self.assertEqual(before, self.d.value(watch.SLOTS))
            self.assertFalse(self.summary()["lastSuccess"])
        self.assertTrue(all(x["status"] == "已检查" for x in self.summary()["rows"]))

    def test_single_source_rejects_stale_or_malformed_index_twice(self):
        cfg = self.save(accounts=[ACCOUNT])
        v = cfg["version"]
        driver = Mock()
        for mode, version, index in [
            ("one", v, n) for n in (None, False, True, -1, 2, 1.0, "1", {})
        ] + [("all", v, 0), ("page", v, 1), ("one", None, 0), ("one", "stale", 0)]:
            with self.subTest(mode=mode, index=index):
                with self.assertRaises(ValueError):
                    watch.validate_mode(
                        self.d, mode, True, self.now, version, index=index
                    )
                with self.assertRaises(ValueError):
                    self.drive(driver, mode, version=version, index=index)
        with self.assertRaises(ValueError):
            watch.validate_mode(self.d, "one", False, self.now, v, index=0)
        self.save(groups=["更换后实习群"])
        with self.assertRaises(ValueError):
            self.drive(driver, "one", version=v, index=0)
        driver.assert_not_called()

    def test_empty_and_invalid_config_remain_inactive(self):
        for raw in ("", "[]", "invalid", '{"enabled":true,"version":"broken"}'):
            self.d.value(watch.SETTINGS, raw)
            view = self.summary()
            self.assertFalse(
                view["enabled"] or view["busy"] or view["rows"] or view["next"]
            )
            self.assertEqual(view["times"], watch.DEFAULTS)
            self.assertFalse(watch.due(self.d, self.now))
        fake = Mock()
        for mode in ("page", "all", "auto"):
            self.drive(fake, mode)
        fake.assert_not_called()

    def test_normalized_names_and_sorted_times_are_deduplicated(self):
        result = self.save(
            groups=["  投研 Ａ组  ", "投研a组", "投研 A组", GROUP],
            accounts=[ACCOUNT],
            times=["20:30", "08:30", "08:30"],
            enabled=True,
        )
        self.assertEqual(result["groups"], ["投研 Ａ组", GROUP])
        self.assertEqual(result["times"], ["08:30", "20:30"])
        self.assertRegex(result["version"], r"^[a-f0-9]{24}$")
        self.assertEqual(result["since"], self.now.isoformat(timespec="seconds"))
        self.assertNotIn(GROUP, str(self.rows("select msg from logs")))
        self.assertNotIn(ACCOUNT, str(self.rows("select msg from logs")))

    def test_rejects_ambiguous_private_and_unsafe_names(self):
        for bad in (
            "",
            "甲",
            "标" * 81,
            "群聊",
            "微信",
            "W e C h a t",
            "公众号",
            "订阅号消息",
            "文件传输助手",
            "联系人",
            "会话列表",
            "搜索",
            "群…名",
            "省略...群",
            "联系人：模拟",
            "群\n名称",
            "模拟\u200b群",
            "模拟\u202e群",
            "电话：13900000000",
            "https://example.org/a",
            "jobs@fiction.local",
            42,
            None,
        ):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                self.save(groups=[bad])
        self.assertFalse(self.d.value(watch.SETTINGS))

    def test_rejects_overflow_cross_kind_names_missing_times_and_false_consent(self):
        names = ["虚构组" + str(i) for i in range(24)]
        for bad in (
            {"groups": GROUP},
            {"groups": names + [GROUP]},
            {"groups": names, "accounts": [ACCOUNT]},
            {"groups": ["模拟Ａ组"], "accounts": ["模拟 a组"]},
            {"times": ["09:1"]},
            {"times": ["24:00"]},
            {"times": ["09:60"]},
            {"times": [42]},
            {"times": ["08:00"] * 9},
            {"enabled": True, "times": []},
            {"enabled": True, "groups": []},
            {"enabled": 1},
            {"confirmed": 1},
            {"confirmed": False},
        ):
            with self.subTest(changes=bad), self.assertRaises(ValueError):
                self.save(**bad)
        self.assertEqual(self.save(groups=names)["groups"], names)

    def test_manual_modes_require_confirmation_roster_and_current_version(self):
        self.assertEqual(watch.validate_mode(self.d, "probe", False, self.now), "")
        for mode in ("unknown", "auto", "page", "all"):
            with self.assertRaises(ValueError):
                watch.validate_mode(self.d, mode, True, self.now)
        version = self.save()["version"]
        self.assertEqual(watch.validate_mode(self.d, "page", False, self.now), version)
        for confirm in (False, 1, None):
            with self.assertRaises(ValueError):
                watch.validate_mode(self.d, "all", confirm, self.now)
        self.assertEqual(watch.validate_mode(self.d, "all", True, self.now), version)
        other = self.save(groups=[ANOTHER])
        with self.assertRaises(ValueError):
            watch.validate_mode(self.d, "all", True, self.now, version=version)
        fake = Mock()
        with self.assertRaises(ValueError):
            self.drive(fake, "all", version=version)
        with self.assertRaises(ValueError):
            self.save(version=version)
        fake.assert_not_called()
        self.assertEqual(watch.config(self.d), other)

    def test_profile_change_prevents_writing_stale_draft(self):
        self.save()

        def driver(s):
            self.profile["年级"] = "大三"
            self.write()
            post(s)

        result = self.drive(driver)
        self.assertIn(str(Pause("changed")), result["reason"])
        self.assertEqual(self.rows("select * from jobs"), [])

    def test_roster_version_change_cancels_before_next_ingest(self):
        cfg = self.save()
        changed = {
            **cfg,
            "groups": [ANOTHER],
            "version": "a" * 24 if cfg["version"] != "a" * 24 else "b" * 24,
        }

        def driver(s):
            watch._set(self.d, watch.SETTINGS, changed)
            post(s)

        report = self.drive(driver)
        self.assertEqual(report["stage"], "已停止")
        self.assertEqual(report["groups"], [ANOTHER])
        self.assertEqual(self.rows("select count(*) from jobs"), [(0,)])
        self.assertFalse(self.d.value(watch._key("group", GROUP)))

    def test_automatic_check_is_independent_of_mail_lock(self):
        self.save(enabled=True)
        self.now = START.replace(minute=30)
        with self.d.lock("run.lock"):
            self.assertEqual(self.drive(post, "auto")["added"], 1)
        self.assertEqual(self.rows("select state from jobs"), [("待勘误",)])

    def test_two_connections_cannot_scan_or_edit_the_same_roster(self):
        before = self.save()
        other = self.stack.enter_context(closing(desk.Desk(self.root)))
        second = Mock()

        def driver(state):
            self.assertTrue(watch.brief(other, self.now)["busy"])
            with self.assertRaises(ValueError):
                watch.validate_mode(other, "probe", False, self.now)
            with self.assertRaises((ValueError, RuntimeError)):
                watch.save(other, self.packet(groups=[ANOTHER]), self.now)
            with self.assertRaises((ValueError, RuntimeError)):
                watch.run(other, "page", clock=self.clock, driver=second)
            self.assertEqual(watch.config(other), before)
            post(state)

        result = self.drive(driver)
        self.assertEqual(result["added"], 1)
        self.assertFalse(result["busy"])
        second.assert_not_called()

    def test_save_discards_removed_source_only_and_rolls_back_on_error(self):
        prior = self.save(groups=[GROUP, ANOTHER], enabled=True)
        self.drive(lambda s: (post(s), post(s, SECOND, ANOTHER)))
        first, second = (watch._key("group", n) for n in (GROUP, ANOTHER))
        snapshot = [self.d.value(k) for k in (first, second, watch.STATUS, watch.SLOTS)]
        with (
            patch.object(self.d, "log", side_effect=OSError("simulated failure")),
            self.assertRaises(OSError),
        ):
            self.save(groups=[GROUP])
        self.assertEqual(watch.config(self.d), prior)
        self.assertEqual(
            [self.d.value(k) for k in (first, second, watch.STATUS, watch.SLOTS)],
            snapshot,
        )
        updated = self.save(groups=[GROUP])
        self.assertEqual(self.d.value(first), snapshot[0])
        self.assertFalse(self.d.value(second))
        self.assertEqual(
            watch._get(self.d, watch.SLOTS), {"version": updated["version"]}
        )
        self.assertEqual(watch._get(self.d, watch.STATUS), {})
        self.assertEqual(self.rows("select count(*) from jobs"), [(2,)])

    def test_auto_never_backfills_before_consent_or_when_disabled(self):
        cfg = self.save(enabled=True, times=["08:00", "13:15"])
        self.assertEqual(
            watch.next_slot(self.d, cfg, self.now),
            (None, START.replace(hour=13, minute=15)),
        )
        self.now = START.replace(hour=13, minute=15)
        self.assertTrue(watch.due(self.d, self.now))
        watch._set(self.d, watch.SLOTS, {"version": "wrong"})
        self.assertFalse(watch.due(self.d, self.now))
        self.save(enabled=False)
        fake = Mock()
        self.drive(fake, "auto")
        fake.assert_not_called()

    def test_missed_windows_latest_due_and_exact_expiry(self):
        cfg = self.save(enabled=True, times=["08:30", "09:00", "20:30"])
        slot = START.replace(hour=9, minute=0)
        self.now = slot + timedelta(minutes=watch.WINDOW_MINUTES)
        self.assertEqual(watch.next_slot(self.d, cfg, self.now)[0], slot)
        self.now += timedelta(seconds=1)
        self.assertEqual(
            watch.next_slot(self.d, cfg, self.now),
            (None, START.replace(hour=20, minute=30)),
        )
        fake = Mock()
        self.drive(fake, "auto")
        fake.assert_not_called()

    def test_retry_at_exact_window_end_is_visible_before_it_becomes_due(self):
        cfg = self.save(enabled=True)
        boundary = START.replace(minute=30) + timedelta(minutes=watch.WINDOW_MINUTES)
        self.now = boundary - timedelta(minutes=5)
        self.drive(Mock(side_effect=Pause("locked")), "auto")
        self.assertEqual(watch.next_slot(self.d, cfg, self.now), (None, boundary))
        self.assertTrue(watch.due(self.d, boundary))
        self.assertFalse(watch.due(self.d, boundary + timedelta(seconds=1)))

    def test_unusable_activation_time_does_not_authorize_an_auto_run(self):
        cfg = self.save(enabled=True)
        self.now = START.replace(minute=30)
        for since in ("", "not-a-date", START.replace(tzinfo=None).isoformat()):
            watch._set(self.d, watch.SETTINGS, {**cfg, "since": since})
            self.assertFalse(watch.due(self.d, self.now))
            self.assertFalse(self.summary()["next"])

    def test_manual_run_does_not_consume_due_auto_slot(self):
        self.save(enabled=True)
        self.now = START.replace(minute=30)
        self.drive(post, "all")
        self.assertTrue(watch.due(self.d, self.now))
        second = self.drive(post, "auto")
        self.assertEqual((second["added"], second["today"]), (0, 1))
        self.assertFalse(watch.due(self.d, self.now))
        fake = Mock()
        self.drive(fake, "auto")
        fake.assert_not_called()

    def test_transient_failures_wait_then_retry_exactly_once(self):
        for code in (
            "occupied",
            "interrupted",
            "locked",
            "inactive",
            "not_running",
            "not_found",
            "minimized",
            "timeout",
            "changed",
            "time_limit",
            "search_missing",
        ):
            with self.subTest(code=code):
                self.now = START
                cfg = self.save(enabled=True)
                self.now = START.replace(minute=30)
                result = self.drive(Mock(side_effect=Pause(code)), "auto")
                delay = 90 if code in {"occupied", "interrupted"} else 300
                retry = self.now + timedelta(seconds=delay)
                self.assertIn(str(Pause(code)), result["reason"])
                self.assertEqual(watch.next_slot(self.d, cfg, self.now), (None, retry))
                self.now = retry - timedelta(seconds=1)
                fake = Mock()
                self.drive(fake, "auto")
                fake.assert_not_called()
                self.now = retry
                self.drive(fake, "auto")
                self.drive(fake, "auto")
                fake.assert_called_once()

    def test_new_slot_supersedes_retry_and_expired_retry_is_skipped(self):
        cfg = self.save(enabled=True, times=["08:30", "08:31"])
        self.now = START.replace(minute=30)
        self.drive(Mock(side_effect=Pause("locked")), "auto")
        expected = START.replace(minute=31)
        self.assertEqual(watch.next_slot(self.d, cfg, self.now), (None, expected))
        self.now = expected + timedelta(minutes=watch.WINDOW_MINUTES - 1)
        self.drive(Mock(side_effect=Pause("locked")), "auto")
        self.assertEqual(
            watch.next_slot(self.d, cfg, self.now),
            (None, START.replace(minute=30) + timedelta(days=1)),
        )
        self.now += timedelta(minutes=6)
        self.assertFalse(watch.due(self.d, self.now))

    def test_cross_midnight_retry_preserves_previous_day_slot_id(self):
        cfg = self.save(enabled=True, times=["23:59"])
        self.now = START.replace(hour=23, minute=59)
        slot = self.now.isoformat(timespec="minutes")
        self.drive(Mock(side_effect=Pause("occupied")), "auto")
        self.now += timedelta(seconds=90)
        self.assertTrue(watch.due(self.d, self.now))
        self.drive(post, "auto")
        self.assertEqual(watch._get(self.d, watch.SLOTS)["done"], slot)
        self.assertEqual(
            watch.next_slot(self.d, cfg, self.now),
            (None, self.now.replace(hour=23, minute=59, second=0)),
        )
        self.assertEqual(self.summary()["today"], 1)

    def test_stop_is_scoped_to_current_run_and_partial_progress_survives(self):
        self.save()
        other = self.stack.enter_context(closing(desk.Desk(self.root)))

        def driver(s):
            s.stage("读取虚构来源")
            self.assertEqual(watch.brief(other, self.now)["stage"], "读取虚构来源")
            s.ingest("group", GROUP, body=FIRST)
            watch.stop(other, self.now)
            self.assertEqual(self.summary()["stage"], "正在停止")
            s.ingest("group", GROUP, body=SECOND)

        first = self.drive(driver)
        self.assertEqual(
            (first["stage"], first["added"], first["busy"]), ("已停止", 1, False)
        )
        self.assertEqual(first["rows"][0]["status"], "中断")
        self.assertEqual(self.rows("select state from jobs"), [("待勘误",)])
        before = self.d.value(watch.STOP)
        watch.stop(self.d, self.now)
        self.assertEqual(self.d.value(watch.STOP), before)
        self.assertEqual(self.drive(lambda s: post(s, SECOND))["today"], 2)

    def test_stop_at_driver_return_is_not_reported_as_success(self):
        self.save()
        result = self.drive(lambda s: watch.stop(self.d, self.now))
        self.assertEqual(result["stage"], "已停止")
        self.assertFalse(result["busy"])

    def test_explicit_stop_does_not_mark_success_or_restart_same_slot(self):
        self.save(enabled=True)
        self.now = START.replace(minute=30)

        def driver(s):
            watch.stop(self.d, self.now)
            s.record("group", GROUP)

        result = self.drive(driver, "auto")
        self.assertEqual(result["stage"], "已停止")
        self.assertNotEqual(result["rows"][0]["status"], "已检查")
        self.assertFalse(
            self.d.value("wx/read/" + wx_entries.origin("group", GROUP).channel)
        )
        self.now += timedelta(minutes=7)
        self.assertFalse(watch.due(self.d, self.now))

    def test_app_stopping_before_driver_blocks_new_work(self):
        self.save()
        self.d.cancel = lambda: True
        fake = Mock()
        self.drive(fake)
        fake.assert_not_called()
        self.assertFalse(self.summary()["busy"])
        self.assertFalse(self.rows("select * from jobs"))

    def test_expired_heartbeat_is_interrupted_and_not_stoppable(self):
        self.save()
        watch._set(
            self.d,
            watch.STATUS,
            {"run": "fake", "pulse": self.now.timestamp(), "stage": "读取中"},
        )
        self.now += timedelta(seconds=299)
        self.assertTrue(self.summary()["busy"])
        self.now += timedelta(seconds=1)
        self.assertEqual(self.summary()["stage"], "上次中断")
        watch.stop(self.d, self.now)
        self.assertFalse(self.d.value(watch.STOP))

    def test_probe_candidates_stay_local_expire_and_are_cleared_on_save(self):
        self.save()
        prior = self.drive(post)

        def probe(s):
            with self.assertRaises(ValueError):
                s.ingest("group", GROUP, body=SECOND)
            for kind, name in [
                ("unknown", ANOTHER),
                ("account", "微信"),
                ("group", GROUP),
            ]:
                s.suggest(kind, name)
            for i in range(40):
                s.suggest("account", "虚构候选" + str(i))

        result = self.drive(probe, "probe")
        self.assertEqual(result["stage"], "已连接")
        self.assertEqual(len(result["suggestions"]), 36)
        self.assertNotIn("虚构候选", self.dump())
        self.assertEqual(result["rows"], prior["rows"])
        self.assertEqual(result["last"], prior["last"])
        self.assertFalse(watch._suggest(SimpleNamespace(root=self.root / "other")))
        self.tick += 599
        self.assertTrue(self.summary()["suggestions"])
        self.tick += 1
        self.assertFalse(self.summary()["suggestions"])
        self.drive(probe, "probe")
        self.save()
        self.assertFalse(self.summary()["suggestions"])

    def test_probe_deduplicates_equivalent_names_across_source_kinds(self):
        self.save()

        def probe(s):
            s.suggest("group", "虚构 金融实习群")
            s.suggest("account", GROUP)
            s.suggest("account", "模拟Ａ组")
            s.suggest("account", "模拟 a组")

        result = self.drive(probe, "probe")
        self.assertEqual(
            result["suggestions"], [{"kind": "account", "name": "模拟Ａ组"}]
        )

    def test_empty_probe_replaces_previous_candidates_without_enabling_them(self):
        self.assertTrue(
            self.drive(lambda s: s.suggest("group", GROUP), "probe")["suggestions"]
        )
        result = self.drive(lambda s: None, "probe")
        self.assertFalse(result["suggestions"] or result["groups"] or result["enabled"])
        self.assertNotIn(GROUP, self.dump())

    def test_unapproved_source_or_wrong_kind_never_writes(self):
        self.save()

        def driver(s):
            for kind, name in (
                ("group", ANOTHER),
                ("account", GROUP),
                ("group", "虚构 金融实习群"),
            ):
                with self.assertRaises(ValueError):
                    s.ingest(kind, name, body=FIRST)

        self.drive(driver)
        self.assertFalse(self.rows("select * from jobs"))
        self.assertFalse(self.rows("select * from articles"))
        self.assertNotIn(ANOTHER, self.dump())

    def test_driver_fault_does_not_leak_private_data(self):
        self.save()
        report = self.drive(Mock(side_effect=RuntimeError(PRIVATE)))
        self.assertIn(str(Pause("unavailable")), report["reason"])
        self.assertNotIn(PRIVATE, self.dump() + str(report))
        self.assertFalse(report["busy"])

    def test_same_job_across_sources_always_needs_review_and_counts_once(self):
        self.save(groups=[GROUP, ANOTHER], accounts=[ACCOUNT])

        def driver(s):
            s.ingest("group", GROUP, body=FIRST)
            s.ingest("group", GROUP, body=FIRST)
            s.record("group", GROUP)
            post(s, FIRST, ANOTHER)
            s.ingest(
                "account",
                ACCOUNT,
                body=SECOND,
                method="reader",
                title="基金暑期实习招聘",
                url=LINK,
            )
            s.record("account", ACCOUNT)

        first = self.drive(driver, "all")
        self.assertEqual(
            (first["stage"], first["today"], first["added"]), ("本轮完成", 2, 2)
        )
        self.assertEqual([x["today"] for x in first["rows"]], [1, 0, 1])
        self.assertEqual([x["ids"] for x in first["rows"]], [[1], [1], [2]])
        self.assertIn("已有", first["rows"][1]["detail"])
        self.assertEqual(
            self.rows("select state,manual from jobs"), [("待勘误", 0), ("待勘误", 0)]
        )
        repeat = self.drive(driver, "all")
        self.assertEqual((repeat["today"], repeat["added"]), (2, 0))
        self.assertEqual(self.rows("select count(*) from jobs"), [(2,)])
        self.now += timedelta(days=1)
        self.assertEqual(self.summary()["today"], 0)
        self.assertEqual(self.summary()["rows"][0]["ids"], [1])

    def test_group_link_queues_only_public_identifiers_without_fetching(self):
        self.save()
        result = self.drive(
            lambda s: post(s, "实习内推 " + LINK + "?pass_ticket=" + PRIVATE)
        )
        self.assertIn("链接", result["rows"][0]["detail"])
        self.assertEqual(result["added"], 0)
        self.assertEqual(
            self.rows("select url,state from articles"), [(LINK, "待采集")]
        )
        self.assertNotIn(PRIVATE, self.dump())

    def test_fragment_does_not_route_to_a_previously_saved_job(self):
        self.save()
        self.drive(post)
        view = self.drive(lambda s: post(s, ""))
        row = view["rows"][0]
        self.assertEqual(row["missing"], 1)
        self.assertEqual(row["problemIds"], [])
        self.assertEqual(row["ids"], [1])
        self.assertIn("补录", row["detail"])
        self.assertEqual(view["stage"], "需核对")
        self.assertFalse(self.drive(post)["rows"][0]["missing"])

    def test_issue_queue_scoped_to_source_and_draft_even_after_unchanged_skip(self):
        self.save(groups=[GROUP, ANOTHER])

        def feed(s):
            post(s)
            post(
                s, SECOND.replace("fund@fiction.local", "fund @ fiction.local"), ANOTHER
            )

        report = self.drive(feed)
        self.assertEqual(report["rows"][0]["problemIds"], [])
        self.assertEqual(report["rows"][1]["problemIds"], [2])

        def skip(s):
            s._row("group", ANOTHER)["reused"] = True
            s.record("group", ANOTHER, "已检查", "本轮没有变化")

        again = self.drive(skip)
        self.assertEqual(again["rows"][1]["problemIds"], [2])
        self.assertEqual(again["rows"][1]["status"], "需核对")
        key = watch._key("group", GROUP)
        watch._set(
            self.d,
            key,
            {
                **watch.previous(self.d, key),
                "problemIds": [2, False, -1, "2"],
                "ids": [2, 1],
            },
        )
        self.assertEqual(self.summary()["rows"][0]["problemIds"], [])
        self.d.q("update jobs set state='忽略' where id=2")
        self.assertEqual(self.summary()["rows"][1]["problemIds"], [])

    def test_two_addresses_remain_unselected_and_point_to_exact_draft(self):
        self.save()
        self.drive(post)
        body = SECOND.replace(
            "fund@fiction.local", "fund@fiction.local；other@fiction.local"
        )
        result = self.drive(lambda s: post(s, body))
        row = result["rows"][0]
        self.assertEqual(
            self.rows("select addr,state from jobs where id=2"), [("", "待勘误")]
        )
        self.assertEqual(row["problemIds"], [2])
        self.assertEqual(row["ids"], [2, 1])
        self.assertEqual(row["status"], "需核对")
        self.assertIn("邮箱", row["detail"])
        self.assertNotIn("fiction.local", repr(result))

    def test_problem_source_does_not_replace_successful_reading(self):
        self.save(groups=[GROUP, ANOTHER])
        self.drive(post)
        old = self.d.value("wx/read/" + wx_entries.origin("group", GROUP).channel)
        self.assertTrue(old)
        self.now += timedelta(minutes=5)

        def driver(s):
            s.record("group", GROUP, "未定位", "请核对完整群名。", problem=True)
            post(
                s, SECOND.replace("fund@fiction.local", "fund @ fiction.local"), ANOTHER
            )

        report = self.drive(driver)
        self.assertEqual(report["stage"], "需核对")
        self.assertEqual([r["status"] for r in report["rows"]], ["未定位", "需核对"])
        self.assertIn("邮箱", report["rows"][1]["detail"])
        self.assertEqual(
            self.d.value("wx/read/" + wx_entries.origin("group", GROUP).channel), old
        )
        self.assertFalse(
            self.d.value("wx/read/" + wx_entries.origin("group", ANOTHER).channel)
        )
        self.assertEqual(
            self.rows("select addr,state from jobs where id=2"), [("", "待勘误")]
        )

    def test_one_problem_source_is_not_counted_twice(self):
        self.save()

        def driver(s):
            for _ in range(2):
                s.record("group", GROUP, "未定位", "请核对完整群名。", problem=True)

        result = self.drive(driver)
        self.assertEqual(result["stage"], "需核对")
        self.assertIn("1 个来源需", result["reason"])
        self.assertNotIn("2 个来源需", result["reason"])

    def test_interrupted_unfinished_source_keeps_confirmed_job_ids(self):
        self.save()

        def driver(s):
            s.ingest("group", GROUP, body=FIRST)
            raise Pause("interrupted")

        report = self.drive(driver)
        self.assertIn(str(Pause("interrupted")), report["reason"])
        self.assertEqual(report["rows"][0]["ids"], [1])
        self.assertEqual(report["rows"][0]["status"], "中断")
        self.assertFalse(report["busy"])
        resumed = self.drive(post)
        self.assertEqual((resumed["today"], resumed["added"]), (1, 0))

    def test_checkpoint_ids_are_bounded_valid_and_newest_first(self):
        self.save()
        key = watch._key("group", GROUP)
        watch._set(self.d, key, {"ids": [None, True, -1, "2", 0, *range(2, 205)]})
        self.assertEqual(self.summary()["rows"][0]["ids"], list(range(2, 162)))
        self.assertEqual(self.drive(post)["rows"][0]["ids"], list(range(1, 161)))
        self.assertEqual(self.drive(post)["rows"][0]["ids"], list(range(1, 161)))

    def test_one_run_crossing_midnight_does_not_lose_new_day_count(self):
        self.save()
        self.now = START.replace(hour=23, minute=59, second=45)

        def driver(s):
            s.ingest("group", GROUP, body=FIRST)
            self.now += timedelta(seconds=30)
            post(s, SECOND)

        result = self.drive(driver)
        self.assertEqual(
            self.rows("select substr(created,1,10) from jobs order by id"),
            [("2027-01-04",), ("2027-01-05",)],
        )
        self.assertEqual(
            (result["added"], result["today"], result["rows"][0]["today"]), (2, 1, 1)
        )

    def test_corrupt_markers_cannot_crash_dashboard_or_enable_unauthorized_run(self):
        cfg = self.save(enabled=True)
        for bad in ({"done": 1}, {"done": []}, {"done": None}):
            watch._set(self.d, watch.SLOTS, {"version": cfg["version"], **bad})
            self.assertFalse(self.summary()["busy"])
            self.assertFalse(watch.due(self.d, self.now))
        watch._set(
            self.d,
            watch._key("group", GROUP),
            {"day": self.now.date().isoformat(), "today": "bad", "ids": None},
        )
        restored = self.summary()["rows"][0]
        self.assertEqual((restored["ids"], restored["today"]), ([], 0))
        watch._set(self.d, watch.STATUS, {"run": "stale", "pulse": 10**400})
        self.assertFalse(self.summary()["busy"])


if __name__ == "__main__":
    unittest.main()
