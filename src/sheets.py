"""读取招聘表，仅提取文本与纵向合并的联系方式，不执行公式或外链。"""

import io
import re
import xml.etree.ElementTree as ET
import zipfile


def document(data):
    """只读 DOCX 主文档、段落和表格。跳过页眉脚及任意嵌入文件。"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if (
            len(z.infolist()) > 750
            or sum(i.file_size for i in z.infolist()) > 32 * 1024**2
        ):
            raise ValueError("文档过大")
        if "word/document.xml" not in z.namelist() or any(
            n.lower().endswith("vbaproject.bin") for n in z.namelist()
        ):
            raise ValueError("仅支持无宏的 DOCX 文件")
        xml = z.read("word/document.xml")
        if re.search(rb"<!DOCTYPE|<!ENTITY", xml, re.I):
            raise ValueError("无法读取含外部声明的文档")
        tree = ET.fromstring(xml)
        out = []
        for p in tree.findall(".//{*}p"):
            text = "".join(
                n.text or ""
                if n.tag.endswith("}t")
                else "\n"
                if n.tag.endswith("}br")
                else " "
                if n.tag.endswith("}tab")
                else ""
                for n in p.iter()
            ).strip()
            if text:
                out.append(text)
        result = "\n".join(out)
        if len(result.strip()) < 10:
            raise ValueError("Word 中没有可用文字，请粘贴正文或将图片另存为截图")
        return result


def table(data, company=""):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if (
            len(z.infolist()) > 700
            or sum(i.file_size for i in z.infolist()) > 26 * 1024**2
        ):
            raise ValueError("表格过大")

        def read(name):
            b = z.read(name)
            if b"<!DOCTYPE" in b or b"<!ENTITY" in b:
                raise ValueError("不支持带声明的 XML")
            return ET.fromstring(b)

        strings = (
            ["".join(el.itertext()).strip() for el in read("xl/sharedStrings.xml")]
            if "xl/sharedStrings.xml" in z.namelist()
            else []
        )
        jobs = []
        for name in z.namelist():
            if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
                continue
            xml = read(name)
            rows = {}
            for row in xml.findall(".//{*}row"):
                cells = {}
                for node in row.findall("{*}c"):
                    col = re.sub("[0-9]", "", node.get("r", ""))
                    v = node.findtext("{*}v", "")
                    if node.get("t") == "s" and v:
                        v = strings[int(v)]
                    if node.get("t") == "inlineStr":
                        v = "".join(node.itertext())
                    if v:
                        cells[col] = v
                if cells:
                    rows[int(row.get("r"))] = cells
            for mc in xml.findall(".//{*}mergeCell"):
                m = re.fullmatch(r"([A-Z]+)(\d+):\1(\d+)", mc.get("ref", ""))
                if not m:
                    continue
                col, start, end = m.groups()
                v = rows.get(int(start), {}).get(col, "")
                for i in rows:
                    if int(start) < i <= int(end):
                        rows[i].setdefault(col, v)
            head = {}
            role = None
            for i, row in sorted(rows.items()):
                col = next(
                    (
                        k
                        for k, v in row.items()
                        if re.fullmatch("(?:实习|招聘)?(?:岗位|职位)(?:名称)?", v)
                    ),
                    None,
                )
                if col:
                    head = row
                    role = col
                    continue
                if role and row.get(role):
                    jobs.append(
                        company
                        + row[role]
                        + "\n"
                        + "\n".join(
                            head.get(k, "") + "：" + v
                            for k, v in row.items()
                            if k != role and head.get(k) != "序号"
                        )
                    )
        if not jobs:
            raise ValueError("未识别岗位列，请核对原表")
        return "\n---\n".join(jobs)
