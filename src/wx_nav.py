"""Opt-in foreground navigation for a single verified Weixin client.
No clipboard or global keystrokes. Each side effect takes a typed, narrow
path, with the window checked again immediately before navigation.
"""

from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import re, time
import wx_surface as surface
from wx_surface import Pause
import wx_lens as lens

u = C.WinDLL("user32", use_last_error=True)


def api(fn, output, *args):
    m = getattr(u, fn)
    m.argtypes = list(args)
    m.restype = output
    return m


class Last(C.Structure):
    _fields_ = [("size", W.UINT), ("tick", W.DWORD)]


getlast = api("GetLastInputInfo", W.BOOL, C.POINTER(Last))
getfg = api("GetForegroundWindow", W.HWND)
owner = api("GetWindowThreadProcessId", W.DWORD, W.HWND, C.POINTER(W.DWORD))
show = api("ShowWindowAsync", W.BOOL, W.HWND, C.c_int)
foreground = api("SetForegroundWindow", W.BOOL, W.HWND)
root = api("GetAncestor", W.HWND, W.HWND, W.UINT)
rect = api("GetClientRect", W.BOOL, W.HWND, C.POINTER(W.RECT))
origin = api("ClientToScreen", W.BOOL, W.HWND, C.POINTER(W.POINT))
visible = api("IsWindowVisible", W.BOOL, W.HWND)
enabled = api("IsWindowEnabled", W.BOOL, W.HWND)
iconic = api("IsIconic", W.BOOL, W.HWND)
send = api("PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
dpimode = (
    api("SetThreadDpiAwarenessContext", W.HANDLE, W.HANDLE)
    if hasattr(u, "SetThreadDpiAwarenessContext")
    else None
)
desktop = api("OpenInputDesktop", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)
closedesk = api("CloseDesktop", W.BOOL, W.HANDLE)
deskname = api(
    "GetUserObjectInformationW",
    W.BOOL,
    W.HANDLE,
    C.c_int,
    W.LPVOID,
    W.DWORD,
    C.POINTER(W.DWORD),
)
keyboard = api("GetAsyncKeyState", C.c_short, C.c_int)
cursor = api("GetPhysicalCursorPos", W.BOOL, C.POINTER(W.POINT))
uptime = C.WinDLL("kernel32").GetTickCount
uptime.restype = W.DWORD


def pointer():
    xy = W.POINT()
    if not cursor(C.byref(xy)):
        raise Pause("interrupted")
    return xy.x, xy.y


def interactive():
    handle = desktop(0, False, 1)
    if not handle:
        return False
    try:
        n = C.create_unicode_buffer(80)
        z = W.DWORD()
        return bool(
            getfg()
            and deskname(handle, 2, n, C.sizeof(n), C.byref(z))
            and n.value.casefold() == "default"
        )
    finally:
        closedesk(handle)


def token():
    t = Last(C.sizeof(Last), 0)
    if not getlast(C.byref(t)):
        raise Pause("interrupted")
    return t.tick


def pid(h):
    n = W.DWORD()
    return n.value if not h else (owner(h, C.byref(n)) and n.value)


def stable(win):
    h = win.hwnd
    if (
        pid(h) != win.pid
        or root(h, 2) != h
        or not visible(h)
        or not enabled(h)
        or iconic(h)
    ):
        raise Pause("changed")
    rc = W.RECT()
    xy = W.POINT()
    if (
        not rect(h, C.byref(rc))
        or not origin(h, C.byref(xy))
        or (xy.x, xy.y, rc.right, rc.bottom) != win.rectangle[:4]
    ):
        raise Pause("changed")


def _point(x, y):
    return (round(x) & 65535) | ((round(y) & 65535) << 16)


def _send(win, msg, first, second):
    if not send(win.hwnd, msg, first, second):
        raise Pause("navigation")


class Navigation:
    def __init__(self, cancel=lambda: False, *, idle_seconds=0, stage=None):
        self.cancel = cancel
        self.idle_seconds = idle_seconds
        # Allow up to six guarded, idle-only waits in an automatic round.
        # Active navigation still has the original nine-minute budget.
        self.idle_allowance = min(390, 6 * max(0, idle_seconds))
        self.stage = stage
        self.start = None
        self.old = None
        self.until = 0
        self.minimized = {}
        self.from_tray = None
        self.caller = None
        self.active = None

    def __enter__(self):
        if not interactive():
            raise Pause("locked")
        self.old = dpimode(-4) if dpimode else None
        self.start = token()
        self.until = time.monotonic() + 540
        return self

    def remember(self, owner_pid):
        # Only an explicit request from this copy's own visible WebView host
        # may switch back when done. Never activate another app or an idle run.
        if type(owner_pid) is not int or owner_pid <= 0:
            return
        window = getfg()
        if (
            window
            and pid(window) == owner_pid
            and visible(window)
            and not iconic(window)
        ):
            self.caller = (window, owner_pid)

    def __exit__(self, *_):
        try:
            if self.start == token() and interactive():
                if self.caller and self.active:
                    h, own = self.caller
                    fg, proc = self.active
                    if (
                        getfg() == fg
                        and pid(fg) == proc
                        and pid(h) == own
                        and enabled(h)
                        and visible(h)
                        and not iconic(h)
                        and token() == self.start
                    ):
                        foreground(h)
                for w in self.minimized.values():
                    if pid(w.hwnd) == w.pid and not iconic(w.hwnd):
                        show(w.hwnd, 7)
                if self.from_tray:
                    self._minimize_after_tray()
        finally:
            if self.old:
                dpimode(self.old)

    def restore_tray(self, *, idle_seconds=0, stage=None):
        """Ask the running signed client to restore its own hidden main window."""
        self.guard()
        original = surface.tray_main()
        self.guard()
        h = original.hwnd
        if (
            original.kind != "main"
            or pid(h) != original.pid
            or root(h, 2) != h
            or visible(h)
            or iconic(h)
            or not enabled(h)
        ):
            raise Pause("changed")
        self.guard()
        before = pointer()
        activated = surface.resume_tray(original, self.start)
        for _ in range(10):
            time.sleep(0.20)
            if token() != self.start:
                self._settle_activation(
                    original, before, activated, idle_seconds, stage
                )
            self.guard()
            current = surface.inspect()
            if not current.main and current.reason == "not_found":
                continue
            win = current.match(original, allow_move=True)
            if win.minimized or win.native != original.native:
                raise Pause("changed")
            stable(win)
            self.from_tray = win
            self.guard()
            if current.searches:
                raise Pause("interrupted")
            return current
        raise Pause("not_found")

    def _settle_activation(
        self, original, point, activated, idle_seconds, stage, *, receipt=None
    ):
        # Some providers post an input event as they restore a window or pane.
        # During this interval make no input. A scheduled job must see another
        # full idle interval on the exact same signed window before proceeding.
        stamp = token()
        if (
            (receipt is not None and stamp != receipt)
            or ((stamp - activated) & 0xFFFFFFFF) > 1300
            or ((uptime() - stamp) & 0xFFFFFFFF) > 1000
            or pointer() != point
            or not interactive()
        ):
            raise Pause("interrupted")
        win = surface.inspect().match(original, allow_move=receipt is None)
        if not win.foreground or win.native != original.native or win.minimized:
            raise Pause("interrupted")
        label = "微信已恢复" if receipt is None else "已切换微信窗口"
        self._wait_for_quiet(win, stamp, point, idle_seconds, stage, label)

    def _wait_for_quiet(self, win, stamp, point, idle_seconds, stage, label):
        """Confirm a full quiet interval on the very same signed window.

        Providers can generate an input event when they open the reader. A
        short quiet moment alone cannot qualify as renewed automatic idle.
        """
        if time.monotonic() >= self.until:
            raise Pause("time_limit")
        if idle_seconds:
            extra = min(self.idle_allowance, idle_seconds)
            self.idle_allowance -= extra
            self.until += extra
            if stage:
                stage(f"{label} · 等待连续空闲 {idle_seconds} 秒")
        end = time.monotonic() + max(1.5, idle_seconds)
        while time.monotonic() < end:
            if self.cancel():
                raise Pause("stopped")
            if time.monotonic() >= self.until:
                raise Pause("time_limit")
            if not interactive():
                raise Pause("locked")
            if (
                token() != stamp
                or pointer() != point
                or getfg() != win.hwnd
                or any(keyboard(k) & 0x8000 for k in (1, 2, 4, 16, 17, 18))
            ):
                raise Pause("interrupted")
            time.sleep(0.20)
        current = surface.inspect()
        final = current.match(win)
        if (
            current.searches
            or final.native != win.native
            or not final.foreground
            or final.minimized
            or current.idle < idle_seconds * 1000
            or token() != stamp
            or pointer() != point
        ):
            raise Pause("interrupted")
        stable(win)
        self.start = stamp
        self.guard(win)

    def _minimize_after_tray(self):
        # Let the client manage its own tray state. Only minimize our own
        # verified window to the taskbar when the user has not intervened.
        try:
            receipt = self.from_tray
            win = surface.inspect().match(receipt)
            if win.native != receipt.native or win.minimized:
                return
            stable(win)
            if interactive() and token() == self.start:
                show(win.hwnd, 7)
        except Pause:
            pass

    def guard(self, win=None):
        if self.cancel():
            raise Pause("stopped")
        if time.monotonic() >= self.until:
            raise Pause("time_limit")
        if not interactive():
            raise Pause("locked")
        if (
            self.start is None
            or token() != self.start
            or any(keyboard(k) & 0x8000 for k in (1, 2, 4, 16, 17, 18))
        ):
            raise Pause("interrupted")
        if win:
            stable(win)
            f = getfg()
            if f != win.hwnd and not (win.kind == "search" and pid(f) == win.pid):
                raise Pause("inactive")
            if win.kind in ("main", "feed", "reader") and f == win.hwnd:
                self.active = (f, win.pid)

    def open_reader(self, source, operation):
        """Opening the embedded reader produces its own Windows input tick.
        Scope this transition to one validated action. No input is posted
        between the handoff and a fresh independent check of the new page.
        """
        self.guard(source)
        xy = pointer()
        before = uptime()
        result = operation()
        time.sleep(0.32)
        stamp = token()
        if stamp == self.start:
            self.guard()
            return result
        # Never carry a gesture over to another application. Require that the
        # cursor did not move, and that this single event was inside the short
        # launch interval and the signed reader is the new foreground window.
        if (
            pointer() != xy
            or (stamp - before) & 0xFFFFFFFF > 1550
            or (uptime() - stamp) & 0xFFFFFFFF > 1120
            or not interactive()
        ):
            raise Pause("interrupted")
        readers = [
            w for w in surface.inspect().readers if w.foreground and not w.minimized
        ]
        if len(readers) != 1:
            raise Pause("interrupted")
        self._wait_for_quiet(
            readers[0], stamp, xy, self.idle_seconds, self.stage, "公众号阅读器已打开"
        )
        return result

    def _switch_pane(self, w, prior, author):
        # Some client versions keep their own reader in front of the chat.
        # Make one accessibility request, only within the same verified pair.
        self.guard()
        if not prior or getfg() != prior or w.kind not in ("reader", "main"):
            raise Pause("inactive")
        report = surface.inspect()
        if not report.main or len(report.readers) != 1 or report.searches:
            raise Pause("inactive")
        target = report.match(w)
        source = report.main if w.kind == "reader" else report.readers[0]
        if (
            target.native != w.native
            or target.minimized
            or target.foreground
            or not source.foreground
            or source.hwnd != prior
            or source.minimized
        ):
            raise Pause("inactive")
        self.guard(source)
        point = pointer()
        at, stamp = surface.switch_pane(source, target, self.start, author)
        if stamp != self.start:
            self._settle_activation(
                target, point, at, self.idle_seconds, self.stage, receipt=stamp
            )
        self.guard(target)

    def focus(self, w, *, profile_name=""):
        self.guard()
        author = ""
        if pid(w.hwnd) != w.pid:
            raise Pause("changed")
        if w.kind == "reader":
            if not profile_name or w.minimized:
                raise Pause("not_profile")
            author, _ = surface.profile(w)
            if lens.exact(author) != lens.exact(profile_name):
                raise Pause("not_profile")
            self.guard()
        elif w.kind not in ("main", "feed"):
            raise Pause("changed")
        # Do not re-minimize a replacement window in __exit__ if the next
        # check fails. Keep the restore receipt only while identity is proven.
        restored = self.minimized.pop(w.identity, None)
        restore_on_exit = restored is not None or w.minimized
        if restored is not None:
            # Later sources may still hold the original minimized snapshot.
            # Only the first restore is allowed to change the window rectangle.
            if (
                restored.minimized
                or restored.native != w.native
                or (not w.minimized and w.rectangle != restored.rectangle)
                or iconic(w.hwnd)
            ):
                raise Pause("changed")
            current = surface.inspect().match(restored)
        elif w.minimized:
            if not iconic(w.hwnd):
                raise Pause("changed")
            show(w.hwnd, 9)
            time.sleep(0.32)
            current = surface.inspect().match(w, allow_move=True)
        else:
            current = w
        if current.minimized or current.native != w.native:
            raise Pause("changed")
        w = current
        stable(w)
        try:
            before = getfg()
            if before != w.hwnd:
                self.guard()
                foreground(w.hwnd)
                time.sleep(0.24)
                if getfg() != w.hwnd:
                    self._switch_pane(w, before, author)
            self.guard(w)
        except Pause as err:
            # A denied foreground request still leaves a verified restored
            # window. It is safe to return only that window to the taskbar.
            if err.code == "inactive" and restore_on_exit:
                self.minimized[w.identity] = w
            raise
        if restore_on_exit:
            self.minimized[w.identity] = w
        return w

    def _click(self, w, x, y):
        self.guard(w)
        if not 3 < x < w.width - 3 or not 3 < y < w.height - 3:
            raise Pause("invalid_layout")
        value = _point(x, y)
        _send(w, 0x200, 0, value)
        _send(w, 0x201, 1, value)
        _send(w, 0x202, 0, value)

    def feed_item(self, w, head, card):
        k = w.scale
        if (
            w.kind not in ("feed", "main")
            or not head.feed
            or card.x < head.divider + 20 * k
            or card.y < head.top + 10 * k
            or card.y >= w.height - 10 * k
            or not lens.RECRUIT.search(card.title)
            or card.score < 0.82
        ):
            raise Pause("invalid_layout")
        self.open_reader(w, lambda: self._click(w, card.x, card.y))

    def sidebar(self, w, head, line):
        if (
            w.kind != "main"
            or not 88 * w.scale < line.cx < head.divider - 6 * w.scale
            or not head.top + 6 * w.scale < line.cy < w.height - 5 * w.scale
        ):
            raise Pause("invalid_layout")
        self._click(w, line.cx, line.cy)

    def enter_feed(self, w):
        """Reach the built-in subscription list from the main chat sidebar."""
        if w.kind != "main":
            raise Pause("invalid_layout")

        def view():
            self.guard(w)
            image = surface.capture(w, "capture")
            return image, lens.header(image, w.scale)

        im, head = view()
        if head.feed:
            return w
        if lens.folded(im, head, w.scale):
            check, h = view()
            if not lens.folded(check, h, w.scale):
                raise Pause("changed")
            self._click(w, 80 * w.scale, 98 * w.scale)
            time.sleep(0.34)
            im, head = view()
            if lens.folded(im, head, w.scale):
                raise Pause("feed_missing")
        if not head.search:
            raise Pause("feed_missing")
        for n in range(5):
            if n:
                self.scroll(w, head, "side", 16 if n == 1 else -4)
                im, head = view()
            entry = lens.feed_entry(im, head, w.scale)
            if not entry:
                continue
            again, last = view()
            fresh = lens.feed_entry(again, last, w.scale)
            if (
                not fresh
                or fresh.k != entry.k
                or abs(fresh.cy - entry.cy) > 3 * w.scale
            ):
                raise Pause("changed")
            self.sidebar(w, last, fresh)
            time.sleep(0.53)
            status = surface.inspect()
            if len(status.feeds) == 1:
                return self.focus(status.feeds[0])
            im, head = view()
            if head.feed:
                return w
            break
        raise Pause("feed_missing")

    def scroll(self, w, head, zone, steps):
        """Small window-directed wheel notches. Never click a chat message."""
        self.guard(w)
        if not steps or abs(steps) > 30:
            raise Pause("navigation")
        k = w.scale
        y = head.top + (w.height - head.top) * 0.41
        if zone == "side" and w.kind == "main":
            x = (60 * k + head.divider) / 2
        elif zone == "chat" and w.kind == "main" and head.group:
            x = head.divider + (w.width - head.divider) * 0.45
        elif zone == "feed" and w.kind in ("main", "feed") and head.feed:
            x = (head.divider + w.width) * 0.5
        else:
            raise Pause("invalid_layout")
        _send(w, 0x200, 0, _point(x, y))
        for _ in range(abs(steps)):
            self.guard(w)
            _send(
                w,
                0x20A,
                ((120 if steps > 0 else -120) & 65535) << 16,
                _point(w.x + x, w.y + y),
            )
            time.sleep(0.021)
        time.sleep(0.22)

    def open_search(self, w, head):
        # The magnifying glass must have been independently recognised.
        if w.kind != "main" or not head.search or head.divider < 181 * w.scale:
            raise Pause("invalid_layout")
        self._click(w, 109 * w.scale, 55 * w.scale)
        time.sleep(0.25)
        try:
            return self.popup(w)
        except Pause as err:
            if err.code != "search_missing":
                raise
        if not lens.focused_search(surface.capture(w), w.scale, empty=True):
            raise Pause("search_missing")
        # On the folded list Weixin does not show recent searches. Require
        # the observed empty green edit at its exact location instead.
        return None

    def popup(self, w):
        first = None
        for i in range(3):
            self.guard(w)
            status = surface.inspect()
            status.match(w)
            if len(status.searches) != 1:
                raise Pause("search_missing")
            p = status.searches[0]
            if p.pid != w.pid or p.kind != "search":
                raise Pause("search_missing")
            reference = (p.identity, p.rectangle[:3], p.dpi)
            if first is not None and first != reference:
                raise Pause("changed")
            first = reference
            try:
                stable(p)
                return p
            except Pause as err:
                if err.code != "changed" or i == 2:
                    raise
                time.sleep(0.13)

    def dismiss(self, w):
        popup = self.popup(w)
        if not lens.focused_search(surface.capture(w), w.scale):
            raise Pause("search_missing")
        self.guard(w)
        # Suggestions change the popup's height even while OCR runs. Only the
        # same popup directly under the verified search box can be dismissed.
        fresh = self.popup(w)
        if (
            fresh.identity != popup.identity
            or fresh.rectangle[:3] != popup.rectangle[:3]
            or fresh.dpi != popup.dpi
        ):
            raise Pause("changed")
        # A click on the unused title bar dismisses only the client popup.
        self._click(w, 153 * w.scale, 16 * w.scale)
        time.sleep(0.2)

    def query(self, w, popup, word):
        if (
            not word
            or len(word) > 40
            or any(ord(ch) < 32 or ord(ch) > 65535 for ch in word)
            or re.search(
                r"[\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2066-\u2069]", word
            )
        ):
            raise Pause("search_missing")
        if not lens.focused_search(surface.capture(w), w.scale, empty=True):
            raise Pause("search_missing")
        if popup and self.popup(w).identity != popup.identity:
            raise Pause("changed")
        # Only character messages to this signed process while the verified
        # search popup exists. No Return, keyboard shortcut, chat edit or clipboard.
        for ch in word:
            self.guard(w)
            if popup and (not visible(popup.hwnd) or pid(popup.hwnd) != w.pid):
                raise Pause("changed")
            _send(w, 0x102, ord(ch), 1)
        time.sleep(0.5)
        result = self.popup(w)
        if not lens.focused_search(surface.capture(w), w.scale):
            raise Pause("search_missing")
        return result

    def select(self, w, popup, item, kind, name):
        if (
            kind not in ("group", "account")
            or (
                item.label != kind
                and not (
                    kind == "group"
                    and item.label == "recent"
                    and re.search("群|内推|实习|招聘|分享", name)
                )
            )
            or lens.exact(item.name) != lens.exact(name)
            or item.score < 0.88
            or not 28 * popup.scale < item.x < popup.width - 20 * popup.scale
            or not 12 * popup.scale < item.y < popup.height - 6 * popup.scale
        ):
            raise Pause("search_missing")
        self.guard(w)
        if popup.kind != "search" or w.pid != popup.pid:
            raise Pause("changed")
        if kind == "account":
            self.open_reader(w, lambda: self._click(popup, item.x, item.y))
        else:
            self._click(popup, item.x, item.y)
            time.sleep(0.4)

    def reveal(self, w, pane, *, unhighlight=False):
        # When the first result is highlighted it may lose several glyphs
        # to a shortcut icon. Hover elsewhere in the same popup, with no click.
        self.guard(w)
        if pane.kind != "search" or w.pid != pane.pid:
            raise Pause("changed")
        current = self.popup(w)
        # Web suggestions can change the bottom edge of Weixin's popup.
        # Discard the old frame and use only the same owner, origin and DPI.
        if (
            current.identity != pane.identity
            or current.rectangle[:3] != pane.rectangle[:3]
            or current.dpi != pane.dpi
        ):
            raise Pause("changed")
        pane = current
        stable(pane)
        if unhighlight:
            # A highlighted row can lose its group number behind the info
            # button. In the focused search edit only, move the highlight
            # down once. No selection or global keyboard event is emitted.
            if w.kind != "main" or not lens.focused_search(surface.capture(w), w.scale):
                raise Pause("search_missing")
            self.guard(w)
            stable(pane)
            _send(w, 0x100, 0x28, 0x01500001)
            _send(w, 0x101, 0x28, 0xC1500001)
            time.sleep(0.26)
            self.guard(w)
            return pane
        k = pane.scale
        # An actual second result row, away from the active first item.
        # The gap before that row keeps the active ellipsis on some clients.
        # These window-directed moves neither click nor move the real cursor.
        _send(pane, 0x200, 0, _point(10 * k, 14 * k))
        time.sleep(0.05)
        self.guard(w)
        stable(pane)
        _send(
            pane,
            0x200,
            0,
            _point(min(75 * k, pane.width - 10), min(216 * k, pane.height - 18)),
        )
        time.sleep(0.22)
        return pane

    def _find(self, w, head, kind, name, word):
        if kind not in ("group", "account") or not head.search:
            raise Pause("search_missing")
        current = surface.inspect()
        if current.searches:
            raise Pause("interrupted")
        started = False
        try:
            popup = self.open_search(w, head)
            started = True
            pane = self.query(w, popup, word)

            def scan():
                nonlocal pane
                for attempt in range(3):
                    self.guard(w)
                    try:
                        image = surface.capture(pane, "capture")
                        break
                    except Pause as err:
                        if (
                            err.code not in ("changed", "blank", "not_found")
                            or attempt == 2
                        ):
                            raise
                        time.sleep(0.32)
                        current = self.popup(w)
                        if current.identity != pane.identity:
                            raise Pause("changed")
                        pane = current
                rows = lens.read(image, factor=2 / pane.scale)
                return lens.choose_result(rows, pane.scale, kind, name)

            match = scan()
            expanded = not match and len(lens.exact(name)) >= 10
            if expanded:
                pane = self.reveal(w, pane, unhighlight=True)
                match = scan()
            if expanded and not match:
                pane = self.reveal(w, pane)
                match = scan()
            if match is None:
                raise Pause("not_listed")
            # Weixin can reorder results after a delay, particularly when
            # web suggestions arrive. Confirm the exact row in a new frame.
            check = scan()
            if not check and expanded:
                pane = self.reveal(w, pane)
                match = scan()
                if not match:
                    raise Pause("not_listed")
                check = scan()
                if not check:
                    raise Pause("not_listed")
            if (
                not check
                or abs(check.y - match.y) > 4 * pane.scale
                or check.label != match.label
            ):
                raise Pause("changed")
            self.select(w, pane, check, kind, name)
            started = False
        finally:
            if started:
                try:
                    self.dismiss(w)
                except Pause:
                    pass

    def find(self, w, head, kind, name):
        word = lens.lookup_word(name)
        queries = [word]
        if kind == "group":
            tail = re.search(
                r"(?:实习|内推|招聘|交流|信息|分享|求职|投研|行研)(?:群[0-9]{1,5}|[0-9]{1,5}群)$",
                name,
            )
            if tail:
                queries.append(tail.group())
        if "实习" in name:
            queries.append("实习")
        # A different query can surface a clipped/ranked-out result. Never
        # use the query itself to authorise a click; both reads need the full name.
        queries = list(dict.fromkeys(queries))
        for i, query in enumerate(queries):
            try:
                return self._find(w, head, kind, name, query)
            except Pause as err:
                if err.code != "not_listed" or i == len(queries) - 1:
                    raise
            self.guard(w)
            head = lens.header(surface.capture(w, "capture"), w.scale)

    def discover(self, w, head, word):
        """Only identify named local sections. No row activation or online search."""
        if word not in ("实习", "招聘", "内推", "求职", "投研", "行研", "金融"):
            raise Pause("search_missing")
        if surface.inspect().searches:
            raise Pause("interrupted")
        popup = self.open_search(w, head)
        try:
            pane = self.query(w, popup, word)
            for attempt in range(3):
                try:
                    pane = self.reveal(w, pane)
                    image = surface.capture(pane, "capture")
                    break
                except Pause as err:
                    if attempt == 2 or err.code not in (
                        "changed",
                        "blank",
                        "not_found",
                    ):
                        raise
                    time.sleep(0.30)
                    nextpane = self.popup(w)
                    if pane.identity != nextpane.identity:
                        raise Pause("changed")
                    pane = nextpane
            rows = lens.results(lens.read(image, factor=2 / pane.scale), pane.scale)
            self.guard(w)
            items = []
            for r in rows:
                if (
                    r.score < 0.88
                    or word not in lens.exact(r.name)
                    or not lens.RECRUIT.search(r.name)
                ):
                    continue
                if r.label in ("group", "account"):
                    items.append(r)
                elif r.label == "recent" and "群" in lens.exact(r.name):
                    items.append(lens.Result("group", r.name, r.x, r.y, r.score))
            return items
        finally:
            try:
                self.dismiss(w)
            except Pause:
                pass
