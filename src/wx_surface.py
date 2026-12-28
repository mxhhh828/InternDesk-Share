"""Small, bounded read-only protocol to the signed-window adapter.
No pixels, UIA raw nodes or transient URL parameters go to disk.
"""

from __future__ import annotations

import base64
import io
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from wechat_articles import article_url

MESSAGES = {
    "article_wait": "微信加载较慢，请稍后试读已打开的文章。",
    "not_profile": "微信尚未打开该账号的已关注主页。",
    "no_post": "这篇文章暂时无法打开，可在微信中打开原文后试读。",
    "feed_missing": "未定位公众号列表，请在微信聊天列表打开「公众号」后再试。",
    "card_missing": "近期可见列表未见该号的招聘文章。可打开原文后试读。",
    "reading_mismatch": "文章标题、作者或链接无法与卡片核对，请打开原文后试读。",
    "inactive_chat": "打开后的完整群名或群人数无法核实，未读取内容。",
    "scroll_gap": "翻页处未能衔接，已保留读全的招聘，请核对未收录的消息。",
    "too_long": "文章内容较长，请按岗位分段粘贴到微信收件台。",
    "not_listed": "未找到名称完全相同的来源，请从微信复制全名。",
    "search_missing": "暂未定位微信搜索框，请退出弹层回到聊天页。",
    "no_body": "这篇推文只有海报或内容尚未打开，请补清晰截图。",
    "no_document": "微信还未显示可读取的文章。",
    "no_url": "无法核对微信原文链接，请直接补充内容。",
    "ambiguous_document": "阅读器存在多篇活动正文，请只保留一个可见标签页。",
    "not_running": "请在本机打开 Windows 微信并完成登录。",
    "not_found": "找不到微信主窗口，请从托盘打开微信，回到聊天页。",
    "not_reader": "微信暂未打开这篇文章。",
    "untrusted": "暂不能核验微信客户端，请使用官方 Windows 微信。",
    "not_article": "未找到当前公开推文，请打开公众号原文。",
    "bad_url": "不是可核对的公开推文，请用原文补录。",
    "invalid_size": "微信窗口尺寸不支持，请恢复常规大小。",
    "ambiguous": "存在同名结果或多个窗口，请核对名称并只保留一个微信主窗口。",
    "access_denied": "窗口暂不可读，请让微信和投递台以同一用户正常运行。",
    "minimized": "请从托盘还原微信窗口。",
    "blank": "当前窗口没有可读画面，请先还原微信并稍后重试。",
    "capture_failed": "暂时无法读取微信画面，请切回聊天页。",
    "timeout": "微信响应超时，请稍后重试。",
    "changed": "微信窗口发生变化，本次已停止。",
    "stopped": "已停止本次检查。",
    "interrupted": "检测到鼠标、键盘操作或切换了窗口，已暂停检查。",
    "occupied": "电脑正在使用，待空闲后再试。",
    "locked": "电脑处于锁屏或不可交互状态，解锁后再试。",
    "missing": "缺少微信识别组件，请完整解压。",
    "invalid_layout": "没有识别出聊天页，请让微信显示左侧会话栏。",
    "inactive": "微信暂未切到前台，请在本机打开微信聊天页。",
    "partial": "当前页内容不完整，请在微信打开后补录原文或截图。",
    "unavailable": "暂时不能读取这个微信窗口，请稍后重试。",
    "navigation": "微信没有响应翻页，请确认客户端可用。",
    "post_limit": "本次打开的文章数已达上限，剩余文章将在下一轮继续检查。",
    "time_limit": "本轮已达到检查时限，剩余来源留待下次。",
}


class Pause(RuntimeError):
    def __init__(self, code):
        self.code = code if code in MESSAGES else "unavailable"
        super().__init__(MESSAGES[self.code])


def binary():
    p = Path(__file__).resolve().parent
    return (
        p if getattr(sys, "frozen", False) else p.parent / "lab" / "wxnative14"
    ) / "WeChatSurface.exe"


def _cmd(action, win=None, *extra):
    exe = binary()
    if not exe.is_file():
        raise Pause("missing")
    argv = [str(exe), "--" + action]
    if win:
        argv.extend((str(win.hwnd), str(win.pid)))
        argv.extend(str(s) for s in extra)
    try:
        raw = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=9,
            check=False,
            cwd=exe.parent,
        )
        if len(raw.stdout) > 34_000_000:
            raise Pause("unavailable")
        out = json.loads(raw.stdout.decode("utf-8-sig"))
        if type(out) is not dict or type(out.get("ok")) is not bool:
            raise Pause("unavailable")
    except subprocess.TimeoutExpired:
        raise Pause("timeout") from None
    except (OSError, ValueError, UnicodeError):
        raise Pause("unavailable") from None
    if not out["ok"] and action != "status":
        raise Pause(out.get("reason"))
    return out


@dataclass(frozen=True)
class Window:
    kind: str
    hwnd: int
    pid: int
    x: int
    y: int
    width: int
    height: int
    dpi: int
    minimized: bool
    foreground: bool
    native: str

    @property
    def scale(self):
        return self.dpi / 96

    @property
    def identity(self):
        return self.kind, self.hwnd, self.pid

    @property
    def rectangle(self):
        return self.x, self.y, self.width, self.height, self.dpi


def window(kind, item):
    fields = ["hwnd", "pid", "x", "y", "width", "height", "dpi"]
    if (
        not isinstance(item, dict)
        or any(type(item.get(k)) is not int for k in fields)
        or min(item["hwnd"], item["pid"]) <= 0
        or not 48 <= item["dpi"] <= 768
        or not isinstance(item.get("className"), str)
        or any(type(item.get(k)) is not bool for k in ("minimized", "foreground"))
    ):
        raise Pause("unavailable")
    return Window(
        kind,
        *(item[k] for k in fields),
        item["minimized"],
        item["foreground"],
        item["className"],
    )


@dataclass
class Report:
    main: Window | None
    feeds: list[Window]
    readers: list[Window]
    idle: int
    reason: str
    searches: list[Window] = field(default_factory=list)

    def match(self, win, *, allow_move=False):
        for w in [self.main, *self.feeds, *self.readers, *self.searches]:
            if w and w.identity == win.identity:
                if not allow_move and w.rectangle != win.rectangle:
                    raise Pause("changed")
                return w
        raise Pause("changed")


def tray_main():
    """Only an already running, signed and uniquely identified WeChat main."""
    receipt = _cmd("tray")
    win = window("main", receipt.get("main"))
    if receipt.get("reason") != "ok" or win.minimized or win.foreground:
        raise Pause("changed")
    return win


def resume_tray(win, tick):
    if win.kind != "main" or type(tick) is not int or not 0 <= tick <= 0xFFFFFFFF:
        raise Pause("changed")
    result = _cmd("resume-tray", win, tick)
    if result.get("hwnd") != win.hwnd or result.get("pid") != win.pid:
        raise Pause("changed")
    at = result.get("activated")
    if type(at) is not int or not 0 <= at <= 0xFFFFFFFF:
        raise Pause("changed")
    return at


def switch_pane(source, win, tick, author=""):
    """A confirmed chat/reader pair only. No account names in command lines."""
    import hashlib

    if (
        (source.kind, win.kind) not in (("main", "reader"), ("reader", "main"))
        or source.hwnd == win.hwnd
        or not source.foreground
        or source.minimized
        or win.minimized
        or win.foreground
        or type(tick) is not int
        or not 0 <= tick <= 0xFFFFFFFF
        or type(author) is not str
        or (win.kind == "reader") != bool(author)
        or (
            author
            and (
                not author.strip()
                or len(author) > 96
                or "\n" in author
                or "\r" in author
            )
        )
    ):
        raise Pause("changed")
    page = (
        hashlib.sha256(("profile\n" + author).encode()).hexdigest()
        if author
        else "main"
    )
    receipt = _cmd("switch-pane", win, source.hwnd, source.pid, page, tick)
    if receipt.get("hwnd") != win.hwnd or receipt.get("pid") != win.pid:
        raise Pause("changed")
    at, stamp = receipt.get("activated"), receipt.get("observed")
    if any(type(x) is not int or not 0 <= x <= 0xFFFFFFFF for x in (at, stamp)):
        raise Pause("changed")
    if stamp != tick and ((stamp - at) & 0xFFFFFFFF) > 500:
        raise Pause("interrupted")
    return at, stamp


def inspect():
    s = _cmd("status")
    main = window("main", s["main"]) if s.get("main") else None
    feeds = [window("feed", x) for x in s.get("feeds", [])[:6]]
    readers = [window("reader", x) for x in s.get("readers", [])[:6]]
    searches = [window("search", x) for x in s.get("searches", [])[:6]]
    return Report(
        main,
        feeds,
        readers,
        int(s.get("idleMs", -1)),
        str(s.get("reason", "unavailable")),
        searches,
    )


def capture(win, mode="frame"):
    from PIL import Image

    if win.minimized:
        raise Pause("minimized")
    if mode not in ("frame", "render", "capture"):
        raise Pause("unavailable")
    result = _cmd(mode, win)
    if (
        result.get("hwnd") != win.hwnd
        or result.get("pid") != win.pid
        or tuple(result.get(k) for k in ("x", "y", "width", "height", "dpi"))
        != win.rectangle
    ):
        raise Pause("changed")
    try:
        data = base64.b64decode(result["png"], validate=True)
        with Image.open(io.BytesIO(data)) as image:
            if (
                image.format != "PNG"
                or image.size != (win.width, win.height)
                or win.width * win.height > 16_777_216
            ):
                raise Pause("invalid_size")
            return image.convert("RGB")
    except (OSError, ValueError, TypeError, KeyError):
        raise Pause("capture_failed") from None


def article(win, *, byline=False):
    if win.kind != "reader" or win.minimized:
        raise Pause("not_reader")
    result = _cmd("byline" if byline else "article", win)
    if result.get("hwnd") != win.hwnd or result.get("pid") != win.pid:
        raise Pause("changed")
    values = {}
    for k, cap in [("title", 220), ("url", 1500), ("author", 96), ("body", 200_000)]:
        value = result.get(k) or ""
        if type(value) is not str or len(value) > cap:
            raise Pause("partial")
        values[k] = value.strip()
    values["url"] = article_url(values["url"])
    if not values["url"]:
        raise Pause("bad_url")
    if not values["title"] or (not byline and len(values["body"]) < 24):
        raise Pause("partial")
    if any(
        re.search(
            r"(?i)(?:^|[?&\s])(?:uin|pass_ticket|sessionid|exportkey|key|appmsg_token|access_token)=",
            t,
        )
        for t in values.values()
    ):
        raise Pause("partial")
    if byline:
        values.pop("body")
    return values


def profile(w):
    if w.kind != "reader" or w.minimized:
        raise Pause("not_profile")
    result = _cmd("profile", w)
    if result.get("hwnd") != w.hwnd or result.get("pid") != w.pid:
        raise Pause("changed")
    author = result.get("author")
    items = result.get("items")
    if (
        not isinstance(author, str)
        or not author
        or len(author) > 96
        or not isinstance(items, list)
    ):
        raise Pause("not_profile")
    posts = []
    for item in items[:55]:
        if not isinstance(item, dict):
            continue
        title, when, token = (item.get(x, "") for x in ("title", "when", "token"))
        if not all(isinstance(t, str) for t in (title, when, token)):
            continue
        if (
            not 2 < len(title) <= 220
            or len(when) > 48
            or not re.fullmatch(r"[0-9a-fA-F]{64}", token)
        ):
            continue
        if re.search(
            r"[@\x00-\x1f\x7f]|(?:https?:|key=|token=|pass_ticket=)", title, re.I
        ):
            continue
        posts.append(dict(title=title, when=when, token=token))
    return author, posts


def select_post(w, token, tick):
    if (
        w.kind != "reader"
        or type(tick) is not int
        or not 0 <= tick <= 0xFFFFFFFF
        or not re.fullmatch(r"[0-9a-fA-F]{64}", token)
    ):
        raise Pause("not_profile")
    result = _cmd("select-post", w, token, tick)
    if result.get("hwnd") != w.hwnd or result.get("pid") != w.pid:
        raise Pause("changed")

    return _tab_receipt(result.get("before"))


def _tab_receipt(value):
    return (
        value if isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) else ""
    )


def tab_marker(w):
    if w.kind != "reader" or w.minimized:
        return ""
    result = _cmd("tabs", w)
    if result.get("hwnd") != w.hwnd or result.get("pid") != w.pid:
        raise Pause("changed")
    return _tab_receipt(result.get("before"))


def return_tab(w, marker, tick, name, url=""):
    """Only the verified new page in a previously nonempty browser."""
    import hashlib

    if (
        w.kind != "reader"
        or w.minimized
        or type(tick) is not int
        or not 0 <= tick <= 0xFFFFFFFF
        or not _tab_receipt(marker)
        or not name
        or not isinstance(name, str)
        or "\n" in name
        or (url and (article_url(url) != url or "\n" in url))
    ):
        raise Pause("no_post")
    kind = "post" if url else "profile"
    key = hashlib.sha256(
        (kind + "\n" + (url + "\n" if url else "") + name).encode()
    ).hexdigest()
    v = _cmd("return-" + kind, w, marker, key, tick)
    if v.get("hwnd") != w.hwnd or v.get("pid") != w.pid:
        raise Pause("changed")
