"""如约见公开岗位接入的离线测试。所有卡片、编号、文本和日期均由本文件合成。"""

import json
import unittest
from datetime import date
from html import escape
from unittest.mock import patch
from urllib.error import HTTPError

import letters
import triage

import market_jobs as market

TODAY = date(2026, 9, 24)
RULES = "User-agent: *\nAllow: /\nDisallow: /internal/\nDisallow: /api/\n"
CICC, GUOSEN, FUND, XYZQ = "中金公司", "国信证券", "广发基金", "兴业证券"
SAMPLES = {market.LISTS[s["url"]]: s for s in market.defaults()}
FOOTER = "<footer><h2>公司介绍</h2>页脚咨询 help@example.invalid，其他岗位请浏览 https://elsewhere.invalid/</footer>"
DUTIES = "1、协助整理样例行业数据并跟踪经营指标。2、参与研究资料核对。任职要求：硕士优先，至少六个月。"


def uid(n):
    return f"aabbccdd-1234-4321-abcd-{n:012x}"


def destination(org, n):
    return {
        CICC: "https://cicc.zhiye.com/custom/projectxq?hideMenu=1&jc=3&jobAdId="
        + uid(n),
        GUOSEN: "https://guosen.zhiye.com/intern/detail?jobAdId=" + uid(n),
        FUND: f"https://gffunds.jobs.feishu.cn/833056/position/{n:019d}/detail",
        XYZQ: f"https://wecruit.hotjob.cn/SU68fb2499b7da1347a9dd852c/pb/posDetail.html?postId={n:024x}&postType=campus",
    }[org]


def data(
    n=1,
    org=CICC,
    *,
    role="权益研究实习生",
    updated="2026/09/22",
    target=None,
    path=None,
):
    return {
        "title": role + f"（样例{n}）",
        "original": target or destination(org, n),
        "path": path or "/job/" + uid(100 + n),
        "company": org,
        "updated": updated,
    }


def card(row):
    return (
        f'<li><h3><a href="{escape(row["path"])}">{escape(row["title"])}</a></h3>'
        f'<span>更新于 {row["updated"]}</span><a href="{escape(row["original"])}">查看原帖</a></li>'
    )


def single(
    row,
    *,
    change=None,
    body=DUTIES,
    heading=None,
    cta=None,
    tail=FOOTER,
    kind="div",
    extra="",
):
    title = row["title"]
    posting = {
        "@type": "JobPosting",
        "title": title,
        "url": market.BASE + row["path"],
        "identifier": {"value": row["path"].split("/")[-1]},
        "hiringOrganization": {"name": row["company"]},
        "datePosted": "2026-09-20T17:55:00.000Z",
        "validThrough": "2026-10-24T08:30:00Z",
        "employmentType": "INTERN",
        "description": body,
        "jobLocation": {
            "address": {"addressLocality": "广东省·深圳市、上海市、北京市"}
        },
    }
    posting.update(change or {})
    return (
        f'<html><title>测试单岗</title><script type="application/ld+json">{{"@type":"BreadcrumbList"}}</script>'
        f'<script type="application/ld+json">{json.dumps(posting, ensure_ascii=False)}</script>'
        f"<h1>{escape(heading or title)}</h1><h2>岗位描述</h2><{kind}>{escape(body)}</{kind}>"
        f'<a href="{escape(cta or row["original"])}">查看原帖并投递（示例）</a>'
        + extra
        + tail
        + "</html>"
    )


class Memory:
    """单次请求替身，任何未预期的网络路径都能在 calls 中查到。"""

    def __init__(self):
        self.time = 0
        self.seen = {}
        self.pages = {market.ROBOTS: RULES}
        self.calls = []
        self.at = []
        self.posts = []
        self.notes = []
        self.issues = {}
        self.gate = market._Gate(lambda: self.time, self.advance)

    def advance(self, interval):
        self.time += interval

    def page(self, org, *rows):
        self.pages[SAMPLES[org]["url"]] = (
            "<main><ul>" + "".join(card(row) for row in rows) + "</ul></main>" + FOOTER
        )
        for row in rows:
            self.pages[market.BASE + row["path"]] = single(row)

    def fetch(self, url):
        self.calls.append(url)
        self.at.append(self.time)
        if url not in self.pages:
            raise AssertionError("访问了计划外的地址")
        content = self.pages[url]
        if isinstance(content, BaseException):
            raise content
        return content

    def mark(self, token, value=None):
        if value is None:
            return self.seen.get(token)
        self.seen[token] = value
        return None

    def save(self, text, url, why):
        self.posts.append((text, url, why))
        return 1

    def issue(self, url, msg=""):
        if msg:
            self.issues[url] = msg
        else:
            self.issues.pop(url, None)

    def run(self, org=CICC, days=21, save=None, **opts):
        with patch.object(market, "_GATE", self.gate):
            market.collect(
                {**SAMPLES[org], **opts},
                TODAY,
                days,
                save or self.save,
                self.notes.append,
                self.mark,
                self.fetch,
                self.issue,
            )

    def details(self):
        return [u for u in self.calls if u.startswith(market.BASE + "/job/")]


class MarketJobsTest(unittest.TestCase):
    def setUp(self):
        self.mem = Memory()

    def test_fixed_sources_and_switch(self):
        self.assertEqual(set(SAMPLES), {CICC, GUOSEN, FUND, XYZQ})
        self.assertEqual(len(market.defaults()), 4)
        for s in market.defaults():
            market.validate(s)
            self.assertEqual((s["trusted"], s["enabled"], s["days"]), (False, True, 21))
            self.assertTrue(market.allowed_url(s["url"]))
        self.mem.run(enabled=False)
        for opts in (
            {"mode": "文章"},
            {"trusted": True},
            {"enabled": "yes"},
            {"url": market.BASE + "/company/other"},
            {"days": 91},
        ):
            with self.assertRaises(ValueError):
                self.mem.run(**opts)
        self.assertFalse(self.mem.calls)

    def test_canonical_keys_and_trusted_paths(self):
        ids = {market.canonical(destination(org, 2)) for org in SAMPLES}
        self.assertEqual(len(ids), 4)
        for name in SAMPLES:
            self.assertEqual(market.company_for(destination(name, 2)), name)
        self.assertNotIn("", ids)
        url = destination(CICC, 2)
        other = "https://cicc.zhiye.com/social/detail?jobAdId=" + uid(2)
        summer = url.replace("projectxq", "summerxq").replace("jc=3", "jc=4")
        self.assertEqual(market.canonical(url), market.canonical(summer))
        self.assertEqual(market.canonical(url), market.canonical(other))
        self.assertEqual(
            market.canonical(other),
            market.canonical(other.replace(uid(2), uid(2).upper())),
        )
        self.assertEqual(
            market.canonical(url),
            market.canonical(url.replace("hideMenu=1&jc=3", "jc=3&hideMenu=1")),
        )
        self.assertNotEqual(
            market.canonical(url), market.canonical(destination(CICC, 3))
        )
        self.assertTrue(market.allowed_url(market.ROBOTS))
        detail = market.BASE + data()["path"]
        self.assertTrue(market.allowed_url(detail))
        self.assertEqual(market.canonical(detail), "")
        for bad in (
            None,
            "",
            url.replace("https:", "http:"),
            url + "#extra",
            url + "?other",
            url + "&next=123",
            url.replace("jc=3", "jc=4"),
            url.replace("cicc.", "unrelated."),
            url.replace("cicc.", "someone@cicc."),
            url.replace(".com/", ".com:443/"),
            destination(FUND, 2).replace("/833056/", "/123456/"),
            destination(XYZQ, 2).replace("/SU68", "/SU67"),
            destination(XYZQ, 2).replace("campus", "society"),
            destination(GUOSEN, 2).replace("intern", "social"),
            " " + url,
            other + " ",
        ):
            self.assertEqual(market.canonical(bad), "")
            self.assertEqual(market.company_for(bad), "")
            self.assertFalse(market.allowed_url(bad))
        for other in (
            detail + "?a",
            detail + "/",
            detail.replace(market.HOST, "example.invalid"),
            market.BASE + "/api/job",
            market.BASE + "/job/x",
            url,
        ):
            self.assertFalse(market.allowed_url(other))

    def test_four_employers_are_manual_web_applications(self):
        app = {
            k: "示例"
            for k in (
                "姓名",
                "学校",
                "年级",
                "专业",
                "电话",
                "邮箱",
                "到岗",
                "时长",
                "每周",
                "毕业",
                "城市",
            )
        }
        app.update(
            排除="排除样例", 优先="研究|量化|投资|分析", 金融机构="中金公司|证券|基金"
        )
        roles = (
            "权益研究实习生",
            "建筑行业分析师助理 日常实习",
            "量化研究寒假实习生",
            "资产管理部实习生",
        )
        for n, (org, role) in enumerate(zip(SAMPLES, roles, strict=True), start=1):
            row = data(n, org, role=role)
            self.mem.page(org, row)
            self.mem.run(org)
            self.assertEqual(len(self.mem.posts), n)
            raw, src, why = self.mem.posts[-1]
            self.assertEqual(why, market.NOTE)
            self.assertIn(org, raw)
            self.assertEqual(src, market.BASE + row["path"])
            self.assertIn("发布日期：2026-09-21", raw)
            self.assertIn("工作地点：广东省·深圳市、上海市、北京市", raw)
            self.assertIn("协助整理样例行业数据", raw)
            self.assertNotRegex(
                raw, "2026-10-24|截止|@|页脚|其他岗位|硕士|至少六个月|公司介绍"
            )
            self.assertEqual(triage.links(raw), [row["original"]])
            self.assertEqual(len(list(letters.split_jobs(raw))), 1)
            result = letters.analyze(raw, app, TODAY, why)
            self.assertEqual(result["addr"], "")
            self.assertFalse(result["due"])
            self.assertEqual(result["state"], "待勘误")
            self.assertEqual(triage.lane(result, TODAY), "需要网申")
        self.assertFalse(self.mem.issues)
        self.assertEqual(len(self.mem.calls), 1 + 2 * len(SAMPLES))
        self.assertTrue(all(market.allowed_url(u) for u in self.mem.calls))
        self.assertTrue(all(b - a >= 2 for a, b in zip(self.mem.at, self.mem.at[1:])))

    def test_priority_page_caps_and_read_history(self):
        rows = [data(1, role="并购融资实习生"), *[data(n) for n in range(2, 8)]]
        self.mem.page(CICC, *rows)
        self.mem.run()
        urls = [market.BASE + r["path"] for r in rows]
        self.assertEqual(self.mem.details(), urls[1:5])
        self.assertIn("余下 3 条待下轮核对", self.mem.notes[-1])
        self.mem.run()
        self.assertEqual(self.mem.details(), urls[1:] + urls[:1])
        self.assertNotIn("待下轮", self.mem.notes[-1])
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 7)
        self.assertEqual(len(self.mem.details()), 7)
        self.assertEqual(self.mem.calls.count(market.ROBOTS), 1)
        self.assertEqual(self.mem.calls.count(SAMPLES[CICC]["url"]), 3)
        old = [data(n, role="研究员") for n in range(1, 31)]
        self.mem.page(CICC, *old, data(40))
        self.mem.run()
        self.assertEqual(len(self.mem.details()), 7)

    def test_duplicate_employer_entry_prefers_project_and_survives_repost(self):
        project = data(1)
        summer = data(
            2,
            target=destination(CICC, 1)
            .replace("projectxq", "summerxq")
            .replace("jc=3", "jc=4"),
        )
        self.mem.page(CICC, summer, project)
        self.mem.run()
        self.mem.page(CICC, summer)
        self.mem.run()
        self.assertEqual(self.mem.details(), [market.BASE + project["path"]])
        self.assertEqual(len(self.mem.posts), 1)
        self.assertIn("合并 1", self.mem.notes[0])

    def test_conflicting_same_page_does_not_consume_detail_quota(self):
        a = data(1)
        b = data(2, path=a["path"])
        others = [data(n) for n in range(3, 7)]
        self.mem.page(CICC, a, b, *others)
        self.mem.run()
        self.assertEqual(self.mem.details(), [market.BASE + r["path"] for r in others])
        self.assertEqual(len(self.mem.posts), 4)
        self.assertIn("2 条", self.mem.issues[SAMPLES[CICC]["url"]])

    def test_ineligible_list_rows_never_read(self):
        rows = [
            data(1, role="投资研究员"),
            data(2, role="人力资源实习生"),
            data(3, updated="2026/07/01"),
            data(4, updated="2026/09/25"),
            data(5, target=destination(GUOSEN, 5)),
            data(6, target=destination(CICC, 6) + "&ref=x"),
            data(7, path="/job/not-a-uuid"),
            data(8, path="/api/job"),
            data(9, path="//example.invalid/job/" + uid(9)),
            data(10, role="实习生 已关闭 权益研究"),
        ]
        self.mem.page(CICC, *rows)
        self.mem.run()
        self.assertEqual(self.mem.calls, [market.ROBOTS, SAMPLES[CICC]["url"]])
        self.assertFalse(self.mem.posts)
        self.assertFalse(self.mem.seen)
        self.assertTrue(self.mem.issues)

    def test_detail_identity_and_body_must_match(self):
        row = data()
        invalid = [
            single(row, change={"hiringOrganization": {"name": GUOSEN}}),
            single(row, change={"title": "另一岗位的研究实习"}),
            single(row, change={"url": market.BASE + data(2)["path"]}),
            single(row, change={"identifier": {"value": uid(9)}}),
            single(row, change={"description": "另一份岗位的职责"}),
            single(
                row,
                change={
                    "jobLocation": {
                        "address": {"addressLocality": "邮箱 a@example.invalid"}
                    }
                },
            ),
            single(row, change={"datePosted": None}),
            single(row, change={"employmentType": None}),
            single(row, change={"datePosted": "2026-09-24T12:12:12"}),
            single(row, change={"@type": "Event"}),
            single(row, heading="别的岗位"),
            single(row, kind="aside"),
            single(row, cta=destination(CICC, 2)),
            single(row, cta=destination(GUOSEN, 1)),
            single(
                row, extra=f'<a href="{escape(row["original"])}">查看原帖并投递</a>'
            ),
            single(
                row, body="公司介绍：本公司专注于权益研究，长期跟踪上市公司的经营情况。"
            ),
            single(row, body="任职要求：能独立撰写行业研究报告，至少六个月。"),
            single(row, body="协助分析行业项目，投递邮箱 test@example.invalid。"),
            single(row, body="公开展示其余岗位，详情另行查看，暂时不提供职责。"),
        ]
        for n, html in enumerate(invalid):
            with self.subTest(n=n):
                mem = Memory()
                mem.page(CICC, row)
                mem.pages[market.BASE + row["path"]] = html
                mem.run()
                self.assertFalse(mem.posts)
                self.assertFalse(mem.seen)
                self.assertTrue(mem.issues)

    def test_age_and_internship_confirmed_by_detail(self):
        rows = [data(n) for n in range(4)]
        self.mem.page(CICC, *rows)
        for row, mutation in zip(
            rows,
            (
                {"datePosted": "2026-08-26"},
                {"datePosted": "2026-09-25"},
                {"employmentType": "FULL_TIME"},
                {"datePosted": "2026-09-02T16:00:00Z", "validThrough": "2026-08-01"},
            ),
            strict=True,
        ):
            self.mem.pages[market.BASE + row["path"]] = single(row, change=mutation)
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 1)
        self.assertIn("2026-09-03", self.mem.posts[0][0])
        self.mem.run()
        self.assertEqual(len(self.mem.details()), 4)
        self.mem.run(days=31)
        self.assertEqual(len(self.mem.posts), 2)
        self.assertIn("2026-08-26", self.mem.posts[-1][0])

    def test_explicit_closed_status_and_visible_deadline(self):
        rows = [data(n) for n in range(4)]
        self.mem.page(CICC, *rows)
        for row, tail in zip(
            rows,
            (
                "招聘已结束。",
                "申请截止日期：2026年9月23日。",
                "网申截止：2026-09-24。",
                "其他在招岗位：投递截止日期：2025-12-25。",
            ),
            strict=True,
        ):
            self.mem.pages[market.BASE + row["path"]] = single(row, body=DUTIES + tail)
        self.mem.run()
        self.assertEqual(
            [p[1] for p in self.mem.posts], [market.BASE + r["path"] for r in rows[2:]]
        )
        for text, *_ in self.mem.posts:
            self.assertNotRegex(text, "截止|其他在招岗位")
        self.assertFalse(self.mem.issues)

    def test_original_english_financial_duties(self):
        row = data(role="全球多资产交易实习生")
        self.mem.page(CICC, row)
        text = (
            "Track macroeconomic signals and weekly changes across Asian equity markets; "
            "Prepare reports on intraday activity and assist with sector research. "
            "Qualifications: Currently pursuing a master's degree in finance."
        )
        self.mem.pages[market.BASE + row["path"]] = single(row, body=text)
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 1)
        excerpt = self.mem.posts[0][0].split("岗位职责摘要：")[1].splitlines()[0]
        self.assertTrue(excerpt.startswith("Track macroeconomic signals"))
        self.assertTrue(text.startswith(excerpt.rstrip("…")))
        self.assertLessEqual(len(excerpt), 64)
        self.assertNotRegex(excerpt, "pursuing|master|Qualifications")

    def test_requirements_can_precede_research_in_same_paragraph(self):
        row = data(org=GUOSEN, role="研究岗实习生")
        self.mem.page(GUOSEN, row)
        body = (
            "1、本科或硕士在读。2、熟悉证券市场。3、良好的行业分析和表达能力。"
            "4、每周五天,连续实习六个月。1、使用多种研究工具,研究境内金融市场动态。"
            "2、研究人工智能的行业应用场景。3、遵守内部规章。"
        )
        self.mem.pages[market.BASE + row["path"]] = single(row, body=body)
        self.mem.run(GUOSEN)
        self.assertEqual(len(self.mem.posts), 1)
        text = self.mem.posts[0][0]
        self.assertIn("研究境内金融市场动态", text)
        self.assertIn("研究人工智能的行业应用场景", text)
        self.assertNotRegex(text, "能力|本科|熟悉|实习六个月|硕士|内部规章")

    def test_duties_with_heading_after_requirements_or_company_intro(self):
        rows = [data(n) for n in range(3)]
        self.mem.page(CICC, *rows)
        for row, body in zip(
            rows,
            (
                "公司介绍：本公司从事股票研究。岗位职责：协助撰写行业报告。任职要求：善于分析项目。",
                "岗位要求：大三大四优先。【工作内容】协助分析样例行业趋势，每周五天。",
                "连续实习六个月，协助团队跟踪债券市场动态。熟悉行业分析方法。",
            ),
            strict=True,
        ):
            self.mem.pages[market.BASE + row["path"]] = single(row, body=body)
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 3)
        for (text, *_), expected in zip(
            self.mem.posts,
            ("撰写行业报告", "分析样例行业趋势", "跟踪债券市场动态"),
            strict=True,
        ):
            self.assertIn(expected, text)
            self.assertNotRegex(text, "本公司|大三|优先|每周|实习六个月|熟悉|任职|善于")

    def test_empty_responsibility_is_not_a_skill(self):
        rows = [data(n) for n in range(4)]
        self.mem.page(CICC, *rows)
        for row, body in zip(
            rows,
            (
                "具备良好的研究分析、表达和团队协作能力。",
                "良好的研究分析、沟通和团队合作能力。每周四天。",
                "Strong market research skills. Proficient with financial datasets.",
                "本公司提供行业分析和市场调研服务。相关岗位：参与个股研究。",
            ),
            strict=True,
        ):
            self.mem.pages[market.BASE + row["path"]] = single(row, body=body)
        self.mem.run()
        self.assertFalse(self.mem.posts)
        self.assertEqual(len(self.mem.issues), 4)
        for message in self.mem.issues.values():
            self.assertIn("实习职责", message)

    def test_one_failed_job_does_not_block_other_rows(self):
        a, b, c = data(1), data(2), data(3)
        self.mem.page(CICC, a, b, c)
        self.mem.pages[market.BASE + a["path"]] = HTTPError("", 404, "", {}, None)
        self.mem.pages[market.BASE + b["path"]] = single(b, heading="其他岗位")
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 1)
        self.assertEqual(len(self.mem.issues), 2)
        self.assertEqual(len(self.mem.seen), 1)
        self.assertIn("HTTP 404", self.mem.issues[market.BASE + a["path"]])
        self.assertIn("标题", self.mem.issues[market.BASE + b["path"]])
        self.mem.page(CICC, a, b, c)
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 3)
        self.assertEqual(len(self.mem.details()), 5)
        self.assertFalse(self.mem.issues)

    def test_save_failure_is_not_remembered(self):
        a, b = data(1), data(2)
        self.mem.page(CICC, a, b)

        def save(raw, url, why):
            if url.endswith(a["path"]):
                raise RuntimeError("private failure message")
            return self.mem.save(raw, url, why)

        self.mem.run(save=save)
        self.assertEqual(len(self.mem.posts), 1)
        self.assertEqual(len(self.mem.seen), 1)
        self.assertNotIn("private", str(self.mem.issues))
        self.assertIn("本地入库", self.mem.issues[market.BASE + a["path"]])
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 2)

    def test_history_failure_skips_only_one_job_without_request(self):
        self.mem.page(CICC, data(1), data(2))
        mark = self.mem.mark
        token = "如约见:" + market.key(market.canonical(destination(CICC, 1)))

        def read(k, v=None):
            if k == token:
                raise OSError("private history failure")
            return mark(k, v)

        with patch.object(self.mem, "mark", side_effect=read):
            self.mem.run()
        self.assertEqual(self.mem.details(), [market.BASE + data(2)["path"]])
        self.assertNotIn("private", str(self.mem.issues))
        self.assertIn("历史读取失败", str(self.mem.issues))
        self.mem.run()
        self.assertEqual(len(self.mem.posts), 2)
        self.assertFalse(self.mem.issues)

    def test_source_router_uses_only_fixed_transport(self):
        import sources

        self.mem.page(CICC, data(1))

        def read(url, *, fixed=False):
            self.assertTrue(fixed)
            self.assertTrue(market.allowed_url(url))
            return self.mem.fetch(url).encode("utf-8")

        with (
            patch.object(market, "_GATE", self.mem.gate),
            patch.object(sources, "now") as stamp,
            patch.object(sources, "fetch_once", side_effect=read),
            patch("socket.getaddrinfo", side_effect=AssertionError("不允许联网")),
        ):
            stamp.return_value.date.return_value = TODAY
            for _ in range(2):
                sources.online(
                    SAMPLES[CICC],
                    21,
                    self.mem.mark,
                    self.mem.save,
                    self.mem.notes.append,
                    self.mem.issue,
                )
        self.assertEqual(
            self.mem.calls,
            [
                market.ROBOTS,
                SAMPLES[CICC]["url"],
                market.BASE + data(1)["path"],
                SAMPLES[CICC]["url"],
            ],
        )
        self.assertEqual(len(self.mem.posts), 1)
        self.assertFalse(self.mem.issues)

    def test_robots_failure_stops_all_requests(self):
        for rule in (
            "",
            "<html>login</html>",
            "User-agent: *\nDisallow: /",
            RULES + "Disallow: /company/*\n",
            RULES + "Crawl-delay: 100\n",
            HTTPError("", 403, "", {}, None),
            OSError("network unavailable"),
        ):
            with self.subTest(rule=repr(rule)):
                mem = Memory()
                mem.pages[market.ROBOTS] = rule
                with self.assertRaises(ValueError):
                    mem.run()
                self.assertEqual(mem.calls, [market.ROBOTS])
                self.assertFalse(mem.posts)

    def test_robots_disallow_details_even_after_allow_root(self):
        for group in ("", "User-agent: InternDesk\n"):
            mem = Memory()
            mem.pages[market.ROBOTS] = RULES + group + "Disallow: /job/\n"
            mem.page(CICC, data())
            mem.run()
            self.assertFalse(mem.details())
            self.assertTrue(mem.issues)
            self.assertFalse(mem.seen)

    def test_crawl_delay_and_hourly_policy_recheck(self):
        self.mem.pages[market.ROBOTS] = RULES + "Crawl-delay: 3\nRequest-rate: 1/5\n"
        self.mem.page(CICC, data())
        self.mem.run()
        self.assertEqual(self.mem.at, [0, 5, 10])
        self.mem.advance(3601)
        self.mem.pages[market.ROBOTS] = "User-agent: *\nDisallow: /"
        with self.assertRaises(ValueError):
            self.mem.run()
        self.assertEqual(self.mem.calls[-1], market.ROBOTS)
        self.assertEqual(len(self.mem.details()), 1)

    def test_limits_and_challenges_block_every_company(self):
        row = data(2)
        for error in (
            HTTPError("", 403, "", {}, None),
            HTTPError("", 429, "", {"Retry-After": "7200"}, None),
            "<html><h1>安全验证</h1></html>",
        ):
            with self.subTest(error=str(error)):
                mem = Memory()
                mem.page(CICC, data(1), row, data(3))
                mem.pages[market.BASE + row["path"]] = error
                mem.run()
                self.assertEqual(len(mem.posts), 1)
                self.assertEqual(len(mem.details()), 2)
                self.assertTrue(mem.issues)
                other = data(7, FUND)
                mem.page(FUND, other)
                before = len(mem.calls)
                with self.assertRaisesRegex(ValueError, "退避"):
                    mem.run(FUND)
                self.assertEqual(before, len(mem.calls))
                mem.advance(3601)
                if isinstance(error, HTTPError) and error.code == 429:
                    with self.assertRaisesRegex(ValueError, "退避"):
                        mem.run(FUND)
                    mem.advance(3601)
                mem.run(FUND)
                self.assertEqual(len(mem.posts), 2)

    def test_structure_loss_is_reported(self):
        self.mem.pages[SAMPLES[CICC]["url"]] = "<h1>招聘信息</h1>无列表"
        with self.assertRaisesRegex(ValueError, "页面结构"):
            self.mem.run()
        self.assertFalse(self.mem.posts)


if __name__ == "__main__":
    unittest.main()
