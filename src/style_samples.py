"""自愿读取过往申请的通用问候和末句，不保存正文、简历、工作邮箱和旧时间。"""

import re
from collections import Counter
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr

import post
from letters import clean
from sources import message_text


def eligible(m, c):
    subject = clean(str(m.get("Subject", "")))
    sender = parseaddr(str(m.get("From", "")))[1].lower()
    return (
        sender == c["邮箱"].lower()
        and bool(re.search(r"实习|应聘|行研|投研|研究助理|求职", subject))
        and not re.search(
            r"【投递助手】|^(?:\[JD\]|【JD】|re:|fwd?:|答复|回复|转发)", subject, re.I
        )
    )


def extract(m, c):
    if not eligible(m, c):
        return "", ""
    raw = message_text(m)
    lines = [clean(ln) for ln in raw.splitlines() if ln.strip()]
    intro = ""
    for line in lines[:3]:
        if re.fullmatch(
            r"(?:(?:尊敬的|各位|尊敬的各位)?(?:招聘|面试|HR|人力资源部|人事部)?(?:老师|同事|负责人|团队|面试官|HR)?[，, ：:]*)(?:您好|你好|好|大家好|你们好)[!！:：，,。]?",
            line,
            re.I,
        ):
            intro = line
            break
    outro = ""
    for line in reversed(lines[-8:]):
        if not 6 <= len(line) <= 76 or not re.search(
            "感谢|谢谢|盼复|期待|敬请|希望有机会", line
        ):
            continue
        if re.search(
            r"[A-Za-z0-9@<>/\\]|[年月日周号]|附件材料|公司|证券|集团|学校|基金|银行|组|部门|项目|职位|机构|地址|联系|微信|投递|硕士|研究生|本科|大[一二三四]|到岗|实习[期时]|[一二三四五六七八九十]个",
            line,
        ) or any(c.get(k) and c[k] in line for k in ("姓名", "学校", "电话", "邮箱")):
            continue
        outro = line
        break
    return intro, outro


def common(items, c):
    firsts = Counter()
    lasts = Counter()
    count = 0
    for m in items:
        a, b = extract(m, c)
        if a:
            firsts[a] += 1
        if b:
            lasts[b] += 1
        if a or b:
            count += 1
    return (
        firsts.most_common(1)[0][0] if firsts else "",
        lasts.most_common(1)[0][0] if lasts else "",
        count,
    )


def online(client, c):
    folder = post.sent_folder(client)
    if not folder:
        raise ValueError("没有识别到已发送目录，可选择本地 EML")
    headers = [
        m
        for m in post.headers(client, folder, 120, 200)
        if eligible(m, c) and getattr(m, "intern_uid", None)
    ]

    def fetch():
        for m in headers[-8:]:
            parts = post.ok(client.uid("fetch", m.intern_uid, "(BODY.PEEK[]<0.65536>)"))
            for part in parts:
                if not isinstance(part, tuple):
                    continue
                letter = BytesParser(policy=policy.default).parsebytes(part[1][:65536])
                if m.get("Message-ID") and str(letter.get("Message-ID")) != str(
                    m["Message-ID"]
                ):
                    continue
                yield letter
                break

    return common(fetch(), c)
