"""单站巡检、入口配置与已选公开职位页。测试不使用账号、网络或真实招聘正文。"""

import json
from datetime import date
from unittest import TestCase
from unittest.mock import patch

import catalog
import chat_export
import picks
import source_watch
import sources
import trusted_routes


class Selected(TestCase):
    def setUp(self):
        self.today = date(2026, 12, 26)
        self.entry = next(s for s in catalog.defaults() if s["url"] == picks.ZJU)
        self.entry["tracked"] = [picks.PREFIX + "a" * 32]
        self.a = self.entry["tracked"][0]
        self.b = picks.PREFIX + "b" * 32
        self.c = picks.PREFIX + "C" * 32
        self.out = []
        self.issues = {}
        self.cache = {}
        self.notes = []

    def page(
        self,
        link="",
        dept="示例私募基金管理",
        post="2026-05-01",
        until="2027-12-31",
        kind="实习",
        role="投研实习生",
        extra="",
    ):
        return f"""<div class="zp-dept"><h3>{dept}</h3>联系邮箱 service@school.local</div>
        <div class="zp-info-left"><h4>{role}</h4><div class="zp-info-left-detail">
        <span>面议</span><span>浙江省杭州市</span><span>{kind}</span><span>硕士</span><span>2人</span><span>{until}</span></div></div>
        <div class="zp-info-right-time">{post} 13:00:00</div>
        <div class="zwms"><div class="zpgwms">工作内容：负责上市公司的财报整理和经营指标核验，协助开展行业研究。{extra}</div>
        <div class="zpgwms">咨询邮箱：contact@dept.local</div></div>
        <button>投递简历</button><div class="zp-gdzw"><a href="{link}">量化研究实习</a>
        <a href="https://notvalid.example.org/">研究实习生</a><a href="{self.c}">正式岗</a></div>
        <footer>技术支持 it@web.local</footer>"""

    def scan(self, pages):
        def seen(key, value=None):
            if value is None:
                return self.cache.get(key)
            self.cache[key] = value

        def save(text, url, why):
            self.out.append((text, url, why))
            return 1

        def get(url):
            if url not in pages:
                raise AssertionError("意外访问")
            entry = pages[url]
            if isinstance(entry, Exception):
                raise entry
            return entry.encode("utf8")

        with (
            patch("sources.now") as clock,
            patch("sources.fetch", side_effect=get) as request,
        ):
            clock.return_value.date.return_value = self.today
            sources.online(
                self.entry,
                15,
                seen,
                save,
                self.notes.append,
                lambda u, e: self.issues.update({u: e}),
            )
        return [entry.args[0] for entry in request.call_args_list]

    def test_public_card(self):
        self.assertEqual(
            sources.article_links("公开链接 " + self.a + "&share=2 " + self.a), [self.a]
        )
        self.assertEqual(sources.article_links(self.a + "00"), [])
        self.assertEqual(chat_export.record({"shareurl": self.a})[1], self.a)
        self.assertEqual(
            chat_export.record({"shareurl": "https://example.org/"})[1], ""
        )
        self.assertTrue(chat_export.RELEVANT.search(self.b))
        with patch("sources.now") as clock:
            clock.return_value.date.return_value = self.today
            raw = sources.read_article(self.a, self.page())
            self.assertNotIn("@", raw)
            self.assertIn("网申", raw)
            self.assertIn("截止日期：2027-12-31", raw)
            for wrong in [
                self.page(kind="全职"),
                self.page(until="2026-12-25"),
                self.page(until="长期"),
                self.page(post="2028-01-01"),
                "<html>请登录</html>",
            ]:
                with self.assertRaises(ValueError):
                    sources.read_article(self.a, wrong)

    def test_bounded_link_traversal(self):
        pages = {
            self.a: self.page(self.b),
            self.b: self.page(self.c, role="行业研究实习生"),
        }
        self.assertEqual(self.scan(pages), [self.a, self.b])
        self.assertEqual(len(self.out), 2)
        self.assertTrue(all(row[2] == picks.NOTE for row in self.out))
        self.scan(pages)
        self.assertEqual(len(self.out), 2)
        self.assertEqual(self.issues, {self.a: "", self.b: ""})

    def test_public_page_errors_do_not_hide_rest(self):
        for bad in (self.page(dept="其他机构"), TimeoutError()):
            self.scan({self.a: self.page(self.b), self.b: bad})
            self.assertTrue(self.issues[self.b])
            self.assertEqual(len(self.out), 1)
        self.scan({self.a: self.page(self.b), self.b: self.page(role="策略研究实习生")})
        self.assertEqual(self.issues[self.b], "")
        self.assertEqual(len(self.out), 2)

    def test_reissue_only(self):
        pages = {
            self.a: self.page(self.b, post="2026-04-15"),
            self.b: self.page(post="2026-11-03", role="投研实习生（有留用机会）"),
        }
        self.scan(pages)
        self.assertEqual([u for _, u, _ in self.out], [self.b])
        self.assertIn("归并旧公告 1", self.notes[-1])
        updated = self.page(post="2026-09-08", extra="另需收集债券数据。")
        self.scan({**pages, self.b: updated})
        self.assertEqual(len(self.out), 2)

    def test_untrusted_input(self):
        for ids in [
            [],
            [self.a, self.a],
            [self.b + "&secret=x"],
            ["https://www.career.zju.edu.cn/login"],
            [self.a.replace("https", "http")],
            ["a"],
        ]:
            with self.assertRaises(ValueError):
                picks.validate({**self.entry, "tracked": ids})
        with self.assertRaises(ValueError):
            picks.validate({**self.entry, "trusted": True})


class Catalog(TestCase):
    def test_missing_and_restore(self):
        full = catalog.defaults()
        self.assertTrue(any("job.hust.edu.cn" in row["url"] for row in full))
        full[0].update(enabled=False, alias="某站")
        full.append({"url": "https://example.org/?secret=3", "mode": "订阅"})
        saved = catalog.only_public({"来源": full})
        self.assertFalse(saved[0]["enabled"])
        self.assertNotIn("alias", saved[0])
        self.assertNotIn("secret", json.dumps(saved))
        self.assertEqual(len(saved), len(catalog.defaults()))
        self.assertEqual(catalog.missing({"来源": saved}), [])
        self.assertEqual(catalog.missing({"来源": saved[1:]})[0], catalog.defaults()[0])

    def test_alias_and_pause_not_new_identity(self):
        old = {"url": "https://example.org/rss", "mode": "订阅", "simple": True}
        updated = {**old, "enabled": False, "alias": "内推精选"}
        self.assertEqual(catalog.channel(old), catalog.channel(updated))
        self.assertEqual(source_watch.identity(old), source_watch.identity(updated))
        self.assertIn("内推精选", source_watch.label(updated, 1))
        c = {"来源": [updated]}
        self.assertEqual(catalog.text_sources(c, "订阅 " + old["url"]), [updated])
        self.assertFalse(trusted_routes.active(c, "订阅", old["url"]))
        for bad in (
            "订阅 http://example.org",
            "订阅 https://name@example.org",
            "订阅 https://",
            "官网 https://example.org",
            "订阅 https://example.org/rss\n订阅 https://example.org/rss",
        ):
            with self.assertRaises(ValueError):
                catalog.text_sources(c, bad)
        for bad in ("a\nb", "x" * 27, "https://u.com", "foo@aa.com"):
            with self.assertRaises(ValueError):
                catalog.title(bad)
