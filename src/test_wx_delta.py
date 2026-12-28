"""Offline fixtures for an interrupted and a resumed local-only inspection."""

import unittest
from datetime import timedelta
from unittest.mock import Mock, patch

from PIL import Image

import wx_watch as watch
from test_wx_walk import FakeSession, GROUP, MAIN, nav, walk


class Checkpoint(unittest.TestCase):
    def setUp(self):
        self.s = FakeSession()
        self.s.cfg.update(version="e" * 24)
        self.frame = Image.new("RGB", (420, 265), (110, 111, 112))
        self.key = watch._key("screen", GROUP)

    def run_group(self, mode="auto", gap=False, messages=1):
        self.s.mode = mode
        group = walk.Group(self.s, MAIN, GROUP)
        group.pages = 3
        group.messages = messages
        group.gap = gap
        group.anchor(self.frame)
        group.finish()
        return group

    def test_cache_only_after_intact_work_and_same_clock_window(self):
        self.run_group(gap=True)
        self.assertFalse(watch._get(self.s.d, self.key))
        self.run_group(messages=0)
        self.assertFalse(watch._get(self.s.d, self.key))
        group = self.run_group()
        cache = watch._get(self.s.d, self.key)
        self.assertEqual(set(cache), {"hash", "time", "version"})
        self.assertNotIn(GROUP, repr(cache))
        self.assertTrue(group.anchor(self.frame))
        self.s.now -= timedelta(seconds=2)
        self.assertFalse(group.anchor(self.frame))
        self.s.now += timedelta(hours=18, seconds=2)
        self.assertFalse(group.anchor(self.frame))

    def test_selection_pixel_manual_and_new_roster_all_invalidate(self):
        group = self.run_group("all")
        self.assertFalse(group.anchor(self.frame))
        self.s.mode = "auto"
        self.assertTrue(group.anchor(self.frame))
        copy = self.frame.copy()
        copy.putpixel((0, 0), (1, 2, 3))
        self.assertFalse(group.anchor(copy))
        self.assertFalse(walk.Group(self.s, MAIN, GROUP + "第二组").anchor(self.frame))
        self.s.cfg["version"] = "8" * 24
        self.assertFalse(group.anchor(self.frame))

    def test_newest_frame_still_needs_identity_then_skips_only_the_history(self):
        self.run_group()
        group = walk.Group(self.s, MAIN, GROUP)
        turn = Mock()
        with (
            patch.object(walk, "frame", return_value=(self.frame, None)),
            patch.object(walk, "require_group", return_value=self.frame) as identity,
            patch.object(
                group, "consume", side_effect=AssertionError("Unchanged JD reread")
            ),
        ):
            group.read(self.frame, turn, None)
            identity.assert_called_once_with(MAIN, self.frame, None, GROUP)
        self.assertTrue(group.unchanged)
        group.finish()
        self.assertIn("相同", self.s.records[-1][3])
        self.assertEqual(turn.scroll.call_count, 1)

    def test_limit_cannot_seed_a_successful_unchanged_check(self):
        group = walk.Group(self.s, MAIN, GROUP)
        group.messages = 3
        group.limit = True
        group.anchor(self.frame)
        group.finish()
        self.assertEqual(self.s.records[-1][2], "需核对")
        self.assertTrue(self.s.records[-1][-1])
        self.assertFalse(watch._get(self.s.d, self.key))

    def test_keeps_unresolved_warning(self):
        self.run_group()
        watch._set(self.s.d, watch._key("group", GROUP), {"partial": 1, "ids": [4]})
        group = walk.Group(self.s, MAIN, GROUP)
        group.unchanged = True
        group.finish()
        self.assertEqual(self.s.records[-1][2], "需核对")
        self.assertTrue(self.s.records[-1][-1])


class ReturnFocus(unittest.TestCase):
    def test_return_to_caller_only_with_the_same_window_and_user_idle(self):
        for origin, current, tick, owner, expected in (
            (700, MAIN.hwnd, 1400, 100, 1),
            (700, 404, 1400, 100, 0),
            (700, MAIN.hwnd, 1500, 100, 0),
            (700, MAIN.hwnd, 1400, 999, 0),
            (700, MAIN.hwnd, 1400, 0, 0),
        ):
            front = Mock(return_value=origin)
            caller = nav.Navigation()
            caller.start = 1400
            with patch.multiple(
                nav,
                interactive=lambda: True,
                getfg=front,
                visible=lambda h: True,
                enabled=lambda h: True,
                iconic=lambda h: False,
                token=lambda: tick,
                pid=lambda h: {700: 100, MAIN.hwnd: MAIN.pid}.get(h, 200),
                foreground=Mock(),
            ):
                caller.remember(owner)
                caller.active = (MAIN.hwnd, MAIN.pid)
                front.return_value = current
                caller.__exit__(None, None, None)
                self.assertEqual(nav.foreground.call_count, expected)
                if expected:
                    nav.foreground.assert_called_once_with(700)

    def test_inactive_credentials_never_turn_into_a_receipt(self):
        from wx_surface import _tab_receipt

        for wrong in (None, "", True, "0" * 63, "a" * 65, "x" * 64):
            self.assertFalse(_tab_receipt(wrong))
        self.assertEqual(_tab_receipt("b" * 64), "b" * 64)


if __name__ == "__main__":
    unittest.main()
