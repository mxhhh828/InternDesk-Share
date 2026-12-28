"""Fixed API destinations. Neither imported JDs nor model output can configure a host."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Provider:
    label: str
    host: str
    path: str
    default: str
    models: tuple[str, ...]
    pattern: str
    docs: str
    hint: str

    @property
    def endpoint(self):
        return "https://" + self.host + self.path

    def valid_model(self, model):
        return (
            isinstance(model, str)
            and 1 <= len(model) <= 70
            and re.fullmatch(self.pattern, model) is not None
            and not model.endswith(("-", ".", "_"))
        )

    def details(self):
        return {
            "name": self.label,
            "endpoint": self.endpoint,
            "defaultModel": self.default,
            "models": self.models,
            "docs": self.docs,
            "hint": self.hint,
        }


APIS = {
    "api": Provider(
        "OpenAI API",
        "api.openai.com",
        "/v1/responses",
        "gpt-6-luna",
        ("gpt-6-luna", "gpt-5-mini"),
        r"(?:gpt-[a-zA-Z0-9][a-zA-Z0-9._-]*|o[134](?:-[a-zA-Z0-9._-]+)?)",
        "https://developers.openai.com/api/docs/quickstart",
        "使用独立项目密钥。ChatGPT 登录与 API 额度分开管理。",
    ),
    "deepseek": Provider(
        "DeepSeek",
        "api.deepseek.com",
        "/chat/completions",
        "deepseek-flash",
        ("deepseek-flash", "deepseek-v4-pro"),
        r"deepseek-[a-zA-Z0-9][a-zA-Z0-9._-]*",
        "https://api-docs.deepseek.com/zh-cn/",
        "使用 DeepSeek 开放平台密钥。默认用 Flash，支持切到 Pro。",
    ),
    "qwen": Provider(
        "通义千问",
        "dashscope.aliyuncs.com",
        "/compatible-mode/v1/chat/completions",
        "qwen-plus",
        ("qwen-plus", "qwen3.7-plus", "qwen3.8-flash"),
        r"qwen[0-9]*[.-][a-zA-Z0-9][a-zA-Z0-9._-]*",
        "https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope",
        "使用阿里云百炼华北 2（北京）地域的 API Key。",
    ),
    "kimi": Provider(
        "Kimi",
        "api.moonshot.cn",
        "/v1/chat/completions",
        "kimi-k3.1-pro",
        ("kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"),
        r"(?:kimi-|moonshot-)[a-zA-Z0-9][a-zA-Z0-9._-]*",
        "https://platform.kimi.com/docs/get-api-key",
        "使用 Kimi 开放平台中国站密钥，模型须支持 JSON Mode。",
    ),
}

PROVIDERS = ("codex", *APIS, "handoff")
