"""Local perception for Weixin desktop. Only previously identified content regions
are passed to the recruitment classifier. These objects are never persisted.
"""

from __future__ import annotations
import re, unicodedata
from dataclasses import dataclass


def exact(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def split_title(txt):
    n = unicodedata.normalize("NFKC", txt).strip()
    m = re.fullmatch(r"(.{2,82}?)\s*\((\d{1,5})\s*人?\)", n)
    if not m or int(m[2]) < 2:
        return ""
    return m[1].strip()


@dataclass(frozen=True)
class Line:
    x: int
    y: int
    right: int
    bottom: int
    text: str
    score: float

    @property
    def cx(self):
        return (self.x + self.right) // 2

    @property
    def cy(self):
        return (self.y + self.bottom) // 2

    @property
    def k(self):
        return exact(self.text)


def read(im, box=None, factor=1.5, minscore=0.50):
    from PIL import Image, ImageOps
    import numpy as np
    import local_ocr

    x, y, w, h = 0, 0, im.width, im.height
    if box:
        x, y, xx, yy = map(int, box)
        x, y = max(0, x), max(0, y)
        w, h = min(im.width, xx) - x, min(im.height, yy) - y
        if min(w, h) < 5:
            return []
        im = im.crop((x, y, x + w, y + h))
    margin = 12
    f = max(0.5, min(factor, 1820 / max(w, h)))
    rgb = im.convert("RGB")
    if f != 1:
        rgb = rgb.resize((round(w * f), round(h * f)), Image.Resampling.LANCZOS)
    grey = np.asarray(rgb.convert("L"))
    if int(grey.max()) - int(grey.min()) < 22:
        return []
    if np.median(grey) < 100:
        rgb = ImageOps.invert(rgb)
    bg = rgb.getpixel((0, 0))
    padded = ImageOps.expand(rgb, border=margin, fill=bg)
    arr = np.ascontiguousarray(np.asarray(padded)[:, :, ::-1])
    with local_ocr._engine_lock:
        predictions, _ = local_ocr.engine()(
            arr, use_cls=False, text_score=min(0.45, minscore)
        )
    out = []
    for pts, t, p in predictions or ():
        if p < minscore or not t.strip():
            continue
        X, Y = zip(*pts)
        l = x + round((min(X) - margin) / f)
        r = x + round((max(X) - margin) / f)
        a = y + round((min(Y) - margin) / f)
        b = y + round((max(Y) - margin) / f)
        out.append(Line(l, a, r, b, t.strip(), round(float(p), 4)))
    return sorted(out, key=lambda z: (z.cy, z.x))


# Coordinates always refer to the window's client pixels. A row title on
# the left is not evidence of a selected conversation on the right.
@dataclass(frozen=True)
class Header:
    divider: int
    top: int
    label: str
    group: str
    feed: bool
    search: bool


def header(im, scale=1.0, standalone=False):
    from wx_surface import Pause
    import numpy as np

    if im.width / scale < (310 if standalone else 560) or im.height / scale < 270:
        raise Pause("invalid_size")
    if standalone:
        x = 0
    else:
        grey = np.asarray(im.convert("L"), dtype="int16")
        a, b = (
            round(scale * 190),
            min(im.width - round(scale * 185), round(scale * 572)),
        )
        if b <= a:
            raise Pause("invalid_layout")
        # A sustained full-height separator, as opposed to a message edge.
        step = max(1, round(scale * 1.5))
        sample = grey[
            round(30 * scale) : im.height - round(13 * scale) : max(1, round(scale)), :
        ]
        v = abs(sample[:, a:b] - sample[:, a - 1 : b - 1])
        wide = abs(sample[:, a + step : b + step] - sample[:, a - step : b - step])
        sc = (v > 2).mean(axis=0) + 0.32 * (wide > 5).mean(axis=0)
        if sc.max() < 0.29:
            raise Pause("invalid_layout")
        x = int(sc.argmax()) + a
    want = min(im.width - 88 * scale, x + scale * 734)
    lines = read(im, (0, scale * 28, want, scale * 79), 2 / scale, 0.58)
    left = any(
        65 * scale < e.x < x and e.cy > 36 * scale and "搜索" in e.k for e in lines
    )
    inside = [
        q
        for q in lines
        if x + 3 * scale < q.x < x + 595 * scale
        and 39 * scale <= q.cy <= 68 * scale
        and q.score >= 0.80
    ]
    inside.sort(key=lambda q: q.x)
    label = ""
    if inside and inside[0].x < x + scale * 34:
        nextpos = inside[0].x
        for line in inside:
            if line.x - nextpos > scale * 12:
                break
            label += line.text
            nextpos = line.right
    return Header(
        x,
        round(scale * 80),
        label,
        split_title(label),
        exact(label) in ("公众号", "订阅号消息"),
        left,
    )


@dataclass(frozen=True)
class Card:
    name: str
    title: str
    when: str
    x: int
    y: int
    score: float


_TIMES = re.compile(
    r"^(?:刚刚|\d{1,2}(?:分钟|小时|天)前|昨[天日]|前天|今天|星期[一二三四五六日天]|周[一二三四五六日天]|\d{1,2}月\d{1,2}日|\d{1,2}[:-]\d{2})(?:\d{1,2}:\d\d)?$"
)
RECRUIT = re.compile(
    r"实习|内推|招聘|招募|投研|行研|研究[所员]|投资银行|券商|基金|资管|分析师|投行|日常岗|金融求职|暑期|暑假|寒假|研究助理|校招|intern",
    re.I,
)


def feed_cards(im, head, scale):
    if not head.feed:
        return []
    # Cover centred and narrow subscription streams. Do not OCR the chat list.
    middle = (im.width + head.divider) / 2
    lines = read(
        im,
        (
            max(head.divider + 5 * scale, middle - 310 * scale),
            head.top,
            min(im.width - 10 * scale, middle + 140 * scale),
            im.height - 3 * scale,
        ),
        1.95 / scale,
        0.56,
    )
    times = [r for r in lines if r.x > middle - scale * 25 and _TIMES.fullmatch(r.k)]
    result = []
    for tm in times:
        left = sorted(
            (
                p
                for p in lines
                if p.score > 0.81
                and abs(p.cy - tm.cy) < scale * 8
                and 2 <= len(p.k) <= 48
                and p.x > middle - 271 * scale
                and p.x < middle - 92 * scale
                and p.right < tm.x + scale
                and "个更新" not in p.k
                and "条更新" not in p.k
            ),
            key=lambda p: p.x,
        )
        if not left:
            continue
        name = left[-1]
        titles = [
            p
            for p in lines
            if p.score > 0.72
            and scale * 14 <= p.cy - tm.cy < scale * 37
            and name.x - 42 * scale <= p.x <= name.x + 8 * scale
            and len(p.k) >= 3
        ]
        if len(titles) != 1:
            continue
        title = titles[0]
        if title.cy < scale * 91 or title.cy > im.height - 15 * scale:
            continue
        # A second line is part of this headline only inside the same card,
        # at the same indent, and with no intervening account/time row.
        extra = [
            p
            for p in lines
            if 14 * scale <= p.cy - title.cy <= 25 * scale
            and abs(p.x - title.x) <= 4 * scale
            and p.score > 0.80
            and not _TIMES.fullmatch(p.k)
            and not any(title.cy < q.cy <= p.cy + 8 * scale for q in times)
        ]
        caption = title.text
        score = min(name.score, title.score)
        if len(extra) == 1 and (
            title.right >= tm.x - 68 * scale or title.right - title.x >= 174 * scale
        ):
            if extra[0].cy >= im.height - 9 * scale:
                continue
            caption += extra[0].text
            score = min(score, extra[0].score)
        if re.search(r"…|\.{3}|[?&]key=|https?://", caption, re.I):
            continue
        result.append(
            Card(
                name.text,
                caption,
                tm.k,
                min(title.cx, title.x + round(60 * scale)),
                title.cy,
                score,
            )
        )
    return result


def chat_region(im, head, scale):
    """Crop above the compose box. Decline to read if no boundary is apparent."""
    import numpy as np
    from wx_surface import Pause

    a = round(max(im.height * 0.34, head.top + scale * 90))
    b = round(im.height - scale * 48)
    left = head.divider + round(22 * scale)
    right = round(im.width - 24 * scale)
    m = np.asarray(im.convert("L"), dtype="int16")
    if a >= b or left >= right:
        raise Pause("invalid_layout")
    region = m[a:b, left:right:3]
    # A 1px light/dark horizontal rim spans the width of the composer.
    edges = (np.abs(np.diff(region, axis=0)) >= 4).mean(axis=1)
    ys = np.flatnonzero(edges > 0.84) + a
    # Avoid avatar / bubble seams. The lower border of a docked editor is
    # outside the inspected area. Its first visible edge is the safe end.
    if len(ys) == 0:
        raise Pause("invalid_layout")
    end = int(ys[0])
    if end - head.top < scale * 90:
        raise Pause("invalid_layout")
    top = head.top
    # Some groups have a pinned announcement above the moving area. Its
    # horizontal divider spans both edges. It must never enter a stitched JD.
    zone = m[head.top + round(scale * 31) : head.top + round(scale * 53), left:right:3]
    if len(zone) > 1:
        cuts = np.flatnonzero((np.abs(np.diff(zone, axis=0)) >= 4).mean(axis=1) > 0.84)
        if len(cuts):
            top = head.top + round(31 * scale) + int(cuts[-1]) + 2
    return im.crop((head.divider, top, im.width - round(scale * 13), end))


def runs(mask, gap=0):
    import numpy as np

    indices = np.flatnonzero(mask)
    if not len(indices):
        return []
    breaks = np.where(np.diff(indices) > 1 + gap)[0]
    return [
        (int(a), int(b) + 1)
        for a, b in zip(indices[np.r_[0, breaks + 1]], indices[np.r_[breaks, -1]])
    ]


@dataclass
class Bubble:
    box: tuple
    start_cut: bool
    end_cut: bool


def incoming(region, scale):
    """Locate the *received* monochrome message bubbles using their left
    gutter. Do not combine the sender, time, system notices or adjacent replies.
    """
    import numpy as np

    if region.width < scale * 160:
        return []
    v = np.asarray(region.convert("L"), dtype="int16")
    k = lambda n: round(n * scale)
    bg = np.median(v[:, k(6) : k(13)], axis=1)
    probe = np.median(v[:, k(74) : k(78)], axis=1)
    mask = (abs(probe - bg) >= 5) & (abs(probe - bg) < 78)
    boxes = []
    for start, end in runs(mask, gap=max(1, k(1))):
        if end - start < k(25):
            continue
        level = np.median(probe[start:end])
        # Only accept rendered message rectangles. A holiday background,
        # running video or centred system text is not a chat bubble.
        if (abs(probe[start:end] - level) < 5).mean() < 0.90:
            continue
        cols = v[start + max(1, k(4)) : end - max(1, k(4)) :]
        ratio = (abs(cols - level) < 4).mean(axis=0)
        endruns = runs(ratio[k(90) :] < 0.15)
        edge = next((a + k(90) for a, b in endruns if b - a >= k(8)), region.width - 1)
        if edge < k(122) or edge >= region.width - k(2):
            continue
        if ratio[k(74) : min(edge, k(84))].max() < 0.93:
            continue
        boxes.append(
            Bubble((k(69), start, edge, end), start < k(3), end > region.height - k(3))
        )
    return boxes


def body(im, box, scale):
    lines = read(im, box, 2.05 / scale, 0.59)
    ordered = []
    for p in lines:
        if ordered and abs(ordered[-1][0] - p.cy) < scale * 6:
            ordered[-1][1].append(p)
        else:
            ordered.append((p.cy, [p]))
    parts = []
    for i, (y, row) in enumerate(ordered):
        value = " ".join(p.text for p in sorted(row, key=lambda z: z.x))
        # A wrapped sentence may end with a single glyph on the next line.
        # Join only within a verified incoming bubble, never across addresses.
        if (
            parts
            and y - ordered[i - 1][0] < scale * 24
            and max(p.right for p in ordered[i - 1][1]) >= box[2] - scale * 27
            and not re.search("[。；;！!：:？?]$", parts[-1])
            and not re.match(r"^(?:[【\[]|[一二三四五0-9][、.）])", value)
            and not any(c in value + parts[-1] for c in "@＠")
        ):
            parts[-1] += value
        else:
            parts.append(value)
    return "\n".join(parts)


def stitch(older, newer, scale):
    """Join overlapping viewports of an already independently verified group.
    Never cross a gap and never use guessed offsets for a repeated page.
    """
    from PIL import Image
    import numpy as np, cv2

    if older.width != newer.width:
        return None
    k = lambda n: round(n * scale)
    cap = min(older.height, newer.height)
    if cap < k(100):
        return None
    w = min(older.width - k(30), k(756))
    lo = k(65)
    if w < lo + k(100):
        return None
    a = np.asarray(older.crop((lo, 0, w, older.height)).convert("L"))
    b = np.asarray(newer.crop((lo, 0, w, cap)).convert("L"))
    if np.mean(cv2.absdiff(a[:cap], b)) < 0.36:
        return newer
    for y in (k(5), k(48), k(87), k(129)):
        h = min(k(68), cap - y - k(4))
        if h < k(22):
            continue
        sample = b[y : y + h]
        if sample.std() < 4.8:
            continue
        result = cv2.matchTemplate(a, sample, cv2.TM_CCOEFF_NORMED).ravel()
        iy = int(np.argmax(result))
        offset = iy - y
        remaining = older.height - offset
        if result[iy] < 0.88 or offset <= 0 or remaining > cap or remaining < k(44):
            continue
        if cv2.absdiff(a[offset:], b[:remaining]).mean() > 3.8:
            continue
        # Disallow matching visually identical repeated lines at different positions.
        if np.count_nonzero(result > 0.91) > max(3, k(2)):
            continue
        joined = Image.new("RGB", (older.width, offset + newer.height))
        joined.paste(older, (0, 0))
        joined.paste(newer, (0, offset))
        return joined
    return None


def message_day(stamp, now):
    """Weixin stamps are China civil time. Do not infer dates from JD text."""
    from datetime import date, timedelta

    t = exact(stamp)
    d = now.date()
    if re.fullmatch(r"刚刚|今天|(?:[01]?\d|2[0-3]):[0-5]\d", t):
        return d
    m = re.fullmatch(r"(\d{1,2})(分钟|小时|天)前", t)
    if m:
        factor = {"分钟": 1, "小时": 60, "天": 1440}[m[2]]
        return (now - timedelta(minutes=int(m[1]) * factor)).date()
    t = re.sub(r"(?:上午|下午|晚上)?(?:[01]?\d|2[0-3]):[0-5]\d$", "", t)
    if t in ("昨天", "昨日", "前天"):
        return d - timedelta(days=2 if t == "前天" else 1)
    if t == "今天":
        return d
    m = re.fullmatch(r"(?:星期|周)([一二三四五六日天])", t)
    if m:
        days = (d.weekday() - min(6, "一二三四五六日天".index(m[1]))) % 7
        return d - timedelta(days=days) if days else None
    m = re.fullmatch(r"(?:(20\d{2})年)?(\d{1,2})月(\d{1,2})日", t)
    if not m:
        m = re.fullmatch(r"(?:(20\d{2})[-/.])?(\d{1,2})[-/.](\d{1,2})", t)
    if m:
        try:
            v = date(int(m[1] or d.year), int(m[2]), int(m[3]))
            if not m[1] and v > d:
                v = v.replace(year=v.year - 1)
            if v <= d:
                return v
        except ValueError:
            pass
    return None


def above_day(crop, cell, k, now, previous=0):
    """Only consider centred system dates in the gap above a left bubble."""
    centre = crop.width / 2 + 6 * k
    top = cell.box[1]
    y = max(0, previous, top - 94 * k)
    if top - y < 32 * k:
        return None
    rows = read(
        crop, (centre - 122 * k, y, centre + 122 * k, top - 11 * k), 2.4 / k, 0.84
    )
    for row in reversed(rows):
        if abs(row.cx - centre) > 13 * k:
            continue
        value = message_day(row.text, now)
        if value:
            return value
    return None


def local_items(im, head, k):
    """Sidebar labels only. No clicking by partial match or by position alone."""
    if head.divider <= 180 * k or not head.search:
        return []
    left = round(66 * k)
    rows = read(
        im, (left, head.top, head.divider - 4 * k, im.height - 5 * k), 1.95 / k, 0.74
    )
    return [
        p
        for p in rows
        if (
            p.x > 86 * k
            and p.x <= 129 * k
            and p.score > 0.89
            and head.top + 8 * k < p.cy < im.height - 12 * k
            and p.bottom - p.y > 9 * k
        )
    ]


def feed_entry(im, head, k):
    rows = local_items(im, head, k)
    hits = [
        r
        for r in rows
        if r.k in ("公众号", "订阅号消息")
        and 110 * k <= r.x <= 127 * k
        and r.cy > head.top + 11 * k
        and any(
            abs(p.y - r.bottom) < 14 * k
            and 8 * k < p.cy - r.cy < 31 * k
            and p is not r
            and abs(p.x - r.x) < 8 * k
            for p in rows
        )
    ]
    if len(hits) > 1:
        from wx_surface import Pause

        raise Pause("ambiguous")
    return hits[0] if hits else None


def folded(im, head, k):
    # The top navigation bar, not a '折叠的聊天' item in the normal chat list.
    if not head.search:
        return False
    labels = read(im, (88 * k, 81 * k, head.divider - 12 * k, 114 * k), 2.4 / k, 0.85)
    return any(88 * k <= p.x < 102 * k and p.k == "折叠的聊天" for p in labels)


def focused_search(im, k, empty=False):
    """Four-sided green search affordance independent of its candidate popup."""
    import numpy as np

    s = lambda x: round(x * k)
    a = np.asarray(im.convert("RGB"), dtype="int16")[s(34) : s(76), s(65) : s(416)]
    if a.size == 0:
        return False
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    green = (g - r > 18) & (g - b > 8)
    rows = np.flatnonzero(green.sum(axis=1) > s(62))
    cols = np.flatnonzero(green.sum(axis=0) > s(9))
    if (
        len(rows) < 2
        or len(cols) < 2
        or rows[-1] - rows[0] < s(19)
        or cols[0] > s(16)
        or cols[-1] - cols[0] < s(66)
    ):
        return False
    if not empty:
        return True
    lines = read(im, (s(75), s(40), s(171), s(70)), 2.5 / k, 0.56)
    return any(re.fullmatch("(?:[oq0〇a]|[⚲🔍])?搜索", v.k) for v in lines)


@dataclass(frozen=True)
class Result:
    label: str
    name: str
    x: int
    y: int
    score: float


def results(rows, scale, including_contacts=False):
    sections = {
        "群聊": "group",
        "公众号": "account",
        "已关注的公众号": "account",
        "联系人": "",
        "最常使用": "recent",
        "常用": "recent",
        "常用联系人": "",
        "最近使用": "recent",
        "群聊成员": "",
        "聊天记录": "",
        "功能": "",
        "小程序": "",
        "常用小程序": "",
        "网络结果": "",
        "文件": "",
        "服务号": "",
        "企业微信联系人": "",
        "搜索结果": "",
        "搜一搜": "",
        "最近在搜": "",
    }
    if including_contacts:
        sections.update(
            {"联系人": "contact", "常用联系人": "contact", "企业微信联系人": "contact"}
        )
    section = ""
    pos = 0
    section_y = 0
    visible = []
    for row in sorted(rows, key=lambda e: (e.cy, e.x)):
        if row.x < scale * 53 and row.k in sections:
            section = sections[row.k] if row.score > 0.8 else ""
            pos = row.x
            section_y = row.cy
            continue
        if row.x < scale * 45 and re.match(r"查看全部|搜索网络|更多|搜一搜", row.k):
            section = ""
            continue
        if row.x < scale * 45 and len(row.k) > 1 and row.score > 0.85:
            section = ""
            continue
        if (
            not section
            or row.score < 0.84
            or not 31 * scale <= row.x - pos < 66 * scale
        ):
            continue
        advance = (row.cy - section_y) / scale
        if advance < 34 or abs((advance - 48 + 32) % 64 - 32) > 15:
            continue
        if re.search(r"…|\.{2,}|包含[:：]|搜一搜", row.k):
            continue
        visible.append(Result(section, row.text, row.cx, row.cy, row.score))
    return visible


def lookup_word(name):
    # Short *search* tokens make long names usable; selection and the
    # subsequently opened header both require the entire approved label.
    stem = re.split(r"[（(【\[|｜]|[^\x20-\uFFFF]", name)[0].strip()
    return (stem if len(stem) > 2 else name.strip())[:13].strip()


def choose_result(rows, scale, kind, name):
    from wx_surface import Pause

    if kind not in ("group", "account"):
        return None
    # A same-named contact or a second group makes a local match ambiguous.
    # Search suggestions / chat snippets never serve as positive evidence.
    hits = [
        v
        for v in results(rows, scale, including_contacts=True)
        if exact(v.name) == exact(name)
    ]
    if len(hits) > 1:
        raise Pause("ambiguous")
    if not hits:
        return None
    item = hits[0]
    if item.label != kind and not (
        item.label == "recent"
        and kind == "group"
        and re.search("群|内推|实习|招聘|分享", name)
    ):
        return None
    return item
