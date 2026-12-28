"""V12 credential isolation and request lifecycle. Synthetic temporary data only."""

import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import assistant_service as service
import assistant_tasks as tasks
import assistant_transport as driver
import assistant_vault as vault
from assistant_providers import APIS
from assistant_vault import HelpNeeded
from sources import CN

DEMO = "test-vaultPIN"
KEYS = {name: "sk-" + chr(97 + i) * 34 for i, name in enumerate(APIS)}
TEST_OK = '{"status":"desk_ok"}'
RESULT = json.dumps(
    {"answer": "先核实实习岗位的申请截止时间。", "points": ["再读原文。"], "draft": ""}
)


class Isolated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.initial = vault._derive(DEMO, vault._INITIAL_SALT)

    def override(self, item):
        obj = item.start()
        self.addCleanup(item.stop)
        return obj

    def setUp(self):
        self.override(patch.dict(os.environ, {"OPENAI_API_KEY": ""}))
        self.override(patch.object(vault, "_INITIAL_CHECK", self.initial))
        self.override(patch("socket.socket", side_effect=AssertionError("禁止联网")))
        self.override(
            patch("subprocess.Popen", side_effect=AssertionError("禁止真实子进程"))
        )
        self.found = self.override(
            patch.object(driver, "find_codex", return_value=None)
        )
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.root = Path(area.name)
        self.data = self.root / "运行记录"
        self.data.mkdir()
        self.t = datetime(2027, 1, 12, 11, 28, tzinfo=CN)
        self.engine = service.Assistant(SimpleNamespace(data=self.data))
        self.addCleanup(self.engine.lock)
        self.v = self.engine.vault
        self.seconds = 100
        self.v.timer = lambda: self.seconds

    def dispatch(self, op, **args):
        return self.engine.dispatch("ai-" + op, args, {}, self.t)

    def unlock(self, pin=DEMO):
        return self.dispatch("unlock", pin=pin)

    def save(self, name="deepseek", **args):
        params = {
            "service": name,
            "provider": name,
            "model": APIS[name].default,
            "key": KEYS[name],
            "limit": 3,
        }
        return self.dispatch("save", **dict(params, **args))

    def ticket(self):
        item = tasks.Ticket("ask", '{"任务":"不含资料的虚构问答"}', "下一步？")
        self.engine.ticket = item
        return {"token": item.nonce, "preview": item.content}

    def launch(self, name, task=None):
        flags = {
            "confirmed": True,
            "provider": name,
            "model": APIS[name].default if name in APIS else "",
        }
        if task is None:
            return self.dispatch("probe", **flags)
        return self.dispatch("start", **flags, **task)

    def poll(self, request):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            out = self.dispatch("poll", **request)
            if out["done"]:
                return out
            time.sleep(0.01)
        raise AssertionError("模拟请求未完成")


class Credentials(Isolated):
    def test_initial_pin_and_dpapi_roundtrip(self):
        self.assertFalse(self.dispatch("status")["vault"]["setup"])
        self.assertEqual(self.unlock()["preferred"], "handoff")
        for name in APIS:
            data = self.save(name)
            self.assertEqual(
                self.v.credentials(name), (KEYS[name], APIS[name].default, 3)
            )
            self.assertNotIn(KEYS[name], json.dumps(data))
        raw = self.v.path.read_bytes()
        self.assertNotIn(DEMO.encode(), raw)
        for name, key in KEYS.items():
            self.assertNotIn(key.encode(), raw)
            self.assertNotIn(APIS[name].default.encode(), raw)
        visible = self.dispatch("lock")["vault"]
        self.assertNotIn("provider", visible)
        self.assertNotIn("source", visible["profiles"]["deepseek"])
        restored = vault.Vault(self.data)
        restored.unlock(DEMO, "handoff")
        for name, key in KEYS.items():
            self.assertEqual(restored.credentials(name)[0], key)

    def test_change_pin_retains_key_and_disallows_previous(self):
        self.unlock()
        self.save()
        old = self.v.path.read_bytes()
        self.dispatch("password", current=DEMO, updated="Next-test-pin")
        self.assertNotEqual(old, self.v.path.read_bytes())
        self.dispatch("lock")
        with self.assertRaises(HelpNeeded):
            self.unlock()
        self.unlock("Next-test-pin")
        self.assertEqual(self.v.credentials("deepseek")[0], KEYS["deepseek"])

    def test_throttle_is_enforced_at_unlock(self):
        for _ in range(5):
            with self.assertRaises(HelpNeeded):
                self.unlock("bad try")
        self.assertEqual(self.v.info()["wait"], 60)
        with self.assertRaises(HelpNeeded):
            self.unlock()
        self.seconds += 60
        self.assertTrue(self.unlock()["vault"]["unlocked"])

    def test_timeout_forgets_preview_and_private_status(self):
        self.unlock()
        self.save()
        self.ticket()
        self.engine.verified.update(
            api="demo", deepseek="demo", kimi="demo", qwen="demo", codex="demo"
        )
        self.seconds += vault.IDLE - 1
        self.assertFalse(self.engine.tick())
        self.assertTrue(self.dispatch("status")["vault"]["unlocked"])
        self.seconds += 1
        self.assertTrue(self.engine.tick())
        self.assertFalse(self.v.opened)
        self.assertIsNone(self.engine.ticket)
        self.assertEqual(self.engine.verified, {"codex": "demo"})

    def test_no_provider_crossover_or_arbitrary_destinations(self):
        self.unlock()
        self.save("deepseek")
        before = self.v.path.read_bytes()
        for name, override in [
            ("api", {"key": KEYS["deepseek"]}),
            ("qwen", {"key": "sk-proj-" + "x" * 33}),
            ("kimi", {"model": "gpt-6-luna"}),
            ("api", {"model": "//other.invalid/"}),
            ("qwen", {"limit": 101}),
            ("deepseek", {"limit": True}),
            ("api", {"limit": 0}),
            ("api", {"key": "test\nnot-a-key"}),
            ("api", {"service": "https://example.invalid"}),
        ]:
            with (
                self.subTest(provider=name, field=next(iter(override))),
                self.assertRaises(HelpNeeded),
            ):
                self.save(name, **override)
        self.assertEqual(before, self.v.path.read_bytes())
        self.assertEqual(self.v.credentials("deepseek")[0], KEYS["deepseek"])

    def test_env_openai_only_with_explicit_unlock(self):
        os.environ["OPENAI_API_KEY"] = KEYS["api"]
        state = self.dispatch("status")
        self.assertTrue(state["vault"]["environment"])
        with self.assertRaises(HelpNeeded):
            self.v.credentials("api")
        self.unlock()
        self.assertEqual(self.v.credentials("api")[0], KEYS["api"])
        for name in ("deepseek", "qwen", "kimi"):
            with self.assertRaises(HelpNeeded):
                self.v.credentials(name)
            with self.assertRaises(HelpNeeded):
                self.save(name, key=KEYS["api"])
        self.assertNotIn(KEYS["api"], json.dumps(self.dispatch("status")))

    def test_blank_preserves_remove_one_reset_only_ai(self):
        marker = self.data / "keepme"
        marker.write_bytes(b"kept")
        self.unlock()
        self.save("api")
        self.save()
        self.save(key="", model="deepseek-v4-pro", limit=7)
        self.assertEqual(
            self.v.credentials("deepseek"), (KEYS["deepseek"], "deepseek-v4-pro", 7)
        )
        self.save(key="", remove=True)
        with self.assertRaises(HelpNeeded):
            self.v.credentials("deepseek")
        self.assertEqual(self.v.credentials("api")[0], KEYS["api"])
        with self.assertRaises(HelpNeeded):
            self.dispatch("reset", confirm=True)
        self.dispatch("reset", confirm="清空保险箱")
        self.assertFalse(self.v.path.exists())
        self.assertEqual(marker.read_bytes(), b"kept")

    def test_tamper_no_overwrite_or_plaintext_staging(self):
        self.unlock()
        self.save()
        changed = b"X" * 120
        self.v.path.write_bytes(changed)
        with self.assertRaises(HelpNeeded):
            self.save("kimi")
        self.assertFalse(self.v.opened)
        with self.assertRaises(HelpNeeded):
            self.unlock()
        self.assertEqual(self.v.path.read_bytes(), changed)
        self.assertEqual(list(self.data.glob("*.tmp")), [])

    def test_protection_failure_does_not_replace(self):
        self.unlock()
        initial = self.v.path.read_bytes()
        with (
            patch("post.protect", side_effect=OSError("dummy")),
            self.assertRaises(HelpNeeded),
        ):
            self.save()
        self.assertEqual(initial, self.v.path.read_bytes())
        self.assertEqual(list(self.data.iterdir()), [self.v.path])


class WorkOrders(Isolated):
    def test_no_connection_until_consent_and_matching_preview(self):
        self.found.return_value = Path("fake")
        task = self.ticket()
        with patch.object(driver, "codex") as fake:
            for modify in [
                {"confirmed": 0},
                {"confirmed": "yes"},
                {"token": "bad"},
                {"provider": "https://other.invalid"},
                {"preview": "changed"},
            ]:
                data = dict(task, confirmed=True, provider="codex")
                data.update(modify)
                with self.assertRaises(HelpNeeded):
                    self.dispatch("start", **data)
            self.assertFalse(fake.called)
        self.assertIn(task["preview"], self.dispatch("relay", **task))
        with self.assertRaises(HelpNeeded):
            self.dispatch("relay", token=task["token"], preview="?")

    def test_all_connectors_isolated_and_no_silent_fallback(self):
        self.unlock()
        for name in APIS:
            self.save(name)
        calls = []

        def simulate(key, model, instruction, prompt, schema, stop, *, service):
            calls.append(
                (service, key == KEYS[service], model == APIS[service].default)
            )
            return TEST_OK if schema == driver.CHECK_SCHEMA else RESULT

        with patch.object(driver, "api", side_effect=simulate):
            for name in APIS:
                self.assertIsNone(self.poll(self.launch(name))["result"])
                result = self.poll(self.launch(name, self.ticket()))
                self.assertIn(name, result["status"]["verified"])
                self.assertIn("截止时间", result["result"]["text"])
        self.assertEqual(calls, [(name, True, True) for name in APIS for _ in range(2)])
        self.assertEqual(self.dispatch("status")["used"], dict.fromkeys(APIS, 2))
        with patch.object(driver, "api", side_effect=ValueError(KEYS["api"])) as bad:
            with self.assertRaises(HelpNeeded) as err:
                self.poll(self.launch("deepseek"))
            self.assertNotIn(KEYS["api"], str(err.exception))
            self.assertEqual(bad.call_count, 1)
            self.assertNotIn("deepseek", self.dispatch("status")["verified"])
            self.assertEqual(self.dispatch("status")["used"]["kimi"], 2)

    def test_probe_uses_only_constant_and_no_full_request(self):
        self.found.return_value = Path("fake")
        with patch.object(driver, "codex", return_value=TEST_OK) as mock:
            self.ticket()
            self.poll(self.launch("codex"))
            self.assertEqual(
                mock.call_args.args[:3],
                (driver.TEST_INSTRUCTIONS, driver.CHECK_TEXT, driver.CHECK_SCHEMA),
            )
        self.assertFalse(self.engine.daybook.exists())

    def test_limits_and_daily_reset_no_credential_in_counter(self):
        self.unlock()
        self.save(limit=1)
        self.save("api", limit=1)
        with patch.object(driver, "api", return_value=TEST_OK) as mock:
            self.poll(self.launch("deepseek"))
            with self.assertRaisesRegex(HelpNeeded, "上限"):
                self.launch("deepseek")
            self.poll(self.launch("api"))
            self.assertEqual(mock.call_count, 2)
            self.t += timedelta(days=1)
            self.poll(self.launch("deepseek"))
            self.assertEqual(self.dispatch("status")["used"]["api"], 0)
        self.assertNotIn("sk-", self.engine.daybook.read_text("utf8"))
        self.engine.daybook.write_text("not-json", "utf8")
        with self.assertRaises(HelpNeeded):
            self.launch("api")

    def test_verify_model_against_stale_configuration(self):
        self.unlock()
        self.save(model="deepseek-v4-pro")
        with self.assertRaisesRegex(HelpNeeded, "变更"):
            self.launch("deepseek")
        self.assertEqual(self.dispatch("status")["used"]["deepseek"], 0)

    def test_stop_wait_and_prompt_expiry(self):
        self.found.return_value = Path("fake")
        began = threading.Event()
        done = threading.Event()

        def blocked(a, b, c, stop):
            began.set()
            try:
                stop.event.wait(3)
                stop.check()
            finally:
                done.set()
            return RESULT

        with patch.object(driver, "codex", side_effect=blocked):
            ticket = self.ticket()
            req = self.launch("codex", ticket)
            self.assertTrue(began.wait(2))
            self.assertEqual(self.dispatch("poll", **req), {"done": False})
            with self.assertRaises(HelpNeeded):
                self.launch("codex", ticket)
            self.dispatch("cancel", **req)
            self.assertTrue(done.wait(1))
            with self.assertRaises(HelpNeeded):
                self.dispatch("poll", **req)
        self.engine.ticket.created -= 901
        with self.assertRaises(HelpNeeded):
            self.dispatch("relay", **ticket)

    def test_doctor_no_network_or_credential_exposure(self):
        os.environ["OPENAI_API_KEY"] = KEYS["api"]
        self.found.return_value = Path("fake")
        with patch.object(driver, "codex", return_value=TEST_OK) as mock:
            service.diagnostic(self.root)
            self.assertFalse(mock.called)
            text = (self.root / "AI连接检查.txt").read_text("utf-8-sig")
            self.assertIn("未请求 AI 服务", text)
            self.assertNotIn(KEYS["api"], text)
            self.assertNotIn(DEMO, text)
            service.diagnostic(self.root, connection=True)
            self.assertEqual(mock.call_count, 1)
            self.assertIn(
                "已收到约定", (self.root / "AI连接检查.txt").read_text("utf-8-sig")
            )

    def test_pasted_result_cannot_force_app_actions(self):
        data = self.ticket()
        with self.assertRaises(HelpNeeded):
            self.dispatch(
                "import", token=data["token"], text='{"actions": [{"kind":"send"}]}'
            )
        response = self.dispatch("import", token=data["token"], text="先检查原文。")
        self.assertEqual(response["actions"], [])
        self.assertIn(data["token"], self.engine.past)
        self.dispatch("clear")
        self.assertFalse(self.engine.past)
        with self.assertRaises(HelpNeeded):
            self.dispatch("import", token=data["token"], text="临时建议。")
        with self.assertRaises(HelpNeeded):
            self.dispatch("send")
