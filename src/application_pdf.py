"""单岗独立求职信。使用 Windows 本机字体、嵌入本文的字形，不修改简历。"""

from __future__ import annotations

import io
import os
import re
from pathlib import Path

ENGLISH = "Application — Investment Intern"


def proposal(row, mail, c):
    if "cmventure.net/zh/careers/" in row["src"] and "遨问创投" in row["role"]:
        timing = ""
        if c["年级"] == "大二" and c["毕业"] == "2030年毕业":
            timing = "I am a second-year undergraduate and expect to graduate in 2030. "
        if c["到岗"] == "一月中下旬" and c["时长"] == "3~6个月":
            timing += (
                "I can start in mid-to-late January and stay for three to six months. "
            )
        return (
            "Dear CM Venture team,\n\n"
            "How much of an improvement in input costs reaches customers and how much stays with the producer? I would start by comparing product prices and publicly reported margins, then identify questions to ask customers or suppliers.\n\n"
            "That is what draws me to early-stage investing in industrial technology. Before a company has years of financial statements, I would like to learn how your team assesses whether customers have a good reason to switch to a new material. I am especially curious about how qualification time, yield and the cost of changing a production line affect that decision.\n\n"
            "As an intern, I would be glad to start with a narrow piece of research. I could map suppliers, compare a new process with the one a manufacturer uses today and keep a record of sources and open questions so that the team can follow up in diligence.\n\n"
            + timing
            + "Thank you for considering my application. I would welcome the chance to discuss the research with you.\n\n"
            "Sincerely,\n" + c["姓名"]
        )
    return mail["body"].strip()


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    base = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    regular, bold = "DeskZhRegular", "DeskZhBold"
    if (
        regular not in pdfmetrics.getRegisteredFontNames()
        or bold not in pdfmetrics.getRegisteredFontNames()
    ):
        for name, filename in ((regular, "msyh.ttc"), (bold, "msyhbd.ttc")):
            path = base / filename
            if not path.exists():
                path = base / "simsun.ttc"
            try:
                pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=0))
            except Exception:
                raise ValueError(
                    "缺少可嵌入的中文字体。可以选用自己准备的 PDF 求职信。"
                ) from None
    return regular, bold


def _wrap(line, face, pt, width):
    from reportlab.pdfbase.pdfmetrics import stringWidth

    words = re.findall(r"[a-zA-Z0-9]+(?:['’_.-][a-zA-Z0-9]+)*|[ \t]+|.", line)
    carry = ""
    for part in words:
        if stringWidth(carry + part, face, pt) > width:
            if carry:
                if part in "。，；、！？）》”」,.;:!?":
                    carry += part
                    part = ""
                yield carry.strip()
                carry = ""
            if stringWidth(part, face, pt) > width:
                raise ValueError("有一段网址或连续字符过长，请缩短后再生成")
        carry = (carry + part).lstrip()
    if carry.strip():
        yield carry.strip()


def render(c, role, content):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas

    content = content.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not 30 <= len(content) <= 4200 or "待填" in content:
        raise ValueError("求职信需 30 至 4,200 字，并补齐待填内容。")
    if re.search(r"[\x00-\x08\x0b-\x1f]", content):
        raise ValueError("请移除控制字符再生成求职信。")
    if not c["姓名"] or not c["邮箱"]:
        raise ValueError("请先补齐姓名和邮箱。")
    zh, bold = _fonts()
    en = len(re.findall("[\u4e00-\u9fff]", content)) < 12
    ink = "#162434"
    accent = "#146758"
    dim = "#4E6471"
    width, height = A4
    lm = 56
    area = width - 2 * lm
    face = lambda text: (
        "Helvetica" if en and not re.search(r"[^\x20-\x7e’“”–—]", text) else zh
    )
    stream = io.BytesIO()
    doc = canvas.Canvas(stream, pagesize=A4, pageCompression=1, invariant=True)
    doc.setTitle(("Cover letter" if en else "求职信") + " · " + role)
    doc.setAuthor(c["姓名"])
    doc.setCreator("InternDesk")
    doc.setFillColor(HexColor(accent))
    doc.rect(lm, height - 55, 35, 3.2, stroke=0, fill=1)
    doc.setFillColor(HexColor(ink))
    name = c["姓名"]
    doc.setFont(bold, 20)
    if stringWidth(name, bold, 20) > 190:
        raise ValueError("姓名超出页眉长度，请确认姓名设置。")
    doc.drawString(lm, height - 88, name)
    for i, item in enumerate([c["邮箱"], c["电话"]]):
        font = face(item)
        if stringWidth(item, font, 10.3) > 260:
            raise ValueError("请核对联系方式的长度。")
        doc.setFont(font, 10.3)
        doc.setFillColor(HexColor(dim))
        doc.drawRightString(width - lm, height - 71 - i * 17, item)
    doc.setStrokeColor(HexColor("#CDD6D8"))
    doc.setLineWidth(0.6)
    doc.line(lm, height - 111, width - lm, height - 111)
    doc.setFillColor(HexColor(accent))
    doc.setFont("Helvetica-Bold", 9.6)
    doc.drawString(lm, height - 143, "COVER LETTER")
    doc.setFillColor(HexColor(ink))
    title = (
        "Investment Intern   /   CM Venture Capital"
        if en and "遨问创投" in role
        else role
    )
    font = "Helvetica-Bold" if en and title.isascii() else bold
    head = list(_wrap(title, font, 15.8, area))
    if len(head) > 3:
        raise ValueError("岗位名称过长，可选择现成的求职信 PDF。")
    y = height - 171
    doc.setFont(font, 15.8)
    for line in head:
        doc.drawString(lm, y, line)
        y -= 24
    y -= 12
    for size in (11.7, 11.2, 10.8, 10.4, 10):
        line_height = size * (1.53 if en else 1.78)
        lines = []
        for paragraph in re.split(r"(\n+)", content):
            if paragraph.startswith("\n"):
                if len(paragraph) > 1:
                    lines.append((None, "", size * 1.05))
                continue
            font = face(paragraph)
            for line in _wrap(paragraph, font, size, area - 6):
                lines.append((font, line, line_height))
        if y - sum(advance for _, _, advance in lines) >= 55:
            break
    else:
        raise ValueError("正文放不下一页，请缩短内容或添加自己排好的 PDF 求职信。")
    doc.setFillColor(HexColor("#23313F"))
    for font, line, advance in lines:
        if font:
            doc.setFont(font, size)
            doc.drawString(lm, y, line)
        y -= advance
    doc.showPage()
    doc.save()
    return stream.getvalue()
