"""微信收件台的状态、补图、重试分流。仅使用临时目录与模拟数据。"""

import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import article_flow
import desk
import intake
import source_watch
import studio_api
import studio_host
import studio_wechat
from sources import CN

ARTICLE = "https://mp.weixin.qq.com/s/MockReadablePoster"
OTHER = "https://campus.example.org/jobs/1"
FEED = "https://feeds.example.org/news.xml?token=MOCK_PRIVATE_FEED"
FIRST = "星辰证券医药行研实习生\n跟踪行业价格并更新数据库，一月中下旬到岗。\n投递邮箱：a@company.local"
SECOND = "明月基金暑期投研实习生\n复核债券现金流，七月到岗。\n投递邮箱：b@company.local"
PARTIAL = "部分海报未读取，请补充缺少的截图。"


class Feedback(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name in (
            "socket.create_connection",
            "socket.getaddrinfo",
            "windows_io.visible_groups",
            "windows_io.notices",
            "desk.Desk.send",
        ):
            stack.enter_context(patch(name, side_effect=AssertionError(name)))
        self.now = datetime(2027, 1, 4, 9, 15, tzinfo=CN)
        stack.enter_context(patch("desk.now", side_effect=lambda: self.now))
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = root / "设置.json"
        shutil.copyfile(Path(__file__).with_name("sample.json"), self.path)
        self.c = desk.config(root)
        self.c.update(
            姓名="模拟同学",
            学校="示例高校",
            电话="000",
            来源=[],
            接收通知="",
            自动投递=False,
            群聊导出目录="",
            微信通知名单=[],
            读取系统通知=False,
            独立群窗口=False,
            独立群窗口名单=[],
        )
        self.save()
        (root / "简历.pdf").write_bytes(b"%PDF-1.7\nMock\n%%EOF")
        self.d = stack.enter_context(closing(desk.Desk(root)))
        self.api = studio_api.Service(self.d, lambda: self.now)
        self.app = SimpleNamespace(
            d=self.d, web=Mock(), web_busy=False, chats_busy=False
        )
        self.host = studio_host.Window.__new__(studio_host.Window)
        self.host.app, self.host.service = self.app, self.api

    def save(self):
        self.path.write_text(json.dumps(self.c, ensure_ascii=False), encoding="utf8")

    def insert(self, url=ARTICLE, state="待采集"):
        return self.d.q(
            "insert into articles(url,source,added,state) values(?,?,?,?)",
            (url, "微信粘贴", desk.stamp(), state),
        ).lastrowid

    def article(self):
        return self.d.q("select * from articles where url=?", (ARTICLE,)).fetchone()

    def panel(self):
        return studio_wechat.panel(self.d, self.c)

    def test_partial_read_and_manual_poster_are_linked_together(self):
        self.insert()
        record = self.article()
        self.assertTrue(
            article_flow.store(self.d, self.c, record, FIRST, partial=PARTIAL)
        )
        self.assertFalse(article_flow.store(self.d, self.c, record, SECOND))
        self.assertEqual(self.api.refresh()["wechat"]["needs"], 1)
        row = self.panel()["articles"][0]
        self.assertEqual(
            (row["state"], row["error"], row["ids"]), ("待补录", PARTIAL, [1])
        )
        self.assertTrue(row["fillable"])
        draft = self.api.dispatch("intake-preview", {"article": row, "text": SECOND})
        self.api.dispatch("intake-save", {"nonce": draft["nonce"]})
        result = self.panel()["articles"][0]
        self.assertEqual(set(result["ids"]), {1, 2})
        self.assertEqual(result["state"], "完成")
        self.assertTrue(result["manual"])
        self.assertFalse(result["error"] or result["fillable"])
        self.assertFalse(
            self.d.q("select * from issues where target=?", (ARTICLE,)).fetchone()
        )

    def test_failed_link_restores_article_job_and_issue_atomically(self):
        self.insert()
        self.d.issue(ARTICLE, "上一次未读取")
        self.d.q("""create trigger fail_link before insert on article_jobs
                    begin select raise(abort,'mock insert failure'); end""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "mock insert failure"):
            article_flow.store(self.d, self.c, self.article(), FIRST, partial=PARTIAL)
        self.assertFalse(self.d.db.in_transaction)
        self.assertEqual(self.article()["state"], "待采集")
        self.assertFalse(self.d.q("select 1 from jobs").fetchone())
        self.assertEqual(self.panel()["articles"][0]["error"], "上一次未读取")

    def test_wechat_queue_is_not_truncated_by_more_recent_links(self):
        oldest = self.insert()
        for i in range(201):
            self.insert(ARTICLE + "Pending" + str(i), "待补录")
            self.insert(ARTICLE + "Finished" + str(i), "完成")
        dismissed = self.insert(ARTICLE + "Dismissed", "待补录")
        self.d.issue(ARTICLE + "Dismissed", "忽略")
        self.d.q("update issues set handled=1")
        for i in range(201):
            self.insert(OTHER + str(i))
        counts = self.api.refresh()["wechat"]
        rows = self.panel()["articles"]
        unresolved = [row["id"] for row in rows if row["state"] != "完成"]
        self.assertIn(oldest, unresolved)
        self.assertNotIn(dismissed, unresolved)
        self.assertEqual(counts["pending"] + counts["needs"], len(unresolved))
        self.assertEqual((len(unresolved), len(rows)), (202, 402))
        self.assertEqual(len(article_flow.entries(self.d, self.c)), 200)

    def test_network_failure_shows_next_retry_but_pull_does_not_bypass_it(self):
        self.insert()
        with patch("sources.read_article", side_effect=OSError("模拟离线")) as read:
            self.d.run("web_wx")
            self.d.run("chats_wx")
        self.assertEqual(read.call_count, 1)
        summary = self.api.refresh()["wechat"]
        row = self.panel()["articles"][0]
        self.assertEqual((summary["waiting"], summary["pending"]), (1, 1))
        self.assertIn("网络", row["error"])
        self.assertEqual(row["retryAt"], "2027-01-04 10:15:00")
        self.assertEqual(summary["nextRetry"], row["retryAt"])
        self.now += timedelta(minutes=61)
        self.assertEqual(self.api.refresh()["wechat"]["waiting"], 0)
        with patch("sources.read_article", return_value=FIRST) as recovered:
            self.d.run("chats_wx")
        recovered.assert_called_once()
        saved = self.panel()["articles"][0]
        self.assertEqual(
            (saved["state"], saved["error"], saved["retryAt"]), ("完成", "", "")
        )

    def test_only_success_updates_latest_and_private_feed_is_hidden(self):
        src = {
            "mode": "订阅",
            "url": FEED,
            "alias": "示例来源",
            "wechat": True,
            "enabled": True,
        }
        self.c["来源"] = [src]
        self.save()
        source_watch.Round(self.d, src, desk.stamp).finish(True, "网络不可用 " + FEED)
        self.assertFalse(self.api.refresh()["wechat"]["latest"])
        self.now += timedelta(minutes=5)
        success = desk.stamp()
        source_watch.Round(self.d, src, desk.stamp).finish(False)
        self.now += timedelta(minutes=5)
        source_watch.Round(self.d, src, desk.stamp).finish(True, "网络不可用 " + FEED)
        summary = self.api.refresh()["wechat"]
        self.assertEqual(summary["latest"], success)
        panel = self.panel()
        self.assertIn("网络不可用", panel["readings"][summary["feeds"][0]]["error"])
        self.assertNotIn("MOCK_PRIVATE_FEED", json.dumps(panel))
        self.now += timedelta(minutes=5)
        source_watch.Round(self.d, src, desk.stamp).finish(False)
        self.assertNotIn(summary["feeds"][0], self.panel()["readings"])

    def test_retry_uses_correct_lane_and_does_not_erase_issue_if_busy(self):
        uid = self.insert(state="待补录")
        self.d.issue(ARTICLE, PARTIAL)
        other = self.insert(OTHER, "待补录")
        self.app.web_busy = True
        with self.assertRaisesRegex(ValueError, "本轮结束"):
            self.host.call("article-retry", {"id": uid})
        self.assertEqual(self.panel()["articles"][0]["error"], PARTIAL)
        self.app.web_busy = False
        for item, lane in [(uid, "web_wx"), (other, "web")]:
            self.host.call("article-retry", {"id": item})
            self.app.web.assert_called_once_with(lane)
            self.app.web.reset_mock()
        self.host.call("wx-pull", {})
        self.app.web.assert_called_once_with("chats_wx")

    def test_unavailable_window_overrides_old_group_specific_error(self):
        name = "虚构群"
        self.c.update(独立群窗口=True, 独立群窗口名单=[name])
        self.d.issue("独立群窗口 · " + name, "上次未打开")
        self.d.issue("独立群窗口", "本次组件不可用")
        self.d.value("wx/read/" + intake.group(name).channel, "[]")
        self.assertEqual(
            self.panel()["readings"][intake.group(name).channel]["error"],
            "本次组件不可用",
        )


if __name__ == "__main__":
    unittest.main()
