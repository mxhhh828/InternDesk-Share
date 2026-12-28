"""档期和微信问答只读演练，复用合成内存台账及禁网保护。"""

import copy
import json
import unittest
from datetime import datetime
from unittest.mock import patch

import assistant_local as assistant
import board
import intake
import studio_terms
import studio_wechat
import test_assistant_local as memory
import work_flow


class AssistantPeriod(unittest.TestCase):
    def setUp(self):
        self.book = memory.LocalAssistant()
        self.addCleanup(self.book.doCleanups)
        self.book.setUp()
        self.d, self.c, self.t = self.book.d, self.book.c, self.book.t
        self.c.update(到岗="一月中下旬", 独立群窗口名单=[], 读取系统通知=False)
        self.set_goal("winter")

    def set_goal(self, name, year=2027):
        self.c[studio_terms.FIELD] = {
            **studio_terms.preset(name, year),
            "version": "a" * 24,
        }

    def add(self, uid, timing, *, research=True, age=0, source=None, **fields):
        title = "澄野证券 · 电子行业研究实习生" if research else "明月公募基金 · 权益投研实习生"
        raw = f"岗位职责：跟踪上市公司财报。\n工作地点：上海。\n实习安排：{timing}。\n要求：研究生优先，至少六个月。"
        self.book.add(uid, title, raw=raw, age=age, **fields)
        if source:
            intake.save(self.d, uid, source, self.book.at(-age), fields.get("state", "待勘误"))

    def ask(self, question, uid=0):
        cfg = copy.deepcopy(self.c)
        before = list(self.d.q("select id,state,body,subject,filename from jobs order by id"))
        with (
            patch.object(studio_terms, "save", side_effect=AssertionError("不应修改目标")),
            patch.object(studio_terms, "decide", side_effect=AssertionError("不应确认到岗")),
            patch.object(studio_wechat, "pull", side_effect=AssertionError("不应发起采集")),
        ):
            result = self.book.ask(question, uid)
        self.assertEqual(self.c, cfg)
        self.assertEqual(
            before, list(self.d.q("select id,state,body,subject,filename from jobs order by id"))
        )
        self.assertNotIn("没有得到可靠结果", result["title"])
        return result

    @staticmethod
    def groups(result):
        return {
            row["label"].split(" · ")[0]: row["ids"]
            for row in result["actions"]
            if row["kind"] == "group"
        }

    def seed(self):
        self.add(1, "2027年7月15日到岗", state="待发")
        self.add(2, "2027年1月15日到岗", age=5)
        self.add(3, "尽快到岗")
        self.add(4, "2027年2月1日到岗")
        self.add(5, "2027年暑期实习", research=False)
        self.add(6, "2027年1月23日到岗", state="已投", sent=self.book.at())
        self.add(7, "2027年1月25日到岗", due="2027-01-02")
        self.add(8, "2027年1月26日到岗", state="排除")

    def test_queries_keep_conflicts_and_unconfirmed_jobs_separate(self):
        self.seed()
        for text in (
            "哪些岗位符合我的寒假到岗时间？",
            "档期合适",
            "找寒假行研岗",
            "当前时间合适的岗位",
            "这个寒假的上海券商行研有哪些",
            "2027 年寒假，找上海卖方二级市场的行业研究实习",
        ):
            with self.subTest(text=text):
                result = self.ask(text)
                groups = self.groups(result)
                self.assertEqual(groups["时间合适"], [2])
                self.assertEqual(groups["求职信时间冲突"], [4])
                self.assertNotIn("时间待确认", groups)
                self.assertIn("仍需核对", result["text"])
                self.assertNotIn("一定可投", result["text"])
        for text in ("时间待确认", "到岗时间未明确的行研", "时间没写明的岗位"):
            with self.subTest(text=text):
                self.assertEqual(self.groups(self.ask(text)), {"时间待确认": [3]})
        self.assertEqual(self.groups(self.ask("时间不符的行研有哪些")), {"时间不符": [1]})

    def test_can_apply_includes_older_available_but_not_conflicting(self):
        self.seed()
        for text in ("现在能投的寒假行研有哪些", "今天可以投递的寒假行研岗位", "有哪些可以投递？"):
            answer = self.ask(text)
            self.assertEqual(self.groups(answer).get("时间合适"), [2])
            self.assertIn("优先核对 1 个", answer["title"])
            self.assertIn("冲突", answer["text"])
        self.assertEqual(self.groups(self.ask("今天新增的寒假行研岗位")), {"求职信时间冲突": [4]})

    def test_variants_of_current_criteria_use_real_filters(self):
        self.seed()
        for q, label, ids in (
            ("跟我的求职信到岗时间冲突的岗位", "求职信时间冲突", [4]),
            ("现在有什么能投的岗位", "时间合适", [2]),
            ("今天收到哪些时间待确认的实习", "时间待确认", [3]),
            ("不要买方，找寒假行研", "时间合适", [2]),
            ("我想投2027年的寒假实习，现在有什么岗位", "时间合适", [2]),
        ):
            with self.subTest(q=q):
                self.assertEqual(self.groups(self.ask(q)).get(label), ids)

    def test_grouped_filters_do_not_mix_in_time_conflicts(self):
        self.seed()
        result = self.ask("寒假行研按买卖方分组")
        self.assertIn("卖方", result["text"])
        self.assertEqual(self.groups(result), {"卖方": [2], "求职信时间冲突": [4]})

    def test_preview_winter_summer_month_and_tracks(self):
        self.seed()
        answer = self.ask("暑期投研")
        self.assertEqual(self.groups(answer), {"求职信时间冲突": [5]})
        self.assertIn("临时", answer["text"])
        self.assertIn("未更改", answer["text"])
        self.assertEqual(self.groups(self.ask("找1月入职的行研岗位")), {"时间合适": [2]})
        self.assertEqual(self.groups(self.ask("找一月到岗的行研岗位")), {"时间合适": [2]})
        self.assertEqual(self.groups(self.ask("2027年暑假券商行研")), {"求职信时间冲突": [1]})
        self.assertEqual(self.groups(self.ask("2028年暑期投研")), {})
        self.assertIn("已结束", self.ask("去年暑假行研")["title"])

    def test_no_goal_hypothetical_does_not_save_dates(self):
        del self.c[studio_terms.FIELD]
        self.add(1, "2027年1月21日到岗")
        self.assertIn("选择到岗时间", self.ask("档期合适的岗位")["title"])
        self.assertEqual(self.groups(self.ask("这个寒假哪些行研可以投递")), {"时间合适": [1]})
        self.assertNotIn(studio_terms.FIELD, self.c)
        self.assertIn("一个", self.ask("寒假和暑期投研")["text"] + self.ask("寒假和暑期投研")["title"])

    def test_december_rollover(self):
        self.book.t = datetime(2026, 12, 27, 11, 0, tzinfo=self.t.tzinfo)
        self.add(1, "2027年1月20日到岗")
        self.add(2, "2028年1月20日到岗")
        for text in ("这个寒假的行研", "明年寒假行研", "一月到岗的行研"):
            self.assertEqual(self.groups(self.ask(text))["时间合适"], [1])
        self.assertEqual(self.groups(self.ask("后年寒假行研"))["时间合适"], [2])

    def test_one_job_queue_today_steps_and_shortlist(self):
        self.seed()
        for q in ("#1能投吗", "#1是否符合寒假到岗时间", "这份怎么投"):
            reply = self.ask(q, 1)
            self.assertIn("暂停发送", reply["text"])
            self.assertIn("时间不符", reply["text"])
            self.assertNotIn("实际发出前", reply["text"])
        self.assertIn("求职信", self.ask("核对 #4 的投递风险")["text"])
        self.assertIn("到岗时间暂停", self.ask("队列今天会发几封？")["text"])
        first = self.ask("今天先做什么")
        self.assertIn("先看 #2", first["text"])
        self.assertNotIn("先看 #4", first["text"])
        self.assertIn("冲突", first["text"])
        rank = assistant.compare(self.d, self.c, self.t, [1, 2, 3, 4])
        self.assertEqual(self.groups(rank), {"查看优先组": [2]})
        self.assertIn("时间待确认", rank["text"])
        self.assertIn("求职信时间冲突", rank["text"])

    def test_manual_confirmation_is_scoped_to_active_target(self):
        self.add(1, "到岗日期待沟通")
        self.assertIn("时间待确认", self.groups(self.ask("时间待确认")))
        info = studio_terms.describe(self.d, self.c, work_flow.lookup(self.d, 1), self.t.date())
        self.d.value("term-confirm/1", info["revision"])
        self.assertEqual(self.groups(self.ask("档期合适")), {"时间合适": [1]})
        self.assertIn("已确认可到岗", self.ask("#1能投吗")["text"])
        self.assertEqual(self.groups(self.ask("暑假时间待确认")), {"时间待确认": [1]})
        self.d.q("update jobs set raw='到岗时间另行沟通' where id=1")
        self.assertEqual(self.groups(self.ask("档期合适")), {})

    def test_custom_dates_and_expired_target(self):
        self.c[studio_terms.FIELD] = {
            "version": "b" * 24,
            "mode": "custom",
            "start": "2027-01-15",
            "end": "2027-01-18",
        }
        self.add(1, "2027年1月16日到岗")
        self.add(2, "2027年1月22日到岗")
        answer = self.ask("档期合适")
        self.assertIn("2027-01-15", answer["title"])
        self.assertEqual(self.groups(answer), {"时间合适": [1]})
        self.set_goal("winter", 2026)
        self.assertIn("已结束", self.ask("档期合适")["title"])
        self.assertNotIn("先看 #", self.ask("今天先做什么")["text"])

    def test_private_inputs_and_mutations_stay_out(self):
        self.seed()
        self.c["到岗"] = "私密手机 13888888888"
        self.d.q("update jobs set role='私密邮箱 secret@corporate.invalid' where id=2")
        answer = self.ask("寒假实习生")
        self.assertNotIn("13888888888", str(answer))
        self.assertNotIn("secret", str(answer))
        for query in ("帮我投寒假行研", "改成暑期投研", "删除微信今天的岗位"):
            self.assertFalse(self.groups(self.ask(query)))
        self.assertNotIn("收件人", self.ask("微信今天收到哪些")["text"])


class WeChatInbox(unittest.TestCase):
    def setUp(self):
        self.book = memory.LocalAssistant()
        self.addCleanup(self.book.doCleanups)
        self.book.setUp()
        self.d, self.c, self.t = self.book.d, self.book.c, self.book.t
        self.c.update(到岗="一月中下旬", 独立群窗口名单=[], 读取系统通知=False)
        self.source = {
            "url": "https://mock.invalid/?token=privateToken",
            "mode": "订阅",
            "wechat": True,
            "alias": "合成长标题",
        }
        self.c["来源"].append(self.source)
        for uid, ref, state, age, timing in (
            (1, intake.group("私密群名"), "待勘误", 0, "2027年1月22日到岗"),
            (2, intake.group("组二", True), "待勘误", 0, "具体日期待沟通"),
            (3, intake.WECHAT, "待勘误", 0, "2027年暑假入职"),
            (4, intake.WX_PASTE, "待勘误", 0, "2027年2月15日到岗"),
            (5, intake.web(self.source, "私密订阅名"), "待发", 0, "2027年1月18日到岗"),
            (6, intake.MANUAL, "待勘误", 0, "2027年1月22日到岗"),
            (7, intake.GROUP, "排除", 0, "时间不详"),
            (8, intake.GROUP, "重复", 0, "时间不详"),
            (9, intake.GROUP, "历史群消息", 0, "时间不详"),
            (10, intake.GROUP, "已投", 0, "时间不详"),
            (11, intake.GROUP, "待勘误", 1, "2027年1月22日到岗"),
        ):
            self.book.add(uid, age=age, state=state, raw="实习安排：" + timing)
            intake.save(self.d, uid, ref, self.book.at(-age), state)

    def test_today_is_exactly_the_wechat_inbox(self):
        board_data = board.snapshot(self.d, self.c, self.t)
        ids = set(studio_wechat.summary(self.d, self.c, board_data)["today"])
        self.assertEqual(ids, {1, 2, 3, 4, 5, 10})
        for query in (
            "微信今天收到哪些",
            "今天微信新增的岗位",
            "微信今日新增有多少",
            "今天微信收到了多少JD",
        ):
            with self.subTest(query=query):
                result = self.book.ask(query)
                self.assertIn("微信 · 今日新增", result["title"])
                self.assertNotIn("〔已隐去〕", result["title"])
                self.assertEqual(self.book.jobs(query), ids)
                self.assertNotIn("privateToken", json.dumps(result))
        self.assertEqual(self.book.jobs("公众号今天新增的岗位"), {3, 5})
        self.assertEqual(self.book.jobs("微信群今天收到了哪些"), {1, 2, 10})

    def test_today_grouped_by_time_uses_active_and_other_buckets(self):
        self.c[studio_terms.FIELD] = {**studio_terms.preset("winter", 2027), "version": "c" * 24}
        answer = self.book.ask("微信今天收到哪些")
        groups = AssistantPeriod.groups(answer)
        self.assertEqual(
            groups,
            {
                "时间合适": [5, 1],
                "时间待确认": [2],
                "时间不符": [3],
                "求职信时间冲突": [4],
                "其他进度": [10],
            },
        )
        self.assertEqual(
            AssistantPeriod.groups(self.book.ask("微信今天收到的时间待确认岗位")), {"时间待确认": [2]}
        )
        self.assertEqual(
            AssistantPeriod.groups(self.book.ask("微信今天收到的寒假行研"))["时间合适"], [5, 1]
        )
