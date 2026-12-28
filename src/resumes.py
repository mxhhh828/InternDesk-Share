"""选择本机简历副本，并且保留原件。改版后暂停发送并使旧稿回到人工核对。"""

import hashlib
import io
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

from desk import config, now

MAX_PDF = 15 * 1024 * 1024


@dataclass(frozen=True)
class Proposal:
    source: Path
    digest: str
    previous: str
    pages: int
    name_seen: bool
    owner: str


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _read(filename):
    with Path(filename).open("rb") as content:
        data = content.read(MAX_PDF + 1)
    if len(data) > MAX_PDF:
        raise ValueError("文件大于 15 MB，请选择体积更小的 PDF")
    return data


def current(d):
    p = d.root / "简历.pdf"
    return _read(p) if p.exists() else None


def fingerprint(data):
    return digest(data) if data is not None else ""


def prepare(d, path):
    source = Path(path)
    if not source.is_file() or source.suffix.lower() != ".pdf":
        raise ValueError("请选择已有的 PDF 文件")
    incoming = _read(source)
    previous = current(d)
    if not incoming.startswith(b"%PDF-") or b"%%EOF" not in incoming[-2048:]:
        raise ValueError("PDF 文件不完整，请重新导出")
    if incoming == previous:
        raise ValueError("这份文件和现用简历内容相同，无需切换")
    try:
        reader = PdfReader(io.BytesIO(incoming))
        if reader.is_encrypted:
            raise ValueError("简历受密码保护，请使用未加密的 PDF")
        count = len(reader.pages)
        if count <= 0:
            raise ValueError("简历中没有可读页面")
        # 只在本机核对首页姓名。扫描件可能没有可提取的文本。
        try:
            title = reader.pages[0].extract_text() or ""
        except Exception:
            title = ""
    except ValueError:
        raise
    except Exception:
        raise ValueError("无法打开所选简历，请重新导出 PDF") from None
    owner = config(d.root)["姓名"]
    return Proposal(
        source,
        digest(incoming),
        fingerprint(previous),
        count,
        re.sub(r"\s+", "", owner) in re.sub(r"\s+", "", title),
        owner,
    )


def save_bytes(dest, data):
    with dest.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    if _read(dest) != data:
        raise OSError("写入校验失败")


def switch(d, proposal):
    dest = d.root / "简历.pdf"
    archive = d.data / "简历留档"
    previous_path = None
    with d.lock(), tempfile.TemporaryDirectory(dir=d.root) as tmp:
        staged = Path(tmp) / "next.pdf"
        data = _read(proposal.source)
        old = current(d)
        if (
            digest(data) != proposal.digest
            or fingerprint(old) != proposal.previous
            or config(d.root)["姓名"] != proposal.owner
        ):
            raise ValueError("文件或申请人已变化，请重新选择并预览")
        if (
            dest.is_symlink()
            or archive.is_symlink()
            or archive.resolve().parent != d.data.resolve()
        ):
            raise ValueError("请使用本机文件，检查简历或留档目录是否为跳转路径")
        save_bytes(staged, data)
        if old is not None:
            archive.mkdir(exist_ok=True)
            with tempfile.NamedTemporaryFile(
                dir=archive,
                suffix=".pdf",
                prefix=f"{now():%Y%m%d-%H%M%S}-{proposal.previous[:8]}-",
                delete=False,
            ) as f:
                f.write(old)
                f.flush()
                os.fsync(f.fileno())
                previous_path = Path(f.name)
            if _read(previous_path) != old:
                raise OSError("原简历备份未通过检查")
        d.q("begin immediate")
        try:
            if fingerprint(current(d)) != proposal.previous:
                raise ValueError("当前简历已变化，请重新核对")
            # 先持久化暂停状态，文件替换和台账事务之间意外退出时也不能发送新版本。
            d.pause.touch()
            changed = d.q("""update jobs set state='待勘误',reason='简历已更换，请核对附件及草稿'
                    where state='待发'""").rowcount
            os.replace(staged, dest)
            if fingerprint(current(d)) != proposal.digest:
                raise OSError("替换后校验未通过，请检查原简历留档")
            d.log(
                f"已更换本机简历，版本 {proposal.digest[:10]}。暂停新投递，{changed} 份草稿需核对。"
            )
            d.q("commit")
        except BaseException:
            d.q("rollback")
            raise
    return changed, previous_path
