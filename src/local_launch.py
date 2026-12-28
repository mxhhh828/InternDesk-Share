"""电脑上的启动方式，仅生成路径与运行状态，不改系统启动项或任务。"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

from letters import key

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
create = kernel.CreateEventW
create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
create.restype = wintypes.HANDLE
poll = kernel.WaitForSingleObject
poll.argtypes = (wintypes.HANDLE, wintypes.DWORD)
poll.restype = wintypes.DWORD
close_handle = kernel.CloseHandle
close_handle.argtypes = (wintypes.HANDLE,)
close_handle.restype = wintypes.BOOL
signal = kernel.SetEvent
signal.argtypes = (wintypes.HANDLE,)
signal.restype = wintypes.BOOL


class WindowGuard:
    """同一个登录会话、同一个数据目录，双击仅唤起现有面板。无常驻服务。"""

    def __init__(self, folder, *, family="desktop"):
        leaf = key(os.path.normcase(str(Path(folder).resolve())))
        self.name = "Local\\InternDesk-" + family + "-" + leaf
        self.handle = None
        self.first = False

    def __enter__(self):
        ctypes.set_last_error(0)
        handle = create(None, False, False, self.name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        self.handle = handle
        self.first = error != 183  # ERROR_ALREADY_EXISTS
        return self

    def show(self):
        if self.handle and not signal(self.handle):
            raise ctypes.WinError(ctypes.get_last_error())

    def requested(self):
        return bool(self.handle) and poll(self.handle, 0) == 0

    def watch(self, app):
        if app.stopping.is_set():
            return
        if self.requested():
            if app.studio:
                app.studio.emit("!focus")
                app.studio.wake()
            else:
                app.w.deiconify()
                app.w.lift()
        app.w.after(450, self.watch, app)

    def __exit__(self, *_):
        if self.handle:
            handle, self.handle = self.handle, None
            close_handle(handle)


def record(d, outcome, at, started=""):
    d.value(
        "startup/last",
        json.dumps(dict(at=at, outcome=outcome, started=started), ensure_ascii=False),
    )


def single(d, stamp):
    """--once 重复启动时，已有的单次运行继续处理。只记录本地状态，不复制联系方式。"""
    with WindowGuard(d.root, family="once") as active:
        if not active.first:
            return "running"
        start = stamp()
        record(d, "started", start, start)
        try:
            d.run("tick")
        except BaseException:
            record(d, "error", stamp(), start)
            raise
        record(d, "done", stamp(), start)
        return "done"


def options(d):
    packaged = bool(getattr(sys, "frozen", False))
    program = Path(sys.executable).resolve()
    prefix = [] if packaged else [str(Path(__file__).with_name("app.py").resolve())]
    if not packaged and program.with_name("pythonw.exe").exists():
        program = program.with_name("pythonw.exe")

    def mode(arg):
        args = prefix + [arg]
        return dict(
            program=str(program),
            params=subprocess.list2cmdline(args),
            folder=str(d.root.resolve()),
            line=subprocess.list2cmdline([str(program), *args]),
        )

    status = {}
    try:
        saved = json.loads(d.value("startup/last") or "{}")
        if isinstance(saved, dict) and saved.get("outcome") in (
            "started",
            "error",
            "done",
        ):
            status = {
                k: str(saved.get(k, ""))[:40] for k in ("outcome", "at", "started")
            }
    except (ValueError, TypeError):
        pass
    return dict(
        tray=mode("--tray"), once=mode("--once"), last=status, packaged=packaged
    )
