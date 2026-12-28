"""User-initiated AI desk. The model has no handle to the ledger, mail or application commands."""

from __future__ import annotations

import contextlib
import json
import os
import secrets
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import assistant_local
import assistant_tasks as tasks
import assistant_transport as transport
from assistant_providers import APIS
from assistant_vault import FILE, HelpNeeded, Vault, environment_key

LIFETIME = 900


def check_result(text):
    try:
        match = json.loads(text) == {"status": "desk_ok"}
    except (ValueError, TypeError, RecursionError):
        match = False
    if not match:
        raise HelpNeeded("连通了服务，返回格式不符合要求。请核对模型和客户端版本。")


def diagnostic(root, *, connection=False):
    """Opt-in CLI checks. The ordinary doctor never opens a login or a project key."""
    root = Path(root)
    detected = transport.find_codex() is not None
    report = [
        "金融实习投递台 V14  ·  AI 连接检查",
        "Codex 命令行    "
        + ("已找到，需测试登录" if detected else "未找到可用的官方命令行"),
        "内置 API    " + " / ".join(x.label for x in APIS.values()),
        "OpenAI 环境变量    "
        + ("检测到有效格式" if environment_key() else "无有效格式的 OPENAI_API_KEY"),
        "本机保险箱    "
        + ("已建立，未解锁" if (root / "运行记录" / FILE).is_file() else "尚未建立"),
        "离线助手与手动接力    可直接从工作台打开",
    ]
    if connection:
        try:
            check_result(
                transport.codex(
                    transport.TEST_INSTRUCTIONS,
                    transport.CHECK_TEXT,
                    transport.CHECK_SCHEMA,
                    transport.Stop(),
                )
            )
            report.append("Codex 测试    已收到约定的无个人资料响应。")
        except HelpNeeded as e:
            report.append("Codex 测试    " + str(e))
    else:
        report.append(
            "仅做本机检查，未请求 AI 服务。请在「设置 → AI 与保险箱」点「测试连接」。"
        )
    report.append("本次没有读取简历和邮箱，也没有改变投递设置。")
    target = root / "AI连接检查.txt"
    if target.is_symlink():
        raise HelpNeeded("检查文件路径不可用。")
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8-sig", dir=root, suffix=".tmp", delete=False
    ) as f:
        f.write("\n".join(report) + "\n")
    os.replace(f.name, target)


@dataclass
class Request:
    provider: str
    ticket: tasks.Ticket | None
    stop: transport.Stop = field(default_factory=transport.Stop)
    key: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    text: str = ""
    error: str = ""
    started: float = field(default_factory=time.monotonic)
    finished: bool = False

    def run(self, auth):
        try:
            ins, prompt, spec = (
                (tasks.INSTRUCTIONS, self.ticket.content, transport.SCHEMA)
                if self.ticket
                else (
                    transport.TEST_INSTRUCTIONS,
                    transport.CHECK_TEXT,
                    transport.CHECK_SCHEMA,
                )
            )
            self.stop.check()
            if self.provider == "codex":
                self.text = transport.codex(ins, prompt, spec, self.stop)
            elif self.provider in APIS:
                self.text = transport.api(
                    *auth, ins, prompt, spec, self.stop, service=self.provider
                )
            if not self.ticket:
                check_result(self.text)
        except HelpNeeded as exc:
            self.error = str(exc)
        except Exception:  # noqa: BLE001 - provider errors may contain credentials
            self.error = "请求未完成。请先测试连接，或使用手动接力。"
        finally:
            self.finished = True


class Assistant:
    def __init__(self, d):
        self.d = d
        self.vault = Vault(d.data)
        self.ticket = None
        self.active = None
        self.verified = {}
        self.past = {}
        self.daybook = Path(d.data) / "AI请求次数.json"

    def _count(self, t, service):
        if not self.daybook.exists():
            return 0
        try:
            if self.daybook.is_symlink() or self.daybook.stat().st_size > 512:
                raise ValueError
            item = json.loads(self.daybook.read_text("utf-8"))
            calls = item["calls"]
            if type(calls) is int:
                calls = {"api": calls}
            if not isinstance(calls, dict):
                raise TypeError
            count = calls.get(service, 0)
            if type(count) is not int or count < 0:
                raise ValueError
            return count if item["day"] == t.date().isoformat() else 0
        except (KeyError, OSError, TypeError, ValueError):
            return None

    def _reserve(self, t, cap, service):
        counts = {k: self._count(t, k) for k in APIS}
        count = counts[service]
        if any(v is None for v in counts.values()):
            raise HelpNeeded("本机 API 次数记录不可用，暂不发出请求。请检查运行目录。")
        if count >= cap:
            raise HelpNeeded(
                APIS[service].label
                + " 已达到本机今日调用上限。可改用离线助手或手动接力。"
            )
        stage = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.d.data, delete=False, suffix=".tmp"
            ) as f:
                stage = Path(f.name)
                counts[service] = count + 1
                f.write(
                    json.dumps({"day": t.date().isoformat(), "calls": counts}).encode(
                        "ascii"
                    )
                )
            os.replace(stage, self.daybook)
        except OSError:
            raise HelpNeeded("本机无法记录 API 用量，未发出请求。") from None
        finally:
            if stage:
                with contextlib.suppress(OSError):
                    stage.unlink(missing_ok=True)

    def cancel(self):
        req, self.active = self.active, None
        if req:
            req.stop.cancel()

    def forget(self):
        self.cancel()
        self.ticket = None
        self.past.clear()

    def lock(self):
        self.forget()
        self.vault.lock()
        for key in APIS:
            self.verified.pop(key, None)

    def tick(self):
        if self.vault.expire():
            self.lock()
            return True
        if self.active and time.monotonic() - self.active.started > 135:
            self.cancel()
        if self.ticket and time.monotonic() - self.ticket.created >= LIFETIME:
            self.forget()
        return False

    def status(self, t):
        v = self.vault.info()
        installed = transport.find_codex() is not None
        return {
            "vault": v,
            "codex": installed,
            "verified": dict(self.verified),
            "busy": bool(self.active),
            "used": {k: self._count(t, k) for k in APIS},
            "preferred": v.get(
                "provider",
                "codex" if installed else "api" if v["environment"] else "handoff",
            ),
        }

    def _ticket(self, p):
        if not self.ticket or p.get("token") != self.ticket.nonce:
            raise HelpNeeded("该任务已关闭或过期，请重新预览。")
        return self.ticket

    def _idle(self):
        if self.active:
            raise HelpNeeded("已有一项请求正在等待，先完成或停止它。")

    def start(self, p, t, *, probe=False):
        self._idle()
        ticket = None if probe else self._ticket(p)
        if p.get("confirmed") is not True:
            raise HelpNeeded("请先核对要发给助手的内容。")
        if ticket and p.get("preview") != ticket.content:
            raise HelpNeeded("预览与材料不同，请重新查看。")
        provider = p.get("provider")
        auth = None
        if isinstance(provider, str) and provider in APIS:
            key, model, cap = self.vault.credentials(provider)
            if p.get("model") != model:
                raise HelpNeeded("服务商或模型已经变更，请重新预览。")
            self._reserve(t, cap, provider)
            auth = (key, model)
        elif provider == "codex":
            if not transport.find_codex():
                raise HelpNeeded(
                    "没有检测到本机 Codex 命令行，请先配置或使用手动接力。"
                )
        else:
            raise HelpNeeded("请选择本机 Codex 或内置 API 服务商。")
        request = self.active = Request(provider, ticket)
        thread = threading.Thread(
            target=request.run, args=(auth,), daemon=True, name="InternDesk-AI"
        )
        thread.start()
        return {"handle": request.key}

    def _answer(self, result):
        if result.get("token"):
            self.past[result["token"]] = result["text"][:900]
            while len(self.past) > 5:
                del self.past[next(iter(self.past))]
        return result

    def poll(self, p, c, t):
        req = self.active
        if not req or req.key != p.get("handle"):
            raise HelpNeeded("本次任务已结束或已取消。")
        if not req.finished:
            return {"done": False}
        self.active = None
        provider = req.provider
        if req.error:
            self.verified.pop(provider, None)
            raise HelpNeeded(req.error)
        result = None
        if req.ticket:
            if req.ticket is not self.ticket:
                raise HelpNeeded("工作台已切换到另一个任务，本次结果未写入。")
            result = self._answer(tasks.parse_output(req.text, req.ticket, c))
        self.verified[provider] = t.strftime("%m/%d %H:%M")
        return {"done": True, "result": result, "status": self.status(t)}

    def dispatch(self, op, p, c, t):
        self.tick()
        if op == "ai-status":
            if p.get("rescan") is True:
                transport.find_codex.cache_clear()
                self.verified.pop("codex", None)
            return self.status(t)
        if op == "ai-help":
            return tasks.SETUP_PROMPT
        if op == "ai-lock":
            self.lock()
            return self.status(t)
        if op == "ai-clear":
            self.forget()
            return True
        if op == "ai-cancel":
            if self.active and self.active.key == p.get("handle"):
                self.cancel()
            return True
        if op == "ai-poll":
            return self.poll(p, c, t)
        self._idle()
        if op == "ai-compare":
            return assistant_local.compare(self.d, c, t, tasks.valid_ids(p.get("ids")))
        if op == "ai-local":
            text = p.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 1200:
                raise HelpNeeded("请用 1200 字以内描述要查的内容。")
            uid = p.get("id") or 0
            if uid:
                tasks._check_id(uid)
            return assistant_local.answer(self.d, c, t, text.strip(), uid)
        if op == "ai-prepare":
            self.ticket = tasks.prepare(
                self.d, c, t, p, self.past.get(str(p.get("prior", "")))
            )
            return self.ticket.public()
        if op == "ai-start":
            return self.start(p, t)
        if op == "ai-probe":
            return self.start(p, t, probe=True)
        if op == "ai-relay":
            item = self._ticket(p)
            if item.content != p.get("preview"):
                raise HelpNeeded("请先重新查看任务预览。")
            return item.relay()
        if op == "ai-import":
            return self._answer(
                tasks.parse_output(p.get("text"), self._ticket(p), c, manual=True)
            )
        if op == "ai-replacement":
            return tasks.replacement(self.d, c, self._ticket(p))
        if op == "ai-unlock":
            default = (
                "codex"
                if transport.find_codex()
                else "api"
                if environment_key()
                else "handoff"
            )
            self.vault.unlock(p.get("pin"), default)
        elif op == "ai-save":
            self.vault.save(p)
            self.verified.pop(p.get("service", "api"), None)
        elif op == "ai-password":
            self.vault.change(p.get("current"), p.get("updated"))
        elif op == "ai-reset":
            self.vault.reset(p.get("confirm"))
            self.lock()
        else:
            raise HelpNeeded("此助手操作不可用。")
        return self.status(t)
