"""TLS loopback integration. No connections outside 127.0.0.1.
Development dependencies: pip install trustme aiosmtpd
"""

import imaplib
import json
import smtplib
import socket
import socketserver
import ssl
import threading
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import trustme
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult

import desk
import followup
import post
import selftest
import sources


class SMTPStore:
    letters = []

    async def handle_DATA(self, server, session, envelope):
        self.letters.append(
            BytesParser(policy=policy.default).parsebytes(envelope.original_content)
        )
        return "250 OK"


class Protocol(socketserver.StreamRequestHandler):
    def handle(self):
        def write(s):
            self.wfile.write(s + b"\r\n")

        write(b"* OK IMAP4rev1 local")
        folder = None
        while True:
            cmd = self.rfile.readline().strip()
            if not cmd:
                break
            tag, action, *args = cmd.split()
            if action == b"CAPABILITY":
                write(b"* CAPABILITY IMAP4rev1 ID")
            elif action == b"ID":
                write(b"* ID NIL")
            elif action == b"LOGIN":
                pass
            elif action == b"EXAMINE":
                folder = args[0].strip(b'"')
                write(b"* 1 EXISTS")
            elif action == b"LIST":
                write(b'* LIST (\\Sent) "/" "Sent"')
            elif action == b"UID" and args[0] == b"SEARCH":
                write(b"* SEARCH 1" if self.server.data.get(folder) else b"* SEARCH")
            elif action == b"UID" and args[0] == b"FETCH":
                assert b"BODY.PEEK" in cmd
                data = self.server.data[folder].as_bytes(policy=policy.SMTP)
                write(
                    b"* 1 FETCH (UID 1 BODY[HEADER] {" + str(len(data)).encode() + b"}"
                )
                write(data + b")")
            elif action == b"LOGOUT":
                write(b"* BYE")
                write(tag + b" OK logout")
                break
            else:
                write(tag + b" BAD Unexpected command")
                continue
            write(tag + b" OK done")


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def get_request(self):
        s, a = super().get_request()
        return self.ctx.wrap_socket(s, server_side=True), a


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestProtocol(unittest.TestCase):
    def make_mailbox(self):
        ca = trustme.CA()
        crt = ca.issue_cert("127.0.0.1")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        crt.configure_cert(ctx)
        trusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ca.configure_trust(trusted)
        server = Server(("127.0.0.1", 0), Protocol)
        server.ctx = ctx
        server.data = {}
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        store = SMTPStore()
        store.letters = []
        sender = Controller(
            store,
            hostname="127.0.0.1",
            port=port(),
            ssl_context=ctx,
            auth_required=True,
            auth_require_tls=False,
            authenticator=lambda *args: AuthResult(success=True),
        )
        sender.start()
        self.addCleanup(sender.stop)
        real_s = smtplib.SMTP_SSL
        real_i = imaplib.IMAP4_SSL
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        c = desk.config(desk.BASE)
        c.update(
            {
                "姓名": "测试人",
                "学校": "测试大学",
                "邮箱": "user@163.com",
                "电话": "000",
                "接收通知": "friend@company.local",
                "助理日报时刻": "",
                "自动投递": True,
                "来源": [],
                "允许自动投递域名": ["company.local"],
                "群聊导出目录": "",
                "微信通知名单": [],
                "补充放行规则": [],
                "独立群窗口": False,
                "独立群窗口名单": [],
                "信任补充目录": True,
                "发送时刻": ["09:00"],
                "休息日": [],
                "有效至": "2027-01-31",
            }
        )
        (root / "设置.json").write_text(json.dumps(c), encoding="utf8")
        (root / "简历.pdf").write_bytes(b"%PDF-1.7\nTLS TEST\n%%EOF")
        d = desk.Desk(root)
        stack.callback(d.close)
        post.set_secret(d.secret, "abcdefghijklmnop")
        stack.enter_context(
            patch(
                "post.smtplib.SMTP_SSL",
                lambda *a, **kw: real_s(
                    "127.0.0.1", sender.port, timeout=5, context=trusted
                ),
            )
        )
        stack.enter_context(
            patch(
                "post.imaplib.IMAP4_SSL",
                lambda *a, **kw: real_i(
                    "127.0.0.1",
                    server.server_address[1],
                    timeout=5,
                    ssl_context=trusted,
                ),
            )
        )
        clock = stack.enter_context(
            patch(
                "desk.now",
                return_value=datetime(2027, 1, 4, 9, 1, tzinfo=sources.CN),
            )
        )
        return root, d, c, server, store, clock

    def test_tls_pipeline(self):
        root, d, c, server, store, clock = self.make_mailbox()
        d.run("test")
        old = EmailMessage()
        old["To"] = "old@company.local"
        old["Subject"] = "旧申请-行研实习生"
        old["Message-ID"] = "<old@company.local>"
        server.data[b"Sent"] = old
        d.add(selftest.JD.replace("sandbox", "old"))
        d.add(selftest.JD)
        d.run()
        d.run()
        self.assertEqual(d.q("select count(*) from history").fetchone()[0], 1)
        self.assertEqual(len(store.letters), 1)
        mail = store.letters[0]
        self.assertEqual(str(mail["To"]), "sandbox@company.local")
        self.assertEqual(
            next(mail.iter_attachments()).get_payload(decode=True),
            (root / "简历.pdf").read_bytes(),
        )
        r = EmailMessage()
        r["From"] = "new-hr@company.local"
        r["Subject"] = "实习生笔试邀请"
        r["In-Reply-To"] = mail["Message-ID"]
        r["Message-ID"] = "<reply@company.local>"
        server.data[b"INBOX"] = r
        clock.return_value += timedelta(minutes=16)
        d.run()
        d.run("mail")
        self.assertEqual(len(store.letters), 2)
        self.assertEqual(str(store.letters[1]["To"]), "friend@company.local")
        self.assertIn("面试或进度", str(store.letters[1]["Subject"]))
        self.assertEqual(d.q("select state from alerts").fetchone()[0], "已通知")

    def test_followup_after_relay_and_restart(self):
        root, d, c, server, store, clock = self.make_mailbox()
        d.add(selftest.JD)
        d.run()
        self.assertEqual(len(store.letters), 1)
        mail = store.letters[0]
        reply = EmailMessage()
        reply["Subject"] = "二面面试邀请"
        reply["From"] = "interview@company.local"
        reply["In-Reply-To"] = mail["Message-ID"]
        reply["Message-ID"] = "<progress@company.local>"
        reply.set_content("请保密：测试会议号 4102")
        server.data[b"INBOX"] = reply
        clock.return_value += timedelta(minutes=18)
        d.run()
        self.assertEqual(len(store.letters), 2)
        uid, job_id = d.q("select uid,job_id from reply_meta").fetchone()
        fields = dict(
            job_id=job_id,
            mail=True,
            lead=30,
            expected_contact=followup.contact(c),
            due="2027-01-04 11:00",
            note="不外发的备注 56789",
        )
        interview = followup.save(
            d, clock.return_value, reply_uid=uid, step="面试", relayed=True, **fields
        )
        materials = followup.save(d, clock.return_value, step="补交材料", **fields)
        done = followup.save(d, clock.return_value, step="确认时间", **fields)
        followup.finish(d, followup.get(d, done), clock.return_value)
        d.close()
        for hh, mm in ((10, 29), (10, 30), (10, 31), (11, 5)):
            app = desk.Desk(root)
            try:
                clock.return_value = clock.return_value.replace(hour=hh, minute=mm)
                app.run("pulse")
                self.assertEqual(len(store.letters), 2 if (hh, mm) == (10, 29) else 3)
                self.assertEqual(
                    app.q("select state from alerts").fetchone()[0], "已处理"
                )
                if (hh, mm) != (10, 29):
                    for ident in (interview, materials):
                        self.assertEqual(
                            followup.get(app, ident)["notice"], followup.NOTIFIED
                        )
            finally:
                app.close()
        self.assertEqual(str(store.letters[-1]["To"]), "friend@company.local")
        self.assertIn("跟进提醒", str(store.letters[-1]["Subject"]))
        text = store.letters[-1].get_body().get_content()
        self.assertIn("面试", text)
        self.assertIn("补交材料", text)
        self.assertIsNone(next(store.letters[-1].iter_attachments(), None))
        for phrase in ("确认时间", "会议号", "4102", "56789", "@", "公司", "二面"):
            self.assertNotIn(phrase, text)

    def test_sent_after_inbox_scan_before_morning(self):
        root, d, c, server, store, clock = self.make_mailbox()
        opening = clock.return_value.replace(hour=9, minute=0)
        clock.return_value = opening - timedelta(minutes=1)
        d.add(selftest.JD)
        d.run()
        self.assertFalse(store.letters)
        self.assertFalse(d.q("select 1 from history").fetchone())
        old = EmailMessage()
        old["To"] = "sandbox@company.local"
        old["Subject"] = "此前手投实习生申请"
        old["Message-ID"] = "<manual@company.local>"
        server.data[b"Sent"] = old
        checked = d.value("scan")
        clock.return_value = opening
        d.run()
        self.assertEqual(d.value("scan"), checked)
        self.assertEqual(d.q("select count(*) from history").fetchone()[0], 1)
        self.assertFalse(store.letters)
        state = d.q("select state,reason from jobs").fetchone()
        self.assertEqual(state["state"], "待勘误")
        self.assertIn("曾向同一邮箱", state["reason"])
        self.assertFalse(d.history_before_send(c))
        clock.return_value += timedelta(minutes=5)
        self.assertTrue(d.history_before_send(c))

    def test_afternoon_window(self):
        """逐分钟推进 10:56 到 14:35。套接字、TLS、邮件解析与数据库重启都是真实本地操作。"""
        root, d, c, server, store, clock = self.make_mailbox()
        start = datetime(2026, 12, 26, 10, 56, tzinfo=sources.CN)
        c.update(
            {
                "补班日": ["2026-12-26"],
                "发送时刻": ["09:00", "14:05"],
                "查信分钟": 15,
                "抓取分钟": 120,
            }
        )
        (root / "设置.json").write_text(json.dumps(c), encoding="utf8")
        d.close()
        pdf = (root / "简历.pdf").read_bytes()
        accepted = []
        checks = []
        for n in range(220):
            when = start + timedelta(minutes=n)
            clock.return_value = when
            app = desk.Desk(root)
            try:
                if n in (0, 20, 55, 120, 190, 218):
                    app.add(selftest.JD)
                if n == 188:
                    # 发送窗口前 1 分钟又收到重复文本和互联网岗位。
                    app.add(
                        selftest.JD.replace("华泰证券", "美团").replace(
                            "sandbox", "excluded"
                        )
                    )
                before = len(store.letters)
                checkpoint = app.value("scan")
                app.run()
                if checkpoint != app.value("scan"):
                    checks.append(when.strftime("%H:%M"))
                for m in store.letters[before:]:
                    accepted.append((when.strftime("%H:%M"), str(m["To"])))
                    if len(accepted) == 1:
                        self.assertEqual(
                            next(m.iter_attachments()).get_payload(decode=True), pdf
                        )
                        reply = EmailMessage()
                        reply["From"] = "another@company.local"
                        reply["Subject"] = "笔试邀请"
                        reply["Message-ID"] = "<reply-clock@company.local>"
                        reply["In-Reply-To"] = m["Message-ID"]
                        reply.set_content(
                            "请按原邮件说明操作，私人正文不应发送给助理。"
                        )
                        server.data[b"INBOX"] = reply
                    else:
                        self.assertNotIn("私人正文", m.get_body().get_content())
                        self.assertIsNone(next(m.iter_attachments(), None))
                if n == 219:
                    self.assertEqual(
                        dict(app.q("select state,count(*) from jobs group by state")),
                        {"已投": 1, "排除": 1},
                    )
                    self.assertEqual(
                        app.q("select state from alerts").fetchone()[0], "已通知"
                    )
                    self.assertEqual(
                        app.q("pragma integrity_check").fetchone()[0], "ok"
                    )
            finally:
                app.close()
        self.assertEqual(
            accepted,
            [("14:05", "sandbox@company.local"), ("14:11", "friend@company.local")],
        )
        self.assertEqual(len(checks), 15)
        self.assertEqual(checks[-1], "14:26")


if __name__ == "__main__":
    unittest.main()
