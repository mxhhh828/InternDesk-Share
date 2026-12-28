"""Rebuild and check the Windows program without touching a user's installation."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
LAB = ROOT / "lab"
RELEASE = ROOT / "release"
UI = {".html", ".css", ".js", ".svg", ".ico"}
SOURCE = {".py", ".mjs", ".cs", ".ps1", ".cmd", ".md"}
CREDENTIAL = re.compile(
    rb"(?:sk-(?:proj-)?[A-Za-z0-9_-]{26,}|github_pat_\w{24,}|gh[pousr]_\w{28,}"
    rb"|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|wxid_[a-z0-9]{10,})"
)


def require(test, label):
    if not test:
        raise RuntimeError(label)


def allowed(path):
    return (
        path.parent == SRC
        and (path.suffix in SOURCE or path.name in ("sample.json", "requirements.txt"))
        or path.parent == SRC / "studio"
        and path.suffix in UI
    )


def inventory():
    require(SRC.resolve() == SRC, "Source tree must be local")
    files = [p for p in sorted(SRC.rglob("*")) if p.is_file() and allowed(p)]
    for p in files:
        require(not p.is_symlink() and p.resolve() == p, "Unexpected link")
        data = p.read_bytes()
        require(
            len(data) < 4_000_000 and not CREDENTIAL.search(data), f"Review {p.name}"
        )
        if p.suffix == ".py":
            ast.parse(data, filename=str(p.name))
    sample = json.loads((SRC / "sample.json").read_text(encoding="utf-8-sig"))
    require(
        sample["姓名"] == "测试人" and sample["邮箱"] == "offline@163.com",
        "Use a fictional profile",
    )
    require(
        not any(
            sample.get(k)
            for k in (
                "自动投递",
                "接收通知",
                "来源",
                "微信通知名单",
                "独立群窗口名单",
                "群聊导出目录",
            )
        ),
        "No live account or source in sample.json",
    )
    if (ROOT / ".git").exists():
        indexed = (
            subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
            .decode("utf8")
            .split("\0")
        )
        permitted = {p.relative_to(ROOT).as_posix() for p in files}
        permitted.update(
            {
                ".gitignore",
                ".gitattributes",
                "README.md",
                "CHANGELOG.md",
                "maintain.py",
                "MAINTENANCE.md",
                "requirements-test.txt",
            }
        )
        for name in filter(None, indexed):
            require(name in permitted, f"Unrecognized tracked file: {name}")
        require(
            not (permitted - set(indexed)), "Missing tracked files. Review git status."
        )
    print(f"Source check passed ({len(files)} files in src)")
    return files


def run(*args, cwd=ROOT, timeout=1200):
    env = dict(os.environ)
    for key in list(env):
        if re.search(r"API_KEY|DEEPSEEK|OPENAI|TOKEN|CREDENTIAL|PYTHONPATH", key, re.I):
            env.pop(key)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONNOUSERSITE="1")
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env["PATH"]
    subprocess.run(
        [str(v) for v in args], cwd=cwd, check=True, timeout=timeout, env=env
    )


def test():
    run(sys.executable, "-B", SRC / "run_tests.py")
    run("node", SRC / "test_webcopy.mjs")
    run(SRC / "test_groups.cmd", cwd=SRC)


def smoke(result, temp):
    from reportlab.pdfgen.canvas import Canvas

    check = temp / "offline"
    shutil.copytree(result, check)
    shutil.copyfile(SRC / "sample.json", check / "设置.json")
    pdf = Canvas(str(check / "简历.pdf"))
    pdf.drawString(60, 740, "Offline test only")
    pdf.save()
    run(check / "InternDesk.exe", "--self-test", cwd=check, timeout=180)
    summary = (check / "自检结果.txt").read_text(encoding="utf-8-sig")
    lines = [s for s in summary.splitlines() if s.startswith("通过  ")]
    require(
        len(set(lines)) >= 31 and "未通过" not in summary and "失败" not in summary,
        "Offline checks failed",
    )
    require("群消息残缺标题过滤" in summary, "Heading checks missing")
    print(f"Offline checks passed ({len(lines)})")


def build(files):
    for d in (LAB, RELEASE):
        require(d.resolve() == d, "Unexpected build path")
        d.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="build-", dir=LAB) as wd:
        temp = Path(wd)
        src = temp / "src"
        for f in files:
            out = src / f.relative_to(SRC)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, out)
        (temp / "lab").mkdir()
        for p in LAB.glob("webview2-*.nupkg"):
            # build_window.py verifies the exact version and SHA-256 before use.
            if p.is_file() and not p.is_symlink():
                shutil.copyfile(p, temp / "lab" / p.name)
        run(src / "build.cmd", cwd=src)
        result = temp / "release" / "InternDesk"
        internal = result / "_internal"
        for p in (
            result / "InternDesk.exe",
            internal / "GroupsReader.exe",
            internal / "WeChatSurface.exe",
            internal / "window/DeskWindow.exe",
        ):
            require(p.is_file(), f"Missing {p.name}")
        require(len(list(internal.rglob("*.onnx"))) == 3, "OCR models missing")
        for p in (src / "studio").iterdir():
            require(
                (internal / "studio" / p.name).read_bytes() == p.read_bytes(),
                f"UI changed: {p.name}",
            )
        require(
            {p.name for p in result.iterdir()} == {"InternDesk.exe", "_internal"},
            "Unexpected release contents",
        )
        smoke(result, temp)
        run(sys.executable, src / "notices.py", result / "第三方声明.txt", cwd=src)
        staging = Path(mkdtemp(prefix="InternDesk-", dir=RELEASE))
        out = staging / "program"
        shutil.copytree(result, out)
        manifest = {
            p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.rglob("*"))
            if p.is_file()
        }
        (staging / "sha256.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Program only, no settings, resume or data: {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check", "test", "build"))
    task = parser.parse_args().operation
    files = inventory()
    if task != "check":
        require(
            os.name == "nt"
            and sys.version_info[:2] == (3, 11)
            and sys.maxsize > 2**32
            and __debug__,
            "Use Windows x64 and Python 3.11 without -O",
        )
        if task == "test":
            test()
        else:
            build(files)
