"""同名岗位分开表达。原始标题和资格提示不能被改掉。"""

from datetime import date
from pathlib import Path
import json
import unittest

import letters
import research_voice
import voice


class WritingByDuties(unittest.TestCase):
    def setUp(self):
        self.c = json.loads(
            (Path(__file__).parent / "sample.json").read_text(encoding="utf8")
        )

    def job(self, role, work, extra=""):
        return letters.analyze(
            f"示例证券 · {role}\n工作内容：{work}\n原文条件：硕士优先，实习六个月以上。\n请将简历投至 hr@company.local\n{extra}",
            self.c,
            date(2026, 12, 26),
        )

    def test_evidence_by_task(self):
        pairs = [
            (
                "研究岗实习生 J14112",
                "汇总股票和商品市场数据，参与抽样与回归分析。",
                "收盘时间",
            ),
            ("研究岗实习生 J14114", "运用人工智能工具分析金融市场走势。", "原始公告"),
            ("量化策略实习生", "根据股票和期货数据检验基本面假设。", "量价"),
            ("量化研究实习生", "研究海内外金融市场、因子与策略模型。", "经济含义"),
            ("量化研究实习生", "建立股票收益预测模型并检验选股结果。", "训练和检验"),
            (
                "权益研究实习生",
                "整理财务数据、公司经营指标，跟踪上市公司。",
                "经营指标",
            ),
            ("行业研究实习生", "参与调研，整理行业竞争格局。", "调研提纲"),
            ("分析师助理（建筑建材行研实习）J14113", "整理电话会议纪要。", "回款情况"),
            ("宏观研究实习生", "维护基础数据，配合模型和图表更新。", "公布日"),
        ]
        for role, work, token in pairs:
            with self.subTest(role=role, work=work):
                j = self.job(role, work)
                for word in (token, "大二", "2030年毕业", "一月中下旬", "3~6个月"):
                    self.assertIn(word, j["body"])
                self.assertNotIn("硕士", j["body"])
                self.assertNotIn("六个月以上", j["body"])
                if "J14114" in role:
                    self.assertNotIn("持续付费", j["body"])
                    self.assertIn("编号 J14114", j["body"])
                    self.assertIn("J14114", j["role"])

    def test_keep_application_codes(self):
        examples = [
            ("研究岗实习生 J14114", "研究实习岗位（编号 J14114）"),
            (
                "首席经济学家办公室项目实习生（宏观研究）J20004",
                "首席经济学家办公室项目实习岗位（宏观研究，编号 J20004）",
            ),
            ("权益研究岗项目实习生（J19225）", "权益研究项目实习岗位（编号 J19225）"),
        ]
        for original, expected in examples:
            self.assertEqual(voice.application_name(original), expected)

    def test_ignore_missing_or_irrelevant_work(self):
        text = "通过 AI 分析金融市场，核对价格变化。"
        for role in (
            "AI行业研究",
            "研究部销售实习生",
            "人力资源实习生",
            "量化开发",
            "金融研究数据工程师",
        ):
            self.assertIsNone(research_voice.select(role, text))
        self.assertIsNone(
            research_voice.select(
                "研究助理", letters.duties("工作内容：整理周报。\n原文条件：" + text)
            )
        )
        self.assertIsNone(
            research_voice.select("量化研究实习", "熟悉量化研究，有相关经验。")
        )

    def test_specific_text_beats_questions(self):
        self.c["写信偏好"] = [
            {
                "匹配": "研究岗",
                "动机": "我喜欢跟踪行情。",
                "个人经历": "我在学校练习过数据处理。",
                "想做的工作": "认真整理数据",
            }
        ]
        kw = ("研究岗实习生 J14114", "利用 AI 工具分析金融市场。")
        body = self.job(*kw)["body"]
        self.assertNotIn("原始公告", body)
        self.assertIn("认真整理数据", body)
        limited = self.job(*kw, "邮件正文仅填写：姓名+学校+年级+到岗时间+实习时长")[
            "body"
        ]
        self.assertNotIn("认真整理数据", limited)
        self.assertIn("一月中下旬", limited)

    def test_department_and_prose(self):
        import opportunity

        cases = [
            (
                "投资银行业务总部-项目承做实习生",
                "参与 IPO、再融资和并购重组，配合财务分析和估值。",
                "申报材料",
            ),
            ("项目实习生-投资支持岗(J20034)", "拟投项目研判及尽职调查。", "商业计划书"),
            (
                "Project Intern-产品和量化组(J20045)",
                "跟踪监管和市场动态，参与衍生品产品创新。",
                "产品条款",
            ),
            ("固收交易实习生-2027寒假实习", "债券询价、交易和头寸管理。", "成交记录"),
            (
                "兴证资管-运营助理实习生",
                "协助编制资产管理报告和基金投资运作事项。",
                "报告期",
            ),
            ("资产管理部实习生", "基金业绩归因、产品遴选和择时。", "基准"),
            (
                "海外多资产交易项目实习生",
                "Monitor macroeconomic data and support due diligence.",
                "时区",
            ),
        ]
        for title, work, focus in cases:
            with self.subTest(title=title):
                j = self.job(title, work)
                self.assertIn(focus, j["body"])
                self.assertNotIn("净息差", j["body"])
                if title.startswith("投资银行"):
                    t = opportunity.classify(j["role"], j["raw"])
                    self.assertEqual(t["track"], "投行与并购")
                    self.assertNotIn("金融与地产", t["industry"])
