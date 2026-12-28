"""Offline protocol replays. No CLI discovery, credentials, DNS or live connections."""

from __future__ import annotations

import http.client
import io
import json
import socket
import ssl
import subprocess
import tempfile
import unittest
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import assistant_providers as providers
import assistant_transport as wire

# Expected destinations are deliberately independent of the implementation table.
DESTINATIONS = {
    "api": ("api.openai.com", "/v1/responses"),
    "deepseek": ("api.deepseek.com", "/chat/completions"),
    "qwen": ("dashscope.aliyuncs.com", "/compatible-mode/v1/chat/completions"),
    "kimi": ("api.moonshot.cn", "/v1/chat/completions"),
}
TOKEN = "sk-" + "fixtureonly" * 4
SYSTEM = "只改写虚构的测试片段。"
TEXT = '请调整「研究示例」的语气。\n引号 " 竖线 | 和 & 仅作为文字。'
ANSWER = '{"answer":"已核对","points":["原始资料待确认"],"draft":"示例段落"}'
CHECK = '{"status":"desk_ok"}'


def encode(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def envelope(service, text=ANSWER):
    if service == "api":
        parts = [{"type": "output_text", "text": s} for s in (text[:7], text[7:])]
        return {
            "status": "completed",
            "output": [
                {"type": "reasoning", "summary": []},
                {"type": "message", "role": "assistant", "content": parts},
            ],
        }
    message = {"role": "assistant", "content": text}
    return {"choices": [{"finish_reason": "stop", "message": message}]}


def jsonl(*events):
    return b"\n".join(encode(event) for event in events) + b"\n"


def codex_answer(text=ANSWER):
    return jsonl(
        {"type": "thread.started"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        {"type": "turn.completed"},
    )


class Offline(unittest.TestCase):
    def replace(self, obj, name, *args, **kwargs):
        replacement = patch.object(obj, name, *args, **kwargs)
        self.addCleanup(replacement.stop)
        return replacement.start()

    def setUp(self):
        # Block accidental I/O even if a tested branch stops using its expected mock.
        for module, name in (
            (socket, "getaddrinfo"),
            (socket, "create_connection"),
            (socket.socket, "connect"),
            (wire, "_installed_paths"),
        ):
            self.replace(
                module, name, side_effect=AssertionError("offline replay only")
            )
        self.find = self.replace(wire, "find_codex", return_value=None)
        self.launch = self.replace(subprocess, "Popen")
        self.https = self.replace(http.client, "HTTPSConnection")
        self.tls = self.replace(ssl, "create_default_context")
        self.replace(wire, "os", SimpleNamespace(environ={}))

    def refused(self, func, *args, hint="", **kwargs):
        with self.assertRaises(wire.HelpNeeded) as exc:
            func(*args, **kwargs)
        msg = str(exc.exception)
        self.assertTrue(msg)
        self.assertNotIn(TOKEN, msg)
        self.assertNotIn(TEXT, msg)
        if hint:
            self.assertIn(hint, msg)


class ApiReplay(Offline):
    def prepare(self, body=b"", status=200):
        """Parse a real HTTP/1.1 status, headers and body from an in-memory stream."""
        self.https.reset_mock()
        self.tls.reset_mock()
        conn = self.https.return_value = Mock()
        fp = io.BytesIO(
            (
                f"HTTP/1.1 {status} Replay\r\nContent-Length: {len(body)}\r\n"
                "Location: https://redirect.invalid/other\r\nContent-Type: application/json\r\n\r\n"
            ).encode("ascii")
            + body
        )
        sock = Mock()
        sock.makefile.return_value = fp
        response = http.client.HTTPResponse(sock, method="POST")
        response.begin()
        self.addCleanup(response.close)
        response.read1 = Mock(wraps=response.read1)
        conn.getresponse.return_value = response
        return conn, response

    def ask(
        self, service="api", *, check=False, key=TOKEN, stop=None, model=None, text=TEXT
    ):
        if model is None:
            model = providers.APIS[service].default
        instructions, schema = SYSTEM, wire.SCHEMA
        if check:
            instructions, text, schema = (
                wire.TEST_INSTRUCTIONS,
                wire.CHECK_TEXT,
                wire.CHECK_SCHEMA,
            )
        return wire.api(
            key, model, instructions, text, schema, stop or wire.Stop(), service=service
        )

    def test_catalog_and_model_boundaries(self):
        self.assertEqual(set(providers.APIS), set(DESTINATIONS))
        self.assertEqual(set(providers.PROVIDERS), {"codex", "handoff", *DESTINATIONS})
        for name, (host, path) in DESTINATIONS.items():
            service = providers.APIS[name]
            with self.subTest(service=name):
                self.assertEqual(
                    service.details()["endpoint"], "https://" + host + path
                )
                self.assertEqual(service.default, service.details()["defaultModel"])
                self.assertIn(service.default, service.models)
                self.assertTrue(all(service.valid_model(m) for m in service.models))
                others = [p.default for k, p in providers.APIS.items() if k != name]
                for value in (
                    None,
                    True,
                    [],
                    "",
                    " ",
                    *others,
                    *(
                        service.default + suffix
                        for suffix in ("/example", "\n", "?", "-", ".", "_", "a" * 71)
                    ),
                ):
                    self.assertFalse(service.valid_model(value))
                    self.refused(
                        wire.api,
                        TOKEN,
                        value,
                        SYSTEM,
                        TEXT,
                        wire.SCHEMA,
                        wire.Stop(),
                        service=name,
                    )
        for name in ("codex", "handoff", "https://test.invalid", None, []):
            self.refused(
                wire.api,
                TOKEN,
                providers.APIS["api"].default,
                SYSTEM,
                TEXT,
                wire.SCHEMA,
                wire.Stop(),
                service=name,
            )
        self.refused(self.ask, text="测" * 22000, hint="过长")
        self.https.assert_not_called()
        self.launch.assert_not_called()

    def test_official_post_and_connection_probe_for_each_provider(self):
        for name, (host, path) in DESTINATIONS.items():
            for check in (False, True):
                with self.subTest(service=name, check=check):
                    expected = CHECK if check else ANSWER
                    conn, response = self.prepare(encode(envelope(name, expected)))
                    self.assertEqual(self.ask(name, check=check), expected)
                    self.tls.assert_called_once_with()
                    self.https.assert_called_once_with(
                        host, port=443, timeout=20, context=self.tls.return_value
                    )
                    conn.connect.assert_called_once_with()
                    conn.sock.settimeout.assert_called_once_with(60)
                    conn.request.assert_called_once()
                    args, kwargs = conn.request.call_args
                    self.assertEqual(args, ("POST", path))
                    headers = dict(kwargs["headers"])
                    self.assertEqual(headers.pop("Authorization"), "Bearer " + TOKEN)
                    self.assertEqual(headers["Content-Type"], "application/json")
                    self.assertEqual(headers["Accept"], "application/json")
                    raw = kwargs["body"].decode("utf-8")
                    self.assertNotIn(TOKEN, host + path + repr(headers) + raw)
                    if check:
                        self.assertNotIn(TEXT, raw)
                        self.assertNotIn(SYSTEM, raw)
                    self.check_payload(name, json.loads(raw), check)
                    self.assertTrue(response.closed)
                    conn.close.assert_called_once_with()
                    self.launch.assert_not_called()

    def check_payload(self, name, data, check):
        schema = wire.CHECK_SCHEMA if check else wire.SCHEMA
        fields = {"status"} if check else {"answer", "points", "draft"}
        self.assertEqual(set(schema["properties"]), fields)
        self.assertEqual(set(schema["required"]), fields)
        self.assertIs(schema["additionalProperties"], False)
        if check:
            self.assertEqual(schema["properties"]["status"]["enum"], ["desk_ok"])
        instructions, text = (
            (wire.TEST_INSTRUCTIONS, wire.CHECK_TEXT) if check else (SYSTEM, TEXT)
        )
        model = providers.APIS[name].default
        self.assertEqual(data["model"], model)
        budget = 1024 if check else 2400
        if name == "api":
            self.assertEqual(
                data,
                {
                    "model": model,
                    "store": False,
                    "tools": [],
                    "input": text,
                    "instructions": instructions,
                    "max_output_tokens": budget,
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "name": "desk_response",
                            "strict": True,
                            "schema": schema,
                        }
                    },
                },
            )
            return
        self.assertFalse(data["stream"])
        self.assertEqual(data["response_format"], {"type": "json_object"})
        self.assertFalse({"tools", "functions", "tool_choice"} & set(data))
        system, user = data["messages"]
        self.assertEqual(user, {"role": "user", "content": text})
        self.assertEqual(system["role"], "system")
        prefix, example = system["content"].split("\nJSON format: ")
        self.assertEqual(prefix, instructions)
        self.assertEqual(set(json.loads(example)), set(schema["required"]))
        if name == "deepseek":
            self.assertEqual(data["thinking"], {"type": "disabled"})
        elif name == "qwen":
            self.assertIs(data["enable_thinking"], False)
        elif model.startswith("kimi-k3"):
            self.assertEqual(data["reasoning_effort"], "low")
            budget = 2048 if check else 3800
        self.assertEqual(data["max_tokens"], budget)

    def test_utf8_answers_can_cross_network_read_boundaries(self):
        for service in DESTINATIONS:
            with self.subTest(service=service):
                raw = encode(envelope(service))
                _, response = self.prepare(raw)
                # Deliver one byte per read, including each byte of Chinese characters.
                response.read1 = lambda n, read=response.read1: read(min(n, 1))
                self.assertEqual(self.ask(service), ANSWER)

    def test_kimi_other_models_do_not_inherit_k3_options(self):
        for model in ("kimi-k2.5", "kimi-k2.6", "moonshot-v1-replay"):
            with self.subTest(model=model):
                conn, _ = self.prepare(encode(envelope("kimi")))
                self.assertEqual(self.ask("kimi", model=model), ANSWER)
                data = json.loads(conn.request.call_args.kwargs["body"])
                self.assertEqual(data["model"], model)
                self.assertNotIn("reasoning_effort", data)
                self.assertEqual(
                    data.get("thinking"),
                    {"type": "disabled"} if model.startswith("kimi-") else None,
                )

    def test_status_errors_never_redirect_retry_or_expose_remote_body(self):
        for service in DESTINATIONS:
            for codes, hint in (
                ((301, 302, 303, 307, 308), "跳转"),
                ((401,), "认证"),
                ((402, 429), "受限"),
                ((400, 403, 404, 422), "拒绝"),
                ((500, 502, 503), "未自动重试"),
            ):
                for status in codes:
                    with self.subTest(service=service, status=status):
                        conn, response = self.prepare(
                            encode({"error": TOKEN + TEXT}), status
                        )
                        self.refused(self.ask, service, hint=hint)
                        self.https.assert_called_once()
                        conn.request.assert_called_once()
                        response.read1.assert_not_called()
                        self.assertTrue(response.closed)
                        conn.close.assert_called_once()
                        self.launch.assert_not_called()

    def test_no_key_echo_from_success_or_invalid_header(self):
        for service in DESTINATIONS:
            with self.subTest(service=service):
                self.prepare(
                    encode(envelope(service, ANSWER.replace("示例段落", TOKEN)))
                )
                self.refused(self.ask, service, hint="敏感信息")
        self.https.reset_mock()
        for value in (
            None,
            [],
            "",
            TOKEN + " ",
            TOKEN + "\r\nInjected: bad",
            TOKEN + "非",
        ):
            self.refused(self.ask, key=value, hint="密钥")
        self.https.assert_not_called()
        conn, _ = self.prepare()
        conn.request.side_effect = ValueError("Invalid header value: " + TOKEN)
        self.refused(self.ask, hint="密钥")
        conn.close.assert_called_once()

    def test_exceptions_deadline_and_response_cap(self):
        for exc, hint in (
            (ssl.SSLCertVerificationError(TOKEN), "证书"),
            (TimeoutError(TOKEN), "超时"),
            (OSError(TOKEN), "无法连接"),
            (http.client.HTTPException(TOKEN), "无法连接"),
        ):
            with self.subTest(error=type(exc).__name__):
                conn, _ = self.prepare()
                conn.connect.side_effect = exc
                self.refused(self.ask, hint=hint)
                conn.request.assert_not_called()
                conn.close.assert_called_once()
        conn, _ = self.prepare()
        with patch.object(
            wire, "time", SimpleNamespace(monotonic=Mock(side_effect=[10, 81]))
        ):
            self.refused(self.ask, hint="超时")
        conn.close.assert_called_once()
        _, response = self.prepare(b" " * (wire.MAX_ANSWER + 1))
        self.refused(self.ask, hint="超过限制")
        self.assertGreater(response.read1.call_count, 1)

    def test_cancel_before_connect_during_connect_and_during_read(self):
        stop = wire.Stop()
        stop.cancel()
        self.refused(self.ask, stop=stop, hint="已停止")
        self.https.assert_not_called()
        stop = wire.Stop()
        conn, _ = self.prepare()
        conn.connect.side_effect = stop.cancel
        self.refused(self.ask, stop=stop, hint="已停止")
        conn.request.assert_not_called()
        for io_error in (False, True):
            with self.subTest(socket_error=io_error):
                stop = wire.Stop()
                conn, response = self.prepare()

                def interrupt(_, stop=stop, io_error=io_error):
                    stop.cancel()
                    if io_error:
                        raise OSError(TOKEN)
                    return encode(envelope("api"))

                response.read1.side_effect = interrupt
                self.refused(self.ask, stop=stop, hint="已停止")
                conn.sock.shutdown.assert_called_once_with(socket.SHUT_RDWR)
                self.assertTrue(response.closed)
                stop.cancel()
                conn.sock.shutdown.assert_called_once()

    def test_stopped_before_callback_registration_and_cleanup_error(self):
        stop = wire.Stop()
        stop.cancel()
        callback = Mock(side_effect=OSError(TOKEN))
        with self.assertRaisesRegex(wire.HelpNeeded, "已停止"), stop.running(callback):
            self.fail("A cancelled request must not begin.")
        stop.cancel()
        callback.assert_called_once_with()

    def test_rejects_actions_and_incomplete_or_malformed_responses(self):
        for reader in (wire.read_api, wire.read_chat):
            for body in (
                b"",
                b"\xff",
                b"[]",
                b"{}",
                b"[" * 2500 + b"]" * 2500,
                encode({"error": {"message": TOKEN}}),
            ):
                self.refused(reader, body)
        for service, reader in (("api", wire.read_api), ("qwen", wire.read_chat)):
            for text in ("", "测" * 38001):
                self.refused(reader, encode(envelope(service, text)))
        for status in ("failed", "incomplete", "in_progress"):
            self.refused(wire.read_api, encode(dict(envelope("api"), status=status)))
        for kind in (
            "function_call",
            "web_search_call",
            "mcp_call",
            "tool_call",
            "refusal",
        ):
            for location in ("output", "content"):
                with self.subTest(kind=kind, location=location):
                    obj = envelope("api")
                    entries = obj["output"]
                    if location == "content":
                        entries = entries[-1]["content"]
                    entries.append({"type": kind, "text": TOKEN})
                    self.refused(wire.read_api, encode(obj))

    def test_rejects_chat_bypasses_even_with_valid_text(self):
        for reason in ("length", "content_filter", "tool_calls", None):
            obj = envelope("kimi")
            obj["choices"][0]["finish_reason"] = reason
            self.refused(wire.read_chat, encode(obj))
        for field, value in (
            ("role", "user"),
            ("tool_calls", [{"type": "function"}]),
            ("function_call", {"name": "unused"}),
            ("refusal", TOKEN),
            ("content", []),
            ("content", "  "),
        ):
            with self.subTest(field=field):
                obj = envelope("deepseek")
                obj["choices"][0]["message"][field] = value
                self.refused(wire.read_chat, encode(obj))
        obj = envelope("qwen")
        obj["choices"] *= 2
        self.refused(wire.read_chat, encode(obj))


class CodexReplay(Offline):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="desk-transport-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.replace(
            wire,
            "tempfile",
            SimpleNamespace(
                TemporaryDirectory=partial(tempfile.TemporaryDirectory, dir=self.root)
            ),
        )
        self.find.return_value = self.root / "fake program" / "codex.exe"
        self.proc = self.launch.return_value = MagicMock()
        self.proc.__enter__.return_value = self.proc
        self.proc.__exit__.return_value = False
        self.proc.returncode = 0
        self.proc.communicate.return_value = (codex_answer(), b"")
        # Make the replay equally offline and runnable on non-Windows test hosts.
        self.replace(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True)

    def ask(self, stop=None):
        return wire.codex(SYSTEM, TEXT, wire.SCHEMA, stop or wire.Stop())

    def test_private_stdin_read_only_flags_and_isolated_schema(self):
        safe = {
            "PATH": str(self.root),
            "SYSTEMROOT": str(self.root),
            "NO_PROXY": "localhost",
            "TEMP": str(self.root),
        }
        wire.os.environ.update(safe)
        wire.os.environ.update(
            dict.fromkeys(
                (
                    "OPENAI_API_KEY",
                    "CODEX_API_KEY",
                    "DEEPSEEK_API_KEY",
                    "DASHSCOPE_API_KEY",
                    "MOONSHOT_API_KEY",
                    "KIMI_API_KEY",
                    "GITHUB_TOKEN",
                    "MAIL_AUTH_CODE",
                    "CODEX_HOME",
                    "PYTHONPATH",
                    "UNRELATED",
                    "openai_api_key",
                ),
                TOKEN,
            )
        )
        wire.os.environ.update(
            {
                "HTTPS_PROXY": "https://demo:" + TOKEN + "@proxy.invalid",
                "http_proxy": "http://proxy.invalid?token=" + TOKEN,
                "ALL_PROXY": "socks5://demo:" + TOKEN + "%40proxy.invalid",
            }
        )

        def replay(message, timeout):
            self.assertEqual(message, (SYSTEM + "\n\n" + TEXT).encode("utf-8"))
            self.assertEqual(timeout, 100)
            (cmd,), options = self.launch.call_args
            self.assertEqual(cmd[:2], [str(self.find.return_value), "exec"])
            self.assertEqual(cmd[-1], "-")
            self.assertFalse(options["shell"])
            for stream in ("stdin", "stdout", "stderr"):
                self.assertEqual(options[stream], subprocess.PIPE)
            self.assertEqual(options["creationflags"], subprocess.CREATE_NO_WINDOW)
            self.assertEqual(options["env"], safe)
            for secret in (TEXT, SYSTEM, TOKEN):
                self.assertNotIn(secret, "\n".join(cmd + list(options["env"].values())))
            for flag in (
                "--ephemeral",
                "--ignore-user-config",
                "--no-subagents",
                "--skip-git-repo-check",
                "--no-read-memories",
                "--json",
            ):
                self.assertIn(flag, cmd)
            self.assertEqual(cmd[cmd.index("--sandbox") + 1], "read-only")
            self.assertEqual(cmd[cmd.index("--web-search") + 1], "disabled")
            disabled = {cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--disable"}
            self.assertTrue(
                {
                    "apps",
                    "plugins",
                    "hooks",
                    "shell_tool",
                    "unified_exec",
                    "view_image",
                    "memories",
                    "multi_agent",
                }
                <= disabled
            )
            self.assertNotIn("--enable", cmd)
            self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", cmd)
            cwd = Path(options["cwd"])
            self.assertEqual(cwd.parent, self.root)
            spec = Path(cmd[cmd.index("--output-schema") + 1])
            self.assertEqual(spec.parent, cwd)
            self.assertEqual(list(cwd.iterdir()), [spec])
            self.assertEqual(json.loads(spec.read_text("ascii")), wire.SCHEMA)
            return codex_answer(), b""

        self.proc.communicate.side_effect = replay
        self.assertEqual(self.ask(), ANSWER)
        self.launch.assert_called_once()
        self.https.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_codex_probe_only_transmits_static_check_over_stdin(self):
        self.proc.communicate.return_value = (codex_answer(CHECK), b"")
        result = wire.codex(
            wire.TEST_INSTRUCTIONS, wire.CHECK_TEXT, wire.CHECK_SCHEMA, wire.Stop()
        )
        self.assertEqual(result, CHECK)
        self.proc.communicate.assert_called_once_with(
            (wire.TEST_INSTRUCTIONS + "\n\n" + wire.CHECK_TEXT).encode(), timeout=100
        )
        self.https.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_no_installation_and_launch_error(self):
        self.find.return_value = None
        self.refused(self.ask, hint="没有可用")
        self.launch.assert_not_called()
        self.find.return_value = self.root / "missing.exe"
        self.launch.side_effect = OSError(TOKEN)
        self.refused(self.ask, hint="未能启动")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_timeout_kills_and_reaps_without_fallback(self):
        self.proc.communicate.side_effect = [
            subprocess.TimeoutExpired(TOKEN, 100),
            (b"", TOKEN.encode()),
        ]
        self.refused(self.ask, hint="100 秒")
        self.proc.kill.assert_called_once_with()
        self.assertEqual(self.proc.communicate.call_count, 2)
        self.proc.communicate.assert_called_with()
        self.assertEqual(list(self.root.iterdir()), [])
        self.https.assert_not_called()

    def test_cancellation_suppresses_late_answers_and_discards_schema(self):
        stop = wire.Stop()
        stop.cancel()
        self.refused(self.ask, stop, hint="已停止")
        self.launch.assert_not_called()
        stop = wire.Stop()

        def interrupt(*args, **kwargs):
            stop.cancel()
            return codex_answer(), b""

        self.proc.communicate.side_effect = interrupt
        self.refused(self.ask, stop, hint="已停止")
        stop.cancel()
        self.proc.terminate.assert_called_once()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_tools_rejected_even_if_answer_and_turn_complete(self):
        for kind in (
            "command_execution",
            "file_change",
            "mcp_tool_call",
            "web_search",
            "collab_tool_call",
            "tool_call",
        ):
            for tag in ("item.started", "item.completed"):
                with self.subTest(kind=kind, tag=tag):
                    out = jsonl({"type": tag, "item": {"type": kind}}) + codex_answer()
                    self.refused(wire.read_codex, out, b"", 0, hint="工具")

    def test_cli_errors_expose_only_safe_feedback(self):
        for diagnostic, hint in (
            ("401", "登录"),
            ("refresh token", "登录"),
            ("429", "受限"),
            ("quota", "受限"),
            ("unknown flag", "版本"),
            ("connection", "联网"),
            ("certificate", "联网"),
            ("unexplained failure", "未完成"),
        ):
            with self.subTest(code=diagnostic):
                detail = diagnostic + " " + TOKEN + TEXT
                self.refused(wire.read_codex, b"", detail.encode("utf-8"), 1, hint=hint)
                for tag in ("error", "turn.failed"):
                    out = jsonl({"type": tag, "message": detail}) + codex_answer()
                    self.refused(wire.read_codex, out, b"", 0, hint=hint)

    def test_jsonl_scope_size_and_deep_json_failures(self):
        self.assertEqual(wire.read_codex(b"noise\n" + codex_answer(), b"", 0), ANSWER)
        for out in (
            b"",
            b"[" * 2500 + b"]" * 2500,
            b"x" * (wire.MAX_ANSWER * 3 + 1),
            codex_answer(""),
            codex_answer("a" * 38001),
            codex_answer({"wrong": 1}),
            jsonl(
                {
                    "type": "item.completed",
                    "item": {"type": "agent_message", "text": ANSWER},
                }
            ),
            jsonl({"type": "turn.completed"}),
            jsonl({"type": "item.started", "item": [1]}),
        ):
            self.refused(wire.read_codex, out, b"", 0)


if __name__ == "__main__":
    unittest.main()
