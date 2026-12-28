"""离线界面的数据层。只把页面需要的字段发给本机受限视图，操作只接受显式动作和记录编号。"""

import json
import re
import secrets
from dataclasses import asdict
from urllib.parse import urlsplit

import application_links
import article_flow
import board
import closing_time
import contact_choices
import desk
import import_desk
import jd_changes
import letter_arrival
import letter_size
import letters
import market_jobs
import materials
import post
import public_posts
import public_urls
import review_run
import studio_settings
import studio_terms
import studio_wechat
import wx_watch
import wx_entries
import wx_compare
import triage
import work_flow


def safe(url, c):
    return public_urls.public_link(url) and not public_urls.private_feed(url, c)


def channel_data(ch, c):
    return dict(
        id=ch.uid,
        name=ch.name,
        kind=ch.kind,
        web=ch.web,
        status=ch.status,
        at=ch.at,
        last=ch.success,
        openable=ch.web and ch.kind != "订阅" and safe(ch.url, c),
        errors=ch.errors,
        seen=ch.processed,
        checked=ch.scanned,
        batch=ch.batch,
        total=len(ch.total),
        latest=len(ch.latest) if ch.latest_label != "—" else None,
        references=ch.references,
        added=len(ch.added) if ch.count_label != "—" else None,
        priority=len(ch.priority),
        review=len(ch.check),
        ready=len(ch.ready),
        sent=len(ch.sent),
        attention=ch.attention,
    )


def mask_alias(mail):
    return contact_choices.masked(mail) if mail else ""


def pack(d, c, b, live=None):
    work = work_flow.work_set(d, b)
    work["revisit"] = review_run.revisits(d, b)
    work["groups"] = work_flow.batches(d, b, work["tasks"])
    rows = []
    for j in b.jobs.values():
        rows.append(
            {
                k: j[k]
                for k in (
                    "id",
                    "role",
                    "state",
                    "arrived",
                    "channel",
                    "priority",
                    "teaser",
                    "fromListing",
                    "lane",
                    "due",
                    "sent",
                    "score",
                )
            }
        )
        rows[-1].update(
            duplicate=len(b.contacts.get(j["primary"], ())), url=safe(j["src"], c)
        )
    channel_list = [channel_data(ch, c) for ch in b.channels_for()]
    groups = [list(ids) for ids in b.contacts.values()]
    shortcuts = {
        k: ids
        for k, ids in b.segments.items()
        if ids and not k.startswith("状态/") and k != "全部"
    }
    shortcuts["counted"] = [i for ch in b.channels.values() for i in ch.total]
    shortcuts["last"] = [i for ch in b.channels.values() for i in ch.latest]
    return dict(
        day=b.day,
        pinned=d.q("select count(*) from saved_views where pinned=1").fetchone()[0],
        time=b.time.strftime("%H:%M"),
        weekday="一二三四五六日"[b.time.weekday()],
        days=b.days,
        period=b.title,
        arrival=studio_terms.summary(d, c, b, rows),
        wechat=studio_wechat.summary(d, c, b),
        watch=wx_watch.brief(d, b.time),
        jobs=rows,
        sets=shortcuts,
        work=work,
        channels=channel_list,
        groups=groups,
        companion=[
            name
            for name in studio_settings.COMPANION
            if studio_settings.companion(d, name)
        ],
        sourceCount=len(b.online),
        sourceOk=b.total_ok,
        sourceDisabled=b.disabled,
        issues=b.issues,
        todo=[asdict(x) for x in b.actions],
        trend=b.trend,
        counts={k: len(v) for k, v in b.replies.items()},
        stats=dict(
            ready=b.state,
            next=b.next_window,
            last=b.last_check,
            scan=b.last_scan,
            incomplete=b.incomplete,
            limit=b.quota,
            left=b.left,
            mail=d.secret.is_file(),
            paused=d.pause.exists(),
            sending=c["自动投递"],
            verified=bool(d.value("auth_test")),
            history=bool(d.value("hist") or d.value("history_ack")),
            notify=mask_alias(c["接收通知"]),
            digest=c["助理日报时刻"],
            valid=c["有效至"],
            lookup=c["查信分钟"],
            clock=c["发送时刻"],
            warn=b.warnings,
            interval=c["抓取分钟"],
            events=len(b.schedule),
        ),
        active=live or [],
        focus=resume(d, b),
        round=review_run.get(d, b, work),
        settings=appearance(d),
    )


def resume(d, b):
    try:
        info = json.loads(d.value("studio.resume") or "{}")
        return info if info.get("id") in b.jobs else {}
    except (ValueError, AttributeError, TypeError):
        return {}


def appearance(d):
    return dict(
        theme=d.value("studio.theme") or "solar",
        motion=d.value("studio.motion") != "off",
        alerts=d.value("studio.alerts") != "off",
        zoom=d.value("studio.zoom") or "100",
        split=d.value("studio.split") or "44",
        compact=d.value("studio.compact") == "on",
    )


def full_job(d, c, b, uid):
    j = work_flow.lookup(d, uid)
    ident = b.jobs.get(uid)
    if not ident:
        raise ValueError("岗位刚有更新，请刷新")
    base = work_flow.version(j)
    flag = d.q("select * from job_flags where job_id=?", (uid,)).fetchone()
    cached = work_flow.saved(d, uid)
    related = contact_choices.lookup(d, j["addr"], uid) if j["addr"] else {}
    links = [url for url in triage.links(j["raw"]) if safe(url, c)]
    editions = []
    for ref in application_links.attached(d, j):
        editions.append(
            dict(
                channel=ref["channel"],
                at=ref["at"],
                text=ref["raw"],
                **application_links.excerpt(ref["raw"]),
            )
        )
        for url in [ref["url"], *triage.links(ref["raw"])]:
            if not url or url in links or not safe(url, c):
                continue
            direct = market_jobs.canonical(url)
            if direct and any(market_jobs.canonical(u) == direct for u in links):
                continue
            if len(links) < 12:
                links.append(url)
    try:
        current_profile = d.profile(c)
    except OSError:
        current_profile = ""
    timing = studio_terms.describe(d, c, j, b.time.date())
    return dict(
        id=uid,
        arrival=timing,
        dateAdjustment=letter_arrival.plan(
            c,
            json.loads(cached["content"])
            if cached and cached["base"] == base and j["state"] in work_flow.MUTABLE
            else j,
            b.time.date(),
            timing,
        )
        if j["state"] in studio_terms.SCOPE
        else {},
        role=j["role"],
        teaser=ident["teaser"],
        raw=j["raw"],
        state=j["state"],
        lane=ident["lane"],
        due=ident["due"],
        profile=current_profile,
        changedProfile=not current_profile or j["profile"] != current_profile,
        perWeek=c["每周"],
        city=c["城市"],
        fixed=[c[k] for k in ("年级", "毕业", "到岗", "时长")],
        channel=b.channels[ident["channel"]].name,
        source=j["src"] if safe(j["src"], c) else "",
        referenced=article_flow.related(d, c, j),
        wxOrigins=[
            {**r, "url": r["url"] if safe(r["url"], c) else ""}
            for r in wx_entries.traces(d, uid)
        ],
        wxSimilar=wx_compare.compare(d, j, b.time.date()),
        editions=editions,
        original=application_links.excerpt(j["raw"]) if editions else None,
        links=[
            dict(
                url=url,
                host=urlsplit(url).hostname,
                direct=bool(market_jobs.canonical(url)),
            )
            for url in links
        ],
        version=base,
        mail={k: j[k] for k in work_flow.FIELDS},
        manual=bool(j["manual"]),
        note=flag["note"] if flag else "",
        star=bool(flag and flag["star"]),
        later=flag["later"] if flag else "",
        recorded=j["created"],
        cc=desk.carbon_copy(j["raw"]),
        cache=json.loads(cached["content"]) if cached else None,
        cacheAt=cached["updated"] if cached else "",
        stale=bool(cached and cached["base"] != base),
        decision=studio_terms.live_note(j["reason"], timing)
        if j["state"] in studio_terms.SCOPE
        else j["reason"],
        hint=studio_terms.live_note(triage.explain(j, b.time.date()), timing)
        if j["state"] in studio_terms.SCOPE
        else triage.explain(j, b.time.date()),
        warn=contact_choices.note(related) if related else "",
        editable=j["state"] in work_flow.MUTABLE,
        group=list(b.contacts.get(ident["primary"], ())),
        addition=jd_changes.latest(d, j),
        materials=materials.describe(d, j),
        sizeRule=letter_size.parse(j["raw"]),
    )


class Service:
    def __init__(self, d, clock=None, running=None, progress=None):
        self.d = d
        self.clock = clock or desk.now
        self.running = running or (lambda: [])
        self.progress = progress
        self.days = 1
        self.view = None
        self.current = None
        self.authorize = None
        self.group_seen = None
        self.inbox = import_desk.Inbox()
        self.bulk = None
        self.document = None
        self.assistant = None

    def lock_assistant(self):
        if self.assistant:
            self.assistant.lock()

    def refresh(self):
        c = desk.config(self.d.root)
        b = board.snapshot(self.d, c, self.clock(), self.days)
        self.current = c
        self.view = b
        result = pack(self.d, c, b, self.running())
        if self.progress:
            result["scanStep"] = self.progress()
        return result

    def dispatch(self, op, p):
        if not isinstance(p, dict):
            raise ValueError("无法识别此操作")
        if op == "view":
            if p.get("days") in (1, 7, 30):
                self.days = int(p["days"])
            return self.refresh()
        if not self.view:
            raise ValueError("正在打开工作台")
        d = self.d
        c = desk.config(d.root)
        b = self.view
        t = self.clock()
        uid = p.get("id")
        if op == "wx-panel":
            return dict(studio_wechat.panel(d, c), watch=wx_watch.brief(d, t))
        if op == "wx-watch-save":
            wx_watch.save(d, p, t)
            return self.refresh()
        if op == "wx-watch-stop":
            wx_watch.stop(d, t)
            return self.refresh()
        if op == "wx-feed":
            uid = studio_wechat.subscribe(d, c, p)
            return dict(new=uid, snapshot=self.refresh())
        if op == "arrival-adjust":
            row = work_flow.lookup(d, uid, p.get("version"))
            if row["state"] not in work_flow.MUTABLE:
                raise ValueError("请先移回待核对，再更新到岗信息")
            mail = work_flow.values(p["mail"])
            return letter_arrival.plan(
                c, mail, t.date(), studio_terms.describe(d, c, row, t.date())
            )
        if op in ("arrival-set", "arrival-confirm"):
            if op == "arrival-set":
                studio_terms.save(d, c, t, p)
            else:
                studio_terms.decide(d, c, t, p)
            self.authorize = self.group_seen = None
            return self.refresh()
        if op.startswith("ai-"):
            from assistant_service import Assistant, HelpNeeded

            if not self.assistant:
                self.assistant = Assistant(d)
            try:
                return self.assistant.dispatch(op, p, c, t)
            except HelpNeeded:
                raise
            except Exception:
                # Never surface provider, account, form or filesystem values to a log.
                raise ValueError(
                    "助手没有完成操作。请刷新后重试，或复制接入提示词。"
                ) from None
        if op == "job":
            return full_job(d, c, b, uid)
        if op.startswith("doc-"):
            return self.docs(op, p, c, t)
        if op == "jd-preview":
            return jd_changes.preview(d, c, t, p)
        if op in ("jd-amend", "jd-undo"):
            jd_changes.change(d, c, t, p, undo=op == "jd-undo")
            self.authorize = None
            return self.refresh()
        if op == "library" or op.startswith(("class-", "view-")):
            import studio_library

            return studio_library.run(self, op, p, t)
        if op == "requirements":
            import studio_proof

            return studio_proof.inspect(d, c, t, p)
        if op in ("web-form", "web-pdf"):
            import web_material

            return web_material.request(d, c, op, p)
        if op in ("inbox", "alert", "appointment") or op.startswith(
            ("alert-", "appointment-")
        ):
            import studio_follow

            return studio_follow.actions(self, op, p, t, c)
        if op in ("analysis", "result") or op.startswith("result-"):
            import studio_results

            return studio_results.dispatch(self, op, p, t)
        if op.startswith(("writing-", "bulk-")):
            import studio_writing

            return studio_writing.dispatch(self, op, p, t, c)
        if op in ("rules", "rules-update"):
            import studio_routes

            if op == "rules":
                return studio_routes.expose(c)
            studio_routes.update(d, c, p)
            return self.refresh()
        if op == "source-link":
            ch = b.channels.get(uid)
            if not ch or not ch.web or ch.kind == "订阅" or not safe(ch.url, c):
                raise ValueError("这个入口不支持网页跳转")
            return ch.url
        if op == "source-detail":
            return studio_settings.detail(d, c, b, uid, t)
        if op == "extra-link":
            sql = (
                "select target from issues where rowid=?"
                if p.get("kind") == "issue"
                else "select url from articles where rowid=?"
            )
            rec = d.q(sql, (uid,)).fetchone()
            if not rec or not safe(rec[0], c):
                raise ValueError("此项没有可公开跳转的网址")
            return rec[0]
        if op == "source-extra":
            return studio_settings.extras(d, c)
        if op == "source-edit":
            new = studio_settings.source_editor(d, c, p)
            return dict(new=new, snapshot=self.refresh())
        if op == "resolve":
            studio_settings.resolve(d, c, p)
            return self.refresh()
        if op == "settings":
            return studio_settings.load(d, c)
        if op == "configure":
            studio_settings.update(d, c, p)
            return self.refresh()
        if op == "batch":
            return [
                i
                for i, v in b.jobs.items()
                if p["batch"]
                and v["batch"] == p["batch"]
                and v["initial"] not in board.SKIP
                and v["state"] != "重复"
            ]
        if op == "plan-preview":
            import planner

            return planner.preview(d, c, t, p["options"])
        if op == "plan":
            from datetime import timedelta

            import planner

            result = []
            for position, item in enumerate(planner.estimate(d, c, t), 1):
                result.append(
                    dict(
                        **item._asdict()
                        | {
                            "when": item.when.isoformat() if item.when else "",
                            "rank": position,
                        }
                    )
                )
            dates = []
            for ahead in range(15):
                day = (t + timedelta(days=ahead)).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
                valid = day.date().isoformat() <= c["有效至"]
                work = desk.in_window(
                    c,
                    day
                    + timedelta(
                        minutes=min(int(x[:2]) * 60 + int(x[3:]) for x in c["发送时刻"])
                    ),
                )
                dates.append(
                    dict(
                        day=day.date().isoformat(),
                        weekday="一二三四五六日"[day.weekday()],
                        off=not work,
                        override=day.date().isoformat() in c["补班日"],
                        valid=valid,
                    )
                )
            return dict(
                jobs=result,
                summary=planner.summary(d, c, t),
                length=c["窗口分钟"],
                dates=dates,
            )
        if op == "digest":
            return handover(d, c, t)
        if op == "intake-preview":
            return self.inbox.preview(d, c, p)
        if op in ("intake-match", "intake-link", "intake-distinct", "intake-unlink"):
            return self.inbox.revise(d, c, p, op)
        if op == "intake-save":
            items = self.inbox.commit(d, c, p)
            return dict(
                items=items,
                snapshot=self.refresh(),
                web=d.has_articles(),
                wechat=getattr(self.inbox, "wechat", False),
            )
        if op == "intake-cancel":
            self.inbox.batch = None
            return True
        if op == "keywords":
            needle = str(p.get("query", "")).strip().casefold()
            if not needle or len(needle) > 140:
                return []
            return [
                x["id"]
                for x in d.q(
                    "select id,role,raw,addr,subject,filename,reason,src from jobs"
                )
                if triage.search(x, needle)
            ]
        if op in ("prepare", "commit", "redraft"):
            return self.mail(op, p, t, c)
        if op in ("compare", "group"):
            return self.compare(op, p, t, b)
        if op == "mark":
            work_flow.flag(d, p["ids"], p["action"], t, p.get("note"))
            return self.refresh()
        if op == "scratch":
            return work_flow.scratch(d, uid, p["version"], p.get("mail"), p["at"], t)
        if op == "round":
            return review_run.put(
                d, b, work_flow.work_set(d, b), p.get("run"), undo=p.get("undo")
            )
        if op == "resume":
            if type(uid) is int and uid in b.jobs:
                state = dict(
                    id=uid,
                    scope=str(p.get("scope", ""))[:44],
                    channel=str(p.get("channel", ""))[:140],
                    time=work_flow.stamp(t),
                )
                d.value("studio.resume", json.dumps(state, ensure_ascii=False))
            else:
                d.value("studio.resume", "")
            return True
        if op == "appearance":
            for name, items in (
                ("theme", ("solar", "night", "paper")),
                ("motion", ("on", "off")),
                ("zoom", ("90", "95", "100", "105", "110", "120")),
                ("compact", ("on", "off")),
                ("split", tuple(map(str, range(32, 60)))),
            ):
                if p.get(name) in items:
                    d.value("studio." + name, p[name])
            return appearance(d)
        raise ValueError("不支持此操作")

    def propose_doc(self, p, c, candidate):
        nonce = secrets.token_urlsafe(16)
        self.document = (nonce, candidate)
        row = work_flow.lookup(self.d, p["id"], p["version"])
        return dict(
            nonce=nonce,
            **candidate.show(),
            name=materials.recommended(c, p["kind"], row["role"]),
        )

    def docs(self, op, p, c, t):
        import application_pdf

        d = self.d
        uid = p["id"]
        row = work_flow.lookup(d, uid, p["version"])
        if op == "doc-preview":
            return materials.preview(d, row, p, self.document)
        if op == "doc-english":
            info = self.propose_doc(p, c, materials.companion(d, p, c))
            info["original"] = "英文简历 · 请核对姓名拼音、时间和经历"
            return info
        if op == "doc-draft":
            return application_pdf.proposal(row, work_flow.values(p["mail"]), c)
        if (
            op == "doc-create"
            and p.get("kind") == "letter"
            and isinstance(p.get("text"), str)
        ):
            data = application_pdf.render(c, row["role"], p["text"])
            return self.propose_doc(
                p, c, materials.candidate(d, p, data, "本机生成的求职信.pdf")
            )
        if op == "doc-attach" and self.document and p.get("nonce") == self.document[0]:
            output = materials.modify(d, t, p, self.document[1])
            self.document = None
            self.authorize = None
            return output
        if op == "doc-remove":
            self.authorize = None
            return materials.modify(d, t, p)
        if op == "doc-dismiss":
            if self.document and self.document[0] == p.get("nonce"):
                self.document = None
            return True
        raise ValueError("材料预览已过期，请重新打开。")

    def mail(self, op, p, t, c):
        d = self.d
        uid = p["id"]
        row = work_flow.lookup(d, uid, p["version"])
        action = p.get("target", "")
        if row["state"] == "待发":
            if action != "待勘误" or op != "commit":
                raise ValueError("请先从待发队列取回再修改")
            mail = {k: row[k] for k in work_flow.FIELDS}
        elif row["state"] not in work_flow.MUTABLE:
            raise ValueError("这份申请已锁定，请到原申请核实记录")
        elif op == "redraft":
            updated = desk.source_config(c, row["src"])
            if p.get("flavor") in ("标准", "精简"):
                updated = dict(updated, 信件篇幅=p["flavor"])
            item = desk.analyze(row["raw"], updated, t.date())
            return {k: item[k] for k in work_flow.FIELDS}
        else:
            mail = {k: v.strip() for k, v in work_flow.values(p["mail"]).items()}
        if action not in ("待发", "已手投", "待勘误", "忽略", "备选"):
            raise ValueError("不支持这一处理动作")
        addr = mail["addr"]
        if action == "待发":
            preview = self.screen(row, mail, c, t)
            guard = (uid, p["version"], mail, preview, d.profile(c))
            if op == "prepare":
                nonce = secrets.token_urlsafe(12)
                self.authorize = (nonce, guard, t.timestamp() + 300)
                return dict(**preview, nonce=nonce)
            auth = self.authorize
            self.authorize = None
            if (
                not auth
                or auth[0] != p.get("nonce")
                or auth[1] != guard
                or t.timestamp() > auth[2]
            ):
                raise ValueError("预览已更新，请再核对一次")
            if preview["materialKey"] and p.get("checkedFiles") is not True:
                raise ValueError("请核对本岗位的额外要求和全部附件。")
        if op != "commit":
            raise ValueError("请选择要保存的状态")
        with d.lock():
            if c != desk.config(d.root):
                raise ValueError("个人设置刚有改动，请刷新后核对")
            if action == "待发" and (
                d.profile(c) != guard[-1] or self.screen(row, mail, c, t) != preview
            ):
                raise ValueError("材料或收件人状态已更新，请重新预览")
            d.edit(
                uid,
                addr,
                mail["subject"],
                mail["filename"],
                mail["body"],
                action,
                expected=row,
                cache_key=p.get("at", ""),
                material_key=preview["materialKey"] if action == "待发" else "",
            )
        return self.refresh()

    def screen(self, row, mail, c, t):
        d = self.d
        addr = mail["addr"]
        blocked = application_links.hold(d, row, addr, manual=True)
        if blocked:
            raise ValueError(blocked)
        if not addr:
            raise ValueError("缺少招聘邮箱。需网申的岗位，请从原文进入申请页面。")
        if "待填" in "".join(mail.values()):
            raise ValueError("草稿里还有待填内容，请先补全")
        if c.get("接收通知") and c["接收通知"].lower() in post.recipients(addr):
            raise ValueError("不能向助理邮箱投递")
        cc = desk.carbon_copy(row["raw"])
        pdf = (d.root / "简历.pdf").read_bytes()
        cv, additional = materials.assemble(d, row, pdf, mail["filename"])
        post.compose(
            c,
            addr,
            mail["subject"],
            mail["body"],
            cv,
            mail["filename"],
            paired=True,
            cc=cc,
            extras=additional,
        )
        if "," in addr or cc:
            actual = desk.analyze(row["raw"], c, t.date())
            if set(post.recipients(addr)) != set(post.recipients(actual["addr"])):
                raise ValueError("请按原文核对收件人和抄送")
        test = dict(row)
        test.update(
            mail,
            addr=",".join(post.recipients(addr)),
            manual=1,
            profile=d.profile(c, pdf),
        )
        reason = d.pending_reason(
            c, test, test["profile"], t, closing_time.for_job(row), preparing=True
        )
        if reason:
            raise ValueError(reason)
        contact = contact_choices.lookup(d, addr, row["id"])
        initial = jd_changes.source_text(d, row)
        original = {addr.lower() for addr in re.findall(letters.MAIL, initial)}
        targets = [
            post.valid(a) and a.lower() in original for a in post.recipients(addr)
        ]
        return dict(
            warning="。".join(
                filter(
                    None,
                    [
                        contact_choices.note(contact),
                        wx_compare.tip(wx_compare.compare(d, row, t.date())),
                        public_posts.age_note(row["raw"], t.date(), c["来源有效天数"]),
                    ],
                )
            ),
            queued=contact["待发"],
            materialKey=materials.record(d, row, mail),
            lengthNote=letter_size.note(letter_size.parse(row["raw"]), mail["body"]),
            materials=materials.describe(d, row),
            size=len(cv),
            external=not all(targets),
            changed=addr.casefold() != row["addr"].casefold(),
            live=bool(c["自动投递"] and not d.pause.exists()),
            special=row["state"] in ("排除", "历史群消息"),
            cc=cc,
        )

    def compare(self, op, p, t, b):
        d = self.d
        uid = p["id"]
        j = b.jobs.get(uid)
        if not j or not j["primary"] or j["primary"] not in b.contacts:
            raise ValueError("没有可比较的同邮箱岗位")
        addr = j["primary"]
        ids = b.contacts[addr]
        if op == "compare":
            rows = contact_choices.details(d, addr, ids)
            self.group_seen = (addr, rows)
            return dict(
                addr=addr,
                jobs=[
                    dict(
                        id=i,
                        role=rows[i]["role"],
                        state=rows[i]["state"],
                        reason=rows[i]["reason"],
                        auto=not bool(rows[i]["manual"]),
                        hidden=bool(
                            contact_choices.FOLD.match(rows[i]["reason"] or "")
                        ),
                        star=bool(b.jobs[i]["priority"]),
                        due=b.jobs[i]["due"],
                        editable=rows[i]["state"] in ("待发", "待勘误"),
                        snippet=rows[i]["raw"][:260],
                    )
                    for i in ids
                    if i in rows
                ],
            )
        seen = self.group_seen
        if not seen or seen[0] != addr or set(seen[1]) != set(ids):
            raise ValueError("同组岗位有变化，请重新打开对比")
        self.group_seen = None
        contact_choices.change(d, addr, seen[1], uid, t, p.get("undo") is True)
        return self.refresh()


def nearby_tasks(b):
    """Only share structured information. Never copy free text or email headers into the handoff."""
    from datetime import timedelta

    import followup

    tomorrow = (b.time.date() + timedelta(days=1)).isoformat()
    scheduled = []
    uncertain = 0
    for m in b.schedule.values():
        if m["bucket"] in ("结果待核实", "对象已变更"):
            uncertain += 1
        when = m["due"]
        if when and when[:10] in (b.day, tomorrow) and m["step"] in followup.STEPS:
            # Strictly format the local time, even for records migrated from older releases.
            if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", when):
                continue
            label = ("今天" if when[:10] == b.day else "明天") + " " + when[11:16]
            mark = (
                ("申请 #" + str(int(m["job_id"])))
                if m["job_id"]
                else "跟进 #" + str(int(m["id"]))
            )
            scheduled.append((when, f"{label}  {m['step']} · {mark}"))
    late = sum(m["bucket"] == "已逾期" for m in b.schedule.values())
    pending = sum(m["bucket"] == "时间待定" for m in b.schedule.values())
    notes = []
    if late:
        notes.append(f"{late} 项已过原定时间")
    if pending:
        notes.append(f"{pending} 项时间待定")
    if uncertain:
        notes.append(f"{uncertain} 项提醒需要核实")
    lines = []
    if scheduled:
        lines.append("这两天的安排（北京时间）")
        lines.extend("· " + label for _, label in sorted(scheduled)[:3])
        if len(scheduled) > 3:
            lines.append(f"另有 {len(scheduled) - 3} 项，详见日程。")
    if notes:
        lines.append("跟进中有 " + "，".join(notes) + "。")
    return lines


def handover(d, c, t):
    import daily
    import studio_proof

    b = board.snapshot(d, c, t)
    jobs = b.segments
    work = work_flow.work_set(d, b)
    replies = b.replies
    hand = d.q(
        "select count(*) from jobs j join hand_dates h on h.job_id=j.id where j.state='已手投' and h.day=?",
        (b.day,),
    ).fetchone()[0]
    new = len(jobs["新增"])
    tips = sum(1 for i in jobs["新增"] if b.jobs[i].get("teaser"))
    sent = len(jobs["已投"])
    review = len(work["handled"])
    alerts = len(replies["新增"])
    urgent = len(replies["面试"])
    todo = len(replies["待办"])
    near = len(jobs["临期勘误"])
    fresh = bool(b.last_check and b.last_check[:10] == b.day and not b.incomplete)
    lines = [
        f"{t.month} 月 {t.day} 日实习投递进度",
        (
            f"今天新增 {new - tips} 份 JD 和 {tips} 条公开线索，合计 {len(jobs['优先新增'])} 个优先。"
            if tips
            else f"今天新增 {new} 个岗位，其中 {len(jobs['优先新增'])} 个优先。"
        ),
    ]
    if sent or hand:
        delivered = []
        if sent:
            delivered.append(f"发件服务器已接收 {sent} 份申请")
        if hand:
            delivered.append(f"{hand} 份已登记为手动投递")
        lines.append("，".join(delivered) + "。")
    else:
        lines.append("今天暂未投出。")
    if jobs["待核实"]:
        lines.append(f"另有 {len(jobs['待核实'])} 份结果不明，需要先查已发送。")
    if fresh:
        lines.append(
            f"截至 {b.last_check[11:16]}，今天发现 {alerts} 条邮件线索，当前有 {todo} 条待处理。"
        )
    elif b.incomplete:
        lines.append(f"邮件还在补查，已发现 {todo} 条待办。")
    elif b.last_check:
        stamp = b.last_check[5:16].replace("T", " ").replace("-", "/")
        lines.append(f"上次查信在 {stamp}，今天还没同步，之前有 {todo} 条待办。")
    else:
        lines.append("还没有完成首次查信，回信情况待确认。")
    if urgent:
        lines.append(f"先留意 {urgent} 条面试或进度相关邮件，请到原邮箱核实具体安排。")
    lines.extend(nearby_tasks(b))
    if jobs["待发"]:
        lines.append(
            f"{len(jobs['待发'])} 份在排队。"
            + (
                f"下一窗口是 {b.next_window}。"
                if b.state == "自动投递已开"
                else "当前状态为" + b.state + "。"
            )
        )
    if near:
        lines.append(f"还有 {near} 个临近截止的岗位需要核对。")
    title, body = daily.overview(d, t)
    items = [
        dict(id=i, title=b.jobs[i]["role"], action=st)
        for i, st in work["handled"].items()
        if i in b.jobs
    ]
    return dict(
        short="\n".join(lines),
        gaps=studio_proof.applicant_questions(d, c, b),
        day=b.day,
        time=b.time.strftime("%H:%M"),
        fresh=fresh,
        title=title,
        detail=body,
        hand=hand,
        new=new,
        sent=sent,
        review=review,
        alerts=alerts,
        items=items,
        status=d.value("digest-" + b.day),
        valid=bool(b.last_check),
    )
