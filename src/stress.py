"""Simulate one full application season without external calls or persistent user data."""

import json
import tempfile
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from desk import BASE, Desk, config
from selftest import JD, FakeSMTP, Inbox
from sources import CN


def run(days=90):
    with tempfile.TemporaryDirectory() as temp:
        p = Path(temp)
        c = config(BASE)
        c.update(
            {
                "有效至": "2030-12-31",
                "姓名": "压测",
                "电话": "000",
                "学校": "测试大学",
                "邮箱": "me@163.com",
                "自动投递": True,
                "接收通知": "assistant@company.local",
                "来源": [],
                "允许自动投递域名": ["company.local"],
                "发送时刻": ["09:00", "14:05"],
                "休息日": [],
                "补班日": [],
                "单日上限": 30,
                "来源有效天数": 30,
            }
        )
        (p / "设置.json").write_text(json.dumps(c), encoding="utf8")
        (p / "简历.pdf").write_bytes(b"%PDF-1.7\n" + b"X" * 181480 + b"\n%%EOF")
        d = Desk(p)
        d.value("hist", "1")
        sent = set()
        alerts = 0
        t = datetime(2027, 1, 4, 9, tzinfo=CN)
        with patch("desk.now") as clock:
            for day in range(days):
                today = t + timedelta(days=day)
                clock.return_value = today
                for n in range(18):
                    s = JD.replace("sandbox", f"hr{day:03d}{n:02d}")
                    assert d.add(s) == 1 and d.add(s) == 0
                count = 0
                for minute in [-1, *range(32), 45, 300, 305, 309]:
                    clock.return_value = today + timedelta(minutes=minute)
                    out = FakeSMTP()
                    d.send(c, out)
                    d.send(c, out)
                    if out.letters:
                        assert today.weekday() < 5 and minute not in (-1, 45, 300)
                        assert len(out.letters) == 1
                        m = out.letters[0]
                        addr = str(m["To"])
                        assert addr not in sent
                        assert (
                            next(m.iter_attachments()).get_payload(decode=True)
                            == (p / "简历.pdf").read_bytes()
                        )
                        sent.add(addr)
                        count += 1
                        if count == 1:
                            r = EmailMessage()
                            r["Subject"] = "实习面试邀请"
                            r["From"] = "other@company.local"
                            r["In-Reply-To"] = m["Message-ID"]
                            r["Message-ID"] = f"<r{day}@company.local>"
                            d.scan(c, Inbox([r]))
                            d.scan(c, Inbox([r]))
                            d.notify(c, out)
                            d.notify(c, out)
                            assert len(out.letters) == 2
                            alerts += 1
                assert count <= 30
                d.close()
                d = Desk(p)
                if day % 15 == 14:
                    print(
                        "day", day + 1, "sent", len(sent), "alerts", alerts, flush=True
                    )
        assert d.q("pragma integrity_check").fetchone()[0] == "ok"
        print(
            "states",
            dict(d.q("select state,count(*) from jobs group by state")),
            "unique sends",
            len(sent),
            "notification count",
            alerts,
        )
        assert d.q("select count(*) from jobs where state='已投'").fetchone()[0] == len(
            sent
        )
        assert d.q("select count(*) from jobs").fetchone()[0] == days * 18
        d.close()


if __name__ == "__main__":
    run()
