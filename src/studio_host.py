"""连接独立的 WebView2 视图。单向队列的两端分别只处理本地 JSON 和界面线程内的业务动作。"""

import json
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from contextlib import contextmanager

import catalog
import desk
import import_desk
import intake
import studio_api
import studio_notice
import studio_settings


def program():
    if getattr(sys, "frozen", False):
        return desk.ASSETS / "window" / "DeskWindow.exe"
    return desk.ASSETS.parent / "lab" / "wv-host" / "DeskWindow.exe"


def start(app, *, tray=False):
    target = program()
    if not target.is_file():
        return False
    try:
        bridge = Window(app, target, tray=tray)
        app.studio = bridge
        return True
    except OSError:
        return False


class Window:
    def __init__(self, app, target, *, tray=False):
        self.app = app
        self.service = studio_api.Service(
            app.d, running=self.running, progress=lambda: getattr(app, "web_step", None)
        )
        self.incoming = queue.Queue(150)
        self.out = queue.Queue(120)
        self.loaded = False
        self.ending = False
        self.reading = False
        self.default = False
        self.proposed = None
        self.last_seen = None
        self.track = 0.0
        self.alerts = studio_notice.DeskAlerts(app.d)
        self.proc = subprocess.Popen(
            [str(target)] + (["--tray"] if tray else []),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=target.parent,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        self.app.home.hide()
        self.app.w.withdraw()
        self.app.w.protocol("WM_DELETE_WINDOW", self.back)
        threading.Thread(target=self.reader, daemon=True).start()
        threading.Thread(target=self.writer, daemon=True).start()
        app.w.after(20, self.drain)

    def running(self):
        a = self.app
        return [
            s
            for value, s in (
                (a.web_busy, "网页"),
                (a.chats_busy, "微信"),
                (getattr(a, "watch_busy", False), "微信主窗口"),
                (a.files_busy, "文件"),
                (a.busy, "邮箱"),
                (self.reading, "文件识别"),
            )
            if value
        ]

    def reader(self):
        try:
            with self.proc.stdout as output:
                while line := output.readline(12582913):
                    if len(line) > 12582912 or not line.endswith(b"\n"):
                        break
                    self.incoming.put(json.loads(line))
        except (OSError, ValueError):
            pass
        finally:
            self.incoming.put(None)

    def writer(self):
        try:
            with self.proc.stdin as stream:
                while (value := self.out.get()) is not None:
                    raw = (
                        value
                        if isinstance(value, str)
                        else json.dumps(
                            value,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                    )
                    stream.write(raw.encode("utf-8") + b"\n")
                    stream.flush()
        except (ValueError, OSError, TypeError):
            self.incoming.put(None)

    def emit(self, payload):
        try:
            self.out.put_nowait(payload)
        except queue.Full:
            self.incoming.put_nowait(None)

    def wake(self):
        self.last_seen = False if self.loaded else None
        self.track = 0.0

    def result(self, mode, err):
        self.wake()
        if mode.startswith(("watch_all/", "watch_one/", "watch_discover/")):
            self.emit("!wx-ready")
        if (
            mode == "test"
            or err
            and mode not in ("pulse", "web", "chats", "files")
            or mode == "mail"
        ):
            text = err or (
                "收发登录正常。没有发送测试邮件。"
                if mode == "test"
                else "查信完成，请查看最新回信。"
            )
            self.emit(dict(event="message", text=text, bad=bool(err), mode=mode))
        elif (
            mode.startswith(
                (
                    "watch_all/",
                    "watch_discover/",
                    "watch_probe/",
                    "watch_page/",
                    "watch_one/",
                )
            )
            and not err
        ):
            import wx_watch

            state = wx_watch.brief(self.app.d, desk.now())
            text = state.get("reason") or state.get("stage") or "微信检查已结束"
            self.emit(
                dict(
                    event="message",
                    text=text,
                    bad=state.get("stage") == "本次未完成",
                    mode="watch",
                )
            )
        elif mode in ("chats_wx", "web_wx") and not err:
            text = (
                "本轮检查结束，请在「接入状态」和「公众号文章」查看结果"
                if mode == "chats_wx"
                else "本轮检查结束，请在「公众号文章」查看岗位或补录原文"
            )
            self.emit(dict(event="message", text=text, bad=False, mode=mode))
        elif mode in ("web_now", "files_now") and not err:
            self.emit(
                dict(
                    event="message",
                    text="网页检查完成" if mode == "web_now" else "补充目录检查完成",
                    bad=False,
                    mode=mode,
                )
            )

    def back(self):
        self.app.w.withdraw()
        self.app.home.hide()
        self.emit("!focus")
        self.wake()

    def fallback(self):
        self.app.studio = None
        self.app.w.protocol("WM_DELETE_WINDOW", self.app.quit)
        self.app.w.deiconify()
        self.app.home.show()
        self.app.w.lift()
        if not self.default:
            self.app.d.log(
                "新版界面暂不可用，已进入兼容视图。请检查本机 Microsoft Edge WebView2 运行时。"
            )

    def native(self, p):
        a = self.app
        mode = p["panel"]
        pages = {
            "jobs": 0,
            "replies": 1,
            "account": 2,
            "feeds": 3,
            "logs": 4,
            "issues": 5,
            "health": 6,
            "writing": 7,
            "backup": 8,
        }
        if mode in pages:
            a.w.deiconify()
            a.home.navigate(pages[mode])
            a.w.lift()
            a.w.focus_force()
            return True
        if mode == "record":
            a.edit(int(p["id"]))
        elif mode == "export":
            a.export()
        elif mode == "history":
            a.history()
        elif mode == "resume":
            a.resume_version()
        elif mode == "health-report":
            a.health_export()
        elif mode == "agenda":
            import follow_ui

            follow_ui.job_schedule(a, int(p["id"]), a.w)
        elif mode == "cal":
            a.home.run("跟进/进行中")
        elif mode == "manage":
            a.home.run("来源管理")
        else:
            raise ValueError("没有这个工具")
        return True

    @contextmanager
    def picker(self):
        """让用户主动调起的 Windows 文件选择框显示在独立桌面视图前方。"""
        import tkinter as tk

        owner = tk.Toplevel(self.app.w)
        try:
            owner.title("投递台")
            owner.attributes("-alpha", 0.01)
            owner.attributes("-topmost", True)
            owner.geometry("2x2+2+2")
            owner.update_idletasks()
            owner.lift()
            owner.focus_force()
            yield owner
        finally:
            owner.destroy()
            self.emit("!focus")

    def resume_ops(self, op, p):
        from tkinter import filedialog

        import resumes

        a = self.app
        if op == "resume-stats":
            digest = resumes.fingerprint(resumes.current(a.d))
            folder = a.d.data / "简历留档"
            return dict(
                fingerprint=digest[:12],
                size=(a.root / "简历.pdf").stat().st_size if digest else 0,
                option=(a.root / "可选简历" / "仅修正两处笔误.pdf").exists(),
                versions=[
                    f.name
                    for f in sorted(folder.glob("*.pdf"), reverse=True)
                    if not f.is_symlink()
                    and f.is_file()
                    and f.resolve().parent == folder.resolve()
                ][:50]
                if folder.exists() and folder.resolve().parent == a.d.data.resolve()
                else [],
            )
        if op == "resume-propose":
            self.proposed = None
            if p.get("kind") == "optional":
                path = a.root / "可选简历" / "仅修正两处笔误.pdf"
            elif p.get("kind") == "prior":
                if p.get("item") not in self.resume_ops("resume-stats", {})["versions"]:
                    raise ValueError("该留档已变更，请刷新")
                path = a.d.data / "简历留档" / p["item"]
            else:
                with self.picker() as owner:
                    path = filedialog.askopenfilename(
                        parent=owner,
                        title="选择个人 PDF 简历",
                        filetypes=[("简历 PDF", "*.pdf")],
                    )
                if not path:
                    return None
            plan = resumes.prepare(a.d, path)
            token = secrets.token_urlsafe(12)
            self.proposed = (token, plan)
            return dict(
                nonce=token,
                file=plan.source.name,
                pages=plan.pages,
                version=plan.digest[:12],
                previous=plan.previous[:12],
                match=plan.name_seen,
            )
        if not self.proposed or p.get("nonce") != self.proposed[0]:
            raise ValueError("请重新选择要使用的简历")
        plan = self.proposed[1]
        if op == "resume-preview":
            if resumes.prepare(a.d, plan.source) != plan:
                raise ValueError("简历内容已更新，请重新选择")
            os.startfile(plan.source)
            return True
        if op == "resume-change" and p.get("confirmed") is True:
            self.proposed = None
            count, _ = resumes.switch(a.d, plan)
            return dict(held=count, snapshot=self.service.refresh())
        raise ValueError("请预览简历后再确认")

    def launch(self, p):
        url = p.get("url")
        s = self.service
        c = desk.config(self.app.root)
        if p.get("kind") == "source":
            ch = s.view.channels.get(p.get("id"))
            approved = ch and ch.web and ch.kind != "订阅" and ch.url == url
        elif p.get("kind") in ("issue", "article"):
            sql = (
                "select target from issues where rowid=?"
                if p["kind"] == "issue"
                else "select url from articles where rowid=?"
            )
            record = self.app.d.q(sql, (p.get("id"),)).fetchone()
            approved = record and record[0] == url
        else:
            item = studio_api.full_job(self.app.d, c, s.view, p.get("id"))
            approved = url == item["source"] or any(
                x["url"] == url for x in item["links"]
            )
        if not approved or not studio_api.safe(url, c):
            raise ValueError("不能打开该地址，请先在原文核对")
        if not webbrowser.open(url, new=2):
            raise OSError("请检查电脑的默认浏览器")
        return True

    def call(self, op, p):
        a = self.app
        if op == "loaded":
            self.loaded = True
            self.emit("!loaded")
            self.track = 0.0
            return True
        if op == "tray":
            self.emit("!tray")
            return True
        if op == "exit":
            self.ending = True
            a.stopping.set()
            return self.running()
        if op == "classic":
            self.default = True
            self.emit("!classic")
            return True
        if op == "native":
            return self.native(p)
        if op.startswith("resume-"):
            return self.resume_ops(op, p)
        if op == "doc-pick":
            from tkinter import filedialog

            import materials

            if p.get("kind") not in materials.TYPES:
                raise ValueError("请先选择要补充的材料类型")
            self.service.document = None
            with self.picker() as owner:
                path = filedialog.askopenfilename(
                    parent=owner,
                    title="只为这份申请选择" + materials.TYPES[p["kind"]],
                    filetypes=[("PDF 文件", "*.pdf")],
                )
            if not path:
                return None
            return self.service.propose_doc(
                p, desk.config(a.root), materials.from_local(a.d, p, path)
            )
        if op == "sample-local":
            from tkinter import filedialog

            import studio_writing

            with self.picker() as owner:
                files = filedialog.askopenfilenames(
                    parent=owner,
                    title="选择本人此前的求职邮件",
                    filetypes=[("已发邮件", "*.eml")],
                )
            return studio_writing.samples(files, desk.config(a.root)) if files else None
        if op in ("login", "unhook", "ack"):
            import post

            if a.busy:
                raise ValueError("邮箱正在工作，请稍后再试")
            with a.d.lock():
                c = desk.config(a.root)
                studio_settings.match(p, c)
                if op == "login":
                    code = p.pop("token", "")
                    if not isinstance(code, str):
                        raise ValueError("请从网易邮箱生成客户端授权码")
                    if a.d.secret.exists() and p.get("confirmed") is not True:
                        raise ValueError("请先确认更换授权")
                    post.set_secret(a.d.secret, code.strip())
                    a.d.value("auth_test", "")
                    if c["自动投递"]:
                        a.d.pause.touch()
                elif op == "unhook":
                    if p.get("confirmed") is not True:
                        raise ValueError("请先确认断开邮箱")
                    a.d.pause.touch()
                    a.d.secret.unlink(missing_ok=True)
                    a.d.value("auth_test", "")
                    a.d.log("已断开本机邮箱并暂停投递")
                else:
                    if (
                        p.get("confirmed") is not True
                        or not a.d.value("hist_checked")
                        or a.d.value("hist")
                        or a.d.value("hist_retry")
                        or not a.d.value("auth_test")
                    ):
                        raise ValueError("请先完成查信，确认邮箱没有已发送目录")
                    a.d.value("history_ack", 1)
                    a.d.log("人工确认历史已补齐")
            if op == "login":
                a.work("test")
            return self.service.refresh()
        if op == "wx-watch-run":
            import wx_watch

            if a.watch_busy:
                raise ValueError("微信主窗口正在检查。")
            mode = p.get("mode")
            version = wx_watch.validate_mode(
                a.d,
                mode,
                p.get("confirmed"),
                desk.now(),
                p.get("version", ""),
                index=p.get("index"),
            )
            suffix = "/" + str(p["index"]) if mode == "one" else ""
            a.web("watch_" + mode + "/" + version + suffix)
            snap = self.service.refresh()
            if not snap["watch"]["busy"]:
                snap["watch"].update(busy=True, stage="正在连接微信")
            return snap
        if op == "wx-pull":
            if a.chats_busy:
                raise ValueError("微信检查正在进行。请稍后查看结果。")
            a.web("chats_wx")
            return self.service.refresh()
        if op == "choose-chat":
            from tkinter import filedialog

            with self.picker() as owner:
                return str(
                    filedialog.askdirectory(
                        parent=owner, title="选择仅存放群聊导出的文件夹", mustexist=True
                    )
                    or ""
                )
        if op == "notice-access":
            import asyncio

            import windows_io

            asyncio.run(windows_io.notices([], True))
            return True
        if op == "article-retry":
            if getattr(a, "web_busy", False):
                raise ValueError("文章或订阅正在检查，请在本轮结束后重试。")
            with a.d.lock("web.lock"):
                r = a.d.q(
                    "select url from articles where rowid=? and state<>'完成'",
                    (p["id"],),
                ).fetchone()
                if not r:
                    raise ValueError("记录已更新，请先刷新")
                a.d.q(
                    "update articles set retry=0,attempts=0,state='待采集' where rowid=?",
                    (p["id"],),
                )
                a.d.issue(r[0])
            a.web("web_wx" if intake.host(r[0]) == "mp.weixin.qq.com" else "web")
            return True
        if op == "launch":
            return self.launch(p)
        if op == "provider-guide":
            from assistant_providers import APIS

            service = APIS.get(str(p.get("provider")))
            if not service or not webbrowser.open(service.docs, new=2):
                raise ValueError("无法打开官方说明，请检查默认浏览器")
            return True
        if op == "webmail":
            if not webbrowser.open("https://mail.163.com/", new=2):
                raise OSError("请检查电脑的默认浏览器")
            return True
        if op == "web-folder":
            import web_material

            path = web_material.request(a.d, desk.config(a.root), "web-pdf", p)
            os.startfile(os.path.dirname(path["path"]))
            return True
        if op == "calendar-save":
            from tkinter import filedialog

            import calendar_file
            import studio_follow

            item = studio_follow.current(a.d, p)
            with self.picker() as owner:
                path = filedialog.asksaveasfilename(
                    parent=owner,
                    title="单项日程 · 请使用新文件名",
                    defaultextension=".ics",
                    initialfile=f"跟进-{item['id']}-v{item['version']}.ics",
                    filetypes=[("日历文件", "*.ics")],
                    confirmoverwrite=False,
                )
            if not path:
                return False
            calendar_file.write(a.d, item, desk.now(), path)
            return True
        if op == "open":
            path = {
                "pdf": a.root / "简历.pdf",
                "drop": a.d.drop,
                "guide": a.root / "使用手册.html",
            }.get(p.get("kind")) or studio_settings.companion(a.d, p.get("kind"))
            if not path or not path.exists():
                raise ValueError("本机没有对应文件，请先完整解压便携包")
            os.startfile(path)
            return True
        if op in ("mail", "test"):
            if a.busy:
                raise ValueError("邮箱正在处理上一轮任务，请稍后再试")
            if not a.d.secret.exists():
                raise ValueError("请先在设置里保存 163 客户端授权码")
            a.work(op)
            return self.running()
        if op == "collect":
            a.work("collect")
            return self.running()
        if op == "channel-work":
            channel = p.get("channel")
            if a.web_busy:
                raise ValueError("网页正在采集中，稍后可以单独重查")
            if (
                channel not in self.service.view.channels
                or not self.service.view.channels[channel].web
            ):
                raise ValueError("请选择一个网站或订阅源")
            catalog.entry(desk.config(a.root), channel)
            a.web("web_one/" + channel)
            return self.running()
        if op == "suspend":
            if p.get("pause") is True:
                a.d.pause.touch()
                a.d.log("工作台已暂停简历投递")
            elif p.get("pause") is False and p.get("confirmed") is True:
                a.d.pause.unlink(missing_ok=True)
                a.d.log("工作台已解除暂停")
            else:
                raise ValueError("请确认要切换的状态")
            return self.service.refresh()
        if op == "window-prefs":
            if type(p.get("enabled")) is not bool:
                raise ValueError("请检查状态栏设置")
            a.d.value("studio.alerts", "on" if p["enabled"] else "off")
            self.wake()
            return self.service.refresh()
        result = self.service.dispatch(op, p)
        if op == "intake-save" and result["web"] and not a.web_busy:
            a.web("web_wx" if result.get("wechat") else "web")
        return result

    def extract(self, req):
        if self.reading:
            raise ValueError("请等待上一份文件处理完成")
        age = desk.config(self.app.root)["来源有效天数"]
        self.reading = True

        def worker():
            try:
                if req["op"] == "wx-discover":
                    import windows_io

                    result = windows_io.discover_groups()
                else:
                    result = import_desk.extract(req["params"], desk.now(), age)
                self.emit(dict(id=req["id"], data=result))
            except Exception as exc:
                self.emit(dict(id=req["id"], error=desk.describe(exc)))
            finally:
                self.reading = False

        threading.Thread(target=worker, daemon=True).start()

    def online_words(self, req):
        if self.reading or self.app.busy:
            raise ValueError("请等待上一项任务完成")
        if not self.app.d.secret.exists() or req["params"].get("confirmed") is not True:
            raise ValueError("先登录并确认读取最近的求职邮件")
        self.reading = True

        def worker():
            from contextlib import closing

            import mail_guard
            import post
            import style_samples

            try:
                with closing(desk.Desk(self.app.root)) as d, d.lock():
                    c = desk.config(d.root)
                    problem = mail_guard.blocked(d, "IMAP", desk.now(), True)
                    if problem:
                        raise ValueError(problem)
                    with mail_guard.session(
                        d, "IMAP", c, post.secret(d.secret), desk.now
                    ) as client:
                        result = style_samples.online(client, c)
                    self.emit(dict(id=req["id"], data=result))
            except Exception as exc:
                self.emit(dict(id=req["id"], error=desk.describe(exc)))
            finally:
                self.reading = False

        threading.Thread(target=worker, daemon=True).start()

    def drain(self):
        a = self.app
        for _ in range(25):
            try:
                req = self.incoming.get_nowait()
            except queue.Empty:
                break
            if req is None:
                self.service.lock_assistant()
                self.emit(None)
                if self.ending:
                    return self.wait_close()
                self.fallback()
                return
            if not isinstance(req, dict):
                continue
            if req.get("system") == "ai-lock":
                self.service.lock_assistant()
                self.emit(dict(event="ai-locked"))
                continue
            if req.get("system") in ("shutdown", "close"):
                self.service.lock_assistant()
                a.stopping.set()
                self.ending = True
                continue
            if self.ending:
                continue
            if (
                type(req.get("id")) is not int
                or not isinstance(req.get("params"), dict)
                or not isinstance(req.get("op"), str)
            ):
                continue
            try:
                if req["op"] in ("intake-file", "wx-discover"):
                    self.extract(req)
                    continue
                if req["op"] == "sample-online":
                    self.online_words(req)
                    continue
                result = self.call(req["op"], req["params"])
                self.emit(dict(id=req["id"], data=result))
            except Exception as exc:
                self.emit(dict(id=req["id"], error=desk.describe(exc)))
        if self.ending:
            self.service.lock_assistant()
            return self.wait_close()
        if self.loaded and time.monotonic() >= self.track:
            self.track = time.monotonic() + 1.75
            if self.service.assistant and self.service.assistant.tick():
                self.emit(dict(event="ai-locked"))
            try:
                tag = (
                    a.home.fingerprint(),
                    a.d.value("wx-main/status"),
                    a.d.value("wx-main/stop"),
                )
                if self.last_seen != tag:
                    if self.last_seen is not None:
                        self.emit(dict(event="changed"))
                    for payload in self.alerts.read(
                        desk.now(), force=self.last_seen is False
                    ):
                        self.emit(payload)
                    self.last_seen = tag
            except OSError:
                pass
        a.w.after(28 if self.loaded else 20, self.drain)

    def wait_close(self):
        if self.running():
            self.app.w.after(240, self.wait_close)
            return
        self.emit("!exit")
        self.emit(None)
        self.app.d.close()
        self.app.w.after(250, self.app.w.destroy)
