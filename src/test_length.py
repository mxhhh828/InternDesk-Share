"""篇幅与开头。全程使用示例资料，不联机。"""

import json
import re
from datetime import date
from pathlib import Path
from unittest import TestCase

import letter_size as size
import letters
import voice

BASE = "示例证券研究所 · 消费行研实习生\n工作职责：跟踪餐饮板块同店销售数据、协助开展行业深度研究。\n投递邮箱 hr@company.local\n"


class LetterLength(TestCase):
    def make(self, requirement, **extra):
        c = json.loads((Path(__file__).parent / "sample.json").read_text("utf-8"))
        c.update(extra)
        return letters.analyze(BASE + requirement, c, date(2026, 12, 26))

    def test_city_is_not_the_post_or_the_employer(self):
        raw = "上海证券 · 医药组行研实习生 · 北京/上海"
        self.assertEqual(voice.application_name(raw), "上海证券的医药组行研实习岗位（北京/上海）")
        self.assertEqual(size.focus(raw), "医药组行研实习")
        self.assertEqual(voice.application_name("北京银行 · 固收实习生"), "北京银行的固收实习岗位")
        self.assertIn("编号 J12004", voice.application_name("示例证券 · 研究岗实习生 J12004 · 北京"))
        self.assertIn("权益研究实习岗位（远程）", voice.application_name("示例基金 · 权益研究实习生·远程"))
        c = json.loads((Path(__file__).parent / "sample.json").read_text("utf-8"))
        raw += "\n每周整理数据，参与行业研究。硕士优先，须实习半年。\n请投递至 team@example.com\n邮件标题和简历命名：岗位全称-姓名-毕业年份"
        j = letters.analyze(raw, c, date(2026, 12, 26))
        self.assertTrue(j["subject"].startswith("医药组行研实习生-"))
        self.assertEqual(j["filename"], j["subject"] + ".pdf")
        self.assertIn("上海证券的医药组行研实习岗位（北京/上海）", j["body"])
        self.assertIn("3~6个月", j["body"])
        self.assertNotIn("硕士", j["body"])
        self.assertIn("北京/上海", j["role"])

    def test_short_and_long(self):
        for cap in (50, 100, 150, 200):
            item = self.make(f"邮件正文不超过{cap}个字")
            self.assertEqual(item["state"], "待勘误")
            self.assertLessEqual(len(item["body"]), cap)
            self.assertIn("3~6个月", item["body"])
            self.assertIn("一月中下旬", item["body"])
            self.assertNotIn("额外材料", item["reason"])
        x = self.make("邮件正文不少于300字")
        self.assertGreaterEqual(len(re.sub(r"\s", "", x["body"])), 300)
        self.assertIn("篇幅", self.make("邮件正文不得少于1500字")["reason"])

    def test_not_confused_with_attachments(self):
        for phrase in (
            "在岗期间要求写不少于500字的研究摘要",
            "邮件正文附报告（3000字以上）",
            "正文简要介绍。请另附500字以内的报告",
            "邮件中请说明实习时长。研究报告限500字",
        ):
            self.assertIsNone(size.parse(phrase))
        self.assertEqual(
            size.parse("邮件正文不超过100个字，另附不超过800字的作品")["max"], 100
        )
        self.assertEqual(size.parse("正文控制在 180 ～ 230 字")["min"], 180)
        self.assertEqual(size.parse("正文约 ５００ 字")["aim"], 500)
        self.assertEqual(size.parse("正文100字")["aim"], 100)
        self.assertEqual(size.parse("邮件正文少于100字")["max"], 99)
        self.assertEqual(size.parse("邮件正文不少于200字")["min"], 200)
        self.assertTrue(size.parse("正文限200字。邮件内容不超过100字")["conflict"])
        rule = size.parse("邮件正文不超过200字，申请动机限50字")
        self.assertEqual(rule["max"], 200)
        self.assertEqual(rule["segment"]["max"], 50)
        self.assertIn("分段", size.note(rule, "你好"))
        self.assertIn("回测", size.brief("量化策略研究实习生", "")[0])

    def test_do_not_replace_human_input(self):
        c = {
            "写信偏好": [
                {
                    "匹配": "消费",
                    "个人经历": "我曾经整理十家门店的开业时间和翻台记录。",
                    "动机": "我很好奇翻台率和选址的关系。",
                }
            ]
        }
        msg = self.make("正文限190字", **c)
        self.assertIn("翻台", msg["body"])
        self.assertNotIn("同店经营", msg["body"])
        empty = self.make("正文请留空\n正文不超过50字")
        self.assertEqual(empty["body"], "")
        short = self.make("正文不超过500字", 信件篇幅="精简")
        self.assertLess(len(short["body"]), len(self.make("正文不超过500字")["body"]))

    def test_named_position_only_in_letter(self):
        self.assertEqual(
            voice.application_name("示例投资有限公司 · 研究岗(实习生)"),
            "示例投资的研究实习岗位",
        )
        intro = voice.application_name(
            "示例投资 · 研究部 · 基金经理助理(校招) · 实习留用"
        )
        self.assertEqual(intro, "示例投资研究部的基金经理助理实习岗位")
        j = self.make("邮件标题：岗位全称-姓名")
        self.assertIn("消费行研实习岗位", j["body"])
        self.assertNotIn("实习岗位", j["subject"])
