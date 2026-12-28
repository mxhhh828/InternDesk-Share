"""打包工具。在干净构建环境里根据安装记录收集依赖许可。"""

import hashlib
import re
import sys
from importlib.metadata import distributions
from pathlib import Path


def write(target):
    output = [
        "InternDesk · 第三方组件说明 / Third-party notices",
        "来源为本机打包环境附带的许可文件。以下清单也列出构建工具，具体交付组件以便携包为准。",
        "RapidOCR 1.4.4　https://github.com/RapidAI/RapidOCR　Apache License 2.0",
        "PaddleOCR PP-OCRv4 中文检测和识别模型、PP-OCR mobile 分类模型，来自 RapidOCR 分发包，模型文件未改动。",
        "https://github.com/PaddlePaddle/PaddleOCR  •  https://github.com/RapidAI/RapidOCR/blob/main/python/MODEL_LICENSES.md",
        "Python https://www.python.org/  •  Windows Runtime Python Projection https://github.com/pywinrt/pywinrt",
    ]
    notices = {}

    def collect(label, path):
        data = Path(path).read_bytes()
        if b"\x00" in data or len(data) > 6 * 1024 * 1024:
            return
        digest = hashlib.sha256(data).digest()
        if digest not in notices:
            notices[digest] = ([], data.decode("utf-8", errors="replace").strip())
        notices[digest][0].append(label)

    base = Path(sys.base_prefix)
    collect("Python", base / "LICENSE.txt")
    for p in (base / "tcl").glob("*/license*"):
        if p.is_file():
            collect(p.parent.name, p)
    allowed = {"aiosmtpd", "trustme", "ruff", "pip", "setuptools"}
    for dist in sorted(
        distributions(), key=lambda d: d.metadata.get("Name", "").lower()
    ):
        pkg = dist.metadata.get("Name", "")
        if pkg.lower() in allowed:
            continue
        output.append(f"{pkg} {dist.version}")
        for p in dist.files or []:
            if re.fullmatch(
                r"(?:LICEN[SC]E|COPYING|NOTICE|ThirdPartyNotices)(?:[._-].*)?",
                p.name,
                re.I,
            ):
                resolved = Path(dist.locate_file(p))
                if resolved.is_file() and resolved.resolve().is_relative_to(
                    Path(sys.prefix).resolve()
                ):
                    collect(pkg + " / " + p.name, resolved)
    for labels, text in notices.values():
        output.extend(["\n" + "=" * 65, " • ".join(dict.fromkeys(labels)), "", text])
    Path(target).write_text("\n".join(output), encoding="utf-8-sig")


if __name__ == "__main__":
    write(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("第三方声明.txt"))
