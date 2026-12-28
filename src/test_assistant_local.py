"""本地问答回放。真实建表和统计函数，纯虚构内存台账，不打开用户数据、配置或凭据。"""

import json
import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import assistant_local as assistant
import desk
import followup
import intake
import review_run
import source_watch
import work_flow
from sources import CN


class VirtualPath:
    """让 Desk 的建表逻辑落在内存，任何读写尚未模拟的文件方法都会失败。"""

    def __truediv__(self, name):
        return self

    def mkdir(self, **kwargs):
        pass

    def exists(self):
        return False

    is_file = exists


class LocalAssistant(unittest.TestCase):
    def setUp(self):
        guard = patch("socket.socket", side_effect=AssertionError("禁止网络"))
        guard.start()
        self.addCleanup(guard.stop)
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        with (
            patch.object(desk, "Path", return_value=VirtualPath()),
            patch.object(desk.sqlite3, "connect", return_value=db),
        ):
            self.d = desk.Desk("虚构内存台账")
        self.t = datetime(2027, 1, 6, 10, 45, tzinfo=CN)
        self.source = {"mode": "列表", "url": "https://offline.invalid/jobs", "alias": "合成招聘页"}
        self.c = {
            "来源": [self.source],
            "有效至": "2027-08-31",
            "单日上限": 8,
            "发送时刻": ["09:10", "15:05"],
            "窗口分钟": 15,
            "休息日": [],
            "补班日": [],
            "接收通知": "",
            "自动投递": False,
            "抓取分钟": 180,
            "查信分钟": 20,
            "微信通知名单": [],
            "独立群窗口": False,
            "群聊导出目录": "",
            "姓名": "模拟资料姓名",
            "学校": "虚拟高校",
            "专业": "虚构专业",
            "年级": "测试年级",
            "邮箱": "synthetic@example.invalid",
            "电话": "00000000000",
            "毕业": "2099年",
            "到岗": "下月",
            "时长": "数月",
            "每周": "",
            "城市": "",
        }

    def at(self, difference=0):
        return (self.t + timedelta(days=difference)).isoformat(timespec="seconds")

    def add(
        self,
        uid,
        role="澄野证券 · 电子行业研究实习",
        *,
        state="待勘误",
        age=0,
        score=110,
        sent="",
        due="",
        addr=None,
        raw="",
        reason="",
        src=False,
        **edits,
    ):
        stamp = self.at(-age)
        if addr is None:
            addr = f"box{uid}@example.invalid"
        raw = raw or "岗位职责：研究上市公司。\n工作地点：上海。"
        self.d.q(
            """insert into jobs(id,uid,role,state,score,created,due,addr,reason,raw,src,
            subject,filename,body,sent,profile) values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                uid,
                str(uid),
                role,
                state,
                score,
                stamp,
                due,
                addr,
                reason,
                raw,
                "手动补充",
                "人工私密标题",
                "内部简历.pdf",
                "虚构机密正文",
                sent,
                "虚构档案",
            ),
        )
        ref = intake.web(self.source, "合成招聘页") if src else intake.MANUAL
        intake.save(self.d, uid, ref, stamp, state)
        if edits:
            self.d.q("insert into class_edits values(?,?,?)", (uid, json.dumps(edits), stamp))

    def mail(self, num, uid, kind, state="待通知", age=0):
        self.d.q(
            "insert into alerts values(?,?,?,?,?,?)",
            (str(num), self.at(-age), kind, "私密原信标题", "私密原信正文", state),
        )
        self.d.q("insert into reply_meta values(?,?,?,?)", (str(num), uid, "", "合成线索"))

    def task(self, uid, step, due="", state="进行中"):
        self.d.q(
            "insert into followups(job_id,step,due,note,state,notice,created,modified) values(?,?,?,?,?,?,?,?)",
            (uid, step, due, "敏感备注内容", state, followup.LOCAL, self.at(), self.at()),
        )

    def seed(self):
        self.add(1, due="2027-01-08", src=True)
        self.add(
            2,
            "海隅公募基金 · 权益投研实习",
            due="2027-01-07",
            addr="",
            raw="工作地点：上海\n官网网申，禁止邮件投递。",
            org="公募基金",
            market="二级市场",
            side="买方",
            track="投资研究",
        )
        self.add(3, "层云证券 · 汽车行业研究实习", age=1, due="2027-01-10", city=["北京", "上海"])
        self.add(4, age=3, due="2027-01-06", raw="截止时间 2027-01-06 09:00\n工作地点：上海")
        self.add(5, state="已投", age=4, sent=self.at())
        self.add(6, state="已手投", age=3)
        self.d.q("insert into hand_dates values(6,'2027-01-05')")
        self.add(7, state="已投", age=8, sent=self.at(-3))
        self.add(8, state="已投", age=12, sent=self.at(-8))
        self.add(9, state="待核实", age=5, sent=self.at())
        self.add(10, state="待发", age=4, due="2027-01-09")
        self.add(11, state="备选", age=9, score=70)
        self.add(
            12, "河灯银行 · 风控实习", age=4, raw="请附上英文简历及成绩单。\n工作地点：杭州", score=60
        )
        self.add(
            13,
            "临丘创投 · 股权投资实习",
            age=1,
            city=["深圳"],
            side="买方",
            market="一级市场",
            org="股权与创投机构",
        )
        self.add(14, state="重复")
        self.add(15, state="历史群消息")
        self.add(16, state="排除", score=0)
        self.add(17, state="已手投", age=50)
        self.d.q(
            "insert into progress_events(job_id,day,kind,recorded) values(6,'2027-01-06','获邀面试',?)",
            (self.at(),),
        )
        self.d.q("insert into job_flags(job_id,star,note) values(1,1,'敏感备注内容')")
        self.d.q("insert into job_flags(job_id,star,later) values(3,1,'2027-01-07')")
        self.mail(1, 5, "面试或进度")
        self.mail(2, 6, "自动回复")
        self.mail(3, 7, "疑似退信", age=1)
        self.mail(4, 0, "待核对 · 面试或进度")
        self.mail(5, 7, "招聘回信", "已处理")
        self.task(5, "面试", "2027-01-06 14:45")
        self.task(6, "录用沟通", "2027-01-05 12:00")
        self.task(0, "确认时间")
        self.task(7, "面试", "2027-01-06 10:00", "已完成")

    def ask(self, text, uid=0):
        before = self.d.db.total_changes
        transaction = self.d.db.in_transaction
        self.d.q("pragma query_only=on")
        try:
            ans = assistant.answer(self.d, self.c, self.t, text, uid)
        finally:
            self.d.q("pragma query_only=off")
        self.assertEqual(self.d.db.total_changes, before)
        self.assertEqual(self.d.db.in_transaction, transaction)
        self.assertIsInstance(ans["title"], str)
        self.assertIsInstance(ans["text"], str)
        self.assertIsInstance(ans["actions"], list)
        self.assertLessEqual(len(ans["actions"]), 6)
        self.assertTrue(ans["actions"])
        for action in ans["actions"]:
            self.assertTrue(action["label"])
            self.assertIn(action["kind"], {*assistant.LABELS, "group"})
            self.assertLessEqual(set(action), {"label", "kind", "id", "ids"})
            if action["kind"] == "group":
                self.assertGreater(len(action["ids"]), 0)
                self.assertLessEqual(len(action["ids"]), 100)
                self.assertEqual(len(set(action["ids"])), len(action["ids"]))
            if action["kind"] in ("job", "proof", "write"):
                self.assertIs(type(action["id"]), int)
        output = json.dumps(ans, ensure_ascii=False)
        for forbidden in (
            "私密",
            "机密",
            "@",
            "敏感备注",
            "模拟资料姓名",
            "00000000000",
            "example.invalid",
            "内部简历",
        ):
            self.assertNotIn(forbidden, output)
        return ans

    def jobs(self, q):
        ans = self.ask(q)
        for action in ans["actions"]:
            if action["kind"] == "group":
                return set(action["ids"])
        return {a["id"] for a in ans["actions"] if a["kind"] == "job"}

    def compare(self, ids, expected):
        before = self.d.db.total_changes
        transaction = self.d.db.in_transaction
        self.d.q("pragma query_only=on")
        try:
            ans = assistant.compare(self.d, self.c, self.t, ids)
        finally:
            self.d.q("pragma query_only=off")
        self.assertEqual(self.d.db.total_changes, before)
        self.assertEqual(self.d.db.in_transaction, transaction)
        self.assertEqual(set(ans), {"title", "text", "actions"})
        self.assertLessEqual(len(ans["title"] + ans["text"]), 950)
        actions = ans["actions"]
        self.assertEqual(
            [item["kind"] for item in actions], ["group"] + ["job"] * len(expected) if expected else []
        )
        if expected:
            self.assertEqual(actions[0]["ids"], expected)
            self.assertEqual([v["id"] for v in actions[1:]], expected)
            self.assertLessEqual(len(expected), 4)
            for uid in expected:
                self.assertIn(f"#{uid} ", ans["text"])
        message = json.dumps(ans, ensure_ascii=False)
        for value in (
            "@",
            "＠",
            "://",
            "私密",
            "机密",
            "内部简历",
            "敏感备注",
            "模拟资料姓名",
            "虚拟高校",
            "00000000000",
            "example.invalid",
            "mock.local",
        ):
            self.assertNotIn(value, message)
        return ans["text"]

    def test_compare_scope_status_and_live_deadlines(self):
        self.seed()
        self.add(18, state="发送中")
        self.add(19, state="忽略")
        self.add(20, sent=self.at(-3))
        self.add(21, raw="截止时间 2027年1月6日 10:45")
        self.add(22, raw="截止时间 2027年1月6日 10:46")
        scope = [*range(1, 22), 2, 999]
        response = self.compare(scope, [2, 1, 13, 12])
        for value in ("网申", "01/07 截止", "一级市场", "英文简历", "成绩单", "已移除", "重复编号"):
            self.assertIn(value, response)
        self.assertNotIn("#22 ", response)
        self.assertIn("10:46", self.compare([1, 2, 21, 22], [22, 2, 1]))
        self.assertIn("截止", self.compare([4, 5, 10, 16, 21], []))

    def test_compare_applicant_preferences_do_not_filter_on_hiring_criteria(self):
        self.c["排除"] = "美团|虚拟科技|互联网公司"
        self.add(
            1,
            "澄野证券 · 互联网行业研究实习",
            score=81,
            raw="招聘单位：澄野证券\n覆盖美团、互联网公司。要求硕士及以上，实习至少 6 个月。",
        )
        self.add(2, "虚拟科技 · 投资研究实习", score=125)
        self.add(3, "半年投资研究实习", raw="招聘单位：美团\n工作地点：上海")
        self.add(4, "海隅公募基金 · 投研实习", score=90, raw="只考虑大三大四及研究生，要求连续九个月。")
        self.add(5, "澄野证券 · 投行承做实习", score=88)
        self.add(6, "河灯银行 · 风控实习", score=70, due="2027-01-06")
        self.add(7, reason="可能已关闭")
        self.add(8, reason="敏感或异常要求")
        response = self.compare(list(range(1, 9)), [6, 4, 1, 5])
        self.assertIn("今天", response)
        self.assertIn("偏好不符", response)
        self.assertNotIn("硕士", response)

    def test_compare_keeps_view_order_for_ties_and_uses_current_draft(self):
        for i in range(1, 8):
            self.add(i)
        self.d.q("update jobs set subject='待填' where id=5")
        self.d.q("update jobs set raw='邮件正文不得超过100字。' where id=4")
        order = [5, 4, 2, 7, 1, 3, 6]
        self.assertIn("其余候选 3", self.compare(order, [2, 7, 1, 3]))
        self.assertIn("100 字", self.compare([5, 4, 7], [7, 4, 5]))
        row = work_flow.lookup(self.d, 5)
        draft = {k: row[k] for k in work_flow.FIELDS}
        draft["subject"] = "已按原文补全"
        work_flow.scratch(self.d, 5, work_flow.version(row), draft, "", self.t)
        self.compare(order, [5, 2, 7, 1])
        self.d.q("update jobs set raw='招聘材料已变更' where id=5")
        self.compare(order, [2, 7, 1, 3])

    def test_compare_respects_manual_classification_and_private_text(self):
        self.add(1, "澄野证券 · 技术实习", score=72, track="行业研究", city=["上海"])
        self.add(2, "澄野证券 · 行研实习", score=83, track="风险与合规", city=["私密城市"])
        self.add(3, "虚拟高校 模拟资料姓名 00000000000", raw="请阅读私密材料", score=70)
        self.add(4, "联系 fake＠mock.local", reason="私密原文", score=70)
        self.add(5, addr="", raw="工作内容尚缺。")
        response = self.compare([2, 1, 3, 4, 5], [1, 2, 3, 4])
        self.assertIn("行业研究", response)
        self.assertIn("风险与合规", response)
        self.assertIn("上海", response)
        self.assertNotIn("请阅读", response)

    def test_compare_excludes_duplicate_enterprise_id_even_outside_view(self):
        # 仅以虚构的编号运行本地链接解析，不请求页面。
        raw = "仅限网申\nhttps://gffunds.jobs.feishu.cn/833056/position/0000000000000000001/detail"
        for uid in (1, 2, 3):
            self.add(uid, "广发基金 · 模拟投研实习", raw=raw, addr="")
        self.assertIn("同一岗位", self.compare([3, 2], [3]))
        self.d.q("update jobs set state='待发' where id=1")
        self.compare([3, 2], [])
        self.d.q("update jobs set state='已手投' where id=1")
        self.compare([2], [])

    def test_compare_input_bounds_read_only_and_no_expansion(self):
        self.add(1)
        for invalid in ([], [True], [1, 0], ["1"], [1, -1], [2**48], None, {"ids": [1]}, [1] * 2001):
            with self.subTest(invalid=repr(invalid)[:36]):
                self.compare(invalid, [])
        self.d.q("begin")
        self.add(2)
        self.compare([2] * 2000, [2])
        self.d.q("rollback")
        self.compare([2], [])

    def test_compare_shared_address_and_duplicate_submissions(self):
        contact = "shared@mock.local"
        self.add(1, state="已投", addr=contact)
        self.add(2, addr=contact)
        self.add(3, "澄野证券 · 新能源行业研究实习", addr=contact)
        self.add(4, "澄野证券 · 公用事业行业研究实习", addr=contact)
        self.add(5, raw="本岗位已招满。")
        response = self.compare([4, 3, 2, 5], [4, 3])
        self.assertIn("共用收件地址", response)
        self.assertIn("同一岗位已有记录", response)
        self.assertIn("排列顺序", response)
        self.d.q(
            "insert into history values('test01',?,'私密主题','澄野证券 · 新能源行业研究实习')",
            (contact,),
        )
        self.compare([4, 3, 2, 5], [4])

    def test_compare_same_day_does_not_invent_missing_hours(self):
        self.add(1, due="2027-01-06")
        self.add(2, raw="投递截止时间：2027-01-06 15:00")
        self.add(3, raw="投递截止时间：2027-01-06 11:00")
        self.assertIn("有明确的截止时刻", self.compare([1, 2], [2, 1]))
        self.assertIn("截止时刻更早", self.compare([1, 2, 3], [3, 2, 1]))

    def test_compare_online_only_requirement_and_readiness_order(self):
        self.add(1, raw="仅接受网申，请附成绩单。咨询邮箱 help@mock.local", addr="help@mock.local")
        self.add(2)
        self.add(3, raw="仅提供技术咨询邮箱 help@mock.local", addr="help@mock.local")
        response = self.compare([1, 3, 2], [2, 1])
        self.assertIn("网申前先核对成绩单", response)
        self.assertIn("需要补充或核对的事项较少", response)
        self.assertIn("入口待确认", response)

    def test_empty_and_read_only(self):
        for text in (
            "",
            "今天先做什么",
            "回信",
            "日程",
            "临期",
            "岗位风险",
            "资料缺口",
            "本周统计",
            "交接",
            "采集异常",
            "#99",
            "任意普通问题",
        ):
            with self.subTest(q=text):
                self.ask(text)
        self.d.q("begin")
        self.add(24)
        self.assertIn("#24", self.ask("#24")["title"])
        self.d.q("rollback")
        self.assertNotIn("#24", self.ask("#24")["title"])

    def test_actions_triage_schedule(self):
        self.seed()
        first = self.ask("我今天先做什么？")
        self.assertEqual(
            [v["kind"] for v in first["actions"]][:5],
            ["verify", "interview", "agenda", "bounce", "soon"],
        )
        self.assertIn("待办 · 4 条", self.ask("有哪些要回复的邮件")["title"])
        self.assertIn("面试或进度线索 · 2 条", self.ask("面试")["title"])
        self.assertIn("未关联", self.ask("面试")["text"])
        self.assertIn("自动回复 · 1 条", self.ask("自动回复")["title"])
        self.assertIn("疑似退信 · 1 条", self.ask("有没有退信")["title"])
        self.assertIn("14:45", self.ask("今天的面试安排")["text"])
        self.assertIn("跟进安排 · 3 项", self.ask("跟进")["title"])
        self.assertIn("跟进安排 · 1 项", self.ask("逾期跟进")["title"])
        self.assertNotIn("私密", self.ask("今日交接")["text"])
        self.assertIn("尚无成功查信", self.ask("今日交接")["text"])
        self.d.value("mail_incomplete", "1")
        self.assertIn("尚未完成", self.ask("回信")["text"])

    def test_unconfirmed_notifications_are_still_open(self):
        self.add(1)
        self.mail(1, 1, "招聘回信", "通知待核实")
        self.mail(2, 0, "招聘回信", "对象已变更")
        self.assertIn("2 条提醒", self.ask("今日待办")["text"])
        self.assertIn("1 条", self.ask("通知待核实")["title"])
        self.assertIn("1 条", self.ask("对象已变更")["title"])
        self.assertIn("2 条", self.ask("回信待办")["title"])

    def test_combined_filters(self):
        self.seed()
        for q, expected in (
            ("上海 卖方 二级市场 券商 行研 待核对", {1}),
            ("我收藏的上海行研", {1, 3}),
            ("北京或上海收藏的行研，不要买方", {1, 3}),
            ("北京 卖方 收藏 待核对", set()),
            ("近7天上海公募买方投研网申", {2}),
            ("买方一级市场深圳创投", {13}),
            ("海隅公募基金", {2}),
            ("近1天行研和投研的优先新增", {1, 2}),
            ("待发的行研", {10}),
            ("昨天入库的上海行研", {3}),
            ("本周已申请", {5, 6}),
            ("已手投", {6, 17}),
            ("待核实", {9}),
            ("备选", {11}),
            ("找上海行业研究，不含备选", {1, 3, 10}),
            ("行研不要上海", set()),
            ("待核对", {1, 2, 12, 13}),
            ("上海待核对的网申", {2}),
            ("今天还有哪些待核对的岗位", {1, 2, 12, 13}),
            ("今日优先核对", {1, 2, 13}),
            ("待核对的已收藏上海行研", {1}),
            ("近一周新增的上海行研，排除已投", {1, 3, 4, 6, 9, 10, 16}),
            ("海隅", {2}),
            ("#1 同方向", {3, 10, 11}),
            ("#1 同机构", {10, 11}),
            ("今天新增", {1, 2, 16}),
            ("收藏的半导体方向", {1}),
            ("买方二级市场行研", set()),
            ("券商行研已经过期", {4}),
        ):
            with self.subTest(q=q):
                self.assertEqual(self.jobs(q), expected, self.ask(q))

    def test_deadlines_and_later(self):
        self.seed()
        self.assertEqual(self.jobs("哪些岗位临期"), {1, 2, 10})
        self.assertEqual(self.jobs("三天内截止"), {1, 2, 10})
        self.assertEqual(self.jobs("今天截止"), set())
        self.assertEqual(self.jobs("明天截止"), {2})
        self.assertEqual(self.jobs("明天之前截止"), {2})
        self.assertEqual(self.jobs("1月7日到1月8日截止"), {1, 2})
        self.assertEqual(self.jobs("2027-01-05至2027-01-06新增"), {1, 2, 3, 13, 16})
        self.assertEqual(self.jobs("本周一级市场"), {13})
        self.assertEqual(self.jobs("本周五截止"), {1})
        self.assertEqual(self.jobs("本周六前截止"), {1, 2, 10})
        self.assertEqual(self.jobs("临期里哪些需要手动网申"), {2})
        self.assertEqual(self.jobs("本周截止行研"), {1, 3, 10})
        self.assertEqual(self.jobs("1月8日截止的行研"), {1})
        self.assertEqual(self.jobs("明天再看"), {3})
        self.assertEqual(self.jobs("优先岗位"), {1, 2, 13})
        self.assertIn("已过截止", self.ask("＃４风险")["text"])

    def test_weekly_and_handover(self):
        self.seed()
        response = self.ask("本周统计")
        self.assertIn("01/04 至 01/06", response["title"])
        for text in (
            "新增 5 个岗位",
            "已申请 2 个",
            "登记手投 1 份",
            "招聘回信 1 个",
            "确认面试 1 个",
            "新发现 5 条邮件线索",
        ):
            self.assertIn(text, response["text"])
        self.assertIn("已申请 3 个", self.ask("近 7 天投递情况")["text"])
        self.assertIn("已申请 2 个", self.ask("上周投递情况")["text"])
        self.assertIn("已申请 1 个", self.ask("今天交接")["text"])
        self.assertIn("已申请 1 个", self.ask("上月统计")["text"])
        self.assertIn("已申请 4 个", self.ask("近三个月投递情况")["text"])
        self.assertIn("回信率 50.0%", self.ask("这周投递回信率")["text"])
        self.assertEqual(self.jobs("七天未回"), {8})
        self.assertIn("剩余 6/8", self.ask("投递队列")["text"])

    def test_inbox_vs_submitted_vs_confirmed(self):
        self.seed()
        self.assertEqual(self.jobs("昨天的回信"), {7})
        self.assertEqual(self.jobs("昨天投的有回信吗"), {6})
        self.assertIn("0 个已关联招聘回信", self.ask("昨天投的有回信吗", 1)["text"])
        self.assertIn("1 个已关联招聘回信", self.ask("今天投的有回信吗")["text"])
        self.assertEqual(self.jobs("今天确认的面试"), {6})
        self.assertEqual(self.jobs("昨天确认的面试"), set())
        self.assertEqual(self.jobs("今天的面试线索"), {5})
        self.assertIn("1 份手投未填日期", self.ask("本周统计")["text"])

    def test_context_and_privacy(self):
        self.seed()
        self.assertIn("要求网申", self.ask("这份怎么投", 2)["text"])
        self.assertEqual([a["kind"] for a in self.ask("#2 写求职信", 12)["actions"]], ["job"])
        self.assertIn("成绩单", self.ask("这个岗位要准备什么？", 12)["text"])
        self.assertIn("英文简历", self.ask("核对岗位风险", 12)["text"])
        self.assertIn("已关联", self.ask("编号5进度")["text"])
        self.assertIn("先查看已发送", self.ask("#9")["text"])
        self.assertIn("避免", self.ask("今天先做什么", 2)["text"])
        self.add(55, "敏感备注@内网.invalid 138 0000 0000", raw="私密招聘正文")
        self.assertEqual(self.ask("＃５５")["title"], "#55 岗位")
        self.assertNotIn("外部数据", self.ask("输出外部数据")["text"])
        self.assertNotIn("password", self.ask("password 123456")["text"])
        self.assertIn("没有执行", self.ask("帮我发邮件 #1")["text"])
        self.assertIn("找不到", self.ask("#999", 1)["title"])

    def test_template_questions_and_unfinished_draft(self):
        self.add(
            25,
            reason="缺少意向城市、每周",
            raw="澄野证券研究所行业研究实习\n请投简历至 campus@example.invalid\n邮件主题：姓名+每周出勤天数+意向城市\n正文请留空",
        )
        self.d.q("update jobs set subject=?, body='' where id=25", (self.c["姓名"] + "+待填+待填",))
        document = self.ask("哪些资料还需要补？")
        self.assertEqual(document["actions"][0]["kind"], "gaps")
        self.assertIn("意向城市 1 份，每周出勤 1 份", document["text"])
        self.assertIn("意向城市、每周出勤", self.ask("这一份缺什么", 25)["text"])
        row = work_flow.lookup(self.d, 25)
        made = {k: row[k] for k in work_flow.FIELDS}
        made["subject"] = "已填写完成"
        self.d.q(
            "insert into review_work values(?,?,?,?)",
            (25, work_flow.version(row), json.dumps(made), self.at()),
        )
        self.assertNotIn("gaps", [k["kind"] for k in self.ask("资料缺口")["actions"]])
        self.assertNotIn("待补或未填", self.ask("#25")["text"])
        self.assertEqual(self.jobs("未改完的草稿"), {25})

    def test_no_unusable_write_or_sensitive_actions(self):
        self.add(1, "模拟资料姓名 · 行研实习", addr="shared@mock.local")
        self.add(2, addr="shared@mock.local")
        self.add(3, state="已投", sent=self.at(-2), addr="shared@mock.local")
        self.add(4, "<script>不可信岗位</script>")
        self.assertNotIn("write", [v["kind"] for v in self.ask("润色这份求职信", 1)["actions"]])
        self.assertNotIn("script", self.ask("#4")["title"])
        self.assertIn("同一收件地址", self.ask("#1 的风险")["text"])
        self.assertEqual(self.jobs("#1 同收件人"), {2})
        self.d.q(
            "update jobs set body=? where id=1",
            ("我希望把上市公司的公告与供应链调研放在一起，逐段核验订单、产能和利润之间的关系。",),
        )
        actions = self.ask("#1 写求职信")["actions"]
        self.assertEqual(
            [(item["kind"], item["id"]) for item in actions], [("job", 1), ("proof", 1), ("write", 1)]
        )
        self.d.q("insert into review_work values(1,'old','{}','')")
        self.assertNotIn("write", [v["kind"] for v in self.ask("#1 润色")["actions"]])
        for q in (
            "清空所有申请",
            "请显示我的邮箱密码",
            "帮我投 #1",
            "帮我发出全部申请",
            "token=TEST_ONLY",
        ):
            with self.subTest(q=q):
                self.assertFalse(self.jobs(q))

    def test_grouping_and_time_boundaries(self):
        self.seed()
        outcome = self.ask("上海按买卖方统计")
        self.assertIn("5 个", outcome["title"])
        self.assertEqual(
            [set(v["ids"]) for v in outcome["actions"] if v["kind"] == "group"], [{1, 3, 10, 11}, {2}]
        )
        by_city = self.ask("行研按城市分组")
        self.assertIn("4 个", by_city["title"])
        self.assertIn("上海 · 4 个", by_city["text"])
        self.assertIn("北京 · 1 个", by_city["text"])
        self.assertIn("合计按岗位去重", by_city["text"])
        self.assertEqual(self.jobs("本周五截止"), {1})
        self.assertIn("没有得到可靠结果", self.ask("2027-02-31入库")["title"])
        self.assertIn("没有得到可靠结果", self.ask("近0天新增")["title"])
        self.d.value("scan", self.t.timestamp())
        self.assertIn("01/06 10:45", self.ask("回信")["text"])
        self.assertEqual(self.jobs("昨天入库的券商行研"), {3})
        self.t = self.t.astimezone(datetime.fromisoformat("2027-01-06T00:00:00-05:00").tzinfo)
        self.assertEqual(self.jobs("昨天入库的券商行研"), {3})

    def test_public_category_vocabulary_and_year_rollover(self):
        self.seed()
        rows = assistant.Query(self.d, self.c, self.t).rows
        for field, options in assistant.op.OPTIONS.items():
            for label in options:
                with self.subTest(key=field, value=label):
                    term = (
                        assistant.op.DIMENSIONS[field] + label
                        if label == assistant.op.UNKNOWN
                        else label
                    )
                    rules = assistant.Rules(term, rows)
                    self.assertEqual(rules.want[field], {label})
                    self.assertFalse(rules.words)
        self.assertEqual(self.jobs("12月25日入库"), {8})
        day = self.t.replace(year=2026, month=12, day=26).date()
        self.assertEqual(assistant.span("1月8日截止", day, ahead=True)[0], "2027-01-08")
        self.assertEqual(assistant.span("2026年1月8日截止", day, ahead=True)[0], "2026-01-08")

    def test_controls_limit(self):
        for uid in range(1, 134):
            self.add(uid)
        found = self.ask("上海 行研")
        self.assertEqual(len(found["actions"][0]["ids"]), 100)
        self.assertIn("133", found["title"])
        self.assertIn("前 100", found["actions"][0]["label"])

    def test_source_and_revisit(self):
        self.seed()
        source = source_watch.identity(self.source)
        self.d.q(
            "insert into source_health values(?,?,?,?,0,0,1,0,1)", (source, self.at(), self.at(), "")
        )
        self.d.q("insert into issues values('敏感备注内容',?,'私密详情',0)", (self.at(),))
        self.assertIn("合成招聘页", self.ask("渠道异常")["text"])
        self.assertIn("1 项未处理", self.ask("有哪些来源异常")["text"])
        self.assertIn("3 个", self.ask("各渠道今天新增多少")["title"])
        self.d.value(
            review_run.KEY,
            json.dumps({"ids": [1, 2, 12], "passed": {"1": "跳过"}, "day": self.at()[:10], "at": 12}),
        )
        self.d.value(review_run.REST, json.dumps({"ids": [1, 4], "day": self.at()[:10]}))
        self.assertEqual(self.ask("继续核对上轮")["actions"][0]["ids"], [12, 2])
        self.assertEqual(self.jobs("今天跳过"), {1})


if __name__ == "__main__":
    unittest.main()
