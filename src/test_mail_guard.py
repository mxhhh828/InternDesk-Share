"""模拟认证拒绝、断连和换码。全程内存邮箱，不能对外连接。"""

import imaplib
import json
import smtplib
import tempfile
import unittest
from contextlib import ExitStack, closing, contextmanager, nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import desk
import mail_guard
import status
from selftest import JD, FakeSMTP, Inbox
from sources import CN


class MailRetry(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        ctx.enter_context(
            patch("socket.socket", side_effect=AssertionError("禁止联网"))
        )
        self.p = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        self.c = desk.config(desk.BASE)
        self.c.update(
            姓名="测试",
            学校="大学",
            邮箱="test@163.com",
            接收通知="assistant@company.local",
            允许自动投递域名=["company.local"],
            自动投递=True,
            发送时刻=["09:00"],
            窗口分钟=120,
            有效至="2027-01-31",
            休息日=[],
            助理日报时刻="",
            查信分钟=15,
            来源=[],
        )
        (self.p / "设置.json").write_text(json.dumps(self.c), encoding="utf8")
        (self.p / "简历.pdf").write_bytes(b"%PDF-1.7\nTEST\n%%EOF")
        self.start = datetime(2027, 1, 4, 9, 0, tzinfo=CN)
        self.t = self.start
        ctx.enter_context(patch("desk.now", side_effect=lambda: self.t))
        ctx.enter_context(patch("post.secret", return_value="test-only"))
        self.out = FakeSMTP()
        self.incoming = ctx.enter_context(
            patch("post.imap", side_effect=lambda *_: nullcontext(Inbox([])))
        )
        self.transmit = ctx.enter_context(
            patch("post.smtp", side_effect=lambda *_: nullcontext(self.out))
        )
        d = self.d = ctx.enter_context(closing(desk.Desk(self.p)))
        d.secret.touch()
        d.add(JD)
        d.value("hist", self.t.timestamp())

    def pulse(self, n, mode="pulse"):
        self.t = self.start + timedelta(minutes=n)
        with closing(desk.Desk(self.p)) as worker:
            worker.run(mode)

    def state(self):
        return self.d.q("select state from jobs").fetchone()[0]

    def test_transient_smtp_before_accept(self):
        self.transmit.side_effect = TimeoutError("不应写入的远端内容")
        for n in range(80):
            if n in (0, 5, 20):
                with self.assertRaises(TimeoutError):
                    self.pulse(n)
            else:
                self.pulse(n)
        self.assertEqual(self.transmit.call_count, 3)
        self.assertGreater(self.incoming.call_count, 3)
        self.assertEqual(self.state(), "待发")
        self.assertFalse(self.d.pause.exists())
        self.assertIn("SMTP", mail_guard.notices(self.d, self.t)[0])
        self.assertNotIn(
            "远端内容", str([r[0] for r in self.d.q("select msg from logs")])
        )
        self.transmit.side_effect = lambda *_: nullcontext(self.out)
        self.pulse(80)
        self.assertEqual(self.state(), "已投")
        self.assertEqual(len(self.out.letters), 1)
        self.assertFalse(mail_guard.notices(self.d, self.t))

    def test_auth_rejected_login_test_needed(self):
        self.transmit.side_effect = smtplib.SMTPAuthenticationError(
            535, b"invalid credential"
        )
        with self.assertRaises(smtplib.SMTPAuthenticationError):
            self.pulse(0)
        for n in (1, 2, 16, 30, 60, 100):
            self.pulse(n)
        self.assertEqual(self.transmit.call_count, 1)
        self.assertTrue(
            any(
                "SMTP" in s and "拒绝" in s
                for _, _, s in status.check(self.d, self.c, self.t)
            )
        )
        self.transmit.side_effect = lambda *_: nullcontext(self.out)
        self.pulse(101, "test")
        self.assertEqual(self.transmit.call_count, 2)
        self.assertFalse(self.out.letters)
        self.pulse(102)
        self.assertEqual(self.state(), "已投")

    def test_imap_invalid_pauses_both(self):
        self.incoming.side_effect = imaplib.IMAP4.error(
            "[AUTHENTICATIONFAILED] Login failed"
        )
        with self.assertRaises(imaplib.IMAP4.error):
            self.pulse(0)
        for n in (1, 10, 60):
            self.pulse(n)
        self.incoming.assert_called_once()
        self.transmit.assert_not_called()
        self.assertTrue(self.d.scan_incomplete())
        with self.assertRaisesRegex(ValueError, "IMAP"):
            self.pulse(65, "mail")
        self.incoming.side_effect = lambda *_: nullcontext(Inbox([]))
        self.pulse(66, "test")
        self.pulse(67)
        self.assertEqual(self.state(), "已投")
        self.assertFalse(self.d.scan_incomplete())

    def test_secret_removed_during_preflight(self):
        @contextmanager
        def forget(*args):
            self.d.secret.unlink()
            yield self.out

        self.transmit.side_effect = forget
        self.pulse(0)
        self.assertEqual(self.state(), "待发")
        self.assertFalse(self.out.letters)

    def test_delivery_disconnect_is_uncertain(self):
        with patch.object(
            self.out, "send_message", side_effect=TimeoutError("连接关闭")
        ):
            with self.assertRaises(TimeoutError):
                self.pulse(0)
        self.assertFalse(mail_guard.notices(self.d, self.t))
        self.assertEqual(self.state(), "待核实")
        self.assertTrue(self.d.pause.exists())
        self.pulse(6)
        self.assertFalse(self.out.letters)

    def test_imap_abort_not_credentials(self):
        self.assertFalse(
            mail_guard.invalid_credentials(imaplib.IMAP4.abort("LOGIN FAILED"))
        )
        self.assertFalse(
            mail_guard.invalid_credentials(
                smtplib.SMTPAuthenticationError(454, b"temporary")
            )
        )
