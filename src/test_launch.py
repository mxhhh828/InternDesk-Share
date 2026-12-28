"""检查本地进程信号和 --once 状态。不会修改系统设置。"""

import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import letters
import local_launch as local
import public_posts as posts
import sources


class Launch(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="投递台 测试")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        data = {}

        def value(k, v=None):
            if v is not None:
                data[k] = v
            return data.get(k, "")

        self.d = SimpleNamespace(root=self.path, value=value, run=Mock())

    def test_relaunch(self):
        with (
            local.WindowGuard(self.path) as first,
            local.WindowGuard(self.path) as second,
            local.WindowGuard(self.path / "x") as different,
        ):
            self.assertTrue(first.first)
            self.assertFalse(second.first)
            self.assertTrue(different.first)
            second.show()
            self.assertTrue(first.requested())
            self.assertFalse(first.requested())
        with local.WindowGuard(self.path) as again:
            self.assertTrue(again.first)

    def test_once_and_arguments(self):
        path = self.path / "InternDesk.exe"
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "executable", str(path)),
        ):
            a = local.options(self.d)
            self.assertEqual(a["once"]["params"], "--once")
            self.assertEqual(a["tray"]["line"], f'"{path}" --tray')
            self.assertEqual(a["last"], {})
        stamp = lambda: "2027-01-04T09:01:01+08:00"
        with local.WindowGuard(self.path, family="once"):
            self.assertEqual(local.single(self.d, stamp), "running")
            self.d.run.assert_not_called()
        self.assertEqual(local.single(self.d, stamp), "done")
        self.assertEqual(local.options(self.d)["last"]["outcome"], "done")
        self.d.run.side_effect = ValueError("sample")
        with self.assertRaises(ValueError):
            local.single(self.d, stamp)
        self.assertEqual(local.options(self.d)["last"]["outcome"], "error")

    def test_supported_article_in_proxy_environment(self):
        url = "https://finance.sina.com.cn/stock/stockzmt/2026-12-14/doc-abc123.shtml"

        def addresses(*ips):
            return [(None, None, None, None, (ip, 443)) for ip in ips]

        with patch("sources.socket.getaddrinfo", return_value=addresses("198.18.1.8")):
            self.assertEqual(sources.check_url(url).hostname, "finance.sina.com.cn")
            for other in (
                url + "/",
                url + "?x=1",
                url.replace("finance.sina.com.cn", "news.example.org"),
                "https://finance.sina.com.cn/",
            ):
                with self.assertRaises(ValueError):
                    sources.check_url(other)
        for private in ("127.0.0.1", "::1", "169.254.1.2", "10.0.0.2", "192.168.3.1"):
            with patch(
                "sources.socket.getaddrinfo",
                return_value=addresses("198.18.1.7", private),
            ):
                with self.assertRaises(ValueError):
                    sources.check_url(url)

    def test_public_campus_article(self):
        article = """<h1 class="main-title">【国联民生策略】招聘帖</h1>
        <span class="date">2026年12月14日</span><div id="artibody">
        <p>策略分析师（社招）</p><p>工作经验要求三年。</p><p>应届生招聘</p><p>岗位职责</p>
        <p>行业研究、数据整理和其他实习任务。对策略研究有兴趣的同学，实习地点上海。</p>
        <p>应聘方式</p><p>请发邮件至 campus@company.local</p><p>简历命名：</p>
        <p>社招：简历请采用“姓名_学校_毕业时间_工作经验”格式命名</p>
        <p>校招：简历请采用“姓名_学校_专业_学历_毕业时间”格式命名，例如：甲_大学_经济_硕士_2027。</p>
        <p>免责声明</p><p>投诉 contact@company.local</p></div>"""
        url = "https://finance.sina.com.cn/stock/stockzmt/2026-12-14/doc-abc123.shtml"
        self.assertEqual(sources.article_links("校招实习 " + url + "?track=9"), [url])
        self.assertEqual(sources.article_links("股票收盘价 " + url), [])
        text = sources.read_article(url, article)
        [raw] = list(letters.split_jobs(text))
        self.assertIn("实习生(校招)", raw)
        self.assertNotIn("工作经验要求三年", raw)
        self.assertNotIn("contact@company.local", raw)
        self.assertEqual(posts.recognize_naming(raw), "姓名_学校_专业_学历_毕业年份")
        self.assertTrue(posts.age_note(raw, date(2027, 1, 1), 14))
        self.assertFalse(posts.age_note(raw, date(2026, 12, 28), 14))
        with self.assertRaises(ValueError):
            sources.read_article(url, article.replace("12月14日", "12月15日"))
