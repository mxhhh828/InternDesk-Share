"""用精简自建 HTML 验证官网适配器，不需要联网。"""

import json
from datetime import date
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock

from bs4 import BeautifulSoup

import company_sites as sites
import letters
import listing_cards
import opportunity
import sources
import triage
from desk import source_config


class OfficialPages(TestCase):
    def setUp(self):
        self.c = json.loads(
            (Path(__file__).parent / "sample.json").read_text(encoding="utf8")
        )
        self.today = date(2026, 12, 26)

    def test_simpleway_compares_templates_and_excludes_footer(self):
        import materials

        data = """<article class="cn-body"><p>招聘经理 full@company.local</p>
        <p>实习生招聘要求</p><p>招聘岗位：研究助理实习生</p>
        <p>行业专题研究和新股研究</p>
        <p>请将中英文简历和成绩单以附件形式发送到 hr@simplewayrm.com</p>
        <p>主题：研究助理实习-姓名-学校-专业-年级和毕业时间</p></article>
        <footer>investor@company.local</footer>"""

        def fetch(html):
            return list(sites.simpleway(BeautifulSoup(html, "html.parser")))

        [(raw, link, reason)] = fetch(data)
        self.assertNotIn("@company.local", raw)
        self.assertEqual(
            {x["kind"] for x in materials.requirements(raw)}, {"english", "grades"}
        )
        item = letters.analyze(raw, source_config(self.c, link), self.today, reason)
        self.assertEqual(item["state"], "待勘误")
        self.assertTrue(item["subject"].endswith("-大二2030"))
        self.assertTrue(item["filename"].endswith("-大二-2030.pdf"))
        for bad in (
            "admin@company.local",
            "hr@simplewayrm.com 或 investor@simplewayrm.com",
        ):
            with self.assertRaises(ValueError):
                fetch(data.replace("hr@simplewayrm.com", bad))

    def test_sinovation_only_intern(self):
        data = """<section class="s-kit-collapse-item">
        <div class="s-kit-collapse-header">投资实习生</div>
        <p>职位描述</p><p>研究行业格局、参与项目调研。</p>
        <p>简历请投递 test@chuangxin.com</p></section>
        <section class="s-kit-collapse-item"><h3 class="s-kit-collapse-header">投资经理</h3>
        <p>正式岗位 full@company.local</p></section>
        <footer>公关邮箱 media@company.local</footer>"""
        read = lambda raw: list(sites.sinovation(BeautifulSoup(raw, "html.parser")))
        [(raw, link, flag)] = read(data)
        self.assertEqual(link, sites.SINOVATION)
        self.assertEqual(flag, sites.NO_DATE)
        self.assertNotIn("company.local", raw)
        self.assertIn("投资实习生", raw)
        for bad in ("test@company.local", "test@chuangxin.com, second@chuangxin.com"):
            with self.assertRaises(ValueError):
                read(data.replace("test@chuangxin.com", bad))

    def test_template_does_not_grant_other_addresses(self):
        from urllib.parse import urlencode

        read = lambda args: list(
            sites.cmventure(
                BeautifulSoup(
                    """<div class="careers-apply"><p>请附简历与求职信至 test@cmventure.net</p></div>
        <div class="jobs-list"><details class="job"><summary><h3>遨问创投 投资实习生</h3></summary>
        <p>地点 上海 你将负责 调研技术及市场，整理资料，撰写分析报告。</p>
        <a class="job-email" href="mailto:test@cmventure.net?"""
                    + urlencode(args)
                    + """">申请</a></details></div>""",
                    "html.parser",
                )
            )
        )
        data = dict(
            subject="Application — Investment Intern",
            body="Role: Investment Intern\nName:\nPhone:\nLinkedIn / portfolio (optional):\nWhy I am interested in this role:\nRelevant experience:\nPast work example (attachment or link):",
        )
        [(raw, link, flag)] = read(data)
        self.assertEqual(link, sites.CMVENTURE)
        j = letters.analyze(raw, source_config(self.c, link), self.today, flag)
        self.assertEqual(j["state"], "待勘误")
        self.assertEqual(j["subject"], data["subject"])
        self.assertIn("待填作品链接或附件名", j["body"])
        for bad in (
            dict(cc="elsewhere@company.local"),
            dict(subject="other"),
            dict(body="changed"),
        ):
            with self.assertRaises(ValueError):
                read(dict(data, **bad))

    def test_listing_is_only_a_shortcut(self):
        template = """<a href="/jobs/j_newtest" class="job-result-row"><div class="job-result-row__body">
        <h2>华源证券</h2><div class="job-result-row__meta"><span>自营二级买方实习生</span><span>每周3天</span><span>实习津贴</span></div>
        <time datetime="2026-12-25T17:30:00Z">昨天</time></div></a>"""
        read = lambda markup: listing_cards.read_card(
            BeautifulSoup(markup, "html.parser").a, self.today, listing_cards.MATCH
        )
        raw, link, flag = read(template)
        self.assertTrue(listing_cards.is_summary(link))
        self.assertIn("2026-12-26", raw)
        self.assertNotIn("工作地点", raw)
        self.assertIn("列表线索", flag)
        call = Mock()
        kv = {"dummy": 1}

        def store(k, v=None):
            if v:
                kv[k] = v
            return kv.get(k)

        for _ in range(2):
            listing_cards.collect({}, template, self.today, call, Mock(), store, Mock())
        call.assert_called_once()
        for old, new in (
            ("12-25", "11-25"),
            ("华源证券", "美团证券"),
            ("华源证券", "美团"),
            ("实习生", "总监"),
        ):
            self.assertIsNone(read(template.replace(old, new)))
        for old, new in (
            ("/jobs/", "//other.local/jobs/"),
            ("实习津贴", "service@company.local"),
        ):
            with self.assertRaises(ValueError):
                read(template.replace(old, new))

    def test_research_sectors_and_dealing(self):
        for role, expected in [
            (
                "中庚基金 · 机械行业研究日常实习生",
                ("行业研究", "买方", "二级市场", "公募基金"),
            ),
            (
                "某大型券商 · FICC固定收益销售部实习生",
                ("机构与销售", "卖方", "二级市场", "证券公司"),
            ),
            (
                "华源证券 · 自营二级买方实习生",
                ("投资研究", "买方", "二级市场", "证券公司"),
            ),
            (
                "国泰海通开元投资 · 投资经理实习生",
                ("股权与创投", "买方", "一级市场", "股权与创投机构"),
            ),
        ]:
            m = opportunity.classify(
                role,
                role
                + "\n公司名称："
                + role.split(" · ")[0]
                + "\n工作地点：北京 / 上海",
            )
            self.assertEqual(
                (m["track"], m["side"], m["market"], m["org"]), expected, role
            )
            self.assertEqual(m["city"], ["北京", "上海"])

    def test_ginton_only_uses_named_intern_title_and_recruitment_email(self):
        markup = """<div class=contact>简历发送至 test@jindingcapital.com.cn 请将【邮件主题】及【简历附件名称】设置为 “应聘岗位名称+姓名”</div>
        <div class=content_list>
        <div class=item_block><div class=header><p class=title>科技投资总监</p></div></div>
        <div class=item_block><div class=header><p class=title>投研实习生</p><p class=location>上海</p></div>
        <div class=content>岗位职责 研究科技和消费市场，拆分商业模式，跟踪市场规模与竞争格局，参加访谈。有行业研究、咨询、事务所实习经历优先。良好中英文读写能力。</div></div></div>
        <footer>品牌咨询 footer@company.local</footer>"""

        def read(data):
            return list(sites.ginton(BeautifulSoup(data, "html.parser")))

        [(raw, url, why)] = read(markup)
        j = letters.analyze(raw, self.c, self.today, why)
        self.assertNotIn("footer", raw)
        self.assertEqual(j["addr"], "test@jindingcapital.com.cn")
        self.assertEqual(j["subject"], "投研实习生+测试人")
        self.assertEqual(j["filename"], j["subject"] + ".pdf")
        self.assertEqual(j["reason"], sites.NO_DATE)
        self.assertEqual(j["state"], "待勘误")
        for bad in (
            markup.replace("jindingcapital.com.cn", "other.local"),
            markup.replace("+姓名", "+学校"),
            markup.replace("岗位职责", "岗位职责 other@company.local"),
        ):
            with self.assertRaises(ValueError):
                read(bad)
        for suffix in (
            "咨询邮箱",
            "中英文简历请附上",
            "中英文各一份",
            "请将简历发往咨询地址",
        ):
            item = letters.analyze(raw + "\n" + suffix, self.c, self.today, why)
            self.assertNotEqual(item["reason"], sites.NO_DATE)

    def test_gortune_mailto_and_visible_match(self):
        item = """<div class='u-item teaser'><div class=u-buttom><div class=u-td>投研助理实习生</div><div>广州</div></div>
        <div class=u-sub>岗位职责：负责重点公司对标、行业资料收集整理和估值数据核查，协助研究员完成研究项目，核对底稿。
        <a href='mailto:hr@gortune.com'>投递简历</a>投递邮箱：hr@gortune.com</div></div>"""
        [(raw, url, why)] = list(
            sites.gortune(
                BeautifulSoup(
                    item + item.replace("投研助理实习生", "投资总监"), "html.parser"
                )
            )
        )
        j = letters.analyze(raw, self.c, self.today, why)
        self.assertGreaterEqual(j["score"], 100)
        self.assertEqual(j["addr"], "hr@gortune.com")
        for bad in [
            item.replace("mailto:hr", "mailto:wrong"),
            item.replace("gortune.com", "bad.local"),
        ]:
            with self.assertRaises(ValueError):
                list(sites.gortune(BeautifulSoup(bad, "html.parser")))

    def test_seastar_table_distinguishes_job_kind(self):
        item = """<tr class=table-item><td>基金经理助理</td><td>研究部</td><td>实习留用</td><td>上海市</td></tr>
        <tr><td><div class=job-box>基金经理助理 岗位职责 分析上市公司公告与财务数据，根据访谈内容拆分业务驱动因素，定期更新行业数据库和财务估值模型。
        请将简历投递至公司专用邮箱 jobs@seastarasset.com</div></td></tr>"""
        [(raw, url, why)] = list(
            sites.seastar(
                BeautifulSoup(item + item.replace("实习留用", "社招"), "html.parser")
            )
        )
        j = letters.analyze(raw, self.c, self.today, why)
        self.assertGreaterEqual(j["score"], 100)
        self.assertEqual(j["addr"], "jobs@seastarasset.com")
        self.assertIn("研究部", j["role"])
        with self.assertRaises(ValueError):
            list(
                sites.seastar(
                    BeautifulSoup(
                        item.replace("基金经理助理", "股票研究员", 1), "html.parser"
                    )
                )
            )

    def test_hongtai_follows_one_official_link_and_only_daily_internships(self):
        landing = (
            '<a href="/news/93.html">【校园招聘】</a><a href="/news/12.html">其他</a>'
        )
        article = """<div class=wenben><p>二、社会招聘</p><p>（一）经理</p><p>请投递至 social@apluscap.com</p>
        <p>三、日常实习</p><p>（一）研究院-实习生</p>
        <p>岗位职责：参与产业研究和一级市场项目分析，搜集市场数据，梳理行业发展和竞品，核对调研材料。</p>
        <p>请投递至 intern@apluscap.com，邮件主题及简历命名：研究院实习+姓名+学校+专业+毕业时间+工作地点+每周可实习天数。</p>
        <p>四、品牌推广</p><p>请投递至 pr@apluscap.com</p></div>"""
        get = Mock(return_value=article)
        [(raw, url, why)] = list(
            sites.hongtai(BeautifulSoup(landing, "html.parser"), get)
        )
        get.assert_called_once_with("https://www.apluscap.com/news/93.html")
        self.assertNotIn("social@", raw)
        self.assertNotIn("pr@", raw)
        j = letters.analyze(raw, self.c, self.today, why)
        self.assertEqual(j["state"], "待勘误")
        self.assertEqual(j["addr"], "intern@apluscap.com")
        self.assertGreaterEqual(j["score"], 100)
        self.assertEqual(j["subject"].count("待填"), 2)
        self.assertEqual(j["filename"], j["subject"] + ".pdf")
        self.assertNotIn(
            "待填",
            letters.analyze(
                raw, {**self.c, "城市": "北京", "每周": "4天"}, self.today, why
            )["subject"],
        )
        for bad in (
            landing.replace("/news/93", "//unknown.local/93"),
            landing + landing.replace("93", "94"),
        ):
            with self.assertRaises(ValueError):
                list(sites.hongtai(BeautifulSoup(bad, "html.parser"), get))
        get.assert_called_once()

    def test_mcg_job_strips_complaints_and_holds_materials(self):
        markup = """<div class=main-content><h2 class=main-title>望华春季实习招聘</h2>简介 职位名称 咨询实习生 工作地点 北京
        职位描述 辅助咨询项目研究工作，核实行业数据、梳理访谈纪要、分析企业价值，协助准备交易文件，跟踪不同市场的交易流程。
        请将 中英文简历 附证件照以PDF格式发至jobs@bmcg.com.cn，邮件标题请注明 学校+姓名；或者，网申。
        声明：举报邮箱 alert@bmcg.com.cn</div>"""
        [(raw, url, why)] = list(sites.mcg(BeautifulSoup(markup, "html.parser")))
        self.assertNotIn("alert@", raw)
        j = letters.analyze(raw, self.c, self.today, why)
        self.assertEqual(j["state"], "待勘误")
        self.assertEqual(j["subject"], "测试大学+测试人")
        self.assertEqual(j["addr"], "jobs@bmcg.com.cn")
        self.assertIn("证件照", j["reason"])

    def test_goku_only_apply_button_and_internship(self):
        button = '<a class="btn" href="mailto:intern@gokudata.com">投递简历</a>'
        row = """<div class="item" id="item7"><div class="d1"><h3 class="pt">校招 - 量化数据研究实习生</h3></div>
        <div class="d2"><div class="html">岗位职责：追踪并清洗各类高频数据，研究数据质量及校验方法，评估一组候选因子的样本外表现。任职要求：有金融数据经验。</div>
        <div class="topic">点击上方投递简历按钮 邮件主题：职位名称+中文姓名+简历来源+学校+专业</div></div></div>"""
        markup = f'<div id="section2">{button}<div class="scroll_box">{row}{row.replace("校招", "社招")}</div></div><footer>客服 team@service.local</footer>'

        def extract(text):
            return list(sites.goku(BeautifulSoup(text, "html.parser")))

        [(raw, url, why)] = extract(markup)
        self.assertEqual(url, sites.GOKU + "#item7")
        j = letters.analyze(raw, source_config(self.c, url), self.today, why)
        self.assertGreaterEqual(j["score"], 100)
        self.assertEqual(j["addr"], "intern@gokudata.com")
        self.assertEqual(
            j["subject"], "量化数据研究实习生+测试人+念空科技官网+测试大学+统计学"
        )
        self.assertEqual(j["state"], "待勘误")
        for bad in [
            markup.replace(button, button * 2),
            markup.replace("gokudata.com", "test.local"),
            markup.replace("投递简历", "咨询"),
            markup.replace("岗位职责：", "岗位职责：note@dept.local "),
        ]:
            with self.assertRaises(ValueError):
                extract(bad)

    def test_sourcecode_ignores_footer_and_names_source(self):
        example = """<div>外部通知 hello@company.local</div><div class="ae-article-inner">
        <h3 class="ae-element-custom-field">AI投资岗/实习生</h3>
        <p>跟踪新兴行业和上市公司的经营数据，搜集投资案例，参与企业调研及访谈，梳理交易历史与行业经营情况。</p>
        <p>工作地点：北京</p>
        <p>投递简历：<b>apply@sourcecodecap.com</b> 邮件标题：投资实习申请+姓名+目前学校+实习期及开始实习日期+获取信息渠道</p>
        </div><div>投诉邮箱 help@company.local</div>"""
        [(raw, url, why)] = list(
            sites.sourcecode(BeautifulSoup(example, "html.parser"))
        )
        j = letters.analyze(raw, source_config(self.c, url), self.today, why)
        self.assertGreaterEqual(j["score"], 100)
        self.assertEqual(j["addr"], "apply@sourcecodecap.com")
        self.assertEqual(
            j["subject"],
            "投资实习申请+测试人+测试大学+3~6个月、一月中下旬+源码资本官网",
        )
        self.assertEqual(j["state"], "待勘误")
        with self.assertRaises(ValueError):
            list(
                sites.sourcecode(
                    BeautifulSoup(
                        example.replace("投递简历", "联系邮箱"), "html.parser"
                    )
                )
            )
        with self.assertRaises(ValueError):
            list(
                sites.sourcecode(
                    BeautifulSoup(
                        example.replace("sourcecodecap.com", "company.local"),
                        "html.parser",
                    )
                )
            )

    def test_jiuming_roles(self):
        common = "工作地点：上海 工作职责：归纳财报、追踪行业和整理经营数据，并核对关键指标。职位要求：逻辑清晰，愿意长期学习。"
        html = f"""<div class="info-text siteText">
        实习岗位1：研究岗 {common} 实习岗位2：数据工程师实习生 {common}
        有意者请将个人简历等资料发送至apply@jiumingfunds.com，邮件主题请注明“应聘岗位+学校+专业+年级+姓名”。</div>
        <footer>联系邮箱 service@company.local</footer>"""
        posts = list(sites.jiuming(BeautifulSoup(html, "html.parser")))
        self.assertEqual(len(posts), 2)
        parsed = [letters.analyze(s, self.c, self.today, r) for s, _, r in posts]
        self.assertGreater(parsed[0]["score"], parsed[1]["score"])
        self.assertEqual(parsed[0]["subject"], "研究岗+测试大学+统计学+大二+测试人")
        self.assertTrue(
            all(
                j["addr"] == "apply@jiumingfunds.com" and j["state"] == "待勘误"
                for j in parsed
            )
        )
        self.assertNotIn("数据工程师", parsed[0]["raw"])
        for bad in [
            html.replace("有意者", "咨询时"),
            html.replace("工作地点", "办公区域", 1),
            html.replace("@jiumingfunds.com", "@example.com"),
        ]:
            with self.assertRaises(ValueError):
                list(sites.jiuming(BeautifulSoup(bad, "html.parser")))

    def test_hust_only_internship_rows(self):
        html = """<div class="content"><div class="txt"><p>招聘实习生、社招生各若干名，提供专业岗位培训，实习人员参与投资研究并分析财务报表。</p>
        <p>简历投递邮箱：hr@company.local</p>
        <table><tr><td>需求岗位</td><td>人数</td></tr><tr><td>副总裁</td><td>1</td></tr>
        <tr><td>投研实习生</td><td>1</td></tr></table></div></div>
        <footer>联系邮箱 career@university.local</footer>"""
        title = "示例资本有限责任公司 校园招聘公告"
        [(name, data)] = sources.hust_posts(title, html, "https://job.hust.edu.cn/")
        self.assertEqual(name, "示例资本 · 投研实习生")
        self.assertIn("hr@company.local", data)
        self.assertNotIn("副总裁", data)
        self.assertNotIn("career@", data)
        with self.assertRaises(ValueError):
            sources.hust_posts(
                title,
                html.replace("投研实习生", "投研专员"),
                "https://job.hust.edu.cn/",
            )

    def test_hongde_only_intern_and_specific_format(self):
        def table(role, valid="长期有效", mail="hr@hongdefund.com"):
            return f"""<table class="details-table">
            <tr><td>职位名称</td><td>{role}</td><td>工作地点</td><td>北京</td><td>有效期至</td><td>{valid}</td></tr>
            <tr><td>主要职责</td><td>面试预约与面试接待</td></tr><tr><td>应聘要求</td><td>研一优先</td></tr>
            <tr><td>应聘方式</td><td>请将邮件及简历标题以"姓名-学校-应聘岗位名称"命名发至{mail}</td></tr></table>"""

        doc = BeautifulSoup(
            table("正式研究员")
            + table("人力资源招聘岗(实习生)")
            + table("往期岗位实习生", "2025-5-2")
            + table("其他实习生", "2027-1-15", "alt@company.local")
            + "<footer>service@company.local</footer>",
            "html.parser",
        )
        rows = list(sites.hongde(doc, self.today))
        self.assertEqual(len(rows), 2)
        a = letters.analyze(rows[0][0], self.c, self.today, rows[0][2])
        self.assertEqual(a["subject"], "测试人-测试大学-人力资源招聘岗(实习生)")
        self.assertEqual(a["filename"], a["subject"] + ".pdf")
        self.assertIn("预约面试", a["body"])
        self.assertEqual(a["state"], "待发")
        self.assertEqual(a["addr"], "hr@hongdefund.com")
        b = letters.analyze(rows[1][0], self.c, self.today, rows[1][2])
        self.assertEqual(b["due"], "2027-01-15")
        self.assertEqual(b["state"], "待勘误")

    def test_sqhy_shared_contact_and_recheck(self):
        chunk = '<div class="item"><div class="th">%s</div><div class="td">岗位说明：配合开展个股研究，整理公开信息并研究可转债相关策略。要求研究生及以上。</div></div>'
        body = (
            '<div class="jobContent">'
            + "".join(chunk % x for x in ("行业研究实习生", "财务会计实习生", "研究员"))
            + '</div><div class="join-info">简历邮箱：apply@company.local</div><div>investor@company.local</div>'
        )
        src = {"mode": "官网", "url": sites.SQHY, "trusted": True}
        seen_map = {}

        def seen(k, v=None):
            if v:
                seen_map[k] = v
            return seen_map.get(k)

        saved = []
        for _ in range(2):
            sites.collect(
                src,
                body,
                self.today,
                lambda *a: saved.append(a),
                Mock(),
                seen,
                Mock(),
                Mock(),
            )
        self.assertEqual(len(saved), 2)
        self.assertEqual(saved[0][2], sites.NO_DATE)
        first = letters.analyze(saved[0][0], self.c, self.today, saved[0][2])
        self.assertIn("转债条款", first["body"])
        self.assertGreaterEqual(first["score"], 100)
        self.assertEqual(first["state"], "待勘误")
        self.assertNotIn("investor@", first["raw"])
        with self.assertRaises(ValueError):
            list(
                sites.sqhy(
                    BeautifulSoup(body.replace("简历邮箱", "咨询邮箱"), "html.parser")
                )
            )

    def test_mycapital_expected_location(self):
        title = "<div><div>量化研究实习生</div><div>上海</div></div>"
        note = "<div><p>发送简历至邮箱 apply@company.local</p><div><span>邮件主题请注明：</span><span>岗位名称-姓名-院校-毕业时间-期望工作地点</span></div></div>"
        items = list(
            sites.mycapital(
                BeautifulSoup(
                    title + title + title.replace("上海", "北京") + note + note,
                    "html.parser",
                )
            )
        )
        self.assertEqual(len(items), 1)
        self.assertIn("上海、北京", items[0][0])
        a = letters.analyze(items[0][0], self.c, self.today, items[0][2])
        self.assertIn("缺少城市", a["reason"])
        self.assertTrue(a["subject"].endswith("-待填"))
        b = letters.analyze(
            items[0][0], dict(self.c, 城市="上海"), self.today, items[0][2]
        )
        self.assertEqual(b["subject"], "量化研究实习生-测试人-测试大学-2030年毕业-上海")

    def test_axq_no_help_desk_application(self):
        row = '<a class="job-row__link" href="/careers/123456.html"><span class="job-row__title">量化研究实习生</span></a>'
        page = (
            '<header class="job__header"><h1>量化研究实习生</h1></header><div class="job__description">'
            + "岗位职责与研究课题，数据处理。" * 5
            + "</div><div>help@company.local</div>"
        )
        issue = Mock()
        jobs = list(sites.axq(BeautifulSoup(row, "html.parser"), lambda u: page, issue))
        self.assertNotIn("@", jobs[0][0])
        item = letters.analyze(jobs[0][0], self.c, self.today, jobs[0][2])
        self.assertEqual(triage.lane(item, self.today), "需要网申")
        self.assertIn(
            "https://www.axqcap.cn/careers/123456.html", triage.links(item["raw"])
        )
        with self.assertRaises(ValueError):
            list(
                sites.axq(
                    BeautifulSoup(
                        row.replace("/careers/", "https://example.org/"), "html.parser"
                    ),
                    Mock(),
                    Mock(),
                )
            )
        retry = list(
            sites.axq(
                BeautifulSoup(row, "html.parser"), Mock(side_effect=TimeoutError), issue
            )
        )
        self.assertEqual(retry[0][2], sites.WEB_ONLY)
        self.assertIn("未读取完整", retry[0][0])
