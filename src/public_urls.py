"""只对普通公开网页提供直达入口。订阅、无效协议和含凭据参数的链接不提供跳转。"""

import re
from urllib.parse import parse_qsl, urlsplit


def public_link(url):
    if (
        not isinstance(url, str)
        or not url.startswith("https://")
        or len(url) > 2000
        or re.search(r"[\x00-\x20\\\x7f]", url)
    ):
        return False
    try:
        u = urlsplit(url)
        name = u.hostname or ""
        if (
            u.username is not None
            or u.password is not None
            or u.port not in (443, None)
        ):
            return False
        if name.lower().endswith(
            (".local", ".localhost", ".invalid", ".test", ".internal", ".home", ".lan")
        ) or not re.fullmatch(
            r"(?:[A-Za-z0-9][A-Za-z0-9\-]{0,61}\.)+[A-Za-z]{2,32}", name
        ):
            return False
        if any(
            re.search(
                "token|password|credential|session|api[_-]?key|secret|auth|signature|passwd|accesskey|ticket|jwt|^key$",
                k,
                re.I,
            )
            for k, v in parse_qsl(u.query)
        ):
            return False
        return True
    except ValueError:
        return False


def display(target):
    if not isinstance(target, str) or not target.startswith("https://"):
        return target
    if not public_link(target):
        return "私有或格式异常的链接，已隐藏"
    return target.split("?", 1)[0].split("#", 1)[0][:120]


def private_feed(target, c):
    return any(
        s.get("mode") == "订阅" and s.get("url") == target for s in c.get("来源", [])
    )


def caption(target, c):
    if private_feed(target, c):
        return "私人订阅地址 · 请在采集渠道设置里核对"
    return display(target)
