"""使用纯合成岗位检查标题展示和发信复核的边界。"""

import unittest
from datetime import date
from unittest.mock import patch

import letters
import trusted_routes
import wx_entries

PROFILE = {
    "姓名": "示例同学",
    "学校": "模拟大学",
    "年级": "大二",
    "专业": "经济学",
    "电话": "000",
    "邮箱": "person@example.invalid",
    "到岗": "一月中下旬",
    "时长": "3~6个月",
    "每周": "四天",
    "毕业": "2030年毕业",
    "城市": "上海",
    "金融机构": "证券|券商|基金|银行|资产|资本|研究所",
    "排除": "模拟网络公司",
    "优先": "行研|投研|研究所|股权",
}


class Heading(unittest.TestCase):
    def test_approved_source_can_only_release_the_complete_role(self):
        today = date(2026, 12, 27)
        group = "虚构实习群"
        origin = ("群窗口", group)
        address = "jobs@fiction.local"
        profile = {
            **PROFILE,
            "独立群窗口": True,
            "独立群窗口名单": [group],
            "允许自动投递域名": ["fiction.local"],
            "已确认收件地址": [address],
            "接收通知": "helper@fiction.local",
            "补充放行规则": [[*origin, "青谷证券", address]],
        }
        trusted_routes.validate(profile)
        tail = (
            "\n岗位职责：跟踪上市公司，维护行业数据库，协助撰写研究报告并整理会议纪要。"
            "\n简历投递邮箱：jobs@fiction.local\n投递截止时间：2027年1月18日"
        )
        title = "青谷证券研究所行研实习生"
        for heading, release in (
            (title + "\n岗位福利：可以开具实习证明", True),
            ("青谷证券研究所实习生可享班车和餐补", False),
            ("青谷证券研究所可开具实习证明", False),
            (title + "（内容已折叠）", False),
        ):
            with self.subTest(heading=heading):
                item = letters.analyze(heading + tail, profile, today, trusted_routes.WINDOW)
                self.assertEqual(item["state"], "待勘误")
                permit = trusted_routes.eligible(profile, origin, item, today)
                self.assertEqual(bool(permit), release)

    def test_benefit_fragments_are_neither_ready_nor_standalone_bubbles(self):
        for fragment in (
            "青谷证券研究所可开具实习证明",
            "青谷证券研究所实习期间包午餐",
            "青谷证券研究所实习生可享班车和餐补",
            "青谷证券研究所为实习生购买保险",
            "青谷证券研究所实习生可获得一对一带教",
            "4.优秀实习生有机会获得证券研究所留用机会",
        ):
            with self.subTest(fragment=fragment):
                raw = fragment + "\n简历投递：jobs@fiction.local"
                item = letters.analyze(raw, PROFILE, date(2026, 12, 27))
                self.assertEqual(item["state"], "待勘误")
                self.assertIn("招聘信息不完整", item["reason"])
                scan = wx_entries._scan(
                    "group", "虚构实习群", raw, "", None, PROFILE, single_bubble=True
                )
                self.assertFalse(scan.parts)
                self.assertTrue(scan.warnings)

    def test_folded_titles_and_separate_truncation_labels_stay_held(self):
        for marker in ("…", "...", "（内容已折叠）", "\n点击展开全文", "\n原文已截断", "\n工作职责：跟踪公司…"):
            with self.subTest(marker=marker):
                raw = "青谷证券研究所行研实习生" + marker + "\n投递邮箱：jobs@fiction.local"
                scan = wx_entries._scan(
                    "group", "虚构实习群", raw, "", None, PROFILE, single_bubble=True
                )
                self.assertTrue(scan.warnings)
                self.assertEqual(len(scan.parts), 1)
                for text in (raw, scan.parts[0]):
                    item = letters.analyze(text, PROFILE, date(2026, 12, 27))
                    self.assertEqual(item["state"], "待勘误")
                    self.assertIn("招聘信息不完整", item["reason"])

    def test_complete_job_owns_its_benefits_without_extra_warning(self):
        title = "青谷证券研究所医药行研实习生"
        for body in (
            "\n工作职责：维护数据库。\n【实习福利】\n实习生可享班车和餐补",
            "\n工作内容：撰写行业报告。\n为正式实习生，签订实习合同，发放实习工资。",
            "\n青谷证券研究所实习生可获得一对一带教\n可开具实习证明",
            "（可开具实习证明）\n工作职责：跟踪医药行业数据。",
        ):
            with self.subTest(body=body):
                raw = title + body + "\n投递邮箱：jobs@fiction.local"
                scan = wx_entries._scan(
                    "group", "虚构实习群", raw, "", None, PROFILE, single_bubble=True
                )
                self.assertFalse(scan.warnings)
                self.assertEqual(scan.parts, [letters.norm(raw)])
                item = letters.analyze(raw, PROFILE, date(2026, 12, 27))
                self.assertEqual((item["role"], item["state"]), (title, "待发"))
                self.assertTrue(item["subject"].startswith(title + "-"))
                self.assertEqual(item["filename"], f"示例同学-模拟大学-{title}.pdf")

    def at_site(self, title, *, benefits=True, extra=""):
        raw = (
            title + "\n岗位职责：协助个股覆盖、模型搭建和行业报告撰写。\n"
            "任职要求：硕士优先，至少六个月。\n"
        )
        if benefits:
            raw += "实习福利：\n为正式实习生，签订实习合同，发放实习工资、餐补及实习证明。\n"
        raw += "投递邮箱：jobs@fiction.local" + extra
        today = date(2026, 12, 27)
        with patch.object(letters, "_site_heading", side_effect=lambda _, role: role):
            previous = letters.analyze(raw, PROFILE, today)
        item = letters.analyze(raw, PROFILE, today)
        for key in ("raw", "addr", "score", "due", "state", "reason"):
            self.assertEqual(item[key], previous[key], key)
        self.assertEqual(item["raw"], letters.norm(raw))
        return item

    def test_first_line_site_takes_precedence_over_stipend(self):
        for site in ("北上深", "北上广深", "上海/北京", "北京 / 广州", "深圳"):
            with self.subTest(site=site):
                item = self.at_site("【新材料研究部】实习生@" + site)
                name = "新材料研究部实习生 · " + site.replace(" ", "")
                self.assertEqual(item["role"], name)
                self.assertTrue(item["subject"].startswith(name + "-"))
                self.assertEqual(item["filename"], "示例同学-模拟大学-" + name.replace("/", "-") + ".pdf")
                self.assertIn("新材料研究部实习", item["body"])
                self.assertNotIn("实习工资", item["body"])
                self.assertEqual(item["state"], "待勘误")
                self.assertEqual(item["addr"], "jobs@fiction.local")
                self.assertIn("@" + site, item["raw"])
                self.assertIn("硕士优先", item["raw"])

    def test_at_site_fallback_and_explicit_naming(self):
        item = self.at_site(
            "【云溪证券研究所】行研实习生 ＠ 上海／北京",
            benefits=False,
            extra="\n邮件标题：姓名-学校-毕业时间\n附件命名：姓名-学校-年级",
        )
        self.assertEqual(item["role"], "云溪证券研究所行研实习生 · 上海/北京")
        self.assertEqual(item["subject"], "示例同学-模拟大学-2030年毕业")
        self.assertEqual(item["filename"], "示例同学-模拟大学-大二.pdf")
        self.assertEqual(item["state"], "待勘误")
        self.assertIn("核对岗位名称", item["reason"])
        dynamic = self.at_site(
            "【新材料研究部】实习生@北上深",
            extra="\n邮件标题和简历命名：岗位全称-姓名",
        )
        self.assertEqual(dynamic["subject"], "新材料研究部实习生-示例同学")
        self.assertEqual(dynamic["filename"], dynamic["subject"] + ".pdf")

    def test_email_mentions_and_other_role_fields_are_not_sites(self):
        fallback = "为正式实习生,签订实习合同"
        for suffix in (
            "张老师", "投研团队", "上海团队", "北京/上海组", "example.invalid",
            "上海.com", "上海@北京", "北上深 帮忙转发", "上海/张老师",
        ):
            title = "【新材料研究部】实习生@" + suffix
            self.assertEqual(letters._site_heading(title, fallback), fallback)
        for title in ("投递邮箱：hr@fiction.local", "实习生@北京", "请联系研究实习生@上海"):
            self.assertEqual(letters._site_heading(title, fallback), fallback)
        stated = "云溪证券研究所新能源研究组实习生"
        self.assertEqual(letters._site_heading("【新材料研究部】实习生@上海", stated), stated)

    def compare(self, title, extra=""):
        text = (
            title + "\n工作内容：协助分析上市公司与行业数据。\n"
            "投递邮箱：jobs@fiction.local" + extra
        )
        today = date(2026, 12, 27)
        with patch.object(letters, "_display_role", side_effect=lambda value: value):
            previous = letters.analyze(text, PROFILE, today)
        result = letters.analyze(text, PROFILE, today)
        for key in ("raw", "addr", "state", "score", "due", "reason"):
            self.assertEqual(result[key], previous[key], key)
        self.assertEqual(result["raw"], letters.norm(text))
        return result, previous

    def test_default_titles_follow_the_clean_heading(self):
        for title, expected, extra in (
            (
                "【北京/上海】【上海某券商】债务融资总部ABS项目实习生招聘",
                "上海某券商债务融资总部ABS项目实习生",
                "北京/上海",
            ),
            ("1、上海市区投行项目现场实习", "上海市区投行项目现场实习", "1、"),
            (
                "【急招，需近期立即到岗】云溪资产股权投资实习生",
                "云溪资产股权投资实习生",
                "需近期立即到岗",
            ),
            (
                "【云溪固收|急招】日常实习生，尽快安排面试",
                "云溪固收 · 日常实习生",
                "尽快安排面试",
            ),
            ("【云溪机械】诚邀实习生", "云溪机械实习生", "诚邀"),
        ):
            with self.subTest(title=title):
                result, _ = self.compare(title)
                self.assertEqual(result["role"], expected)
                self.assertTrue(result["subject"].startswith(expected + "-"))
                self.assertEqual(
                    result["filename"], f"示例同学-模拟大学-{expected}.pdf"
                )
                self.assertNotIn(extra, result["body"].split("\n\n")[1])

    def test_employer_template_and_old_review_marker_stay_intact(self):
        item, previous = self.compare(
            "【急招，需近期立即到岗】云溪资产股权投资实习生",
            "\n邮件标题：姓名-学校-毕业时间\n附件命名：姓名-学校-年级",
        )
        self.assertEqual(item["subject"], previous["subject"])
        self.assertEqual(item["filename"], previous["filename"])
        self.assertEqual(item["subject"], "示例同学-模拟大学-2030年毕业")
        self.assertEqual(item["filename"], "示例同学-模拟大学-大二.pdf")
        self.assertIn("核对岗位名称", item["reason"])
        self.assertEqual(item["state"], "待勘误")

    def test_ambiguous_prefixes_and_real_words_are_untouched(self):
        for name in (
            "上海证券投行项目实习生",
            "远程/上海云溪证券研究所新兴产业组实习生",
            "3C研究部实习生",
            "2027届机械行业研究实习生",
            "3.5小时研究助理实习",
            "云溪证券人力资源面试安排实习生",
            "云溪研究所实习生,尽快安排面试后签约",
            "云溪证券面试运营助理",
        ):
            self.assertEqual(letters._display_role(name), name)
        self.assertEqual(
            letters._display_role("上海上海证券行研实习生"), "上海证券行研实习生"
        )

    def test_exclusions_and_employer_qualifications_do_not_change(self):
        excluded, _ = self.compare("模拟网络公司诚邀实习生")
        self.assertEqual(excluded["state"], "排除")
        item, _ = self.compare(
            "云溪证券研究所诚邀实习生", "\n任职要求：硕士优先，每周五天，至少六个月。"
        )
        self.assertIn("硕士优先", item["raw"])
        self.assertIn("至少六个月", item["raw"])


if __name__ == "__main__":
    unittest.main()
