"""桌面工作流。只用临时资料，拦截网络访问。"""

import json
import tempfile
import unittest
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import desk
import followup
import materials
import opportunity
import studio_api
import studio_notice
import transfer
import web_material
import work_flow
from selftest import JD
from sources import CN


class Studio(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        ctx.enter_context(
            patch("socket.socket", side_effect=AssertionError("测试不联网"))
        )
        self.root = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        cfg = desk.config(desk.BASE)
        cfg.update(
            姓名="示例同学",
            学校="示例学校",
            邮箱="student@163.com",
            电话="000",
            来源=[],
            自动投递=False,
            助理日报时刻="",
            接收通知="",
            城市="",
            每周="",
            独立群窗口=True,
            独立群窗口名单=["实习渠道甲"],
            允许自动投递域名=[],
            已确认收件地址=[],
            补充放行规则=[],
            有效至="2027-01-31",
        )
        (self.root / "设置.json").write_text(json.dumps(cfg), encoding="utf8")
        self.cv = self.root / "简历.pdf"
        self.cv.write_bytes(b"%PDF-1.7\nsample\n%%EOF")
        self.now = datetime(2027, 1, 4, 8, 54, tzinfo=CN)
        ctx.enter_context(patch("desk.now", side_effect=lambda: self.now))
        self.d = ctx.enter_context(closing(desk.Desk(self.root)))
        self.d.add(JD)
        self.s = studio_api.Service(self.d, lambda: self.now)
        self.call("view")
        self.item = self.call("job", id=1)
        self.v = self.item["version"]

    def call(self, op, **params):
        return self.s.dispatch(op, params)

    def test_position_and_preference(self):
        j = self.item
        self.assertIn("新能源", j["role"])
        self.assertEqual(j["state"], "待勘误")
        self.assertIn("3~6个月", j["mail"]["subject"])
        self.assertEqual(j["mail"]["subject"] + ".pdf", j["mail"]["filename"])
        v = self.call("library")
        item = v["rows"][0]
        self.assertEqual(
            (item["track"], item["side"], item["market"]),
            ("行业研究", "卖方", "二级市场"),
        )
        self.assertIn("新能源与电力", item["industry"])
        self.assertEqual(len(self.call("plan")["dates"]), 15)

    def test_article_result_keeps_original_and_resolves_one_issue(self):
        from unittest.mock import patch

        addr = "https://mp.weixin.qq.com/s/OfflineExample123"
        self.d.add("招聘原文 " + addr)
        other = "https://mp.weixin.qq.com/s/OfflineExample456"
        self.d.add("招聘原文 " + other)
        cfg = desk.config(self.root)
        with patch("sources.read_article", side_effect=ValueError("请补充原文")):
            self.d.article_batch(cfg)
        data = self.call("source-extra")
        self.assertEqual(len(data["issues"]), 2)
        a = data["articles"][0]
        self.assertTrue(a["fillable"])
        self.assertIn(a["id"], [i["article"] for i in data["issues"]])
        with self.assertRaises(ValueError):
            self.call("intake-preview", text=addr, article=a)
        sample = JD.replace("新能源", "化工").replace("@", "3@")
        draft = self.call("intake-preview", text=JD + "\n---\n" + sample, article=a)
        self.assertEqual(len(self.call("source-extra")["issues"]), 2)
        self.call("intake-save", nonce=draft["nonce"])
        result = self.call("source-extra")
        self.assertEqual(len(result["issues"]), 1)
        x = result["articles"][0]
        self.assertTrue(x["manual"])
        self.assertCountEqual(x["ids"], [1, 2])
        self.assertIn(a["id"], [x["id"] for x in self.call("job", id=1)["referenced"]])
        self.assertEqual(self.call("job", id=2)["source"], other)
        self.assertEqual(self.call("job", id=2)["state"], "待勘误")
        self.assertFalse(x["fillable"])
        b = result["articles"][1]
        pending = self.call(
            "intake-preview", text=JD.replace("新能源", "食品"), article=b
        )
        with patch("sources.read_article", return_value=JD):
            self.d.article_batch(cfg, True)
        updated = self.call("source-extra")
        self.assertEqual(updated["issues"], [])
        self.assertEqual(updated["articles"][1]["ids"], [1])
        with self.assertRaises(ValueError):
            self.call("intake-save", nonce=pending["nonce"])
        self.assertEqual(self.d.q("select count(*) from jobs").fetchone()[0], 2)

    def test_review_run(self):
        self.d.add(JD.replace("新能源", "电力设备").replace("@", "2@"))
        d = self.call("view")
        self.assertEqual(len(d["work"]["tasks"]), 2)
        run = dict(
            day=d["day"],
            ids=[1, True, 2, 2, 991],
            passed={"1": "跳过"},
            name="关注岗位",
            at=1,
        )
        self.assertTrue(self.call("round", run=run))
        resumed = self.s.refresh()["round"]
        self.assertEqual(resumed["ids"], [1, 2])
        self.assertEqual(resumed["at"], 2)
        self.assertEqual(resumed["passed"], {"1": "跳过"})
        self.assertEqual(self.call("view")["work"]["revisit"], [1])
        self.call("round", run=dict(run, passed={}), undo=1)
        self.assertEqual(self.call("view")["work"]["revisit"], [])
        self.call("round", run=run)
        self.assertEqual(len(self.call("view")["work"]["tasks"]), 2)
        self.call("mark", ids=[2], action="tomorrow")
        self.assertFalse(self.s.refresh()["round"])
        self.now += timedelta(days=1)
        self.assertFalse(self.s.refresh()["round"])
        self.assertEqual(self.s.refresh()["work"]["revisit"], [])

    def test_review_work_groups(self):
        for alt in [
            "海通证券研究所 · 研究助理实习生\n请到官网投递简历，网申入口 https://jobs.example.gov/campus/",
            "招商证券研究所 · 行研实习生\n请附上成绩单，投递至 letter@company.local",
            "华泰证券 · 电子组实习生\n投递至 info@company.local\n简历命名：姓名+学校+每周可实习天数",
        ]:
            self.d.add(alt)
        view = self.call("view")
        groups = view["work"]["groups"]
        self.assertCountEqual(
            view["work"]["tasks"], [i for g in groups.values() for i in g]
        )
        self.assertIn(1, groups["mail"])
        self.assertIn(2, groups["web"])
        self.assertIn(3, groups["materials"])
        self.assertIn(4, groups["info"])

    def test_addition_preserves_edit_and_undo(self):
        detail = dict(self.item["mail"], body="保留手写段落")
        stamp = self.call("scratch", id=1, mail=detail, at="", version=self.v)
        p = dict(
            id=1,
            version=self.v,
            at=stamp,
            text="补充工作要求：每日更新电池价格，梳理供应商产能。",
        )
        v = self.call("jd-preview", **p)
        self.assertNotIn("body", v["chosen"])
        with self.assertRaises(ValueError):
            self.call("jd-amend", **p, token="old")
        self.call("jd-amend", **p, token=v["token"], use=v["chosen"])
        row = self.call("job", id=1)
        self.assertIn("更新电池价格", row["raw"])
        self.assertTrue(row["addition"]["canUndo"])
        self.assertEqual(row["mail"]["body"], detail["body"])
        self.assertEqual(row["state"], "待勘误")
        self.assertEqual(len(transfer.snapshot(self.d)["jd_changes"]), 1)
        self.assertFalse(self.d.add(JD))
        self.call(
            "jd-undo", id=1, version=row["version"], at="", seq=row["addition"]["seq"]
        )
        self.assertEqual(self.item["raw"], self.call("job", id=1)["raw"])
        self.assertEqual(self.call("job", id=1)["cache"], detail)

    def test_addition_is_not_a_contact_rule(self):
        self.d.add("东玺证券研究所 · 固收研究实习生\n维护数据库与周报。")
        self.call("view")
        row = self.call("job", id=2)
        fix = "简历请投递至 hiring@demo.example\n标题格式：姓名-学校-年级"
        p = dict(id=2, version=row["version"], at="", text=fix)
        v = self.call("jd-preview", **p)
        self.assertIn("addr", v["changed"])
        self.call("jd-amend", **p, token=v["token"], use=["addr"])
        after = self.call("job", id=2)
        self.assertEqual(after["mail"]["addr"], "hiring@demo.example")
        self.assertEqual(after["state"], "待勘误")
        import jd_changes

        self.assertEqual(
            jd_changes.source_text(self.d, work_flow.lookup(self.d, 2)), row["raw"]
        )
        with self.assertRaises(ValueError):
            self.call("jd-preview", id=2, version=after["version"], at="", text=fix)
        with self.assertRaises(ValueError):
            self.call(
                "jd-preview",
                id=2,
                version=after["version"],
                at="",
                text="第一份\n---\n第二份",
            )

    def paired_intake(self):
        import listing_cards

        text = "东玺证券 · 研究所电子组行研实习生\n公司名称：东玺证券\n工作性质：实习\n工作地点：上海\n公开岗位摘要，网申及完整要求请查看招聘原页。"
        self.d.add(text, listing_cards.PREFIX + "valid010", listing_cards.NOTE)
        self.d.add(
            text.replace("电子组", "医药组"),
            listing_cards.PREFIX + "valid011",
            listing_cards.NOTE,
        )
        self.call("view")
        self.assertTrue(self.call("job", id=2)["teaser"])
        self.call("mark", ids=[2], action="star")
        incoming = "【东玺证券】研究所电子组行研实习生\n工作内容：研究芯片产业链与设备供应商的产能、整理公司年报，跟踪周度数据。\n简历投递至 new@demo.example\n邮件标题：学校+姓名+年级+到岗时间"
        r = self.call("intake-preview", text=incoming, held=True)
        self.assertEqual([x["id"] for x in r["items"][0]["candidates"]], [2])
        return incoming, r

    def test_intake_choice_is_reversible(self):
        incoming, r = self.paired_intake()
        with self.assertRaises(ValueError):
            self.call("intake-save", nonce=r["nonce"])
        sep = self.call("intake-distinct", nonce=r["nonce"], index=0)
        self.assertTrue(sep["items"][0]["separate"])
        r = self.call("intake-unlink", nonce=sep["nonce"], index=0)
        args = dict(nonce=r["nonce"], index=0, id=2)
        diff = self.call("intake-match", **args)["delta"]
        preview = self.call("intake-link", **args, token=diff["token"], use=["addr"])
        self.assertTrue(preview["items"][0]["merged"])
        before = self.call("job", id=2)
        self.assertFalse(before["mail"]["addr"])
        self.call("intake-save", nonce=preview["nonce"])
        row = self.call("job", id=2)
        self.assertEqual(row["mail"]["addr"], "new@demo.example")
        self.assertTrue(row["star"])
        self.assertFalse(row["teaser"])
        self.assertEqual(row["state"], "待勘误")
        self.assertEqual(row["mail"]["subject"], before["mail"]["subject"])
        self.assertFalse(self.d.add(incoming))
        again = self.call("intake-preview", text=incoming)["items"][0]
        self.assertTrue(again["exists"])
        self.assertEqual(again["id"], 2)
        self.assertEqual(len(transfer.snapshot(self.d)["jd_supplements"]), 1)
        self.call("jd-undo", id=2, version=row["version"], seq=row["addition"]["seq"])
        self.assertTrue(self.call("job", id=2)["teaser"])
        self.assertEqual(self.d.q("select count(1) from jobs").fetchone()[0], 3)
        self.assertEqual(
            self.d.q("select count(1) from jd_supplements").fetchone()[0], 0
        )

    def test_intake_preserves_unrelated_changes(self):
        incoming, r = self.paired_intake()
        with self.assertRaises(ValueError):
            self.call("intake-match", nonce=r["nonce"], index=0, id=3)
        args = dict(nonce=r["nonce"], index=0, id=2)
        diff = self.call("intake-match", **args)["delta"]
        preview = self.call(
            "intake-link", **args, token=diff["token"], use=diff["chosen"]
        )
        original = self.call("job", id=2)
        changed = dict(original["mail"], body="保留新的手写内容")
        self.call("scratch", id=2, version=original["version"], at="", mail=changed)
        with self.assertRaises(ValueError):
            self.call("intake-save", nonce=preview["nonce"])
        self.assertEqual(self.call("job", id=2)["cache"], changed)
        self.assertFalse(self.call("job", id=2)["mail"]["addr"])

    def test_scratch_stale_and_restore(self):
        mail = dict(self.item["mail"], body="本次填写的申请内容")
        info = dict(id=1, version=self.v, at="", mail=mail)
        token = self.call("scratch", **info)
        self.assertEqual(self.call("job", id=1)["cache"], mail)
        with self.assertRaises(ValueError):
            self.call("scratch", **info)
        self.assertNotEqual(work_flow.lookup(self.d, 1)["body"], mail["body"])
        self.call("scratch", id=1, version=self.v, at=token, mail=None)
        self.assertIsNone(self.call("job", id=1)["cache"])

    def test_proof_tokens(self):
        name = "华泰证券研究所消费组行研实习生"
        self.d.add(
            name
            + "\n请投递简历至 new@company.local\n邮件主题和附件名：姓名+期望城市+每周可实习天数\n正文请留空"
        )
        self.call("view")
        j = self.call("job", id=2)
        x = self.call("requirements", id=2, version=j["version"])
        self.assertEqual(x["fields"]["subject"]["slots"], ["城市", "每周"])
        self.assertEqual(x["fields"]["filename"]["slots"], ["城市", "每周"])
        self.assertEqual(x["fields"]["body"]["mode"], "empty")
        self.assertFalse(x["fields"]["subject"]["safe"])
        req = self.call("requirements", id=1, version=self.v)
        self.assertTrue(req["fields"]["subject"]["safe"])
        self.assertEqual(
            req["fields"]["subject"]["value"], self.item["mail"]["subject"]
        )

    def test_mail_requires_one_exact_preview(self):
        data = dict(id=1, version=self.v, mail=self.item["mail"], target="待发", at="")
        with self.assertRaises(ValueError):
            self.call("commit", **data)
        check = self.call("prepare", **data)
        self.assertFalse(check["live"])
        variant = {**data, "mail": dict(data["mail"], body="已更改")}
        with self.assertRaises(ValueError):
            self.call("commit", nonce=check["nonce"], **variant)
        with self.assertRaises(ValueError):
            self.call("commit", nonce=check["nonce"], **data)
        token = self.call("prepare", **data)["nonce"]
        self.now += timedelta(minutes=6)
        with self.assertRaises(ValueError):
            self.call("commit", nonce=token, **data)
        token = self.call("prepare", **data)["nonce"]
        self.call("commit", nonce=token, **data)
        self.assertEqual(work_flow.lookup(self.d, 1)["state"], "待发")
        self.assertFalse(desk.config(self.root)["自动投递"])

    def test_no_partial_mail(self):
        subset = dict(self.item["mail"], addr="box@company.local")
        preview = self.call("prepare", id=1, version=self.v, mail=subset, target="待发")
        self.assertTrue(preview["external"])
        self.assertTrue(preview["changed"])
        data = dict(
            action="remember",
            addr="box@company.local",
            version=self.call("rules")["version"],
            confirmed=True,
            job=1,
            jobVersion=self.v,
        )
        with self.assertRaises(ValueError):
            self.call("rules-update", **data)

    def attach(self, kind="letter", name="给研究部的信.pdf"):
        args = dict(id=1, version=self.v, kind=kind)
        if kind == "letter":
            text = self.call("doc-draft", id=1, version=self.v, mail=self.item["mail"])
            offer = self.call("doc-create", text=text, **args)
        else:
            from io import BytesIO

            from pypdf import PdfWriter

            doc = PdfWriter()
            doc.add_blank_page(510, 740)
            stream = BytesIO()
            doc.write(stream)
            proposal = materials.candidate(self.d, args, stream.getvalue(), name)
            offer = self.s.propose_doc(args, desk.config(self.root), proposal)
        self.call("doc-attach", **args, nonce=offer["nonce"], filename=name)
        return materials.find(self.d, 1, kind, offer["digest"])

    def test_review_route_changes_after_adding_document(self):
        self.d.q(
            "update jobs set raw=raw||? where id=1", ("\n投递资料要求：请附上成绩单。",)
        )
        self.v = self.call("job", id=1)["version"]
        self.assertEqual(self.call("view")["work"]["groups"]["materials"], [1])
        self.attach("grades", "成绩单.pdf")
        self.assertEqual(self.call("view")["work"]["groups"]["mail"], [1])
        self.assertEqual(self.call("job", id=1)["state"], "待勘误")

    def test_separate_attachment_is_not_confirmed_by_a_generic_checkmark(self):
        self.d.q("update jobs set raw=raw||? where id=1", ("\n邮件请另附一份成绩单。",))
        self.v = self.call("job", id=1)["version"]
        req = dict(id=1, version=self.v, mail=self.item["mail"], target="待发", at="")
        pre = self.call("prepare", **req)
        self.assertEqual(pre["materials"]["separate"], ["成绩单"])
        with self.assertRaisesRegex(ValueError, "补件"):
            self.call("commit", nonce=pre["nonce"], checkedFiles=True, **req)
        self.assertEqual(self.call("job", id=1)["state"], "待勘误")
        self.attach("grades", "补充材料-成绩单.pdf")
        pre = self.call("prepare", **req)
        self.assertFalse(pre["materials"]["separate"])
        self.call("commit", nonce=pre["nonce"], checkedFiles=True, **req)
        self.assertEqual(self.call("job", id=1)["state"], "待发")

    def test_combined_and_optional_documents_remain_a_manual_check(self):
        for line in (
            "可另附成绩单",
            "无需另附成绩单",
            "请提交简历及成绩单，合并为一个文件",
            "面试时另附成绩单",
            "可单独提交成绩单",
            "附件可加分，另附一份成绩单",
        ):
            self.assertFalse(
                materials.separate_files(materials.requirements(line), []), line
            )

    def test_single_job_pdfs(self):
        request = dict(id=1, version=self.v)
        pre = self.call("web-form", **request)
        attached = self.attach()
        resume = self.attach("resume", "本岗更新.pdf")
        self.assertNotEqual(resume, self.cv.read_bytes())
        files = dict(file="本岗简历.pdf", **request)
        with self.assertRaises(ValueError):
            self.call("web-pdf", profile=pre["profile"], **files)
        web = self.call("web-form", **request)
        copy = self.call("web-pdf", profile=web["profile"], **files)
        other = self.call("web-pdf", profile=web["profile"], select="letter", **files)
        self.assertEqual(Path(copy["path"]).parent, Path(other["path"]).parent)
        self.assertEqual(Path(copy["path"]).read_bytes(), resume)
        self.assertEqual(Path(other["path"]).read_bytes(), attached)
        data = dict(mail=self.item["mail"], target="待发", at="", **request)
        check = self.call("prepare", **data)
        self.assertTrue(check["materialKey"])
        with self.assertRaisesRegex(ValueError, "全部附件"):
            self.call("commit", nonce=check["nonce"], **data)
        token = self.call("prepare", **data)["nonce"]
        self.call("commit", nonce=token, checkedFiles=True, **data)
        fake = MagicMock()
        fake.send_message.return_value = {}
        with (
            patch.object(self.d, "may_send", return_value=True),
            patch("desk.in_window", return_value=True),
        ):
            self.d.send(desk.config(self.root), fake)
        self.assertEqual(fake.send_message.call_count, 1)
        email = fake.send_message.call_args[0][0]
        parts = list(email.iter_attachments())
        self.assertEqual(
            [a.get_filename() for a in parts],
            [self.item["mail"]["filename"], "给研究部的信.pdf"],
        )
        self.assertEqual(
            [a.get_payload(decode=True) for a in parts], [resume, attached]
        )
        self.assertEqual(self.cv.read_bytes(), b"%PDF-1.7\nsample\n%%EOF")

    def test_prepared_attachments_invalidated(self):
        self.attach()
        data = dict(id=1, version=self.v, mail=self.item["mail"], target="待发", at="")
        token = self.call("prepare", **data)["nonce"]
        item = materials.metadata(self.d, 1)[0]
        self.call("doc-remove", id=1, version=self.v, **item)
        with self.assertRaises(ValueError):
            self.call("commit", nonce=token, checkedFiles=True, **data)
        self.assertEqual(self.d.q("select count(1) from documents").fetchone()[0], 0)
        self.attach("resume")
        token = self.call("prepare", **data)["nonce"]
        self.call("commit", nonce=token, checkedFiles=True, **data)
        self.d.q("update documents set content='broken'")
        fake = MagicMock()
        with (
            patch.object(self.d, "may_send", return_value=True),
            patch("desk.in_window", return_value=True),
        ):
            self.d.send(desk.config(self.root), fake)
        fake.send_message.assert_not_called()
        self.assertEqual(work_flow.lookup(self.d, 1)["state"], "待勘误")

    def test_requirements_for_letters(self):
        kinds = lambda text: [x["kind"] for x in materials.requirements(text)]
        self.assertEqual(
            kinds(
                "协助投资团队完成研究报告，提供研究报告和数据支持。可附个人作品。无需提交成绩单。"
            ),
            [],
        )
        self.assertEqual(
            kinds("请附中英文简历、求职信及成绩单。"), ["english", "letter", "grades"]
        )
        self.assertEqual(
            kinds("请在正文写自荐信。Past work example (attachment or link):"), ["work"]
        )
        for name in ["CONIN$.pdf", "LPT¹.pdf", "CV.pdf.exe", "a\u202efdp.pdf"]:
            with self.assertRaises(ValueError):
                materials.valid_name(name)

    def test_rule_bindings(self):
        c = self.call("rules")
        data = dict(
            action="route",
            source=c["options"][0]["id"],
            company="华泰证券",
            addr="recruit@company.local",
            version=c["version"],
        )
        with self.assertRaises(ValueError):
            self.call("rules-update", **data)
        self.call("rules-update", confirmed=True, **data)
        with self.assertRaises(ValueError):
            self.call("rules-update", confirmed=True, **data)
        new = self.call("rules")
        self.assertTrue(new["routes"][0]["active"])
        self.call(
            "rules-update",
            confirmed=True,
            version=new["version"],
            action="drop",
            id=new["routes"][0]["id"],
        )
        self.assertEqual(self.call("rules")["routes"], [])
        self.call(
            "rules-update",
            action="remember",
            addr="sandbox@company.local",
            job=1,
            jobVersion=self.v,
            version=self.call("rules")["version"],
            confirmed=True,
        )
        self.assertIn("sandbox@company.local", self.call("rules")["emails"])
        self.assertEqual(work_flow.lookup(self.d, 1)["state"], "待勘误")

    def test_confirmation_and_settings(self):
        saved = self.call("settings")
        key = saved["version"]
        self.assertNotIn("来源", saved["data"])
        data = dict(
            section="friend", data={"接收通知": "helper@company.local"}, version=key
        )
        with self.assertRaises(ValueError):
            self.call("configure", **data)
        self.call("configure", confirmed=True, **data)
        with self.assertRaises(ValueError):
            self.call(
                "configure", section="profile", data={"城市": "上海"}, version=key
            )
        self.assertEqual(self.call("settings")["data"]["城市"], "")

    def test_browser_assistance(self):
        for bad in (
            "../test.pdf",
            "NUL.pdf",
            "c:1.pdf",
            "待填.pdf",
            ".abc.pdf",
            "cv.pdf.exe",
            "t\u202efdp.pdf",
        ):
            with self.assertRaises(ValueError):
                web_material.leaf_name(bad)
        params = dict(id=1, version=self.v)
        web = self.call("web-form", **params)
        file = self.call(
            "web-pdf", profile=web["profile"], file="实习申请.pdf", **params
        )
        self.assertEqual(Path(file["path"]).read_bytes(), self.cv.read_bytes())
        self.cv.write_bytes(b"%PDF-1.7\nanother document\n%%EOF")
        with self.assertRaises(ValueError):
            self.call("web-pdf", profile=web["profile"], file="新版.pdf", **params)
        self.cv.unlink()
        self.assertTrue(self.call("job", id=1)["changedProfile"])

    def test_edit_class_and_saved_view(self):
        info = self.call("class-info", id=1)
        changed = dict(
            id=1,
            version=info["version"],
            revision=info["revision"],
            values={"city": ["上海", "深圳"], "side": "买方"},
        )
        self.call("class-edit", **changed)
        self.assertEqual(
            self.call("class-info", id=1)["values"]["city"], ["上海", "深圳"]
        )
        self.assertEqual(work_flow.version(work_flow.lookup(self.d, 1)), self.v)
        with self.assertRaises(ValueError):
            self.call("class-edit", **changed)
        with self.assertRaises(ValueError):
            self.call("class-edit", id=1, values={"market": "无效"})
        query = dict(
            group="side", mode="board", filters={"side": ["买方"], "city": ["上海"]}
        )
        result = self.call("view-save", name="上海买方", query=query, pinned=True)
        saved = result["saved"][0]
        self.assertEqual(self.call("view")["pinned"], 1)
        snap = transfer.snapshot(self.d)
        self.assertEqual(len(snap["class_edits"]), 1)
        self.assertEqual(len(snap["saved_views"]), 1)
        self.assertEqual(
            self.call("view-list")[0]["query"]["filters"], query["filters"]
        )
        self.now += timedelta(seconds=1)
        self.call("view-pin", id=saved["id"], version=saved["version"])
        with self.assertRaises(ValueError):
            self.call("view-drop", id=saved["id"], version=saved["version"])

    def test_voice(self):
        config = self.call("writing-template")
        info = dict(
            mode="voice",
            version=config["version"],
            data={**config["data"], "称呼": "各位老师好！", "信件篇幅": "精简"},
        )
        preview = self.call("writing-trial", id=1, **info)
        self.assertIn("各位老师好", preview["body"])
        self.assertNotIn("各位老师好", self.item["mail"]["body"])
        self.call("writing-update", **info)
        start = self.call(
            "bulk-start", version=self.call("settings")["version"], ids=[1]
        )
        changes = self.call("bulk-slice", **start)
        self.assertFalse(changes["remaining"])
        self.assertEqual(changes["items"][0]["id"], 1)
        with self.assertRaises(ValueError):
            self.call("bulk-apply", ids=[1], **start)
        self.call("bulk-apply", ids=[1], confirmed=True, **start)
        j = self.call("job", id=1)
        self.assertIn("各位老师好", j["mail"]["body"])
        self.assertEqual(j["state"], "待勘误")

    def test_packaged_guide_links_only(self):
        import studio_settings

        self.assertEqual(self.call("view")["companion"], [])
        practice = self.root / "助理资料/岗位库互动样例.html"
        practice.parent.mkdir(exist_ok=True)
        practice.write_text("示例", encoding="utf8")
        self.assertEqual(self.call("view")["companion"], ["practice"])
        self.assertIsNone(studio_settings.companion(self.d, "../简历.pdf"))
        self.assertIsNone(studio_settings.companion(self.d, str(practice)))
        self.assertIsNone(studio_settings.companion(self.d, []))
        self.assertEqual(
            studio_settings.companion(self.d, "practice"), practice.resolve()
        )
        practice.unlink()
        self.assertIsNone(studio_settings.companion(self.d, "practice"))

    def test_handoff_time_privacy_and_appointments(self):
        self.d.value("scan", (self.now - timedelta(days=1)).timestamp())
        old = self.call("digest")
        self.assertFalse(old["fresh"])
        self.assertIn("今天还没同步", old["short"])
        self.d.value("scan", self.now.timestamp())
        self.d.q(
            "insert into alerts values(?,?,?,?,?,?)",
            (
                "hidden",
                self.now.isoformat(),
                "面试或进度",
                "私密岗位",
                "私密内容",
                "仅本机",
            ),
        )
        for minutes, action in [(22, "补交材料"), (1440, "面试"), (2880, "录用沟通")]:
            self.call(
                "appointment-save",
                job=1,
                uid="",
                step=action,
                due=followup.minute(self.now + timedelta(minutes=minutes)),
                lead=30,
                note="私密备注",
            )
        msg = self.call("digest")
        self.assertTrue(msg["fresh"])
        self.assertEqual(msg["day"], "2027-01-04")
        self.assertEqual(msg["time"], "08:54")
        self.assertIn("今天 09:16", msg["short"])
        self.assertIn("明天 08:54", msg["short"])
        self.assertIn("面试 · 申请 #1", msg["short"])
        for token in ["私密", "@", "录用沟通"]:
            self.assertNotIn(token, msg["short"])
        self.now += timedelta(days=1)
        next_day = self.call("digest")
        self.assertIn("1 项已过原定时间", next_day["short"])
        self.assertIn("录用沟通", next_day["short"])
        self.assertFalse(next_day["fresh"])
        self.assertNotIn("私密", next_day["short"])

    def test_handoff_questions_only_for_known_missing_values(self):
        self.d.add(
            "华泰证券研究所消费组行研实习生\n请投递简历至 new@company.local\n"
            "邮件主题和附件名：姓名+期望城市+每周可实习天数\n正文请留空"
        )
        self.d.add(
            "京华证券研究所传媒组行研实习生\n请投递简历至 media@company.local\n"
            "邮件主题：姓名+意向城市\n正文请留空"
        )
        self.call("view")
        gaps = self.call("digest")["gaps"]
        self.assertEqual(len(gaps["items"]), 2)
        self.assertEqual(gaps["question"].count("每周能到岗几天"), 1)
        self.assertEqual(gaps["question"].count("城市"), 1)
        self.assertNotIn("证券", gaps["question"])
        self.assertNotIn("@", gaps["question"])
        j = self.call("job", id=2)
        updated = {k: v.replace("待填", "已确认") for k, v in j["mail"].items()}
        self.call("scratch", id=2, version=j["version"], at="", mail=updated)
        partial = self.call("digest")["gaps"]
        self.assertEqual([k["id"] for k in partial["items"]], [3])
        self.assertNotIn("每周", partial["question"])
        self.assertNotIn("城市", self.call("digest")["short"])
        self.d.q("update jobs set state='忽略' where id=3")
        self.assertEqual(self.call("digest")["gaps"], {"items": [], "question": ""})
        self.d.q("update jobs set reason='变化后旧草稿不再有效' where id=2")
        self.assertFalse(self.call("digest")["gaps"]["items"])

    def test_calendar_and_alerts(self):
        watch = studio_notice.DeskAlerts(self.d)
        self.d.q(
            "insert into alerts values(?,?,?,?,?,?)",
            (
                "m",
                self.now.isoformat(),
                "招聘回信",
                "不应出现在桌面",
                "私密内容",
                "仅本机",
            ),
        )
        events = list(watch.read(self.now))
        self.assertTrue("!ping reply 1" in events)
        self.assertNotIn("私密", str(events))
        self.assertFalse(list(watch.read(self.now)))
        task = self.call("appointment", job=1)
        result = self.call(
            "appointment-save",
            job=1,
            uid="",
            step="面试",
            due=followup.minute(self.now + timedelta(minutes=18)),
            lead=30,
            note="本地记录",
        )
        self.assertEqual(task["job"], 1)
        self.assertIn("!ping agenda 1", list(watch.read(self.now, force=True)))
        self.assertFalse(list(watch.read(self.now, force=True)))
        event = self.call("appointment", id=result["target"])
        self.assertEqual(
            self.call("library")["rows"][0]["tasks"][0]["id"], result["target"]
        )
        with self.assertRaises(ValueError):
            self.call("appointment-finish", id=event["id"], version="old")
        self.call("appointment-finish", id=event["id"], version=event["version"])
        self.assertFalse(self.call("library")["rows"][0]["tasks"])


class Categories(unittest.TestCase):
    def test_cases(self):
        for company, title, track, side, market in [
            ("甲方证券", "研究所电子行研实习生", "行业研究", "卖方", "二级市场"),
            (
                "甲方证券",
                "资产管理部自营股票研究实习生",
                "投资研究",
                "买方",
                "二级市场",
            ),
            ("乙方创业投资", "投后实习生", "股权与创投", "买方", "一级市场"),
            ("甲方证券", "投行部债券承销实习生", "投行与并购", "卖方", "一级市场"),
            ("甲方证券", "研究所机构销售实习生", "机构与销售", "卖方", "二级市场"),
            ("示例证券私募", "量化研究实习生", "量化研究", "买方", "二级市场"),
            ("样本银行", "运营实习生", "产品与运营", "支持与其他", "不适用"),
        ]:
            with self.subTest(title=title):
                output = opportunity.classify(
                    company + " · " + title,
                    "公司名称:"
                    + company
                    + "\n工作地点：深圳、上海\n岗位要求：硕士，三年级",
                )
                self.assertEqual(
                    (output["track"], output["side"], output["market"]),
                    (track, side, market),
                )
                self.assertEqual(output["city"], ["深圳", "上海"])

    def test_employer_distinct_from_sector(self):
        first = opportunity.classify(
            "研究所银行业行研实习生",
            "公司名称：示例证券\n工作内容：研究银行和科技公司。",
        )
        self.assertEqual(first["org"], "证券公司")
        self.assertEqual(first["industry"], ["金融与地产"])
        self.assertEqual(first["city"], ["未注明"])
        second = opportunity.classify(
            "想象资本 · 投研实习生", "邮件标题：姓名+期望城市（北京或上海）"
        )
        self.assertEqual(second["city"], ["未注明"])
        self.assertEqual(second["market"], opportunity.UNKNOWN)
        self.assertEqual(second["side"], opportunity.UNKNOWN)
