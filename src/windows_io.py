import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path


def engine_zh():
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    engine = OcrEngine.try_create_from_language(Language("zh-Hans-CN"))
    if not engine:
        raise ValueError("缺少 Windows 简体中文 OCR 语言包")
    return engine


def line_text(text):
    text = re.sub(r"(?<=[\u4e00-\u9fff]) +(?=[\u4e00-\u9fff])", "", text)
    text = re.sub(r"(?<=[A-Za-z0-9_.+-])\s*[@＠]\s*(?=[a-zA-Z0-9-])", "@", text)
    if "@" in text:
        text = re.sub(r"(?<=[a-zA-Z0-9])\s*[.．]\s*(?=[a-zA-Z])", ".", text)
    return text.strip()


async def recognize_stream(stream, engine, allow_scale=True):
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode,
        BitmapBounds,
        BitmapDecoder,
        BitmapPixelFormat,
        BitmapTransform,
        ColorManagementMode,
        ExifOrientationMode,
    )
    from winrt.windows.media.ocr import OcrEngine

    decoder = await BitmapDecoder.create_async(stream)
    w, h = decoder.oriented_pixel_width, decoder.oriented_pixel_height
    if not w or not h or w * h > 54_000_000 or h > 60000:
        raise ValueError("图片像素过多，请拆分后补充")
    maxdim = OcrEngine.max_image_dimension
    scale = 2 if allow_scale and w < 680 and w * h < 8_000_000 else 1
    W, H = w * scale, h * scale
    if W > min(5200, maxdim):
        raise ValueError("图片过宽，请分栏截取")
    # 每段上下保留重叠区域，用文本行中心决定归属，避免跨段切断邮箱或重复行。
    size = min(3000, maxdim - 240)
    if size <= 0:
        raise ValueError("本机 OCR 不支持这种尺寸")
    rows = []
    for start in range(0, H, size):
        top = max(0, start - 120)
        stop = min(H, start + size + 120)
        transform = BitmapTransform()
        transform.scaled_width = W
        transform.scaled_height = H
        transform.bounds = BitmapBounds(0, top, W, stop - top)
        image = await decoder.get_software_bitmap_transformed_async(
            BitmapPixelFormat.BGRA8,
            BitmapAlphaMode.PREMULTIPLIED,
            transform,
            ExifOrientationMode.RESPECT_EXIF_ORIENTATION,
            ColorManagementMode.DO_NOT_COLOR_MANAGE,
        )
        try:
            result = await engine.recognize_async(image)
            for line in result.lines:
                boxes = [word.bounding_rect for word in line.words]
                if not boxes:
                    continue
                center = (
                    top
                    + (min(b.y for b in boxes) + max(b.y + b.height for b in boxes)) / 2
                )
                if start <= center < start + size:
                    rows.append(line_text(line.text))
        finally:
            image.close()
    return "\n".join(rows)


async def recognize(path):
    from winrt.windows.storage import FileAccessMode, StorageFile

    f = await StorageFile.get_file_from_path_async(str(Path(path).resolve()))
    stream = await f.open_async(FileAccessMode.READ)
    try:
        return await recognize_stream(stream, engine_zh())
    finally:
        stream.close()


def ocr(path):
    try:
        import local_ocr

        text = local_ocr.read(Path(path).read_bytes())
        if text.strip():
            return text
    except (ImportError, OSError, RuntimeError):
        pass
    return asyncio.run(recognize(path))


async def scan_pages(path, indices, recognizer=None):
    """逐页渲染无文本页到内存，保留文字页的原始解析结果。"""
    from winrt.windows.data.pdf import PdfDocument, PdfPageRenderOptions
    from winrt.windows.storage import StorageFile
    from winrt.windows.storage.streams import DataReader, InMemoryRandomAccessStream

    source = await StorageFile.get_file_from_path_async(str(Path(path).resolve()))
    doc = await PdfDocument.load_from_file_async(source)
    if doc.is_password_protected or doc.page_count > 30:
        raise ValueError("扫描件需要未加密且不超过 30 页")
    engine = None if recognizer else engine_zh()
    result = {}
    for index in indices:
        page = doc.get_page(index)
        stream = InMemoryRandomAccessStream()
        try:
            options = PdfPageRenderOptions()
            width, height = page.size.width, page.size.height
            if width < 1 or height < 1:
                raise ValueError("无法识别页面尺寸")
            factor = min(2.4, 1750 / width, 4400 / height)
            options.destination_width = max(1, int(width * factor))
            options.destination_height = max(1, int(height * factor))
            await page.render_to_stream_async(stream, options)
            stream.seek(0)
            if recognizer:
                if not 0 < stream.size < 25_000_000:
                    raise ValueError("页面渲染结果过大")
                size = stream.size
                reader = DataReader(stream.get_input_stream_at(0))
                try:
                    if await reader.load_async(size) != size:
                        raise ValueError("扫描页读取不完整")
                    buf = bytearray(size)
                    reader.read_bytes(buf)
                    result[index] = recognizer(bytes(buf))
                finally:
                    reader.close()
            else:
                result[index] = await recognize_stream(stream, engine, False)
        finally:
            page.close()
            stream.close()
    return result


def pdf_text(path, pages):
    missing = [i for i, text in enumerate(pages) if len(text.strip()) < 15]
    if missing:
        if len(missing) > 10:
            raise ValueError("扫描件一次最多识别 10 页，请拆成小文件")
        try:
            import local_ocr

            extra = asyncio.run(scan_pages(path, missing, local_ocr.read))
        except (ImportError, OSError, RuntimeError):
            extra = asyncio.run(scan_pages(path, missing))
        for i in missing:
            if extra[i].strip():
                pages[i] = extra[i].strip()
    text = "\n".join(pages)
    if len(text.strip()) < 15:
        raise ValueError("PDF 未读到有效文本，请粘贴原文")
    return text


def selected(app, texts, groups):
    """Keep only JD-like text from an exact, operator-approved conversation."""
    if (
        app not in ("微信", "WeChat", "Weixin", "微信电脑版")
        or len(texts) < 2
        or not isinstance(texts[0], str)
        or texts[0].strip() not in groups
        or not all(isinstance(t, str) for t in texts[1:])
    ):
        return
    body = "\n".join(texts[1:]).strip()
    if 9 <= len(body) <= 40000 and re.search(
        r"实习|行研|投研|招聘|研究助理|投递邮箱|投递方式|网申入口|岗位职责|职位描述|简历|内推|招募|暑期生|寒假生|"
        r"mp\.weixin\.qq\.com(?::443)?(?:/s[/?]|%2fs%(?:2f|3f))",
        re.sub(r"[\u200b-\u200d\u2060\ufeff]", "", body),
        re.IGNORECASE,
    ):
        return texts[0].strip(), body


GROUP_ISSUES = {
    "not_open": "未找到同名的微信独立窗口。请单独打开会话，并核对完整窗口名。",
    "minimized": "窗口不可见或已最小化。请恢复窗口后再更新。",
    "name": "请核对完整会话标题，不能选择微信主窗口或订阅号汇总页。",
    "count_changed": "会话标题或人数后缀可能变化。请点「查找微信窗口」重新选择，原授权不会自动变更。",
    "no_text": "没有可读的可见文字。请打开消息列表，或直接粘贴正文、文章链接和截图。",
    "media_only": "只发现无法读取的图片或分享卡片。请复制公众号原文链接，或补充聊天截图。",
    "changed": "读取过程中窗口切换，已忽略本轮结果。",
    "unsupported": "当前会话没有可识别的消息列表。请使用通知、导出目录或补充 JD。",
    "ambiguous": "出现重名窗口或多个消息列表，已跳过本轮采集。",
    "unavailable": "当前窗口暂时无法读取，下一轮会自动重试。",
}


def check_group_names(names):
    if not isinstance(names, list) or len(names) > 12:
        raise ValueError("微信独立窗口名单至多填写 12 个会话名")
    rejected = {
        "微信",
        "微信电脑版",
        "wechat",
        "weixin",
        "文件传输助手",
        "订阅号消息",
        "联系人",
        "通讯录",
        "公众号",
        "服务通知",
        "聊天记录",
        "聊天",
        "会话",
        "订阅号",
        "看一看",
        "朋友圈",
        "小程序",
        "搜一搜",
        "频道",
        "wechat for windows",
        "file transfer",
        "file transfer assistant",
        "subscriptions",
        "official accounts",
        "contacts",
        "chat history",
        "service notifications",
        "chats",
        "moments",
    }
    for n in names:
        core = (
            re.sub(r"\s*(?:\([0-9]{1,5}人?\)|（[0-9]{1,5}人?）)$", "", n).strip()
            if isinstance(n, str)
            else ""
        )
        if (
            not core
            or n.strip() != n
            or re.search(r"[\x00-\x1f\x7f\u0085\u2028-\u202e\u2066-\u2069\ud800-\udfff]", n)
            or len(n.encode("utf-16-le")) > 200
            or core.casefold() in rejected
            or re.fullmatch(
                r"(?:\[[0-9]+(?:条|條)?\]\s*)?(?:微信|WeChat|Weixin)(?:\s+[0-9.]+|\s*[-·]\s*Windows)?",
                core,
                re.IGNORECASE,
            )
        ):
            raise ValueError("请填写微信独立会话的完整标题，不能选择微信主窗口或通讯录")
    if len(names) != len(set(names)):
        raise ValueError("独立窗口名单含有重复项目")


def _window_request(names, *, action=""):
    if action not in ("", "--running", "--discover") or (action and names):
        raise ValueError("无效的微信窗口操作")
    check_group_names(names)
    local = Path(__file__).resolve().parent
    helper = (
        local if getattr(sys, "frozen", False) else local.parent / "lab"
    ) / "GroupsReader.exe"
    if not helper.is_file():
        raise ValueError("缺少微信窗口组件，请完整解压或执行 build_groups.cmd")
    try:
        raw = subprocess.run(
            [str(helper), *([action] if action else [])],
            input=json.dumps(names, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
            shell=False,
            timeout=4 if action == "--running" else 12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if len(raw.stdout) > (64000 if action else 4000000):
            raise ValueError("微信窗口返回量异常，本轮已忽略")
        return json.loads(raw.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError(
            "读取微信窗口超时。请检查微信是否有响应，或改用导出目录。"
        ) from None
    except (
        subprocess.CalledProcessError,
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        RecursionError,
    ):
        raise ValueError(
            "微信窗口组件无法完成检查。请确认当前电脑已运行 Windows 微信。"
        ) from None


def wechat_running():
    """Return process presence only. Does not enumerate titles or messages."""
    reply = _window_request([], action="--running")
    if (
        not isinstance(reply, dict)
        or set(reply) != {"running"}
        or type(reply["running"]) is not bool
    ):
        raise ValueError("无法确认微信是否正在运行")
    return reply["running"]


def discover_groups():
    """An explicit UI action only. Names are candidates, never authorizations."""
    reply = _window_request([], action="--discover")
    counters = ("ambiguous", "unsupported", "minimized", "overflow")
    invalid = "无法确认微信窗口列表，请重新查找或手动填写完整标题"
    if (
        not isinstance(reply, dict)
        or set(reply).difference(("running", "names", *counters))
        or type(reply.get("running")) is not bool
        or not isinstance(reply.get("names"), list)
        or len(reply["names"]) > 64
        or any(
            type(reply.get(k, 0)) is not int or not 0 <= reply.get(k, 0) <= 100000
            for k in counters
        )
        or (
            not reply["running"]
            and (reply["names"] or any(reply.get(k) for k in counters))
        )
    ):
        raise ValueError(invalid)
    names = reply["names"]
    for name in names:
        check_group_names([name])
    if len(names) != len(set(names)):
        raise ValueError(invalid)
    return {
        "running": reply["running"],
        "names": names,
        **{k: reply.get(k, 0) for k in counters},
    }


def visible_groups(names):
    """Read only approved standalone windows. Empty input runs an isolated self-test."""
    rows = _window_request(names)
    invalid = "微信窗口组件返回不完整，本轮采集已忽略"
    if not isinstance(rows, list) or len(rows) != len(names):
        raise ValueError(invalid)
    pairs = []
    status = {}
    for title, row in zip(names, rows):
        if (
            not isinstance(row, dict)
            or row.get("title") != title
            or not isinstance(row.get("status", ""), str)
        ):
            raise ValueError(invalid)
        outcome = row.get("status", "")
        messages = row.get("messages", [])
        if outcome != "ok":
            status[title] = GROUP_ISSUES.get(outcome, GROUP_ISSUES["unavailable"])
            continue
        if not isinstance(messages, list) or len(messages) > 30:
            raise ValueError(invalid)
        status[title] = ""
        for body in messages:
            if not isinstance(body, str) or len(body) > 40000:
                raise ValueError(invalid)
            item = selected("微信", [title, body], names)
            if item and item not in pairs:
                pairs.append(item)
    return pairs, status


async def notices(groups, ask=False):
    from winrt.windows.ui.notifications import NotificationKinds
    from winrt.windows.ui.notifications.management import (
        UserNotificationListener,
        UserNotificationListenerAccessStatus,
    )

    listener = UserNotificationListener.current
    status = (
        await listener.request_access_async() if ask else listener.get_access_status()
    )
    if status != UserNotificationListenerAccessStatus.ALLOWED:
        raise ValueError("通知权限未开启或系统不支持，请改用群聊导出目录")
    if ask:
        return []
    results = []
    for n in await listener.get_notifications_async(NotificationKinds.TOAST):
        app = n.app_info.display_info.display_name
        if app not in ("微信", "WeChat", "Weixin", "微信电脑版"):
            continue
        for b in n.notification.visual.bindings:
            hit = selected(app, [e.text for e in b.get_text_elements()], groups)
            if hit:
                results.append(hit)
    return results
