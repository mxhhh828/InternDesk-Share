import contextlib
import ctypes as ct
import imaplib
import os
import re
import smtplib
import ssl
from datetime import timedelta
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid, parseaddr, parsedate_to_datetime

from letters import MAIL, clean, key
from sources import CN, now


class Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]


def protect(data, encrypt=True):
    buf = ct.create_string_buffer(data)
    a = Blob(len(data), ct.addressof(buf))
    b = Blob()
    fn = (
        ct.windll.crypt32.CryptProtectData
        if encrypt
        else ct.windll.crypt32.CryptUnprotectData
    )
    if not fn(ct.byref(a), None, None, None, None, 1, ct.byref(b)):
        raise OSError("Windows 用户不匹配，请重新保存授权码")
    try:
        return ct.string_at(b.data, b.size)
    finally:
        ct.windll.kernel32.LocalFree(ct.c_void_p(b.data))


def set_secret(path, token):
    if not re.fullmatch("[A-Za-z]{16}", token):
        raise ValueError("请使用网易生成的 16 位客户端授权码，不要填写登录密码")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(protect(token.encode()))
    os.replace(tmp, path)


def secret(path):
    return protect(path.read_bytes(), False).decode()


def valid(addr):
    return bool(
        re.fullmatch(MAIL, addr)
        and len(addr) <= 254
        and ".." not in addr
        and not addr.startswith(".")
        and ".@" not in addr
        and addr.rsplit("@", 1)[-1].lower()
        not in ("example.com", "example.org", "example.net")
        and not addr.lower().endswith((".invalid", ".test", ".example", ".localhost"))
    )


def recipients(addr):
    return tuple(a.strip().lower() for a in addr.split(","))


def compose(
    c,
    addr,
    subject,
    body,
    pdf=None,
    filename=None,
    mid=None,
    *,
    paired=False,
    cc="",
    extras=(),
):
    addresses = recipients(addr)
    if (
        re.search(r"[\r\n]", addr)
        or len(set(addresses)) != len(addresses)
        or len(addresses) > (2 if paired and pdf else 1)
        or any(not valid(a) or a == c["邮箱"].lower() for a in addresses)
    ):
        raise ValueError("请检查收件地址")
    if not subject.strip() or len(subject) > 180 or re.search(r"[\x00-\x1f]", subject):
        raise ValueError("标题不正确")
    m = EmailMessage(policy=policy.SMTP)
    m["From"] = f"{c['姓名']} <{c['邮箱']}>"
    if cc:
        if len(addresses) != 2 or cc.lower() != addresses[1]:
            raise ValueError("请核对原文抄送要求，首个地址收件，第二个地址抄送")
        m["To"] = addresses[0]
        m["Cc"] = addresses[1]
    else:
        m["To"] = ", ".join(addresses)
    m["Subject"] = subject
    m["Date"] = formatdate(localtime=True)
    m["Message-ID"] = mid or make_msgid(domain="163.com")
    m.set_content(body, charset="utf-8", cte="base64")
    if pdf is not None:
        if (
            not pdf.startswith(b"%PDF-")
            or len(pdf) > 15 * 1024 * 1024
            or b"%%EOF" not in pdf[-2048:]
        ):
            raise ValueError("PDF 文件不完整或过大")
        if (
            not filename
            or not filename.lower().endswith(".pdf")
            or len(filename) > 115
            or re.search(r'[<>:"/\\|?*\x00-\x1f]', filename)
        ):
            raise ValueError("附件名称无效")
        m.add_attachment(pdf, maintype="application", subtype="pdf", filename=filename)
    if extras:
        from materials import MAX_ONE, MAX_TOTAL, valid_name

        if (
            not pdf
            or len(extras) > 4
            or sum(len(buf) for _, buf in extras) + len(pdf) > MAX_TOTAL
        ):
            raise ValueError("请检查附件数量或大小")
        unique = {filename.casefold()}
        for name, buf in extras:
            valid_name(name)
            if (
                name.casefold() in unique
                or len(buf) > MAX_ONE
                or not buf.startswith(b"%PDF-")
                or b"%%EOF" not in buf[-2048:]
            ):
                raise ValueError("附加材料不是有效 PDF、过大或重名")
            unique.add(name.casefold())
            m.add_attachment(buf, maintype="application", subtype="pdf", filename=name)
    return m


@contextlib.contextmanager
def smtp(c, token):
    conn = smtplib.SMTP_SSL(
        "smtp.163.com", 465, timeout=25, context=ssl.create_default_context()
    )
    try:
        conn.login(c["邮箱"], token)
        yield conn
    finally:
        with contextlib.suppress(Exception):
            conn.quit()
        conn.close()


@contextlib.contextmanager
def imap(c, token):
    client = imaplib.IMAP4_SSL(
        "imap.163.com", 993, ssl_context=ssl.create_default_context(), timeout=25
    )
    try:
        client.login(c["邮箱"], token)
        if "ID" in client.capabilities or b"ID" in client.capabilities:
            imaplib.Commands.setdefault("ID", ("AUTH",))
            client.xatom(
                "ID", '("name" "InternDesk" "version" "1.0" "vendor" "InternDesk")'
            )
        yield client
    finally:
        with contextlib.suppress(Exception):
            client.logout()


def ok(pair):
    status, data = pair
    if status != "OK":
        raise RuntimeError("邮件服务器拒绝请求，请检查服务和授权码")
    return data


def headers(client, folder, days, limit=300, checkpoint=None):
    ok(client.select(folder, readonly=True))
    high = 0
    checkpoint_key = ""
    if checkpoint and hasattr(client, "response"):
        # 仅在支持 UIDVALIDITY 的服务器上缓存。编号世代变化时重新搜索整个时间段。
        with contextlib.suppress(Exception):
            valid = client.response("UIDVALIDITY")[1][0]
            if valid and valid.isdigit():
                checkpoint_key = "mailbox/" + key(
                    str(folder) + "/" + valid.decode("ascii")
                )
                high = int(checkpoint(checkpoint_key) or 0)
    d = now().date() - timedelta(days=days)
    since = f"{d.day:02d}-{'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[d.month - 1]}-{d.year}"
    ids = [
        u
        for u in (ok(client.uid("search", None, "SINCE", since))[0] or b"").split()
        if u.isdigit() and int(u) > high
    ]
    if limit:
        ids = ids[-limit:]
    seen = set()
    for start in range(0, len(ids), 40):
        response = ok(
            client.uid(
                "fetch",
                b",".join(ids[start : start + 40]),
                "(UID BODY.PEEK[HEADER.FIELDS (SUBJECT FROM TO CC MESSAGE-ID REFERENCES IN-REPLY-TO DATE AUTO-SUBMITTED X-FAILED-RECIPIENTS ORIGINAL-MESSAGE-ID X-ORIGINAL-MESSAGE-ID)])",
            )
        )
        for i, part in enumerate(response):
            if isinstance(part, tuple):
                msg = BytesParser(policy=policy.default).parsebytes(part[1])
                match = re.search(rb"\bUID (\d+)", part[0])
                if (
                    not match
                    and i + 1 < len(response)
                    and isinstance(response[i + 1], bytes)
                ):
                    match = re.search(rb"\bUID (\d+)", response[i + 1])
                msg.intern_uid = match[1] if match else None
                if msg.intern_uid:
                    seen.add(msg.intern_uid)
                yield msg
    if checkpoint_key and ids:
        if not set(ids) <= seen:
            raise ValueError("本次邮件头读取不完整，下轮重新检查")
        checkpoint(checkpoint_key, max(map(int, ids)))


def supplement(client, msg):
    from sources import message_jobs

    if not getattr(msg, "intern_uid", None):
        raise ValueError("补充邮件缺少 UID")
    for part in ok(client.uid("fetch", msg.intern_uid, "(BODY.PEEK[]<0.7864321>)")):
        if isinstance(part, tuple):
            if len(part[1]) >= 7864321:
                raise ValueError("补充邮件过大，附件合计请控制在 5 MB 内")
            parsed = BytesParser(policy=policy.default).parsebytes(part[1])
            if msg.get("Message-ID") and str(parsed.get("Message-ID")) != str(
                msg["Message-ID"]
            ):
                raise ValueError("邮件标识不一致，请重新补录")
            return message_jobs(parsed)
    raise ValueError("未读到补充邮件正文")


def sent_folder(client):
    for row in ok(client.list()):
        if not row:
            continue
        match = re.search(rb'("[^"]+"|[^ ]+)$', row)
        if not match:
            continue
        n = match[1].strip(b'"')
        if b"\\sent" in row.lower() or n.lower().replace(b" ", b"") in (
            b"sent",
            b"sentmail",
            b"sentitems",
            b"sentmessages",
            b"sentmails",
            b"&XfJT0ZAB-".lower(),
            b"&XfJT0ZCuTvY-".lower(),
            b"&XfJT0ZABkK5O9g-".lower(),
            b"&XfJT0ZABdoSQrk72-".lower(),
            b"&XfJT0U72-".lower(),
            b"&XfJT0U72e7E-".lower(),
            b"&XfJT0ZABT+Fgbw-".lower(),
        ):
            return match[1] if b" " in n else n
    return None


def resolve_subject(sub):
    return (
        re.sub(
            r"^(?:(?:re|fw|fwd|答复|回复|回覆|转发)(?:\[\d+\])?\s*[:：]\s*|\[(?:外部|external)\]\s*)+",
            "",
            clean(sub),
            flags=re.I,
        )
        .strip()
        .casefold()
    )


def notice_role(role, c):
    """把标题推断的岗位限制为纯文本岗位提示。"""
    value = clean(role)
    if not value:
        return ""
    for keyname in ("姓名", "邮箱", "电话", "接收通知"):
        if c.get(keyname):
            value = value.replace(c[keyname], "")
    value = re.sub(
        r"(?i)https?://\S+|www\.\S+|[\w.+-]+@\S+|(?:\+?86[- ]?)?1[3-9]\d{9}|(?<!\d)\d{7,}(?!\d)",
        "",
        value,
    )
    value = clean(value).strip("-— _+|·")
    if "@" in value or re.search(
        "验证码|密码|身份证|授权码|口令|校验码|临时登录|\\.com/|二维码", value
    ):
        return "请在本机核对岗位"
    return value[:56]


def header_time(msg, detected):
    """发件端 Date 仅供定位，不能取代本机检测时间或用于定时决策。"""
    try:
        sent = parsedate_to_datetime(str(msg.get("Date", "")))
        if sent.tzinfo is None or sent > detected + timedelta(minutes=10):
            return ""
        return sent.astimezone(CN).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OverflowError, IndexError):
        return ""


class ReplyHistory:
    """按申请线程、标题和地址建索引，避免把同名申请错配到首条。"""

    def __init__(self, rows):
        self.by_id = {}
        self.subjects = {}
        self.addresses = {}
        for row in rows:
            row = dict(row)
            if row["mid"]:
                self.by_id.setdefault(row["mid"], row)
            sub = resolve_subject(row["subject"])
            if len(sub) > 8:
                self.subjects.setdefault(sub, []).append(row)
            for address in recipients(row["addr"]):
                if address:
                    self.addresses.setdefault(address, []).append(row)

    @staticmethod
    def choose(rows, condition, method):
        if not rows:
            return None
        unique = {(row["addr"], row["subject"]) for row in rows}
        local_ids = {row["job_id"] for row in rows if row.get("job_id")}
        if len(unique) > 1 or len(local_ids) > 1:
            return {"role": condition + "，请核对原信", "method": "多条候选"}
        record = next((row for row in rows if row.get("job_id")), rows[0])
        return dict(record, method=method)

    def match(self, msg, sub, sender, bounce):
        for field in (
            "In-Reply-To",
            "Original-Message-ID",
            "X-Original-Message-ID",
            "References",
        ):
            refs = re.findall(r"<[^>]+>", str(msg.get(field, "")))
            for mid in reversed(refs):
                if mid in self.by_id:
                    return dict(self.by_id[mid], method="邮件线程")
        if bounce:
            failed = set(
                x.lower()
                for x in re.findall(MAIL, str(msg.get("X-Failed-Recipients", "")))
            )
            possible = [
                r for address in failed for r in self.addresses.get(address, ())
            ]
            if possible:
                return self.choose(possible, "退信涉及多个申请", "退信地址")
        matches = self.subjects.get(resolve_subject(sub), [])
        if matches:
            target = [
                row for row in matches if sender and sender in recipients(row["addr"])
            ]
            return self.choose(
                target or matches,
                "多份申请的标题相同",
                "标题和地址" if target else "邮件标题",
            )
        if sender and sender in self.addresses:
            return self.choose(self.addresses[sender], "同一邮箱有多个申请", "发件地址")
        # 少数招聘方会在原标题前加带括号的流程说明。
        if re.search(r"招聘|申请|面试|笔试|录用|实习|回复|反馈|^re[:：]", sub, re.I):
            lower = sub.casefold()
            partial = [
                row
                for label, rows in self.subjects.items()
                if label in lower
                for row in rows
            ]
            return self.choose(partial, "多份申请的标题相近", "标题包含")
        return None


def classify(msg, history, own, *, detailed=False):
    sender = parseaddr(str(msg.get("From", "")))[1].lower()
    sub = clean(str(msg.get("Subject", "")))
    if sender == own.lower() or sub.startswith("【投递助手】"):
        return
    bounce = re.search(
        "退信|未能投递|投递失败|邮件发送失败|无法送达|undeliver|delivery (?:fail|status)|mailer-daemon|returned mail",
        sub + " " + sender,
        re.I,
    )
    index = history if isinstance(history, ReplyHistory) else ReplyHistory(history)
    hit = index.match(msg, sub, sender, bounce)
    if bounce:
        kind = "疑似退信"
    elif re.search(
        "自动回复|自动答复|信件已收到|已收到.{0,5}简历|auto.?reply|out of office|application received",
        sub,
        re.I,
    ):
        kind = "自动回复"
    elif re.search(
        "不合适|未通过|遗憾|婉拒|未录用|未入选|未能通过|未进入|暂不匹配|未通过筛选|regret|not selected|unsuccessful|not moving forward",
        sub,
        re.I,
    ):
        kind = "未通过"
    elif re.search(
        r"面试|笔试|复试|初试|终面|初面|二面|约谈|测评|在线测试|补充材料|约面|面谈邀请|实习邀请|面邀|面试预约|interview|online assessment|coding test|(?<![a-z])offer(?![a-z])|录用|到岗确认|入职",
        sub,
        re.I,
    ):
        kind = "面试或进度"
    elif str(msg.get("Auto-Submitted", "no")).lower() != "no":
        kind = "自动回复"
    elif hit:
        kind = "招聘回信"
    elif re.search("实习申请|实习生招聘|简历反馈|应聘反馈", sub):
        kind = "疑似招聘回信"
    else:
        return
    if not hit:
        if kind in ("自动回复", "未通过"):
            return
        base = "待核对 · " + kind, "", "有一封可能相关的邮件，请在本人邮箱核实。", False
        return (*base, 0, "未匹配") if detailed else base
    base = kind, hit["role"], sub[:140], True
    if detailed:
        return *base, hit.get("job_id", 0), hit["method"]
    return base
