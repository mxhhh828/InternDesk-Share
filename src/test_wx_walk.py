"""Offline replay of the Windows source walker.

Pixels, OCR boxes, window handles and input ticks below are all invented. Import
the navigator against *blocked* native bindings, independently of the production
module cache. No real desktop, OCR engine, installation or ledger is required.
"""

import ctypes
import importlib.util
import json
import sqlite3
import sys
import unittest
from contextlib import ExitStack, nullcontext
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np
from PIL import Image

import wx_compare as comparison
import wx_lens as lens
import wx_watch as watch
from wx_surface import Pause, Report, Window

read_pixels = lens.read


def blocked(name):
    return Mock(
        name=name, side_effect=AssertionError("Unexpected desktop access: " + name)
    )


class NoDLL:
    def __getattr__(self, name):
        return blocked(name)


def isolated(name):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location("_offline_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with patch.object(ctypes, "WinDLL", lambda *a, **kw: NoDLL(), create=True):
    nav = isolated("wx_nav")
with patch.dict(sys.modules, {"wx_nav": nav}):
    walk = isolated("wx_walk")

GROUP = "虚构投研内推群"
ACCOUNT = "模拟金融日报"
TITLE = "模拟证券行研实习生招聘"
URL = "https://mp.weixin.qq.com/s/SimulatedJob123"
JD = (
    TITLE
    + "\n工作内容包括整理行业数据、阅读上市公司公告和报告，跟踪上下游产业链的最新变化，"
    "梳理产品价格、销量与库存，协助维护模型并撰写研究报告。"
    "岗位要求具备良好的文字表达能力、严谨的数据核对习惯及团队沟通能力，"
    "能够独立完成公开资料搜集与图表制作。\n投递邮箱：research@example.invalid"
)
NOW = datetime(2027, 1, 1, 0, 12, tzinfo=timezone(timedelta(hours=8)))
MAIN = Window("main", 101, 51, 0, 0, 800, 560, 96, False, True, "mock")
PANE = replace(MAIN, kind="search", hwnd=102, width=368, height=480, foreground=False)
READER = replace(MAIN, kind="reader", hwnd=201, pid=75)
FEED = replace(MAIN, kind="feed", hwnd=103)
HEAD = lens.Header(267, 80, GROUP + "(23)", GROUP, False, True)
STREAM = lens.Header(0, 80, "公众号", "", True, False)


def line(x, cy, text, right=None, score=0.98):
    return lens.Line(x, cy - 7, right or x + len(text) * 12, cy + 7, text, score)


def result_rows(section="群聊", name=GROUP, pos=68, score=0.98):
    return [line(16, 20, section), line(60, pos, name, score=score)]


def article(author=ACCOUNT, title=TITLE, url=URL):
    return dict(author=author, title=title, url=url)


def post(title=TITLE, when="今天", token="a"):
    return dict(title=title, when=when, token=token * 64)


def wall(height=722, width=480):
    """One tall received message and a second short reply, no saved images."""
    image = np.full((height, width, 3), 230, np.uint8)
    rng = np.random.default_rng(2027)
    for top, end in [(40, 593), (615, 690)]:
        image[top:end, 69:344] = 255
        for y in range(top + 10, end - 8, 18):
            ink = rng.integers(15, 160, size=(7, 232, 1), dtype=np.uint8)
            gaps = np.repeat(rng.random(58) > 0.62, 4)
            ink[:, gaps] = 255
            image[y : y + 7, 92:324] = ink
    # A separate outgoing bubble and sender avatars never reach the parser.
    image[60:150, 360:460] = [160, 239, 88]
    image[40:78, 15:50] = 80
    return Image.fromarray(image)


class FakeTime:
    def __init__(self):
        self.elapsed = 0.0

    def monotonic(self):
        return self.elapsed

    def sleep(self, seconds):
        self.elapsed += seconds


class Memory:
    def __init__(self):
        self.rows = {}

    def value(self, key, value=None):
        if value is not None:
            self.rows[key] = value
        return self.rows.get(key, "")


class FakeSession:
    def __init__(self):
        self.mode = "auto"
        self.d = Memory()
        self.cfg = {"groups": [GROUP], "accounts": [ACCOUNT]}
        self.c = {"排除": "美团"}
        self.now = NOW
        self.stopped = False
        self.tallies = {}
        self.entries = []
        self.records = []
        self.stages = []
        self.items = []
        self.extra = ""
        self.outcome = dict(added=1, duplicate=0, ids=[101], links=0, partial=False)

    def clock(self):
        return self.now

    def fast_cancel(self):
        return self.stopped

    def check(self):
        if self.stopped:
            raise Pause("stopped")

    def stage(self, label):
        self.check()
        self.stages.append(label)

    def suggest(self, kind, name):
        self.items.append((kind, name))

    def _row(self, kind, name):
        if name not in self.cfg[kind + "s"]:
            raise AssertionError("Unapproved source used")
        return self.tallies.setdefault(
            (kind, name), dict(added=0, duplicate=0, links=0, partial=0)
        )

    def ingest(self, kind, name, **values):
        self.check()
        row = self._row(kind, name)
        self.entries.append((kind, name, values))
        for key in row:
            row[key] += self.outcome[key]
        return self.outcome.copy()

    def record(self, kind, name, status="", detail="", *, problem=False):
        self.check()
        self._row(kind, name)
        self.records.append((kind, name, status, detail, problem))


class Offline(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.use = stack.enter_context
        self.session = FakeSession()
        self.report = Report(MAIN, [], [], watch.IDLE_SECONDS * 1000, "ok")
        self.timer = FakeTime()
        self.surface = SimpleNamespace(
            inspect=Mock(return_value=self.report),
            capture=blocked("capture"),
            article=blocked("article"),
            profile=blocked("profile"),
            select_post=blocked("select_post"),
            tab_marker=Mock(return_value=""),
            return_tab=blocked("return_tab"),
        )
        for module in (nav, walk):
            self.use(patch.object(module, "surface", self.surface))
            self.use(patch.object(module, "time", self.timer))
        self.ocr = self.use(patch.object(lens, "read", blocked("OCR")))
        self.turn = Mock(spec=nav.Navigation)
        self.turn.start = 910
        self.turn.focus.side_effect = lambda w, **kw: w
        self.turn.open_reader.side_effect = lambda w, op: op()

    def paused(self, code, fn, *args, **kwargs):
        with self.assertRaises(Pause) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def lines(self, rows):
        self.ocr.side_effect = None
        self.ocr.return_value = rows


class Lens(Offline):
    def test_mock_ocr_restores_coordinates_from_dark_cropped_scaled_input(self):
        pixels = np.full((220, 520, 3), 25, np.uint8)
        pixels[80:108, 160:303] = 210
        image = Image.fromarray(pixels)
        box = [[52, 32], [104, 32], [104, 68], [52, 68]]
        predictions = [
            (box, "    ", 0.98),
            (box, "假阳性", 0.71),
            (box, " 群聊 ", 0.924),
        ]
        engine = Mock(return_value=(predictions, None))
        reader = SimpleNamespace(_engine_lock=nullcontext(), engine=lambda: engine)
        with patch.dict(sys.modules, {"local_ocr": reader}):
            found = read_pixels(image, (100, 50, 400, 200), factor=2, minscore=0.8)
            self.assertEqual(found, [lens.Line(120, 60, 146, 78, "群聊", 0.924)])
            self.assertEqual(read_pixels(image, (0, 0, 20, 30)), [])
        engine.assert_called_once()
        self.assertGreater(int(engine.call_args.args[0][0, 0, 0]), 200)

    def test_double_dpi_keeps_native_coordinates_and_ambiguity_guards(self):
        pix = np.full((1120, 1600, 3), 230, np.uint8)
        pix[:, :534] = 198
        self.lines([line(170, 100, "搜索"), line(556, 105, GROUP + "（42）")])
        header = lens.header(Image.fromarray(pix), 2)
        self.assertEqual((header.group, header.divider, header.top), (GROUP, 534, 160))
        rows = [line(32, 40, "群聊"), line(120, 136, GROUP)]
        self.assertEqual(lens.choose_result(rows, 2, "group", GROUP).y, 136)
        rows += [line(32, 230, "联系人"), line(120, 326, GROUP)]
        self.paused("ambiguous", lens.choose_result, rows, 2, "group", GROUP)

    def test_empty_search_needs_the_focus_outline_and_only_the_placeholder(self):
        pixels = np.full((130, 610, 3), 235, np.uint8)
        accent = [24, 194, 73]
        pixels[39:70, 72] = accent
        pixels[39:70, 285] = accent
        self.assertFalse(lens.focused_search(Image.fromarray(pixels), 1))
        pixels[39, 72:286] = accent
        pixels[69, 72:286] = accent
        image = Image.fromarray(pixels)
        self.lines([line(98, 54, "已有内容")])
        self.assertTrue(lens.focused_search(image, 1))
        self.assertFalse(lens.focused_search(image, 1, empty=True))
        self.lines([line(98, 54, "搜索")])
        self.assertTrue(lens.focused_search(image, 1, empty=True))

    def test_group_identity_needs_complete_header_on_right_and_member_count(self):
        screen = np.full((560, 800, 3), 230, np.uint8)
        screen[:, :267] = 198
        image = Image.fromarray(screen)
        sidebar = [line(85, 50, "搜索"), line(115, 57, GROUP + "(23)")]
        self.lines(sidebar)
        self.assertFalse(lens.header(image).group)
        self.lines(
            sidebar
            + [line(280, 52, "虚构投研", 329), line(333, 52, "内推群（２３人）")]
        )
        head = lens.header(image)
        self.assertEqual((head.group, head.search, head.divider), (GROUP, True, 267))
        for suffix in ("", "(1)", "（23人", "(23)...", "（0）"):
            with self.subTest(suffix=suffix):
                self.assertFalse(lens.split_title(GROUP + suffix))
        self.lines([line(280, 52, GROUP, 378), line(431, 52, "(23)")])
        self.assertFalse(lens.header(image).group)
        self.lines([line(280, 52, GROUP + "(23)", score=0.76)])
        self.assertFalse(lens.header(image).group)

    def test_chat_crop_excludes_pinned_area_and_editor_or_aborts_without_border(self):
        pixels = np.full((560, 800, 3), 230, np.uint8)
        self.paused(
            "invalid_layout", lens.chat_region, Image.fromarray(pixels), HEAD, 1
        )
        pixels[80:120, 267:] = 210
        pixels[435:, 267:] = 18
        crop = lens.chat_region(Image.fromarray(pixels), HEAD, 1)
        self.assertEqual(crop.width, 800 - 267 - 13)
        self.assertEqual(crop.getextrema(), ((230, 230),) * 3)
        self.assertLess(crop.height, 435 - 120)

    def test_candidates_never_from_contacts_chat_history_or_external_search(self):
        for section in (
            "联系人",
            "群聊成员",
            "聊天记录",
            "小程序",
            "网络结果",
            "搜一搜",
            "功能",
        ):
            with self.subTest(section=section):
                rows = result_rows() + [line(16, 113, section), line(60, 161, GROUP)]
                self.assertEqual(len(lens.results(rows, 1)), 1)
                self.assertIsNone(
                    lens.choose_result(result_rows(section), 1, "group", GROUP)
                )
        self.assertIsNone(lens.choose_result(result_rows("公众号"), 1, "group", GROUP))
        self.assertIsNone(lens.choose_result(result_rows("群聊"), 1, "account", GROUP))

    def test_only_exact_unambiguous_rows_can_be_selected(self):
        for text in (GROUP[:-1], GROUP + "2", GROUP + "…", "包含：" + GROUP):
            self.assertIsNone(
                lens.choose_result(result_rows(name=text), 1, "group", GROUP)
            )
        for rows in (
            result_rows(score=0.7),
            result_rows(pos=38),
            [line(16, 20, "群聊", score=0.7), line(60, 68, GROUP)],
        ):
            self.assertIsNone(lens.choose_result(rows, 1, "group", GROUP))
        self.assertEqual(
            lens.choose_result(result_rows(), 1, "group", GROUP).name, GROUP
        )
        self.paused(
            "ambiguous",
            lens.choose_result,
            result_rows() + [line(60, 132, GROUP)],
            1,
            "group",
            GROUP,
        )

    def test_recent_section_is_not_classified_as_a_group_or_account(self):
        for name in (GROUP, ACCOUNT):
            with self.subTest(name=name):
                rows = result_rows("最近使用", name)
                self.assertFalse(
                    [
                        r
                        for r in lens.results(rows, 1)
                        if r.label in ("group", "account")
                    ]
                )

    def test_recent_rejects_public_accounts_and_groups_without_group_cues(self):
        for category, text in (("account", ACCOUNT), ("group", "模拟小王")):
            self.assertIsNone(
                lens.choose_result(result_rows("最常使用", text), 1, category, text)
            )
        self.assertEqual(
            lens.choose_result(result_rows("最常使用"), 1, "group", GROUP).name, GROUP
        )

    def test_same_name_contact_blocks_recent_group_choice_in_either_order(self):
        for first, second in (("联系人", "最常使用"), ("最常使用", "联系人")):
            with self.subTest(first=first):
                rows = result_rows(first) + [
                    line(16, 115, second),
                    line(60, 163, GROUP),
                ]
                try:
                    result = lens.choose_result(rows, 1, "group", GROUP)
                except Pause as e:
                    self.assertEqual(e.code, "ambiguous")
                else:
                    self.assertIsNone(result)

    def test_bubble_wrapping_keeps_title_order_and_email_boundaries(self):
        self.lines(
            [
                line(196, 47, "研实习", 327),
                line(81, 48, "模拟证券行", 193),
                line(83, 67, "生招聘", 173),
                line(82, 88, "工作内容：", 329),
                line(81, 106, "校对数据与模型", 328),
                line(81, 125, "投递邮箱：research@example.invalid", 329),
                line(81, 142, "另附成绩单"),
            ]
        )
        raw = lens.body(None, (69, 38, 344, 164), 1)
        self.assertEqual(lens.exact(raw.splitlines()[0]), lens.exact(TITLE))
        self.assertEqual(
            raw.splitlines()[1:],
            [
                "工作内容：",
                "校对数据与模型",
                "投递邮箱：research@example.invalid",
                "另附成绩单",
            ],
        )

    def test_only_received_rectangles_and_clipped_edges_are_identified(self):
        image = wall()
        cells = lens.incoming(image, 1)
        self.assertEqual(
            [c.box for c in cells], [(69, 40, 344, 593), (69, 615, 344, 690)]
        )
        clipped = lens.incoming(image.crop((0, 93, 480, 480)), 1)
        self.assertEqual(len(clipped), 1)
        self.assertTrue(clipped[0].start_cut and clipped[0].end_cut)
        self.assertFalse(lens.incoming(Image.new("RGB", (480, 250), "grey"), 1))

    def test_three_screen_join_matches_every_pixel_and_rejects_unknown_offsets(self):
        complete = wall()
        older, middle, newer = [
            complete.crop((0, y, 480, y + 360)) for y in (0, 188, 362)
        ]
        joined = lens.stitch(middle, newer, 1)
        self.assertIsNotNone(joined)
        full = lens.stitch(older, joined, 1)
        self.assertEqual(full.size, complete.size)
        self.assertEqual(full.tobytes(), complete.tobytes())
        self.assertIs(lens.stitch(older, full, 1), full)
        self.assertIsNone(lens.stitch(older, newer, 1))
        self.assertIsNone(lens.stitch(older.resize((479, 360)), middle, 1))
        self.assertIsNone(lens.stitch(Image.new("RGB", (480, 360), "white"), middle, 1))

    def test_repetitive_overlap_is_not_sufficient_to_reconstruct_a_message(self):
        row = np.random.default_rng(9).integers(0, 255, (40, 480, 3), dtype=np.uint8)
        tiled = Image.fromarray(np.tile(row, (12, 1, 1)))
        self.assertIsNone(
            lens.stitch(tiled.crop((0, 0, 480, 360)), tiled.crop((0, 21, 480, 381)), 1)
        )

    def test_date_rollover_and_future_dates_do_not_become_today(self):
        for stamp, expected in [
            ("刚刚", NOW.date()),
            ("11分钟前", NOW.date()),
            ("13分钟前", date(2026, 12, 31)),
            ("昨天 下午 11:43", date(2026, 12, 31)),
            ("前天", date(2026, 12, 30)),
            ("星期四", date(2026, 12, 31)),
            ("12月29日", date(2026, 12, 29)),
            ("2027年1月5日", None),
            ("2026年2月29日", None),
            ("周五", None),
            ("招聘截止12月29日", None),
            ("25:61", None),
        ]:
            with self.subTest(stamp=stamp):
                self.assertEqual(lens.message_day(stamp, NOW), expected)
        self.assertTrue(walk.post_ok(self.session, "4天前"))
        self.assertFalse(walk.post_ok(self.session, "5天前"))

    def test_native_profile_numeric_dates_share_the_same_recency_cutoff(self):
        for stamp in (
            "2026-12-19",
            "2026/12/19",
            "2026.12.19",
            "12.19",
            "12/19",
            "12-19",
        ):
            with self.subTest(stamp=stamp):
                self.assertEqual(lens.message_day(stamp, NOW), date(2026, 12, 19))
                self.assertFalse(walk.post_ok(self.session, stamp))
        self.assertIsNone(lens.message_day("2026-02-30", NOW))
        self.assertIsNone(lens.message_day("2027-05-30", NOW))

    def test_system_date_must_be_centered_above_this_bubble(self):
        image = wall()
        cell = lens.Bubble((69, 240, 344, 416), False, False)
        self.lines([line(215, 202, "昨天", 277), line(170, 220, "前天", 206)])
        self.assertEqual(lens.above_day(image, cell, 1, NOW, 177), date(2026, 12, 31))
        self.assertIsNone(lens.above_day(image, cell, 1, NOW, 215))
        self.ocr.assert_called_once()

    def test_feed_card_does_not_take_a_second_accounts_title(self):
        self.lines(
            [
                line(159, 119, ACCOUNT),
                line(395, 119, "昨天"),
                line(159, 143, TITLE),
                line(159, 187, "模拟文摘"),
                line(396, 187, "今天"),
                line(159, 211, "另一条资讯"),
            ]
        )
        cards = lens.feed_cards(Image.new("RGB", (800, 560)), STREAM, 1)
        self.assertEqual(
            [(a.name, a.title, a.when) for a in cards],
            [(ACCOUNT, TITLE, "昨天"), ("模拟文摘", "另一条资讯", "今天")],
        )
        self.assertEqual(lens.feed_cards(None, HEAD, 1), [])

    def test_wrapped_feed_title_must_not_be_returned_as_a_truncated_match(self):
        first, second = "上海某头部券商研究所行业研究实习", "生招聘"
        self.lines(
            [
                line(159, 119, ACCOUNT),
                line(395, 119, "昨天"),
                line(159, 142, first, 457),
                line(159, 162, second),
            ]
        )
        cards = lens.feed_cards(Image.new("RGB", (800, 560)), STREAM, 1)
        self.assertIn([r.title for r in cards], ([], [first + second]))


class Navigation(Offline):
    def setUp(self):
        super().setUp()
        self.use(
            patch.multiple(
                nav,
                interactive=Mock(return_value=True),
                dpimode=None,
                token=Mock(return_value=910),
                keyboard=Mock(return_value=0),
                getfg=Mock(return_value=MAIN.hwnd),
                pid=Mock(return_value=MAIN.pid),
                pointer=Mock(return_value=(40, 120)),
                uptime=Mock(return_value=950),
                stable=Mock(),
                visible=Mock(return_value=True),
                _send=Mock(),
            )
        )
        self.hop = nav.Navigation(self.session.fast_cancel)
        self.hop.start = 910
        self.hop.until = 540

    def test_cancellation_input_lock_timeout_and_focus_all_prevent_scroll(self):
        for target, value, code in (
            ("token", 912, "interrupted"),
            ("keyboard", 0x8000, "interrupted"),
            ("interactive", False, "locked"),
            ("getfg", READER.hwnd, "inactive"),
        ):
            with (
                self.subTest(target=target),
                patch.object(nav, target, return_value=value),
            ):
                self.paused(code, self.hop.scroll, MAIN, HEAD, "chat", -2)
        self.timer.elapsed = 540
        self.paused("time_limit", self.hop.scroll, MAIN, HEAD, "chat", 1)
        self.session.stopped = True
        self.paused("stopped", self.hop.scroll, MAIN, HEAD, "chat", 1)
        nav._send.assert_not_called()

    def test_user_moves_between_wheel_ticks_and_remaining_steps_are_cancelled(self):
        nav.token.side_effect = [910, 910, 911]
        self.paused("interrupted", self.hop.scroll, MAIN, HEAD, "chat", -4)
        self.assertEqual([c.args[1] for c in nav._send.call_args_list], [0x200, 0x20A])
        self.assertTrue(all(c.args[0] == MAIN for c in nav._send.call_args_list))

    def test_stale_or_wrong_popup_is_never_a_navigation_target(self):
        for panes in (
            [],
            [PANE, PANE],
            [replace(PANE, pid=888)],
            [replace(PANE, kind="main")],
        ):
            self.report.searches = panes
            self.paused("search_missing", self.hop.popup, MAIN)
        self.report.searches = [replace(PANE, x=PANE.x + 2)]
        self.paused("changed", self.hop.reveal, MAIN, PANE)
        nav._send.assert_not_called()

    def test_dismiss_rechecks_popup_origin_and_owner_before_touching_the_title_bar(
        self,
    ):
        self.surface.capture = Mock(return_value=object())
        self.hop._click = Mock()
        with patch.object(lens, "focused_search", return_value=True):
            for replacement in (
                replace(PANE, x=8),
                replace(PANE, hwnd=215),
                replace(PANE, dpi=192),
            ):
                self.hop.popup = Mock(side_effect=[PANE, replacement])
                self.paused("changed", self.hop.dismiss, MAIN)
                self.hop._click.assert_not_called()
            self.hop.popup = Mock(side_effect=[PANE, replace(PANE, height=520)])
            self.hop.dismiss(MAIN)
            self.hop._click.assert_called_once()
            self.assertEqual(self.hop._click.call_args.args[0], MAIN)

    def test_query_rejects_controls_and_requires_empty_focused_search(self):
        for query in ("", "\n", "招\r聘", "投研\u200b群", "实习\u202e群", "实" * 41):
            self.paused("search_missing", self.hop.query, MAIN, PANE, query)
        self.surface.capture.assert_not_called()
        self.surface.capture = Mock(return_value=Image.new("RGB", (800, 560)))
        self.paused("search_missing", self.hop.query, MAIN, PANE, "内推")
        nav._send.assert_not_called()

    def test_query_is_window_scoped_and_interrupted_mid_word(self):
        self.report.searches = [PANE]
        self.surface.capture = Mock(return_value=object())
        nav.token.side_effect = [910, 910, 911]
        with patch.object(lens, "focused_search", return_value=True):
            self.paused("interrupted", self.hop.query, MAIN, PANE, "实习")
        nav._send.assert_called_once_with(MAIN, 0x102, ord("实"), 1)

    def test_select_never_clicks_wrong_category_prefix_low_score_or_foreign_owner(self):
        row = lens.Result("group", GROUP, 114, 68, 0.98)
        for bad in (
            replace(row, label="account"),
            replace(row, name=GROUP[:-1]),
            replace(row, name=GROUP + "二"),
            replace(row, score=0.80),
            replace(row, y=2),
        ):
            self.paused(
                "search_missing", self.hop.select, MAIN, PANE, bad, "group", GROUP
            )
        self.paused(
            "changed",
            self.hop.select,
            MAIN,
            replace(PANE, pid=999),
            row,
            "group",
            GROUP,
        )
        recent = replace(row, label="recent", name=ACCOUNT)
        self.paused(
            "search_missing", self.hop.select, MAIN, PANE, recent, "account", ACCOUNT
        )
        nav._send.assert_not_called()

    def test_search_requires_two_consistent_screens_before_selecting_a_row(self):
        self.surface.capture = Mock(return_value=object())
        self.hop.open_search = Mock(return_value=PANE)
        self.hop.query = Mock(return_value=PANE)
        self.hop.select = Mock()
        self.hop.dismiss = Mock()
        args = MAIN, HEAD, "group", GROUP, "投研"
        for second, reason in (
            (result_rows("联系人"), "changed"),
            (result_rows(pos=75), "changed"),
            (result_rows() + [line(60, 132, GROUP)], "ambiguous"),
        ):
            with self.subTest(reason=reason):
                self.ocr.side_effect = [result_rows(), second]
                self.paused(reason, self.hop._find, *args)
                self.hop.select.assert_not_called()
        self.assertEqual(self.hop.dismiss.call_count, 3)
        self.ocr.side_effect = [result_rows(), result_rows(pos=70)]
        self.hop._find(*args)
        self.assertEqual(self.hop.select.call_count, 1)
        self.assertEqual(self.hop.select.call_args.args[2].y, 70)

    def test_clipped_group_number_requires_search_focus_and_two_whole_names(self):
        name = "虚构研究团队金融招聘实习71群"
        self.surface.capture = Mock(return_value=object())
        self.hop.open_search = Mock(return_value=PANE)
        self.hop.query = Mock(return_value=PANE)
        self.hop.select = Mock()
        self.hop.dismiss = Mock()
        self.hop.popup = Mock(return_value=PANE)
        clipped = result_rows(name="虚构研究团队金融招聘实习...")
        args = MAIN, HEAD, "group", name, "实习71群"
        self.ocr.side_effect = [clipped]
        with patch.object(lens, "focused_search", return_value=False):
            self.paused("search_missing", self.hop._find, *args)
        nav._send.assert_not_called()
        self.ocr.side_effect = [clipped, result_rows(name=name), result_rows(name=name)]
        with patch.object(lens, "focused_search", return_value=True):
            self.hop._find(*args)
        self.assertEqual(
            [c.args[:3] for c in nav._send.call_args_list],
            [(MAIN, 0x100, 0x28), (MAIN, 0x101, 0x28)],
        )
        self.assertEqual(self.hop.select.call_args.args[2].name, name)
        self.hop.select.assert_called_once()

    def test_numbered_search_fallback_keeps_full_target_and_aborts_on_ambiguity(self):
        name = "虚构研究团队金融招聘实习71群"
        self.surface.capture = Mock(return_value=object())
        self.hop._find = Mock(side_effect=[Pause("not_listed"), Pause("ambiguous")])
        with patch.object(lens, "header", return_value=HEAD):
            self.paused("ambiguous", self.hop.find, MAIN, HEAD, "group", name)
        self.assertEqual(self.hop._find.call_args.args[3:], (name, "实习71群"))
        nav._send.assert_not_called()

    def test_discovery_only_suggests_without_clicking_and_survives_recent_sections(
        self,
    ):
        self.surface.capture = Mock(return_value=object())
        self.hop.open_search = Mock(return_value=PANE)
        self.hop.query = Mock(return_value=PANE)
        self.hop.reveal = Mock(return_value=PANE)
        self.hop.dismiss = Mock()
        rows = result_rows("最近使用", "虚构实习群")
        rows += [line(16, 115, "联系人"), line(60, 163, "私人实习联系人")]
        rows += [line(16, 210, "公众号"), line(60, 258, "模拟实习日报")]
        self.lines(rows)
        items = self.hop.discover(MAIN, HEAD, "实习")
        self.assertIn(("account", "模拟实习日报"), [(a.label, a.name) for a in items])
        self.assertNotIn("私人实习联系人", [a.name for a in items])
        self.hop.dismiss.assert_called_once_with(MAIN)
        nav._send.assert_not_called()

    def fake_tray(self):
        self.surface.tray_main = Mock(return_value=replace(MAIN, foreground=False))
        self.surface.resume_tray = Mock(return_value=942)
        nav.visible.return_value = False
        self.use(patch.object(nav, "root", return_value=MAIN.hwnd))
        self.use(patch.object(nav, "enabled", return_value=True))
        self.use(patch.object(nav, "iconic", return_value=False))
        return self.use(patch.object(nav, "show", return_value=True))

    def test_tray_restores_one_verified_main_and_undoes_only_own_show(self):
        actions = self.fake_tray()
        self.surface.inspect.side_effect = [
            Report(None, [], [], 90000, "not_found"),
            self.report,
            self.report,
        ]
        self.assertEqual(self.hop.restore_tray().main, MAIN)
        self.hop.__exit__(None, None, None)
        self.surface.resume_tray.assert_called_once_with(
            replace(MAIN, foreground=False), 910
        )
        actions.assert_called_once_with(MAIN.hwnd, 7)
        nav._send.assert_not_called()

    def test_tray_never_activates_a_visible_changed_owned_or_disabled_window(self):
        actions = self.fake_tray()
        for key, new in (
            ("visible", True),
            ("pid", 9999),
            ("root", 1),
            ("enabled", False),
            ("iconic", True),
        ):
            with self.subTest(key=key), patch.object(nav, key, return_value=new):
                self.paused("changed", self.hop.restore_tray)
        actions.assert_not_called()
        self.surface.resume_tray.assert_not_called()
        nav._send.assert_not_called()

    def test_tray_never_hides_a_new_window_or_interrupts_user(self):
        actions = self.fake_tray()
        self.hop.restore_tray()
        self.report.main = replace(MAIN, hwnd=MAIN.hwnd + 500)
        self.hop.__exit__(None, None, None)
        self.report.main = MAIN
        nav.token.return_value = 920
        self.hop.__exit__(None, None, None)
        actions.assert_not_called()
        self.surface.resume_tray.assert_called_once()

    def test_tray_user_input_during_identity_check_aborts_restore(self):
        actions = self.fake_tray()
        nav.token.side_effect = [910, 911]
        self.paused("interrupted", self.hop.restore_tray)
        actions.assert_not_called()
        self.surface.resume_tray.assert_not_called()

    def test_tray_stops_if_client_rejects_activation(self):
        actions = self.fake_tray()
        self.surface.resume_tray.side_effect = Pause("untrusted")
        self.paused("untrusted", self.hop.restore_tray)
        self.surface.inspect.assert_not_called()
        actions.assert_not_called()
        nav._send.assert_not_called()

    def test_auto_tray_rechecks_full_idle_interval_before_making_input(self):
        self.fake_tray()
        nav.token.return_value = 945
        stage = Mock()
        self.hop._settle_activation(MAIN, (40, 120), 942, 65, stage)
        self.assertGreaterEqual(self.timer.elapsed, 65)
        self.assertEqual(self.hop.start, 945)
        stage.assert_called_once()
        nav._send.assert_not_called()

    def test_tray_idle_never_absorbs_a_second_event_or_unverified_focus(self):
        self.fake_tray()
        nav.token.side_effect = [945, 945, 946]
        self.paused(
            "interrupted", self.hop._settle_activation, MAIN, (40, 120), 942, 65, None
        )
        nav.token.side_effect = None
        nav.token.return_value = 945
        nav.getfg.return_value = 900
        self.paused(
            "interrupted", self.hop._settle_activation, MAIN, (40, 120), 942, 65, None
        )
        self.assertEqual(self.hop.start, 910)
        nav._send.assert_not_called()

    def test_tray_show_needs_same_identity_and_class_before_reading(self):
        self.fake_tray()
        self.report.main = replace(MAIN, native="other")
        self.paused("changed", self.hop.restore_tray)
        self.assertIsNone(self.hop.from_tray)
        nav._send.assert_not_called()

    def test_restore_does_not_touch_a_window_after_user_interrupt(self):
        self.hop.minimized[MAIN.identity] = MAIN
        nav.token.return_value = 911
        self.hop.__exit__(None, None, None)
        nav.show.assert_not_called()

    def open_pair(self):
        self.report.main = replace(MAIN, foreground=False)
        self.report.readers = [READER]
        nav.getfg.return_value = READER.hwnd
        self.use(patch.object(nav, "foreground", return_value=False))
        self.surface.switch_pane = Mock()

    def test_verified_reader_to_chat_waits_for_a_new_automatic_idle_interval(self):
        self.open_pair()
        old = self.report.main
        self.hop.idle_seconds = watch.IDLE_SECONDS
        self.hop.stage = Mock()

        def switch(*_):
            self.report.main = MAIN
            self.report.readers = [replace(READER, foreground=False)]
            nav.token.return_value = 945
            nav.getfg.return_value = MAIN.hwnd
            return 942, 945

        self.surface.switch_pane.side_effect = switch
        self.assertEqual(self.hop.focus(old), old)
        self.surface.switch_pane.assert_called_once_with(READER, old, 910, "")
        self.assertGreaterEqual(self.timer.elapsed, watch.IDLE_SECONDS)
        self.assertEqual(self.hop.start, 945)
        self.hop.stage.assert_called_once()
        nav._send.assert_not_called()

    def test_never_switch_an_unmatched_or_ambiguous_pair(self):
        self.open_pair()
        original = self.report.main
        for orig, panels, popups, current, error in (
            (original, [READER], [], 999, "inactive"),
            (original, [], [], READER.hwnd, "inactive"),
            (
                original,
                [READER, replace(READER, hwnd=711)],
                [],
                READER.hwnd,
                "inactive",
            ),
            (original, [READER], [PANE], READER.hwnd, "inactive"),
            (replace(original, x=20), [READER], [], READER.hwnd, "changed"),
            (
                original,
                [replace(READER, foreground=False)],
                [],
                READER.hwnd,
                "inactive",
            ),
        ):
            self.report.main, self.report.readers, self.report.searches = (
                orig,
                panels,
                popups,
            )
            nav.getfg.return_value = current
            self.paused(error, self.hop.focus, original)
        self.surface.switch_pane.assert_not_called()
        nav._send.assert_not_called()

    def test_reject_extra_input_after_accessibility_handoff(self):
        self.open_pair()
        nav.token.return_value = 946
        self.paused(
            "interrupted",
            self.hop._settle_activation,
            MAIN,
            (40, 120),
            942,
            65,
            None,
            receipt=945,
        )
        self.assertEqual(self.hop.start, 910)
        self.surface.switch_pane.assert_not_called()
        nav._send.assert_not_called()

    def test_foreground_never_assumed_from_accessibility_success(self):
        self.open_pair()
        self.surface.switch_pane.return_value = (945, 910)
        self.paused("inactive", self.hop.focus, self.report.main)
        self.surface.switch_pane.assert_called_once()
        nav._send.assert_not_called()

    def test_switch_protocol_limits_targets_and_hashes_author(self):
        import wx_surface as wire

        main, reader = MAIN, replace(READER, foreground=False)
        result = dict(
            hwnd=reader.hwnd, pid=reader.pid, activated=0xFFFFFFFA, observed=3
        )
        with patch.object(wire, "_cmd", return_value=result) as command:
            self.assertEqual(
                wire.switch_pane(main, reader, 910, ACCOUNT), (0xFFFFFFFA, 3)
            )
            args = command.call_args.args
            self.assertNotIn(ACCOUNT, str(args))
            self.assertRegex(args[4], "^[0-9a-f]{64}$")
            for target, tick, author in (
                (reader, 910, ""),
                (reader, True, ACCOUNT),
                (reader, 910, ACCOUNT + "\n"),
                (READER, 910, ACCOUNT),
                (PANE, 910, ACCOUNT),
                (replace(reader, minimized=True), 910, ACCOUNT),
            ):
                self.paused("changed", wire.switch_pane, main, target, tick, author)
            command.assert_called_once()
            for changes, error in (
                ({"pid": 520}, "changed"),
                ({"observed": None}, "changed"),
                ({"activated": -1}, "changed"),
                ({"observed": 701}, "interrupted"),
            ):
                command.return_value = dict(result, **changes)
                self.paused(error, wire.switch_pane, main, reader, 910, ACCOUNT)

    def minimized_main(self):
        self.use(patch.object(nav, "iconic", return_value=True))
        self.use(patch.object(nav, "foreground"))

        def show(hwnd, command):
            self.assertEqual(hwnd, MAIN.hwnd)
            nav.iconic.return_value = command == 7
            return True

        self.use(patch.object(nav, "show", side_effect=show))
        return replace(MAIN, x=-32000, y=-32000, minimized=True, foreground=False)

    def test_two_profiles_then_group_reuse_one_verified_main_restore(self):
        original = self.minimized_main()
        second = "模拟证券内推"
        self.session.cfg["accounts"].append(second)
        self.hop.find = Mock()
        scan = walk.Articles(self.session, self.hop)
        scan.find_profile = Mock(side_effect=[None, (READER, []), None, (READER, [])])
        with patch.object(walk, "frame", return_value=(None, HEAD)):
            for account in (ACCOUNT, second):
                self.assertEqual(scan.show_profile(original, account), (READER, []))
        self.assertEqual(
            self.hop.find.call_args_list,
            [call(MAIN, HEAD, "account", n) for n in (ACCOUNT, second)],
        )
        self.assertEqual(self.hop.focus(original), MAIN)
        nav.show.assert_called_once_with(MAIN.hwnd, 9)
        self.hop.__exit__(None, None, None)
        self.assertEqual(
            nav.show.call_args_list, [call(MAIN.hwnd, 9), call(MAIN.hwnd, 7)]
        )

    def test_restore_reuse_rejects_geometry_owner_and_window_changes(self):
        original = self.minimized_main()
        self.assertEqual(self.hop.focus(original), MAIN)
        for current in (
            replace(MAIN, x=3),
            replace(MAIN, height=MAIN.height + 2),
            replace(MAIN, dpi=144),
            replace(MAIN, pid=593),
            replace(MAIN, hwnd=993),
            replace(MAIN, native="other-class"),
            replace(MAIN, minimized=True),
            None,
        ):
            with self.subTest(current=current):
                self.hop.minimized[MAIN.identity] = MAIN
                self.report.main = current
                self.paused("changed", self.hop.focus, original)
                self.hop.__exit__(None, None, None)
                self.assertNotIn(MAIN.identity, self.hop.minimized)
        nav.show.assert_called_once_with(MAIN.hwnd, 9)
        nav.foreground.assert_not_called()

    def test_denied_foreground_restores_only_a_verified_minimized_window(self):
        original = self.minimized_main()
        nav.getfg.return_value = READER.hwnd
        self.paused("inactive", self.hop.focus, original)
        self.hop.__exit__(None, None, None)
        self.assertEqual(
            nav.show.call_args_list, [call(MAIN.hwnd, 9), call(MAIN.hwnd, 7)]
        )

    def test_an_external_restore_or_second_minimization_is_not_our_restore(self):
        original = self.minimized_main()
        nav.iconic.return_value = False
        self.paused("changed", self.hop.focus, original)
        nav.show.assert_not_called()
        nav.iconic.return_value = True
        self.assertEqual(self.hop.focus(original), MAIN)
        nav.iconic.return_value = True
        self.paused("changed", self.hop.focus, original)
        nav.show.assert_called_once_with(MAIN.hwnd, 9)

    def test_input_during_restore_revalidation_blocks_activation_and_cleanup(self):
        original = self.minimized_main()
        self.assertEqual(self.hop.focus(original), MAIN)
        nav.getfg.return_value = READER.hwnd

        def user_returns():
            nav.token.return_value = 911
            return self.report

        self.surface.inspect.side_effect = user_returns
        self.paused("interrupted", self.hop.focus, original)
        self.hop.__exit__(None, None, None)
        nav.foreground.assert_not_called()
        nav.show.assert_called_once_with(MAIN.hwnd, 9)

    def test_reader_handoff_rejects_movement_foreign_foreground_and_late_input(self):
        self.report.readers = [READER]
        for xy, stamp, readers in [
            ((45, 120), 999, [READER]),
            ((40, 120), 3000, [READER]),
            ((40, 120), 999, []),
            ((40, 120), 999, [READER, READER]),
        ]:
            with self.subTest(xy=xy, stamp=stamp, count=len(readers)):
                self.report.readers = readers
                nav.pointer.side_effect = [(40, 120), xy]
                nav.token.side_effect = [910, stamp]
                nav.uptime.side_effect = [950, 1101]
                self.paused("interrupted", self.hop.open_reader, MAIN, lambda: None)
                self.assertEqual(self.hop.start, 910)
        nav.pointer.side_effect = None
        nav.token.side_effect = [910, 999, 999, 1001]
        nav.getfg.side_effect = [MAIN.hwnd, READER.hwnd]
        nav.uptime.side_effect = [950, 1101]
        self.report.readers = [READER]
        self.paused("interrupted", self.hop.open_reader, MAIN, lambda: None)
        self.assertEqual(self.hop.start, 910)

    def test_reader_handoff_handles_tick_wrap_with_stable_foreground_and_no_input(self):
        self.report.readers = [READER]
        nav.uptime.side_effect = [0xFFFFFFF0, 312]
        nav.token.side_effect = [910] + [12] * 30
        nav.getfg.side_effect = [MAIN.hwnd] + [READER.hwnd] * 30
        result = self.hop.open_reader(MAIN, lambda: "opened")
        self.assertEqual((result, self.hop.start), ("opened", 12))
        nav._send.assert_not_called()

    def test_reader_event_cannot_reset_auto_idle_on_an_unready_desktop(self):
        self.report.readers = [READER]
        self.report.idle = 320
        self.hop.idle_seconds = watch.IDLE_SECONDS
        self.hop.stage = Mock()

        def open_post():
            nav.getfg.return_value = READER.hwnd
            nav.token.return_value = 962
            nav.uptime.return_value = 1088

        self.paused("interrupted", self.hop.open_reader, MAIN, open_post)
        self.assertGreaterEqual(self.timer.elapsed, watch.IDLE_SECONDS)
        self.assertEqual(self.hop.start, 910)
        self.hop.stage.assert_called_once()
        nav._send.assert_not_called()

    def test_auto_reader_wait_is_cancellable_and_does_not_extend_without_limit(self):
        self.report.readers = [READER]
        self.hop = nav.Navigation(
            self.session.fast_cancel, idle_seconds=watch.IDLE_SECONDS
        )
        self.hop.start = 910
        self.hop.until = 540
        self.hop.cancel = lambda: self.timer.elapsed >= 1

        def open_post():
            nav.getfg.return_value = READER.hwnd
            nav.token.return_value = 962
            nav.uptime.return_value = 1088

        self.paused("stopped", self.hop.open_reader, MAIN, open_post)
        self.assertLess(self.timer.elapsed, 2)
        self.assertEqual(self.hop.start, 910)
        self.assertLessEqual(self.hop.until + self.hop.idle_allowance, 930)
        nav._send.assert_not_called()

    def test_reader_activation_requires_matching_verified_profile(self):
        self.surface.profile = Mock(return_value=(ACCOUNT + "二", []))
        nav.pid.return_value = READER.pid
        self.paused("not_profile", self.hop.focus, READER)
        self.paused("not_profile", self.hop.focus, READER, profile_name=ACCOUNT)
        nav.foreground.assert_not_called()


class GroupReplay(Offline):
    def setUp(self):
        super().setUp()
        self.group = walk.Group(self.session, MAIN, GROUP)
        self.image = wall()
        self.top, self.middle, self.latest = [
            self.image.crop((0, y, 480, y + 360)) for y in (0, 188, 362)
        ]

    def script(self, frames):
        self.use(patch.object(walk, "frame", side_effect=frames))
        self.use(patch.object(lens, "chat_region", side_effect=lambda image, *_: image))

    def test_wrong_conversation_never_reaches_body_ocr_after_search(self):
        person = replace(HEAD, label=GROUP, group="")
        self.use(patch.object(walk, "frame", return_value=(self.latest, person)))
        crop = self.use(
            patch.object(lens, "chat_region", blocked("private conversation"))
        )
        self.paused("inactive_chat", walk.open_group, self.turn, MAIN, GROUP)
        self.turn.find.assert_called_once_with(MAIN, person, "group", GROUP)
        crop.assert_not_called()
        self.ocr.assert_not_called()

    def test_long_message_read_exactly_once_after_complete_overlap(self):
        self.script(
            [
                (im, HEAD)
                for im in (self.latest, self.middle, self.top, self.top, self.latest)
            ]
        )
        seen = []

        def read(image, box, scale):
            seen.append((image.height, box))
            return JD if box[3] - box[1] > 200 else "一条与招聘无关的普通回复"

        with (
            patch.object(lens, "body", side_effect=read),
            patch.object(lens, "above_day", return_value=date(2026, 12, 31)),
        ):
            self.group.read(self.latest, self.turn, HEAD)
        self.assertEqual(seen, [(360, (69, 253, 344, 328)), (722, (69, 40, 344, 593))])
        self.assertEqual(self.group.pages, 3)
        self.assertFalse(self.group.gap)
        self.assertEqual(
            self.session.entries,
            [
                (
                    "group",
                    GROUP,
                    dict(
                        body=JD, observed="2026-12-31", single_bubble=True, method="ocr"
                    ),
                )
            ],
        )
        self.assertLess(self.turn.scroll.call_args_list[-1].args[-1], 0)

    def test_page_mode_never_reads_or_stitches_clipped_text(self):
        self.lines([])
        self.group.read(self.latest)
        self.group.finish()
        self.assertFalse(self.session.entries)
        self.assertEqual(self.ocr.call_count, 1)
        self.assertEqual(self.ocr.call_args.args[1], (69, 253, 344, 328))
        self.assertIn("部分", self.session.records[0][3])

    def test_failed_overlap_is_reported_and_cannot_borrow_a_different_bubble(self):
        blank = Image.new("RGB", self.latest.size, "grey")
        self.script([(im, HEAD) for im in (self.latest, blank, blank, self.latest)])
        self.lines([])
        self.group.read(self.latest, self.turn, HEAD)
        self.group.finish()
        self.assertTrue(self.group.gap)
        self.assertTrue(self.session.records[0][-1])
        self.assertFalse(self.session.entries)
        self.assertEqual(self.ocr.call_count, 1)
        self.assertEqual(
            [c.args[-1] for c in self.turn.scroll.call_args_list], [-14, 3, -1, -8]
        )

    def test_wrong_title_after_scroll_blocks_join_and_stale_restore(self):
        switched = replace(HEAD, group=GROUP + "二")
        self.script([(self.latest, HEAD), (self.middle, switched)])
        self.lines([])
        with patch.object(lens, "stitch", blocked("stale stitch")):
            self.paused("inactive_chat", self.group.read, self.latest, self.turn, HEAD)
        self.assertEqual(self.turn.scroll.call_count, 2)
        self.assertFalse(self.session.entries)

    def test_user_interrupt_stops_before_restore_or_next_ocr(self):
        self.script([(self.latest, HEAD)])
        self.turn.scroll.side_effect = [None, Pause("interrupted")]
        self.lines([])
        self.paused("interrupted", self.group.read, self.latest, self.turn, HEAD)
        self.assertEqual(self.turn.scroll.call_count, 2)
        self.assertEqual(self.ocr.call_count, 1)
        self.assertFalse(self.session.entries)

    def test_size_guard_caps_reconstruction_before_allocating_another_frame(self):
        self.script([(self.latest, HEAD)])
        self.lines([])
        with patch.object(walk, "MAX_STITCH_PIXELS", 1000):
            self.group.read(self.latest, self.turn, HEAD)
        self.assertTrue(self.group.limit)
        self.assertEqual(self.turn.scroll.call_count, 1)


class Articles(Offline):
    def setUp(self):
        super().setUp()
        self.reader = walk.Articles(self.session, self.turn)
        self.report.readers = [READER]

    def test_same_headline_in_another_reader_cannot_consume_the_tab_receipt(self):
        old = replace(READER, hwnd=260, foreground=False)
        self.reader.open_tab = (old.identity, "a" * 64)
        self.report.readers = [old, READER]
        self.surface.article = Mock(return_value=article())
        self.paused("changed", self.reader.opened, ACCOUNT, TITLE, "今天")
        self.assertIsNone(self.reader.open_tab)
        self.surface.article.assert_not_called()
        self.surface.return_tab.assert_not_called()
        self.assertFalse(self.session.entries)
        self.assertFalse(self.session.d.rows)

    def test_profile_selection_is_bound_to_its_reader_even_without_tab_support(self):
        self.reader.show_profile = Mock(return_value=(READER, [post()]))
        self.surface.select_post = Mock(return_value="")
        self.reader.feed = Mock()
        for other in (
            replace(READER, pid=949),
            replace(READER, hwnd=203),
            replace(READER, native="new"),
            replace(READER, x=11),
            replace(READER, dpi=144),
        ):
            with self.subTest(other=other):
                self.report.readers = [other]
                self.paused("changed", self.reader.collect, MAIN)
                self.assertIsNone(self.reader.open_window)
        self.reader.feed.assert_not_called()
        self.surface.article.assert_not_called()
        self.assertFalse(self.session.entries)

    def test_changed_window_after_opening_profile_aborts_before_any_article_action(
        self,
    ):
        self.reader.find_profile = Mock(
            side_effect=[None, (replace(READER, hwnd=492), [post()])]
        )
        self.surface.tab_marker.return_value = "d" * 64
        with patch.object(walk, "frame", return_value=(None, HEAD)):
            self.paused("changed", self.reader.collect, MAIN)
        self.surface.select_post.assert_not_called()
        self.surface.article.assert_not_called()
        self.surface.return_tab.assert_not_called()

    def test_profile_replacement_never_requires_a_tab_marker_to_be_detected(self):
        self.surface.tab_marker.return_value = ""
        self.reader.find_profile = Mock(
            side_effect=[None, (replace(READER, pid=492), [post()])]
        )
        with patch.object(walk, "frame", return_value=(None, HEAD)):
            self.paused("changed", self.reader.collect, MAIN)
        self.surface.select_post.assert_not_called()
        self.surface.article.assert_not_called()

    def test_reader_losing_focus_during_body_read_cannot_commit_or_be_marked_seen(self):
        active = READER.hwnd

        def guard(w=None):
            if w and w.hwnd != active:
                raise Pause("inactive")

        def response(w, *, byline=False):
            nonlocal active
            if byline:
                return article()
            # A foreground switch need not produce another keyboard event.
            active = 707
            return dict(article(), body=JD)

        self.turn.guard.side_effect = guard
        self.surface.article = Mock(side_effect=response)
        self.reader.open_tab = (READER.identity, "f" * 64)
        self.paused("inactive", self.reader.opened, ACCOUNT, TITLE, "今天")
        self.assertFalse(self.session.entries)
        self.assertFalse(self.session.d.rows)
        self.surface.return_tab.assert_not_called()

    def test_unapproved_account_cannot_read_a_body_even_if_its_byline_matches(self):
        other = ACCOUNT + "第二版"
        self.paused("reading_mismatch", self.reader.read, READER, article(other), other)
        self.surface.article.assert_not_called()

    def test_partial_article_cannot_mask_a_focus_change_and_continue_to_next_post(self):
        items = [post(), post(TITLE + "二", token="b")]
        self.reader.show_profile = Mock(return_value=(READER, items))
        self.surface.select_post = Mock(return_value="")
        active = READER

        def guard(w=None):
            if w and active != w:
                raise Pause("inactive")

        def response(w, *, byline=False):
            nonlocal active
            if byline:
                return article()
            active = MAIN
            raise Pause("partial")

        self.turn.guard.side_effect = guard
        self.surface.article = Mock(side_effect=response)
        self.paused("inactive", self.reader.collect, MAIN)
        self.assertEqual(self.surface.select_post.call_count, 1)
        self.assertFalse(self.session.entries)
        self.assertFalse(self.session.d.rows)

    def test_missing_middle_card_is_reported_and_next_verified_card_is_collected(self):
        items = [post(), post(TITLE + "二", token="b"), post(TITLE + "三", token="c")]
        self.reader.show_profile = Mock(return_value=(READER, items))
        self.surface.select_post = Mock(side_effect=["", Pause("no_post"), ""])
        first, last = article(), article(title=items[2]["title"], url=URL + "3")
        self.surface.article = Mock(
            side_effect=[first, dict(first, body=JD), last, dict(last, body=JD)]
        )
        self.reader.feed = Mock(side_effect=Pause("feed_missing"))
        self.reader.collect(MAIN)
        self.assertEqual(self.reader.show_profile.call_count, 3)
        self.assertEqual(
            [c.args[1] for c in self.surface.select_post.call_args_list],
            [i["token"] for i in items],
        )
        self.assertEqual([v[2]["url"] for v in self.session.entries], [URL, URL + "3"])
        self.assertFalse(self.reader.known(ACCOUNT, items[1]["title"], "今天"))
        record = self.session.records[-1]
        self.assertEqual(record[2], "需核对")
        self.assertIn("1 篇", record[3])
        self.assertTrue(record[-1])

    def test_an_interruption_on_a_card_stops_all_remaining_open_and_fallback_actions(
        self,
    ):
        items = [post(), post(TITLE + "二", token="b")]
        self.reader.show_profile = Mock(return_value=(READER, items))
        self.surface.select_post = Mock(side_effect=Pause("interrupted"))
        self.reader.feed = Mock()
        self.paused("interrupted", self.reader.collect, MAIN)
        self.assertEqual(self.surface.select_post.call_count, 1)
        self.assertEqual(self.reader.show_profile.call_count, 1)
        self.reader.feed.assert_not_called()
        self.surface.article.assert_not_called()
        self.assertFalse(self.session.entries)

    def test_only_same_title_and_same_day_fallback_resolves_a_refused_post(self):
        for title, when, unresolved in (
            (TITLE + "二", "今天", True),
            (TITLE, "昨天", True),
            (TITLE, "今天", False),
        ):
            with self.subTest(title=title, when=when):
                session = FakeSession()
                scan = walk.Articles(session, self.turn)
                self.report.feeds = [FEED]
                scan.show_profile = Mock(return_value=(READER, [post()]))
                self.surface.select_post = Mock(side_effect=Pause("no_post"))
                meta = article(title=title)
                self.surface.article = Mock(side_effect=[meta, dict(meta, body=JD)])
                image = Image.new("RGB", (800, 560))
                card = lens.Card(ACCOUNT, title, when, 194, 206, 0.98)
                with (
                    patch.object(walk, "frame", return_value=(image, STREAM)),
                    patch.object(lens, "feed_cards", return_value=[card]),
                ):
                    scan.collect(MAIN)
                self.assertEqual(len(session.entries), 1)
                self.assertEqual(session.records[-1][-1], unresolved)

    def test_unreadable_poster_is_not_added_to_successful_article_cache(self):
        self.session.outcome.update(ids=[], added=0, links=1, partial=True)
        self.surface.article = Mock(side_effect=Pause("no_body"))
        self.reader.read(READER, article(), ACCOUNT, "昨天")
        next_run = walk.Articles(self.session, self.turn)
        self.assertFalse(next_run.known(ACCOUNT, TITLE, "昨天"))

    def test_failed_feed_item_after_success_keeps_a_problem_and_discards_its_receipt(
        self,
    ):
        self.report.feeds = [FEED]
        self.surface.tab_marker.return_value = "e" * 64
        first = lens.Card(ACCOUNT, TITLE, "今天", 194, 206, 0.98)
        second = replace(first, title=TITLE + "二", y=280)
        self.turn.feed_item.side_effect = [None, Pause("no_post")]
        self.surface.article = Mock(side_effect=[article(), dict(article(), body=JD)])
        self.surface.return_tab = Mock()
        image = Image.new("RGB", (800, 560))
        with (
            patch.object(walk, "frame", return_value=(image, STREAM)),
            patch.object(lens, "feed_cards", return_value=[first, second]),
        ):
            self.reader.feed(MAIN, [ACCOUNT])
        self.reader.finish()
        self.assertTrue(self.session.records[-1][-1])
        self.assertEqual(len(self.session.entries), 1)
        self.assertIsNone(self.reader.open_tab)
        self.assertIsNone(self.reader.open_window)
        self.assertEqual(self.surface.return_tab.call_count, 1)

    def test_refused_profile_returns_to_same_verified_main_and_checks_again(self):
        self.reader.find_profile = Mock(
            side_effect=[Pause("inactive"), (READER, [post()])]
        )
        self.report.readers = [replace(READER, foreground=False)]
        with patch.object(walk, "frame", return_value=(None, HEAD)):
            self.assertEqual(
                self.reader.show_profile(MAIN, ACCOUNT), (READER, [post()])
            )
        self.turn.guard.assert_any_call(MAIN)
        self.turn.find.assert_called_once_with(MAIN, HEAD, "account", ACCOUNT)
        self.assertEqual(self.reader.find_profile.call_count, 2)
        self.surface.select_post.assert_not_called()

    def test_refused_profile_never_searches_after_interrupt_or_loss_of_main(self):
        for reason, active, searches in (
            ("interrupted", True, []),
            ("inactive", False, []),
            ("inactive", True, [PANE]),
            ("changed", True, []),
        ):
            self.report.main = replace(MAIN, foreground=active)
            self.report.searches = searches
            self.reader.find_profile = Mock(side_effect=Pause(reason))
            self.paused(reason, self.reader.show_profile, MAIN, ACCOUNT)
        self.turn.find.assert_not_called()
        self.turn.focus.assert_not_called()

    def test_page_checks_the_byline_and_does_not_read_unlisted_or_inactive_articles(
        self,
    ):
        self.session.mode = "page"
        other = replace(READER, hwnd=202, foreground=False)
        hidden = replace(READER, hwnd=203, minimized=True, foreground=False)
        self.report.readers = [other, hidden, READER]
        self.surface.article = Mock(
            side_effect=[
                article(ACCOUNT + "第二版"),
                article(),
                dict(article(), body=JD),
            ]
        )
        scan = walk.Articles(self.session)
        scan.existing(self.report)
        scan.finish()
        self.assertEqual(
            self.surface.article.call_args_list,
            [call(other, byline=True), call(READER, byline=True), call(READER)],
        )
        self.assertEqual(len(self.session.entries), 1)
        self.assertEqual(self.session.entries[0][2]["body"], JD)
        self.assertEqual(self.session.entries[0][2]["url"], URL)

    def test_scheduled_run_does_not_import_old_matching_open_tabs(self):
        self.surface.article = Mock(return_value=article())
        self.reader.existing(self.report)
        self.assertFalse(self.session.entries)
        self.assertTrue(
            all(c.kwargs.get("byline") for c in self.surface.article.call_args_list)
        )

    def test_admitted_research_assistant_and_summer_titles_can_pass_the_byline_check(
        self,
    ):
        for title in ("模拟证券研究助理", "模拟银行暑假岗"):
            with self.subTest(title=title):
                self.assertTrue(walk.eligible(title))
                self.surface.article = Mock(return_value=article(title=title))
                self.assertEqual(
                    list(walk.current_readers(self.report)),
                    [(READER, article(title=title))],
                )
                self.surface.article.assert_called_once_with(READER, byline=True)

    def test_changed_window_and_user_interrupt_are_not_silenced_as_empty_readers(self):
        for reason in ("changed", "interrupted", "access_denied", "locked"):
            with self.subTest(reason=reason):
                self.surface.article = Mock(side_effect=Pause(reason))
                self.paused(reason, list, walk.current_readers(self.report))
        self.surface.article = Mock(side_effect=Pause("not_article"))
        self.assertFalse(list(walk.current_readers(self.report)))

    def test_no_read_for_unknown_author_and_no_commit_if_page_changes_mid_read(self):
        self.paused(
            "reading_mismatch", self.reader.read, READER, article("其他日报"), ACCOUNT
        )
        self.surface.article.assert_not_called()
        for field in ("author", "title", "url"):
            with self.subTest(field=field):
                full = dict(article(), body=JD)
                full[field] += "2"
                self.surface.article = Mock(return_value=full)
                self.paused(
                    "reading_mismatch", self.reader.read, READER, article(), ACCOUNT
                )
        self.assertFalse(self.session.entries)
        self.assertFalse(self.session.d.rows)

    def test_interruption_after_opening_article_prevents_ingest_and_mark_seen(self):
        self.surface.article = Mock(return_value=dict(article(), body=JD))
        self.turn.guard.side_effect = [None, Pause("interrupted")]
        self.paused("interrupted", self.reader.read, READER, article(), ACCOUNT, "昨天")
        self.assertFalse(self.session.entries)
        self.assertFalse(self.session.d.rows)

    def test_poster_only_article_generates_a_reference_and_an_explicit_review_issue(
        self,
    ):
        self.session.outcome.update(ids=[], added=0, links=1, partial=True)
        self.surface.article = Mock(side_effect=Pause("no_body"))
        self.reader.read(READER, article(), ACCOUNT, "昨天")
        self.reader.finish()
        stored = self.session.entries[0][2]
        self.assertEqual(
            (stored["body"], stored["url"], stored["observed"]),
            (TITLE, URL, "2026-12-31"),
        )
        self.assertTrue(self.session.records[0][-1])
        self.assertIn("海报", self.session.records[0][3])

    def test_cache_uses_fingerprints_with_independent_article_days_and_strict_expiry(
        self,
    ):
        self.reader.mark(ACCOUNT, TITLE, "今天")
        cache = json.dumps(self.session.d.rows, ensure_ascii=False)
        for value in (ACCOUNT, TITLE, URL, JD):
            self.assertNotIn(value, cache)
        self.assertTrue(self.reader.known(ACCOUNT, TITLE, "今天"))
        self.assertFalse(self.reader.known(ACCOUNT, TITLE, "昨天"))
        self.assertFalse(self.reader.known(ACCOUNT + "二", TITLE, "今天"))
        self.session.now = NOW + timedelta(days=3) - timedelta(seconds=1)
        self.assertTrue(self.reader.known(ACCOUNT, TITLE, "2027年1月1日"))
        self.session.now += timedelta(seconds=1)
        self.assertFalse(self.reader.known(ACCOUNT, TITLE, "2027年1月1日"))
        self.reader.mark(ACCOUNT, TITLE, "")
        self.session.now += timedelta(hours=3) - timedelta(seconds=1)
        self.assertTrue(self.reader.known(ACCOUNT, TITLE, ""))
        self.session.now += timedelta(seconds=1)
        self.assertFalse(self.reader.known(ACCOUNT, TITLE, ""))

    def test_same_title_new_publication_after_midnight_is_not_hidden_by_first_read(
        self,
    ):
        self.session.now = NOW - timedelta(minutes=15)
        self.surface.article = Mock(return_value=dict(article(), body=JD))
        self.reader.read(READER, article(), ACCOUNT, "今天")
        self.session.now = NOW
        self.assertTrue(self.reader.known(ACCOUNT, TITLE, "昨天"))
        self.assertFalse(self.reader.known(ACCOUNT, TITLE, "今天"))
        self.assertFalse(walk.Articles(self.session).known(ACCOUNT, TITLE, "今天"))
        next_article = article(url=URL + "2")
        self.surface.article = Mock(return_value=dict(next_article, body=JD))
        self.reader.read(READER, next_article, ACCOUNT, "今天")
        self.reader.read(READER, next_article, ACCOUNT, "今天")
        self.assertEqual(
            [row[2]["observed"] for row in self.session.entries],
            ["2026-12-31", "2027-01-01"],
        )

    def test_cache_is_bounded_and_never_hides_an_entry_after_a_clock_rollback(self):
        for n in range(94):
            self.reader.mark(ACCOUNT, TITLE + str(n), "今天")
            self.session.now += timedelta(seconds=1)
        cache = watch._get(self.session.d, watch._key("recent", ACCOUNT))
        self.assertEqual(len(cache), 90)
        self.assertFalse(self.reader.known(ACCOUNT, TITLE + "0", "今天"))
        self.assertTrue(self.reader.known(ACCOUNT, TITLE + "93", "今天"))
        self.session.now = NOW
        self.assertFalse(self.reader.known(ACCOUNT, TITLE + "93", "今天"))

    def test_no_entries_no_links_does_not_suppress_a_retry_on_the_next_run(self):
        self.surface.article = Mock(return_value=dict(article(), body=JD))
        self.session.outcome.update(added=0, ids=[], links=0)
        self.reader.read(READER, article(), ACCOUNT, "今天")
        self.assertFalse(walk.Articles(self.session).known(ACCOUNT, TITLE, "今天"))

    def test_recent_old_unrelated_and_promotional_posts_are_skipped_without_opening(
        self,
    ):
        self.reader.mark(ACCOUNT, TITLE, "昨天")
        items = [
            post(when="昨天"),
            post("虚构银行寒假招聘", "5天前"),
            post("实习生招聘"),
            post("模拟证券实习简历模板"),
            post("基金净值周报"),
        ]
        self.surface.profile = Mock(return_value=(ACCOUNT, items))
        self.reader.collect(MAIN)
        self.turn.open_reader.assert_not_called()
        self.turn.enter_feed.assert_not_called()
        self.surface.article.assert_not_called()
        self.assertEqual(self.session.records[0][2], "已检查")
        self.assertIn("未重复打开", self.session.records[0][3])

    def test_approved_profile_routes_only_the_single_current_recruitment_post(self):
        self.surface.profile = Mock(
            return_value=(ACCOUNT, [post("模拟证券新闻"), post(token="d")])
        )
        self.surface.select_post = Mock(return_value="")
        self.surface.article = Mock(side_effect=[article(), dict(article(), body=JD)])
        self.reader.collect(MAIN)
        self.surface.select_post.assert_called_once_with(
            READER, "d" * 64, self.turn.start
        )
        self.assertEqual(len(self.session.entries), 1)
        self.assertEqual(self.session.entries[0][:2], ("account", ACCOUNT))
        self.assertEqual(self.session.entries[0][2]["observed"], "2027-01-01")
        self.assertFalse(self.session.records[0][-1])

    def test_profile_list_changed_before_second_post_prevents_a_stale_selection(self):
        first, second = post(), post("模拟银行投研实习生", token="b")
        self.reader.show_profile = Mock(
            side_effect=[
                (READER, [first, second]),
                (READER, [first, dict(second, token="c" * 64)]),
            ]
        )
        self.reader.opened = Mock()
        self.surface.select_post = Mock(return_value="")
        self.paused("reading_mismatch", self.reader.account, MAIN, ACCOUNT)
        self.surface.select_post.assert_called_once_with(
            READER, first["token"], self.turn.start
        )

    def test_opened_wrong_name_or_title_never_reads_content_and_times_out_with_fixed_clock(
        self,
    ):
        self.surface.article = Mock(return_value=article(title=TITLE + "二"))
        self.paused("article_wait", self.reader.opened, ACCOUNT, TITLE, "今天")
        self.assertGreaterEqual(self.timer.elapsed, 48)
        self.assertLess(self.timer.elapsed, 49)
        self.assertTrue(self.surface.article.called)
        self.assertTrue(
            all(c.kwargs.get("byline") for c in self.surface.article.call_args_list)
        )
        self.assertFalse(self.session.entries)

    def test_previously_open_background_article_with_same_title_is_not_the_new_post(
        self,
    ):
        background = replace(READER, hwnd=202, foreground=False)
        self.report.readers = [background, READER]
        today = article(url=URL + "Today")

        def response(window, *, byline=False):
            data = article(url=URL + "LastWeek") if window == background else today
            return data if byline else dict(data, body=JD)

        self.surface.article = Mock(side_effect=response)
        self.reader.opened(ACCOUNT, TITLE, "今天")
        self.assertEqual(self.session.entries[0][2]["url"], today["url"])
        self.assertEqual(
            self.surface.article.call_args_list,
            [call(READER, byline=True), call(READER)],
        )

    def test_contradictory_active_readers_are_ambiguous_before_any_content_is_read(
        self,
    ):
        self.report.readers = [READER, replace(READER, hwnd=202)]
        self.paused("ambiguous_document", self.reader.opened, ACCOUNT, TITLE, "今天")
        self.surface.article.assert_not_called()
        self.assertFalse(self.session.entries)

    def test_original_tab_snapshot_requires_one_existing_visible_reader_and_a_navigation_session(
        self,
    ):
        self.surface.tab_marker.return_value = "c" * 64
        self.assertIsNone(walk.Articles(self.session).save_strip())
        for readers in (
            [],
            [replace(READER, minimized=True)],
            [READER, replace(READER, hwnd=211)],
        ):
            self.report.readers = readers
            self.assertIsNone(self.reader.save_strip())
        self.surface.tab_marker.assert_not_called()
        self.report.readers = [READER]
        self.assertEqual(self.reader.save_strip(), (READER.identity, "c" * 64))
        self.surface.tab_marker.assert_called_once_with(READER)

    def test_tab_return_never_runs_for_unverified_receipts_another_reader_or_user_interrupt(
        self,
    ):
        mark = "d" * 64
        for receipt in (
            None,
            (READER.identity, "bad"),
            (READER.identity, Mock()),
            (replace(READER, hwnd=299).identity, mark),
            (READER.identity, mark + "1"),
        ):
            self.assertFalse(self.reader.restore(READER, receipt, ACCOUNT, URL))
        receipt = (READER.identity, mark)
        self.turn.guard.side_effect = Pause("interrupted")
        self.paused("interrupted", self.reader.restore, READER, receipt, ACCOUNT, URL)
        self.session.stopped = True
        self.paused("stopped", self.reader.restore, READER, receipt, ACCOUNT, URL)
        self.surface.return_tab.assert_not_called()

    def test_new_post_tab_is_returned_once_and_only_after_verified_article_ingest(self):
        mark = "c" * 64
        self.surface.profile = Mock(return_value=(ACCOUNT, [post()]))
        self.surface.select_post = Mock(return_value=mark)
        self.surface.article = Mock(side_effect=[article(), dict(article(), body=JD)])

        def check(*args):
            self.assertEqual(len(self.session.entries), 1)
            self.assertEqual(self.session.entries[0][2]["url"], URL)

        self.surface.return_tab = Mock(side_effect=check)
        self.reader.collect(MAIN)
        self.surface.return_tab.assert_called_once_with(
            READER, mark, self.turn.start, ACCOUNT, URL
        )
        self.assertIsNone(self.reader.open_tab)
        self.assertIsNone(self.reader.new_profile)
        self.assertNotIn(mark, json.dumps(self.session.d.rows))

    def test_no_tab_return_on_article_mismatch_or_changed_owner(self):
        self.reader.open_tab = (READER.identity, "a" * 64)
        self.surface.article = Mock(
            side_effect=[article(), dict(article(url=URL + "2"), body=JD)]
        )
        self.paused("reading_mismatch", self.reader.opened, ACCOUNT, TITLE, "今天")
        self.surface.return_tab.assert_not_called()
        self.assertFalse(self.session.entries)
        self.surface.return_tab = Mock(side_effect=Pause("changed"))
        self.paused(
            "changed",
            self.reader.restore,
            READER,
            (READER.identity, "b" * 64),
            ACCOUNT,
            URL,
        )
        self.assertEqual(self.surface.return_tab.call_count, 1)

    def test_only_a_newly_observed_matching_profile_can_be_returned_without_a_post(
        self,
    ):
        receipts = (READER.identity, "d" * 64)
        self.reader.show_profile = Mock(return_value=(READER, [post("民生周记")]))
        self.reader.new_profile = (READER, receipts, "另一公众号")
        self.reader.account(MAIN, ACCOUNT)
        self.surface.return_tab.assert_not_called()
        self.surface.return_tab = Mock()
        self.reader.new_profile = (READER, receipts, ACCOUNT)
        self.reader.account(MAIN, ACCOUNT)
        self.surface.return_tab.assert_called_once_with(
            READER, receipts[1], self.turn.start, ACCOUNT, ""
        )
        self.reader.account(MAIN, ACCOUNT)
        self.assertEqual(self.surface.return_tab.call_count, 1)

    def test_ambiguous_feed_and_moved_card_cannot_be_clicked(self):
        self.report.feeds = [FEED, replace(FEED, hwnd=107)]
        self.paused("ambiguous", self.reader.feed, MAIN, [ACCOUNT])
        self.report.feeds = [FEED]
        card = lens.Card(ACCOUNT, TITLE, "昨天", 194, 206, 0.98)
        image = Image.new("RGB", (800, 560))
        with (
            patch.object(walk, "frame", return_value=(image, STREAM)),
            patch.object(
                lens, "feed_cards", side_effect=[[card], [replace(card, y=226)], []]
            ),
        ):
            self.reader.feed(MAIN, [ACCOUNT])
        self.turn.feed_item.assert_not_called()
        self.surface.article.assert_not_called()

    def test_feed_yesterdays_seen_item_does_not_hide_todays_identical_title(self):
        self.report.feeds = [FEED]
        self.reader.mark(ACCOUNT, TITLE, "昨天")
        earlier = lens.Card(ACCOUNT, TITLE, "昨天", 194, 206, 0.98)
        fresh = replace(earlier, when="今天", y=279)
        self.reader.opened = Mock()
        image = Image.new("RGB", (800, 560))
        with (
            patch.object(walk, "frame", return_value=(image, STREAM)),
            patch.object(lens, "feed_cards", return_value=[earlier, fresh]),
        ):
            self.reader.feed(MAIN, [ACCOUNT])
        self.turn.feed_item.assert_called_once_with(FEED, STREAM, fresh)
        self.reader.opened.assert_called_once_with(ACCOUNT, TITLE, "今天")

    def test_feed_cannot_click_after_a_different_day_replaces_a_same_title_card(self):
        self.report.feeds = [FEED]
        initial = lens.Card(ACCOUNT, TITLE, "昨天", 194, 206, 0.98)
        self.reader.opened = Mock()
        image = Image.new("RGB", (800, 560))
        with (
            patch.object(walk, "frame", return_value=(image, STREAM)),
            patch.object(
                lens,
                "feed_cards",
                side_effect=[[initial], [replace(initial, when="今天")], []],
            ),
        ):
            self.reader.feed(MAIN, [ACCOUNT])
        self.turn.feed_item.assert_not_called()
        self.reader.opened.assert_not_called()


class RunModes(Offline):
    def setUp(self):
        super().setUp()
        self.interactive = self.use(patch.object(nav, "interactive", return_value=True))
        self.tick = self.use(patch.object(nav, "token", return_value=self.turn.start))
        self.context = self.use(patch.object(nav, "Navigation"))
        self.context.return_value.__enter__.return_value = self.turn
        self.context.return_value.__exit__.return_value = False

    def test_auto_respects_lock_unknown_idle_threshold_pending_search_and_user_input(
        self,
    ):
        self.interactive.return_value = False
        self.paused("locked", walk.collect, self.session)
        self.surface.inspect.assert_not_called()
        self.interactive.return_value = True
        for idle in (-1, watch.IDLE_SECONDS * 1000 - 1):
            self.report.idle = idle
            self.paused("occupied", walk.collect, self.session)
        self.report.idle = watch.IDLE_SECONDS * 1000
        self.report.searches = [PANE]
        self.paused("interrupted", walk.collect, self.session)
        self.context.assert_not_called()
        self.report.searches = []
        self.tick.return_value = self.turn.start + 1
        self.paused("interrupted", walk.collect, self.session)
        self.turn.focus.assert_not_called()
        self.surface.capture.assert_not_called()

    def test_probe_page_and_discovery_never_reveal_a_hidden_main(self):
        self.report.main = None
        self.report.reason = "not_found"
        for mode in ("page", "probe", "discover"):
            self.session.mode = mode
            self.paused("not_found", walk.collect, self.session)
        self.context.assert_not_called()

    def test_only_missing_main_allows_tray_check_after_idle_gate(self):
        self.report.main = None
        for reason in ("not_running", "ambiguous", "untrusted", "access_denied"):
            self.report.reason = reason
            self.paused(reason, walk.collect, self.session)
        self.report.reason = "not_found"
        self.report.idle = 500
        self.paused("occupied", walk.collect, self.session)
        self.context.assert_not_called()
        self.report.idle = 70000
        self.turn.restore_tray.side_effect = Pause("ambiguous")
        self.paused("ambiguous", walk.collect, self.session)
        self.turn.restore_tray.assert_called_once_with(
            idle_seconds=watch.IDLE_SECONDS, stage=self.session.stage
        )
        self.turn.focus.assert_not_called()

    def test_probe_never_collects_jobs_or_navigates(self):
        self.session.mode = "probe"
        self.report.readers = [READER]
        self.surface.article = Mock(return_value=article())
        with patch.object(walk, "frame", return_value=(None, HEAD)):
            walk.collect(self.session)
        self.assertEqual(self.session.items, [("group", GROUP), ("account", ACCOUNT)])
        self.assertFalse(self.session.entries)
        self.surface.article.assert_called_once_with(READER, byline=True)
        self.context.assert_not_called()

    def test_page_ignores_a_private_chat_even_with_the_same_display_name(self):
        self.session.mode = "page"
        with patch.object(
            walk, "frame", return_value=(None, replace(HEAD, label=GROUP, group=""))
        ):
            walk.collect(self.session)
        self.assertFalse(self.session.entries)
        self.assertIn("当前页", self.session.extra)
        self.context.assert_not_called()

    def test_one_local_failure_does_not_starve_next_group_but_interrupt_stops_the_run(
        self,
    ):
        other = GROUP + "二"
        self.session.cfg = dict(groups=[GROUP, other], accounts=[])
        watch._set(
            self.session.d, watch._key("group", GROUP), {"at": "2027-01-01T00:03:00"}
        )
        with patch.object(
            walk, "open_group", side_effect=[Pause("not_listed"), Pause("interrupted")]
        ) as locate:
            self.paused("interrupted", walk.collect, self.session)
        self.assertEqual([c.args[-1] for c in locate.call_args_list], [other, GROUP])
        self.assertEqual(len(self.session.records), 1)
        self.assertEqual(self.session.records[0][1:3], (other, "未找到"))
        self.assertTrue(self.session.records[0][-1])


class SourceComparison(unittest.TestCase):
    """Run the actual comparison SQL and trace join against an in-memory fixture."""

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.d = SimpleNamespace(q=self.db.execute)
        self.db.executescript("""
            create table jobs(id integer primary key, state text, raw text, role text,
                              created text, src text);
            create table wx_entry_sources(job_id integer, kind text, name text, title text,
                                          url text, observed text, method text, at text, source_key text);
            create table article_jobs(job_id integer, source_key text);
        """)

    def add(
        self, n, *, raw=JD, address=None, role="行业研究", state="待勘误", channel=GROUP
    ):
        if address is not None:
            raw = raw.replace("research@example.invalid", address)
        self.db.execute(
            "insert into jobs values(?,?,?,?,?,?)",
            (n, state, raw, role, "2026-12-31T15:00:00", "local-entry"),
        )
        if channel:
            self.db.execute(
                "insert into wx_entry_sources values(?,?,?,?,?,?,?,?,?)",
                (
                    n,
                    "group",
                    channel,
                    TITLE,
                    "",
                    "2026-12-31",
                    "ocr",
                    "2027-01-01T00:00:00",
                    "test-key-" + str(n),
                ),
            )
        return self.db.execute("select * from jobs where id=?", (n,)).fetchone()

    def compare(self, seed):
        return comparison.compare(self.d, seed, NOW.date())

    def test_conflicting_recipients_show_both_sources_without_updating_any_record(self):
        seed = self.add(1)
        self.add(2, address="team@example.invalid", channel=ACCOUNT)
        before = self.db.total_changes
        rows = self.compare(seed)
        self.assertEqual([r["id"] for r in rows], [1, 2])
        self.assertEqual([r["channel"] for r in rows], [GROUP, ACCOUNT])
        self.assertEqual(
            [r["contacts"] for r in rows],
            [["research@example.invalid"], ["team@example.invalid"]],
        )
        self.assertEqual([r["day"] for r in rows], ["2026-12-31"] * 2)
        self.assertIn("不同收件人", comparison.tip(rows))
        self.assertEqual(self.db.total_changes, before)

    def test_same_addresses_in_different_order_and_case_do_not_trigger_warning(self):
        other = "team@example.invalid"
        seed = self.add(1, raw=JD + "\n" + other.upper())
        self.add(2, address=other + "\nRESEARCH@example.invalid")
        self.assertEqual(self.compare(seed), [])
        self.assertEqual(
            comparison.mails(JD + "\nRESEARCH@example.invalid"),
            ["research@example.invalid"],
        )
        self.assertEqual(comparison.tip([]), "")

    def test_unrelated_status_role_and_untraced_records_never_appear_as_candidates(
        self,
    ):
        seed = self.add(1)
        for index, fields in enumerate(
            [
                dict(state="排除"),
                dict(state="历史群消息"),
                dict(state="重复"),
                dict(role="固收"),
                dict(channel=""),
            ],
            2,
        ):
            self.add(index, address="other@example.invalid", **fields)
        untraced = self.add(9, channel="", address="plain@example.invalid")
        self.assertFalse(self.compare(seed))
        self.assertFalse(self.compare(untraced))
        self.assertFalse(self.compare(self.add(10, role="")))

    def test_short_or_dissimilar_text_is_insufficient_even_with_same_role(self):
        seed = self.add(1)
        short = self.add(2, raw=TITLE + "\nother@example.invalid")
        self.add(3, raw=TITLE + "完全不同的任务及团队" * 12 + "\nteam@example.invalid")
        self.assertFalse(self.compare(seed))
        self.assertFalse(self.compare(short))

    def test_winter_and_summer_intakes_are_not_the_same_vacancy(self):
        seed = self.add(1, raw="2027年寒假实习\n" + JD)
        self.add(2, raw="2027年暑期实习\n" + JD, address="summer@example.invalid")
        self.assertFalse(self.compare(seed))

    def test_comparison_caps_list_and_flags_pending_or_already_sent_records(self):
        seed = self.add(1)
        for n in range(2, 9):
            self.add(
                n,
                address="desk%d@example.invalid" % n,
                state="待发" if n == 7 else "待勘误",
            )
        rows = self.compare(seed)
        self.assertEqual(rows[0]["id"], 1)
        self.assertCountEqual([r["id"] for r in rows[1:]], [8, 7, 6, 5])
        for state in ("待发", "已投", "已手投", "发送中", "需核实"):
            for row in rows[1:]:
                row["state"] = state if row["id"] == 7 else "待勘误"
            self.assertIn("避免重复申请", comparison.tip(rows))

    def test_older_sent_record_is_not_hidden_by_more_recent_unconfirmed_jobs(self):
        seed = self.add(1)
        self.add(2, address="sent@example.invalid", state="已投")
        for n in range(3, 9):
            self.add(n, address="other%d@example.invalid" % n)
        rows = self.compare(seed)
        self.assertIn(2, [r["id"] for r in rows[1:]])
        self.assertIn("避免重复申请", comparison.tip(rows))


if __name__ == "__main__":
    unittest.main()
