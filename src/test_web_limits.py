"""只用本机空台账和虚构响应，不接触外部网站和邮箱。"""

import json, tempfile, unittest
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from email.utils import formatdate
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch

import catalog, desk, sources, picks, web_limits, test_catalog


def stop(url, wait="7200", code=429):
    return HTTPError(url, code, "", {"Retry-After": wait}, None)


class Limited(unittest.TestCase):
    def setUp(self):
        guard = patch("socket.socket", side_effect=AssertionError("no network"))
        guard.start()
        self.addCleanup(guard.stop)
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        cfg = json.loads(Path(__file__).with_name("sample.json").read_text("utf8"))
        entry = next(x for x in catalog.defaults() if x["url"] == picks.ZJU)
        self.a, self.b, self.c = entry["tracked"][:3]
        cfg.update(来源=[entry], 自动投递=False)
        (self.root / "设置.json").write_text(json.dumps(cfg), encoding="utf8")
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.5\nsample\n%%EOF")
        self.cfg = desk.config(self.root)
        self.d = desk.Desk(self.root)
        self.addCleanup(lambda: self.d.close())

    def test_stop_resume_reopen(self):
        card = test_catalog.Selected()
        card.setUp()
        body = card.page().encode()
        with (
            patch("web_limits.time.sleep") as wait,
            patch("sources._open_page", side_effect=[body, stop(self.b)]) as get,
        ):
            self.d.online(self.cfg, force=True)
            self.assertEqual([x.args[0] for x in get.call_args_list], [self.a, self.b])
            self.assertGreater(wait.call_args.args[0], 4)
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 1)
        self.assertIn(
            "暂停至", self.d.q("select problem from scan_details").fetchone()[0]
        )
        self.d.close()
        self.d = desk.Desk(self.root)
        with patch("sources._open_page", side_effect=AssertionError("cooldown")) as get:
            self.d.online(self.cfg, force=True)
            get.assert_not_called()
        with web_limits.session(self.d):
            when = web_limits.until(self.c)
            self.assertGreater(when, web_limits.time.time() + 7100)
            self.assertEqual(web_limits.until("https://jobs.example.org/"), 0)
            with patch("web_limits.time.time", return_value=when + 1):
                with patch("sources._open_page", return_value=body):
                    self.assertEqual(sources.fetch(self.c), body)

    def test_parallel_pages_share_only_the_timer(self):
        u = "https://public.example.org/career?q=private"
        linked = "https://public.example.org./next"

        def task():
            with self.assertRaises(HTTPError):
                with web_limits.request(u):
                    raise stop(u)

        with web_limits.session(self.d):
            with ThreadPoolExecutor(1) as pool:
                pool.submit(copy_context().run, task).result()
            self.assertGreater(web_limits.until(linked), 0)
            with self.assertRaises(web_limits.Paused):
                web_limits.check(linked)
        with web_limits.session(self.d):
            with self.assertRaises(web_limits.Paused):
                web_limits.check(linked)
        row = self.d.q("select k from kv where k like 'web:pause:%'").fetchone()
        self.assertTrue(row and "public" not in row[0] and "private" not in row[0])
        # The unit of storage is the host. The private query never belongs in a key.

    def test_server_date_and_no_auth_retry(self):
        with patch("web_limits.time.time", return_value=1770000000):
            self.assertEqual(
                web_limits.delay(stop(self.a, formatdate(1770010000, usegmt=True))),
                10000,
            )
        self.assertEqual(web_limits.delay(stop(self.a, "invalid")), 3600)
        self.assertEqual(web_limits.delay(stop(self.a, "0")), 3600)
        self.assertEqual(web_limits.delay(stop(self.a, "", 502)), 0)
        with (
            web_limits.session(self.d),
            patch("sources._open_page", side_effect=stop(self.a, "7200", 503)) as get,
        ):
            with self.assertRaises(HTTPError):
                sources.fetch(self.a)
            self.assertEqual(get.call_count, 1)
            self.assertGreater(web_limits.until(self.a), 0)
        with self.assertRaises(ValueError):
            with web_limits.session(self.d):
                web_limits.check(self.a)

    def test_legacy_recovers_site_only(self):
        self.d.issue(self.b, "HTTP 429，请稍后重试")
        self.assertIn("已暂停至", web_limits.description(self.d, picks.ZJU))
        self.assertFalse(web_limits.description(self.d, "https://school.example.org"))
        with web_limits.session(self.d):
            self.assertGreater(web_limits.until(self.c), 0)
            self.assertEqual(web_limits.until("https://school.example.org"), 0)
        self.d.q("update issues set t='2021-01-01T00:00:00+08:00'")
        self.assertFalse(web_limits.description(self.d, picks.ZJU))

    def test_one_off_article_obeys_same_host(self):
        with web_limits.session(self.d), self.assertRaises(HTTPError):
            with web_limits.request(self.a):
                raise stop(self.a)
        self.d.add(self.b)
        with patch(
            "sources.read_article", side_effect=AssertionError("unexpected request")
        ) as read:
            self.d.online(self.cfg, force=True)
            read.assert_not_called()
        state = self.d.q(
            "select retry,state,attempts from articles where url=?", (self.b,)
        ).fetchone()
        self.assertGreater(state["retry"], web_limits.time.time() + 7100)
        self.assertEqual(state["attempts"], 0)
