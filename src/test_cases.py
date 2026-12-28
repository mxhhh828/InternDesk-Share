import json
import tempfile
import unittest
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

import letters
import post
import sources
from desk import BASE, Desk, config, in_window
from selftest import JD, FakeSMTP, Inbox


class Rules(unittest.TestCase):
    def setUp(self):
        self.c = config(BASE)
        self.c.update(
            {
                "姓名": "测试人",
                "学校": "测试学校",
                "邮箱": "user@163.com",
                "电话": "000",
                "接收通知": "assistant@company.local",
                "助理日报时刻": "",
                "自动投递": True,
                "来源": [],
                "允许自动投递域名": ["company.local"],
                "群聊导出目录": "",
                "微信通知名单": [],
                "补充放行规则": [],
                "独立群窗口": False,
                "独立群窗口名单": [],
                "信任补充目录": True,
                "发送时刻": ["09:00", "14:05"],
                "休息日": [],
                "补班日": [],
                "有效至": "2027-01-31",
                "单日上限": 30,
            }
        )
        self.t = datetime(2027, 1, 4, 9, 0, tzinfo=sources.CN)
        self.dt = patch("desk.now", return_value=self.t)
        self.clock = self.dt.start()
        self.addCleanup(self.dt.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.save()
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nTEST\n%%EOF")
        self.d = Desk(self.root)
        self.addCleanup(self.d.close)
        self.out = FakeSMTP()
        self.d.value("hist", self.t.timestamp())

    def save(self):
        (self.root / "设置.json").write_text(json.dumps(self.c), encoding="utf8")

    def read(self, k="state", n=1):
        return self.d.q("select " + k + " from jobs where id=?", (n,)).fetchone()[0]

    def send(self):
        self.d.send(self.c, self.out)

    def analyze(self, raw):
        return letters.analyze(raw, self.c, self.t.date())

    def test_group_reader(self):
        import windows_io

        title = "模拟投研组"
        for bad in (
            ["微信"],
            ["WeChat"],
            ["\n"],
            ["x", "x"],
            [""],
            ["a" * 101],
            list(map(str, range(13))),
        ):
            with self.assertRaises(ValueError):
                windows_io.check_group_names(bad)
        with (
            patch("windows_io.Path.is_file", return_value=True),
            patch("windows_io.subprocess.run") as run,
        ):
            run.return_value.stdout = json.dumps(
                [
                    {
                        "title": title,
                        "status": "ok",
                        "messages": [JD, JD, "明天中午一起出去吃饭吧"],
                    }
                ]
            )
            self.assertEqual(
                windows_io.visible_groups([title]), ([(title, JD)], {title: ""})
            )
            self.assertEqual(json.loads(run.call_args.kwargs["input"]), [title])
            self.assertFalse(run.call_args.kwargs.get("shell"))
            for outcome in (
                "changed",
                "ambiguous",
                "minimized",
                "not_open",
                "unsupported",
                "no_text",
                "name",
                "other",
            ):
                run.return_value.stdout = json.dumps(
                    [{"title": title, "status": outcome, "messages": [JD]}]
                )
                pairs, errors = windows_io.visible_groups([title])
                self.assertFalse(pairs)
                self.assertTrue(errors[title])
            run.return_value.stdout = json.dumps(
                [{"title": "模拟其他组", "status": "ok", "messages": [JD]}]
            )
            with self.assertRaises(ValueError):
                windows_io.visible_groups([title])

    def test_group_collector(self):
        title = "模拟投研组"
        self.c["独立群窗口名单"] = [title]
        self.c["微信通知名单"] = [title]
        self.c["读取系统通知"] = False
        with (
            patch("windows_io.notices") as notices,
            patch("windows_io.visible_groups") as view,
        ):
            self.d.chats(self.c)
            view.assert_not_called()
            self.c["独立群窗口"] = True
            view.return_value = ([], {title: "已最小化"})
            self.d.chats(self.c)
            self.assertTrue(self.d.q("select 1 from issues").fetchone())
            view.return_value = ([(title, JD)], {title: ""})
            self.d.chats(self.c)
            self.d.chats(self.c)
            self.assertFalse(self.d.q("select 1 from issues").fetchone())
            self.assertEqual(self.read(), "待勘误")
            self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 1)
            notices.assert_not_called()
            self.send()
            self.assertFalse(self.out.letters)

    def trusted_setup(self):
        group = "授权实习组"
        self.c.update(
            {
                "独立群窗口": True,
                "独立群窗口名单": [group],
                "补充放行规则": [["群窗口", group, "华泰证券", "verified@hr.local"]],
            }
        )
        self.save()
        text = (
            JD.replace("sandbox@company.local", "verified@hr.local").replace(
                "协助研究员", "岗位职责：协助研究员"
            )
            + "\n投递截止时间：2027年1月12日"
        )
        return text, group

    def test_only_verified_text_is_routed(self):
        import trusted_routes

        text, group = self.trusted_setup()
        self.d.add(text, "微信通知 · " + group, "通知可能截断，请核对原文")
        self.assertEqual(self.read(), "待勘误")
        with patch(
            "windows_io.visible_groups", return_value=([(group, text)], {group: ""})
        ):
            self.d.chats(self.c)
        self.assertEqual(self.read(), "待发", self.read("reason"))
        self.assertEqual(self.read("reason"), trusted_routes.APPROVED)
        self.send()
        self.assertEqual([m["To"] for m in self.out.letters], ["verified@hr.local"])

    def test_route_removed_between_collect_and_send(self):
        raw, group = self.trusted_setup()
        with patch(
            "windows_io.visible_groups", return_value=([(group, raw)], {group: ""})
        ):
            self.d.chats(self.c)
        self.assertEqual(self.read(), "待发")
        self.c["补充放行规则"] = []
        self.save()
        self.send()
        self.assertEqual(self.read(), "待勘误")
        self.assertFalse(self.out.letters)
        self.assertIn("已移除", self.read("reason"))

    def test_route_disallows_other_company_or_special_material(self):
        import trusted_routes

        text, group = self.trusted_setup()
        for raw in (
            text + "…",
            text.replace("华泰证券", "平安证券"),
            text.replace("2027年", ""),
            text.replace("2027年1月12日", "2027年9月12日"),
            text.replace("岗位职责", "关于我们"),
            text + "\n请另附一份成绩单",
            text.replace("verified", "other"),
            text + "\n还要抄送到cc@company.local",
            text.replace("实习时长", "每周天数"),
            text + "\n公司名称：其他证券",
        ):
            item = letters.analyze(raw, self.c, self.t.date(), trusted_routes.WINDOW)
            self.assertFalse(
                trusted_routes.eligible(self.c, ("群窗口", group), item, self.t.date()),
                raw,
            )
        item = letters.analyze(text, self.c, self.t.date(), trusted_routes.WINDOW)
        self.assertFalse(
            trusted_routes.eligible(self.c, ("群窗口", "别的群"), item, self.t.date())
        )
        self.assertFalse(
            trusted_routes.eligible(self.c, ("导出", group), item, self.t.date())
        )
        for field in (
            "通知可能截断，请核对原文",
            "截图识别，请核对邮箱及格式",
            "邮箱补充，请核对招聘地址和原文",
        ):
            self.assertFalse(
                trusted_routes.eligible(
                    self.c, ("群窗口", group), {**item, "reason": field}, self.t.date()
                )
            )

    def test_directory_binding_is_text_only(self):
        import trusted_routes

        text, group = self.trusted_setup()
        folder = self.root / "可读取目录"
        folder.mkdir()
        self.c["独立群窗口"] = False
        self.c["群聊导出目录"] = str(folder)
        self.c["补充放行规则"][0][:2] = ["导出", str(folder)]
        self.save()
        (folder / "jobs.md").write_text(text, encoding="utf8")
        self.d.run("files_now")
        self.assertEqual(self.read(), "待发")
        self.assertIn(trusted_routes.APPROVED, self.read("reason"))
        self.c["群聊导出目录"] = ""
        self.save()
        self.send()
        self.assertFalse(self.out.letters)
        self.assertEqual(self.read(), "待勘误")

    def test_bind_feed_source(self):
        import trusted_routes

        text, group = self.trusted_setup()
        url = "https://test.example.org/rss"
        self.c["来源"] = [{"mode": "订阅", "url": url}]
        self.c["补充放行规则"][0][:2] = ["订阅", url]
        self.save()

        def online(s, d, v, save, log, issue):
            save(text, "https://mp.weixin.qq.com/s/123", trusted_routes.FEED)

        with patch("sources.online", side_effect=online):
            self.d.online(self.c, True)
        self.assertEqual(self.read(), "待发")
        self.c["来源"] = []
        self.save()
        self.send()
        self.assertFalse(self.out.letters)
        self.assertEqual(self.read(), "待勘误")

    def test_rule_configuration(self):
        import trusted_routes

        rule = "群窗口 | 授权实习组 | 华泰证券 | verified@hr.local"
        rows = trusted_routes.parse(rule)
        self.assertEqual(
            rows, [["群窗口", "授权实习组", "华泰证券", "verified@hr.local"]]
        )
        for wrong in (
            rule + "|extra",
            rule.replace("华泰证券", "证券"),
            rule.replace("华泰证券", "证券研究所"),
            rule.replace("verified@hr.local", self.c["邮箱"]),
            rule.replace("群窗口", "邮件"),
            rule + "\n" + rule,
        ):
            with self.assertRaises(ValueError):
                trusted_routes.validate(
                    {**self.c, "补充放行规则": trusted_routes.parse(wrong)}
                )

    def test_rules(self):
        for req in [
            "仅招大三大四",
            "硕士博士在读",
            "每周五天，至少6个月",
            "2027年毕业优先",
            "必须为研究生，至少半年",
            "三个月以上，能实习一年优先",
        ]:
            j = self.analyze(JD + "\n" + req)
            self.assertEqual(j["state"], "待发", req)
            self.assertIn("3~6个月", j["body"])
            self.assertIn("大二", j["body"])
            self.assertNotIn("硕士", j["body"])
        for company in ["美团", "腾讯", "互联网公司", "阿里巴巴", "字节跳动", "京东"]:
            self.assertEqual(
                self.analyze(JD.replace("华泰证券", company))["state"], "排除"
            )
        self.assertEqual(
            self.analyze(JD.replace("新能源", "互联网行业"))["state"], "待发"
        )

    def test_templates(self):
        raw = "中信证券电子组研究助理实习生\n投递邮箱：test@company.local\n"
        for tpl in [
            "邮件标题及简历命名格式：姓名-学校-年级",
            "简历与邮件主题均为“姓名-学校-年级”",
            "标题及附件：姓名-学校-年级",
            "邮件主题和简历：请按照“姓名-学校-年级”命名",
            "邮件主题和附件统一为姓名-学校-年级",
        ]:
            j = self.analyze(raw + tpl)
            self.assertEqual(j["subject"], "测试人-测试学校-大二", tpl)
            self.assertEqual(j["filename"], j["subject"] + ".pdf")
        j = self.analyze(
            raw
            + "邮件标题：姓名+研究生毕业时间+部门\n附件名：学校_姓名.pdf\n正文：年级+到岗时间+实习时长"
        )
        self.assertEqual(j["subject"], "测试人+2030年毕业+电子组")
        self.assertEqual(j["filename"], "测试学校_测试人.pdf")
        self.assertEqual(j["body"], "大二+一月中下旬+3~6个月")
        self.assertEqual(self.analyze(raw + "正文留空")["body"], "")
        self.assertEqual(
            self.analyze(raw + "邮件标题：姓名+每周可实习天数")["state"], "待勘误"
        )
        self.c["每周"] = "4天"
        self.assertEqual(
            self.analyze(raw + "邮件标题：姓名+每周可实习天数")["subject"], "测试人+4天"
        )

    def test_multiline_and_shared_format(self):
        base = "示例证券行业研究实习生\n投递邮箱:hr@company.local\n"
        for tpl in [
            "邮件标题：姓名-学校-年级，简历命名同邮件主题",
            "邮件标题：姓名-学校-年级\n附件同名",
            "邮件主题：姓名-学校-年级\n附件名称与邮件主题一致",
            "简历命名：姓名-学校-年级，邮件标题同简历。",
            "请以“姓名-学校-年级”作为邮件和附件名称。",
            "投递要求：邮件主题和附件名称请按：姓名-学校-年级",
            "邮件和简历均按以下格式命名：\n姓名-学校-年级",
        ]:
            a = self.analyze(base + tpl)
            self.assertEqual(a["state"], "待发", tpl)
            self.assertEqual(a["subject"], "测试人-测试学校-大二")
            self.assertEqual(a["filename"], a["subject"] + ".pdf")
        a = self.analyze(
            base + "邮件标题与附件名为【学校】【专业】【姓名】【实习时长】"
        )
        self.assertEqual(a["subject"], "【测试学校】【统计学】【测试人】【3~6个月】")
        a = self.analyze(base + "邮件标题：姓名+学校+可实习时间（几月到几月）")
        self.assertEqual(a["state"], "待勘误")

    def test_formats_from_message_collections(self):
        base = "华泰证券研究助理实习生\n简历投递至 hr@company.local\n"
        for variant in [
            "请按【姓名+学校+年级】格式命名邮件标题及简历",
            "请以“姓名+学校+年级”命名邮件主题和附件",
            "标题：姓名+学校+年级（如：张三+北京大学+大二），PDF简历同名",
            "邮件主题“姓名+学校+年级”，简历按同样格式命名",
            "邮件标题：姓名+学校+年级，简历PDF同名",
            "命名格式为“姓名+学校+年级”，邮件和附件保持一致",
            "将PDF版简历命名为“姓名＋学校＋年级”，并以相同标题发送邮件",
        ]:
            a = self.analyze(base + variant)
            self.assertEqual(a["state"], "待发", a)
            self.assertEqual(a["subject"], "测试人+测试学校+大二", variant)
            self.assertEqual(a["filename"], a["subject"] + ".pdf", variant)
        a = self.analyze(base + "邮件标题：姓名+学校+年级     附件名称：简历_姓名")
        self.assertEqual(a["subject"], "测试人+测试学校+大二")
        self.assertEqual(a["filename"], "简历_测试人.pdf")
        a = self.analyze(base + "标题：[姓名]_[专业]_[毕业时间]_[实习时长]")
        self.assertEqual(a["subject"], "[测试人]_[统计学]_[2030年毕业]_[3~6个月]")
        a = self.analyze(
            base + "邮件主题及简历名均按【姓名】【学校】【年级】【实习时长】填写"
        )
        self.assertEqual(a["subject"], "【测试人】【测试学校】【大二】【3~6个月】")
        self.assertEqual(a["filename"], a["subject"] + ".pdf")

    def test_explanatory_body_and_missing_facts(self):
        base = "示例证券投研实习生\n请投递简历至 hr@company.local\n"
        a = self.analyze(
            base
            + "正文请按如下格式填写：\n姓名：XXX\n年级：XXX\n联系方式：XXX\n到岗时间：XXX"
        )
        self.assertEqual(
            a["body"], "姓名：测试人\n年级：大二\n联系方式：000\n到岗时间：一月中下旬"
        )
        for missing in [
            "请在邮件中注明姓名、学校、每周可出勤天数及实习时长",
            "邮件标题：姓名+学校+专业+毕业年月+可实习日期（起止年月）",
            "邮件正文中请注明能否全职及到岗时间",
            "邮件主题：姓名+毕业时间+硕士学校",
            "正文请写明是否可以每周五天到岗",
            "邮件标题：姓名+学校+年级附件名称：简历_姓名",
        ]:
            self.assertEqual(self.analyze(base + missing)["state"], "待勘误", missing)
        self.c["每周"] = "4天"
        a = self.analyze(base + "请在邮件中注明姓名、学校、每周可出勤天数及实习时长")
        self.assertEqual(a["state"], "待发")
        self.assertTrue(a["body"].startswith("测试人、测试学校、4天、3~6个月\n\n"))
        self.assertIn("您好", a["body"])
        a = self.analyze(
            base + "标题：姓名+毕业年份+最早可到岗日期+每周天数+实习月数（至少六个月）"
        )
        self.assertEqual(a["subject"], "测试人+2030+一月中下旬+4天+3~6个月")

    def test_company_intro_benefits_do_not_steer_research_story(self):
        jd = "示例资本 · 投研实习生\n公司简介：主营战略性新兴产业股权投资，另有运营和行政部门。\n【招聘岗位】投研实习生\n招聘流程：提交简历\n实习保障：提供食宿、培训和导师带教。\n简历投递：hr@company.local"
        result = self.analyze(jd)
        self.assertIn("订单", result["body"])
        self.assertIn("公开披露", result["body"])
        self.assertNotIn("双选会", result["body"])
        self.assertNotIn("就业指导", result["body"])
        self.assertIn(
            "实时计算",
            self.analyze(
                "示例基金 · 量化研究员机器学习实习生\n公司简介：提供客户服务和培训。\n工作职责：因子库构建、在线推理。\n投递方式：hr@company.local"
            )["body"],
        )
        j = "示例基金 · 研究岗(实习生)\n工作职责：个股研究、海外股市和债券市场研究。\n投递邮箱：hr@company.local"
        self.assertIn("股东和债权人", self.analyze(j)["body"])
        basic = self.analyze(
            "示例基金 · 投研实习生\n银行运营板块有行政支持、培训等岗位。\n投递方式：hr@company.local"
        )
        self.assertNotIn("双选会", basic["body"])

    def test_messenger_layout_and_industry_coverage(self):
        addr = "abc@company.local"
        items = [
            (
                "【中信证券研究部】医药组招行研实习生（北京/上海） 工作内容：整理医药行业数据；要求：大三以上，至少六个月。投递邮箱："
                + addr
                + " 邮件标题：姓名+学校+毕业时间",
                "中信证券研究部医药组行研实习生",
                "测试人+测试学校+2030年毕业",
            ),
            (
                "【急招】【北京】【可远程】中金公司科技组投研实习生，欢迎转发，简历发送至"
                + addr
                + "，标题：学校+专业+姓名",
                "中金公司科技组投研实习生",
                "测试学校+统计学+测试人",
            ),
            (
                "投研实习生\n【单位】中信证券\n【投递方式】" + addr,
                "中信证券投研实习生",
                "",
            ),
            (
                "🚀华泰证券｜新能源行研实习生🔥\n申请：简历发至" + addr,
                "华泰证券 · 新能源行研实习生",
                "",
            ),
            (
                "华泰证券投研实习生 招聘要求 硕士在读 实习六个月以上 简历投递邮箱 "
                + addr
                + " 邮件主题 姓名+学校+年级",
                "华泰证券投研实习生",
                "测试人+测试学校+大二",
            ),
            (
                "华泰证券互联网组行研实习生（覆盖美团、京东等）\n简历投递：" + addr,
                "华泰证券互联网组行研实习生",
                "",
            ),
            (
                "国泰海通研究所传媒组招聘实习生\n简历投递："
                + addr
                + "\n邮件标题：姓名-学校-年级-组别",
                "国泰海通研究所传媒组实习生",
                "测试人-测试学校-大二-传媒组",
            ),
        ]
        for raw, role, title in items:
            a = self.analyze(raw)
            self.assertEqual(a["state"], "待发", (a["reason"], raw))
            self.assertEqual(a["addr"], addr)
            self.assertEqual(a["role"], role)
            self.assertEqual(a["raw"], letters.norm(raw))
            if title:
                self.assertEqual(a["subject"], title)
        for role in ("美团金融·投研实习生", "美团证券行研实习生(覆盖京东)"):
            self.assertEqual(
                self.analyze(role + "\n简历投递：" + addr)["state"], "排除"
            )
        for role, tail in [
            ("某头部券商研究所行研实习生", "简历投递："),
            ("【华泰证券】【岗位】投研实习生", "【联系方式】"),
        ]:
            self.assertEqual(self.analyze(role + "\n" + tail + addr)["state"], "待勘误")

    def test_body_fields(self):
        base = "示例证券行业研究实习生\n投递邮箱:hr@company.local\n"
        expected = "姓名：测试人\n毕业时间：2030年毕业\n学校：测试学校\n到岗时间：一月中下旬\n可实习时长：3~6个月"
        a = self.analyze(
            base + "正文模板：\n姓名：\n毕业时间：\n学校：\n到岗时间：\n可实习时长："
        )
        self.assertEqual(a["state"], "待发")
        self.assertEqual(a["body"], expected)
        a = self.analyze(base + "正文模板：姓名：XXX；年级：XX；实习时长：XX")
        self.assertEqual(a["body"], "姓名：测试人；年级：大二；实习时长：3~6个月")
        a = self.analyze(base + "正文格式：\n姓名：\n年级：\n硕士院校：")
        self.assertEqual(a["state"], "待勘误")
        self.assertIn("待填", a["body"])

    def test_ambiguous(self):
        for s in [
            "截止日期：2026年12月10日",
            "已招满",
            "仅供咨询",
            "另附作品集",
            "请抄送 a@company.local",
            "附件：成绩单",
            "需缴纳保证金",
            "标题：姓名+硕士学校",
            "正文要求不少于300字",
            "请发送身份证",
            "标题：姓名+性别",
            "另附研究报告",
            "仅限网申",
            "正文请写明目前所在地",
            "请将简历发送至 xyz@company.local",
        ]:
            self.assertEqual(self.analyze(JD + "\n" + s)["state"], "待勘误", s)
        self.assertEqual(
            self.analyze(JD.replace("sandbox@company.local", ""))["state"], "待勘误"
        )

    def test_deadline(self):
        for s in [
            "截止时间：2027 年 1 月 12 日",
            "截止 1/12",
            "2027-01-12前",
            "DDL:2027.1.12",
        ]:
            self.assertEqual(self.analyze(JD + "\n" + s)["due"], "2027-01-12")

    def test_formats_keep_separate(self):
        self.assertEqual(len(list(letters.split_jobs(JD + "\n---\n" + JD))), 2)
        self.assertEqual(len(list(letters.split_jobs(JD + "\n" + JD))), 2)
        self.assertEqual(len(list(letters.split_jobs(JD + "\n实习至少6个月"))), 1)

    def test_domain(self):
        self.d.add(JD.replace("company.local", "unknown.local"))
        self.assertEqual(self.read(), "待勘误")
        self.d.add(JD.replace("company.local", "company.local.evil.org"))
        self.assertEqual(self.read(n=2), "待勘误")

    def test_same_role(self):
        self.d.add(JD)
        self.d.add(JD + "\n不同群转发")
        self.assertEqual(self.read(n=2), "重复")
        self.send()
        self.assertEqual(len(self.out.letters), 1)

    def test_research_subject_is_not_employer(self):
        def case(role, employer):
            return self.analyze(
                role
                + "\n公司名称："
                + employer
                + "\n工作性质：实习\n招聘要求：研究生且到岗六个月。\n简历请投递至hr@company.local"
            )

        rejected = case("基金策略行研实习生", "北京美团互联网科技有限公司")
        self.assertEqual(rejected["state"], "排除")
        unknown = case("银行业研究实习生", "示例生物科技有限公司")
        self.assertEqual(unknown["state"], "待勘误")
        self.assertLess(unknown["score"], 100)
        research = case("华泰证券互联网行研实习生(覆盖美团)", "华泰证券股份有限公司")
        self.assertEqual(research["state"], "待发", research["reason"])
        self.assertGreaterEqual(research["score"], 100)
        conflict = case("美团实习生", "测试证券有限公司")
        self.assertEqual(conflict["state"], "待勘误")

    def test_branch_role_and_web_channel(self):
        a = self.analyze(
            "【示例银行股份有限公司沈阳分行】市场营销助理\n示例银行2027寒假实习生招聘公告\n负责客户服务和咨询引导\n仅可通过官方渠道投递简历\n如有疑问请联系info@company.local"
        )
        self.assertEqual(a["role"], "示例银行沈阳分行 · 市场营销助理(寒假实习)")
        self.assertFalse(a["addr"])
        self.assertEqual(a["state"], "待勘误")
        self.assertIn("分行的服务现场", a["body"])

    def test_quant_and_ai_duties_stay_distinct(self):
        cases = [
            (
                "量化策略实习生",
                "参与组合构建与优化，研究风险收益和约束处理",
                "基准权重",
            ),
            (
                "量化数据研究实习生",
                "研究卫星数据和消费行为数据，评估新兴数据源",
                "数据采集范围",
            ),
            ("量化开发实习生", "回测系统开发，维护回测框架", "固定样本"),
            ("大模型应用开发实习生", "负责智能体工具调用接口和API接入", "工具的输入"),
            ("AI产品经理实习生", "金融场景下的交互和原型设计", "需求文档"),
            ("大模型算法实习生", "负责后训练、SFT和微调", "训练前后"),
            ("大模型创新研究实习生", "设计投研智能体并开发工具调用", "引用和计算"),
            ("量化研究实习生", "研究深度学习表征及泛化能力", "预测区间"),
            (
                "算法交易(量化研究)实习生",
                "参与市场微观结构和做市报价的研究",
                "成交假设",
            ),
            ("量化研究机器学习实习生", "搭建树模型和金融时序预测基准", "时间核对"),
            ("CTA研究员实习生", "在导师的指导下参与基础因子研发", "加工方法"),
            ("CTA实习生", "评估高频盘口数据和股指期货因子", "按品种"),
            ("股票实习生", "整理数据源及因子评价指标", "样本更新时间"),
            ("投研实习生", "跟进公司基本面和行业供需变化", "下一份财报"),
            ("投研实习岗", "协助梳理行业逻辑，定期汇报工作成果", "专题研讨"),
        ]
        unique = set()
        for role, detail, phrase in cases:
            raw = f"示例证券 · {role}\n公司名称：示例证券\n工作性质：实习\n岗位职责：{detail}\n任职要求：大四或研究生，实习六个月以上。\n投递邮箱：test@company.local"
            body = self.analyze(raw)["body"]
            self.assertIn(phrase, body, role)
            for k in ("大二", "2030年毕业", "一月中下旬", "3~6个月"):
                self.assertIn(k, body)
            self.assertNotIn("研究生", body)
            self.assertNotIn("我曾部署", body)
            unique.add(body.split("\n\n")[2])
        self.assertEqual(len(unique), len(cases))

    def test_same_role_different_research_assignment(self):
        base = "示例证券量化投研实习生\n岗位职责：{}\n任职要求：大四，研究生，至少6个月。\n投递邮箱：apply@company.local"
        cases = [
            ("根据国内外文献挖掘因子", "复现"),
            ("研究美股策略和模型诊断", "回撤"),
            ("完善AI投研和模型训练", "训练和验证样本"),
            ("跟随资深研究员推进课题研究", "固定样本"),
        ]
        letters_seen = set()
        for job, phrase in cases:
            a = self.analyze(base.format(job))
            self.assertIn(phrase, a["body"])
            self.assertEqual(a["state"], "待发")
            self.assertNotIn("至少6个月", a["body"])
            for k in ("大二", "2030年毕业", "一月中下旬", "3~6个月"):
                self.assertIn(k, a["body"])
            letters_seen.add(a["body"])
        self.assertEqual(len(letters_seen), len(cases))

    def test_prefer_full_job_to_notification(self):
        clipped = JD.split("邮件标题")[0].strip() + "…"
        self.d.add(clipped, "微信通知 · 模拟小组", "通知可能截断，请核对原文")
        self.assertEqual(self.read(), "待勘误")
        self.d.add(JD)
        self.assertEqual(self.read(), "重复")
        self.assertEqual(self.read(n=2), "待发")
        self.assertIn("大二", self.read("subject", 2))
        self.d.add(clipped, "微信通知 · 模拟小组", "通知可能截断，请核对原文")
        self.send()
        self.assertEqual(len(self.out.letters), 1)

    def test_exact_copy_upgrade(self):
        self.d.add(JD, "邮箱补充", "邮箱补充，请核对招聘地址和原文")
        self.assertEqual(self.read(), "待勘误")
        self.d.add(JD)
        self.assertEqual(self.read(), "待发")
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 1)
        self.send()
        self.assertEqual(len(self.out.letters), 1)

    def test_dont_revive_ignored_or_bypass_materials(self):
        self.d.add(JD)
        self.d.edit(
            1,
            self.read("addr"),
            self.read("subject"),
            self.read("filename"),
            self.read("body"),
            "忽略",
        )
        self.d.add(JD + "\n再转")
        self.assertEqual(self.read(), "忽略")
        self.assertEqual(self.read(n=2), "重复")
        text = JD.replace("sandbox", "manual")
        self.d.add(text + "\n另附作品集", "邮箱补充", "邮箱补充，请核对招聘地址和原文")
        self.d.add(text)
        self.assertEqual(self.read(n=3), "待勘误")
        self.assertEqual(self.read(n=4), "重复")
        self.send()
        self.assertFalse(self.out.letters)

    def test_changed_pdf(self):
        self.d.add(JD)
        (self.root / "简历.pdf").write_bytes(b"%PDF-2.0\nOTHER\n%%EOF")
        self.send()
        self.assertEqual(self.read(), "待勘误")
        self.assertFalse(self.out.letters)

    def test_encrypted_move(self):
        from contextlib import closing

        from cryptography.fernet import Fernet

        import transfer

        self.c["微信通知名单"] = ["未转移的群"]
        self.c["群聊导出目录"] = "D:/本机工作目录"
        self.save()
        self.d.secret.write_bytes(b"PRIVATE_DUMMY_CREDENTIAL")
        self.d.add(JD)
        self.d.add(JD.replace("sandbox", "another"))
        self.d.q("update jobs set state='发送中' where id=2")
        self.d.q("insert into alerts values ('a','t','k','X','test','待通知')")
        self.d.q("insert into reply_meta values ('a',2,'2027-01-02 11:12','邮件线程')")
        self.d.q("insert into history values ('mid','old@company.local','s','r')")
        self.d.value("auth_test", "111")
        self.d.log("未转移的日志")
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "加密备份.fjd"
            destination = Path(temp) / "new folder"
            secret = transfer.export(self.d, target)
            data = target.read_bytes()
            self.assertNotIn(secret.encode(), data)
            self.assertNotIn(b"company.local", data)
            decoded = Fernet(secret.encode()).decrypt(data[len(transfer.MAGIC) :])
            for x in [
                "未转移的群",
                "未转移的日志",
                "本机工作目录",
                "PRIVATE_DUMMY_CREDENTIAL",
                "assistant@company.local",
                "auth_test",
            ]:
                self.assertNotIn(x.encode(), decoded)
            with self.assertRaises(ValueError):
                transfer.export(self.d, target)
            with self.assertRaises(ValueError):
                transfer.restore(
                    self.root, target, Fernet.generate_key().decode(), destination
                )
            self.assertFalse(destination.exists())
            target.write_bytes(data + b"corrupt")
            with self.assertRaises(ValueError):
                transfer.restore(self.root, target, secret, destination)
            self.assertFalse(destination.exists())
            target.write_bytes(data)
            with self.assertRaises(ValueError):
                transfer.restore(self.root, target, secret, self.root)
            counts = transfer.restore(self.root, target, secret, destination)
            self.assertEqual(counts, {"jobs": 2, "alerts": 1, "history": 1})
            with self.assertRaises(ValueError):
                transfer.restore(self.root, target, secret, destination)
            c = config(destination)
            for x in (
                "自动投递",
                "接收通知",
                "微信通知名单",
                "读取系统通知",
                "群聊导出目录",
                "独立群窗口",
                "信任补充目录",
            ):
                self.assertFalse(c[x])
            with closing(Desk(destination)) as duplicate:
                self.assertTrue(duplicate.pause.exists())
                self.assertFalse(duplicate.secret.exists())
                self.assertEqual(
                    dict(duplicate.q("select id,state from jobs")),
                    {1: "待勘误", 2: "待核实"},
                )
                self.assertEqual(
                    duplicate.q("select state from alerts").fetchone()[0], "仅本机"
                )
                self.assertFalse(duplicate.value("auth_test"))
                self.assertFalse(duplicate.value("hist"))
                self.assertEqual(
                    tuple(duplicate.q("select * from reply_meta").fetchone()),
                    ("a", 2, "2027-01-02 11:12", "邮件线程"),
                )
                self.assertEqual(
                    duplicate.q("pragma integrity_check").fetchone()[0], "ok"
                )
            self.assertEqual(self.read(n=2), "发送中")
            self.assertTrue(self.d.secret.exists())

    def test_incomplete_backup_is_not_exported(self):
        import transfer

        target = self.root / "台账.fjd"
        with self.d.lock(), self.assertRaises(RuntimeError):
            transfer.export(self.d, target)
        (self.root / "简历.pdf").write_bytes(b"broken")
        with self.assertRaises(ValueError):
            transfer.export(self.d, target)
        self.assertFalse(target.exists())

    def test_half_commit(self):
        self.d.add(JD)
        self.d.q("update jobs set state='发送中'")
        self.d.run("collect")
        self.assertEqual(self.read(), "待核实")
        self.assertTrue(self.d.pause.exists())

    def test_imap_outage_blocks_until_complete_rescan(self):
        from contextlib import closing, nullcontext

        self.d.add(JD)
        self.d.secret.write_bytes(b"FAKE")
        self.d.value("scan", (self.t - timedelta(minutes=15)).timestamp())
        with (
            patch("post.secret", return_value="FAKE"),
            patch("post.smtp", return_value=nullcontext(self.out)) as smtp,
            patch("post.imap", side_effect=TimeoutError()) as imap,
        ):
            with self.assertRaises(TimeoutError):
                self.d.run("pulse")
            self.assertTrue(self.d.scan_incomplete())
            with closing(Desk(self.root)) as second:
                for minute in range(1, 5):
                    self.clock.return_value = self.t + timedelta(minutes=minute)
                    self.assertFalse(second.mail_ready(self.c))
                    second.run("pulse")
                    self.assertFalse(self.out.letters)
                self.assertEqual(imap.call_count, 1)
                smtp.assert_not_called()
                self.clock.return_value = self.t + timedelta(minutes=5)
                with patch("post.imap", return_value=nullcontext(Inbox([]))):
                    second.run("pulse")
                self.assertTrue(second.mail_ready(self.c))
                self.assertEqual(len(self.out.letters), 1)
                self.assertEqual(self.read(), "已投")

    def test_preflight_interrupted_does_not_reuse_old_sent_state(self):
        from contextlib import closing, nullcontext

        self.d.add(JD)
        self.d.secret.write_bytes(b"FAKE")
        previous = self.t - timedelta(minutes=1)
        for k in ("hist", "hist_checked", "scan", "attempt"):
            self.d.value(k, previous.timestamp())
        with (
            patch("post.secret", return_value="FAKE"),
            patch("post.smtp", return_value=nullcontext(self.out)) as smtp,
            patch("post.imap", side_effect=TimeoutError()) as imap,
        ):
            with self.assertRaises(TimeoutError):
                self.d.run()
            self.assertTrue(self.d.value("hist_retry"))
            self.assertFalse(self.d.may_send(self.c))
            with closing(Desk(self.root)) as db:
                for i in range(1, 5):
                    self.clock.return_value = self.t + timedelta(minutes=i)
                    db.run()
                    self.assertFalse(self.out.letters)
                self.assertEqual(imap.call_count, 1)
                smtp.assert_not_called()
                self.clock.return_value = self.t + timedelta(minutes=5)
                with patch("post.imap", return_value=nullcontext(Inbox([]))):
                    db.run()
                self.assertEqual(db.value("scan"), str(previous.timestamp()))
                self.assertFalse(db.value("hist_retry"))
                self.assertEqual(self.read(), "已投")

    def test_sent_folder_disappears(self):
        self.assertTrue(self.d.value("hist"))
        with patch("post.sent_folder", return_value=None):
            self.d.scan(self.c, Inbox([]))
        self.assertFalse(self.d.value("hist"))
        self.assertFalse(self.d.may_send(self.c))
        self.d.value("history_ack", 1)
        self.assertTrue(self.d.may_send(self.c))

    def test_incomplete_uid_response_never_advances_cursor(self):
        class Partial(Inbox):
            def response(self, key):
                return key, [b"459"]

            def uid(self, cmd, *args):
                if cmd == "search":
                    return "OK", [b"2 3"]
                return "OK", [(b"1 (UID 3 BODY[HEADER]", b"Subject: ok\n")]

        with self.assertRaisesRegex(ValueError, "读取不完整"):
            list(post.headers(Partial([]), "Sent", 120, 0, self.d.value))
        self.assertFalse(
            self.d.q("select k from kv where k like 'mailbox/%'").fetchone()
        )

    def test_outage_from_earlier_build_is_recognized(self):
        self.d.value("scan", (self.t - timedelta(minutes=1)).timestamp())
        self.d.value("attempt", self.t.timestamp())
        self.assertFalse(self.d.mail_ready(self.c))
        self.assertTrue(self.d.scan_incomplete())
        self.assertFalse(self.d.may_send(self.c))

    def test_source_progress_distinguishes_stale_partial_and_no_change(self):
        import source_watch
        import status

        feed = {
            "mode": "订阅",
            "url": "https://example.org/private-path?token=secretString",
        }
        self.c["来源"] = [feed]
        self.save()

        def snapshot(t=None):
            return list(source_watch.rows(self.d, self.c, t or self.t))[0]

        def cycle(*args):
            _, _, _, add, _, issue = args
            add(JD, "https://example.org/article", "")
            issue("https://example.org/article")
            issue("https://example.org/two", "网络失败")

        self.assertEqual(snapshot()["status"], "尚未检查")
        with patch("sources.online", side_effect=cycle):
            self.d.online(self.c, True)
            self.assertEqual(snapshot()["status"], "部分异常")
            self.assertEqual(snapshot()["added"], 1)
            self.d.online(self.c, True)
            self.assertEqual(snapshot()["added"], 0)
            self.assertEqual(snapshot()["total"], 1)
            self.assertEqual(snapshot()["streak"], 2)
        with patch("sources.online", side_effect=TimeoutError()):
            self.d.online(self.c, True)
        self.assertEqual(snapshot()["status"], "采集异常")
        self.assertEqual(snapshot()["streak"], 3)
        with patch("sources.online"):
            self.d.online(self.c, True)
            self.assertEqual(snapshot()["status"], "正常")
            self.assertEqual(snapshot()["streak"], 0)
            self.assertEqual(snapshot()["added"], 0)
            self.assertTrue(snapshot()["success"])
        self.assertEqual(snapshot(self.t + timedelta(days=1))["status"], "记录过期")
        source_watch.Round(self.d, feed, lambda: self.t.isoformat())
        self.assertEqual(snapshot()["status"], "检查中")
        self.assertEqual(snapshot(self.t + timedelta(hours=1))["status"], "可能中断")
        for info in [
            str(snapshot()),
            str(status.check(self.d, self.c, self.t)),
            str(tuple(self.d.q("select * from source_health").fetchone())),
        ]:
            self.assertNotIn("secretString", info)
            self.assertNotIn("private-path", info)

    def test_bulk_preview_and_commit_avoid_manual_and_sent(self):
        import redraft

        for n in range(1, 6):
            self.d.add(JD.replace("sandbox", f"test{n}"))
        self.d.q("update jobs set manual=1, body='人工编辑' where id=2")
        self.d.q("update jobs set state='已投' where id=3")
        self.d.q("update jobs set state='备选' where id=4")
        self.d.q("update jobs set state='待核实' where id=5")
        self.c["到岗"] = "二月上旬"
        self.save()
        batch = [p for p in redraft.preview(self.d, range(1, 7)) if p]
        self.assertEqual([j.before["id"] for j in batch], [1, 4])
        self.assertIn("一月中下旬", self.read("body"))
        self.assertIn("二月上旬", batch[0].after["body"])
        self.assertEqual(redraft.apply(self.d, batch), 2)
        self.assertEqual(self.read("body", 2), "人工编辑")
        self.assertIn("一月中下旬", self.read("body", 3))
        self.assertIn("二月上旬", self.read("body", 4))
        for n in [1, 4]:
            self.assertEqual(self.read("state", n), "待勘误")
            self.assertIn("二月上旬", self.read("subject", n))
        self.assertFalse(any(redraft.preview(self.d, range(1, 6))))
        self.assertFalse(self.out.letters)

    def test_bulk_change_stale_snapshot_rolls_back_entire_selection(self):
        import redraft

        self.d.add(JD)
        self.d.add(JD.replace("sandbox", "second"))
        self.c["到岗"] = "二月中旬"
        self.save()
        batch = list(redraft.preview(self.d, [1, 2]))
        self.d.q("update jobs set state='已投' where id=2")
        with self.assertRaisesRegex(ValueError, "状态或文字"):
            redraft.apply(self.d, batch)
        self.assertEqual(self.read(), "待发")
        self.assertIn("一月中下旬", self.read("body"))
        self.assertEqual(self.read("state", 2), "已投")
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nchanged\n%%EOF")
        with self.assertRaisesRegex(ValueError, "PDF"):
            redraft.apply(self.d, [batch[0]])
        self.assertEqual(self.read(), "待发")

    def test_resume_switch_preserves_files_and_manual_text(self):
        from pypdf import PdfWriter

        import resumes

        old = (self.root / "简历.pdf").read_bytes()
        self.d.add(JD)
        self.d.add(JD.replace("sandbox", "second"))
        self.d.q("update jobs set state='已投',body='之前已投' where id=2")
        self.d.q("update jobs set manual=1,body='人工编辑' where id=1")
        source = self.root / "chosen.pdf"
        w = PdfWriter()
        w.add_blank_page(595, 842)
        w.write(source)
        saved = source.read_bytes()
        p = resumes.prepare(self.d, source)
        self.assertFalse(p.name_seen)
        self.assertEqual(p.pages, 1)
        self.assertFalse(self.d.pause.exists())
        self.assertEqual(self.read(), "待发")
        n, archive = resumes.switch(self.d, p)
        self.assertEqual(archive.read_bytes(), old)
        self.assertEqual(source.read_bytes(), saved)
        self.assertEqual((self.root / "简历.pdf").read_bytes(), saved)
        self.assertEqual(n, 1)
        self.assertEqual(self.read(), "待勘误")
        self.assertEqual(self.read("body"), "人工编辑")
        self.assertEqual(self.read(n=2), "已投")
        self.assertEqual(self.read("body", 2), "之前已投")
        self.assertTrue(self.d.pause.exists())
        with self.assertRaisesRegex(ValueError, "相同"):
            resumes.prepare(self.d, source)
        self.assertFalse(self.out.letters)

    def test_pdf_selection_locks_and_invalid_files(self):
        from pypdf import PdfWriter

        import resumes

        self.d.add(JD)
        source = self.root / "chosen.pdf"
        w = PdfWriter()
        w.add_blank_page(595, 842)
        w.write(source)
        chosen = resumes.prepare(self.d, source)
        original = resumes.current(self.d)
        source.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "已变化"):
            resumes.switch(self.d, chosen)
        with self.assertRaisesRegex(ValueError, "不完整"):
            resumes.prepare(self.d, source)
        w.encrypt("sample")
        w.write(source)
        with self.assertRaisesRegex(ValueError, "密码保护"):
            resumes.prepare(self.d, source)
        self.assertEqual(resumes.current(self.d), original)
        self.assertEqual(self.read(), "待发")
        self.assertFalse(self.d.pause.exists())

    def test_not_configured(self):
        self.d.add(JD)
        self.d.run()
        self.assertEqual(self.read(), "待发")

    def test_windows(self):
        for delta, valid in [
            (-1, False),
            (0, True),
            (44, True),
            (45, False),
            (305, True),
            (349, True),
            (350, False),
        ]:
            self.assertEqual(
                in_window(self.c, self.t + timedelta(minutes=delta)), valid
            )
        self.c["休息日"] = ["2027-01-04"]
        self.assertFalse(in_window(self.c, self.t))
        self.c["补班日"] = ["2027-01-03"]
        self.assertTrue(in_window(self.c, self.t - timedelta(days=1)))
        self.assertFalse(in_window(self.c, self.t + timedelta(days=28)))

    def test_independent_connections(self):
        other = Desk(self.root)
        try:
            with self.d.lock():
                with self.assertRaises(RuntimeError):
                    other.run()
            other.run("collect")
        finally:
            other.close()

    def test_concurrent_collectors_do_not_block_mail(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from contextlib import nullcontext

        self.d.add(JD)
        self.d.secret.write_bytes(b"FAKE")
        self.d.value("scan", self.t.timestamp())
        self.d.value("hist_checked", self.t.timestamp())
        hold = threading.Barrier(4, timeout=8)
        finish = threading.Event()

        def block(*args, **kwargs):
            hold.wait()
            self.assertTrue(finish.wait(timeout=8))
            return (JD, "")

        def start(mode):
            db = Desk(self.root)
            try:
                db.run(mode)
            finally:
                db.close()

        (self.d.drop / "sim.png").write_bytes(b"FAKE")
        self.c["来源"] = [{"url": "https://example.org/list", "mode": "列表"}]
        self.c["独立群窗口"] = True
        self.c["独立群窗口名单"] = ["模拟投研组"]
        self.save()

        def group(*args):
            block()
            return ([], {"模拟投研组": ""})

        with (
            patch("sources.online", side_effect=block),
            patch("sources.read_file", side_effect=block),
            patch("windows_io.visible_groups", side_effect=group),
            patch("post.secret", return_value="OFFLINE"),
            patch("post.smtp", return_value=nullcontext(self.out)),
            patch("post.imap", side_effect=AssertionError("不可连接")),
            ThreadPoolExecutor(max_workers=3) as workers,
        ):
            futures = [
                workers.submit(start, x) for x in ("web_now", "files_now", "chats")
            ]
            try:
                hold.wait()
                for mode in ("web_now", "files_now", "chats"):
                    with self.assertRaises(RuntimeError):
                        self.d.run(mode)
                self.d.run("pulse")
                self.d.run("pulse")
                self.assertEqual(len(self.out.letters), 1)
                self.assertEqual(self.read(), "已投")
            finally:
                finish.set()
            for future in futures:
                future.result()
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 1)
        self.assertEqual(self.d.q("pragma integrity_check").fetchone()[0], "ok")

    def test_changed_while_reading(self):
        test = self.d.drop / "still.txt"
        test.write_bytes(b"")
        self.d.run("files_now")
        self.assertIn("空文件", self.d.q("select detail from issues").fetchone()[0])
        test.write_bytes(b"abc")

        def interrupted(*args, **kwargs):
            test.write_text(JD, encoding="utf8")
            return JD.replace("sandbox", "partial"), ""

        with patch("sources.read_file", side_effect=interrupted):
            self.d.run("files_now")
        self.assertIsNone(self.d.q("select 1 from jobs").fetchone())
        self.d.run("files_now")
        self.assertEqual(self.read("addr"), "sandbox@company.local")
        self.assertIsNone(self.d.q("select 1 from issues").fetchone())

    def test_limit_and_priority(self):
        self.c["单日上限"] = 1
        self.save()
        self.d.add(JD.replace("新能源行研", "投行").replace("sandbox", "bank"))
        self.d.add(JD)
        self.send()
        self.assertEqual(self.read(n=2), "已投")
        self.clock.return_value += timedelta(minutes=2)
        self.send()
        self.assertEqual(len(self.out.letters), 1)
        self.clock.return_value += timedelta(days=1)
        self.send()
        self.assertEqual(len(self.out.letters), 2)

    def test_privacy(self):
        history = [
            {
                "addr": "x@company.local",
                "mid": "<x@y>",
                "subject": "邮件标题测试",
                "role": "测试岗",
            }
        ]
        for subject, kind in [
            ("快递已送达", None),
            ("面试时间", "待核对 · 面试或进度"),
            ("自动回复", None),
            ("系统退信", "待核对 · 疑似退信"),
        ]:
            m = EmailMessage()
            m["From"] = "unknown@company.local"
            m["Subject"] = subject
            result = post.classify(m, history, self.c["邮箱"])
            self.assertEqual(result[0] if result else None, kind)
        for subject, kind in [
            ("自动回复", "自动回复"),
            ("简历未通过", "未通过"),
            ("实习反馈", "招聘回信"),
            ("笔试通知", "面试或进度"),
        ]:
            m = EmailMessage()
            m["From"] = "x@company.local"
            m["Subject"] = subject
            self.assertEqual(post.classify(m, history, self.c["邮箱"])[0], kind)

    def test_reply_link_and_time(self):
        self.d.add(JD)
        self.send()
        self.assertEqual(self.read(), "已投")
        m = EmailMessage()
        m["From"] = "other@company.local"
        m["Subject"] = "面试 · 勿转发此主题"
        m["In-Reply-To"] = self.read("mid")
        m["Message-ID"] = "<one@company.local>"
        m["Date"] = "Sun, 3 Jan 2027 19:36:53 -0500"
        m.set_content("不得转发正文或附件")
        self.d.scan(self.c, Inbox([m]))
        self.d.scan(self.c, Inbox([m]))
        self.assertEqual(
            [
                tuple(a)
                for a in self.d.q("select job_id,mail_date,match_type from reply_meta")
            ],
            [(1, "2027-01-04 08:36", "邮件线程")],
        )
        self.d.notify(self.c, self.out)
        mail = self.out.letters[-1]
        body = mail.get_content()
        for field in ("申请 #1", "来信 2027-01-04 08:36", "检测 2027-01-04 09:00"):
            self.assertIn(field, body)
        for field in ("勿转发", "不得转发", "other@company.local"):
            self.assertNotIn(field, body + str(mail["Subject"]))
        self.assertFalse(list(mail.iter_attachments()))

    def test_invalid_dates_and_ambiguous_same_mailbox(self):
        for stamp in [
            "Sun, 3 Jan 2027 19:36:53 -0000",
            "not a date",
            "Tue, 5 Jan 2027 19:36:53 +0800",
            "",
        ]:
            self.assertEqual(post.header_time({"Date": stamp}, self.t), "")
        m = EmailMessage()
        m["From"] = "hr@company.local"
        m["Subject"] = "回复：日常实习申请示例标题"
        history = [
            {
                "job_id": i,
                "mid": f"<{i}@company.local>",
                "addr": "hr@company.local",
                "subject": "日常实习申请示例标题",
                "role": f"组{i}",
            }
            for i in (1, 2)
        ]
        result = post.classify(m, history, self.c["邮箱"], detailed=True)
        self.assertEqual(result[-2:], (0, "多条候选"))
        self.assertIn("核对原信", result[1])
        m["In-Reply-To"] = history[1]["mid"]
        self.assertEqual(
            post.classify(m, history, self.c["邮箱"], detailed=True)[-2:],
            (2, "邮件线程"),
        )

    def test_identical_subjects_and_bounces(self):
        sub = "示例基金2027日常实习申请"
        history = post.ReplyHistory(
            [
                {
                    "mid": "<a@company.local>",
                    "addr": "a@company.local",
                    "role": "甲组",
                    "subject": sub,
                },
                {
                    "mid": "<b@company.local>",
                    "addr": "b@company.local",
                    "role": "乙组",
                    "subject": sub,
                },
            ]
        )

        def reply(addr, subject, headers=None):
            m = EmailMessage()
            m["From"] = addr
            m["Subject"] = subject
            for k, v in (headers or {}).items():
                m[k] = v
            return post.classify(m, history, self.c["邮箱"])

        self.assertEqual(reply("b@company.local", "答复：RE: " + sub)[1], "乙组")
        self.assertIn("标题相同", reply("new@company.local", "Re: " + sub)[1])
        self.assertEqual(
            reply(
                "other@company.local",
                "约面",
                {"References": "<a@company.local> <b@company.local>"},
            )[1],
            "乙组",
        )
        self.assertEqual(
            reply(
                "other@company.local",
                "复试",
                {"In-Reply-To": "<a@company.local>", "References": "<b@company.local>"},
            )[1],
            "甲组",
        )
        bounce = reply(
            "mailer-daemon@company.local",
            "邮件发送失败",
            {"X-Failed-Recipients": "b@company.local"},
        )
        self.assertEqual(bounce[:2], ("疑似退信", "乙组"))
        self.assertEqual(
            reply(
                "mailer-daemon@company.local",
                "邮件发送失败",
                {"Original-Message-ID": "<a@company.local>"},
            )[:2],
            ("疑似退信", "甲组"),
        )
        self.assertEqual(
            reply("hr@company.local", "Online Assessment Invitation")[0],
            "待核对 · 面试或进度",
        )

    def test_priority_digest_and_privacy(self):
        for i in range(27):
            self.d.q(
                "insert into alerts values (?,?,?,?,?,?)",
                (
                    str(i),
                    "2027-01-01T10:20",
                    "面试或进度" if i == 26 else "自动回复",
                    "投研岗 13900000000 样例@company.local https://example.org/test",
                    "私密的旧邮件主题",
                    "待通知",
                ),
            )
        self.d.notify(self.c, self.out)
        self.assertEqual(len(self.out.letters), 1)
        msg = self.out.letters[0]
        self.assertIn("面试或进度", str(msg["Subject"]))
        self.assertIn("25 条", str(msg["Subject"]))
        note = msg.get_content()
        for secret in ("13900000000", "company.local", "https://", "私密的旧邮件主题"):
            self.assertNotIn(secret, note)
        self.assertIn("1. 面试或进度", note)
        self.assertFalse(list(msg.iter_attachments()))
        self.assertEqual(
            dict(self.d.q("select state,count(*) from alerts group by state")),
            {"已通知": 25, "待通知": 2},
        )
        self.d.notify(self.c, self.out)
        self.d.notify(self.c, self.out)
        self.assertEqual(len(self.out.letters), 2)
        self.assertEqual(
            self.d.q("select count(*) from alerts where state='已通知'").fetchone()[0],
            27,
        )

    def test_digest_disconnect(self):
        self.d.q(
            "insert into alerts values('1','t','面试或进度','甲组','test','待通知')"
        )
        self.d.q(
            "insert into alerts values('2','t','面试或进度','乙组','test','待通知')"
        )
        with patch.object(self.out, "send_message", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.d.notify(self.c, self.out)
        self.d.notify(self.c, self.out)
        self.assertFalse(self.out.letters)
        self.assertEqual(
            self.d.q("select count(*) from alerts where state='通知待核实'").fetchone()[
                0
            ],
            2,
        )

    def test_daily_opt_in_and_reentry(self):
        import daily

        self.assertFalse(daily.due(self.d, self.c, self.t))
        self.d.add(JD)
        self.d.add(JD.replace("sandbox", "newcontact") + "\n截止时间：2027-01-05")
        self.c["助理日报时刻"] = "17:30"
        self.save()
        self.assertFalse(daily.due(self.d, self.c, self.t))
        when = self.t.replace(hour=17, minute=30)
        self.assertTrue(daily.due(self.d, self.c, when))
        daily.deliver(self.d, self.c, when, self.out)
        day = Desk(self.root)
        try:
            daily.deliver(day, self.c, when + timedelta(minutes=2), self.out)
        finally:
            day.close()
        self.assertEqual(len(self.out.letters), 1)
        text = self.out.letters[0].get_content()
        self.assertIn("#2", text)
        for s in ("sandbox", "company.local", "@", "华泰证券", "测试人", "测试学校"):
            self.assertNotIn(s, text)
        self.assertFalse(list(self.out.letters[0].iter_attachments()))
        self.assertTrue(daily.due(self.d, self.c, when + timedelta(days=1)))
        with patch.object(self.out, "send_message", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                daily.deliver(self.d, self.c, when + timedelta(days=1), self.out)
        daily.deliver(self.d, self.c, when + timedelta(days=1, minutes=1), self.out)
        self.assertEqual(len(self.out.letters), 1)
        self.assertEqual(self.d.value("digest-2027-01-05"), "待核实")
        self.c["助理日报时刻"] = "99:00"
        self.save()
        with self.assertRaises(ValueError):
            config(self.root)

    def test_sent_folder_localized(self):
        from unittest.mock import Mock

        for name in (b'"Sent Messages"', b"&XfJT0U72e7E-", b"&XfJT0ZABkK5O9g-"):
            inbox = Mock()
            inbox.list.return_value = ("OK", [b'() "/" ' + name])
            self.assertEqual(post.sent_folder(inbox), name)

    def test_handin(self):
        msg = EmailMessage()
        msg["From"] = self.c["接收通知"]
        msg["Subject"] = "[JD]"
        msg["Message-ID"] = "<comp@local>"
        msg.set_content(JD)

        class In(Inbox):
            def uid(self, cmd, *args):
                out = super().uid(cmd, *args)
                if cmd == "fetch":
                    return "OK", [(b"1 (UID 11 BODY[HEADER]", msg.as_bytes())]
                return out

        self.d.scan(self.c, In([msg]))
        self.d.scan(self.c, In([msg]))
        self.assertEqual(self.read(), "待勘误")
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 1)

    def test_rss(self):
        for data in [
            b"<rss><channel><item><title>A</title><description>test</description></item></channel></rss>",
            b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title><summary>test</summary></entry></feed>',
        ]:
            self.assertEqual(next(sources.feed_items(data)), ("A", "", "", "test"))
        for url in [
            "file:///C:/private",
            "http://localhost",
            "https://127.0.0.1",
            "https://[::1]",
            "https://192.168.1.1",
            "https://user:pass@foo.org",
            "https://10.0.0.1",
        ]:
            with self.assertRaises(ValueError):
                sources.check_url(url)

    def test_headers(self):
        for addr in [
            "one@company.local,other@company.local",
            "a@example.com",
            "a@b.co\nBcc: a@b.co",
            "a@b.test",
        ]:
            with self.assertRaises(ValueError):
                post.compose(self.c, addr, "hi", "hi")
        with self.assertRaises(ValueError):
            post.compose(self.c, "a@company.local", "test\nBcc: x@y.com", "body")

    def test_cache_and_epoch(self):
        m = EmailMessage()
        m["From"] = "recruiter@company.local"
        m["Subject"] = "复试通知"

        class Cached(Inbox):
            epoch = b"1"
            fetches = 0

            def response(self, name):
                assert name == "UIDVALIDITY"
                return name, [self.epoch]

            def uid(self, cmd, *args):
                if cmd == "search":
                    return "OK", [b"42"]
                self.fetches += 1
                return "OK", [(b"1 (BODY[HEADER]", m.as_bytes()), b" UID 42)"]

        reader = Cached([m])

        def read():
            return list(post.headers(reader, "INBOX", 30, 0, self.d.value))

        self.assertEqual(read()[0].intern_uid, b"42")
        self.assertEqual(read(), [])
        self.assertEqual(reader.fetches, 1)
        reader.epoch = b"2"
        self.assertEqual(read()[0].intern_uid, b"42")
        self.assertEqual(reader.fetches, 2)

    def test_recruiting_bot(self):
        for name in [
            "实习生复试安排",
            "录用 Offer",
            "Your INTERVIEW invitation",
            "补充材料通知",
            "下一轮测评",
        ]:
            msg = EmailMessage()
            msg["From"] = "system@company.local"
            msg["Subject"] = name
            msg["Auto-Submitted"] = "auto-generated"
            self.assertEqual(
                post.classify(msg, [], self.c["邮箱"])[0], "待核对 · 面试或进度"
            )
        msg = EmailMessage()
        msg["From"] = "sender@company.local"
        msg["Subject"] = "内部采购招标通知"
        self.assertIsNone(post.classify(msg, [], self.c["邮箱"]))

    def test_due_after_refresh(self):
        self.d.add(JD)
        before = post.compose

        def changed(*args, **kwargs):
            m = before(*args, **kwargs)
            (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nMOVED\n%%EOF")
            return m

        with patch("post.compose", side_effect=changed):
            self.send()
        self.assertEqual(len(self.out.letters), 0)
        self.send()
        self.assertEqual(self.read(), "待勘误")

    def test_contact_lock(self):
        self.d.add(JD)
        before = post.compose

        def changed(*args, **kwargs):
            m = before(*args, **kwargs)
            self.d.q("update jobs set addr='other@company.local' where state='待发'")
            return m

        with patch("post.compose", side_effect=changed):
            self.send()
        self.assertEqual(len(self.out.letters), 0)
        self.assertEqual(self.read(), "待发")

    def test_cc(self):
        self.d.add(JD + "\n请抄送至 copy@company.local")
        self.assertEqual(self.read(), "待勘误")
        self.assertEqual(self.read("addr"), "sandbox@company.local,copy@company.local")
        with self.assertRaises(ValueError):
            self.d.edit(1, "sandbox@company.local", "主题", "附件.pdf", "正文")
        with self.assertRaises(ValueError):
            self.d.edit(
                1,
                "copy@company.local,sandbox@company.local",
                "主题",
                "附件.pdf",
                "正文",
            )
        self.d.edit(1, self.read("addr"), "主题", "附件.pdf", "正文")
        self.send()
        self.assertEqual(len(self.out.letters), 1)
        self.assertEqual(str(self.out.letters[0]["To"]), "sandbox@company.local")
        self.assertEqual(str(self.out.letters[0]["Cc"]), "copy@company.local")
        self.assertFalse(letters.carbon_copy(JD + "\n无需抄送 copy@company.local"))

    def test_two_addresses_requires_review(self):
        s = JD.replace(
            "sandbox@company.local",
            "r1@company.local；r2@company.local（请一封邮件中输入此两个邮箱地址）",
        )
        self.d.add(s)
        self.assertEqual(self.read(), "待勘误")
        a = self.read("addr")
        self.assertEqual(a, "r1@company.local,r2@company.local")
        with self.assertRaises(ValueError):
            self.d.edit(
                1, "r1@company.local,other@company.local", "title", "a.pdf", "hello"
            )
        self.d.edit(1, a, "title", "a.pdf", "hello")
        self.send()
        self.assertEqual(len(self.out.letters), 1)
        self.assertEqual(
            str(self.out.letters[0]["To"]), "r1@company.local, r2@company.local"
        )
        r = EmailMessage()
        r["Subject"] = "已收到"
        r["From"] = "r2@company.local"
        r["Message-ID"] = "<x@y>"
        self.d.scan(self.c, Inbox([r]))
        self.assertEqual(self.d.q("select kind from alerts").fetchone()[0], "招聘回信")
        self.d.add(JD.replace("sandbox", "r2"))
        self.clock.return_value += timedelta(minutes=3)
        self.send()
        self.assertEqual(len(self.out.letters), 1)

    def test_shared_header(self):
        raw = "实习|示例证券实习生招聘\n简历投递邮箱：demo@company.local\n请在邮件标题及简历标题署名应聘的职位＋学校＋专业＋姓名\n一、销售实习生\n主要职责：沟通\n二、投研实习生\n主要职责：研究\n三、固收实习生\n主要职责：研究债券"
        self.assertEqual(self.d.add(raw), 3)
        self.assertEqual(self.read("role", 2), "示例证券投研实习生")
        self.assertEqual(
            self.read("subject", 2), "示例证券投研实习生+测试学校+统计学+测试人"
        )
        self.assertEqual(self.read(n=1), "备选")
        self.assertEqual(self.read(n=2), "待发")
        self.assertEqual(self.read(n=3), "备选")

    def test_lanes(self):
        import triage

        j = self.analyze(
            "示例证券金融行业研究实习生\n只收网申 https://campus.example.com/abc\n截止时间：2027年1月7日"
        )
        self.assertEqual(triage.lane(j, self.t.date()), "需要网申")
        self.assertTrue(triage.matches(j, "三天内截止", self.t.date()))
        self.assertEqual(triage.links(j["raw"]), ["https://campus.example.com/abc"])
        self.assertEqual(triage.lane(j, self.t.date() + timedelta(days=4)), "已过期")
        self.assertEqual(
            triage.links("http://bad.org https://bad@site.com javascript:foo"), []
        )

    def test_website_issue(self):
        self.d.issue("https://host.invalid", "页面受限")
        self.d.issue("https://host.invalid", "页面受限")
        self.assertEqual(self.d.q("select count(*) from issues").fetchone()[0], 1)
        self.d.issue("https://host.invalid")
        self.assertEqual(self.d.q("select count(*) from issues").fetchone()[0], 0)

    def test_article_queue(self):
        feed = "https://mp.weixin.qq.com/s/aBcDeF-234"
        self.d.add("机构招聘分享 " + feed + "?from=timeline", "微信通知 · 授权群")
        self.d.add(feed, "邮箱补充")
        self.assertTrue(self.d.has_articles())
        self.assertEqual(self.d.q("select count(*) from articles").fetchone()[0], 1)
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 0)
        with patch("sources.fetch", return_value=b"<html>captcha</html>"):
            self.d.article_batch(self.c)
        self.assertFalse(self.d.has_articles())
        self.assertEqual(self.d.q("select state from articles").fetchone()[0], "待补录")
        self.assertEqual(self.d.q("select target from issues").fetchone()[0], feed)
        data = '<h1 id="activity-name">华泰证券新能源行研实习生</h1><main id="js_content"><p>参与行业研究，维护上下游价格表</p><p>投递邮箱：sandbox@company.local</p></main>'
        with patch("sources.fetch", return_value=data.encode()) as f:
            self.d.article_batch(self.c, True)
            self.d.article_batch(self.c, True)
            f.assert_called_once_with(feed)
        self.assertEqual(self.read(), "待勘误")
        self.assertEqual(self.read("addr"), "sandbox@company.local")
        self.assertFalse(self.d.has_articles())
        self.assertEqual(self.d.q("select count(*) from issues").fetchone()[0], 0)
        self.assertEqual(
            sources.article_links("https://mp.weixin.qq.com.evil.example/s/123456"), []
        )
        self.assertEqual(
            sources.article_links(
                "https://mp.weixin.qq.com/s?__biz=ax&mid=12&idx=1&sn=ac&session=ignored"
            ),
            ["https://mp.weixin.qq.com/s?__biz=ax&mid=12&idx=1&sn=ac"],
        )

    def test_jd_document_and_supplement(self):
        import io
        import zipfile
        from xml.sax.saxutils import escape

        import sheets

        buf = io.BytesIO()
        raw = "".join(
            "<w:p><w:r><w:t>" + escape(x) + "</w:t></w:r></w:p>"
            for x in JD.splitlines()
        )
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="urn:w"><w:body>' + raw + "</w:body></w:document>",
            )
        self.assertEqual(sheets.document(buf.getvalue()), JD)
        message = EmailMessage()
        message["Subject"] = "[JD]"
        message["From"] = "assistant@company.local"
        message.set_content("请处理附件。")
        message.add_attachment(
            buf.getvalue(),
            maintype="application",
            subtype="octet-stream",
            filename="../../outside.docx",
        )
        message.add_attachment(
            b"untouched",
            maintype="application",
            subtype="octet-stream",
            filename="not-a-jd.exe",
        )
        with patch("sources.fetch", side_effect=AssertionError("不应访问网络")):
            data, warning = sources.message_jobs(message)
        self.assertEqual(data, JD)
        self.assertIn("不支持", warning)
        self.assertFalse((self.root / "outside.docx").exists())

    def test_supplement_ignored_unlisted_sender(self):
        m = EmailMessage()
        m["From"] = "other@company.local"
        m["Subject"] = "[JD] 未登记"
        m["Message-ID"] = "<not-a-contributor@company.local>"
        m.set_content(JD)
        with patch("post.supplement", side_effect=AssertionError("不应读取")):
            self.d.scan(self.c, Inbox([m]))
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 0)

    def test_wechat_posters(self):
        sample = b'<h1 id="activity-name">Test</h1><div id="js_content"><img data-w="640" data-src="https://mmbiz.qpic.cn/a/b"><img src="https://other.invalid/a.jpg"></div>'
        with (
            patch("sources.fetch", side_effect=[sample, b"png"]) as get,
            patch("local_ocr.read", return_value=JD) as ocr,
        ):
            content = sources.read_article("https://mp.weixin.qq.com/s/Fake102")
        self.assertEqual(get.call_count, 2)
        ocr.assert_called_once_with(b"png")
        self.assertIn(JD, content)
        self.assertNotIn("other.invalid", content)

    def test_exports(self):
        text = (
            "张三 2026-12-20 15:43:13\n普通内容\n小李 2026-12-23 15:12:13\n"
            + JD
            + "\n[2026-12-24 08:55:01]\n无关内容"
        )
        self.assertEqual(sources.job_messages(text), JD)
        self.assertEqual(
            sources.job_messages('{"Content":"证券行研实习"}\n{"msg":"群活动"}', True),
            "证券行研实习",
        )
        self.assertEqual(
            sources.job_messages(
                '时间,消息内容\n1,无关对话\n2,"' + JD + '"', is_csv=True
            ),
            JD,
        )
        with self.assertRaises(ValueError):
            sources.job_messages("时间,消息类型\n1,1", is_csv=True)

    def test_joint_listing(self):
        from bs4 import BeautifulSoup

        raw = "公司名称：样例资本\n工作性质：全职\n工作内容描述\n投资经理｜北京\n负责主持投决\n实习投资助理｜在校生可投\n协助行业研究\n请将简历发送至 test@company.local\n样例资本 招聘简章.pdf"
        title, info, reason = sources.mixed_internship(
            "样例资本投资经理、实习投资助理",
            raw,
            BeautifulSoup("<html></html>", "html.parser"),
            "https://example.com/jobs",
        )
        self.assertEqual(title, "样例资本 · 实习投资助理")
        self.assertNotIn("主持投决", info)
        self.assertEqual(
            self.d.add(
                title
                + "\n"
                + info
                + "\n【实习附件】\n3.表现优异者可推荐到券商实习。\n投递邮箱:test@company.local\n截止日期：2027-01-29"
            ),
            1,
        )
        self.assertEqual(self.read("due"), "2027-01-29")
        self.assertEqual(self.read("role"), title)

    def test_website_layout(self):
        html = '<footer>投递邮箱: fake@company.local</footer><article><p>某证券研究所通信实习生</p><a href="/jobs/apply?id=8">立即申请</a></article>'
        result = sources.html_text(html, "article", "https://company.local/jd")
        self.assertNotIn("fake@", result)
        self.assertIn("https://company.local/jobs/apply?id=8", result)
        with self.assertRaises(ValueError):
            sources.html_text(html, ".this-selector-changed")
        self.assertIn(
            "desk@company.local",
            sources.html_text('<a href="mailto:desk@company.local">发送简历</a>'),
        )

    def test_list_pages(self):
        from bs4 import BeautifulSoup

        main = BeautifulSoup(
            '<a href="?page=2">2</a><a href="http://127.0.0.1/page=3">3</a><a href="?page=9">9</a>',
            "html.parser",
        )
        with patch("sources.fetch", return_value=b'<a href="pos1">OK</a>') as fetch:
            docs = list(
                sources.listing_pages(
                    main, "https://site.local/jobs", {"pages": 4}, lambda *a: None
                )
            )
            self.assertEqual(len(docs), 2)
            fetch.assert_called_once_with("https://site.local/jobs?page=2")

    def test_shared_announcement(self):
        names = ["销售" + str(i) + "实习生" for i in range(17)] + [
            "行业研究实习生",
            "投研实习生",
            "股票研究实习生",
            "商品研究实习生",
        ]
        text = (
            "示例基金2027年实习计划\n"
            + "\n".join("【" + x + "】\n调研与数据分析。" for x in names)
            + "\n【简历投递】\n邮箱：sandbox@company.local\n邮件标题：岗位-姓名-毕业院校-毕业年份"
        )
        self.assertEqual(self.d.add(text), 21)
        self.assertEqual(
            self.d.q("select count(*) from jobs where state='备选'").fetchone()[0], 20
        )
        self.assertEqual(
            self.read("subject", 20), "股票研究实习生-测试人-测试学校-2030"
        )
        self.assertEqual(self.read(n=20), "待发")
        other = self.d.q("select * from jobs where id=18").fetchone()
        self.d.edit(
            18, other["addr"], other["subject"], other["filename"], other["body"]
        )
        self.assertEqual(self.read(n=20), "备选")
        self.send()
        self.assertEqual(len(self.out.letters), 1)
        self.assertIn("行业研究实习生", str(self.out.letters[0]["Subject"]))

    def test_raw_templates(self):
        a = self.analyze(
            "示例基金 · 人力资源实习生\n将简历发送至demo@company.local（简历命名格式：应聘岗位+姓名+实习期限）。"
        )
        self.assertEqual(a["filename"], "人力资源实习生+测试人+3~6个月.pdf")
        self.assertEqual(a["state"], "待发")
        self.assertEqual(
            self.analyze(
                "示例基金 · 金融管培生\n公司名称：示例基金\n工作性质：实习\n招聘人数：3人\n投递邮箱：test@company.local"
            )["role"],
            "示例基金 · 金融管培生",
        )

    def test_historical_hints(self):
        import style_samples

        m = EmailMessage()
        m["Subject"] = "证券研究所实习申请"
        m["From"] = self.c["邮箱"]
        m.set_content(
            "老师您好！\n旧公司信息和敏感数据\n感谢您抽时间阅读我的简历！\n测试人\n000"
        )
        self.assertEqual(
            style_samples.common([m], self.c),
            ("老师您好！", "感谢您抽时间阅读我的简历！", 1),
        )
        m.set_content("李老师您好！\n感谢您抽空阅读，我可以每周实习5天。")
        self.assertEqual(style_samples.common([m], self.c), ("", "", 0))
        m.replace_header("From", "private@other.local")
        m.set_content("老师您好！\n感谢您抽时间阅读我的简历！")
        self.assertEqual(style_samples.common([m], self.c), ("", "", 0))

    def test_historical_cc_dedup(self):
        m = EmailMessage()
        m["To"] = "first@company.local"
        m["Cc"] = "sandbox@company.local"
        m["Subject"] = "旧实习投递-测试人-研究所"
        self.assertEqual(self.d.prior_mail(m, self.c), 1)
        self.assertEqual(self.d.prior_mail(m, self.c), 0)
        self.d.add(JD)
        self.send()
        self.assertEqual(len(self.out.letters), 0)
        self.assertEqual(self.read(), "待勘误")
        self.assertNotIn("测试人", self.d.q("select role from history").fetchone()[0])

    def test_next_day_and_health(self):
        import status

        self.assertIn("14:05", status.next_window(self.c, self.t.replace(hour=12)))
        self.assertIn(
            "01 月 11 日", status.next_window(self.c, self.t.replace(day=8, hour=17))
        )
        self.assertEqual(
            status.next_window(self.c, self.t.replace(month=2)), "有效期内无下一时段"
        )
        path = self.root / "report.txt"
        status.save(self.d, self.c, path)
        report = path.read_text(encoding="utf-8-sig")
        for k in ["姓名", "学校", "邮箱", "接收通知"]:
            self.assertNotIn(self.c[k], report)
        self.assertIn("需配置", report)

    def test_concurrent_same_import(self):
        from concurrent.futures import ThreadPoolExecutor

        def receive(n):
            d = Desk(self.root)
            try:
                return d.add(JD)
            finally:
                d.close()

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(receive, range(48))), 1)
        self.assertEqual(self.d.q("pragma integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 1)

    def test_natural_date_and_exposure(self):
        import review

        self.d.add(JD + "\n<script>should_not_run()</script>")
        target = self.root / "review.html"
        review.report(self.d, target)
        self.assertNotIn("<script>", target.read_text(encoding="utf8"))
        self.assertIn("优先岗位", target.read_text(encoding="utf8"))

    def test_shared_preview_filters_do_not_embed_labels_in_css(self):
        import review

        rows = [
            dict(track="行研", side="卖方", market="二级", org="证券"),
            dict(
                track="</option><script>stop()</script>",
                side="买方",
                market="一级",
                org="基金",
            ),
            dict(track="行研", side="买方", market="二级", org="基金"),
        ]
        markers = ["f0"] * len(rows)
        styles = []
        panel = review.facets(rows, markers, styles)
        self.assertEqual(panel.count("<select "), 4)
        self.assertNotIn("<script>", panel)
        self.assertNotIn("stop()", "".join(styles))
        self.assertIn("行研 · 2", panel)
        self.assertEqual(
            [n for n, r in enumerate(markers) if {"x0_0", "x1_0"} <= set(r.split())],
            [2],
        )
        self.assertTrue(all("details:not(" in s for s in styles))


if __name__ == "__main__":
    unittest.main()
