"""From incoming postings to the actual queue in an isolated Windows ledger. No external I/O."""

import json
import tempfile
import unittest
from contextlib import ExitStack, closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import desk
import intake
import planner
import studio_api
import studio_settings
import studio_terms
import studio_wechat
from selftest import JD, FakeSMTP
from sources import CN

ARTICLE = "https://mp.weixin.qq.com/s/season_mock_published"
ALBUM = "https://mp.weixin.qq.com/mp/appmsgalbum?__biz=MzA12345678&album_id=3288301765572362241"
FEED = "https://finance.example.org/news/hiring.xml?token=MOCK_PRIVATE_FEED_1337"
OTHER = "https://college.invalid/news"
GROUP = "示例金融实习内推 (202)"
WINTER = "寒假实习。2027年1月20日到岗。"
SUMMER = "暑期实习。2027年6月16日到岗。"
FLEX = "工作时间面议，实习期至少6个月。"


def sample(period, user="campus"):
    return JD.replace("sandbox@", user + "@") + "\n" + period


class WeChatHealth(unittest.TestCase):
    def test_main_watch_and_supplements_are_independent_and_private(self):
        import status
        import wx_watch

        t = datetime(2027, 1, 4, 9, 0, tzinfo=CN)
        c = dict(
            有效至="2027-01-31", 休息日=[], 补班日=[], 发送时刻=["09:00"],
            窗口分钟=45, 单日上限=30, 查信分钟=15, 自动投递=False,
            接收通知="", 来源=[], 微信通知名单=[], 群聊导出目录="",
        )
        with tempfile.TemporaryDirectory() as root, closing(desk.Desk(root)) as d:
            def health():
                rows = status.check(d, c, t)
                self.assertNotIn(GROUP, str(rows))
                self.assertNotIn("示例金融号", str(rows))
                return next((val, why) for k, val, why in rows if k == "微信渠道")

            self.assertEqual(health()[0], "未设置")
            settings = dict(groups=[GROUP], accounts=["示例金融号"], times=["08:30"],
                            confirmed=True, enabled=False, version="")
            wx_watch.save(d, settings, t)
            self.assertEqual(health()[0], "已设置")
            self.assertIn("1 个群、1 个公众号", health()[1])
            self.assertIn("仅手动", health()[1])
            settings.update(version=wx_watch.config(d)["version"], enabled=True)
            wx_watch.save(d, settings, t)
            self.assertIn("空闲巡检已开启", health()[1])
            c.update(独立群窗口=True, 独立群窗口名单=[GROUP])
            self.assertIn("1 个独立群窗口", health()[1])
            settings.update(version=wx_watch.config(d)["version"], enabled=False,
                            groups=[], accounts=[])
            wx_watch.save(d, settings, t)
            self.assertEqual(health()[0], "已设置")
            self.assertIn("空闲巡检未开启", health()[1])


class WeChatWorkspace(unittest.TestCase):
    def setUp(self):
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            patch(
                "socket.create_connection", side_effect=AssertionError("禁止实际联网")
            )
        )
        self.today = datetime(2027, 1, 4, 9, 0, tzinfo=CN)
        stack.enter_context(patch("desk.now", side_effect=lambda: self.today))
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        c = desk.config(desk.BASE)
        c.pop(studio_terms.FIELD, None)
        c.update(
            姓名="示例同学",
            电话="000",
            学校="某学校",
            年级="大二",
            毕业="2030年毕业",
            到岗="一月中下旬",
            时长="3~6个月",
            邮箱="person@163.com",
            有效至="2027-07-31",
            自动投递=False,
            发送时刻=["09:00", "14:05"],
            窗口分钟=45,
            单日上限=30,
            休息日=[],
            补班日=[],
            允许自动投递域名=["company.local"],
            补充放行规则=[],
            已确认收件地址=[],
            信任补充目录=False,
            读取系统通知=False,
            微信通知名单=[],
            独立群窗口=True,
            独立群窗口名单=[GROUP],
            群聊导出目录="",
            来源=[{"mode": "列表", "url": OTHER}],
            接收通知="",
            助理日报时刻="",
        )
        self.write(c)
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nsample\n%%EOF")
        self.d = stack.enter_context(closing(desk.Desk(self.root)))
        self.api = studio_api.Service(self.d, lambda: self.today)
        self.call = self.api.dispatch
        self.call("view", {})
        self.d.value("hist", self.today.timestamp())

    def write(self, c):
        (self.root / "设置.json").write_text(
            json.dumps(c, ensure_ascii=False), encoding="utf8"
        )

    def config(self, **changes):
        c = desk.config(self.root)
        if changes:
            c.update(changes)
            self.write(c)
        return c

    def target(self, mode="winter", **kwargs):
        p = (
            studio_terms.preset(mode, 2027)
            if mode not in ("custom", "all")
            else {"mode": mode}
        )
        return self.call(
            "arrival-set",
            {
                **p,
                **kwargs,
                "version": studio_terms.target(self.config())["version"],
                "confirmed": True,
            },
        )

    def job(self, id=1):
        return self.call("job", {"id": id})

    def approve(self, row):
        return self.d.edit(
            row["id"], row["addr"], row["subject"], row["filename"], row["body"]
        )

    def rows(self):
        return list(self.d.q("select * from jobs order by id"))

    def subscribe(self, url):
        return self.call(
            "wx-feed",
            {
                "url": url,
                "name": "招聘订阅",
                "version": studio_settings.version(self.config()),
            },
        )

    def test_same_role_different_cohorts_retained_and_matched(self):
        self.target()
        self.d.add(sample(SUMMER))
        self.d.add(sample(WINTER))
        self.d.add(sample(WINTER) + "\n职位仍开放。")
        rows = self.rows()
        self.assertEqual([r["state"] for r in rows], ["待勘误", "待发", "重复"])
        snap = self.call("view", {})
        self.assertEqual(snap["arrival"]["total"], 2)
        self.assertEqual(
            snap["arrival"]["counts"], dict(match=1, check=0, miss=1, all=0)
        )
        self.assertEqual(self.job(2)["arrival"]["status"], "match")
        self.assertIn("大二", rows[1]["body"])
        self.assertIn("3~6个月", rows[1]["body"])

    def test_fresh_same_mail_opening_can_replace_only_an_unreviewed_hold(self):
        self.d.add(sample(SUMMER))
        self.target()
        self.d.add(sample(WINTER))
        self.assertEqual([r["state"] for r in self.rows()], ["备选", "待发"])
        self.assertIn("到岗", self.rows()[0]["reason"])

    def test_weekday_queue_stops_without_destroying_draft(self):
        self.config(自动投递=True)
        self.d.add(sample(SUMMER))
        self.d.add(sample(WINTER, "other"))
        original = self.rows()[0]
        self.assertEqual(original["state"], "待发")
        self.assertEqual(self.target()["arrival"]["queuedHeld"], 1)
        sink = FakeSMTP()
        c = self.config()
        plan = planner.estimate(self.d, c, self.today)
        self.assertTrue(any("到岗" in row.note for row in plan))
        self.d.send(c, sink)
        self.assertEqual(len(sink.letters), 1)
        after = self.rows()
        self.assertEqual([r["state"] for r in after], ["待发", "已投"])
        self.assertEqual(after[0]["body"], original["body"])
        with self.assertRaisesRegex(ValueError, "到岗"):
            self.approve(original)
        self.assertEqual(self.target("all")["arrival"]["queuedHeld"], 0)

    def test_switching_goal_cannot_contradict_availability_in_letter(self):
        self.target("summer")
        self.d.add(sample(SUMMER))
        snap = self.call("view", {})
        self.assertEqual(snap["arrival"]["counts"]["match"], 1)
        self.assertIn("到岗", snap["arrival"]["warning"])
        self.assertTrue(self.job()["arrival"]["conflict"])
        with self.assertRaisesRegex(ValueError, "到岗"):
            self.approve(self.rows()[0])
        self.assertEqual(self.config()["到岗"], "一月中下旬")
        self.assertEqual(
            self.target("custom", start="2027-01-12", end="2027-01-25")["arrival"][
                "counts"
            ]["miss"],
            1,
        )

    def test_separate_confirm_revoke_and_outdated_review(self):
        self.target()
        self.d.add(sample(FLEX))
        self.call("view", {})
        term = self.job()["arrival"]
        self.assertEqual(term["status"], "check")
        with self.assertRaisesRegex(ValueError, "到岗"):
            self.approve(self.rows()[0])
        packet = {
            "id": 1,
            "confirmed": True,
            "revision": term["revision"],
            "allow": True,
        }
        snap = self.call("arrival-confirm", packet)
        self.assertEqual(snap["arrival"]["counts"]["match"], 1)
        self.approve(self.rows()[0])
        snap = self.call("arrival-confirm", dict(packet, allow=False))
        self.assertEqual(snap["arrival"]["queuedHeld"], 1)
        self.target("custom", start="2027-01-10", end="2027-01-28")
        with self.assertRaises(ValueError):
            self.call("arrival-confirm", packet)
        self.assertEqual(self.job()["arrival"]["status"], "check")

    def test_switch_adjusts_real_fields_only_after_review(self):
        self.target()
        self.d.add(sample("暑期实习，2027年7月15日到岗。"))
        self.target("summer")
        snap = self.call(
            "configure",
            {
                "section": "profile",
                "data": {"到岗": "七月中旬"},
                "version": studio_settings.version(self.config()),
            },
        )
        self.assertFalse(snap["arrival"]["warning"])
        j = self.job()
        self.assertEqual(j["arrival"]["status"], "match")
        self.assertEqual(
            set(j["dateAdjustment"]["edits"]), {"subject", "filename", "body"}
        )
        old = self.rows()[0]
        payload = dict(
            id=1, version=j["version"], mail=dict(j["mail"]), target="待发", at=""
        )
        with self.assertRaisesRegex(ValueError, "到岗"):
            self.call("prepare", payload)
        with self.assertRaisesRegex(ValueError, "到岗"):
            self.approve(old)
        original = payload["mail"]
        original["body"] += "\n我在2026年1月参与研究，2030年毕业。"
        correction = self.call("arrival-adjust", payload)
        self.assertEqual(len(correction["changes"]), 3)
        self.assertTrue(all("七月中旬" in v for v in correction["edits"].values()))
        self.assertIn(
            "我在2026年1月参与研究，2030年毕业。", correction["edits"]["body"]
        )
        self.assertEqual(self.rows()[0]["body"], old["body"])
        payload["mail"].update(correction["edits"])
        self.assertFalse(self.call("arrival-adjust", payload))
        preview = self.call("prepare", payload)
        self.call("commit", dict(payload, nonce=preview["nonce"]))
        saved = self.rows()[0]
        self.assertEqual(saved["state"], "待发")
        self.assertNotIn("一月中下旬", saved["body"])
        self.d.q("update jobs set body=? where id=1", (old["body"],))
        p = planner.estimate(self.d, self.config(), self.today)[0]
        self.assertIn("到岗", p.note)

    def test_actual_day_conflicts_and_month_spacing_in_mails(self):
        self.target()
        self.d.add(sample("须2027年1月15日统一到岗。"), reason="群消息需核实")
        self.call("view", {})
        j = self.job()
        self.assertEqual(j["arrival"]["status"], "match")
        base = {"id": 1, "version": j["version"], "target": "待发"}
        for date_text in ["1月31日", "7 月中旬", "暑期", "暑假", "2027-07-20"]:
            for label in ["subject", "body", "filename"]:
                mail = dict(j["mail"])
                if label == "body":
                    mail[label] = "我可以在" + date_text + "到岗。"
                else:
                    mail[label] = (
                        "同学-2029年6月-"
                        + date_text
                        + (".pdf" if label == "filename" else "")
                    )
                res = self.call("arrival-adjust", dict(base, mail=mail))
                self.assertEqual(res["changes"][0]["old"], date_text)
                with self.assertRaisesRegex(ValueError, "到岗"):
                    self.call("prepare", dict(base, mail=mail))
        correct = dict(j["mail"], body="曾于2025年7月入职。2027 年 1 月 15 日到岗。")
        self.assertFalse(self.call("arrival-adjust", dict(base, mail=correct)))

    def test_reverting_to_an_old_promise_does_not_restore_manual_override(self):
        self.target()
        self.d.add(sample(FLEX))
        self.call("view", {})
        self.call(
            "arrival-confirm",
            dict(
                id=1,
                allow=True,
                confirmed=True,
                revision=self.job()["arrival"]["revision"],
            ),
        )
        self.assertTrue(self.job()["arrival"]["confirmed"])
        for v in ("七月上旬", "一月中下旬"):
            self.call(
                "configure",
                dict(
                    section="profile",
                    data={"到岗": v},
                    version=studio_settings.version(self.config()),
                ),
            )
            self.assertFalse(self.job()["arrival"]["confirmed"])

    def test_view_is_reusable_and_stale_version_rejected(self):
        x = self.target()
        self.assertEqual(x["arrival"]["name"], "2027 年寒假")
        self.assertTrue(x["arrival"]["active"])
        with self.assertRaises(ValueError):
            self.call("arrival-set", {"mode": "all", "version": ""})
        for s, e in [("2026-12-26", "2026-12-30"), ("2027-02-02", "2027-01-15")]:
            with self.assertRaises(ValueError):
                self.target("custom", start=s, end=e)
        self.assertEqual(
            studio_terms.target(self.config())["version"], x["arrival"]["version"]
        )
        self.assertTrue(self.target("winter")["arrival"]["saved"])

    def test_clipboard_preview_reuses_import_pipeline(self):
        self.target()
        paste = {
            "wechat": True,
            "text": sample(WINTER) + "\n---\n" + sample(SUMMER, "summer"),
        }
        draft = self.call("intake-preview", paste)
        self.assertEqual(
            [x["arrival"]["status"] for x in draft["items"]], ["match", "miss"]
        )
        self.assertEqual(self.rows(), [])
        result = self.call("intake-save", {"nonce": draft["nonce"]})
        self.assertTrue(result["wechat"])
        self.assertTrue(all(r["src"] == "微信粘贴" for r in self.rows()))
        self.assertEqual(set(result["snapshot"]["wechat"]["today"]), {1, 2})
        self.assertEqual(
            result["snapshot"]["jobs"][0]["channel"], intake.WX_PASTE.channel
        )
        with self.assertRaises(ValueError):
            self.call("intake-save", {"nonce": draft["nonce"]})
        self.assertEqual(len(self.rows()), 2)

    def test_wx_only_uses_selected_sources_and_public_articles(self):
        self.target()
        self.subscribe(ALBUM)
        self.subscribe(FEED)
        self.d.q(
            "insert into articles(url,source,added) values(?,?,?)",
            (OTHER + "/x", "手动补充", desk.stamp()),
        )
        self.d.value("net", "42")
        direct = sample(WINTER, "direct")
        pairs = [
            (GROUP, direct),
            (GROUP, ARTICLE),
            ("另一个群", sample(WINTER, "stranger")),
        ]
        with (
            patch(
                "windows_io.visible_groups", return_value=(pairs, {GROUP: ""})
            ) as read,
            patch("sources.online") as online,
            patch(
                "sources.read_article", return_value=sample(SUMMER, "public")
            ) as article,
            patch.object(self.d, "send", side_effect=AssertionError("不能发信")),
            patch.object(self.d, "files", side_effect=AssertionError("不能读普通文件")),
        ):
            self.d.run("chats_wx")
            read.assert_called_once_with([GROUP])
            self.assertEqual(
                {x.args[0]["mode"] for x in online.call_args_list}, {"列表", "订阅"}
            )
            self.assertTrue(all(x.args[0].get("wechat") for x in online.call_args_list))
            self.assertEqual(article.call_args.args[0], ARTICLE)
            self.assertEqual(self.d.value("net"), "42")
            self.d.run("chats_wx")
            self.assertEqual(article.call_count, 1)
        snap = self.call("view", {})
        panel = self.call("wx-panel", {})
        self.assertNotIn(
            "MOCK_PRIVATE_FEED", json.dumps([snap, panel], ensure_ascii=False)
        )
        self.assertEqual(snap["wechat"]["active"], 3)
        self.assertEqual(len(snap["wechat"]["today"]), 2)
        self.assertEqual(snap["wechat"]["pending"], 0)
        self.assertEqual(panel["articles"][0]["via"], "微信独立窗口 · " + GROUP)
        self.assertEqual(len(panel["articles"][0]["ids"]), 1)
        self.assertEqual(panel["readings"][intake.group(GROUP).channel]["added"], 0)
        self.assertEqual(len(self.rows()), 2)

    def test_wx_name_consent_and_subscription_validation(self):
        initial = self.call("wx-panel", {})
        c = self.config()
        self.assertEqual(initial["connect"]["独立群窗口名单"], [GROUP])
        self.assertTrue(studio_wechat.is_source({"url": ALBUM}))
        for url in [
            "示例公众号",
            ARTICLE,
            "http://local.invalid/news",
            "https://mp.weixin.qq.com/",
        ]:
            with self.assertRaises(ValueError):
                self.subscribe(url)
        self.assertEqual(self.config(), c)
        self.subscribe(ALBUM)
        with self.assertRaises(ValueError):
            self.call(
                "configure",
                {
                    "section": "connect",
                    "version": initial["version"],
                    "data": {"独立群窗口": False},
                },
            )
        self.assertTrue(self.config()["独立群窗口"])
        with self.assertRaises(ValueError):
            self.subscribe(ALBUM)
        self.assertEqual(len(self.config()["来源"]), 2)

    def test_partial_poster_preserves_original_article_and_can_be_completed(self):
        self.target()
        self.d.add(ARTICLE, "微信粘贴")

        def partial(url, *, metadata):
            metadata["failed_posters"] = 1
            return sample(WINTER)

        with patch("sources.read_article", side_effect=partial):
            self.d.run("web_wx")
        self.assertEqual(self.call("view", {})["wechat"]["needs"], 1)
        item = self.call("wx-panel", {})["articles"][0]
        self.assertTrue(item["fillable"])
        self.assertEqual(item["ids"], [1])
        preview = self.call(
            "intake-preview",
            dict(
                text=sample(SUMMER, "second"),
                article={"id": item["id"], "version": item["version"]},
            ),
        )
        final = self.call("intake-save", dict(nonce=preview["nonce"]))
        self.assertFalse(final["snapshot"]["wechat"]["needs"])
        item = self.call("wx-panel", {})["articles"][0]
        self.assertFalse(item["fillable"])
        self.assertEqual(set(item["ids"]), {1, 2})
        self.assertTrue(item["manual"])

    def test_window_and_notice_are_counted_separately(self):
        self.config(读取系统通知=True, 微信通知名单=[GROUP])
        pairs = [(GROUP, sample(WINTER)), ("无权限", sample(SUMMER, "other"))]
        with (
            patch("windows_io.notices", return_value=pairs),
            patch(
                "windows_io.visible_groups",
                return_value=([], {GROUP: "请恢复独立群窗口后再更新"}),
            ),
        ):
            self.d.run("chats")
        snap = self.call("view", {})
        panel = self.call("wx-panel", {})
        self.assertEqual(snap["wechat"]["windows"], 1)
        self.assertEqual(snap["wechat"]["notices"], 1)
        self.assertEqual(snap["wechat"]["today"], [1])
        self.assertEqual(
            panel["readings"][intake.group(GROUP, True).channel]["read"], 1
        )
        self.assertIn("恢复", panel["readings"][intake.group(GROUP).channel]["error"])


if __name__ == "__main__":
    unittest.main()
