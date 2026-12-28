"""Run a bounded, voluntary local inspection of Windows Weixin.

The application has no access to the Weixin database. A frame is admitted
only after validation of the native window and the complete conversation
name from that same frame. Long messages can bridge verified overlaps only.
"""

from __future__ import annotations

import hashlib
import re
import time
import wx_lens as lens
import wx_nav as nav
import wx_surface as surface
import wx_watch as watch
from wx_surface import Pause


# A source failure never turns a missed page into a successful check. Changes
# of input, window ownership or desktop stop the *whole* run.
LOCAL_FAILURES = {
    "not_listed",
    "ambiguous",
    "invalid_layout",
    "partial",
    "not_article",
    "no_body",
    "bad_url",
    "reading_mismatch",
    "feed_missing",
    "card_missing",
    "inactive_chat",
    "scroll_gap",
    "blank",
    "no_document",
    "no_url",
    "not_reader",
    "ambiguous_document",
    "invalid_size",
    "too_long",
    "capture_failed",
}
ABORT = {
    "stopped",
    "locked",
    "occupied",
    "interrupted",
    "time_limit",
    "inactive",
    "changed",
    "untrusted",
    "access_denied",
}
MAX_PANELS = 10
MAX_STITCH_PIXELS = 23_000_000
MAX_FEED_PAGES = 9
MAX_READERS = 12
SEARCH_TERMS = ("实习", "招聘", "内推", "投研", "行研")


def frame(w, turn=None):
    if turn:
        turn.guard(w)
    im = surface.capture(w, "capture")
    head = lens.header(im, w.scale, w.kind == "feed")
    if turn:
        turn.guard(w)
    return im, head


def lookup(names, label):
    tag = lens.exact(label)
    return next((n for n in names if tag and lens.exact(n) == tag), "")


def require_group(w, im, head, name):
    if w.kind != "main" or not head.group or not lookup([name], head.group):
        raise Pause("inactive_chat")
    return lens.chat_region(im, head, w.scale)


def open_group(turn, w, name):
    im, head = frame(w, turn)
    if not lookup([name], head.group):
        turn.find(w, head, "group", name)
        for attempt in range(3):
            im, head = frame(w, turn)
            if lookup([name], head.group):
                break
            if attempt < 2:
                time.sleep(0.34)
    crop = require_group(w, im, head, name)
    return head, crop


def current_readers(report, foreground_only=False):
    # First check just the byline. An unrelated article's body is never read.
    readers = [
        r
        for r in report.readers
        if not r.minimized and (not foreground_only or r.foreground)
    ]
    if foreground_only and len(readers) > 1:
        raise Pause("ambiguous_document")
    for r in readers:
        try:
            meta = surface.article(r, byline=True)
        except Pause as err:
            if err.code in ABORT:
                raise
            continue
        if meta.get("author") and lens.RECRUIT.search(meta["title"]):
            yield r, meta


def accepted_article(r, meta):
    val = surface.article(r)
    if any(meta.get(k) != val.get(k) for k in ("title", "author", "url")):
        raise Pause("reading_mismatch")
    return {
        "title": val["title"],
        "body": val["body"],
        "url": val["url"],
        "method": "reader",
    }


def propose(session, report):
    for w in [report.main, *report.feeds]:
        if not w or w.minimized:
            continue
        session.check()
        try:
            im, head = frame(w)
        except Pause as ex:
            if ex.code == "changed":
                raise
            continue
        if head.group and lens.RECRUIT.search(head.group):
            session.suggest("group", head.group)
        if head.feed:
            for card in lens.feed_cards(im, head, w.scale):
                if lens.RECRUIT.search(card.title) or lens.RECRUIT.search(card.name):
                    session.suggest("account", card.name)
    for _, meta in current_readers(report):
        session.suggest("account", meta["author"])


def discover(session, turn, w):
    for i, word in enumerate(SEARCH_TERMS, 1):
        session.stage(f"找招聘源 {i}/{len(SEARCH_TERMS)} · {word}")
        _, head = frame(w, turn)
        items = turn.discover(w, head, word)
        for hit in items:
            session.suggest(hit.label, hit.name)
    if session.items:
        session.extra = f"找到 {len(session.items)} 个候选。请核对全名，勾选后保存。"
    else:
        session.extra = "未找到新的候选。可填写完整名称，或在目标群内检测微信。"


def is_lead(text, c):
    if re.search(r"https://mp\.weixin\.qq\.com/s(?:[/?]|$)", text, re.I):
        return True
    if len(text) < 24 or not lens.RECRUIT.search(text):
        return False
    if not re.search(
        r"[@＠]|招聘|简历|邮箱|发送至|投递|任职要求|应聘|实习生|岗位职责", text
    ):
        return False
    first = text.splitlines()[0]
    return not (
        c.get("排除")
        and re.search(c["排除"], first, re.I)
        and not re.search(r"证券|基金|资管|保险|券商|银行|信托", first)
    )


class Group:
    """Retain only JD entries. The in-memory crop and offset set last one group."""

    def __init__(self, session, w, name):
        self.session = session
        self.w = w
        self.name = name
        self.scanned = set()
        self.messages = 0
        self.previous = False
        self.recent = False
        self.gap = False
        self.limit = False
        self.pages = 0
        self.days = set()
        self.edge = ""
        self.unchanged = False

    def anchor(self, crop):
        # The digest is never used to establish identity, only to avoid
        # re-reading an unchanged bottom screen after full header checks.
        s = self.session
        if crop is None or not hasattr(crop, "tobytes"):
            return False
        h = hashlib.sha256()
        h.update(str((crop.size, crop.mode)).encode())
        h.update(crop.tobytes())
        self.edge = h.hexdigest()
        if s.mode != "auto":
            return False
        prior = watch._get(s.d, watch._key("screen", self.name))
        written = prior.get("time")
        if (
            type(written) not in (int, float)
            or not 0 <= s.clock().timestamp() - written < 18 * 3600
        ):
            return False
        return self.edge == prior.get("hash") and prior.get("version") == s.cfg.get(
            "version"
        )

    def consume(self, crop):
        s = self.session
        k = self.w.scale
        cells = lens.incoming(crop, k)
        for index in reversed(range(len(cells))):
            cell = cells[index]
            if cell.start_cut or cell.end_cut:
                continue
            a, t, b, u = cell.box
            if b - a < k * 80 or u - t < k * 32:
                continue
            offset = (crop.height - u, crop.height - t)
            if offset in self.scanned:
                continue
            self.scanned.add(offset)
            s.check()
            value = lens.body(crop, cell.box, k)
            if not is_lead(value, s.c):
                continue
            when = lens.above_day(
                crop, cell, k, s.clock(), cells[index - 1].box[-1] if index else 0
            )
            if when:
                self.days.add(when)
            out = s.ingest(
                "group",
                self.name,
                single_bubble=True,
                body=value,
                observed=when.isoformat() if when else "",
                method="ocr",
            )
            if out["ids"] or out["links"]:
                self.messages += 1
                if out["duplicate"] and not out["added"]:
                    self.previous = True
                if when and (s.clock().date() - when).days >= 4:
                    self.recent = True
        return cells

    def read(self, crop, turn=None, head=None):
        s = self.session
        w = self.w

        def move(count):
            turn.scroll(w, head, "chat", count)
            frame_im, frame_h = frame(w, turn)
            return require_group(w, frame_im, frame_h, self.name)

        if turn:
            # Start at the latest messages, including on a group left mid-history.
            before = crop
            for _ in range(3):
                crop = move(-14)
                if same_view(before, crop):
                    break
                before = crop
            else:
                self.limit = True
        self.pages = 1
        if turn and not self.limit and self.anchor(crop):
            self.unchanged = True
            return
        cells = self.consume(crop)
        if not turn:
            if any(c.start_cut or c.end_cut for c in cells):
                self.limit = True
            return
        size = max(1, min(4, int(crop.height / (w.scale * 110))))
        total = 0
        for i in range(1, MAX_PANELS):
            # Do not cut off a JD that is still arriving from the top.
            clipped = any(c.start_cut for c in cells)
            if not clipped and ((self.previous and i >= 2) or self.recent):
                break
            if crop.width * (crop.height + w.height) > MAX_STITCH_PIXELS:
                self.limit = True
                break
            s.stage(f"检查群消息 · 第 {i + 1} 屏")
            older = move(size)
            total += size
            joined = lens.stitch(older, crop, w.scale)
            if joined is None:
                # Never infer an offset. A wheel notch can accelerate. Back
                # off once to seek a real overlap, or flag an incomplete read.
                if size > 1:
                    back = max(1, size // 2)
                    older = move(-back)
                    total -= back
                    size = max(1, size - back)
                    joined = lens.stitch(older, crop, w.scale)
                if joined is None:
                    self.gap = True
                    break
            if joined.height == crop.height:
                break
            crop = joined
            self.pages += 1
            cells = self.consume(crop)
            if (
                self.pages >= 6
                and not any(c.start_cut for c in cells)
                and not self.messages
            ):
                break
        else:
            self.limit = True
        if total:
            # Each subsequent move checks the group again. A user interrupt
            # aborts immediately instead of trying to restore a stale target.
            remaining = total + 6
            while remaining:
                chunk = min(remaining, 24)
                move(-chunk)
                remaining -= chunk

    def finish(self):
        row = self.session._row("group", self.name)
        if self.unchanged:
            row["reused"] = True
            old = watch.previous(self.session.d, watch._key("group", self.name))
            warn = bool(old.get("partial")) or old.get("status") == "需核对"
            detail = "最新消息与上次相同，已跳过回翻"
            if warn:
                detail += " · 上次仍有信息需核对"
            self.session.record(
                "group", self.name, "需核对" if warn else "已检查", detail, problem=warn
            )
            return
        status = ""
        problem = False
        parts = [f"近 {self.pages} 屏", f"新增 {row['added']} 份"]
        if row["duplicate"]:
            parts.append(f"已有 {row['duplicate']} 份")
        if row["links"]:
            parts.append(f"链接 {row['links']} 篇")
        if self.gap:
            status = "需核对"
            parts.append("翻页未能衔接，已收录完整信息")
            problem = True
        elif self.limit:
            status = "需核对"
            problem = True
            parts.append("仅覆盖部分消息")
        if row["partial"] and row.get("detail"):
            parts.append(row["detail"].rstrip("。"))
        self.session.record(
            "group", self.name, status, " · ".join(parts), problem=problem
        )
        # Advance only after a normal finish with a real, locally accepted JD.
        # Interrupted, unstitched and empty rounds remain eligible for a retry.
        if self.edge and self.messages and not self.gap and not self.limit:
            s = self.session
            watch._set(
                s.d,
                watch._key("screen", self.name),
                {
                    "hash": self.edge,
                    "time": s.clock().timestamp(),
                    "version": s.cfg.get("version"),
                },
            )


def same_view(a, b):
    from PIL import ImageChops, ImageStat

    if a.size != b.size:
        return False
    return max(ImageStat.Stat(ImageChops.difference(a, b)).mean) < 0.32


def article_key(name, title):
    return hashlib.sha256(
        (lens.exact(name) + "\n" + lens.exact(title)).encode()
    ).hexdigest()


FINANCIAL = re.compile(
    r"金融|行研|投研|证券|研究部|研究所|投资|券商|基金|银行|投行|资管|资产管理|信托|保险|期货|公募|私募|固收|股权|债券|量化|资本|创投|财富管理|REITs?|(?:PE|VC|IPO)\b",
    re.I,
)
POST = re.compile(
    r"实习|招聘|内推|招募|校招|暑期|寒假|日常岗|暑假|研究助理|投研岗|行研岗|intern",
    re.I,
)
PROMO = re.compile(
    r"训练营|付费|抽奖|笔试解析|考研经验|简历模板|培训|面试真题|课程报名|公众号推荐|网课|涨薪|还招人吗|不招实习生|求职辅导|扫码领取"
)


def eligible(title):
    return bool(
        POST.search(title) and FINANCIAL.search(title) and not PROMO.search(title)
    )


def post_day(stamp, session):
    value = lens.message_day(stamp, session.clock())
    return value.isoformat() if value else ""


def post_ok(session, when):
    day = lens.message_day(when, session.clock())
    return not day or (session.clock().date() - day).days <= 4


class Articles:
    """Prefer verified followed profiles. The feed and open reader work as fallbacks."""

    def __init__(self, session, turn=None):
        self.s = session
        self.turn = turn
        self.names = sorted(
            session.cfg["accounts"],
            key=lambda n: watch.previous(session.d, watch._key("account", n)).get(
                "at", ""
            ),
        )
        self.accepted = set()
        self.valid = set()
        self.errors = {}
        self.pending = {}
        self.titles = set()
        self.visits = 0
        self.reused = set()
        self.open_tab = None
        self.open_window = None
        self.new_profile = None

    def save_strip(self, report=None):
        # Never try to manipulate an original page. Record only an opaque
        # fingerprint of the tab identities of a *single* existing reader.
        if not self.turn:
            return None
        if report is None:
            report = surface.inspect()
        if len(report.readers) != 1 or report.readers[0].minimized:
            return None
        w = report.readers[0]
        try:
            marker = surface.tab_marker(w)
        except Pause as err:
            if err.code in ABORT:
                raise
            return None
        if isinstance(marker, str) and marker:
            return w.identity, marker
        return None

    def restore(self, w, receipt, name, url=""):
        if not (
            receipt
            and receipt[0] == w.identity
            and isinstance(receipt[1], str)
            and re.fullmatch("[a-f0-9]{64}", receipt[1])
        ):
            return False
        self.s.check()
        self.turn.guard(w)
        try:
            surface.return_tab(w, receipt[1], self.turn.start, name, url)
        except Pause as err:
            if err.code in ABORT:
                raise
            return False
        time.sleep(0.4)
        self.turn.guard()
        return True

    def remember_problem(self, name, code):
        if code in ABORT:
            raise Pause(code)
        self.errors[name] = code

    def post_key(self, name, title, when):
        return article_key(name, title), post_day(when, self.s) or lens.exact(when)

    def post_problem(self, name, key, code):
        if code in ABORT:
            raise Pause(code)
        self.pending.setdefault(name, {})[key] = code

    def read(self, r, meta, name, when=""):
        self.s.check()
        if self.turn:
            self.turn.guard(r)
        if name not in self.names or not lookup([name], meta["author"]):
            raise Pause("reading_mismatch")
        key = self.post_key(name, meta["title"], when)
        if key in self.titles:
            return
        issue = ""
        try:
            data = accepted_article(r, meta)
        except Pause as err:
            if err.code not in ("no_body", "too_long"):
                raise
            # An image-only document is a reference for manual supplementation,
            # never text invented from the article heading.
            data = dict(
                title=meta["title"],
                body=meta["title"],
                url=meta["url"],
                method="reader",
            )
            issue = err.code
        finally:
            # A failed read must not permit another activation after the
            # original foreground reader was replaced during extraction.
            if self.turn:
                self.turn.guard(r)
        self.s.check()
        out = self.s.ingest("account", name, observed=post_day(when, self.s), **data)
        self.valid.add(name)
        self.accepted.add(name)
        self.titles.add(key)
        if issue or out.get("partial"):
            self.post_problem(name, key, issue or "partial")
        elif out["ids"] or out["links"]:
            # Success on another post (including yesterday's same headline)
            # cannot resolve an earlier failure on this account.
            self.pending.get(name, {}).pop(key, None)
            self.mark(name, meta["title"], when)
        return out

    def mark(self, name, title, when):
        # This bounded cache contains only a fingerprint and time. Repeated
        # titles on a different day can lead to different recruitment rounds.
        key = watch._key("recent", name)
        now = self.s.clock().timestamp()
        cache = watch._get(self.s.d, key)
        tag = article_key(name, title)
        cache[tag] = [now, post_day(when, self.s)]
        stored = {
            k: v
            for k, v in cache.items()
            if isinstance(v, list)
            and len(v) == 2
            and type(v[0]) in (int, float)
            and now - 8 * 86400 < v[0] <= now
            and isinstance(v[1], str)
        }
        watch._set(
            self.s.d,
            key,
            dict(sorted(stored.items(), key=lambda x: x[1][0], reverse=True)[:90]),
        )

    def known(self, name, title, when):
        key = article_key(name, title)
        day = post_day(when, self.s)
        if (key, day or lens.exact(when)) in self.titles:
            return True
        if self.s.mode == "one":
            return False
        recent = watch._get(self.s.d, watch._key("recent", name)).get(key)
        if not (
            isinstance(recent, list)
            and len(recent) == 2
            and type(recent[0]) in (int, float)
        ):
            return False
        if day and recent[1] and recent[1] != day:
            return False
        passed = self.s.clock().timestamp() - recent[0]
        if 0 <= passed < (3 * 86400 if day and recent[1] == day else 3 * 3600):
            self.reused.add(name)
            return True
        return False

    def existing(self, report):
        if not self.names:
            return
        for r, meta in current_readers(report):
            self.s.check()
            name = lookup(self.names, meta["author"])
            if not name:
                continue
            # Full checks start with today's followed-account list, where a
            # repeated headline is tied to a publication day. Never quietly
            # re-import an unrelated older open tab on a scheduled run.
            if self.turn:
                continue
            try:
                self.read(r, meta, name)
            except Pause as err:
                self.remember_problem(name, err.code)

    def opened(self, name, title, when):
        # These belong to this activation only, even if it fails or times out.
        receipt, expected = self.open_tab, self.open_window
        self.open_tab = self.open_window = None
        if name not in self.names:
            raise Pause("changed")
        tag = article_key(name, title)
        deadline = time.monotonic() + 48
        attempt = 0
        while time.monotonic() < deadline:
            attempt += 1
            self.turn.guard()
            if attempt in (4, 10):
                self.s.stage("等待微信加载文章 · 正在核对作者")
            try_at = min(deadline, time.monotonic() + min(2.6, 0.18 + 0.22 * attempt))
            while time.monotonic() < try_at:
                self.turn.guard()
                time.sleep(0.12)
            report = surface.inspect()
            active = [w for w in report.readers if w.foreground and not w.minimized]
            if len(active) > 1:
                raise Pause("ambiguous_document")
            if active:
                candidate = active[0]
                if receipt and receipt[0] != candidate.identity:
                    raise Pause("changed")
                if expected and (
                    candidate.identity != expected.identity
                    or candidate.native != expected.native
                    or (
                        not expected.minimized
                        and candidate.rectangle != expected.rectangle
                    )
                ):
                    raise Pause("changed")
                self.turn.guard(candidate)
                expected = candidate
            elif expected and expected.foreground:
                raise Pause("inactive")
            for win, meta in current_readers(report, foreground_only=True):
                self.turn.guard(win)
                if meta["author"] and article_key(meta["author"], meta["title"]) == tag:
                    result = self.read(win, meta, name, when)
                    if result:
                        self.restore(win, receipt, meta["author"], meta["url"])
                    return result
        raise Pause("article_wait")

    def find_profile(self, name, restore=False):
        self.turn.guard()
        report = surface.inspect()
        for w in report.readers:
            if w.minimized or (not w.foreground and not restore):
                continue
            try:
                author, items = surface.profile(w)
            except Pause as err:
                if err.code in ABORT:
                    raise
                continue
            if lookup([name], author):
                if not w.foreground:
                    w = self.turn.focus(w, profile_name=name)
                self.turn.guard(w)
                return w, items
        return None

    def show_profile(self, w, name):
        try:
            info = self.find_profile(name, restore=True)
        except Pause as err:
            # A background reader may refuse activation. Only if the exact
            # client chat is still active, follow its ordinary profile route.
            if err.code != "inactive":
                raise
            state = surface.inspect()
            current = state.match(w, allow_move=w.minimized)
            if (
                state.searches
                or len(state.readers) != 1
                or current.native != w.native
                or current.minimized
                or not current.foreground
            ):
                raise
            self.turn.guard(current)
            info = None
        if info:
            return info
        w = self.turn.focus(w)
        _, head = frame(w, self.turn)
        prior = surface.inspect()
        if len(prior.readers) > 1:
            raise Pause("ambiguous_document")
        before = self.save_strip(prior)
        self.turn.find(w, head, "account", name)
        for i in range(4):
            time.sleep(0.24 * (i + 1))
            info = self.find_profile(name)
            if info:
                if prior.readers and prior.readers[0].identity != info[0].identity:
                    raise Pause("changed")
                if before:
                    self.new_profile = (info[0], before, name)
                return info
        raise Pause("not_profile")

    def account(self, main, name):
        s = self.s
        s.stage("核对已关注的公众号")
        reader, items = self.show_profile(main, name)
        self.valid.add(name)
        if not items:
            raise Pause("not_profile")
        count = 0
        for item in items:
            title, when = item["title"], item["when"]
            key = self.post_key(name, title, when)
            if (
                not eligible(title)
                or not post_ok(s, when)
                or self.known(name, title, when)
            ):
                continue
            if self.visits >= MAX_READERS or count >= 6:
                self.errors[name] = "post_limit"
                break
            if count:
                previous = reader
                reader, latest = self.show_profile(main, name)
                if reader.identity != previous.identity:
                    raise Pause("changed")
                if not any(t == item for t in latest):
                    raise Pause("reading_mismatch")
            self.visits += 1
            count += 1
            s.stage(f"核对招聘原文 · 第 {count} 篇")
            self.turn.guard(reader)
            try:
                marker = self.turn.open_reader(
                    reader,
                    lambda window=reader, token=item["token"]: surface.select_post(
                        window, token, self.turn.start
                    ),
                )
                self.open_tab = (
                    (reader.identity, marker)
                    if isinstance(marker, str) and marker
                    else None
                )
                self.open_window = reader
                self.opened(name, title, when)
            except Pause as err:
                self.post_problem(name, key, err.code)
                # A refused card is local to this post. Reacquire the profile
                # and revalidate the full token before trying the next card.
                if err.code not in ("no_post", "partial", "bad_url", "not_article"):
                    break
        if self.new_profile and name not in self.errors and not self.pending.get(name):
            window, receipt, owner = self.new_profile
            self.new_profile = None
            if owner == name:
                self.restore(window, receipt, name)

    def feed(self, main, names):
        if not names:
            return
        report = surface.inspect()
        if len(report.feeds) > 1:
            raise Pause("ambiguous")
        if report.feeds:
            w = self.turn.focus(report.feeds[0])
        else:
            w = self.turn.enter_feed(
                self.turn.focus(report.match(main, allow_move=True))
            )
        im, h = frame(w, self.turn)
        if not h.feed:
            raise Pause("feed_missing")
        # Scroll to the beginning. No blind clicks on refresh notices.
        self.turn.scroll(w, h, "feed", 21)
        prior = None
        attempted = set()
        for page in range(MAX_FEED_PAGES):
            self.s.stage(f"查看公众号列表 · 第 {page + 1} 屏")
            im, h = frame(w, self.turn)
            if not h.feed:
                raise Pause("feed_missing")
            cards = lens.feed_cards(im, h, w.scale)
            visible = im.crop((h.divider, h.top, im.width, im.height))
            if prior is not None and same_view(prior, visible):
                break
            prior = visible
            for card in cards:
                name = lookup(names, card.name)
                if (
                    not name
                    or not eligible(card.title)
                    or not post_ok(self.s, card.when)
                    or self.visits >= MAX_READERS
                    or card.score < 0.85
                ):
                    continue
                key, stamp = self.post_key(name, card.title, card.when)
                if (key, stamp) in attempted:
                    continue
                attempted.add((key, stamp))
                if self.known(name, card.title, card.when):
                    self.valid.add(name)
                    continue
                check, header = frame(w, self.turn)
                rows = [
                    r
                    for r in lens.feed_cards(check, header, w.scale)
                    if article_key(r.name, r.title) == key
                    and (post_day(r.when, self.s) or lens.exact(r.when)) == stamp
                    and abs(r.y - card.y) < 5 * w.scale
                    and r.score >= 0.85
                ]
                if len(rows) != 1:
                    self.post_problem(name, (key, stamp), "reading_mismatch")
                    continue
                self.visits += 1
                before = surface.inspect()
                if len(before.readers) > 1:
                    raise Pause("ambiguous_document")
                self.open_tab = self.save_strip(before)
                self.open_window = before.readers[0] if before.readers else None
                try:
                    self.turn.feed_item(w, header, rows[0])
                    self.opened(name, card.title, card.when)
                    if self.errors.get(name) in (
                        "not_profile",
                        "not_listed",
                        "no_post",
                        "unavailable",
                    ):
                        self.errors.pop(name, None)
                except Pause as err:
                    self.post_problem(name, (key, stamp), err.code)
                finally:
                    self.open_tab = self.open_window = None
                w = self.turn.focus(w)
            if self.visits >= MAX_READERS:
                break
            if cards and all(not post_ok(self.s, r.when) for r in cards):
                break
            if (
                all(
                    (name in self.accepted or name in self.reused)
                    and not self.pending.get(name)
                    for name in names
                )
                and page >= 1
            ):
                break
            if page + 1 < MAX_FEED_PAGES:
                self.turn.scroll(w, h, "feed", -3)

    def collect(self, main):
        if not self.names:
            return
        fallback = []
        for name in self.names:
            self.s.check()
            try:
                self.account(main, name)
            except Pause as err:
                if err.code == "search_missing":
                    if surface.inspect().searches:
                        raise
                    self.errors[name] = err.code
                else:
                    self.remember_problem(name, err.code)
            pending = self.pending.get(name, {})
            if self.errors.get(name) in ("article_wait", "post_limit") or (
                "article_wait" in pending.values()
            ):
                continue
            if (
                name in self.errors
                or name not in self.valid
                or "no_post" in pending.values()
            ):
                fallback.append(name)
        if fallback:
            try:
                self.feed(main, fallback)
            except Pause as err:
                if err.code in ABORT:
                    raise
                for name in fallback:
                    if name not in self.accepted:
                        self.errors[name] = err.code
        self.finish()

    def finish(self):
        for name in self.names:
            if (
                self.s.mode == "page"
                and name not in self.valid
                and name not in self.errors
            ):
                continue
            pending = self.pending.get(name, {})
            issue = next(iter(pending.values()), self.errors.get(name, ""))
            if name not in self.valid and issue in ("not_profile", "unavailable", ""):
                issue = "card_missing"
            if issue:
                detail = str(Pause(issue))
                if pending:
                    detail = f"{len(pending)} 篇原文需核对。" + detail
                self.s.record("account", name, "需核对", detail, problem=True)
            elif name in self.reused and name not in self.accepted:
                self.s._row("account", name)["reused"] = True
                self.s.record("account", name, "已检查", "近期文章已收录，未重复打开。")
            else:
                self.s.record("account", name)


def page(session, report):
    main = report.main
    if main and not main.minimized:
        im, h = frame(main)
        name = lookup(session.cfg["groups"], h.group)
        if name:
            session.stage("试读当前群消息")
            worker = Group(session, main, name)
            worker.read(require_group(main, im, h, name))
            worker.finish()
    articles = Articles(session)
    articles.existing(report)
    articles.finish()
    if not session.tallies:
        session.extra = " 当前页没有可以核对的名单内群聊或已打开文章，请确认完整名称。"


def collect(session):
    """The only Windows entry point for a live check. This function never sends."""
    if not nav.interactive():
        raise Pause("locked")
    tick = nav.token()
    report = surface.inspect()
    if session.mode == "auto" and report.idle < watch.IDLE_SECONDS * 1000:
        raise Pause("occupied")
    tray = (
        not report.main
        and report.reason == "not_found"
        and session.mode in ("auto", "all", "one")
    )
    if not report.main and not tray:
        raise Pause(report.reason or "not_found")
    if (
        session.mode in ("probe", "page")
        and report.main.minimized
        and not any(not item.minimized for item in [*report.feeds, *report.readers])
    ):
        raise Pause("minimized")
    session.check()
    if session.mode == "probe":
        return propose(session, report)
    if session.mode == "page":
        return page(session, report)
    if report.searches:
        raise Pause("interrupted")
    with nav.Navigation(
        session.fast_cancel,
        idle_seconds=watch.IDLE_SECONDS if session.mode == "auto" else 0,
        stage=session.stage,
    ) as turn:
        if tick != turn.start:
            raise Pause("interrupted")
        if session.mode in ("discover", "all", "one"):
            turn.remember(getattr(session.d, "watch_owner_pid", 0))
        if tray:
            session.stage("从托盘恢复微信")
            report = turn.restore_tray(
                idle_seconds=watch.IDLE_SECONDS if session.mode == "auto" else 0,
                stage=session.stage,
            )
        if session.mode == "discover":
            propose(session, report)
            return discover(session, turn, turn.focus(report.main))
        articles = Articles(session, turn)
        main = report.main
        groups = list(session.cfg["groups"])
        accounts_first = bool(
            groups
            and articles.names
            and watch.previous(session.d, watch._key("account", articles.names[0])).get(
                "at", ""
            )
            < min(
                watch.previous(session.d, watch._key("group", g)).get("at", "")
                for g in groups
            )
        )
        if accounts_first:
            articles.collect(main)
        if groups:
            main = turn.focus(main)
            # Earlier incomplete rounds never starve the rest of a long list.
            groups.sort(
                key=lambda name: watch.previous(
                    session.d, watch._key("group", name)
                ).get("at", "")
            )
            for index, name in enumerate(groups, 1):
                session.stage(f"检查微信群 {index}/{len(groups)}")
                try:
                    head, crop = open_group(turn, main, name)
                    worker = Group(session, main, name)
                    worker.read(crop, turn, head)
                    worker.finish()
                except Pause as err:
                    if err.code not in LOCAL_FAILURES:
                        raise
                    session.record(
                        "group",
                        name,
                        "未找到" if err.code == "not_listed" else "需核对",
                        str(err),
                        problem=True,
                    )
        if not accounts_first:
            articles.collect(main)
