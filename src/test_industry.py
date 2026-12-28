"""合成行业 JD 验证内容匹配。只用匿名设置，不连接邮箱和网站。"""

import json
from datetime import date
from pathlib import Path
from unittest import TestCase

import industry_voice
import letters


class Industry(TestCase):
    def setUp(self):
        self.c = json.loads(
            (Path(__file__).parent / "sample.json").read_text(encoding="utf8")
        )
        self.t = date(2027, 1, 1)

    def render(self, name, extra="", org="示例证券"):
        raw = (
            f"{org}研究所{name}行业研究实习生\n岗位职责：进行公司研究、更新盈利预测。\n要求硕士或博士，实习时长六个月及以上。\n简历投递至 hr@company.local\n"
            + extra
        )
        return letters.analyze(raw, self.c, self.t)

    def test_distinct_questions_by_sector(self):
        cases = {
            "食品饮料": "终端消费者",
            "消费组": "同店",
            "半导体": "库存周期",
            "电子组": "单机价值量",
            "医药": "支付政策",
            "新能源汽车": "车型",
            "锂电": "电芯",
            "电新": "中标价格",
            "机械设备": "设备商",
            "银行组": "净息差",
            "非银金融": "赔付",
            "信用债": "有息债务",
            "固收组": "收益率曲线",
            "互联网组": "商户端",
            "软件服务": "续费",
            "农林牧渔": "产量",
            "交运组": "运价",
            "房地产": "收入结转",
        }
        cores = set()
        for name, expected in cases.items():
            with self.subTest(name=name):
                j = self.render(name)
                self.assertEqual(j["state"], "待发")
                self.assertGreaterEqual(j["score"], 100)
                body = j["body"]
                for text in (expected, "大二", "一月中下旬", "3~6个月", "2030年毕业"):
                    self.assertIn(text, body)
                self.assertNotIn("研究生毕业", body)
                self.assertNotIn("待填", body)
                self.assertFalse(
                    any(
                        bad in body
                        for bad in (
                            "。。",
                            "我愿意我",
                            "老师您好！老师您好",
                            "的的",
                            "硕士在读",
                        )
                    )
                )
                cores.add(body.split("实习生。", 1)[-1])
        self.assertEqual(len(cores), len(cases))

    def test_ambiguity_and_off_topic(self):
        for title in (
            "示例证券投研实习生",
            "示例证券农业银行业务研究岗",
            "示例证券研究所新能源组行政实习生",
            "投研部软件服务产品运营",
            "公司债券信用量化研究",
            "消费组与医药组研究助理",
        ):
            self.assertIsNone(
                industry_voice.choose(title, "岗位，条件包含半导体或计算机等专业背景")
            )
        self.assertIsNone(
            industry_voice.choose("示例证券行业研究助理", "研究方向：地产组和非银金融")
        )
        self.assertIn(
            "新能源项目",
            industry_voice.choose("示例证券行业研究实习生", "主要覆盖光伏与储能方向")[
                0
            ],
        )
        self.assertIn(
            "半导体", industry_voice.choose("半导体行业研究组", "重点跟踪汽车")[0]
        )
        self.assertEqual(self.render("互联网组", org="美团")["state"], "排除")

    def test_user_style_and_strict_format_win(self):
        self.c["写信偏好"] = [
            {
                "匹配": "信用债",
                "动机": "我希望从实习中学习信用研究。",
                "个人经历": "我做过财务分析。",
                "想做的工作": "整理募集说明书",
            }
        ]
        j = self.render("信用债")
        self.assertIn("我希望从实习中学习信用研究。", j["body"])
        self.assertNotIn("受限现金", j["body"])
        j = self.render("医药", "邮件正文仅填写：姓名+学校+年级+到岗时间+实习时长")
        self.assertNotIn("支付政策", j["body"])
        self.assertIn("一月中下旬", j["body"])
        self.assertIn("3~6个月", j["body"])
        self.assertNotIn("请教", j["body"])
