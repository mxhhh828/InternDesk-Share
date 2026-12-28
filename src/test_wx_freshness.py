"""A missed check is a display hint only. All time, input and jobs are simulated."""

from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock

import test_wx_watch as fixtures
import wx_watch as watch
from wx_surface import Pause


class Freshness(TestCase):
    def setUp(self):
        # Reuse the existing isolated temporary ledger and its network, desktop
        # and delivery guards. Do not inherit and re-run the original tests.
        self.f = fixtures.Watch()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        self.start = fixtures.START.replace(minute=30)

    def test_next_morning_does_not_claim_yesterdays_success(self):
        f = self.f
        f.save(enabled=True, times=["08:30", "13:35", "20:30"])
        f.now = self.start.replace(hour=20)
        completed = f.drive(fixtures.post, "auto")
        self.assertTrue(completed["rows"][0]["current"])
        self.assertEqual(completed["lastSuccess"], completed["last"])
        f.now = self.start + timedelta(days=1)
        self.assertFalse(f.summary()["rows"][0]["current"])
        self.assertFalse(f.summary()["missed"])
        f.now += timedelta(minutes=watch.WINDOW_MINUTES, seconds=1)
        before = f.dump()
        for _ in range(2):
            result = f.summary()
            self.assertIn("08:30", result["missed"])
            self.assertIn("13:35", result["next"])
            self.assertEqual((result["today"], result["rows"][0]["added"]), (0, 1))
            self.assertFalse(result["rows"][0]["current"])
            self.assertEqual(result["lastSuccess"], completed["last"])
        self.assertEqual(f.dump(), before)
        self.assertFalse(watch.due(f.d, f.now))

    def test_locked_retry_is_one_attempt_not_a_fresh_success(self):
        f = self.f
        f.save(enabled=True)
        prior = f.drive(fixtures.post, "all")
        f.now = self.start
        locked = f.drive(Mock(side_effect=Pause("locked")), "auto")
        self.assertIn(str(Pause("locked")), locked["reason"])
        self.assertFalse(locked["missed"])
        self.assertEqual(locked["lastSuccess"], prior["lastSuccess"])
        self.assertNotEqual(locked["last"], locked["lastSuccess"])
        self.assertFalse(locked["rows"][0]["current"])
        self.assertEqual((locked["added"], locked["today"]), (0, 1))
        f.now += timedelta(minutes=5)
        recovered = f.drive(fixtures.post, "auto")
        self.assertTrue(recovered["rows"][0]["current"])
        self.assertEqual(recovered["lastSuccess"], recovered["last"])
        self.assertEqual((recovered["added"], recovered["today"]), (0, 1))

    def test_expiry_is_not_backfilled_or_repeated_after_manual_recovery(self):
        f = self.f
        f.save(enabled=True)
        f.now = self.start
        f.drive(Mock(side_effect=Pause("occupied")), "auto")
        f.now += timedelta(minutes=watch.WINDOW_MINUTES)
        self.assertFalse(f.summary()["missed"])
        f.now += timedelta(seconds=1)
        missed = f.summary()["missed"]
        self.assertEqual(missed, self.start.isoformat(timespec="minutes"))
        self.assertEqual(f.drive(fixtures.post, "page")["missed"], missed)
        self.assertEqual(f.drive(lambda s: None, "probe")["missed"], missed)
        before = f.d.value(watch.SLOTS)
        complete = f.drive(fixtures.post, "all")
        self.assertFalse(complete["missed"])
        self.assertEqual(f.d.value(watch.SLOTS), before)
        self.assertFalse(f.drive(lambda s: None, "discover")["missed"])
        self.assertEqual(f.summary()["lastSuccess"], complete["last"])

    def test_record_identity_distinguishes_same_second_failure_and_partial_read(self):
        f = self.f
        f.save(groups=[fixtures.GROUP, fixtures.ANOTHER])

        def both(s):
            fixtures.post(s)
            fixtures.post(s, fixtures.SECOND, fixtures.ANOTHER)

        previous = f.drive(both, "all")
        self.assertTrue(all(r["current"] for r in previous["rows"]))
        stopped = f.drive(Mock(side_effect=Pause("interrupted")), "all")
        self.assertFalse(any(r["current"] for r in stopped["rows"]))
        page = f.drive(fixtures.post, "page")
        self.assertEqual([r["current"] for r in page["rows"]], [True, False])
        self.assertEqual(page["mode"], "page")
        self.assertEqual(f.drive(lambda s: None, "probe")["rows"], page["rows"])
        f.save(groups=[fixtures.ANOTHER, fixtures.GROUP])
        self.assertFalse(any(r["current"] for r in f.summary()["rows"]))
        self.assertEqual(f.summary()["today"], 2)

    def test_partial_error_does_not_claim_whole_list_was_read(self):
        f = self.f
        f.save(groups=[fixtures.GROUP, fixtures.ANOTHER], enabled=True)
        f.now = self.start + timedelta(hours=3)

        def partial(s):
            fixtures.post(s)
            s.record("group", fixtures.ANOTHER, "未定位", "名单需核对", problem=True)

        result = f.drive(partial, "all")
        self.assertFalse(result["lastSuccess"])
        self.assertTrue(result["missed"])
        self.assertEqual([r["problem"] for r in result["rows"]], [False, True])
        self.assertTrue(result["rows"][0]["current"])

    def test_stale_heartbeat_cannot_leave_a_green_check_in_progress(self):
        f = self.f
        f.save()

        def inspect(s):
            s.ingest("group", fixtures.GROUP, body=fixtures.FIRST)
            running = f.summary()
            self.assertEqual((running["busy"], running["added"]), (True, 1))
            self.assertTrue(running["rows"][0]["current"])
            self.assertEqual(running["rows"][0]["status"], "检查中")
            f.now += timedelta(minutes=5)
            stalled = f.summary()
            self.assertFalse(stalled["busy"])
            self.assertEqual(stalled["rows"][0]["status"], "中断")
            self.assertTrue(stalled["rows"][0]["problem"])
            raise Pause("interrupted")

        result = f.drive(inspect, "all")
        self.assertFalse(result["lastSuccess"])
        self.assertEqual(result["today"], 1)

    def test_midnight_and_newer_slots_supersede_old_reminders(self):
        f = self.f
        f.save(enabled=True, times=["23:55", "09:00"])
        f.now = self.start.replace(hour=0) + timedelta(days=1)
        self.assertFalse(f.summary()["missed"])
        f.now += timedelta(hours=3)
        self.assertIn("23:55", f.summary()["missed"])
        f.now = f.now.replace(hour=9, minute=0)
        self.assertFalse(f.summary()["missed"])
        f.now += timedelta(hours=3)
        self.assertIn("09:00", f.summary()["missed"])
        f.save(enabled=False)
        self.assertFalse(f.summary()["missed"])

    def test_no_warning_before_consent_or_for_broken_markers(self):
        f = self.f
        config = f.save(enabled=True, times=["05:00"])
        self.assertFalse(f.summary()["missed"])
        f.now += timedelta(days=1)
        self.assertTrue(f.summary()["missed"])
        watch._set(f.d, watch.SLOTS, {"version": config["version"], "done": [1]})
        self.assertFalse(f.summary()["missed"])
        watch._set(f.d, watch.SLOTS, {"version": "different"})
        self.assertFalse(f.summary()["missed"])
