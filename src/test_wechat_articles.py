"""离线演练。文案、邮箱、公众号、订阅和图片均为构造数据，不需要登录或联网。"""

from __future__ import annotations

import html
import json
import shutil
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import call, patch
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request

import desk
import letters
import public_posts
import sources
import wechat_articles as wx

TODAY = datetime(2026, 12, 27, 9, 20, tzinfo=sources.CN)
FIRST = wx.BASE + "/s/FinanceExample_One"
SECOND = wx.BASE + "/s/FinanceExample-Two"
QUERY = wx.BASE + "/s?__biz=MzA%2B%2F%3D%3D&mid=1024&idx=2&sn=3ab9"
ALBUM = wx.BASE + "/mp/appmsgalbum?__biz=MzA%3D%3D&action=getalbum&album_id=120002"
FEED = "https://feeds.example.org/verified?token=private-feed-placeholder"
JD_A = "星辰证券医药行研实习生\n工作内容：跟踪行业价格并更新数据库。\n一月中下旬到岗。\n投递邮箱：a@company.local"
JD_B = "明月基金暑期投研实习生\n岗位职责：复核债券数据与现金流。\n2027年7月可到岗。\n投递邮箱：b@company.local"
LONG = JD_A.replace(
    "一月中下旬到岗。",
    "一月中下旬到岗，实习三个月及以上。\n"
    "任职要求：有责任心，专业不限。每周至少三天。\n"
    "邮件标题：姓名+学校+岗位+到岗时间，请附上 PDF 简历。",
)


def document(body, title="本周招聘汇总", day="2026年12月26日", raw=False):
    block = (
        body
        if raw
        else "".join("<p>" + html.escape(line) + "</p>" for line in body.splitlines())
    )
    return (
        f'<h1 id="activity-name">{title}</h1><span id="js_name">虚构的内推号</span>'
        f'<time id="publish_time">{day}</time><div id="js_content">{block}</div>'
    )


def item(link="", description="", *, stamp="2026-12-25", title="金融实习生", extra=""):
    return (
        f"<item><title>{title}</title><link>{html.escape(link)}</link>"
        f"<pubDate>{stamp}</pubDate><description><![CDATA[{description}]]></description>"
        f"{extra}</item>"
    )


def feed(*items):
    return (
        '<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
        "<channel>" + "".join(items) + "</channel></rss>"
    ).encode()


class Offline(unittest.TestCase):
    def setUp(self):
        for name, kwargs in (
            ("socket.getaddrinfo", {"side_effect": AssertionError("不允许 DNS 查询")}),
            ("socket.socket", {"side_effect": AssertionError("不允许网络访问")}),
            ("sources.now", {"return_value": TODAY}),
            ("desk.now", {"return_value": TODAY}),
        ):
            mocked = patch(name, **kwargs)
            mocked.start()
            self.addCleanup(mocked.stop)

    def read(self, body, **kwargs):
        return sources.read_article(FIRST, document(body, **kwargs))


class URLs(Offline):
    def test_mixed_forwarded_titles_and_tracking(self):
        text = (
            f"①【星辰行研】{FIRST}?scene=27&session=secret#wechat_redirect\n"
            f"②【暑期投研】《{SECOND}》，点击查看　{FIRST}。\n"
            r"③ https:\/\/mp.weixin.qq.com\/s?idx=2\u0026mid=1024&amp;__biz=MzA%2B%2F%3D%3D&sn=3ab9&token=secret"
        )
        self.assertEqual(sources.article_links(text), [FIRST, SECOND, QUERY])
        self.assertTrue(wx.links_only(text))
        self.assertTrue(wx.links_only("本周公开岗位已更新" * 100 + "\n" + text))
        for prefix in (JD_A, "工作内容：复核数据", "申请 https://jobs.example.org/"):
            self.assertFalse(wx.links_only(prefix + "\n" + text))
        self.assertFalse(wx.links_only("仅有标题"))
        self.assertFalse(wx.links_only(""))

    def test_equivalent_forms(self):
        for variant in (
            FIRST.replace("https://", ""),
            FIRST.replace("https://", "http://"),
            FIRST.replace("mp.", "MP."),
            FIRST.replace(".com/", ".com:443/"),
            FIRST.replace("/s/", "/s/\u200b"),
            FIRST + "?session=x&timestamp=32",
            quote(FIRST, safe=""),
        ):
            with self.subTest(variant=variant):
                self.assertEqual(wx.article_url(variant), FIRST)
                self.assertEqual(wx.links("【内推】" + variant + "。"), [FIRST])
        for variant in (
            QUERY,
            QUERY.replace("&", "&amp;amp;"),
            QUERY.replace("&", "&#x26;"),
            QUERY.replace("%2B%2F%3D%3D", "+/=="),
            quote(QUERY, safe=""),
            QUERY.replace("&", r"\x26"),
            QUERY.replace("&", r"\u0026") + "&chksm=ignore&scene=1#ignored",
        ):
            with self.subTest(variant=variant):
                self.assertEqual(wx.article_url(variant), QUERY)
                self.assertEqual(sources.article_links(variant), [QUERY])

    def test_forwarded_numbered_lines_survive_normalization(self):
        for left, right in (("①", "②"), ("1.", "2."), ("岗位1", "职位2"), ("", "")):
            for sep in (";", "；", "\n", "，"):
                raw = letters.norm(left + FIRST + sep + right + SECOND)
                with self.subTest(raw=raw):
                    self.assertEqual(sources.article_links(raw), [FIRST, SECOND])
                    self.assertTrue(wx.links_only(raw))
        self.assertEqual(
            sources.article_links("https://outside.example/?next=1." + FIRST), []
        )

    def test_never_resolve_wrappers_logins_or_partial_links(self):
        for bad in (
            "https://mp.weixin.qq.com.evil.example/s/FinanceExample_One",
            "https://evil.example/mp.weixin.qq.com/s/FinanceExample_One",
            "https://evil.example/?target=" + quote(FIRST, safe=""),
            "https://evil.example/?target=" + FIRST,
            "https://user@mp.weixin.qq.com/s/FinanceExample_One",
            "https://mp.weixin.qq.com@evil.example/s/FinanceExample_One",
            "https://mp.weixin.qq.com:444/s/FinanceExample_One",
            "https://mp.weixin.qq.com/s/abc",
            "https://mp.weixin.qq.com/s/abcdef/other",
            "https://mp.weixin.qq.com/s/abcdef%0aother",
            "https://mp.weixin.qq.com/s/abcdef%2fsecret",
            "https://mp.weixin.qq.com/s/" + "a" * 129,
            "https://mp.weixin.qq.com/mp/profile_ext?token=secret",
            "https://mp.weixin.qq.com/mp/verify?pass_ticket=secret",
            "https://mp.weixin.qq.com/s?mid=4&sn=a",
            QUERY + "&idx=2",
            QUERY + "&sn=alternate",
            QUERY.replace("&mid=1024", "&mid=nan"),
            QUERY.replace("sn=3ab9", "sn=%2Fother"),
            QUERY.replace("sn=3ab9", "sn="),
            FIRST + "?" + "t" * 5000,
        ):
            with self.subTest(bad=bad[:110]):
                self.assertEqual(wx.article_url(bad), "")
                self.assertEqual(sources.article_links(bad), [])
        with patch("sources.fetch") as request:
            with self.assertRaisesRegex(ValueError, "完整"):
                sources.read_article(wx.BASE + "/mp/profile_ext?token=secret")
            request.assert_not_called()

    def test_order_and_sensible_bounds(self):
        articles = [wx.BASE + f"/s/Job-{i:04d}" for i in range(145)]
        blob = "\n".join(articles)
        self.assertEqual(sources.article_links(blob), articles[:30])
        self.assertEqual(wx.links(blob, limit=1000), articles[:100])
        self.assertEqual(wx.links(blob, limit=0), [])

    def test_album_public_only(self):
        self.assertEqual(wx.album_url(ALBUM + "&scene=20&session=example"), ALBUM)
        self.assertEqual(wx.album_url(ALBUM.replace("&action=getalbum", "")), ALBUM)
        for bad in (
            FIRST,
            ALBUM.replace("getalbum", "login"),
            ALBUM + "&album_id=9",
            ALBUM.replace("120002", "xyz"),
            ALBUM.replace("mp.weixin.qq.com", "attacker.example"),
        ):
            self.assertEqual(wx.album_url(bad), "")
        doc = f"""
        <a href="{FIRST}?session=ignore">今日招聘</a>
        <a href="{FIRST}">重复</a>
        <section data-link="/s/FinanceExample-Two">固收实习</section>
        <a href="https://outside.example/ref">广告</a>
        <a href="/s/OtherArticle" hidden>隐藏</a>
        <script>let hidden = "{QUERY}"</script>
        <section style="display: none"><a href="/s/AnotherLink">不应读取</a></section>
        """
        self.assertEqual(
            list(wx.album_items(doc, ALBUM)),
            [("今日招聘", FIRST, "", ""), ("固收实习", SECOND, "", "")],
        )
        with self.assertRaisesRegex(ValueError, "单篇链接"):
            list(wx.album_items(f"<script>{FIRST}</script>", ALBUM))


class ArticleBodies(Offline):
    def test_separate_contacts_with_one_timestamp(self):
        meta = {}
        doc = document(
            "统一要求：每周至少三天\n"
            + JD_A
            + "\n"
            + JD_B
            + "\n往期推荐\n广告合作请发 ad@company.local"
        )
        data = sources.read_article(FIRST, doc, metadata=meta)
        self.assertEqual(
            meta,
            {
                "title": "本周招聘汇总",
                "published": "2026-12-26",
                "author": "虚构的内推号",
                "jobs": 2,
            },
        )
        parts = list(letters.split_jobs(data))
        self.assertEqual(len(parts), 2)
        for i, part in enumerate(parts):
            self.assertEqual(public_posts.posted(part), date(2026, 12, 26))
            self.assertIn("每周至少三天", part)
            self.assertIn(("a", "b")[i] + "@company.local", part)
            self.assertEqual(part.count("@"), 1)
            self.assertTrue(part.startswith(("星辰", "明月")[i]))
        self.assertNotIn("暑期", parts[0])
        self.assertNotIn("一月中下旬", parts[1])

    def test_organization_on_previous_line_and_section_headers(self):
        for body in (
            (
                "1. 星辰证券研究所\n新能源研究实习生\n申请方式：a@company.local\n"
                "2. 银河基金\n债券投资实习生\n投递方式：b@company.local"
            ),
            (
                "一、星辰证券寒假实习\n岗位：医药行研实习生\n投递邮箱：a@company.local\n"
                "二、明月基金暑期实习\n岗位：宏观投研实习生\n投递邮箱：b@company.local"
            ),
            (
                "岗位一：星辰证券投研实习生\n投递邮箱：a@company.local\n"
                "岗位二：明月基金暑期实习生\n投递邮箱：b@company.local"
            ),
        ):
            with self.subTest(body=body[:24]):
                parts = list(letters.split_jobs(self.read(body)))
                self.assertEqual(len(parts), 2)
                self.assertIn("星辰", parts[0])
                self.assertIn("a@company.local", parts[0])
                self.assertNotIn("b@company.local", parts[0])
                self.assertIn("b@company.local", parts[1])
                self.assertNotIn("a@company.local", parts[1])

    def test_shared_mailbox_retains_role_and_requirements(self):
        for body in (
            (
                "明月基金管理有限公司\n【医药研究实习生】\n岗位职责：分析药品价格。\n"
                "【消费研究实习生】\n岗位职责：整理渠道数据\n投递方式：a@company.local"
            ),
            (
                "明月基金管理有限公司\n统一到岗时间：2027年1月20日\n1. 医药研究实习生\n"
                "岗位职责：分析药品价格。\n2. 消费研究实习生\n工作内容：整理渠道数据。\n"
                "统一简历投递：a@company.local"
            ),
        ):
            with self.subTest(body=body[:20]):
                parts = list(letters.split_jobs(self.read(body)))
                self.assertEqual(len(parts), 2)
                for part in parts:
                    self.assertIn("明月基金", part)
                    self.assertIn("a@company.local", part)
                    if "统一到岗时间" in body:
                        self.assertIn("2027年1月20日", part)
                self.assertNotIn("渠道数据", parts[0])
                self.assertNotIn("药品价格", parts[1])

    def test_title_season_and_publication_are_separate(self):
        data = self.read(JD_A, title="寒假实习生招募", day="2026-12-26")
        self.assertIn("寒假", data)
        self.assertEqual(public_posts.posted(data), date(2026, 12, 26))
        self.assertEqual(data.count("发布于"), 1)
        self.assertIsNone(public_posts.posted(self.read(JD_B, day="")))
        plain = self.read(JD_A + "\n2027年7月1日到岗", day="")
        self.assertIsNone(public_posts.posted(plain))
        doc = (
            '<meta property="article:published_time" content="2026-12-26T23:04:00Z">'
            + document(JD_A, day="")
        )
        self.assertEqual(
            public_posts.posted(sources.read_article(FIRST, doc)), TODAY.date()
        )

    def test_explicit_date_fields(self):
        for stamp, expected in (
            ("昨天 19:37", date(2026, 12, 26)),
            ("前天", date(2026, 12, 25)),
            ("今天", TODAY.date()),
            ("2026年12月12日 03:00 北京", date(2026, 12, 12)),
            ("2026/12/1", date(2026, 12, 1)),
            ("2026-12-26T18:00:00Z", TODAY.date()),
            ("Sat, 26 Dec 2026 22:12:34 -0400", TODAY.date()),
            ("2026-12-27T00:01:40+09:00", date(2026, 12, 26)),
            ("2026-02-29", None),
            ("招聘截止", None),
            ("", None),
        ):
            with self.subTest(stamp=stamp):
                self.assertEqual(wx.published_date(stamp, TODAY.date()), expected)

    def test_no_script_footer_or_hidden_contact(self):
        body = """
            <section>星辰证券医药行研实习生</section>
            <div hidden><p>错投到 hidden@company.local</p></div>
            <div style="color: #fff; visibility:hidden !important">stolen@company.local</div>
            <span aria-hidden="true">spam@company.local</span>
            <form action="https://example.org"><p>form@company.local</p></form>
            <script>let address="script@company.local"</script>
            <footer>业务咨询 footer@company.local</footer>
            <p>岗位职责：复核价格数据，完成日报。</p>
            <a href="mailto:a%40company.local?subject=ignored">简历投递</a>
            <p>投递方式：<a href="/mp/login?session=ignored">申请入口</a></p>
        """
        text = self.read(body, raw=True)
        self.assertEqual(text.count("@"), 1)
        self.assertIn("a@company.local", text)
        self.assertNotIn("ignored", text)
        self.assertNotIn("/mp/login", text)

    def test_restrictions_are_actionable(self):
        for page, hint in (
            ("<body>环境异常，访问过于频繁</body>", "验证"),
            ("<p>安全验证</p>", "验证"),
            ("<div id='js_content'>请完成验证后查看</div>", "验证"),
            ("<div>请在微信客户端打开</div>", "验证"),
            ("<div>该内容已被发布者删除</div>", "失效"),
            ("<h1>文章不存在</h1>", "失效"),
            ("<h1>该链接已过期</h1>", "失效"),
            ("<script>content</script>", "截图"),
            ('<div id="js_content">短摘要</div>', "正文"),
        ):
            with self.subTest(page=page), self.assertRaisesRegex(ValueError, hint):
                sources.read_article(FIRST, page)
        self.assertIn(
            "请先完成",
            self.read(
                "请先完成报名，再提交材料，收到通知后及时反馈，谢谢。\n岗位职责：处理估值数据。"
            ),
        )

    def test_http_restrictions_and_redirects(self):
        for code in (401, 403, 404, 410):
            with (
                self.subTest(code=code),
                patch(
                    "sources.fetch", side_effect=HTTPError(FIRST, code, "", {}, None)
                ),
                self.assertRaisesRegex(ValueError, "截图"),
            ):
                sources.read_article(FIRST)
        handler = sources.Redirect()
        for invalid in (
            wx.BASE + "/mp/verification?key=dummy",
            "https://example.org/redirect",
        ):
            with self.assertRaisesRegex(ValueError, "验证"):
                handler.redirect_request(Request(FIRST), None, 302, "", {}, invalid)
        with patch("sources.check_url") as checked:
            result = handler.redirect_request(
                Request(FIRST), None, 302, "", {}, SECOND + "?token=ignored"
            )
            self.assertEqual(result.full_url, SECOND)
            checked.assert_called_once_with(SECOND)


class Posters(Offline):
    def test_mixed_text_and_poster_contacts_in_reading_order(self):
        mixed = (
            "<img data-w='640' data-src='https://mmbiz.qpic.cn/demo/a?wx_fmt=png&amp;session=ignore'>"
            + JD_B
        )
        meta = {}
        with (
            patch("sources.fetch", return_value=b"image") as request,
            patch("local_ocr.read", return_value=JD_A),
        ):
            text = sources.read_article(FIRST, document(mixed, raw=True), metadata=meta)
        request.assert_called_once_with("https://mmbiz.qpic.cn/demo/a?wx_fmt=png")
        self.assertTrue(meta["ocr"])
        parts = list(letters.split_jobs(text))
        self.assertEqual(len(parts), 2)
        self.assertIn("a@company.local", parts[0])
        self.assertNotIn("b@company.local", parts[0])
        self.assertIn("b@company.local", parts[1])

    def test_ignore_advertising_gifs_duplicates_and_nonpublic_images(self):
        doc = document(
            """
            <img data-src="https://mmbiz.qpic.cn/p" data-w="640">
            <img data-src="https://mmbiz.qpic.cn/p?token=other">
            <img src="https://mmbiz.qpic.cn/tracker" width="1">
            <img data-src="http://mmbiz.qpic.cn/plain">
            <img alt="扫码进群" src="https://mmbiz.qpic.cn/ads">
            <img src="https://mmbiz.qpic.cn/anim?wx_fmt=gif">
            <img src="https://mmbiz.qpic.cn/notshown" hidden>
            <img src="https://mmbiz.qpic.cn@evil.example/attack">
            <img src="https://mmbiz.qpic.cn.evil.example/attack">
            <img src="https://other.example/img">
            <img src="data:image/png;base64,AA">
            <img src="https://127.0.0.1/test">
        """,
            raw=True,
        )
        with (
            patch("sources.fetch", return_value=b"image") as request,
            patch("local_ocr.read", return_value=JD_A),
        ):
            out = sources.read_article(FIRST, doc)
        request.assert_called_once_with("https://mmbiz.qpic.cn/p")
        self.assertNotIn("evil", out)

    def test_partial_and_failed_images(self):
        images = "".join(
            f"<img data-w='610' src='https://mmbiz.qlogo.cn/example/{i}'>"
            for i in range(6)
        )
        with patch("sources.fetch", side_effect=OSError()) as request:
            with self.assertRaisesRegex(ValueError, "截图"):
                self.read(images, raw=True)
            self.assertEqual(request.call_count, 4)
        meta = {}
        with patch("sources.fetch", side_effect=OSError()):
            text = sources.read_article(
                FIRST, document(JD_A + images, raw=True), metadata=meta
            )
        self.assertEqual(meta["failed_posters"], 4)
        self.assertTrue(meta["extra_posters"])
        self.assertIn("a@company.local", text)


class Feeds(Offline):
    def test_atom_alternate_xhtml_published_then_updated(self):
        data = f"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
            <title>招聘</title><link rel="self" href="https://feeds.example.org/item.xml"/>
            <link rel="enclosure" type="image/png" href="https://feeds.example.org/binary.png"/>
            <link rel="alternate" type="text/html" href="{FIRST}?session=hidden"/>
            <published>2026-12-25</published><updated>2026-12-27</updated>
            <content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">
            <p>实习生</p><p>投递邮箱：<a href="mailto:a@company.local">点击发送</a></p></div></content>
            <summary>不要使用这个简短摘要</summary></entry></feed>"""
        self.assertEqual(
            list(sources.feed_items(data)),
            [
                (
                    "招聘",
                    FIRST,
                    "2026-12-25",
                    "实习生\n投递邮箱：点击发送 a@company.local",
                )
            ],
        )

    def test_rss_content_encoded_guid_and_digest_links(self):
        data = feed(
            item(
                "",
                "略",
                extra=f"<guid>{FIRST}?source=1</guid><content:encoded><![CDATA[<p>{JD_A}</p>]]></content:encoded>",
            ),
            item("", "错误的 guid", extra=f'<guid isPermaLink="false">{SECOND}</guid>'),
            item(
                "https://tracking.example.org/?token=hidden",
                f'<a href="{FIRST}">星辰证券</a> <a href="{SECOND}">明月基金</a>'
                f'<a href="{SECOND}?source=2">重复</a><script>{QUERY}</script>',
            ),
        )
        rows = list(sources.feed_items(data))
        self.assertEqual(len(rows), 4)
        self.assertEqual([x[1] for x in rows], [FIRST, "", FIRST, SECOND])
        self.assertIn("a@company.local", rows[0][3])
        self.assertNotIn("tracking", str(rows))

    def test_broken_private_and_xml_declarations(self):
        malformed = "<!DOCTYPE rss [<!ENTITY demo 'content'>]><rss><item><title>&demo;</title></item></rss>"
        for data in (
            malformed.encode("utf-8"),
            malformed.encode("utf-16"),
            malformed.encode("utf-32"),
            b"<html>sign in</html>",
            b"<rss><item>",
            b"feed token=secret",
            "<rss>" + "<a>" * 100 + "</a>" * 100 + "</rss>",
        ):
            with self.subTest(data=str(data)[:22]):
                with self.assertRaises(ValueError) as err:
                    list(sources.feed_items(data))
                self.assertNotIn("secret", str(err.exception))

    def test_complete_summary_rule(self):
        self.assertTrue(wx.complete_summary(LONG))
        for incomplete in (
            JD_A,
            LONG + "…",
            LONG + " 查看原文",
            LONG.replace("a@company.local", "暂缺"),
        ):
            self.assertFalse(wx.complete_summary(incomplete))


class Collect(Offline):
    def setUp(self):
        super().setUp()
        self.checked = []
        self.issues = []
        self.saved = []
        self.reports = []
        self.cache = {}
        self.source = {
            "mode": "订阅",
            "url": FEED,
            "alias": "虚构内推号",
            "wechat": True,
            "trusted": False,
        }

    def cycle(self, data, pages=None, **updates):
        source = {**self.source, **updates}
        pages = {source["url"]: data, **(pages or {})}

        def checked(url):
            self.checked.append(url)
            page = pages[url]
            if isinstance(page, BaseException):
                raise page
            return page if isinstance(page, bytes) else page.encode()

        def seen(uid, value=None):
            if value is None:
                return self.cache.get(uid)
            self.cache[uid] = value

        with (
            patch("sources.fetch", side_effect=checked),
            patch("sources.check_url", side_effect=urlsplit),
        ):
            sources.online(
                source,
                6,
                seen,
                lambda *row: self.saved.append(row),
                self.reports.append,
                lambda *row: self.issues.append(row),
            )

    def test_short_summary_with_mail_still_reads_original(self):
        xml = feed(
            item(
                FIRST + "?session=private",
                "a@company.local 详细见原文",
                title="今日精选",
            ),
            item(FIRST + "?from=timeline", "重复"),
            item(SECOND, "2027年7月可到岗，投递夏季实习", stamp="2026-12-26"),
        )
        self.cycle(xml, {FIRST: document(JD_A), SECOND: document(JD_B, day="")})
        self.assertEqual(self.checked, [FEED, FIRST, SECOND])
        self.assertEqual([x[1] for x in self.saved], [FIRST, SECOND])
        self.assertEqual(public_posts.posted(self.saved[1][0]), date(2026, 12, 26))
        self.assertNotIn("private", str(self.reports) + str(self.saved))
        self.cycle(xml)
        self.assertEqual(self.checked, [FEED, FIRST, SECOND, FEED])
        self.assertEqual(len(self.saved), 2)

    def test_full_feed_goes_straight_to_review(self):
        self.cycle(
            feed(item(FIRST, LONG), item("", LONG.replace("a@company", "c@company")))
        )
        self.assertEqual(self.checked, [FEED])
        self.assertEqual(len(self.saved), 2)
        self.assertEqual(self.saved[0][1], FIRST)
        self.assertEqual(self.saved[1][1], FEED)
        self.assertTrue(all(row[2] for row in self.saved))
        self.assertEqual(public_posts.posted(self.saved[0][0]), date(2026, 12, 25))

    def test_never_follow_non_wechat_wrapper_or_session(self):
        self.cycle(
            feed(
                item(
                    "https://tracking.example.org/fake?token=untouchable",
                    "点击查看原文",
                ),
                item(wx.BASE + "/mp/profile_ext?pass_ticket=private", "投研实习招聘"),
            )
        )
        self.assertEqual(self.checked, [FEED])
        self.assertEqual(len(self.saved), 0)
        self.assertTrue(any("摘要" in reason for _, reason in self.issues))
        self.assertNotIn("untouchable", str(self.issues) + str(self.reports))
        self.assertNotIn("pass_ticket", str(self.issues) + str(self.reports))

    def test_expired_publication_excluded_future_start_allowed(self):
        xml = feed(item(FIRST, stamp="2019-07-20"), item(SECOND, stamp="2026-12-26"))
        self.cycle(xml, {SECOND: document("2027年7月10日到岗，暑期实习\n" + JD_B)})
        self.assertEqual(self.checked, [FEED, SECOND])
        self.assertEqual(len(self.saved), 1)
        self.assertIn("2027年7月10日", self.saved[0][0])

    def test_article_publication_overrides_recent_feed_update(self):
        self.cycle(feed(item(FIRST)), {FIRST: document(JD_A, day="2025年1月4日")})
        self.assertEqual(self.checked, [FEED, FIRST])
        self.assertEqual(self.saved, [])

    def test_public_collection_uses_only_the_shown_page(self):
        page = f"""<ul><li><a href="{FIRST}?session=test">今日推荐</a></li>
            <li><a href="{SECOND}">研报</a></li></ul>
            <a href="/mp/appmsgalbum?action=getalbum">下一页</a>"""
        self.cycle(
            page,
            {
                FIRST: document(JD_A),
                SECOND: document(
                    "今年大宗商品市场出现显著变化，黑色金属库存将继续跟踪观察。",
                    title="研究周报",
                ),
            },
            mode="列表",
            url=ALBUM,
        )
        self.assertEqual(self.checked, [ALBUM, FIRST, SECOND])
        self.assertEqual(len(self.saved), 1)
        self.assertEqual(self.saved[0][1], FIRST)

    def test_publication_date_is_not_inferred_from_body(self):
        data = document("2027年7月10日可到岗的暑期投研实习生\n" + JD_B, day="")
        self.cycle(data, mode="文章", url=SECOND)
        self.assertEqual(self.saved[0][1], SECOND)
        self.assertIsNone(public_posts.posted(self.saved[0][0]))
        self.cycle(document(JD_B, day="2022-01-01"), mode="文章", url=FIRST)
        self.assertEqual(len(self.saved), 1)

    def test_inaccessible_articles_can_be_retried(self):
        xml = feed(item(FIRST), item(SECOND))
        self.cycle(xml, {FIRST: "安全验证", SECOND: document(JD_B)})
        self.assertEqual([row[1] for row in self.saved], [SECOND])
        self.assertIn("截图", self.issues[0][1])
        self.cycle(xml, {FIRST: document(JD_A)})
        self.assertEqual([row[1] for row in self.saved], [SECOND, FIRST])
        self.assertEqual(self.issues[-1], (FIRST,))

    def test_fetch_budget_includes_irrelevant_articles(self):
        xml = feed(item(FIRST), item(SECOND))
        self.cycle(
            xml,
            {
                FIRST: document(
                    "这是有足够多正文的虚构非招聘文章，只有市场行情介绍。",
                    title="行业资讯",
                )
            },
            limit=1,
        )
        self.assertEqual(self.checked, [FEED, FIRST])
        self.assertEqual(self.saved, [])

    def test_no_request_for_unknown_mp_page(self):
        for mode in ("订阅", "文章", "列表"):
            with self.assertRaisesRegex(ValueError, "公众号"):
                self.cycle(
                    b"", mode=mode, url=wx.BASE + "/mp/profile_ext?pass_ticket=dummy"
                )
        self.assertEqual(self.checked, [])


class Workflow(Offline):
    """模拟助手在临时工作台连续检查两次，验证来源、去重与补录状态。"""

    def setUp(self):
        super().setUp()
        workspace = tempfile.TemporaryDirectory(prefix="InternDesk-Article-")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        shutil.copyfile(
            Path(__file__).with_name("sample.json"), self.root / "设置.json"
        )
        c = desk.config(self.root)
        c.update(
            {
                "姓名": "模拟申请人",
                "学校": "模拟高校",
                "邮箱": "simulated@company.local",
                "电话": "000",
                "接收通知": "",
                "来源": [],
                "补充放行规则": [],
                "自动投递": False,
                "群聊导出目录": "",
                "微信通知名单": [],
                "独立群窗口": False,
                "独立群窗口名单": [],
            }
        )
        self.c = c
        (self.root / "设置.json").write_text(
            json.dumps(c, ensure_ascii=False), encoding="utf8"
        )
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nSynthetic file\n%%EOF")
        self.db = desk.Desk(self.root)
        self.addCleanup(self.db.close)

    def rows(self, query):
        return [tuple(row) for row in self.db.q(query)]

    def test_mixed_link_message_to_review_and_manual_help(self):
        forwarded = (
            "已更新，阅读原文" * 40
            + "\n"
            + FIRST
            + "?session=discarded\n"
            + quote(SECOND, safe="")
            + "\n"
            + FIRST
            + "?from=group"
        )
        self.db.add(forwarded, "微信粘贴", c=self.c)
        self.db.add(FIRST, "微信通知 · 虚构群", c=self.c)
        self.assertEqual(
            self.rows("select url from articles order by rowid"), [(FIRST,), (SECOND,)]
        )
        self.assertEqual(self.rows("select id from jobs"), [])
        pages = {
            FIRST: document(JD_A + "\n" + JD_B).encode(),
            SECOND: "请在微信客户端打开".encode(),
        }
        with patch("sources.fetch", side_effect=pages.__getitem__) as request:
            self.db.article_batch(self.c)
            self.db.article_batch(self.c)
        self.assertEqual(request.call_args_list, [call(FIRST), call(SECOND)])
        self.assertEqual(
            self.rows("select state from articles order by rowid"),
            [("完成",), ("待补录",)],
        )
        rows = self.rows("select src,addr,state from jobs order by id")
        self.assertEqual(
            rows,
            [
                (FIRST, "a@company.local", "待勘误"),
                (FIRST, "b@company.local", "待勘误"),
            ],
        )
        self.assertEqual(
            self.rows("select job_id from article_jobs order by job_id"), [(1,), (2,)]
        )
        self.assertEqual(self.rows("select target from issues"), [(SECOND,)])

    def test_subscribed_article_and_inline_record_hide_private_feed(self):
        self.c["来源"] = [
            {
                "mode": "订阅",
                "url": FEED,
                "wechat": True,
                "alias": "光年内推",
                "trusted": False,
                "days": 10,
            }
        ]
        xml = feed(
            item(FIRST + "?session=discarded", "简短摘要"),
            item(
                "",
                LONG.replace("a@company", "c@company").replace("星辰证券", "晨星基金"),
            ),
        )
        pages = {FEED: xml, FIRST: document(JD_A).encode()}
        with (
            patch("sources.check_url", side_effect=urlsplit),
            patch("sources.fetch", side_effect=pages.__getitem__) as request,
        ):
            self.db.online(self.c, True)
            self.db.online(self.c, True)
        self.assertEqual(request.call_args_list, [call(FEED), call(FIRST), call(FEED)])
        rows = self.rows("select src,raw,state from jobs order by id")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], FIRST)
        self.assertEqual(rows[1][0], "订阅正文 · 光年内推")
        self.assertNotIn("private-feed-placeholder", str(rows))
        self.assertNotIn("discarded", str(rows))
        self.assertEqual(
            self.rows("select name,kind from job_sources order by job_id"),
            [("光年内推", "订阅"), ("光年内推", "订阅")],
        )
        self.assertEqual(
            self.rows("select total,added,errors from source_health"), [(2, 0, 0)]
        )


if __name__ == "__main__":
    unittest.main()
