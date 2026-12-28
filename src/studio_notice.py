"""本机状态栏只使用数量。保留去重游标，重开工作台不会重复弹出相同的事项。"""

import json
from datetime import timedelta

import followup


class DeskAlerts:
    def __init__(self, d):
        self.d = d
        self.badge = None
        self.last_minute = ""
        self.row = 0
        self.prime()

    def prime(self):
        self.row = self.d.q("select coalesce(max(rowid),0) from alerts").fetchone()[0]
        self.last_minute = ""
        self.badge = None

    def read(self, t, force=False):
        d = self.d
        notice = d.value("studio.alerts") != "off"
        tally = d.q("select count(*) from alerts where state<>'已处理'").fetchone()[0]
        todo = d.q("select count(*) from followups where state='进行中'").fetchone()[0]
        paused = d.pause.exists()
        badge = (tally, todo, int(paused))
        if self.badge != badge:
            self.badge = badge
            yield "!badge %d %d %d" % badge
        last = d.q("select coalesce(max(rowid),0) from alerts").fetchone()[0]
        if last > self.row and notice:
            amount = d.q(
                """select count(*) from alerts where rowid>? and rowid<=?
                         and state<>'已处理' and kind<>'自动回复'""",
                (self.row, last),
            ).fetchone()[0]
            if amount:
                yield "!ping reply %d" % amount
                yield dict(event="ping", where="reply", amount=amount)
        self.row = last
        minute = followup.minute(t)
        if not notice or not force and self.last_minute == minute:
            return
        self.last_minute = minute
        through = followup.minute(t + timedelta(days=1))
        after = followup.minute(t - timedelta(minutes=60 * 24))
        rows = d.q(
            """select id,due,lead,state,step from followups where state='进行中'
                  and due>=? and due<=? order by due""",
            (after, through),
        )
        try:
            cached = json.loads(d.value("studio.localpins") or "[]")
            prior = (
                set(x for x in cached if isinstance(x, str))
                if isinstance(cached, list)
                else set()
            )
        except ValueError:
            prior = set()
        seen = set()
        for item in rows:
            try:
                at = followup.parse(item["due"])
                if not at or at - timedelta(minutes=item["lead"]) > followup.local(t):
                    continue
            except (TypeError, ValueError):
                continue
            seen.add(f"{item['id']}/{item['due']}/{item['lead']}/{item['step']}")
        if seen != prior:
            d.value("studio.localpins", json.dumps(sorted(seen), ensure_ascii=False))
        count = len(seen - prior)
        if count:
            yield "!ping agenda %d" % count
            yield dict(event="ping", where="agenda", amount=count)
