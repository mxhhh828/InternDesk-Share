"""本机模拟 Windows 微信收件。仅使用临时台账、合成岗位和假 PDF。"""

import json
import shutil
import tempfile
import textwrap
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import article_flow
import board
import desk
import intake
import letters
import sources
import studio_terms
import studio_wechat
import wx_entries as entries

NOW = datetime(2026, 12, 27, 10, 20, tzinfo=sources.CN)
GROUP = "虚构金融实习群"
ACCOUNT = "模拟岗位日报"
ONE = "https://mp.weixin.qq.com/s/ExampleArticle_101"
TWO = "https://mp.weixin.qq.com/s/ExampleArticle_102"
LONG = "https://mp.weixin.qq.com/s?__biz=ABcd%3D%3D&mid=1024&idx=2&sn=examplenonce"
FIRST = "星湾证券半导体行研实习生"
MAIL = "test.jobs@fiction.local"
TEXT = (
    FIRST + "\n岗位职责：分析半导体财务数据并整理会议纪要。\n"
    "到岗时间：2027年1月20日，实习六个月以上。\n"
    "任职要求：大三、大四或研究生优先，每周五天。\n"
    "投递邮箱：" + MAIL + "\n邮件标题：姓名+学校+毕业时间"
)
SECOND = "海原基金暑期投研实习生\n工作内容：跟踪债券现金流。\n七月可到岗。\n简历投递：fund@fiction.local"
CAPTION = "上海某头部券商日常实习生招聘"
ARTICLE = (
    "【工作地点】苏州\n【岗位描述】深度参与IPO和再融资\n"
    "【应聘要求】硕士优先每周5天实习三个月以上尽早到岗\n"
    "【简历投递】请将简历发至 ipo@fiction.local，邮件标题：姓名+学校+毕业时间。"
)
PRIVATE = "SyntheticDontKeepMe"
KEYS = {"added", "ids", "duplicate", "ignored", "partial", "reason", "links"}
INDEXED_ROLES = (
    "云岚证券研究所 · 新兴产业组实习生",
    "Top2券商 · REITs与ABS承做实习",
    "云溪证券·固定收益承做",
    "海原证券 · 研究助理",
    "银汀证券 · 新材料实习生",
    "长霜证券研究所 · 房地产行研实习",
    "迪青证券 · 电新实习",
    "余洋资产管理 · 国际投资实习",
    "海曲证券 · 宏观研究助理",
    "Top3券商 · 科技组实习生",
    "夏木基金 · 投研实习生",
    "桂山证券研究所 · 机械实习生",
)
REGION_TITLE = "金融*5 | 云溪券商、江辰证券等实习帖"
EDITOR = "editor@fiction.local"
REGION_LEAD = "防诈骗，谨防付费招聘\n本期由编辑整理\n编辑邮箱：" + EDITOR
REGION_FOOT = (
    "最后，小编要郑重声明：本平台所有内容仅作分享\n若在求职过程中遇到收取费用请注意风险\n"
    "所有实习信息为小编辛勤整理的结果\n转载请联系\n"
    + EDITOR
    + "\n/你可能还想看/\n广告\n转载、岗位发布请邮件\n"
    + EDITOR
)
REMOTE_POST = (
    "【远程/北京】云溪券商TMT行研实习生招聘\n【岗位职责】\n"
    "1.整理科技类企业研究资料，协助完成访谈。\n2.跟踪行业基本面。\n"
    "【任职要求】\n1.硕士研究生优先，实习六个月以上。\n2.每周到岗四天。\n"
    "【你的收获】\n1.独立研究机会，有实习津贴。\n2.系统培训。\n"
    "【简历投递】\nremote@fiction.local\n邮件和简历命名：岗位-学校-姓名-实习时间"
)
ABS_POST = (
    "【北京/上海】【上海某券商】债务融资总部ABS实习生招聘\n岗位描述：\n"
    "1、深入研究证券化产品。\n2、协助开展债务融资项目。\n岗位要求：\n"
    "1、硕士优先，有相关实习经验。\n2、每周到岗三天。\n工作地点：上海/北京线下\n"
    "bonds@fiction.local\n邮件标题及个人简历标题：姓名-学校-毕业时间-每周到岗天数"
)
INDUSTRY_POST = (
    "【上海】【行研日常实习招聘】\n岗位：\n江辰证券研究所-新兴产业方向（长期）\n"
    "工作地点：上海\n【工作内容】\n协助完成公司分析、调研和会议纪要。\n"
    "【岗位要求】\n1、在读研究生优先。\n2、每周三天以上。\n"
    "简历投递：\nindustry@fiction.local\n邮件标题为“学校-专业-毕业年级-姓名”"
)
HR_POST = (
    "【上海】云溪证券人力资源部HR招聘岗\n岗位职责：\n1、日常校园招聘和候选人沟通。\n"
    "2、支持部门工作安排。\n岗位要求：\n1、本科及以上，执行力强。\n2、相关经验优先。\n"
    "工作地点：上海\n简历投递：\ntalent@fiction.local\n邮件命名：姓名-岗位-学校"
)


REGION_RESEARCH = REMOTE_POST.replace("远程/北京", "远程/上海").replace(
    "云溪券商TMT行研", "云溪证券研究所新兴产业组"
)
REVERSED_REGION = REGION_RESEARCH.replace("远程/上海", "上海/远程")
PORTAL_SITE = "https://careers.example.invalid/"
CAMPUS_POST = (
    "【深圳】云岚资产人力资源实习生\n【岗位职责】\n1、日常校园招聘和候选人沟通。\n"
    "2、支持部门工作安排。\n【任职要求】\n1、本科及以上，执行力强。\n"
    "2、相关经验优先。\n工作地点：深圳\n【简历投递】\n"
    f"①登录{PORTAL_SITE}，选择校招职位投递简历（推荐）；\n"
    "②关注“\n云岚资产招聘\n”公众号，点击进入“加入我们”，选择“校园招聘”投递简历；\n"
    "③将简历发送至hr@example.invalid（简历命名格式：应聘岗位+姓名+实习时间）；\n"
    "【公司简介】\n云岚资产是一家专业的资产管理机构。"
)


def indexed_post(index, address=None):
    """单篇合成合集的一个分区。带编号的职责、要求和待遇均不是第二份工作。"""
    lines = [f"{index}、{INDEXED_ROLES[index - 1]}"]
    if index % 2:
        lines.append("【12-23 最新】")
    lines += [
        "【工作内容】",
        "1.为研究员提供研究支持，协助收集财务资料，梳理上市公司公告及相关行业信息；",
        "IPO项目，项目地在苏州，安排线下实习",
        "2.参与上市公司会议，编写行业研究报告，跟踪上下游变动并定期更新核心数据。",
        "3.协助项目组完成资料收集、会议记录、基础数据校验和可比公司估值分析。",
        "【任职要求】",
        "1.硕士优先，每周实习4天；",
        "2.有券商研究所实习经验者优先。",
        "3.有责任心，具备独立思考能力、较好的英文阅读能力和财务基础。",
        "【待遇·地点·投递】",
        "1.出差期间解决饮食住宿，能长期实习",
        "2.50元/天（仅线下，另有实习证明）",
        "工作地点：苏州",
        "每周四天，实习不少于三个月。",
        "邮件命名:姓名-学校-专业-实习时间",
    ]
    if address is None:
        address = f"邮箱:jobs{index:02}@fiction.local"
    if address:
        lines.append(address)
    return "\n".join(lines)


class Capture(unittest.TestCase):
    def setUp(self):
        self.guard = []
        for path in (
            "socket.getaddrinfo",
            "socket.socket",
            "sources.fetch",
            "sources.read_article",
            "post.compose",
            "desk.Desk.article_batch",
        ):
            target = patch(path, side_effect=AssertionError("禁止联网、发信或启动抓取"))
            self.guard.append(target.start())
            self.addCleanup(target.stop)
        for path in ("sources.now", "desk.now"):
            target = patch(path, return_value=NOW)
            target.start()
            self.addCleanup(target.stop)
        workspace = tempfile.TemporaryDirectory(prefix="wx-fake-")
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        shutil.copyfile(
            Path(__file__).with_name("sample.json"), self.root / "设置.json"
        )
        self.c = desk.config(self.root)
        self.c.update(
            {
                "姓名": "模拟申请者",
                "学校": "模拟高校",
                "电话": "000",
                "邮箱": "candidate@fiction.local",
                "接收通知": "",
                "自动投递": True,
                "允许自动投递域名": ["fiction.local"],
                "已确认收件地址": [MAIL],
                "独立群窗口": True,
                "独立群窗口名单": [GROUP],
                "来源": [],
                "群聊导出目录": "",
                "微信通知名单": [],
                "读取系统通知": False,
                "补充放行规则": [["群窗口", GROUP, "星湾证券", MAIL]],
                "到岗窗口": {
                    **studio_terms.preset("winter", 2027),
                    "version": "a" * 24,
                },
                "到岗": "一月中下旬",
            }
        )
        (self.root / "简历.pdf").write_bytes(b"%PDF-1.7\nSynthetic only\n%%EOF")
        (self.root / "设置.json").write_text(
            json.dumps(self.c, ensure_ascii=False), encoding="utf8"
        )
        self.d = desk.Desk(self.root)
        self.addCleanup(self.d.close)

    def tearDown(self):
        for mock in self.guard:
            mock.assert_not_called()

    def run_capture(self, body=TEXT, kind="group", name=GROUP, **kwargs):
        result = entries.ingest(
            self.d, self.c, kind=kind, name=name, body=body, **kwargs
        )
        self.assertEqual(set(result), KEYS)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertNotIn(PRIVATE, json.dumps(result))
        self.assertIs(type(result["partial"]), bool)
        self.assertTrue(all(type(uid) is int and uid > 0 for uid in result["ids"]))
        self.assertEqual(len(result["ids"]), len(set(result["ids"])))
        return result

    def article(self, body=ARTICLE, title=CAPTION, url=ONE, **kw):
        return self.run_capture(
            body,
            kind="account",
            name=ACCOUNT,
            method="reader",
            title=title,
            url=url,
            **kw,
        )

    def rows(self, sql):
        return [tuple(row) for row in self.d.q(sql)]

    def job(self, uid=1):
        return dict(self.d.q("select * from jobs where id=?", (uid,)).fetchone())

    def dump(self):
        return "\n".join(self.d.db.iterdump())

    def test_ocr_always_needs_review_even_for_trusted_profile(self):
        before = json.dumps(self.c, sort_keys=True)
        r = self.run_capture(observed="2026-12-25")
        self.assertEqual((r["added"], r["ids"], r["partial"]), (1, [1], False))
        row = self.job()
        self.assertEqual(
            (row["state"], row["addr"], row["manual"]), ("待勘误", MAIL, 0)
        )
        self.assertIn("微信截图", row["reason"])
        self.assertNotIn("route/", self.dump())
        self.assertEqual(letters.norm(TEXT), row["raw"])
        self.assertEqual("2026-12-25", studio_terms._message_day(row))
        self.assertEqual("2026-12-27", row["created"][:10])
        self.assertEqual(before, json.dumps(self.c, sort_keys=True))
        self.assertEqual(
            self.rows("select channel,name,kind,initial from job_sources"),
            [(*intake.group(GROUP)[:3], "待勘误")],
        )
        self.assertNotIn(GROUP, str(self.rows("select * from logs")))

    def test_reader_preserves_employer_conditions_and_flags_location(self):
        r = self.article(observed="2026-12-25T18:32:00+00:00")
        self.assertEqual((r["added"], r["links"], r["partial"]), (1, 0, False))
        row = self.job()
        self.assertIn("券商", row["role"])
        self.assertGreaterEqual(row["score"], 70)
        self.assertEqual(
            (row["src"], row["state"], row["addr"]),
            (ONE, "待勘误", "ipo@fiction.local"),
        )
        self.assertIn("工作地点", row["reason"])
        for needle in (
            CAPTION,
            "工作地点】苏州",
            "IPO和再融资",
            "硕士优先",
            "每周5天",
            "三个月以上",
            "尽早到岗",
            "邮件标题",
        ):
            self.assertIn(needle, row["raw"])
        self.assertEqual(
            studio_terms._published(row["raw"], row["created"]).isoformat(),
            "2026-12-26",
        )
        self.assertEqual(self.rows("select state from articles"), [("完成",)])
        self.assertEqual(
            self.rows("select name,kind from job_sources"), [(ACCOUNT, "公众号")]
        )
        self.assertEqual(entries.traces(self.d, 1)[0]["title"], CAPTION)

    def test_realistic_reader_without_url_and_split_lines(self):
        article = (
            ARTICLE.replace("】苏州", "】\n苏州")
            .replace("】深度", "】\n深度")
            .replace("】硕士", "】\n硕士")
        )
        r = self.article(
            CAPTION
            + "\n"
            + ACCOUNT
            + "\n2026年12月25日 12:34\n"
            + article
            + "\n阅读原文\n"
            + PRIVATE,
            url="",
        )
        self.assertEqual(r["added"], 1)
        row = self.job()
        self.assertEqual(row["raw"].count(CAPTION), 1)
        self.assertIn("工作地点】\n苏州", row["raw"])
        self.assertIn("IPO", row["raw"])
        self.assertIn(ACCOUNT, row["src"])
        self.assertIn(CAPTION, row["src"])
        self.assertNotIn(PRIVATE, self.dump())
        self.assertFalse(self.rows("select * from articles"))

    def test_assistant_today_filter_and_both_source_names(self):
        self.run_capture()
        self.article()
        snapshot = board.snapshot(self.d, self.c, NOW)
        summary = studio_wechat.summary(self.d, self.c, snapshot)
        self.assertEqual(set(summary["today"]), {1, 2})
        self.assertEqual(summary["articles"], 1)
        self.assertEqual(summary["pending"], 0)
        self.assertEqual(
            snapshot.channels[entries.origin("group", GROUP).channel].name, GROUP
        )
        self.assertEqual(
            snapshot.channels[entries.origin("account", ACCOUNT).channel].name, ACCOUNT
        )

    def test_multijob_single_group_scan_and_later_overlap(self):
        raw = (
            f"{GROUP} (288)\n虚拟用户 11:22\n@所有人 {TEXT}\n13:20\n虚拟用户：{SECOND}"
        )
        first = self.run_capture(raw)
        self.assertEqual((first["added"], first["ids"]), (2, [1, 2]))
        self.assertNotIn("虚拟用户", self.dump())
        self.assertEqual(
            self.rows("select addr from jobs order by id"),
            [(MAIL,), ("fund@fiction.local",)],
        )
        second = self.run_capture("\n".join(TEXT.splitlines()[-2:]) + "\n" + SECOND)
        self.assertEqual(
            (second["added"], second["duplicate"], second["ids"]), (0, 1, [2])
        )
        self.assertEqual(self.rows("select count(*) from jobs"), [(2,)])

    def test_repeat_entire_lines_and_paragraphs_keeps_fields_once(self):
        lines = TEXT.splitlines()
        overlap = lines[:3] + lines[1:3] + lines[3:] + lines[-1:]
        r = self.run_capture("\n".join(overlap))
        self.assertEqual((r["added"], r["partial"]), (1, False))
        self.assertEqual(self.job()["raw"], letters.norm(TEXT))
        for subsequent in (
            TEXT,
            TEXT.replace("行研", "行 研"),
            TEXT.replace("岗位职责", "工作内容"),
            TEXT + "\n" + TEXT,
        ):
            r = self.run_capture(subsequent)
            self.assertEqual((r["ids"], r["added"]), ([1], 0))
        self.assertEqual(len(entries.traces(self.d, 1)), 1)
        self.assertEqual(self.rows("select count(*) from jobs"), [(1,)])

    def test_later_complete_wechat_copy_supersedes_only_one_untouched_fragment(self):
        missing = TEXT.replace("财务数据并整理会议纪要。", "财务数据…")
        partial = self.run_capture(missing, single_bubble=True)
        self.assertEqual((partial["ids"], partial["partial"]), ([1], True))
        complete = self.run_capture(TEXT, name="模拟来源乙", single_bubble=True)
        self.assertEqual(
            (complete["ids"], complete["added"], complete["duplicate"]), ([2], 0, 1)
        )
        self.assertEqual(self.job(1)["state"], "重复")
        self.assertIn("原始片段", self.job(1)["reason"])
        self.assertEqual(self.job(1)["raw"], letters.norm(missing))
        self.assertEqual(self.job(2)["raw"], letters.norm(TEXT))
        self.assertEqual(self.job(2)["state"], "待勘误")
        self.assertEqual(
            {x["name"] for x in entries.traces(self.d, 2)}, {GROUP, "模拟来源乙"}
        )
        for raw in (missing, TEXT):
            self.assertEqual(self.run_capture(raw)["ids"], [2])
        self.assertEqual(self.rows("select count(*) from jobs"), [(2,)])

    def test_changed_city_or_format_retained_without_creating_another_sendable_job(
        self,
    ):
        first = TEXT.replace("岗位职责", "工作地点：上海\n岗位职责")
        self.run_capture(first)
        old = self.job()
        for n, changed in enumerate(
            (first.replace("上海", "深圳"), first.replace("姓名+学校", "学校+姓名")), 2
        ):
            result = self.run_capture(changed)
            self.assertEqual(
                (result["ids"], result["added"], result["duplicate"]), ([n], 0, 1)
            )
            self.assertEqual(self.job(n)["state"], "重复")
            self.assertIn("不同版本", self.job(n)["reason"])
            self.assertEqual(self.job(n)["raw"], letters.norm(changed))
            self.assertEqual(self.run_capture(changed)["ids"], [n])
            self.assertEqual(self.job(), old)
        self.assertEqual(
            self.rows("select count(*) from jobs where state='待勘误'"), [(1,)]
        )

    def test_late_format_enriches_untouched_copy_but_never_replaces_a_saved_edit(self):
        plain = TEXT.split("\n邮件标题")[0]
        self.run_capture(plain)
        self.assertEqual(self.run_capture(TEXT)["ids"], [2])
        self.assertEqual(self.job(2)["state"], "待勘误")
        self.assertIn("邮件标题", self.job(2)["raw"])
        self.d.q("insert into review_work values(2,'base','{}','before')")
        before = self.job(2)
        updated = TEXT.replace("岗位职责", "工作地点：上海\n岗位职责")
        self.assertEqual(self.run_capture(updated)["ids"], [3])
        self.assertEqual(self.job(2), before)
        self.assertEqual(self.job(3)["state"], "重复")
        self.assertEqual(
            self.rows("select updated from review_work where job_id=2"), [("before",)]
        )

    def test_older_channel_keeps_edited_and_sent_record(self):
        self.d.add(
            TEXT,
            "微信独立窗口 · " + GROUP,
            "仅获取可见消息，请核对岗位、日期和邮箱",
            self.c,
        )
        self.d.q(
            "update jobs set state='已投',manual=1,body='保留手改内容',sent='2026-12-25'"
        )
        before = self.job()
        source = self.rows("select * from job_sources")
        r = self.run_capture(TEXT.replace("数据", "数据及资料"), name="模拟转发群")
        self.assertEqual((r["added"], r["duplicate"], r["ids"]), (0, 1, [1]))
        self.assertEqual(self.job(), before)
        self.assertEqual(source, self.rows("select * from job_sources"))
        self.assertEqual(entries.traces(self.d, 1)[0]["name"], "模拟转发群")
        self.assertEqual(self.rows("select count(*) from jobs"), [(1,)])

    def test_previously_queued_job_never_changed_by_ocr(self):
        self.d.add(TEXT, "微信粘贴", "待手工核对", self.c)
        self.d.q("update jobs set state='待发',manual=1,subject='保留'")
        before = self.job()
        r = self.run_capture(TEXT.replace("岗位职责", "岗位内容"))
        self.assertEqual((r["added"], r["duplicate"]), (0, 1))
        self.assertEqual(before, self.job())

    def test_same_title_and_mail_separate_winter_and_summer_intakes(self):
        winter = TEXT.replace("2027年1月20日", "2027年寒假")
        summer = TEXT.replace("2027年1月20日", "2027年暑期")
        self.assertEqual(self.run_capture(winter)["added"], 1)
        self.assertEqual(self.run_capture(summer)["added"], 1)
        self.assertEqual(self.run_capture(summer.replace("五天", "四天"))["ids"], [2])
        self.assertEqual(
            self.rows("select state from jobs"), [("待勘误",), ("待勘误",)]
        )
        self.assertEqual(self.job(1)["role"], self.job(2)["role"])

    def test_reader_multiple_jobs_share_one_public_article_without_cross_assignment(
        self,
    ):
        r = self.article(
            TEXT + "\n" + SECOND, title="本周实习岗位汇总", observed="2026-12-24"
        )
        self.assertEqual((r["added"], r["ids"], r["partial"]), (2, [1, 2], False))
        self.assertNotIn("海原基金", self.job(1)["raw"])
        self.assertNotIn("星湾证券", self.job(2)["raw"])
        self.assertEqual(
            self.rows("select job_id from article_jobs order by job_id"), [(1,), (2,)]
        )
        self.assertEqual(
            self.rows("select name from job_sources"), [(ACCOUNT,), (ACCOUNT,)]
        )

    def test_explicit_common_delivery_keeps_the_issuer_for_each_role(self):
        r = self.article(
            "星湾证券\n【半导体行研实习生】\n工作内容：跟踪行业数据。\n"
            "【转债投研实习生】\n工作内容：协助调研。\n统一投递邮箱：" + MAIL,
            title="本周招聘汇总",
        )
        self.assertEqual(r["added"], 2)
        for uid in (1, 2):
            self.assertEqual(self.job(uid)["addr"], MAIL)
            self.assertIn("星湾证券", self.job(uid)["raw"])

    def test_incomplete_job_does_not_borrow_next_post_email(self):
        r = self.article(FIRST + "\n工作内容：更新数据。\n" + SECOND, title="实习精选")
        self.assertTrue(r["partial"])
        self.assertEqual(r["added"], 1)
        self.assertNotIn(FIRST, self.job()["raw"])
        self.assertEqual(self.job()["addr"], "fund@fiction.local")
        self.assertEqual(self.rows("select state from articles"), [("待补录",)])

    def test_one_line_ocr_and_split_heading_keep_name_clean(self):
        self.assertEqual(
            self.run_capture(FIRST + " 每周三天 投递邮箱：" + MAIL)["added"], 1
        )
        self.assertEqual(self.job()["role"], FIRST)
        self.assertEqual(
            self.run_capture(
                "海原基金\n暑期投研实习生\n岗位职责：债券研究\n简历投递：\nfund@fiction.local"
            )["added"],
            1,
        )
        self.assertIn("海原基金", self.job(2)["role"])

    def test_location_at_sign_is_not_an_email_and_does_not_change_issuer(self):
        title = "ClCC【3C研究部】实习生@北上深"
        body = (
            title + "\n岗位职责：协助完成个股覆盖、模型搭建、行业报告撰写\n"
            "岗位要求：硕士优先，实习期 6 个月以上\n邮件名称命名：姓名-本科学校-硕士学校-毕业时间-可实习时长\n"
            + MAIL
        )
        first = self.run_capture(body)
        self.assertEqual((first["added"], first["partial"]), (1, False))
        row = self.job()
        self.assertEqual((row["addr"], row["state"]), (MAIL, "待勘误"))
        for key in (title, "个股覆盖", "硕士优先", "实习期 6 个月以上", "可实习时长"):
            self.assertIn(key, row["raw"])
        self.assertNotIn("CICC", row["raw"])
        again = self.run_capture(body.replace("ClCC", "CICC"))
        self.assertEqual((again["duplicate"], again["ids"]), (1, [1]))
        self.assertEqual(self.job(), row)
        different = self.run_capture(
            body.replace("ClCC", "CICC").replace("test.jobs", "test2.jobs")
        )
        self.assertEqual(different["added"], 1)
        self.assertEqual(self.job(2)["addr"], "test2.jobs@fiction.local")

    def test_title_city_in_reader_can_be_preserved_without_a_company(self):
        body = (
            "岗位职责：协助完成个股覆盖、模型搭建、行业报告撰写\n"
            "应聘要求：硕士学校在读\n邮件名称命名：姓名-本科学校-硕士学校-毕业时间-可实习时长\n"
            + MAIL
        )
        for location in ("北上深", "北京", "上海/深圳", "远程"):
            result = self.article(body, title="【3C研究部】实习生@" + location, url="")
            self.assertEqual((result["added"], result["partial"]), (1, False))
            row = self.job(result["ids"][0])
            self.assertEqual((row["addr"], row["state"]), (MAIL, "待勘误"))
            self.assertIn("@" + location, row["raw"])

    def test_message_queues_only_clean_public_mp_articles(self):
        body = (
            "金融实习内推 "
            + ONE
            + "?scene=1&pass_ticket="
            + PRIVATE
            + "\n"
            + quote(TWO + "?token=" + PRIVATE, safe="")
            + "\n"
            + LONG.replace("&", "&amp;")
            + "&amp;session="
            + PRIVATE
            + "\n"
            + ONE
            + "?scene=2\n"
            + "https://not-a-source.invalid/item?secret="
            + PRIVATE
        )
        result = self.run_capture(body)
        self.assertEqual(
            (result["added"], result["links"], result["ids"], result["partial"]),
            (0, 3, [], False),
        )
        self.assertEqual(
            self.rows("select url from articles order by rowid"),
            [(ONE,), (TWO,), (LONG,)],
        )
        self.assertEqual(
            self.rows("select distinct state,source from articles"),
            [("待采集", "微信主窗口 · " + GROUP)],
        )
        self.assertFalse(self.rows("select id from jobs"))
        self.assertNotIn(PRIVATE, self.dump())
        again = self.run_capture(body)
        self.assertEqual((again["links"], again["duplicate"]), (0, 3))

    def test_group_share_then_reader_then_second_group_share(self):
        self.run_capture(ONE + "?session=" + PRIVATE)
        r = self.article(url=ONE + "?pass_ticket=" + PRIVATE)
        self.assertEqual((r["added"], r["links"], r["ids"]), (1, 0, [1]))
        self.assertEqual(
            self.rows("select source,state from articles"),
            [("微信主窗口 · " + GROUP, "完成")],
        )
        self.assertEqual(self.run_capture(ONE, name="模拟第二群")["ids"], [1])
        self.assertEqual(self.run_capture(ONE, name="模拟第二群")["duplicate"], 1)
        provenance = entries.traces(self.d, 1)
        self.assertEqual(len(provenance), 3)
        self.assertEqual(
            {item["name"] for item in provenance}, {GROUP, "模拟第二群", ACCOUNT}
        )
        self.assertTrue(all(item["url"] == ONE for item in provenance))
        self.assertNotIn(PRIVATE, self.dump())
        self.assertEqual(
            article_flow.entries(self.d, self.c, wechat_only=True)[0]["ids"], [1]
        )

    def test_existing_job_can_be_tied_to_article_with_no_duplicate(self):
        self.d.add(TEXT, "微信粘贴", "原始记录", self.c)
        old = self.job()
        r = self.article(TEXT.replace("五天", "四天"), title=FIRST)
        self.assertEqual((r["added"], r["ids"], r["duplicate"]), (0, [1], 1))
        self.assertEqual(self.job(), old)
        self.assertEqual(article_flow.related(self.d, self.c, old)[0]["id"], 1)
        self.assertEqual(entries.traces(self.d, 1)[0]["url"], ONE)

    def test_group_link_can_be_finished_later_by_ordinary_public_reader(self):
        self.run_capture(ONE)
        row = self.d.q("select * from articles").fetchone()
        self.assertTrue(article_flow.store(self.d, self.c, row, TEXT))
        self.assertEqual(entries.traces(self.d, 1)[0]["name"], GROUP)
        self.assertEqual(self.run_capture(ONE)["ids"], [1])
        self.assertEqual(self.run_capture(TEXT)["ids"], [1])
        self.assertEqual(self.rows("select count(*) from jobs"), [(1,)])

    def test_manually_completed_article_not_downgraded_by_partial_rescan(self):
        self.run_capture(ONE)
        self.d.add(TEXT, ONE, "手工补录", self.c)
        article_flow.finish(self.d, ONE, [1], "补录")
        self.article("岗位职责：分析行业数据。\n点击展开全文", title=FIRST)
        self.article(TEXT, title=FIRST)
        self.assertEqual(self.rows("select state from articles"), [("完成",)])
        self.assertEqual(self.rows("select origin from article_jobs"), [("补录",)])
        self.assertFalse(self.rows("select target from issues"))

    def test_filter_private_subscriptions_invalid_hosts_and_unsupported_protocols(self):
        self.c["来源"] = [{"mode": "订阅", "url": ONE}]
        for url in (
            ONE,
            "https://mp.weixin.qq.com.evil.test/s/ValidExample",
            "https://evil.invalid/?jump=" + TWO,
            "https://user@mp.weixin.qq.com/s/ExampleDemo",
            "file:/C:/" + PRIVATE,
            "http://127.0.0.1:1001/private",
            "https://mp.weixin.qq.com/s?__biz=abc&mid=123&idx=2&session=" + PRIVATE,
        ):
            with self.subTest(url=url[:20]):
                self.assertEqual(self.run_capture(url)["links"], 0)
                self.assertEqual(self.article(url=url)["links"], 0)
        self.assertFalse(self.rows("select * from articles"))
        self.assertNotIn(PRIVATE, self.dump())
        self.assertNotIn("evil", self.dump())
        self.assertTrue(all(not r["url"] for r in entries.traces(self.d, 1)))
        self.assertEqual(len(self.rows("select id from jobs")), 1)

    def test_title_only_or_malformed_recruitment_prompts_supplement(self):
        for text in (
            FIRST,
            "【岗位职责】协助分析财报\n投递邮箱：" + MAIL,
            FIRST + "\n岗位职责：整理数据\n展开全文",
            FIRST + "\n应聘要求：实习六个月以上\n简历投递：联系…",
        ):
            r = self.run_capture(text)
            self.assertTrue(r["partial"])
            self.assertEqual(r["added"], 0)
            self.assertIn("补充", r["reason"])
        self.assertFalse(self.rows("select id from jobs"))
        failed = self.article("工作地点：苏州\n【图片】\n点击展开全文")
        self.assertTrue(failed["partial"])
        self.assertEqual(self.rows("select state from articles"), [("待补录",)])
        self.assertIn("补充", self.rows("select detail from issues")[0][0])
        self.article()
        self.assertEqual(self.rows("select state from articles"), [("完成",)])
        self.assertFalse(self.rows("select * from issues"))

    def test_unreadable_email_never_produces_a_partial_recipient(self):
        wrong = (
            "test.jobs @ fiction.local",
            "test.jobs@fiction .local",
            "test.jobs@fiction.lo cal",
            "test.jobs@fiction.loca\nl",
            "test.\njobs@fiction.local",
            "test.jobs＠fiction.local",
            "test.jobs@fiction．local",
            "test.jobs@fiction.l0cal",
            "test.jobs@fiction.local .cn",
            "test.jobs@fiction.local.cn…",
            "test.jobs@-fiction.local",
            "test..jobs@fiction.local",
            "test.jobs@fiction",
            "test.jobs@fiction.loca\u200bl",
            "test.jobs@fiction.lo\n.cal",
            "test.jobs[at]fiction.local",
            "test.jobs@@fiction.local",
        )
        for addr in wrong:
            with self.subTest(addr=addr):
                result = self.run_capture(TEXT.replace(MAIL, addr))
                self.assertTrue(result["partial"])
                self.assertIn("邮箱", result["reason"])
                self.assertEqual(result["ids"], [1])
        row = self.job()
        self.assertEqual((row["state"], row["addr"]), ("待勘误", ""))
        self.assertNotRegex(row["raw"], letters.MAIL)
        self.assertIn("补录", row["reason"])
        self.assertEqual(self.rows("select count(*) from jobs"), [(1,)])

    def test_no_mail_reader_preserves_substantive_fields_for_manual_repair(self):
        body = (
            ARTICLE.split("【简历投递】")[0]
            + "【简历投递】邮件及简历命名要求：岗位-学校-年级-实习时长。"
        )
        result = self.article(body)
        self.assertEqual((result["partial"], result["added"]), (True, 1))
        self.assertEqual(self.job()["addr"], "")
        self.assertEqual(self.job()["state"], "待勘误")
        self.assertIn("简历命名", self.job()["raw"])
        self.assertEqual(self.rows("select state from articles"), [("待补录",)])

    def test_private_conversation_never_enters_storage_or_log(self):
        gate = self.dump()
        for text in (
            "你好，帮我把这个实习简历转发一下，私人邮箱是 "
            + PRIVATE
            + "@fiction.local",
            FIRST + " 这个岗位是你投递的吗？我的邮箱：" + PRIVATE + "@fiction.local",
            "晚安\n今天的实习工作结束了\n明天午饭时间见\n" + PRIVATE,
            "王同学：我想投金融实习岗位，能帮我看看简历吗\n邮箱："
            + PRIVATE
            + "@fiction.local",
            "文件传输助手\n聊天记录\n聚餐通知\n" + PRIVATE,
            "群公告\n每周招聘信息请发到群管理邮箱：" + PRIVATE + "@fiction.local",
            "我的私聊：" + ONE + "\n口令：" + PRIVATE,
            "账户验证码 " + PRIVATE + "，千万不要转发给其他人",
            "今天下午有时间吗？\n我的工作邮箱：" + PRIVATE + "@fiction.local",
            "金融实习生交流群 (342)\n昨天 19:10\n我的邮箱："
            + PRIVATE
            + "@fiction.local",
            "收到\n群成员\n转账\n" + "我明天会去 " + PRIVATE,
        ):
            with self.subTest(text=text[:8]):
                r = self.run_capture(text)
                self.assertEqual((r["added"], r["ids"], r["links"]), (0, [], 0))
                self.assertGreater(r["ignored"], 0)
                self.assertEqual(self.dump(), gate)
        self.assertEqual(entries.traces(self.d, 1), [])

    def test_message_gaps_never_merge_recruitment_fragment_into_personal_address(self):
        for middle in (
            PRIVATE,
            "某同学 11:48",
            "新消息",
            "账号密码：" + PRIVATE,
            "[图片]",
            "收到谢谢",
            "---",
        ):
            text = (
                FIRST
                + "\n工作内容：研究行业数据。\n"
                + middle
                + "\n邮箱："
                + PRIVATE
                + "@fiction.local"
            )
            self.assertEqual(self.run_capture(text)["added"], 0)
        self.assertNotIn(PRIVATE, self.dump())
        self.assertFalse(self.rows("select * from jobs"))

    def test_ambient_chat_and_credentials_are_removed_before_writing(self):
        for segment in (
            "密码：" + PRIVATE,
            "授权码：" + PRIVATE,
            "API_KEY=" + PRIVATE,
            "Bearer " + PRIVATE,
            "工作地点：上海，身份证号：" + PRIVATE,
            "手机：13800000000 " + PRIVATE,
            "我的邮箱：" + PRIVATE + "@fiction.local",
            "我来转发下 " + PRIVATE,
            "公司发我的密码：" + PRIVATE,
            "工作内容：整理密码 " + PRIVATE,
            "Cookie: " + PRIVATE,
            "投递入口：https://unrelated.invalid/post?password=" + PRIVATE,
        ):
            with self.subTest(segment=segment[:9]):
                r = self.run_capture(segment + "\n" + TEXT + "\n" + segment)
                self.assertEqual(r["ids"], [1])
                self.assertNotIn(PRIVATE, self.dump())
                self.assertNotIn("unrelated.invalid", self.dump())
                self.assertNotIn("13800000000", self.dump())
        self.assertEqual(self.rows("select count(*) from jobs"), [(1,)])
        self.assertFalse(self.rows("select * from articles"))

    def test_ignore_non_financial_roles_and_rejected_employers(self):
        for text in (
            "模拟咖啡馆店员实习生\n投递邮箱：" + MAIL,
            "美团产品实习生\n工作内容：研究上市公司\n投递邮箱：" + MAIL,
            "某网络公司运营实习生\n投递邮箱：" + MAIL,
        ):
            self.assertEqual(self.run_capture(text)["added"], 0)
        self.assertFalse(self.rows("select id from jobs"))

    def test_invalid_input_boundary_rejects_full_screen_and_unknown_kinds(self):
        for kwargs in (
            {"kind": "private"},
            {"kind": "contact"},
            {"kind": "chat"},
            {"method": "guess"},
            {"name": "文件传输助手"},
            {"name": "群\n" + PRIVATE},
            {"body": None},
            {"body": b"private"},
            {"body": TEXT + "\n" + ("x" * 150000)},
            {"name": "密码=" + PRIVATE},
            {"observed": "2026-13-14"},
            {"title": "a" * 800},
            {"observed": None},
            {"name": None},
            {"url": {}},
        ):
            with self.subTest(fields=set(kwargs)):
                r = self.run_capture(**kwargs)
                self.assertEqual((r["added"], r["ids"], r["links"]), (0, [], 0))
                self.assertTrue(r["partial"])
        self.assertFalse(self.rows("select id from jobs"))
        self.assertNotIn(PRIVATE, self.dump())

    def test_sql_fault_rolls_back_jobs_links_logs_and_redacts_errors(self):
        self.d.q(
            "create trigger fail_attach before insert on article_jobs begin select raise(abort,'"
            + PRIVATE
            + "'); end"
        )
        r = self.article(TEXT + "\n" + SECOND, title="实习合集")
        self.assertTrue(r["partial"])
        self.assertIn("未写入", r["reason"])
        self.assertEqual((r["added"], r["ids"]), (0, []))
        for table in (
            "logs",
            "issues",
            "job_sources",
            "articles",
            "article_jobs",
            "jobs",
        ):
            self.assertEqual(self.rows("select count(*) from " + table), [(0,)])
        self.assertFalse(self.d.db.in_transaction)
        self.d.q("drop trigger fail_attach")
        self.assertEqual(self.article()["added"], 1)

    def test_outer_transaction_can_rollback_intake(self):
        self.d.q("begin immediate")
        self.assertEqual(self.run_capture()["added"], 1)
        self.assertTrue(self.d.db.in_transaction)
        self.d.q("rollback")
        self.assertFalse(self.rows("select id from jobs"))
        self.assertEqual(entries.traces(self.d, 1), [])

    def test_missing_pdf_returns_a_fixed_recoverable_error(self):
        (self.root / "简历.pdf").unlink()
        r = self.run_capture(TEXT + "\n" + ONE)
        self.assertTrue(r["partial"])
        self.assertIn("简历", r["reason"])
        self.assertNotIn(str(self.root), r["reason"])
        self.assertFalse(self.rows("select id from jobs"))
        self.assertFalse(self.rows("select url from articles"))

    def test_unexpected_queue_transition_is_rolled_back(self):
        add = self.d._add

        def accidental_queue(*args, **kwargs):
            n = add(*args, **kwargs)
            self.d.q("update jobs set state='待发'")
            return n

        with patch.object(self.d, "_add", side_effect=accidental_queue):
            r = self.run_capture()
        self.assertTrue(r["partial"])
        self.assertFalse(self.rows("select state from jobs"))

    def test_sales_placement_numbered_rules_remain_intact_for_review(self):
        body = (
            "【星湾证券】机构销售实习生\n【工作地点】上海\n【工作内容】\n"
            "1、协助机构销售整理内外部的研究资料，支持日常的研究服务；\n"
            "2、学习最新行业信息，了解研究所工作环境；\n【任职要求】\n"
            "1、国内外重点高校大三及以上在校生【不符合条件请勿投递】，金融经管专业及有相关实习经验者优先；\n"
            "2、具备良好的沟通协调能力，执行力，责任心强；\n"
            "3、每周实习至少4天，保证3个月以上实习可开具实习证明；\n"
            "【简历投递】简历及邮件标题命名：姓名-毕业时间-机构销售实习，发送至test@example.com"
        )
        first = self.run_capture(body)
        self.assertEqual((first["added"], first["partial"]), (1, False))
        row = self.job()
        self.assertEqual((row["state"], row["addr"]), ("待勘误", ""))
        self.assertIn("机构销售", row["role"])
        self.assertEqual(row["raw"], letters.norm(body))
        self.assertIn("不符合条件", row["reason"])
        # 改变气泡宽度，保证短尾行完整、同一岗位只入账一次。地址保持独立一行。
        before, addr = body.rsplit("test@example.com", 1)
        for width in range(12, 38):
            with self.subTest(width=width):
                wrapped = (
                    "\n".join(
                        textwrap.fill(line, width=width) for line in before.splitlines()
                    )
                    + "\ntest@example.com"
                    + addr
                )
                repeat = self.run_capture(wrapped)
                self.assertEqual(
                    (repeat["ids"], repeat["added"], repeat["partial"]), ([1], 0, False)
                )
        self.assertEqual(
            self.article(body, title="星湾证券机构销售实习生", observed="2026-12-26")[
                "ids"
            ],
            [1],
        )
        self.assertEqual(self.job(), row)

    def assert_bubble(self, body, addr, *, raw=None):
        result = self.run_capture(body, single_bubble=True)
        self.assertEqual(
            (result["added"], result["ignored"], result["partial"]), (1, 0, False)
        )
        self.assertEqual(len(result["ids"]), 1)
        row = self.job(result["ids"][0])
        self.assertEqual((row["addr"], row["state"]), (addr, "待勘误"))
        self.assertEqual(row["raw"], letters.norm(body if raw is None else raw))
        self.assertTrue(row["role"].strip())
        return row

    def test_duties_and_benefits_tails_are_not_a_position(self):
        for body in [
            "2.在研究员的指导下，撰写行业及公司研究报告。\n【任职要求】\n1.2028年毕业。\n2.熟练使用Excel和PPT，有行研实习经验者优先；\n3.实习期3个月。\n简历投递邮箱：tail@example.invalid",
            "依托大型资管机构，提供系统的实习带教管理与培训体系；\n2、日常补贴福利：提供实习补贴。\n【简历投递】\n请将简历投递至：grades@example.invalid",
        ]:
            result = self.run_capture(body, single_bubble=True)
            self.assertEqual(
                (result["added"], result["ids"], result["partial"]), (0, [], True)
            )
            self.assertNotIn("@", result["reason"])

    def test_same_detail_below_a_real_heading_stays_on_that_job(self):
        body = (
            "青谷证券研究所医药行研实习生\n工作职责：\n2.在研究员的指导下，撰写行业研究报告。\n"
            "任职要求：熟练使用Excel。\n岗位福利：提供完整实习带教培训体系。\n简历投递邮箱：jobs@example.invalid"
        )
        result = self.run_capture(body, single_bubble=True)
        self.assertEqual(result["added"], 1)
        row = self.job(result["ids"][0])
        self.assertIn("医药", row["role"])
        self.assertIn("研究员的指导下", row["raw"])
        self.assertEqual(row["addr"], "jobs@example.invalid")

    def test_bubble_keeps_named_team_immediately_after_standalone_label(self):
        team = "云溪证券研究所-新兴产业方向（AI商业航天锂等）"
        body = (
            f"【上海】【行研日常实习招聘】\n岗位:\n{team}\n工作地点：\n上海\n"
            "【工作内容】\n1、协助完成信息数据整理。\n2、协助撰写行业及公司报告。\n"
            "3、其他临时交办的工作任务。\n【岗位要求】\n1、国内外重点院校在读硕士。\n"
            "2、实习时间6个月及以上可长期实习。\n3、熟练使用EXCEL。\n4、较强的逻辑。\n"
            "5、勤奋好学。\n简历投递：\n请将个人简历发送至jobs@example.invalid\n"
            "邮件标题为“学校-专业-毕业年份-姓名”"
        )
        row = self.assert_bubble(body, "jobs@example.invalid")
        self.assertIn("云溪证券研究所", row["role"])
        self.assertIn("新兴产业方向", row["role"])
        self.assertTrue(row["raw"].endswith("邮件标题为“学校-专业-毕业年份-姓名”"))
        self.assertFalse(entries._scan("group", GROUP, body, "", None, self.c).parts)

    def test_bubble_mentor_perks_and_experience_do_not_become_new_headings(self):
        body = (
            "【头部券商研究所可远程实习生招聘】\n工作职责：\n1.协助分析师完成报告。\n"
            "2.行业数据库维护\n3.支持分析师的工作。\n【福利项】\n"
            "1.一个分析师对应一名实习生。\n2.公司工作氛围好。\n3.走正式HR流程。\n"
            "要求:\n1.一定要有责任心。\n2.有一定财务、金融基础。\n3.口语和写作能力强。\n"
            "4.有行研实习背景。\n地点:\n上海\n请将简历发送至 research@example.invalid\n"
            "邮件主题及简历均命名为姓名-学校-专业"
        )
        row = self.assert_bubble(body, "research@example.invalid")
        self.assertIn("头部券商研究所", row["role"])
        self.assertNotIn("实习背景", row["role"])
        self.assertIn("一个分析师对应一名实习生", row["raw"])
        self.assertIn("4.有行研实习背景", row["raw"])

    def test_bubble_continuations_require_a_matching_section_and_no_private_text(self):
        cases = (
            ("岗位:", "云溪证券研究所-新兴产业方向（口令：" + PRIVATE + "）"),
            ("岗位:", "某同学：私聊我" + PRIVATE),
            ("工作职责：", "1.一个分析师对应一名实习生。"),
            ("岗位:", "1.有行研实习背景。"),
            ("要求:", "1.走正式HR流程。"),
            ("【福利项】", "2.海原证券投行实习生"),
            ("【福利项】", "1.一个分析师对应一名实习生，私聊" + PRIVATE),
            ("工作地点:", "云溪证券研究所-新兴产业方向"),
        )
        for label, line in cases:
            with self.subTest(label=label):
                self.assertFalse(entries._within_bubble_section([FIRST, label], line))
        raw = (
            FIRST
            + "\n岗位:\n我的邮箱："
            + PRIVATE
            + "@fiction.local\n投递邮箱："
            + MAIL
        )
        self.assertEqual(self.run_capture(raw, single_bubble=True)["ids"], [])
        self.assertNotIn(PRIVATE, self.dump())

    def test_bubble_new_numbered_post_after_perks_stays_separate(self):
        later = "2、" + SECOND
        raw = (
            FIRST
            + "\n工作职责：协助调研\n【福利项】\n1.一个分析师对应一名实习生。\n"
            + later
        )
        result = self.run_capture(raw, single_bubble=True)
        self.assertEqual((result["added"], result["partial"]), (1, True))
        self.assertEqual(self.job()["raw"], letters.norm(later))
        self.assertNotIn(FIRST, self.job()["raw"])

    def test_issuer_address_and_reits_role_with_two_recipients(self):
        for i, separator in enumerate(("，", "；", " ", "\n", "、", "和", "及")):
            with self.subTest(separator=separator):
                first = f"reits{i}@fiction.local"
                second = f"reits{i}.copy@fiction.local"
                body = (
                    "【招继任】云溪基金管理有限公司\n实习地点：北京建国门\n"
                    "招聘岗位：公募REITs部门实习生\n招聘人数：1人\n岗位职责：\n"
                    "1、整理上市公司财报。\n2、协助行业数据整理和项目分析。\n"
                    "岗位要求：\n1、硕士研究生优先。\n2、实习3个月以上。\n"
                    f"简历投递：\n{first}{separator}{second}\n"
                    "邮件请备注：姓名-学校-毕业年级-实习起止时间"
                )
                row = self.assert_bubble(body, "")
                self.assertIn("REITs", row["role"])
                self.assertIn("多个邮箱", row["reason"])
                self.assertIn("北京建国门", row["raw"])
                self.assertIn(first, row["raw"])
                self.assertIn(second, row["raw"])

    def test_inline_primary_with_another_complete_recipient_on_next_line(self):
        body = TEXT.replace(MAIL, MAIL + "\nsecond@fiction.local")
        row = self.assert_bubble(body, "")
        self.assertIn("多个邮箱", row["reason"])

    def test_repeat_title_and_organization_sections_in_bank_duties(self):
        body = (
            "【上海市区】头部券商华中投行项目实习生\n【岗位职责】\n"
            "1、上海市区投行项目实习生\n2、工作内容：财务尽调\n3、其它工作：行业专题\n"
            "【任职要求】\n1、我们需要：有投行经历\n2、精益求精，财务基础良好\n"
            "3、我们提供：系统培训\n4、如有学校考试可以请假\n【联系方式】\n"
            f"简历投递到 {MAIL}\n投递截止时间2027年1月2日\n"
            "简历及邮件主题、名称如下\n“姓名+本科学校+专业”"
        )
        self.assertIn("头部券商", self.assert_bubble(body, MAIL)["role"])

    def test_analyst_responsibilities_preserve_mechanical_research_header(self):
        body = (
            "【云原机械】诚邀实习生\n（上海线下或远程，具体时间可商量）\n"
            "【工作职责】\n1、协助分析师完成材料撰写；\n2、行业数据收集、清洗及整合；\n"
            "3、会议纪要、数据统计；\n4、优秀的实习生可独立负责报告撰写。\n"
            "【招聘要求】\n1.2027年以后毕业优先，有相关经历者优先；\n"
            "2.实习期至少3个月；\n3.工作踏实认真，重点是要靠谱，注重细节。\n"
            f"【投递方式】\n请投递简历至 {MAIL}，格式为姓名-院校-毕业时间。"
        )
        row = self.assert_bubble(body, MAIL)
        self.assertIn("云原机械", row["role"])
        self.assertNotIn("优秀", row["role"])
        # 原有多行截图入口也不能把“优秀的实习生”截成新的招聘标题。
        self.assertEqual(self.run_capture(body)["ids"], [row["id"]])

    def test_urgent_tag_before_investment_role(self):
        body = (
            "【急招，需近期立即到岗】云溪股权基金投资实习生\n任职资格：\n"
            "1、在校研究生优先\n2、具有较强的独立思考能力\n工作职责：\n"
            "1、财报整理\n2、协助市场分析\n面试地点：腾讯会议\n"
            f"投递邮箱：{MAIL}\n【格式】岗位-姓名-学校"
        )
        self.assertIn("股权基金", self.assert_bubble(body, MAIL)["role"])

    def test_bond_research_group_and_nonstandard_requirements_headings(self):
        body = (
            "【云溪固收|急招】研究实习生\n研究方向：资产配置\n工作内容：辅助研究\n"
            "需要你是：\n1.硕士或博士在读\n2.对债券市场有热情\n3.实习期3个月以上\n"
            "4.靠谱、细致、能吃苦\n你将获得：\n1.实习津贴与实习证明\n"
            "2.专项培训和学习\n3.表现优秀者，校招优先推荐\n工作地点：上海线下\n"
            f"投递邮箱：{MAIL}\n邮件和文件均命名为学校-姓名-专业-实习时间"
        )
        self.assertIn("固收", self.assert_bubble(body, MAIL)["role"])

    def test_continuous_association_announcement_keeps_all_characters(self):
        lead = "云溪期货业协会现面向全国高校在读学生公开招聘实习生若干名，"
        tail = (
            "工作地点在北京。工作职责包括协助行业市场分析、交易资料汇总及记录、"
            "协助策划市场培训活动、完成部门交办的其他工作。任职要求为硕士以上在校生，"
            "金融、统计、应用数学等专业优先，有财务和市场研究经验优先，每周保证四天出勤，"
            "实习时间六个月以上。应聘者应能认真履行岗位职责，遵守单位工作制度。"
            "本次招聘以材料审核和面试相结合的方式选拔，具体安排将另行通知。"
            f"\n简历投递至 {MAIL}，邮件标题为姓名+学校+年级。"
        )
        row = self.assert_bubble(lead + tail, MAIL, raw=lead + "\n" + tail)
        self.assertIn("期货业协会", row["role"])

    def test_one_confirmed_bubble_still_separates_actual_postings(self):
        first = FIRST + "\n【岗位职责】\n1、负责市场分析。\n"
        result = self.run_capture(first + SECOND, single_bubble=True)
        self.assertEqual(result["added"], 1)
        self.assertTrue(result["partial"])
        self.assertEqual(self.job()["raw"], letters.norm(SECOND))

    def test_numbered_position_can_start_a_different_firm(self):
        first = "星湾证券投行项目实习生\n【岗位职责】\n"
        later = f"1、云溪证券投行项目实习生\n工作要求：每周到岗三天。\n投递邮箱：{MAIL}"
        result = self.run_capture(first + later, single_bubble=True)
        self.assertEqual(result["added"], 1)
        self.assertTrue(result["partial"])
        self.assertEqual(self.job()["raw"], letters.norm(later))
        self.assertNotIn("星湾证券", self.job()["role"])

    def test_single_bubble_flag_cannot_open_other_inputs(self):
        for args in (
            {"single_bubble": "true"},
            {"single_bubble": 1},
            {"single_bubble": True, "kind": "account", "name": ACCOUNT},
        ):
            result = self.run_capture(**args)
            self.assertEqual((result["added"], result["partial"]), (0, True))
        self.assertFalse(self.rows("select * from jobs"))

    def test_single_bubble_does_not_bridge_non_job_content(self):
        gate = self.dump()
        for middle in (
            PRIVATE,
            "新消息",
            "某同学 11:48",
            "收到谢谢",
            "收到，挺靠谱",
            "[图片]",
            "我们提供：账号密码 " + PRIVATE,
            "3、我们需要：我的邮箱 " + PRIVATE,
            "我们希望：今天一起吃饭",
            "【格式】口令 " + PRIVATE,
            "token: " + PRIVATE,
            "联系人：" + PRIVATE,
            "---",
        ):
            with self.subTest(middle=middle):
                text = (
                    FIRST
                    + "\n工作内容：研究行业数据。\n"
                    + middle
                    + "\n邮箱："
                    + PRIVATE
                    + "@fiction.local"
                )
                self.assertEqual(self.run_capture(text, single_bubble=True)["ids"], [])
                self.assertEqual(self.dump(), gate)

    def test_single_bubble_does_not_repair_broken_addresses(self):
        for broken in (
            "first@fiction.local second@fiction",
            "first@fiction.local，seco nd@fiction.local",
            "first@fiction.local，second@fiction.lo cal",
            "first@fiction.local，second＠fiction.local",
            "first@fiction.local\nsecond@fiction.lo\n.cal",
            "first@fiction.local second@fiction.lo…",
            "first.\nother@fiction.local",
            "first@fiction.loca\nl",
        ):
            with self.subTest(broken=broken):
                r = self.run_capture(TEXT.replace(MAIL, broken), single_bubble=True)
                self.assertTrue(r["partial"])
                self.assertIn("邮箱", r["reason"])
                for uid in r["ids"]:
                    row = self.job(uid)
                    self.assertEqual((row["addr"], row["state"]), ("", "待勘误"))
                    self.assertNotIn("second@", row["raw"])

    def test_reader_benefits_and_numbered_tasks_are_not_new_jobs(self):
        body = (
            "【工作内容】\n1、收集行业价格数据。\n2、归档公开材料并制作附表。\n"
            "3、完成项目组交办的其他工作。\n【实习收获】\n1、系统了解行业研究工作。\n"
            "2、实习表现优秀者可获得导师推荐。\n【实习待遇】按出勤天数结算。\n投递邮箱："
            + MAIL
        )
        for index, prefix in enumerate(
            (FIRST + "\n", FIRST + "\n" + FIRST + "\n", "【" + FIRST + "】\n")
        ):
            result = self.article(prefix + body.replace("\n", "\n\n"), title=FIRST)
            self.assertEqual(
                (result["added"], result["partial"], result["ignored"]),
                (int(index == 0), False, 0),
            )
            self.assertEqual(result["ids"], [1])
            self.assertEqual(self.job()["raw"], letters.norm(FIRST + "\n" + body))

    def test_indexed_digest_twelve_jobs_are_separate_and_repeatable(self):
        title = "上海金融行业实习招聘汇总"
        noise = f"免费领取资料包\n加微信：{PRIVATE}\n商务合作邮箱:promo@fiction.local"
        blocks = [indexed_post(i) for i in range(1, 13)]
        raw = "\n\n".join([noise, *blocks, noise])
        self.assertGreater(len(raw), 4000)
        r = self.article(raw, title=title, observed="2026-12-24")
        self.assertEqual((r["added"], r["ignored"], r["partial"]), (12, 0, False))
        self.assertEqual(r["ids"], list(range(1, 13)))
        for i, block in enumerate(blocks, 1):
            with self.subTest(post=i):
                row = self.job(i)
                expected = block.replace("\n", "\n发布于：2026-12-24\n", 1)
                self.assertEqual(row["raw"], letters.norm(expected))
                self.assertEqual(row["role"], INDEXED_ROLES[i - 1])
                self.assertEqual(row["addr"], f"jobs{i:02}@fiction.local")
                self.assertEqual(row["state"], "待勘误")
                self.assertNotIn("工作地点可能不同", row["reason"])
                self.assertNotIn(title, row["raw"])
                self.assertEqual(
                    studio_terms._published(row["raw"], row["created"]).isoformat(),
                    "2026-12-24",
                )
                trace = entries.traces(self.d, i)[0]
                self.assertEqual(
                    (trace["name"], trace["url"], trace["title"], trace["observed"]),
                    (ACCOUNT, ONE, title, "2026-12-24"),
                )
        self.assertNotIn(PRIVATE, self.dump())
        self.assertNotIn("promo@fiction.local", self.dump())
        self.assertEqual(self.rows("select state from articles"), [("完成",)])
        self.assertEqual(self.rows("select count(*) from article_jobs"), [(12,)])
        again = self.article(raw, title=title, observed="2026-12-24")
        self.assertEqual(
            (again["added"], again["duplicate"], again["ids"]), (0, 12, r["ids"])
        )

    def test_indexed_digest_recognizes_labels_ending_in_a_colon(self):
        raw = "\n".join(indexed_post(i) for i in range(1, 13))
        for label in ("工作内容", "任职要求", "待遇·地点·投递", "12-23 最新"):
            raw = raw.replace(f"【{label}】", f"{label}：")
        result = self.article(raw, title="本周招聘实习合集", observed="2026-12-24")
        self.assertEqual((result["added"], result["partial"]), (12, False))
        for i in result["ids"]:
            self.assertEqual(self.job(i)["role"], INDEXED_ROLES[i - 1])
            self.assertIn("工作内容:", self.job(i)["raw"])

    def test_indexed_digest_does_not_lend_or_invent_addresses(self):
        mail = [
            "",
            "邮箱:blocked@fiction.lo\ncal",
            "邮箱:broken＠fiction.local",
            "投递邮箱：\nvalid@fiction.local",
            "邮箱:part.\nial@fiction.local",
            "投递邮箱:valid2@fiction.local",
        ]
        raw = "\n".join(indexed_post(i, x) for i, x in enumerate(mail, 1))
        r = self.article(raw, title="券商实习合集")
        self.assertEqual((r["added"], r["partial"]), (6, True))
        self.assertEqual(
            self.rows("select addr from jobs order by id"),
            [
                ("",),
                ("",),
                ("",),
                ("valid@fiction.local",),
                ("",),
                ("valid2@fiction.local",),
            ],
        )
        for uid in (1, 2, 3, 5):
            self.assertNotRegex(self.job(uid)["raw"], letters.MAIL)
            self.assertIn("补", self.job(uid)["reason"])
        self.assertEqual(self.rows("select state from articles"), [("待补录",)])

    def test_indexed_digest_rejects_ads_credentials_and_embedded_private_text(self):
        injected = "\n".join(
            [
                f"口令：{PRIVATE}",
                f"2.请把简历发给我，个人邮箱：{PRIVATE}@fiction.local",
                "扫码领取证券实习资料包",
                f"研究报告：https://unrelated.invalid/{PRIVATE}",
                f"我的工作邮箱: {PRIVATE}@fiction.local",
                f"投递邮箱:{PRIVATE}@fiction.local",
            ]
        )
        a = indexed_post(1).replace("【工作内容】", "【工作内容】\n" + injected)
        b = indexed_post(2).replace("【任职要求】", "【任职要求】\n" + injected)
        r = self.article(a + "\n" + b + "\n广告\n" + injected, title="本周投研招聘汇总")
        self.assertEqual((r["added"], r["partial"]), (2, False))
        self.assertEqual(self.job(1)["raw"], letters.norm(indexed_post(1)))
        self.assertEqual(self.job(2)["raw"], letters.norm(indexed_post(2)))
        self.assertNotIn(PRIVATE, self.dump())
        self.assertNotIn("unrelated.invalid", self.dump())

    def test_indexed_digest_rejects_broken_sections_without_cross_assignment(self):
        a = indexed_post(1, "")
        broken = indexed_post(2).replace("【任职要求】", "")
        spoof = indexed_post(3).replace(INDEXED_ROLES[2], "有券商研究所实习经验者优先")
        later = indexed_post(4)
        raw = f"{a}\n{broken}\n{spoof}\n{later}"
        r = self.article(raw, title="实习汇总")
        self.assertEqual((r["added"], r["ignored"], r["partial"]), (2, 2, True))
        self.assertEqual(self.job(1)["addr"], "")
        self.assertEqual(self.job(2)["addr"], "jobs04@fiction.local")
        self.assertNotIn("jobs02@", self.dump())
        self.assertNotIn("jobs03@", self.dump())

    def test_indexed_digest_only_uses_repeated_article_structure(self):
        raw = indexed_post(1) + "\n" + indexed_post(2)
        self.assertIsNone(entries._indexed_article(indexed_post(1), None))
        self.assertIsNone(
            entries._indexed_article(
                raw.replace("【待遇·地点·投递】", "【其他信息】"), None
            )
        )
        self.assertFalse(entries._scan("group", GROUP, raw, "", None, self.c).numbered)
        self.assertTrue(
            entries._scan("account", ACCOUNT, raw, "", None, self.c).numbered
        )

    def test_regional_five_entries_pair_three_addresses_and_preserve_formats(self):
        raw = f"{REGION_LEAD}\n\n远程*1\n\n{REMOTE_POST}\n\n北京*2\n\n{ABS_POST}\n\n{REMOTE_POST}\n\n上海*2\n\n{ABS_POST}\n\n{INDUSTRY_POST}\n\n{REGION_FOOT}"
        r = self.article(raw, title=REGION_TITLE, observed="2026-12-23")
        self.assertEqual(
            (r["added"], r["ids"], r["ignored"], r["partial"]), (3, [1, 2, 3], 0, False)
        )
        for i, (block, recipient) in enumerate(
            (
                (REMOTE_POST, "remote@fiction.local"),
                (ABS_POST, "bonds@fiction.local"),
                (INDUSTRY_POST, "industry@fiction.local"),
            ),
            1,
        ):
            row = self.job(i)
            self.assertEqual((row["state"], row["addr"]), ("待勘误", recipient))
            expected = block.replace("\n", "\n发布于：2026-12-23\n", 1)
            self.assertEqual(row["raw"], letters.norm(expected))
            self.assertEqual(
                row["raw"].splitlines()[-1], letters.norm(block.splitlines()[-1])
            )
            self.assertEqual(entries.traces(self.d, i)[0]["title"], REGION_TITLE)
        self.assertIn("TMT", self.job(1)["subject"])
        self.assertTrue(self.job(2)["subject"].startswith("模拟申请者-模拟高校-2030"))
        self.assertTrue(self.job(3)["subject"].startswith("模拟高校-统计学"))
        self.assertIn("江辰证券研究所", self.job(3)["role"])
        self.assertEqual(self.rows("select state from articles"), [("完成",)])
        self.assertEqual(self.rows("select count(*) from article_jobs"), [(3,)])
        self.assertNotIn(EDITOR, self.dump())
        self.assertNotIn("小编", self.dump())
        again = self.article(raw, title=REGION_TITLE, observed="2026-12-23")
        self.assertEqual(
            (again["added"], again["duplicate"], again["ids"]), (0, 3, [1, 2, 3])
        )

    def test_regional_three_entries_retains_financial_hr_without_inventing_internship(
        self,
    ):
        raw = f"{REGION_LEAD}\n远程×1\n{REMOTE_POST}\n北京＊1\n{ABS_POST}\n上海*1\n{HR_POST}\n{REGION_FOOT}"
        r = self.article(raw, title="金融*3", url="")
        self.assertEqual((r["added"], r["partial"]), (3, False))
        row = self.job(3)
        self.assertEqual(row["raw"], letters.norm(HR_POST))
        self.assertEqual(
            (row["addr"], row["state"]), ("talent@fiction.local", "待勘误")
        )
        self.assertIn("HR", row["role"])
        self.assertNotIn("实习", row["role"])
        self.assertEqual(entries.traces(self.d, 3)[0]["title"], "金融*3")
        self.assertNotIn(EDITOR, self.dump())

    def test_regional_bare_address_requires_evidence_and_never_uses_editor_mail(self):
        for boundary in (
            "转载请联系",
            "小编郑重声明：",
            "转载、岗位发布请邮件",
            "/你可能还想看/",
            "编辑邮箱：",
        ):
            with self.subTest(boundary=boundary):
                post = INDUSTRY_POST.split("industry@")[0]
                raw = post + boundary + "\n" + EDITOR + "\n邮件标题：姓名-学校"
                r = self.article(raw, title=REGION_TITLE)
                self.assertTrue(r["partial"])
                self.assertEqual(self.job()["addr"], "")
                self.assertNotIn(EDITOR, self.dump())
        self.assertEqual(self.rows("select count(*) from jobs"), [(1,)])

    def test_regional_unlabeled_mail_after_a_gap_is_not_a_recipient(self):
        raw = ABS_POST.replace(
            "bonds@fiction.local", "新消息\n" + PRIVATE + "@fiction.local"
        )
        result = self.article(raw, title=REGION_TITLE)
        self.assertTrue(result["partial"])
        self.assertEqual(self.job()["addr"], "")
        self.assertNotIn(PRIVATE, self.dump())

    def test_regional_incomplete_email_does_not_steal_next_job(self):
        raw = "\n".join(
            [
                REMOTE_POST.replace("remote@fiction.local", "remote@fiction.lo\ncal"),
                ABS_POST,
                REGION_FOOT,
            ]
        )
        result = self.article(raw, title=REGION_TITLE)
        self.assertEqual((result["added"], result["partial"]), (2, True))
        self.assertEqual(
            self.rows("select addr from jobs order by id"),
            [("",), ("bonds@fiction.local",)],
        )
        self.assertNotIn("remote@fiction.lo", self.dump())
        self.assertNotIn(EDITOR, self.dump())

    def test_regional_editorial_preamble_without_a_job_is_not_a_posting(self):
        result = self.article(
            REGION_LEAD + "\n" + REGION_FOOT, title=REGION_TITLE, url=""
        )
        self.assertEqual((result["added"], result["ids"]), (0, []))
        self.assertNotIn(EDITOR, self.dump())

    def test_regional_same_mailbox_two_real_roles_stay_separate(self):
        raw = "\n".join(
            [REMOTE_POST, ABS_POST.replace("bonds@", "remote@"), REMOTE_POST]
        )
        result = self.article(raw, title=REGION_TITLE)
        self.assertEqual((result["added"], result["ids"]), (2, [1, 2]))
        self.assertIn("TMT", self.job(1)["raw"])
        self.assertIn("ABS", self.job(2)["raw"])

    def test_regional_reverse_order_and_priority_campus_application(self):
        raw = (
            f"远程*1\n{REGION_RESEARCH}\n上海*1\n{REVERSED_REGION}\n"
            f"深圳*1\n{CAMPUS_POST}\n北京*1\n{ABS_POST}\n{REGION_FOOT}"
        )
        result = self.article(raw, title="金融*3", observed="2026-12-24")
        self.assertEqual(
            (result["added"], result["ids"], result["ignored"], result["partial"]),
            (3, [1, 2, 3], 0, False),
        )
        self.assertEqual(
            self.job(1)["raw"],
            letters.norm(REGION_RESEARCH.replace("\n", "\n发布于：2026-12-24\n", 1)),
        )
        self.assertNotIn("上海/远程", self.job(1)["raw"])
        self.assertNotIn("校招渠道", self.job(1)["reason"])
        row = self.job(2)
        self.assertEqual((row["state"], row["addr"]), ("待勘误", "hr@example.invalid"))
        self.assertIn("原文推荐通过校招渠道", row["reason"])
        self.assertIn("简历命名格式:应聘岗位+姓名+实习时间", row["raw"])
        self.assertIn("人力资源实习生+模拟申请者+3~6个月.pdf", row["filename"])
        self.assertEqual(self.job(3)["addr"], "bonds@fiction.local")
        self.assertEqual(self.rows("select count(*) from article_jobs"), [(3,)])
        for excluded in ("careers.example.invalid", "云岚资产招聘", "公司简介", EDITOR):
            self.assertNotIn(excluded, self.dump())
        repeat = self.article(
            REVERSED_REGION, title="金融*1", url=TWO, observed="2026-12-24"
        )
        self.assertEqual(
            (repeat["added"], repeat["duplicate"], repeat["ids"]), (0, 1, [1])
        )
        self.assertEqual(self.rows("select count(*) from jobs"), [(3,)])
        self.assertEqual({x["url"] for x in entries.traces(self.d, 1)}, {ONE, TWO})

    def test_regional_distinct_sites_recipients_and_titles_create_new_jobs(self):
        posts = [
            REGION_RESEARCH,
            REVERSED_REGION.replace("上海/远程", "上海/北京"),
            REVERSED_REGION.replace("remote@", "research@"),
            REVERSED_REGION.replace("新兴产业组", "医疗器械组"),
        ]
        result = self.article("\n".join(posts), title="金融*4")
        self.assertEqual((result["ids"], result["added"]), ([1, 2, 3, 4], 4))
        for uid, post in enumerate(posts, 1):
            self.assertEqual(self.job(uid)["raw"], letters.norm(post))
            self.assertEqual(self.job(uid)["state"], "待勘误")

    def test_regional_different_mail_format_and_duties_preserve_blocked_variants(self):
        self.article(REGION_RESEARCH, title="金融*1")
        self.d.q(
            "update jobs set state='已投',manual=1,body='保留手改内容',sent='2026-12-25'"
        )
        before = self.job()
        variants = [
            REGION_RESEARCH.replace("岗位-学校-姓名", "学校-姓名-岗位"),
            REVERSED_REGION.replace("科技类企业研究资料", "不同产业链研究资料"),
        ]
        for uid, revision in enumerate(variants, 2):
            result = self.article(revision, title="金融*1", url=TWO)
            self.assertEqual(
                (result["ids"], result["added"], result["duplicate"]), ([uid], 0, 1)
            )
            self.assertEqual(self.job(uid)["state"], "重复")
            self.assertEqual(self.job(uid)["raw"], letters.norm(revision))
            self.assertIn("不同版本", self.job(uid)["reason"])
            self.assertEqual(self.job(1), before)
        self.assertEqual(
            self.rows("select initial from job_sources order by job_id"),
            [("待勘误",), ("重复",), ("重复",)],
        )
        self.assertEqual(
            self.article(REVERSED_REGION, title="金融*1", url=TWO)["ids"], [1]
        )
        self.assertEqual(self.job(1), before)

    def test_regional_alt_portal_contains_no_user_tokens(self):
        sensitive = CAMPUS_POST.replace(PORTAL_SITE, PORTAL_SITE + "?token=" + PRIVATE)
        sensitive = sensitive.replace("②关注“\n云岚资产招聘\n”", "②关注“云岚资产招聘”")
        result = self.article(sensitive, title="金融*1")
        self.assertEqual((result["added"], result["partial"]), (1, False))
        self.assertEqual(self.job()["addr"], "hr@example.invalid")
        self.assertIn("校招渠道", self.job()["reason"])
        self.assertNotIn(PRIVATE, self.dump())
        self.assertNotIn("careers.example.invalid", self.dump())
        self.assertEqual(self.rows("select url from articles"), [(ONE,)])

    def test_regional_alt_application_requires_explicit_contiguous_safe_mail(self):
        for replacement in (
            "③欢迎联系hr@example.invalid",
            "③将简历发送至hr@example.inv alid",
            "③将简历发送至hr＠example.invalid",
            "③将简历发送至hr@example.inva\nlid",
            "③将简历发送至hr@example.invalid，口令：" + PRIVATE,
            "③将简历发送至hr@example.invalid，编辑邮箱：" + EDITOR,
            "③将简历发送至hr@example.invalid https://unrelated.invalid/",
            "收到谢谢\n③将简历发送至hr@example.invalid",
            "②转发给好友\n③将简历发送至hr@example.invalid",
            "③将简历发送至hr@example.invalid，抄送" + PRIVATE + "@fiction.local",
        ):
            with self.subTest(prefix=replacement[:8]):
                post = CAMPUS_POST.replace(
                    "③将简历发送至hr@example.invalid", replacement
                )
                r = self.article(post, title="金融*1")
                self.assertTrue(r["partial"])
                for uid in r["ids"]:
                    self.assertEqual(self.job(uid)["addr"], "")
                    self.assertEqual(self.job(uid)["state"], "待勘误")
                for excluded in (PRIVATE, EDITOR, "hr@example", "unrelated.invalid"):
                    self.assertNotIn(excluded, self.dump())

    def test_single_term_in_article_title_reaches_every_role(self):
        a = FIRST + "\n工作内容：整理行研数据\n投递邮箱：" + MAIL
        b = "虚构基金投研实习生\n工作内容：整理投研数据\n投递邮箱：other@fiction.local"
        title = "2027年暑期金融机构实习汇总"
        result = self.article(a + "\n" + b, title=title, observed="2026-12-24")
        self.assertEqual((result["added"], result["partial"]), (2, False))
        for uid in result["ids"]:
            row = self.job(uid)
            self.assertIn(title, row["raw"])
            self.assertIn("发布于:2026-12-24", row["raw"])
            self.assertEqual(
                studio_terms.describe(self.d, self.c, row, NOW.date())["status"], "miss"
            )

    def test_mixed_term_article_does_not_infer_another_roles_start(self):
        a = FIRST + "\n工作内容：整理行研数据\n投递邮箱：" + MAIL
        b = "虚构基金寒假投研实习生\n工作内容：整理投研数据\n投递邮箱：other@fiction.local"
        title = "2027年暑期及其他实习汇总"
        result = self.article(a + "\n" + b, title=title)
        self.assertEqual(result["added"], 2)
        self.assertNotIn("暑期", self.job(1)["raw"])
        self.assertNotIn("暑期", self.job(2)["raw"])
        self.assertIn("寒假", self.job(2)["raw"])

    def test_later_bad_ocr_does_not_duplicate_or_overwrite_clean_original(self):
        self.run_capture(TEXT)
        clean = self.job()
        partial = self.run_capture(TEXT.replace(MAIL, "unclear @ company.local"))
        self.assertEqual(
            (partial["added"], partial["duplicate"], partial["ids"]), (0, 1, [1])
        )
        self.assertEqual(self.job(), clean)

    def test_later_complete_article_can_add_newly_visible_postings(self):
        self.article(TEXT, title=FIRST)
        self.article(TEXT + "\n" + SECOND, title="暑期实习合集")
        self.assertEqual(
            self.rows("select job_id from article_jobs order by job_id"), [(1,), (2,)]
        )
        self.assertEqual(
            set(article_flow.entries(self.d, self.c, wechat_only=True)[0]["ids"]),
            {1, 2},
        )


if __name__ == "__main__":
    unittest.main()
