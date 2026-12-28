"""Local Codex and fixed official API transports. No arbitrary endpoints, URL redirects or shell interpolation."""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from functools import lru_cache
from pathlib import Path

from assistant_providers import APIS
from assistant_vault import HelpNeeded

MAX_ANSWER = 384 * 1024
CHECK_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"status": {"type": "string", "enum": ["desk_ok"]}},
    "required": ["status"],
}
CHECK_TEXT = 'This is a connection check. Return only {"status":"desk_ok"}. No files, tools or actions.'
TEST_INSTRUCTIONS = "Return the exact requested JSON object and do nothing else."
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "answer": {"type": "string"},
        "points": {"type": "array", "items": {"type": "string"}},
        "draft": {"type": "string"},
    },
    "required": ["answer", "points", "draft"],
}


class Stop:
    def __init__(self):
        self.event = threading.Event()
        self._guard = threading.Lock()
        self._end = None

    def check(self):
        if self.event.is_set():
            raise HelpNeeded("已停止本次处理。已发出的请求可能仍会计入用量。")

    @contextlib.contextmanager
    def running(self, stop):
        with self._guard:
            self._end = stop
        try:
            if self.event.is_set():
                with contextlib.suppress(Exception):
                    stop()
            self.check()
            try:
                yield
            finally:
                self.check()
        finally:
            with self._guard:
                self._end = None

    def cancel(self):
        self.event.set()
        with self._guard:
            stop = self._end
        if stop:
            with contextlib.suppress(Exception):
                stop()


def _env():
    # Do not pass platform API keys, mail or unrelated tool credentials into the CLI.
    allowed = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "SYSTEMDRIVE",
        "APPDATA",
        "LOCALAPPDATA",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "USERNAME",
        "USERDOMAIN",
        "COMSPEC",
        "PROCESSOR_ARCHITECTURE",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "HOMEPATH",
        "HOMEDRIVE",
        "COMPUTERNAME",
        "HOME",
        "NUMBER_OF_PROCESSORS",
        "HTTPS_PROXY",
        "NO_PROXY",
        "HTTP_PROXY",
        "ALL_PROXY",
    }
    return {
        k: v
        for k, v in os.environ.items()
        if k.upper() in allowed
        and not (
            k.upper().endswith("_PROXY")
            and any(marker in v for marker in ("@", "?", "#", "%40"))
        )
    }


def _installed_paths():
    # Windows app, native CLI, or the binary shipped by a standard npm installation.
    program = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    roaming = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    home = Path.home()
    trusted = [
        program,
        local / "Programs",
        local / "Microsoft/WinGet",
        local / "OpenAI",
        home / ".local/bin",
        home / ".codex/bin",
        roaming / "npm",
        home / "scoop/apps/codex",
        local / "Microsoft/WindowsApps",
    ]
    for part in os.environ.get("PATH", "").split(os.pathsep):
        folder = Path(part.strip('" '))
        if not folder.is_absolute():
            continue
        candidate = folder / "codex.exe"
        try:
            if candidate.is_file() and any(
                candidate.resolve().is_relative_to(p.resolve()) for p in trusted
            ):
                yield candidate.resolve()
        except (OSError, RuntimeError):
            continue
    for folder in trusted:
        yield folder / "codex.exe"
    for npm in [roaming / "npm", program / "nodejs", local / "Programs/nodejs"]:
        pkg = npm / "node_modules/@openai/codex"
        for target in ["x86_64", "aarch64"]:
            for root in [
                pkg,
                pkg
                / (
                    "node_modules/@openai/codex-win32-"
                    + ("x64" if target == "x86_64" else "arm64")
                ),
            ]:
                yield (
                    root
                    / "vendor"
                    / (target + "-pc-windows-msvc")
                    / "codex"
                    / "codex.exe"
                )
    # An AppX CLI may have no PATH alias outside the Codex desktop app.
    try:
        import winreg

        apps = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, apps) as reg:
            names = [winreg.EnumKey(reg, n) for n in range(winreg.QueryInfoKey(reg)[0])]
        for name in sorted(names, reverse=True):
            if name.startswith("OpenAI.Codex_") and name.endswith("__2p2nqsd0c76g0"):
                yield program / "WindowsApps" / name / "app/resources/codex.exe"
    except (OSError, ImportError):
        return


@lru_cache(maxsize=1)
def find_codex():
    for path in _installed_paths():
        try:
            if path.is_file() and path.stat().st_size > 1024 * 1024:
                return path
        except OSError:
            continue
    return None


def _command_error(output):
    text = output.decode("utf-8", "ignore").lower()
    if any(
        k in text
        for k in (
            "401",
            "not logged",
            "please sign in",
            "unauthorized",
            "authentication required",
            "login required",
            "refresh token",
            "run codex login",
            "invalid api key",
            "sign-in required",
        )
    ):
        return "Codex 尚未登录或授权已过期。请用这台电脑上的本人账户在 Codex 重新登录。"
    if any(k in text for k in ("usage limit", "quota", "rate limit", "429", "billing")):
        return "Codex 的可用额度或请求频率受限。请稍后再试，或使用离线助手。"
    if any(
        k in text
        for k in (
            "unexpected argument",
            "unrecognized",
            "unknown feature",
            "unknown flag",
            "not supported",
        )
    ):
        return "本机 Codex 命令行版本不兼容。请升级官方客户端或使用手动接力。"
    if any(k in text for k in ("connection", "network", "timeout", "certificate")):
        return "Codex 暂时无法联网。请检查网络与代理设置，也可以使用手动接力。"
    return "Codex 未完成请求。请在本机检查登录状态和版本，或复制接入提示词。"


def read_codex(stdout, stderr, code):
    answer = ""
    finished = False
    if len(stdout) + len(stderr) > MAX_ANSWER * 3:
        raise HelpNeeded("Codex 结果过长，已停止读取。")
    if code:
        raise HelpNeeded(_command_error(stdout + stderr))
    for line in stdout.splitlines():
        try:
            item = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(item, dict):
            continue
        tag = item.get("type")
        if tag in ("turn.failed", "error"):
            raise HelpNeeded(_command_error(stdout + stderr))
        if tag == "turn.completed":
            finished = True
        if tag not in ("item.started", "item.completed"):
            continue
        record = item.get("item") or {}
        if not isinstance(record, dict):
            raise HelpNeeded("Codex 返回的消息格式不完整。")
        kind = record.get("type")
        if kind in (
            "command_execution",
            "file_change",
            "mcp_tool_call",
            "web_search",
            "collab_tool_call",
            "tool_call",
        ):
            raise HelpNeeded("本次返回含有额外工具操作，已丢弃。请改用手动接力。")
        if tag == "item.completed" and kind == "agent_message":
            answer = record.get("text", "")
    if not finished or not isinstance(answer, str) or not answer or len(answer) > 38000:
        raise HelpNeeded(
            "Codex 未返回可用的完整答复。可以重试，或复制任务交给其他助手。"
        )
    return answer


def codex(instructions, content, schema, stop):
    path = find_codex()
    if not path:
        raise HelpNeeded(
            "此电脑没有可用的 Codex 命令行。请安装并登录官方客户端，或用手动接力。"
        )
    stop.check()
    try:
        with tempfile.TemporaryDirectory(prefix="InternDesk-AI-") as tmp:
            spec = Path(tmp) / "response.json"
            spec.write_text(json.dumps(schema, ensure_ascii=True), encoding="ascii")
            args = [
                str(path),
                "exec",
                "--sandbox",
                "read-only",
                "--ephemeral",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--web-search",
                "disabled",
                "--no-subagents",
                "--no-read-memories",
                "--json",
                "--color",
                "never",
            ]
            for name in (
                "apps",
                "plugins",
                "hooks",
                "shell_tool",
                "unified_exec",
                "view_image",
                "memories",
                "multi_agent",
            ):
                args += ["--disable", name]
            args += ["--output-schema", str(spec), "-"]
            message = (instructions + "\n\n" + content).encode("utf-8")
            stop.check()
            with subprocess.Popen(
                args,
                cwd=tmp,
                env=_env(),
                shell=False,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ) as proc, stop.running(proc.terminate):
                try:
                    out, err = proc.communicate(message, timeout=100)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                    raise HelpNeeded(
                        "Codex 等待超过 100 秒。请检查本机登录状态，或换用手动接力。"
                    ) from None
            stop.check()
            return read_codex(out, err, proc.returncode)
    except OSError:
        raise HelpNeeded(
            "未能启动本机 Codex。请确认官方客户端或命令行安装完整。"
        ) from None


def api_error(code):
    if code == 401:
        return "API 未通过认证（401）。请核对服务商、地域和对应的项目密钥。"
    if code in (402, 429):
        return f"API 额度或频率受限（{code}）。请检查项目用量、余额和限额，再决定是否重试。"
    if code in (400, 403, 404, 422):
        return f"API 拒绝了请求（{code}）。请核对模型 ID、项目权限和结构化输出支持情况。"
    if 300 <= code < 400:
        return "服务要求跳转。为保护项目密钥，已停止请求。"
    return f"所选 API 暂时不可用（{code}）。未自动重试，请稍后再试。"


def read_api(blob):
    try:
        data = json.loads(blob)
        if (
            not isinstance(data, dict)
            or data.get("status") != "completed"
            or data.get("error")
        ):
            raise HelpNeeded("模型未完整生成结果，请缩短问题后再试。")
        chunks = []
        for entry in data.get("output", []):
            if entry.get("type") not in ("reasoning", "message"):
                raise HelpNeeded("模型返回额外操作或未知内容，已停止读取。")
            if entry.get("type") != "message" or entry.get("role") != "assistant":
                continue
            for part in entry.get("content", []):
                if part.get("type") == "refusal":
                    raise HelpNeeded(
                        "模型没有接受这次请求。请确认内容，或使用本机工具。"
                    )
                if part.get("type") != "output_text" or not isinstance(
                    part.get("text"), str
                ):
                    raise HelpNeeded("模型返回额外操作或未知内容，已停止读取。")
                chunks.append(part["text"])
        text = "".join(chunks)
        if not text or len(text) > 38000:
            raise HelpNeeded("API 没有返回可用文字，请核对模型设置。")
        return text
    except HelpNeeded:
        raise
    except (ValueError, TypeError, AttributeError, RecursionError):
        raise HelpNeeded("API 返回的内容结构异常，原稿没有改变。") from None


def _interrupt(conn):
    sock = conn.sock
    if sock is not None:
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)
    conn.close()


def read_chat(blob):
    try:
        result = json.loads(blob)
        if not isinstance(result, dict) or result.get("error"):
            raise ValueError
        choices = result["choices"]
        if not isinstance(choices, list) or len(choices) != 1:
            raise ValueError
        entry = choices[0]
        if entry.get("finish_reason") != "stop":
            raise HelpNeeded("服务商没有返回完整答复，请缩短任务或核对模型设置。")
        message = entry["message"]
        if (
            message.get("role") != "assistant"
            or message.get("tool_calls")
            or message.get("function_call")
            or message.get("refusal")
        ):
            raise HelpNeeded("答复含额外操作或拒绝信息，已忽略。")
        text = message["content"]
        if not isinstance(text, str) or not text.strip() or len(text) > 38000:
            raise HelpNeeded("服务商未返回可用文字，请确认该模型支持 JSON 输出。")
        return text
    except HelpNeeded:
        raise
    except (ValueError, KeyError, AttributeError, TypeError, RecursionError):
        raise HelpNeeded("服务商返回的内容格式异常，原稿没有改变。") from None


def payload(service, model, instructions, content, schema):
    if (
        not isinstance(service, str)
        or service not in APIS
        or not APIS[service].valid_model(model)
    ):
        raise HelpNeeded("请核对服务商及模型 ID。")
    tokens = 1024 if schema == CHECK_SCHEMA else 2400
    if service == "api":
        return {
            "model": model,
            "store": False,
            "tools": [],
            "input": content,
            "instructions": instructions,
            "max_output_tokens": tokens,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "desk_response",
                    "strict": True,
                    "schema": schema,
                }
            },
        }
    example = (
        {"status": "desk_ok"}
        if schema == CHECK_SCHEMA
        else {"answer": "简短结论", "points": ["待核实事项"], "draft": ""}
    )
    messages = [
        {
            "role": "system",
            "content": instructions
            + "\nJSON format: "
            + json.dumps(example, ensure_ascii=False),
        },
        {"role": "user", "content": content},
    ]
    data = {
        "model": model,
        "messages": messages,
        "max_tokens": tokens,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    if service == "deepseek":
        data["thinking"] = {"type": "disabled"}
    elif service == "qwen":
        data["enable_thinking"] = False
    elif service == "kimi":
        if model.startswith("kimi-k3"):
            data["reasoning_effort"] = "low"
            data["max_tokens"] = 2048 if schema == CHECK_SCHEMA else 3800
        elif model.startswith(("kimi-k2.5", "kimi-k2.6")):
            data["thinking"] = {"type": "disabled"}
    return data


def api(key, model, instructions, content, schema, stop, *, service="api"):
    stop.check()
    if (
        not isinstance(key, str)
        or not key
        or any(not (33 <= ord(ch) <= 126) for ch in key)
    ):
        raise HelpNeeded("请核对项目密钥格式。")
    data = payload(service, model, instructions, content, schema)
    target = APIS[service]
    request = json.dumps(data, ensure_ascii=False).encode("utf-8")
    if len(request) > 65536:
        raise HelpNeeded("材料过长，请缩短问题后再试。")
    conn = http.client.HTTPSConnection(
        target.host, port=443, timeout=20, context=ssl.create_default_context()
    )
    try:
        with stop.running(lambda: _interrupt(conn)):
            stop.check()
            conn.connect()
            stop.check()
            if conn.sock:
                conn.sock.settimeout(60)
            conn.request(
                "POST",
                target.path,
                body=request,
                headers={
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "InternDesk-Windows/13",
                },
            )
            with conn.getresponse() as response:
                if response.status != 200:
                    raise HelpNeeded(api_error(response.status))
                deadline = time.monotonic() + 70
                parts = bytearray()
                while len(parts) <= MAX_ANSWER:
                    stop.check()
                    if time.monotonic() > deadline:
                        raise TimeoutError
                    block = response.read1(16384)
                    if not block:
                        break
                    parts.extend(block)
                if len(parts) > MAX_ANSWER:
                    raise HelpNeeded("API 返回内容超过限制，已停止读取。")
                stop.check()
                text = (read_api if service == "api" else read_chat)(bytes(parts))
                if key in text:
                    raise HelpNeeded(
                        "检测到敏感信息，已丢弃返回内容。请核对服务商与密钥。"
                    )
                return text
    except HelpNeeded:
        raise
    except ssl.SSLCertVerificationError:
        raise HelpNeeded(
            "API 证书未通过验证，未继续连接。请检查系统时间和网络。"
        ) from None
    except ValueError:
        raise HelpNeeded("请核对项目密钥和模型设置。") from None
    except TimeoutError:
        raise HelpNeeded("API 等待超时。未自动重试，可先用本机助手。") from None
    except (OSError, http.client.HTTPException):
        raise HelpNeeded("无法连接所选服务商，请检查网络和系统时间。") from None
    finally:
        conn.close()
