"""持久化邮箱连接失败次数。登录完成后的提交异常由投递状态机单独处理。"""

import contextlib
import imaplib
import json
import re
import smtplib
from datetime import datetime

import post
from sources import CN

KEY = "connect-v1/"
BACKOFF = (5, 15, 60)


def read(d, channel):
    data = d.value(KEY + channel)
    return json.loads(data) if data else {}


def reset(d, channel):
    key = KEY + channel
    if d.value(key):
        d.value(key, "")


def invalid_credentials(exc):
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return 500 <= exc.smtp_code <= 599
    if isinstance(exc, imaplib.IMAP4.error) and not isinstance(
        exc, imaplib.IMAP4.abort
    ):
        return bool(
            re.search(
                r"AUTHENTICATIONFAILED|AUTHENTICATION FAILED|LOGIN FAILED|INVALID (?:PASSWORD|CREDENTIALS)|UNSAFE LOGIN|授权码|认证失败|登录失败",
                str(exc),
                re.I,
            )
        )
    return False


def blocked(d, channel, t, explicit=False):
    data = read(d, channel)
    if data.get("invalid"):
        return f"{channel} 登录被拒绝，请重新保存授权码并测试登录"
    until = data.get("retry", 0)
    if not explicit and t.timestamp() < until <= t.timestamp() + 60 * 60 + 1:
        return (
            f"{channel} 暂时未连通，"
            + datetime.fromtimestamp(until, CN).strftime("%H:%M")
            + " 后重试"
        )
    return ""


def notices(d, t):
    if not d.secret.is_file():
        return []
    return [msg for ch in ("IMAP", "SMTP") if (msg := blocked(d, ch, t))]


def failed(d, channel, exc, t):
    prior = read(d, channel)
    count = min(len(BACKOFF), int(prior.get("n", 0)) + 1)
    invalid = invalid_credentials(exc) or bool(prior.get("invalid"))
    wait = BACKOFF[count - 1]
    record = {"n": count, "invalid": invalid, "retry": t.timestamp() + 60 * wait}
    d.value(KEY + channel, json.dumps(record))
    if invalid:
        d.value("auth_test", "")
    msg = (
        "授权被拒，已停止该协议的自动登录。请检查客户端授权码和邮箱服务，再测试登录。"
        if invalid
        else f"连接未完成，保留待办，{wait} 分钟后再试。"
    )
    d.log(channel + " " + msg)


@contextlib.contextmanager
def session(d, channel, c, token, clock):
    """仅在连接或认证阶段退避。已开始发送后，不推断服务器是否收到了邮件。"""
    factory = post.imap if channel == "IMAP" else post.smtp
    with contextlib.ExitStack() as stack:
        try:
            client = stack.enter_context(factory(c, token))
        except Exception as exc:
            failed(d, channel, exc, clock())
            raise
        reset(d, channel)
        try:
            yield client
        except imaplib.IMAP4.error as exc:
            if channel == "IMAP" and invalid_credentials(exc):
                failed(d, channel, exc, clock())
            raise
