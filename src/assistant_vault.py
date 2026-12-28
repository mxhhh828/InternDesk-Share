"""Local AI credentials. The web client never receives a saved key or a PIN hash."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import tempfile
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

import post
from assistant_providers import APIS, PROVIDERS

MODEL = APIS["api"].default
ENDPOINT = APIS["api"].endpoint
IDLE = 600
FILE = "AI保险箱.bin"
_INITIAL_SALT = bytes.fromhex("358c44a2a7b9b245328c8af70ba4563e")
_INITIAL_CHECK = bytes.fromhex(
    "3472837e1677a1145168cea5e214335e84f228bcf9059e68bf908705c287fe4b"
)
_MAGIC = b"INTERN-AI-V1:"
_MATCH_KEY = re.compile(r"sk-[a-zA-Z0-9_-]{18,380}\Z")


class HelpNeeded(ValueError):
    """Only static, user-facing messages reach the host."""


def environment_key():
    value = os.environ.get("OPENAI_API_KEY", "").strip()
    return value if _MATCH_KEY.fullmatch(value) else ""


def _derive(pin, salt):
    if not isinstance(pin, str) or len(pin) > 80 or not pin.strip() or "\0" in pin:
        raise HelpNeeded("请输入保险箱密码。")
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 600000, 32)


def _profile(provider, values):
    if provider not in APIS or not isinstance(values, dict):
        raise HelpNeeded("请选择内置 API 服务商。")
    target = APIS[provider]
    key, model, cap = (
        values.get("key", ""),
        values.get("model", target.default),
        values.get("limit", 20),
    )
    if not isinstance(key, str) or (key and not _MATCH_KEY.fullmatch(key)):
        raise HelpNeeded(
            "请输入所选服务商签发的 API Key，以 sk- 开头。请勿填写账号密码或邮箱授权码。"
        )
    if (
        key
        and provider != "api"
        and (key.startswith(("sk-proj-", "sk-svcacct-", "sk-admin-")))
    ):
        raise HelpNeeded("这像是 OpenAI 项目密钥，不能保存到其他服务商。")
    if not target.valid_model(model):
        raise HelpNeeded(
            "请填写 " + target.label + " 的模型 ID，例如 " + target.default + "。"
        )
    if type(cap) is not int or not 1 <= cap <= 100:
        raise HelpNeeded("请将每天的 API 调用上限设为 1 至 100 次。")
    return {"key": key, "model": model, "limit": cap}


def _new(data):
    if not isinstance(data, dict):
        raise HelpNeeded("无法读取本机保险箱。请检查文件，或清空后重新配置。")
    preferred = data.get("provider", "codex")
    if preferred == "local":
        preferred = "handoff"
    if preferred not in PROVIDERS:
        raise HelpNeeded("请选择首选助手。")
    raw = data.get("profiles", {"api": data})
    if not isinstance(raw, dict) or set(raw).difference(APIS):
        raise HelpNeeded("保险箱中存在无法识别的服务商。")
    profiles = {name: _profile(name, raw.get(name, {})) for name in APIS}
    used = set()
    for row in profiles.values():
        if row["key"]:
            if row["key"] in used:
                raise HelpNeeded("不能在两个服务商之间混用同一把密钥。")
            used.add(row["key"])
    chosen = data.get("selected", preferred if preferred in APIS else "api")
    if not isinstance(chosen, str) or chosen not in APIS:
        raise HelpNeeded("请选择正在设置的 API 服务商。")
    return {"provider": preferred, "profiles": profiles, "selected": chosen}


class Vault:
    def __init__(self, folder, timer=time.monotonic):
        self.path = Path(folder) / FILE
        self.timer = timer
        self.bad = 0
        self.until = 0.0
        self.lock()

    def lock(self):
        self._salt = self._key = self._config = self._signature = None
        self._last = 0.0

    def expire(self):
        if self._config is not None and self.timer() - self._last >= IDLE:
            self.lock()
            return True
        return False

    @property
    def opened(self):
        self.expire()
        return self._config is not None

    @property
    def wait(self):
        return max(0, math.ceil(self.until - self.timer()))

    def info(self):
        data = {
            "setup": self.path.exists(),
            "unlocked": self.opened,
            "wait": self.wait,
            "idle": IDLE,
            "environment": bool(environment_key()),
            "profiles": {p: v.details() for p, v in APIS.items()},
        }
        if data["unlocked"]:
            cfg = self._config
            data.update(
                provider=cfg["provider"],
                selected=cfg["selected"],
                remaining=max(0, round(IDLE - (self.timer() - self._last))),
            )
            for name, row in cfg["profiles"].items():
                env = name == "api" and data["environment"]
                data["profiles"][name].update(
                    model=row["model"],
                    limit=row["limit"],
                    hasKey=bool(row["key"]),
                    environment=env,
                    source="vault" if row["key"] else "environment" if env else "",
                )
        return data

    def _bad_pin(self):
        self.bad += 1
        if self.bad >= 5:
            self.bad = 0
            self.until = self.timer() + 60.0
            self.lock()
            raise HelpNeeded("连续输入错误，请 60 秒后再试。")
        raise HelpNeeded("保险箱密码不正确，请再试一次。")

    def _file(self):
        try:
            if (
                self.path.is_symlink()
                or self.path.resolve().parent != self.path.parent.resolve()
            ):
                raise OSError
            if not self.path.exists():
                return b""
            if not 80 <= self.path.stat().st_size <= 16384:
                raise OSError
            return self.path.read_bytes()
        except OSError:
            raise HelpNeeded("本机保险箱文件不可用，原文件未被覆盖。") from None

    def _checked(self, pin, default):
        if self.wait:
            raise HelpNeeded("尝试过于频繁，请稍后再试。")
        payload = self._file()
        if not payload:
            if not hmac.compare_digest(_derive(pin, _INITIAL_SALT), _INITIAL_CHECK):
                self._bad_pin()
            salt = secrets.token_bytes(16)
            return salt, _derive(pin, salt), _new({"provider": default}), b""
        try:
            outer = post.protect(payload, False)
            if not outer.startswith(_MAGIC) or len(outer) < 100:
                raise ValueError
            pos = len(_MAGIC)
            salt = outer[pos : pos + 16]
            key = _derive(pin, salt)
            raw = Fernet(base64.urlsafe_b64encode(key)).decrypt(outer[pos + 16 :])
            return salt, key, _new(json.loads(raw)), payload
        except InvalidToken:
            self._bad_pin()
        except HelpNeeded:
            raise
        except (OSError, ValueError, UnicodeError, TypeError):
            raise HelpNeeded(
                "保险箱无法解锁。请使用创建它的 Windows 账户，或重新配置。"
            ) from None

    def _persist(self, salt, key, cfg, previous):
        plain = json.dumps(_new(cfg), ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        data = _MAGIC + salt + Fernet(base64.urlsafe_b64encode(key)).encrypt(plain)
        stage = None
        try:
            packed = post.protect(data, True)
            with tempfile.NamedTemporaryFile(
                dir=self.path.parent, prefix=".deskai-", suffix=".tmp", delete=False
            ) as f:
                stage = Path(f.name)
                f.write(packed)
                f.flush()
                os.fsync(f.fileno())
            if not hmac.compare_digest(self._file(), previous):
                self.lock()
                raise HelpNeeded("保险箱已变更，请重新解锁。")
            os.replace(stage, self.path)
        except OSError:
            raise HelpNeeded(
                "保险箱未能保存。请确认文件夹可写，并在 Windows 本机账户下重试。"
            ) from None
        finally:
            if stage is not None:
                stage.unlink(missing_ok=True)
        self._salt, self._key, self._config = salt, key, cfg
        self._signature = hashlib.sha256(packed).digest()
        self._last = self.timer()

    def unlock(self, pin, default):
        salt, key, cfg, packed = self._checked(pin, default)
        if not packed:
            self._persist(salt, key, cfg, b"")
        else:
            self._salt, self._key, self._config = salt, key, cfg
            self._signature = hashlib.sha256(packed).digest()
            self._last = self.timer()
        self.until = self.bad = 0

    def _previous(self):
        if not self.opened:
            raise HelpNeeded("请先解锁 AI 保险箱。")
        packed = self._file()
        if not hmac.compare_digest(hashlib.sha256(packed).digest(), self._signature):
            self.lock()
            raise HelpNeeded("保险箱已变更，请重新解锁。")
        return packed

    def change(self, current, updated):
        previous = self._previous()
        if (
            not isinstance(updated, str)
            or not (6 <= len(updated) <= 80)
            or updated.strip() != updated
            or not updated.isprintable()
        ):
            raise HelpNeeded("新密码需为 6 至 80 个字符，开头和结尾不加空格。")
        if current == updated:
            raise HelpNeeded("新密码需要与原密码不同。")
        if self.wait:
            raise HelpNeeded("请稍后再试。")
        if not hmac.compare_digest(_derive(current, self._salt), self._key):
            self._bad_pin()
        salt = secrets.token_bytes(16)
        self._persist(salt, _derive(updated, salt), self._config, previous)
        self.bad = 0

    def save(self, data):
        previous = self._previous()
        key = data.get("key", "")
        if not isinstance(key, str):
            raise HelpNeeded("请检查 API 密钥格式。")
        remove = data.get("remove") is True
        if remove and key.strip():
            raise HelpNeeded("请先决定是替换还是移除密钥。")
        name = data.get("service", "api")
        if not isinstance(name, str) or name not in APIS:
            raise HelpNeeded("请选择一个 API 服务商。")
        key = key.strip()
        if key and name != "api" and key == environment_key():
            raise HelpNeeded("不能把本机 OpenAI 项目密钥保存给其他服务商。")
        profiles = dict(self._config["profiles"])
        profiles[name] = _profile(
            name,
            {
                "key": "" if remove else key or profiles[name]["key"],
                "model": data.get("model"),
                "limit": data.get("limit"),
            },
        )
        cfg = _new(
            {"provider": data.get("provider"), "selected": name, "profiles": profiles}
        )
        self._persist(self._salt, self._key, cfg, previous)

    def credentials(self, service="api"):
        self._previous()
        if not isinstance(service, str) or service not in APIS:
            raise HelpNeeded("请选择一个 API 服务商。")
        chosen = self._config["profiles"][service]
        key = chosen["key"] or (environment_key() if service == "api" else "")
        if not key:
            raise HelpNeeded(
                "尚未为 " + APIS[service].label + " 设置密钥。请先在保险箱配置。"
            )
        if service != "api" and key == environment_key():
            raise HelpNeeded("该密钥和本机 OpenAI 密钥相同，请核对服务商。")
        self._last = self.timer()
        return key, chosen["model"], chosen["limit"]

    def reset(self, confirm):
        if confirm != "清空保险箱":
            raise HelpNeeded("请完整输入“清空保险箱”再继续。")
        if (
            self.path.is_symlink()
            or self.path.resolve().parent != self.path.parent.resolve()
        ):
            raise HelpNeeded("保险箱路径异常，已停止。")
        self.path.unlink(missing_ok=True)
        self.lock()
        self.bad = self.until = 0
