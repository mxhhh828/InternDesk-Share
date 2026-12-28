"""28 day virtual clock acceptance run. Every message stays on local TLS sockets."""

import json
import logging
import shutil
import smtplib
import sys
import tempfile
import time
import warnings
from contextlib import closing
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from unittest.mock import patch

import board
import desk
import followup
import outcomes
import sources
import transfer
from selftest import JD
from test_protocol import TestProtocol

logging.disable(logging.CRITICAL)
warnings.filterwarnings("ignore", module="aiosmtpd.smtp")
UTC8 = sources.CN
START = datetime(2027, 1, 1, tzinfo=UTC8)
BASE = Path(__file__).resolve().parent


def test(days=28):
    if not __debug__ or not 1 <= days <= 28:
        raise ValueError("测试天数 1 到 28，请勿以 -O 运行")
    with tempfile.TemporaryDirectory() as tmp:
        empty = Path(tmp)
        shutil.copyfile(BASE / "sample.json", empty / "设置.json")
        old_base = desk.BASE
        desk.BASE = empty
        o = TestProtocol()
        try:
            root, d, c, imap, store, clock = o.make_mailbox()
            c.update(
                {
                    "助理日报时刻": "17:30",
                    "发送时刻": ["09:00", "14:05"],
                    "窗口分钟": 45,
                    "单日上限": 22,
                    "有效至": "2027-01-24",
                    "休息日": ["2027-01-01", "2027-01-02", "2027-01-03"],
                    "补班日": ["2027-01-10"],
                }
            )
            (root / "设置.json").write_text(json.dumps(c), encoding="utf8")
            d.close()
            pdf = (root / "简历.pdf").read_bytes()
            original_send = smtplib.SMTP.send_message
            fault = [False]

            def break_after_accept(s, m, *args, **kwargs):
                reply = original_send(s, m, *args, **kwargs)
                if fault[0] and next(m.iter_attachments(), None):
                    fault[0] = False
                    raise ConnectionResetError("local after accepted")
                return reply

            start = time.monotonic()
            apps, alerts, digests, scans, errors, recovered, backups = (
                {},
                {},
                set(),
                0,
                0,
                0,
                0,
            )
            all_unique = set()
            reminders, matched, interviews, offers = set(), set(), set(), set()
            agenda = []
            expected_match = 0
            outstanding = None
            total_ticks = days * 1440
            imap_outages = {(10, 540), (12, 840), (18, 540), (20, 540)}
            smtp_drop_days = {4, 13, 21}
            for step in range(total_ticks):
                when = START + timedelta(minutes=step)
                n = when.day
                minute = step % 1440
                clock.return_value = when
                with closing(desk.Desk(root)) as db:
                    if minute == 450:
                        for i in range(5):
                            addr = f"sandbox{n:02d}n{i}"
                            text = JD.replace("sandbox", addr).replace(
                                "新能源", f"研究组{n:02d}日{i}新能源"
                            )
                            if i == 4:
                                text = text.replace("华泰证券", "美团")
                            db.add(text)
                            if i != 4:
                                all_unique.add(addr + "@company.local")
                            db.add(text)
                    if minute == 8 * 60 + 40:
                        db.add(
                            JD.replace("sandbox", f"sandbox{n:02d}n0").replace(
                                "新能源", f"研究组{n:02d}日0新能源"
                            )
                            + "\n同一招聘转发"
                        )
                    if minute == 540 and n in smtp_drop_days:
                        fault[0] = True
                    if outstanding is not None:
                        mid, job_id = outstanding
                        j = db.q("select * from jobs where id=?", (job_id,)).fetchone()
                        assert (
                            db.pause.exists()
                            and j["state"] == "待核实"
                            and j["mid"] == mid
                        )
                        assert (
                            len(
                                [
                                    m
                                    for m in store.letters
                                    if str(m.get("Message-ID")) == mid
                                ]
                            )
                            == 1
                        )
                        db.edit(
                            job_id,
                            j["addr"],
                            j["subject"],
                            j["filename"],
                            j["body"],
                            "已手投",
                        )
                        db.pause.unlink()
                        recovered += 1
                        outstanding = None
                    if minute == 660 and apps:
                        assert n in alerts and not agenda
                        uid = db.q(
                            "select uid from reply_meta where job_id=? and mail_date=?",
                            (expected_match, f"{when.date()} 10:10"),
                        ).fetchone()[0]
                        matched.add(expected_match)
                        fields = dict(
                            job_id=expected_match,
                            mail=True,
                            expected_contact=followup.contact(c),
                            note="NEVER FORWARD",
                            due=f"{when.date()} 13:15",
                            lead=30,
                        )
                        agenda = [
                            followup.save(
                                db,
                                when,
                                step="面试",
                                relayed=True,
                                reply_uid=uid,
                                **fields,
                            ),
                            followup.save(db, when, step="补交材料", **fields),
                        ]
                        cancel = followup.save(db, when, step="确认时间", **fields)
                        followup.finish(db, followup.get(db, cancel), when)
                    if minute == 885 and agenda:
                        assert n in reminders
                        for task_id in agenda:
                            row = followup.get(db, task_id)
                            assert row["notice"] == followup.NOTIFIED
                            followup.finish(db, row, when)
                        agenda = []
                        if n % 2 == 0:
                            outcomes.record(
                                db,
                                expected_match,
                                "参加面试",
                                when.date().isoformat(),
                                when,
                            )
                            interviews.add(expected_match)
                            if n % 6 == 0:
                                outcomes.record(
                                    db,
                                    expected_match,
                                    "获得录用",
                                    when.date().isoformat(),
                                    when,
                                )
                                offers.add(expected_match)
                    if minute == 12 * 60 + 20 and n % 7 == 0:
                        with tempfile.TemporaryDirectory(dir=empty) as m:
                            target = Path(m) / "self.fjd"
                            recovery = transfer.export(db, target)
                            dest = Path(m) / "recovery"
                            state = transfer.restore(root, target, recovery, dest)
                            assert (
                                state["jobs"]
                                == db.q("select count(*) from jobs").fetchone()[0]
                            )
                            assert not (dest / "运行记录/本机授权.bin").exists()
                            assert not desk.config(dest)["自动投递"]
                            with closing(desk.Desk(dest)) as restored:
                                for task_id in agenda:
                                    item = followup.get(restored, task_id)
                                    assert (
                                        item["notice"] == followup.LOCAL
                                        and not item["receiver"]
                                    )
                                for table in ("progress_events", "hand_dates"):
                                    rows = "select * from " + table + " order by 1"
                                    assert list(db.q(rows)) == list(restored.q(rows))
                                assert [
                                    tuple(r)
                                    for r in db.q(
                                        "select * from reply_meta order by uid"
                                    )
                                ] == [
                                    tuple(r)
                                    for r in restored.q(
                                        "select * from reply_meta order by uid"
                                    )
                                ]
                            backups += 1
                    if (n, minute) in imap_outages:
                        db.value("scan", (when - timedelta(minutes=15)).timestamp())
                        db.value("attempt", (when - timedelta(minutes=15)).timestamp())
                    before = len(store.letters)
                    check = db.value("scan")
                    try:
                        if (n, minute) in imap_outages:
                            with patch(
                                "post.imap",
                                side_effect=TimeoutError("local IMAP offline"),
                            ):
                                db.run()
                        elif fault[0]:
                            with patch.object(
                                smtplib.SMTP, "send_message", break_after_accept
                            ):
                                db.run()
                        else:
                            db.run()
                    except ConnectionResetError:
                        row = db.q("select * from jobs where state='待核实'").fetchone()
                        assert row and db.pause.exists()
                        outstanding = (row["mid"], row["id"])
                    except TimeoutError:
                        assert (n, minute) in imap_outages
                        assert before == len(store.letters)
                        errors += 1
                    if db.value("scan") != check:
                        scans += 1
                    if any((n, minute - k) in imap_outages for k in range(5)):
                        assert db.scan_incomplete(), (n, minute)
                    if (n, minute - 5) in imap_outages:
                        assert not db.scan_incomplete()
                    for m in store.letters[before:]:
                        addr = str(m["To"])
                        if addr == c["接收通知"]:
                            assert not list(m.iter_attachments())
                            assert "NEVER FORWARD" not in m.get_content()
                            if "日报" in str(m["Subject"]):
                                assert n not in digests and minute >= 1050
                                digests.add(n)
                            elif "跟进提醒" in str(m["Subject"]):
                                assert n not in reminders and minute == 765
                                body = m.get_content()
                                assert all(
                                    f"跟进 #{task_id}" in body for task_id in agenda
                                )
                                assert (
                                    "面试" in body
                                    and "补交材料" in body
                                    and "确认时间" not in body
                                )
                                reminders.add(n)
                            else:
                                assert n not in alerts and "面试" in str(m["Subject"])
                                assert f"申请 #{expected_match} " in m.get_content()
                                assert f"来信 {when.date()} 10:10" in m.get_content()
                                alerts[n] = minute
                        else:
                            assert desk.in_window(c, when)
                            assert not any(
                                (n, minute - k) in imap_outages for k in range(5)
                            )
                            assert not db.scan_incomplete()
                            assert addr in all_unique and addr not in apps, (addr, when)
                            assert (
                                next(m.iter_attachments()).get_payload(decode=True)
                                == pdf
                            )
                            assert all(
                                k in m.get_body().get_content()
                                for k in ("大二", "一月中下旬", "2030年毕业", "3~6个月")
                            )
                            apps[addr] = when
                    if minute == 610 and apps:
                        application = next(
                            m
                            for m in reversed(store.letters)
                            if m["To"] != c["接收通知"]
                        )
                        reply = EmailMessage()
                        reply["From"] = "interviewer@company.local"
                        reply["Subject"] = "面试时间确认"
                        reply["Message-ID"] = f"<day-{n}@company.local>"
                        reply["In-Reply-To"] = application["Message-ID"]
                        expected_match = db.q(
                            "select id from jobs where mid=?",
                            (str(application["Message-ID"]),),
                        ).fetchone()[0]
                        reply["Date"] = format_datetime(when)
                        reply.set_content("NEVER FORWARD")
                        imap.data[b"INBOX"] = reply
                    if minute == 1439:
                        assert db.q("pragma integrity_check").fetchone()[0] == "ok"
                        assert (
                            db.q(
                                "select count(*) from jobs where state='待核实'"
                            ).fetchone()[0]
                            == 0
                        )
                        assert (
                            db.q(
                                "select count(*) from jobs where state='排除'"
                            ).fetchone()[0]
                            == n
                        )
                        assert n in digests
                        if apps:
                            assert n in alerts and 610 < alerts[n] <= 630
                            assert n in reminders
                        b = board.snapshot(db, c, when, 30)
                        assert not b.schedule and not b.replies["待办"]
                        summary = outcomes.counts(outcomes.collect(db, b))
                        assert summary["已申请"] == len(apps)
                        assert summary["招聘回信"] == len(matched)
                        assert summary["面试"] == len(interviews)
                        assert summary["录用"] == len(offers)
                        print(
                            "day",
                            n,
                            "steps",
                            step + 1,
                            "elapsed",
                            round(time.monotonic() - start, 1),
                            "applications",
                            len(apps),
                            "alerts",
                            len(alerts),
                            "daily",
                            len(digests),
                            "scan",
                            scans,
                            "imap_timeout",
                            errors,
                            "accepted_disconnect",
                            recovered,
                            "backup",
                            backups,
                            "reminders",
                            len(reminders),
                            "unique_replied",
                            len(matched),
                            "interviews",
                            len(interviews),
                            "offers",
                            len(offers),
                            flush=True,
                        )
            if days == 28:
                assert len(apps) == 88 and len(alerts) == 25 and len(digests) == 28
                assert len(reminders) == 25 and not agenda
                assert recovered == 3 and backups == 4 and errors == 4
                assert all(v.day <= 24 for v in apps.values())
                assert {v.day for v in apps.values()} == {
                    4,
                    5,
                    6,
                    7,
                    8,
                    10,
                    11,
                    12,
                    13,
                    14,
                    15,
                    18,
                    19,
                    20,
                    21,
                    22,
                }
                assert (
                    min(v.minute for v in apps.values() if v.day == 10 and v.hour == 9)
                    == 5
                )
            print(
                "PASS",
                total_ticks,
                "independent restarts",
                round(time.monotonic() - start, 2),
                "seconds",
                flush=True,
            )
        finally:
            desk.BASE = old_base
            o.doCleanups()


if __name__ == "__main__":
    test(int(sys.argv[1]) if len(sys.argv) > 1 else 28)
