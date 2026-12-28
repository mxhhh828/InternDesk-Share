"""V13 bridge contract. Synthetic inputs only, no real desktop/messaging access."""

import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import windows_io as bridge

GROUP = "模拟金融内推群（58人）"
CHANNEL = "模拟公众号 · 证券招聘"
TEXT = "【虚构证券研究所】寒假行业研究实习生 请投递至 apply@example.invalid"
ARTICLE = "https://mp.weixin.qq.com/s/SyntheticArticle1"


class WeChatWindows(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("windows_io.Path.is_file", return_value=True))
        self.run = self.enterContext(patch("windows_io.subprocess.run"))

    def reply(self, payload):
        self.run.return_value = SimpleNamespace(
            stdout=json.dumps(payload, ensure_ascii=False)
        )

    def test_quiet_running_probe_does_not_request_titles(self):
        for running in (True, False):
            self.reply({"running": running})
            self.assertIs(bridge.wechat_running(), running)
            args, kw = self.run.call_args
            self.assertEqual(args[0][1:], ["--running"])
            self.assertEqual(json.loads(kw["input"]), [])
            self.assertFalse(kw["shell"])
            self.assertLessEqual(kw["timeout"], 5)
        for bad in ({"running": 1}, ["title"], {"running": True, "names": [GROUP]}):
            self.reply(bad)
            with self.assertRaises(ValueError):
                bridge.wechat_running()

    def test_find_is_metadata_only(self):
        self.reply(
            {"running": True, "names": [GROUP, CHANNEL], "ambiguous": 2, "minimized": 1}
        )
        result = bridge.discover_groups()
        self.assertEqual(
            result,
            {
                "running": True,
                "names": [GROUP, CHANNEL],
                "ambiguous": 2,
                "minimized": 1,
                "unsupported": 0,
                "overflow": 0,
            },
        )
        self.run.assert_called_once()
        args, kw = self.run.call_args
        self.assertEqual(args[0][1:], ["--discover"])
        self.assertEqual(json.loads(kw["input"]), [])
        self.assertFalse(kw["shell"])

    def test_not_running_and_no_candidates_are_different(self):
        self.reply({"running": False, "names": []})
        self.assertFalse(bridge.discover_groups()["running"])
        self.reply({"running": True, "names": [], "unsupported": 1})
        report = bridge.discover_groups()
        self.assertTrue(report["running"])
        self.assertEqual(report["unsupported"], 1)
        self.assertEqual(report["names"], [])

    def test_report_rejects_ambiguous_malformed_and_excess_metadata(self):
        for invalid in (
            {"names": [GROUP, GROUP]},
            {"names": [GROUP, "微信"]},
            {"names": [GROUP, None]},
            {"names": [GROUP], "running": False},
            {"running": 1},
            {"messages": [TEXT]},
            {"overflow": True},
            {"minimized": -2},
            {"unsupported": 1.5},
            {"names": "text"},
            {"names": [f"模拟会话{i}" for i in range(65)]},
        ):
            with self.subTest(case=list(invalid)):
                self.reply({"running": True, "names": [], **invalid})
                with self.assertRaises(ValueError) as err:
                    bridge.discover_groups()
                self.assertNotIn(GROUP, str(err.exception))
                self.assertNotIn(TEXT, str(err.exception))

    def test_can_discover_more_than_12_but_not_read_without_choice(self):
        names = [f"模拟群{i}" for i in range(32)]
        self.reply({"running": True, "names": names})
        self.assertEqual(bridge.discover_groups()["names"], names)
        with self.assertRaises(ValueError):
            bridge.visible_groups(names)
        self.assertEqual(self.run.call_count, 1)

    def test_guards_reject_generic_chats_and_visual_spoofs(self):
        for name in (
            "微信",
            "WeChat (12)",
            "[3条]微信",
            "Weixin",
            "微信电脑版",
            "File Transfer Assistant",
            "订阅号消息（23）",
            "聊天记录",
            "\u202e群聊",
            "投资群\u2069",
            "\ud800",
            "🚀" * 51,
            " (25)",
        ):
            with self.assertRaises(ValueError):
                bridge.visible_groups([name])
        self.run.assert_not_called()
        bridge.check_group_names([GROUP, CHANNEL, "独立会话(12)", "🚀" * 50])

    def test_exact_titles_in_body_never_argv(self):
        unusual = '内推 "晨会" & 本周'
        self.reply([{"title": unusual, "status": "ok", "messages": [TEXT]}])
        self.assertEqual(
            bridge.visible_groups([unusual]), ([(unusual, TEXT)], {unusual: ""})
        )
        args, kw = self.run.call_args
        self.assertEqual(len(args[0]), 1)
        self.assertEqual(json.loads(kw["input"]), [unusual])
        self.assertFalse(kw["shell"])

    def test_inaccessible_windows_drop_even_if_body_present(self):
        for code in (
            "count_changed",
            "minimized",
            "unavailable",
            "ambiguous",
            "no_text",
            "media_only",
            "changed",
        ):
            self.reply([{"title": GROUP, "status": code, "messages": [TEXT]}])
            pairs, stats = bridge.visible_groups([GROUP])
            self.assertFalse(pairs)
            self.assertEqual(stats[GROUP], bridge.GROUP_ISSUES[code])
        self.assertIn("重新选择", bridge.GROUP_ISSUES["count_changed"])

    def test_visible_jobs_articles_and_duplicate_filter(self):
        self.reply(
            [
                {
                    "title": GROUP,
                    "status": "ok",
                    "messages": [
                        TEXT,
                        TEXT,
                        "周五一起吃饭可以吗",
                        "内推 研究员助理 请发申请材料",
                    ],
                },
                {"title": CHANNEL, "status": "ok", "messages": [ARTICLE, ARTICLE]},
            ]
        )
        pairs, stats = bridge.visible_groups([GROUP, CHANNEL])
        self.assertEqual(
            pairs,
            [
                (GROUP, TEXT),
                (GROUP, "内推 研究员助理 请发申请材料"),
                (CHANNEL, ARTICLE),
            ],
        )
        self.assertEqual(stats, {GROUP: "", CHANNEL: ""})

    def test_common_share_link_forms_and_position_words(self):
        for text in (
            "https://mp.weixin.qq.com:443/s/SyntheticArticle123",
            "https%3A%2F%2Fmp.weixin.qq.com%2Fs%2FSyntheticArticle124",
            "ht\u200btps://mp.wei\u200bxin.qq.com/s/SyntheticArticle123",
            "【虚构银行】岗位职责：整理行业数据库。",
        ):
            self.assertEqual(
                bridge.selected("微信", [GROUP, text], [GROUP]), (GROUP, text)
            )

    def test_malformed_response_is_rejected(self):
        for invalid in (
            [],
            {},
            [{"title": "其他群", "status": "ok", "messages": [TEXT]}],
            [{"title": GROUP, "status": [], "messages": [TEXT]}],
            [{"title": GROUP, "status": "ok", "messages": [TEXT] * 31}],
            [{"title": GROUP, "status": "ok", "messages": [None]}],
            [{"title": GROUP, "status": "ok", "messages": [TEXT * 4000]}],
        ):
            self.reply(invalid)
            with self.assertRaises(ValueError):
                bridge.visible_groups([GROUP])

    def test_crash_and_timeout_do_not_disclose_context(self):
        for cause in (
            OSError(GROUP),
            subprocess.TimeoutExpired(GROUP, 12),
            subprocess.CalledProcessError(2, [GROUP], output=TEXT),
        ):
            self.run.side_effect = cause
            with self.assertRaises(ValueError) as err:
                bridge.discover_groups()
            self.assertNotIn(GROUP, str(err.exception))
            self.assertNotIn(TEXT, str(err.exception))

    def test_empty_list_keeps_self_test_protocol(self):
        self.reply([])
        self.assertEqual(bridge.visible_groups([]), ([], {}))
        args, kw = self.run.call_args
        self.assertEqual(len(args[0]), 1)
        self.assertEqual(json.loads(kw["input"]), [])

    def test_notifications_keep_full_whitelisted_title(self):
        for app in ("微信", "WeChat", "Weixin", "微信电脑版"):
            self.assertEqual(
                bridge.selected(app, ["  " + GROUP, TEXT], [GROUP]),
                (GROUP, TEXT),
            )
            self.assertEqual(
                bridge.selected(app, [CHANNEL, ARTICLE], [CHANNEL]),
                (CHANNEL, ARTICLE),
            )
        for payload in (
            [GROUP.replace("58", "59"), TEXT],
            [GROUP, None],
            [None, TEXT],
            [GROUP, "看电影吗"],
        ):
            self.assertIsNone(bridge.selected("微信", payload, [GROUP]))
        self.assertIsNone(bridge.selected("其他软件", [GROUP, TEXT], [GROUP]))

    def test_missing_binary_has_clear_fallback(self):
        with (
            patch("windows_io.Path.is_file", return_value=False),
            self.assertRaisesRegex(ValueError, "完整解压"),
        ):
            bridge.discover_groups()
        self.run.assert_not_called()
