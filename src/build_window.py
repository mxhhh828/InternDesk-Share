"""构建本机 WebView2 视图。只需构建所用的 Python 与 Windows 自带的 C# 编译器。"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

SRC = Path(__file__).resolve().parent
WORK = SRC.parent / "lab"
VERSION = "1.0.4402.50"
DIGEST = "ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b"
URL = f"https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/{VERSION}/microsoft.web.webview2.{VERSION}.nupkg"
LIBS = (
    "lib/net462/Microsoft.Web.WebView2.Core.dll",
    "lib/net462/Microsoft.Web.WebView2.WinForms.dll",
    "build/native/x64/WebView2Loader.dll",
    "LICENSE.txt",
    "NOTICE.txt",
)


def package():
    path = WORK / f"webview2-{VERSION}.nupkg"
    if not path.is_file():
        with urllib.request.urlopen(URL, timeout=120) as r:
            data = r.read(60 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise RuntimeError("WebView2 下载文件校验失败")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise RuntimeError("请检查 WebView2 离线包版本及完整性")
    return path


def build(preview=False):
    out = WORK / ("wv-design" if preview else "wv-host")
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(package()) as archive:
        for source in LIBS:
            (out / Path(source).name).write_bytes(archive.read(source))
    exe = out / "DeskWindow.exe"
    compiler = (
        Path(os.environ["SystemRoot"])
        / "Microsoft.NET"
        / "Framework64"
        / "v4.0.30319"
        / "csc.exe"
    )
    flags = [
        str(compiler),
        "/nologo",
        "/target:winexe",
        "/platform:x64",
        "/optimize+",
        "/codepage:65001",
    ]
    flags += [
        "/r:" + v + ".dll"
        for v in ("System", "System.Core", "System.Windows.Forms", "System.Drawing")
    ]
    flags += ["/r:" + str(out / Path(v).name) for v in LIBS[:2]]
    flags += ["/win32icon:" + str(SRC / "studio" / "desk.ico"), "/out:" + str(exe)]
    if preview:
        flags += ["/define:DESIGN", str(WORK / "DesignWindow.cs")]
    subprocess.run([*flags, str(SRC / "DeskWindow.cs")], check=True)
    if not preview:
        allowed = {Path(x).name for x in LIBS} | {exe.name}
        if any(
            f.name not in allowed or f.is_symlink() or not f.is_file()
            for f in out.iterdir()
        ):
            raise RuntimeError("请检查 lab/wv-host 中是否有额外文件")
        shutil.copytree(SRC / "studio", WORK / "studio", dirs_exist_ok=True)
    print("Built", exe.name)


if __name__ == "__main__":
    build("--design" in sys.argv)
