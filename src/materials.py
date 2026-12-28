"""单份申请的 PDF 文件。只接受本机选择或从已预览文本生成的文档。"""

from __future__ import annotations

import base64
import hashlib
import io
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import work_flow as wf

MAX_ONE = 8 * 1024 * 1024
MAX_TOTAL = 15 * 1024 * 1024
TYPES = {
    "resume": "本岗位专用简历",
    "english": "英文简历",
    "letter": "求职信",
    "work": "研究或作品样本",
    "grades": "成绩单",
    "other": "其他 PDF",
}
ENGLISH_ONLY = re.compile(
    r"仅(?:需|用|投|限|接受|发送|提交|支持|附|要求)?(?:投递|发送|提交)?(?:英文|英语)(?:版)?简历|只(?:接受|收|需|投递|提交)(?:英文|英语)(?:版)?简历|(?:english(?:cv|resume)only|(?:cv|resume)inenglishonly)",
    re.I,
)
CHECKS = [
    (
        "english",
        r"中英文简历|中英双语简历|英文(?:版)?简历|英语简历|简历中英文|English\s*(?:CV|resume)",
        "英文简历",
    ),
    (
        "resume",
        r"附(?:上|带)?(?:个人)?(?:近期)?(?:一寸|两寸|彩色|电子版|免冠|正面|个人)?(?:证件)?(?:照片|照(?!会))|证件照|带照片简历",
        "简历附照，请确认已含照片",
    ),
    (
        "letter",
        r"(?:请附|附上|另附|携带|附件|提交|发送|上传).{0,19}(?:自荐信|求职信|应聘信|cover\s*letter)|attach.{0,46}cover\s*letter|求职信.{0,12}(?:附件|独立|文件|pdf)",
        "独立求职信",
    ),
    (
        "work",
        r"(?:附|提交|提供|发送|上传|请将|随信|需).{0,38}(?:过往作品|作品集|研报样本|作品示例|写作样本|个人作品|过往研报|研究样本|研究报告|代表作品|实习报告|路演材料|投资分析案例|个人研报|研报作品)|work\s*example\s*\(attachment",
        "研究或作品样本",
    ),
    (
        "grades",
        r"(?:带|附件|发送|需|简历[及与和、+,]|上传|投递|请将|附|提供|提交).{0,15}成绩单|成绩单(?:扫描件|复印件|.{0,9}(?:发送|投递|提交|发至|上传|附上))|transcript\s*(?:required|must)",
        "成绩单",
    ),
]


def requirements(raw):
    out = []
    seen = set()
    for short in re.split(r"[\r\n。；;]", unicodedata.normalize("NFKC", raw)):
        line = re.sub(r"[ \t]+", " ", short.strip())
        if not line:
            continue
        probe = line.replace(" ", "")
        for key, pattern, label in CHECKS:
            if key in seen:
                continue
            hit = re.search(pattern, probe, re.I)
            if not hit:
                continue
            pre = probe[max(hit.start() - 12, 0) : hit.start()]
            nearby = probe[max(hit.start() - 12, 0) : hit.end() + 11]
            if (
                key == "work"
                and "研究报告" in hit[0]
                and not re.search(
                    r"请|附[上件带]?|投递|简历|应聘|申请|发送至|写作样本|过往|个人撰写|代表作|作为样本",
                    nearby,
                )
            ):
                continue
            if re.search(
                r"无需|不用|不需|请勿|不要|不必|可不|不接受|未要求|不要求|不用附",
                pre + hit[0][:3],
            ):
                continue
            if re.search(
                r"无需|不用|不需|请勿|不要|不必|可不|非必|可选|优先|加分|如有|如方便|可附|欢迎|optional|可另附|也可|最好|二选一|任选其一",
                nearby,
                re.I,
            ):
                continue
            if key == "letter" and re.search(
                r"正文.{0,9}(?:求职信|自荐信)|求职信.{0,8}正文", nearby
            ):
                continue
            quote = (
                probe[max(0, hit.start() - 18) : hit.end() + 45]
                if len(line) > 155
                else line
            )
            out.append(dict(kind=key, label=label, quote=quote))
            seen.add(key)
    match = ENGLISH_ONLY.search(re.sub(r"\s+", "", raw))
    if match:
        out = [x for x in out if x["kind"] != "english"]
        out.insert(
            0, dict(kind="resume", label="仅英文简历，请替换主附件", quote=match[0])
        )
    return out


def digest(data):
    return hashlib.sha256(data).hexdigest()


def valid_name(filename):
    if (
        not isinstance(filename, str)
        or not filename.casefold().endswith(".pdf")
        or not 4 < len(filename) <= 111
        or re.search(r'[\x00-\x1f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]', filename)
        or filename != filename.strip()
        or filename[0] == "."
    ):
        raise ValueError("材料的附件名应以 .pdf 结尾，不能有路径、换行或特殊符号。")
    if (
        re.match(
            r"(?i)^(?:con|nul|prn|aux|conin\$|conout\$|com[0-9¹²³]|lpt[0-9¹²³])\s*\.",
            filename,
        )
        or "待填" in filename
        or filename[-5] in " ."
    ):
        raise ValueError("请使用不含保留字的完整附件名。")
    return filename


def recommended(c, kind, role):
    safe_role = re.sub(
        r'[<>:"/\\|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]+', "-", role
    ).strip()[:47]
    return f"{c['姓名']}-{safe_role}-{TYPES[kind].replace('本岗位专用', '')}.pdf"


def bundled(d):
    file = d.root / "可选简历" / "English-CV.pdf"
    try:
        if (
            file.is_symlink()
            or not file.is_file()
            or file.resolve().parent.parent != d.root.resolve()
            or file.stat().st_size > MAX_ONE
        ):
            return None
        return file
    except OSError:
        return None


_SEPARATE = {
    "grades": r"(?:中英文|本科|研究生|在校|学校|正式|个人|各学期)?成绩单",
    "work": r"(?:作品集|个人作品|研报样本|写作样本|研究样本|研究报告样本|代表作品)",
    "letter": r"(?:个人)?(?:求职信|自荐信|coverletter)",
}


def separate_files(needs, docs):
    """Enforce only unambiguous named, separate files. Let people check combined PDFs."""
    present = {x["kind"] for x in docs}
    unmet = []
    for req in needs:
        item = _SEPARATE.get(req["kind"])
        if not item or req["kind"] in present:
            continue
        quote = re.sub(r"\s+", "", req["quote"])
        if re.search(
            r"合并|合成|同一|整合为|整理成|放入同|即可|可选|有则|若有|如有|不需要|无需|不必|不用|不要求|如能|选交|自愿|可另|可单独|可以|或|任选|优先|加分|建议|推荐|面试时|入职时|录用后|入职后|后续",
            quote,
            re.I,
        ):
            continue
        if re.search(
            r"(?:另附|另外附上|单独(?:附上|附|提供|提交|上传)|独立附件[:：]?)(?:一份)?(?:PDF版?)?"
            + item
            + r"|"
            + item
            + r"(?:需|请|须|必须)?(?:作为|以)?(?:单独|独立)(?:的)?(?:附件|文件|PDF|发送|附上|提交|上传)",
            quote,
            re.I,
        ):
            unmet.append(req["label"])
    return unmet


def separate_warning(d, row):
    needs = requirements(row["raw"])
    gaps = separate_files(needs, metadata(d, row["id"])) if needs else []
    return "原文要求单独附上" + "、".join(gaps) + "，请先补件。" if gaps else ""


def describe(d, j):
    needs = requirements(j["raw"])
    docs = metadata(d, j["id"])
    return dict(
        needs=needs,
        separate=separate_files(needs, docs),
        companion=bool(bundled(d)),
        docs=docs,
        editable=j["state"] in wf.OPEN_STATE,
        kinds=TYPES,
    )


def metadata(d, uid):
    return [
        dict(x)
        for x in d.q(
            """select f.kind,f.filename,f.digest,f.pages,f.at,a.byte_count amount
        from job_documents f left join documents a on f.digest=a.digest
        where f.job_id=? order by f.kind""",
            (uid,),
        )
    ]


def document(d, item):
    if (
        item["kind"] not in TYPES
        or not item["amount"]
        or not 0 < item["amount"] <= MAX_ONE
    ):
        raise ValueError("附加文档缺失或大小不符，请重新选择。")
    valid_name(item["filename"])
    content = d.q(
        "select content from documents where digest=?", (item["digest"],)
    ).fetchone()
    try:
        data = base64.b64decode(content[0], validate=True) if content else b""
    except (ValueError, TypeError):
        raise ValueError("材料已损坏，请重新选择。") from None
    if (
        len(data) != item["amount"]
        or digest(data) != item["digest"]
        or not data.startswith(b"%PDF-")
        or b"%%EOF" not in data[-2048:]
    ):
        raise ValueError("材料发生变化，请重新选择并核对。")
    return data


def find(d, uid, kind, version):
    doc = next(
        (v for v in metadata(d, uid) if v["kind"] == kind and v["digest"] == version),
        None,
    )
    if not doc:
        raise ValueError("材料已更改，请刷新。")
    return document(d, doc)


def check_size(items):
    if (
        len(items) > 4
        or sum(v.get("amount") or MAX_TOTAL + 1 for v in items) > MAX_TOTAL
    ):
        raise ValueError("本岗位最多选择 4 份材料，合计不能超过 15 MB。")


def no_collision(items):
    if len({i["digest"] for i in items}) != len(items) or len(
        {i["filename"].casefold() for i in items}
    ) != len(items):
        raise ValueError("存在重复文件或重名附件，请检查。")


@dataclass
class Proposal:
    uid: int
    kind: str
    base: str
    original: str
    signature: str
    pages: int
    file: bytes
    previous: list

    def show(self):
        return dict(
            id=self.uid,
            kind=self.kind,
            original=self.original,
            digest=self.signature,
            amount=len(self.file),
            pages=self.pages,
        )


def candidate(d, p, data, original):
    from pypdf import PdfReader

    j = wf.lookup(d, p["id"], p["version"])
    kind = p["kind"]
    if kind not in TYPES or j["state"] not in wf.OPEN_STATE:
        raise ValueError("只可为待核对或备选的申请选取材料。")
    if (
        not data.startswith(b"%PDF-")
        or b"%%EOF" not in data[-2048:]
        or len(data) > MAX_ONE
    ):
        raise ValueError("请使用完整的 PDF 文件，单个最大 8 MB。")
    try:
        book = PdfReader(io.BytesIO(data))
        pages = 0 if book.is_encrypted else len(book.pages)
    except Exception:
        raise ValueError("无法读取该 PDF，请重新导出。") from None
    if not 1 <= pages <= 250:
        raise ValueError("请使用 1 至 250 页的未加密 PDF。")
    signature = digest(data)
    if signature == digest((d.root / "简历.pdf").read_bytes()):
        raise ValueError("这就是默认简历，无需重复添加。")
    return Proposal(
        j["id"],
        kind,
        p["version"],
        original,
        signature,
        pages,
        data,
        metadata(d, j["id"]),
    )


def from_local(d, p, filename):
    path = Path(filename)
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise ValueError("请选择 PDF。")
    with path.open("rb") as f:
        data = f.read(MAX_ONE + 1)
    return candidate(d, p, data, path.name)


def companion(d, p, c):
    from pypdf import PdfReader

    path = bundled(d)
    if p.get("kind") not in ("resume", "english") or not path:
        raise ValueError("未找到可用的英文副本。请直接选择本人核对过的 PDF。")
    proposed = from_local(d, p, path)
    try:
        contents = PdfReader(io.BytesIO(proposed.file)).pages[0].extract_text()
    except Exception:
        raise ValueError("无法核对英文版联系方式，请直接选择本人的 PDF。") from None
    compact = re.sub(r"\s+", "", contents).casefold()
    if (
        not c["邮箱"]
        or c["邮箱"].casefold() not in compact
        or not c["电话"]
        or re.sub(r"\D", "", c["电话"])[-11:] not in re.sub(r"\D", "", compact)
    ):
        raise ValueError("英文版与当前资料的电话或邮箱不同，请核对后选择正确文件。")
    return proposed


def drop_unused(d):
    d.q(
        "delete from documents where not exists(select 1 from job_documents where job_documents.digest=documents.digest)"
    )


def modify(d, t, p, doc=None):
    d.q("begin immediate")
    try:
        uid, kind = p["id"], p["kind"]
        row = wf.lookup(d, uid, p["version"])
        if row["state"] not in wf.OPEN_STATE or kind not in TYPES:
            raise ValueError("该申请已锁定，请先取回待核对。")
        prior = metadata(d, uid)
        if doc is not None:
            if (uid, kind, p["version"], prior) != (
                doc.uid,
                doc.kind,
                doc.base,
                doc.previous,
            ):
                raise ValueError("岗位或材料有更新，请重新预览。")
            # 个人简历的对外名称始终跟随核对页中 JD 对应的简历名。
            filename = (
                "本岗简历.pdf"
                if kind == "resume"
                else valid_name(p.get("filename", ""))
            )
            d.q(
                "insert or ignore into documents values(?,?,?)",
                (
                    doc.signature,
                    len(doc.file),
                    base64.b64encode(doc.file).decode("ascii"),
                ),
            )
            d.q(
                "insert or replace into job_documents values(?,?,?,?,?,?)",
                (uid, kind, filename, doc.signature, doc.pages, wf.stamp(t)),
            )
            items = metadata(d, uid)
            check_size(items)
            no_collision(items)
            if find(d, uid, kind, doc.signature) != doc.file:
                raise ValueError("材料保存不完整。")
        elif (
            d.q(
                "delete from job_documents where job_id=? and kind=? and digest=? and at=?",
                (uid, kind, p["digest"], p["at"]),
            ).rowcount
            != 1
        ):
            raise ValueError("材料已有变化，请重新查看。")
        drop_unused(d)
        d.value(key(uid), "")
        d.q("commit")
    except BaseException:
        d.q("rollback")
        raise
    return describe(d, row)


def key(uid):
    return "materials/" + str(uid)


def record(d, row, mail=None):
    needs = requirements(row["raw"])
    docs = metadata(d, row["id"])
    if not needs and not docs:
        return ""
    values = dict(row) if mail is None else mail
    return wf.version(
        dict(
            requirements=needs,
            attachments=docs,
            to=values["addr"].lower().replace(" ", ""),
            subject=values["subject"],
            body=values["body"],
            filename=values["filename"],
            id=row["id"],
            raw=row["raw"],
        )
    )


def verify(d, row):
    signature = record(d, row)
    if d.value(key(row["id"])) != signature:
        return "另有材料要求或文档已更换，请核对附件清单后再排队。"
    return separate_warning(d, row)


def assemble(d, row, pdf, filename):
    items = metadata(d, row["id"])
    supplied = []
    if items:
        check_size(items)
        for item in items:
            data = document(d, item)
            if item["kind"] == "resume":
                pdf = data
            else:
                supplied.append((item["filename"], data))
        if sum(len(buf) for _, buf in supplied) + len(pdf) > MAX_TOTAL:
            raise ValueError("简历和附加材料合计超过 15 MB，请压缩后重试。")
        no_collision(
            [
                dict(filename=name, digest=digest(body))
                for name, body in [(filename, pdf), *supplied]
            ]
        )
    return pdf, supplied


async def render_page(pdf, page_number):
    """通过 Windows PDF 渲染器从内存生成单页，未选择的附件不在磁盘留副本。"""
    from winrt.windows.data.pdf import PdfDocument, PdfPageRenderOptions
    from winrt.windows.storage.streams import (
        DataReader,
        DataWriter,
        InMemoryRandomAccessStream,
    )

    if type(page_number) is not int or page_number < 1:
        raise ValueError("请选择要查看的页码")
    src = InMemoryRandomAccessStream()
    writer = DataWriter(src.get_output_stream_at(0))
    try:
        writer.write_bytes(pdf)
        if await writer.store_async() != len(pdf):
            raise ValueError("预览读取不完整")
        await writer.flush_async()
        src.seek(0)
        doc = await PdfDocument.load_from_stream_async(src)
        if doc.is_password_protected or page_number > doc.page_count:
            raise ValueError("此页不可用")
        page = doc.get_page(page_number - 1)
        dest = InMemoryRandomAccessStream()
        try:
            w, h = page.size.width, page.size.height
            if min(w, h) < 1:
                raise ValueError("PDF 尺寸无效")
            scale = min(2, 1230 / w, 1740 / h)
            opts = PdfPageRenderOptions()
            opts.destination_width = max(1, int(w * scale))
            opts.destination_height = max(1, int(h * scale))
            await page.render_to_stream_async(dest, opts)
            amount = dest.size
            if not 0 < amount <= 8_000_000:
                raise ValueError("这一页的预览过大")
            reader = DataReader(dest.get_input_stream_at(0))
            try:
                if await reader.load_async(amount) != amount:
                    raise ValueError("页面不完整")
                data = bytearray(amount)
                reader.read_bytes(data)
            finally:
                reader.close()
            if not data.startswith(b"\x89PNG"):
                raise ValueError("预览格式异常")
            return dict(
                pages=doc.page_count,
                number=page_number,
                image=base64.b64encode(data).decode("ascii"),
            )
        finally:
            dest.close()
            page.close()
    finally:
        writer.close()
        src.close()


def preview(d, row, p, selected=None):
    import asyncio

    if p.get("nonce"):
        if (
            not selected
            or selected[0] != p["nonce"]
            or selected[1].uid != row["id"]
            or selected[1].base != p["version"]
        ):
            raise ValueError("所选 PDF 已更换。")
        data = selected[1].file
    elif p.get("kind") == "original":
        data = (d.root / "简历.pdf").read_bytes()
        if len(data) > MAX_TOTAL:
            raise ValueError("简历过大。")
    else:
        data = find(d, row["id"], p["kind"], p["digest"])
    try:
        return asyncio.run(render_page(data, p.get("page", 1)))
    except (RuntimeError, OSError, ImportError):
        raise ValueError(
            "Windows 本机 PDF 预览未完成。请用系统阅读器核对后再继续。"
        ) from None
