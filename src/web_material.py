"""网申准备。提供真实个人字段和所选 PDF 的原字节副本，不接收网页指定的落盘路径。"""

import re

import desk
import materials
import work_flow

RESERVED = re.compile(
    r"(?i)^(?:con|prn|nul|aux|conin\$|conout\$|(?:lpt|com)[0-9¹²³])(?:\..*|$)"
)


def leaf_name(filename):
    text = filename.strip() if isinstance(filename, str) else ""
    if (
        not text
        or not text.casefold().endswith(".pdf")
        or len(text) > 115
        or len(text) < 5
        or re.search(r'[<>:"/\\|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]', text)
        or text[0] == "."
        or text[-5] in ". "
        or RESERVED.match(text.split(".", 1)[0].strip())
        or "待填" in text
    ):
        raise ValueError(
            "附件名可使用中文和横线，需以 .pdf 结尾。请清除待填字样或特殊符号"
        )
    return text


def share(d, row, files):
    # 名字、份数或实际字节发生变化时另用目录，避免选中上一版附件。
    index = [(leaf_name(n), materials.digest(buf)) for n, buf in files]
    fingerprint = work_flow.version({"files": index})[:16]
    base = d.data.resolve()
    sub = base / "网申材料" / f"申请-{row['id']}-{fingerprint}"
    for folder in (sub.parent, sub):
        folder.mkdir(exist_ok=True)
        if folder.is_symlink() or folder.resolve() != folder or not folder.is_dir():
            raise ValueError("请检查网申材料目录")
    return [write_pdf(sub, leaf_name(n), data) for n, data in files]


def write_pdf(sub, leaf, pdf):
    dest = sub / leaf
    if dest.resolve().parent != sub or dest.is_symlink():
        raise ValueError("请检查文件路径")
    try:
        with dest.open("xb") as fh:
            fh.write(pdf)
    except FileExistsError:
        if (
            not dest.is_file()
            or dest.stat().st_size != len(pdf)
            or dest.read_bytes() != pdf
        ):
            raise ValueError("同名文件已被改动，请核对网申文件夹。")
    except OSError:
        raise ValueError("写入网申材料失败，请缩短附件名并检查目录权限") from None
    return dict(path=str(dest), file=leaf, size=len(pdf))


def profile(d, c, row, pdf=None):
    docs = materials.metadata(d, row["id"])
    return work_flow.version(dict(account=d.profile(c, pdf), docs=docs))


def request(d, c, op, p):
    row = work_flow.lookup(d, p["id"], p["version"])
    keys = (
        "姓名",
        "电话",
        "邮箱",
        "学校",
        "专业",
        "年级",
        "毕业",
        "到岗",
        "时长",
        "城市",
        "每周",
    )
    details = {k: c[k] for k in keys}
    if op == "web-form":
        return dict(
            fields=details,
            profile=profile(d, c, row),
            documents=materials.metadata(d, row["id"]),
        )
    if row["state"] in ("待发", "发送中", "待核实", "已投"):
        raise ValueError("当前申请已进入发送流程，先查看投递记录避免重复申请")
    with d.lock():
        if desk.config(d.root) != c:
            raise ValueError("请重新打开，个人设置刚有改动")
        work_flow.lookup(d, p["id"], p["version"])
        pdf = (d.root / "简历.pdf").read_bytes()
        if p.get("profile") != profile(d, c, row, pdf):
            raise ValueError("简历或材料刚有更新，请重新打开网申助手。")
        if (
            not pdf.startswith(b"%PDF-")
            or b"%%EOF" not in pdf[-2048:]
            or len(pdf) > 15 * 1024 * 1024
        ):
            raise ValueError("请检查简历 PDF")
        filename = leaf_name(p.get("file"))
        cv, extras = materials.assemble(d, row, pdf, filename)
        names = [(filename, cv), *extras]
        selected = p.get("select") or "resume"
        kinds = ["resume"] + [
            v["kind"] for v in materials.metadata(d, row["id"]) if v["kind"] != "resume"
        ]
        if selected not in kinds or len(names) != len(kinds):
            raise ValueError("所选材料有变，请重新打开网申助手。")
        return share(d, row, names)[kinds.index(selected)]
