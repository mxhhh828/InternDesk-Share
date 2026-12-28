"""匿名内存台账，覆盖岗位库与当日连续核对之间的恢复边界。"""

import json
import unittest
from types import SimpleNamespace

import review_run as rr


class Memory:
    def __init__(self):
        self.storage = {}

    def value(self, key, value=None):
        if value is not None:
            self.storage[key] = value
        return self.storage.get(key)


class ResumeLibrary(unittest.TestCase):
    def setUp(self):
        self.store = Memory()
        self.board = SimpleNamespace(
            day="2026-10-08", jobs={i: {"state": "待勘误"} for i in range(1, 7)}
        )
        self.work = {"tasks": [1, 2, 3, 4]}
        self.run = {
            "day": self.board.day,
            "ids": [4, 1, 2],
            "passed": {"4": "跳过"},
            "at": 2,
            "name": "关注岗位",
        }
        self.view = {
            "mode": "list",
            "group": "track",
            "q": "",
            "scope": "pending",
            "sort": "-due",
            "filters": {
                "track": ["行业研究"],
                "city": ["北京", "上海"],
                "channel": ["local/links"],
            },
        }

    def save(self, **changes):
        return rr.put(self.store, self.board, self.work, {**self.run, **changes})

    def read(self):
        return rr.get(self.store, self.board, self.work)

    def test_legacy_run(self):
        self.assertTrue(self.save())
        self.assertEqual(self.read(), self.run)
        self.assertEqual(rr.revisits(self.store, self.board), [4])
        self.assertTrue(self.save(at=4, ids=[4, True, 1, 1, 2, 999]))
        self.assertEqual(self.read()["at"], 1)
        self.assertEqual(self.read()["ids"], self.run["ids"])

    def test_calendar_and_saved_view(self):
        for day in ("open", "2026-10-30"):
            with self.subTest(day=day):
                view = dict(
                    self.view, mode="calendar", month="2026-10", date=day, saved=7
                )
                self.assertTrue(self.save(library=dict(view, viaLibrary=True, pos=48)))
                self.assertEqual(self.read()["library"], view)
                self.work["tasks"] = [1, 3, 4]
                self.assertEqual(self.read()["at"], 1)
                self.work["tasks"] = [1, 2, 3, 4]

    def test_search_keeps_only_current_job_ids(self):
        view = dict(self.view, matches=[1, 2, 2, 4, 5, 98765])
        self.assertTrue(self.save(library=view))
        self.assertEqual(self.read()["library"]["matches"], [1, 2, 4, 5])
        del self.board.jobs[2]
        self.assertEqual(self.read()["at"], 1)
        self.assertEqual(self.read()["library"]["matches"], [1, 4, 5])
        self.assertTrue(self.save(library=dict(view, q="不应保留"), name="不应保留"))
        self.assertNotIn("不应保留", self.store.value(rr.KEY))
        self.assertNotIn("library", self.read())

    def test_untrusted_scope_never_discards_progress(self):
        bad = [
            None,
            [],
            True,
            "字符串",
            {"scope": "unknown"},
            {"mode": []},
            {"sort": "run"},
            {"group": 1},
            {"filters": {"track": "行业研究"}},
            {"filters": {"track": ["未知方向"]}},
            {"filters": {"channel": ["https://invalid"]}},
            {"filters": {"city": ["甲@乙"]}},
            {"filters": {"company": ["甲\n乙"]}},
            {"filters": {"raw": ["示例"]}},
            {"filters": {"city": ["甲"] * 61}},
            {"mode": "calendar", "month": "2026-10", "date": "2026-10-32"},
            {"mode": "calendar", "month": "2026-10", "date": "2026-09-30"},
            {"mode": "calendar", "month": 10, "date": "open"},
            {"matches": []},
            {"matches": [1, 2]},
            {"matches": [1, 2, 4, True]},
            {"matches": [1, 2, 4, {}]},
            {"matches": [1] * (rr.MAX_SIZE + 1)},
        ]
        for i, bad_input in enumerate(bad):
            with self.subTest(index=i):
                view = (
                    {**self.view, **bad_input}
                    if isinstance(bad_input, dict)
                    else bad_input
                )
                self.assertTrue(self.save(library=view))
                self.assertEqual(self.read(), self.run)

    def test_no_ui_state_or_implicit_boolean_id_persisted(self):
        view = dict(self.view, mode="board")
        self.assertTrue(
            self.save(
                library=dict(view, saved=True, pos={"text": "不可保存"}, active=1)
            )
        )
        self.assertEqual(self.read()["library"], view)
        self.assertNotIn("不可保存", self.store.value(rr.KEY))
        self.assertIsInstance(json.loads(self.store.value(rr.KEY))["name"], str)

    def test_undo_completion_and_late_write(self):
        self.assertTrue(self.save(library=self.view))
        undo = dict(self.run, passed={}, library=self.view, at=4)
        self.assertTrue(rr.put(self.store, self.board, self.work, undo, undo=4))
        self.assertEqual(rr.revisits(self.store, self.board), [])
        self.assertEqual(self.read()["at"], 4)
        self.assertFalse(self.save(passed={"4": "跳过", "1": "暂留", "2": "忽略"}))
        self.assertFalse(self.read())
        self.assertEqual(rr.revisits(self.store, self.board), [1, 4])
        self.board.day = "2026-10-09"
        self.assertEqual(rr.revisits(self.store, self.board), [])
        self.assertTrue(self.save(day=self.board.day, library=self.view))
        self.assertFalse(self.save())
        self.assertEqual(self.read()["day"], self.board.day)


if __name__ == "__main__":
    unittest.main()
