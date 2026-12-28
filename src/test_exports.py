"""仅在临时目录模拟本人已导出的群消息。"""

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import chat_export
import desk
from selftest import JD


class ChatDates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name)
        self.folder = self.p / "群导出"
        self.folder.mkdir()
        cfg = desk.config(desk.BASE)
        cfg.update(
            {
                "来源": [],
                "群聊导出目录": str(self.folder),
                "允许自动投递域名": ["company.local"],
                "来源有效天数": 14,
                "自动投递": False,
            }
        )
        (self.p / "设置.json").write_text(json.dumps(cfg), encoding="utf8")
        (self.p / "简历.pdf").write_bytes(b"%PDF-1.7\nTEST\n%%EOF")
        self.db = desk.Desk(self.p)
        self.addCleanup(self.db.close)
        self.t = datetime(2027, 1, 4, 9, 0, tzinfo=chat_export.CN)
        clock = patch("desk.now", return_value=self.t)
        clock.start()
        self.addCleanup(clock.stop)

    def test_timezones_and_columns(self):
        t = self.t.replace(hour=0, minute=30)
        for val in (
            int(t.timestamp()),
            int(t.timestamp() * 1000),
            int(t.timestamp() * 1_000_000),
            "2027-01-03T16:30:00Z",
            "2027-01-04 00:30:00+08:00",
            "2027年1月4日",
            "2027.1.4",
            "2027/1/4",
        ):
            self.assertEqual(chat_export.day_of(val), "2027-01-04", val)
        self.assertEqual(chat_export.day_of("2027-02-29"), "?")
        self.assertEqual(chat_export.day_of(None), "")
        data = json.dumps(
            {
                "messages": [
                    {
                        "Sender": "私密昵称",
                        "CreateTime": str(int(t.timestamp())),
                        "StrContent": JD,
                    },
                    {"content": "普通对话"},
                ]
            }
        )
        self.assertEqual(
            list(chat_export.messages(data, ".json")), [("2027-01-04", JD)]
        )
        self.assertEqual(
            list(
                chat_export.messages('时间\t消息内容\n2027-01-04\t"' + JD + '"', ".tsv")
            ),
            [("2027-01-04", JD)],
        )
        self.assertEqual(
            list(
                chat_export.messages(
                    '发言人,发送时间,正文\n小张,2027/1/4,"' + JD + '"', ".csv"
                )
            ),
            [("2027-01-04", JD)],
        )

    def test_archived_messages_can_be_reposted(self):
        f = self.folder / "export.json"

        def put(day):
            f.write_text(
                json.dumps(
                    [
                        {"date": day, "sender": "私密昵称", "content": JD},
                        {"text": "普通对话"},
                    ]
                ),
                encoding="utf8",
            )
            self.db.run("files_now")

        put("2026-09-20")
        self.assertEqual(
            self.db.q("select state from jobs").fetchone()[0], "历史群消息"
        )
        put("2027-01-03")
        self.assertEqual(self.db.q("select count(*) from jobs").fetchone()[0], 1)
        job = self.db.q("select * from jobs").fetchone()
        self.assertEqual(job["state"], "待勘误")
        self.assertIn("2027-01-03", job["src"])
        self.assertNotIn("私密昵称", job["raw"])
        self.assertNotIn("普通对话", job["raw"])
        self.db.q("update jobs set state='忽略',manual=1")
        put("2027-01-04")
        self.assertEqual(self.db.q("select state from jobs").fetchone()[0], "忽略")

    def test_current_old_and_invalid(self):
        data = [
            {"time": "2026-12-01", "text": JD},
            {"time": "2027-01-04", "text": JD},
            {
                "time": "2026-12-01",
                "text": JD.replace("sandbox", "long") + "\n长期有效",
            },
            {
                "time": "2026-11-17",
                "text": JD.replace("sandbox", "valid") + "\n截止时间：2027-01-25",
            },
            {"time": "2027-02-01", "text": JD.replace("sandbox", "future")},
            {"time": "2027-02-31", "text": JD.replace("sandbox", "invalid")},
        ]
        f = self.folder / "流式记录.jsonl"
        f.write_text(
            "\n".join(json.dumps(obj) for obj in data) + "\n{", encoding="utf8"
        )
        self.db.run("files_now")
        jobs = {j["addr"].split("@")[0]: j for j in self.db.q("select * from jobs")}
        self.assertEqual(len(jobs), 5)
        self.assertTrue(all(j["state"] == "待勘误" for j in jobs.values()))
        self.assertIn("2027-01-04", jobs["sandbox"]["src"])
        self.assertIn("在招提示", jobs["valid"]["reason"])
        self.assertIn("在招提示", jobs["long"]["reason"])
        self.assertIn("日期异常", jobs["future"]["reason"])
        self.assertIn("日期异常", jobs["invalid"]["reason"])
        self.assertIn(
            "1 行不完整", self.db.q("select detail from issues").fetchone()[0]
        )
        self.db.run("files_now")
        self.assertEqual(self.db.q("select count(*) from jobs").fetchone()[0], 5)

    def test_inline_and_plain_text_boundaries(self):
        data = (
            "[2027-01-02 08:03:03] 小白：普通对话\n[2027-01-03 09:54:12] 小王："
            + JD
            + "\n小红 2027/1/4 10:05\n明天一起吃饭"
        )
        self.assertEqual(list(chat_export.messages(data, ".txt")), [("2027-01-03", JD)])
        self.assertEqual(
            list(chat_export.messages("2027-01-04 08:55:03 " + JD, ".md")),
            [("2027-01-04", JD)],
        )
        body = '{"shareUrl":"https://mp.weixin.qq.com/s/demo","avatar":"private"}'
        self.assertEqual(
            list(chat_export.messages(body, ".jsonl")),
            [("", "https://mp.weixin.qq.com/s/demo")],
        )

    def test_deadline_line_is_not_sender_time(self):
        for line in (
            "截止日期： 2027-01-12 10:00",
            "投递截止时间：\n2027-01-12 10:00",
            "DDL 2027-01-12 10:00",
        ):
            msg = JD + "\n" + line
            source = "小张 2027-01-04 10:00\n" + msg + "\n小白 2027-01-04 11:01\n收到"
            self.assertEqual(
                list(chat_export.messages(source, ".txt")), [("2027-01-04", msg)]
            )

    def test_merged_directory_and_stale_links(self):
        cfg = desk.config(self.p)
        cfg.update(群聊导出目录=str(self.db.drop), 信任补充目录=True)
        (self.db.drop / "export.txt").write_text(
            "小明 2026-01-01 10:00\nhttps://mp.weixin.qq.com/s/oldtest\n小王 2027-01-04 10:00\n"
            + JD,
            encoding="utf-8",
        )
        self.db.files(cfg, True)
        self.assertFalse(self.db.q("select 1 from articles").fetchone())
        item = self.db.q("select * from jobs where addr<>''").fetchone()
        self.assertTrue(item)
        self.assertEqual(item["state"], "待勘误")
        self.assertNotIn("小明", item["raw"])
        self.assertIn("2027-01-04", item["src"])

    def test_partial_or_empty_spreadsheet(self):
        notes = []
        t = "日期,消息内容\n2027-01-04,实习生岗位,误插入的多余列\n2027-01-03,投研实习生"
        self.assertEqual(
            list(chat_export.messages(t, ".csv", notes)), [("2027-01-03", "投研实习生")]
        )
        self.assertIn("列数不一致", notes[0])
        self.assertEqual(list(chat_export.messages('{"messages":[]}', ".json")), [])
        self.assertEqual(
            list(chat_export.messages("链接\nhttps://mp.weixin.qq.com/s/ok", ".csv")),
            [("", "https://mp.weixin.qq.com/s/ok")],
        )
