"""跨来源精确匹配和列表访问边界。合成资料，禁止真实网络。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import application_links
import catalog
import desk
import import_desk
import market_jobs
import mail_purpose
import chat_export
import triage
import sources
import studio_api

UUID = "aaaaaaaa-0000-1111-2222-333333333333"
CICC = "https://cicc.zhiye.com/custom/projectxq?hideMenu=1&jc=3&jobAdId=" + UUID
OTHER = "https://cicc.zhiye.com/custom/summerxq?jc=4&hideMenu=1&jobAdId=" + UUID
DESCRIPTION = "https://www.ruyuejian.com/job/" + UUID
A = (
    "中金公司 · 权益研究项目实习生 J10240\n工作内容：分析上市公司经营指标和财报。\n网申入口："
    + CICC
)
B = (
    "中金公司 · 权益研究项目实习生（J10240）\n工作内容：跟踪行业数据，核查公司财务情况。\n岗位详情：https://example.org/jobs/11\n应聘方式：只接受网申，"
    + OTHER
)


class ApplicationLinks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        stop = patch("socket.socket", side_effect=AssertionError("不联网"))
        stop.start()
        self.addCleanup(stop.stop)
        root = Path(tmp.name)
        cfg = json.loads(
            (Path(__file__).parent / "sample.json").read_text(encoding="utf8")
        )
        cfg.update(来源=market_jobs.defaults(), 自动投递=False)
        (root / "设置.json").write_text(json.dumps(cfg), encoding="utf8")
        (root / "简历.pdf").write_bytes(b"%PDF-1.5\nsample\n%%EOF")
        self.c = desk.config(root)
        self.d = desk.Desk(root)
        self.addCleanup(self.d.close)

    def test_repeated_updates(self):
        d = self.d
        self.assertEqual(d.add(A, "来自手动摘录"), 1)
        d.q("update jobs set state='已手投',manual=1,body='已手改的句子' where id=1")
        prior = tuple(d.q("select * from jobs").fetchone())
        self.assertEqual(d.add(B, DESCRIPTION), 0)
        self.assertEqual(d.add(B, DESCRIPTION), 0)
        self.assertEqual([tuple(r) for r in d.q("select * from jobs")], [prior])
        s = studio_api.Service(d)
        s.dispatch("view", {})
        rec = s.dispatch("job", {"id": 1})
        self.assertEqual(len(rec["editions"]), 1)
        self.assertIn("核查公司", rec["editions"][0]["text"])
        self.assertEqual([r["url"] for r in rec["links"] if r["direct"]], [CICC])
        self.assertIn(DESCRIPTION, [r["url"] for r in rec["links"]])
        self.assertIn("https://example.org/jobs/11", [r["url"] for r in rec["links"]])

    def test_preview_rolls_back_and_commit_links(self):
        d = self.d
        d.add(A, DESCRIPTION)
        intake = import_desk.Inbox()
        seen = intake.preview(d, self.c, {"text": B})
        self.assertTrue(seen["items"][0]["sameOpening"])
        self.assertTrue(seen["items"][0]["exists"])
        self.assertEqual(d.q("select count(*) from application_refs").fetchone()[0], 0)
        intake.commit(d, self.c, {"nonce": seen["nonce"]})
        self.assertEqual(d.q("select count(*) from application_refs").fetchone()[0], 1)
        self.assertEqual(d.q("select count(*) from jobs").fetchone()[0], 1)

    def test_avoid_broad_merging(self):
        many = (
            A
            + "".join(f"\n资料：https://sample.org/page/{n}" for n in range(7))
            + "\n第二岗位："
            + OTHER.replace("aaaa", "cccc")
        )
        self.assertEqual(len(triage.links(many)), 8)
        self.assertFalse(application_links.target("中金公司 · 研究岗", many))
        self.assertTrue(
            application_links.target("权益研究项目实习生", "公司名称：中金公司\n" + A)
        )
        self.assertFalse(
            application_links.target("中金公司 · 研究岗", "公司名称：其他证券\n" + A)
        )
        self.assertFalse(application_links.target("另一公司 · 研究岗", A))
        self.assertFalse(
            application_links.target(
                "中金公司 · 研究岗", A + "\n" + CICC.replace("aaaa", "bbbb")
            )
        )
        self.assertFalse(application_links.target("中金公司 · 研究岗", A + "&other=1"))
        self.assertFalse(
            application_links.target(
                "中金公司 · 研究岗", A.replace("zhiye.com", "zhiye.com.example.org")
            )
        )
        self.assertFalse(application_links.target("中金公司 J23456 J23457", A))
        self.d.add(A)
        self.assertEqual(self.d.add(B.replace("J10240", "J11111")), 1)
        self.assertEqual(self.d.add(B.replace("aaaa", "cccc")), 1)

    def test_service_mailbox_does_not_receive_resume(self):
        cfg = {**self.c, "允许自动投递域名": ["company.local"]}
        addr = "tech@company.local"
        for notice in [
            "只支持官网投递，技术支持：",
            "不接受邮件，咨询：",
            "报名异常请将截图发送至：",
            "问题反馈请发送至：",
            "登录异常请联系：",
            "活动联系人：",
            "Apply online only. Contact: ",
        ]:
            with self.subTest(notice=notice):
                text = A.replace("网申入口", "简历投递") + "\n" + notice + addr
                item = desk.analyze(text, cfg, desk.now().date())
                self.assertFalse(item["addr"])
                self.assertNotEqual(item["state"], "待发")
                self.assertEqual(triage.lane(item, desk.now().date()), "需要网申")
                self.assertTrue(mail_purpose.block(text, addr))
        self.assertTrue(
            mail_purpose.block(A + "\n技术支持：" + addr, addr, manual=True)
        )
        self.assertTrue(mail_purpose.block(A + "\n只接受官网投递", addr, manual=True))
        link = A + "\n简历投递：https://sample.org/apply?contact=" + addr
        self.assertFalse(desk.analyze(link, cfg, desk.now().date())["addr"])
        self.assertTrue(mail_purpose.block(link, addr, manual=True))
        for notice in [
            "投递邮箱：\n",
            "请将简历发至",
            "Send your CV to ",
            "仅需一份简历，网申或发送简历至 ",
        ]:
            self.assertFalse(mail_purpose.block(A + "\n" + notice + addr, addr))

    def test_exclusive_update_holds_existing_queue(self):
        addr = "jobs@company.local"
        text = A + "\n也可将简历发送至 " + addr
        self.d.add(text, c={**self.c, "允许自动投递域名": ["company.local"]})
        row = self.d.q("select * from jobs").fetchone()
        self.assertEqual(row["state"], "待发", row["reason"])
        self.assertEqual(self.d.add(B), 0)
        row = self.d.q("select * from jobs").fetchone()
        self.assertEqual(row["state"], "待勘误")
        self.assertIn(
            "同岗补充", application_links.hold(self.d, row, addr, manual=False)
        )

    def test_older_message_cannot_revive_another_application(self):
        self.d.add(A, reason=chat_export.OLD_NOTE)
        self.d.add(B, DESCRIPTION)
        self.d.q("update jobs set state='已手投',manual=1 where id=2")
        self.assertEqual(self.d.add(A), 0)
        row = self.d.q("select * from jobs where id=1").fetchone()
        self.assertEqual(row["state"], chat_export.HISTORICAL)
        self.assertIn(
            "已有提交",
            application_links.hold(self.d, row, "jobs@company.local", manual=True),
        )
        self.assertEqual(application_links.lookup(self.d, row["uid"]), 2)
        preview = import_desk.Inbox().preview(self.d, self.c, {"text": A})
        self.assertEqual(preview["items"][0]["id"], 2)

    def test_supplement_credit_does_not_double_count(self):
        import intake
        import board

        d = self.d
        d.add(A)
        origin = intake.web(self.c["来源"][0], "公开列表", "示例轮次")
        for extra in ("", "原文的补充", "原文的补充"):
            self.assertEqual(d.add(B + "\n" + extra, DESCRIPTION, tracking=origin), 0)
        b = board.snapshot(d, self.c, desk.now())
        ch = b.channels[origin.channel]
        self.assertEqual(ch.references, [1])
        self.assertFalse(ch.added)
        self.assertFalse(ch.total)
        self.assertEqual(len(b.jobs), 1)
        self.assertEqual(len(b.segments["新增"]), 1)
        self.assertTrue(studio_api.channel_data(ch, self.c)["references"] == [1])
        self.assertEqual(
            len(
                application_links.attached(
                    d, d.q("select * from jobs where id=1").fetchone()
                )
            ),
            2,
        )
        # 主文已由助理改成完全不同的企业编号时，不得把旧出处挂到新岗位下。
        d.q("update jobs set raw=? where id=1", (A.replace("aaaa", "ffff"),))
        self.assertEqual(
            board.snapshot(d, self.c, desk.now()).channels[origin.channel].references,
            [],
        )

    def test_transfer_detail_is_not_a_hiring_requirement(self):
        x = application_links.excerpt(
            "示例证券 · 行研实习生\n工作地点:上海、北京\n工作内容：整理财报。\n原文条件：至少三个月\n申请链接：https://example.org/jobs"
        )
        self.assertEqual(sorted(x["locations"]), sorted(["上海", "北京"]))
        self.assertEqual(x["conditions"], "至少三个月")
        self.assertEqual(x["duties"], "整理财报。")
        self.assertEqual(
            application_links.excerpt("示例证券 · 行研实习生\n工作内容：整理财报。")[
                "conditions"
            ],
            "",
        )

    def test_electronic_components_and_consumers(self):
        import industry_voice

        text = "示例证券 · 电子组行研实习生（半导体/消费电子）"
        self.assertIn("渠道提前备货", industry_voice.choose(text, "")[0])
        self.assertIsNone(
            industry_voice.choose("示例证券 · 医药与消费电子行研实习生", "")
        )
        self.assertIsNone(
            industry_voice.choose("示例证券 · 电子组半导体和医药行研实习生", "")
        )

    def test_distinguish_research_and_report_tasks(self):
        import voice

        factor = voice.tailored(
            "示例资产 · 量化投研实习生",
            "根据研究报告和国内外文献更新因子，研究方向股票/CTA",
        )
        filing = voice.tailored(
            "示例资本基金运营实习生", "季度报告、引导基金数据填报和新基金募集申报"
        )
        self.assertIn("合约切换", factor[2])
        self.assertNotIn("导师", factor[0])
        self.assertIn("募集申报", filing[0])
        self.assertNotIn(
            "引导基金",
            "".join(voice.tailored("示例资管运营助理", "编制资产管理报告和季度报告")),
        )

    def test_fixed_transport(self):
        records = market_jobs.defaults()
        self.assertEqual(len({catalog.channel(s) for s in records}), len(records))
        for k in records:
            market_jobs.validate(k)
            for change in (
                {"mode": "文章"},
                {"trusted": True},
                {"url": k["url"] + "?a=1"},
            ):
                with self.assertRaises(ValueError):
                    market_jobs.validate({**k, **change})
            with patch(
                "sources.socket.getaddrinfo",
                return_value=[(0, 0, 0, 0, ("198.18.10.1", 443))],
            ):
                self.assertEqual(sources.check_url(k["url"]).hostname, market_jobs.HOST)
                with self.assertRaises(ValueError):
                    sources.fetch_once(k["url"])
                with self.assertRaises(ValueError):
                    sources.check_url(k["url"] + "?other")
            with patch(
                "sources.socket.getaddrinfo",
                return_value=[(0, 0, 0, 0, ("127.0.0.1", 443))],
            ):
                with self.assertRaises(ValueError):
                    sources.market_page(k["url"])
        with self.assertRaises(ValueError):
            sources.market_page(CICC)
        for url in (
            "https://jinliqiuzhi.com/jobs/123.html",
            "https://www.qzzyd.com/j/7",
            "https://qzzyd.com./j/3",
        ):
            with self.assertRaisesRegex(ValueError, "原文跳转"):
                sources.check_url(url)
        self.assertIsNone(
            sources.NoRedirect().redirect_request(None, None, 302, None, None, CICC)
        )
