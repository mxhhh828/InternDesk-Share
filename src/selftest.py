"""便携包自检。仅临时数据和内存邮件，不读账号令牌，不连接网络。"""

import json
from datetime import datetime, timedelta
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import desk
import post
import sources
import windows_io
from desk import Desk, config
from letters import analyze

JD = "华泰证券新能源行研实习生\n协助研究员跟踪产业链数据。\n硕士优先，大三以上，至少六个月。\n投递邮箱：sandbox@company.local\n邮件标题和附件统一命名为：姓名+学校+年级+到岗时间+实习时长"


class FakeSMTP:
    def __init__(self):
        self.letters = []

    def send_message(self, msg):
        self.letters.append(
            BytesParser(policy=policy.default).parsebytes(msg.as_bytes())
        )
        return {}


class Inbox:
    def __init__(self, ms):
        self.ms = ms

    def list(self):
        return "OK", [b'(\\Sent) "/" "Sent"']

    def select(self, name, readonly):
        assert readonly
        self.box = name
        return "OK", [b"1"]

    def uid(self, cmd, *args):
        if cmd == "search":
            return "OK", [b"1" if self.box == "INBOX" else b""]
        assert "BODY.PEEK" in args[-1]
        return "OK", [(b"1", m.as_bytes()) for m in self.ms]


def verify(base):
    base = Path(base)
    checks = []

    def check(condition, label):
        if not condition:
            raise ValueError("自检未通过 " + label)
        checks.append("通过  " + label)

    c = config(base)
    c.pop("到岗窗口", None)  # 下面的队列是隔离演练，不沿用使用者的筛选。
    pdf = (base / "简历.pdf").read_bytes()
    check(pdf.startswith(b"%PDF-") and b"%%EOF" in pdf[-2048:], "简历 PDF 头尾标记")
    check(
        post.protect(post.protect(b"local test"), False) == b"local test",
        "本机 Windows DPAPI 加解密",
    )
    with TemporaryDirectory() as folder:
        root = Path(folder)
        c.update(
            {
                "姓名": "测试人",
                "学校": "测试大学",
                "邮箱": "offline@163.com",
                "电话": "000",
                "年级": "大二",
                "专业": "统计学",
                "毕业": "2030年毕业",
                "到岗": "一月中下旬",
                "时长": "3~6个月",
                "写信偏好": [],
                "优先": "行研|投研|行业研究|股票研究",
                "金融机构": "证券|基金",
                "排除": "美团|互联网公司",
                "同邮箱排序": ["股票研究", "行业研究"],
                "仅自动投优先岗": False,
                "自动投递": True,
                "接收通知": "assistant@company.local",
                "助理日报时刻": "",
                "来源": [],
                "允许自动投递域名": ["company.local"],
                "已确认收件地址": [],
                "有效至": "2030-01-31",
                "发送时刻": ["09:00"],
                "休息日": [],
                "补班日": [],
                "微信通知名单": [],
                "补充放行规则": [],
                "独立群窗口": False,
                "独立群窗口名单": [],
                "群聊导出目录": "",
                "信任补充目录": True,
                "单日上限": 5,
            }
        )
        (root / "设置.json").write_text(json.dumps(c), encoding="utf8")
        (root / "简历.pdf").write_bytes(pdf)
        d = Desk(root)
        out = FakeSMTP()
        t = datetime(2027, 1, 4, 9, 1, tzinfo=sources.CN)
        with patch("desk.now", return_value=t):
            check(
                not desk.in_window(c, t - timedelta(days=1)) and desk.in_window(c, t),
                "周末和工作日时段",
            )
            (d.drop / "a.txt").write_text(JD, encoding="utf8")
            d.collect(c, True)
            d.collect(c, True)
            j = d.q("select * from jobs").fetchone()
            check(
                j["state"] == "待发"
                and d.q("select count(*) from jobs").fetchone()[0] == 1,
                "目录导入和跨轮去重",
            )
            check(
                "测试人+测试大学+大二+一月中下旬+3~6个月" == j["subject"]
                and j["filename"] == j["subject"] + ".pdf",
                "标题与附件命名",
            )
            check(
                "订单" in j["body"] and "2030年毕业" in j["body"],
                "岗位经历及毕业信息",
            )
            import asyncio

            import application_pdf
            import materials

            letter = application_pdf.render(c, j["role"], j["body"])
            rendered = asyncio.run(materials.render_page(letter, 1))
            check(
                rendered["pages"] == 1 and rendered["image"].startswith("iVBOR"),
                "离线生成独立中文求职信并预览一页 PDF",
            )
            check(
                analyze(JD.replace("华泰证券", "美团"), c, t.date())["state"] == "排除",
                "排除互联网雇主",
            )
            check(
                analyze(JD + "\n请抄送 other@company.local", c, t.date())["state"]
                == "待勘误",
                "多收件人拦截",
            )
            check(
                analyze(JD + "\n仅供咨询", c, t.date())["state"] == "待勘误",
                "咨询邮箱拦截",
            )
            d.scan(c, Inbox([]))
            d.send(c, out)
            d.send(c, out)
            check(len(out.letters) == 1, "隔离投递和重复执行")
            m = out.letters[0]
            a = next(m.iter_attachments())
            check(
                a.get_filename() == j["filename"] and a.get_payload(decode=True) == pdf,
                "中文附件名和 PDF 逐字节一致",
            )
            reply = EmailMessage()
            reply["Subject"] = "面试邀请"
            reply["From"] = "hr2@company.local"
            reply["In-Reply-To"] = m["Message-ID"]
            reply["Message-ID"] = "<fake-reply@company.local>"
            reply.set_content("私密测试原文")
            d.scan(c, Inbox([reply]))
            d.scan(c, Inbox([reply]))
            d.notify(c, out)
            d.notify(c, out)
            check(
                len(out.letters) == 2
                and "面试" in str(out.letters[1]["Subject"])
                and "私密测试原文" not in out.letters[1].get_content(),
                "跨邮箱回信匹配、提醒去重及隐私",
            )
            d.add(JD.replace("新能源", "消费").replace("sandbox", "timeout"))
            d.value("lastsend", "0")
            try:
                d.send(
                    c,
                    SimpleNamespace(
                        send_message=lambda m: (_ for _ in ()).throw(TimeoutError())
                    ),
                )
            except TimeoutError:
                pass
            check(
                d.pause.exists()
                and d.q("select state from jobs where id=2").fetchone()[0] == "待核实",
                "断线暂停与防重发",
            )
            check(
                windows_io.selected("微信", ["测试群", JD], ["测试群"])
                and not windows_io.selected("微信", ["其他群", JD], ["测试群"]),
                "微信通知白名单过滤（模拟）",
            )
            shared = "示例基金2027年实习生招聘\n【商品研究实习生】\n协助收集数据\n【股票研究实习生】\n数据和产业图谱\n【投递方式】\n简历投递邮箱:queue@company.local"
            d.add(shared)
            queue = d.q(
                "select role from jobs where addr='queue@company.local' and state='待发'"
            ).fetchall()
            check(len(queue) == 1 and "股票研究" in queue[0][0], "同邮箱多岗排序")
            check(d.q("pragma integrity_check").fetchone()[0] == "ok", "临时台账完整性")
            import status

            target = root / "运行检查.txt"
            status.save(d, c, target)
            check(
                c["邮箱"] not in target.read_text(encoding="utf-8-sig"), "脱敏诊断导出"
            )
            import transfer

            with TemporaryDirectory() as output, patch("transfer.copy_runtime"):
                location = Path(output) / "临时备份.fjd"
                dest = Path(output) / "恢复目录"
                code = transfer.export(d, location)
                counts = transfer.restore(root, location, code, dest)
                check(
                    counts["jobs"] == d.q("select count(*) from jobs").fetchone()[0]
                    and (dest / "暂停投递.flag").exists()
                    and not config(dest)["自动投递"]
                    and not (dest / "运行记录" / "本机授权.bin").exists(),
                    "加密备份与隔离恢复",
                )
            import studio_api
            import studio_terms
            import wechat_articles

            demo = studio_api.Service(d, lambda: t)
            snap = demo.dispatch("view", {})
            pick = studio_terms.preset("winter", 2027)
            data = demo.dispatch(
                "arrival-set",
                {**pick, "version": snap["arrival"]["version"], "confirmed": True},
            )
            check(
                data["arrival"]["start"] == "2027-01-01"
                and data["arrival"]["end"] == "2027-02-28",
                "选择寒假到岗时间",
            )
            preview = demo.dispatch(
                "intake-preview",
                dict(
                    wechat=True,
                    text="\n---\n".join(
                        JD.replace("sandbox@", f"trial{k}@") + "\n" + line
                        for k, line in enumerate(
                            [
                                "2027年1月20日到岗。",
                                "暑期实习，2027年6月到岗。",
                                "具体时间面议。",
                            ]
                        )
                    ),
                ),
            )
            check(
                [r["arrival"]["status"] for r in preview["items"]]
                == ["match", "miss", "check"],
                "分别识别到岗合适、不符和待确认",
            )
            rows = demo.dispatch("intake-save", dict(nonce=preview["nonce"]))[
                "snapshot"
            ]
            check(len(rows["wechat"]["ids"]) >= 3, "微信粘贴预览与来源追踪")
            url = "https://mp.weixin.qq.com/s/WeChatTestListing"
            check(
                wechat_articles.links("群内转发 " + url + "?from=share\n" + url)
                == [url],
                "公众号公开链接去重",
            )
            cfg = config(root)
            cfg.update(独立群窗口=True, 独立群窗口名单=["示例群"])
            pair = [
                ("示例群", JD.replace("sandbox@", "visible@") + "\n2027年1月20日到岗。")
            ]
            with patch(
                "windows_io.visible_groups", return_value=(pair, {"示例群": ""})
            ):
                d.chats(cfg)
                d.chats(cfg)
            check(
                d.q(
                    "select count(*) from jobs where src='微信独立窗口 · 示例群'"
                ).fetchone()[0]
                == 1,
                "模拟群消息重复检查与去重",
            )
            import wx_lens
            import wx_watch
            import wx_walk
            from wx_surface import binary

            fake = "示例投资实习群"
            saved = demo.dispatch(
                "wx-watch-save",
                dict(
                    groups=[fake],
                    accounts=["示例岗位日报"],
                    times=["08:30"],
                    enabled=False,
                    version="",
                    confirmed=True,
                ),
            )
            check(
                not saved["watch"]["enabled"]
                and len(saved["watch"]["rows"]) == 2
                and not wx_watch.due(d, t),
                "主窗口接收名单及手动默认值",
            )
            check(
                wx_lens.split_title(fake + "（300）") == fake
                and not wx_lens.split_title(fake)
                and wx_lens.message_day("昨天 09:30", t)
                == t.date() - timedelta(days=1),
                "主窗口完整群名、人数与消息日期",
            )
            trial = JD.replace("新能源", "电子元件").replace("sandbox", "weixin")

            def demo_check(sess):
                for _ in range(2):
                    sess.ingest("group", fake, body=trial, single_bubble=True)
                sess.record("group", fake)

            session = wx_watch.run(d, "all", clock=lambda: t, driver=demo_check)
            check(
                session["added"] == 1
                and len(session["rows"][0]["ids"]) == 1
                and d.q(
                    "select state from jobs where id=?", (session["rows"][0]["ids"][0],)
                ).fetchone()[0]
                == "待勘误",
                "主窗口本地收录、去重和强制待勘误（模拟）",
            )
            before = d.q("select count(*) from jobs").fetchone()[0]

            def fragments(sess):
                for text in (
                    "2.在研究员的指导下，学习撰写行业研究报告。\n任职要求：具备金融知识，有行研实习经验者优先。",
                    "依托资管平台，提供完整的实习带教管理与培训体系。\n日常补贴福利：提供实习补贴。",
                ):
                    sess.ingest(
                        "group",
                        fake,
                        body=text + "\n简历投递：demo@example.invalid",
                        single_bubble=True,
                    )
                sess.record("group", fake)

            repair = wx_watch.run(
                d,
                "one",
                clock=lambda: t,
                driver=fragments,
                version=saved["watch"]["version"],
                index=0,
            )
            row = repair["rows"][0]
            check(
                repair["added"] == 0
                and row["missing"] == 2
                and not row["problemIds"]
                and row["ids"] == session["rows"][0]["ids"]
                and d.q("select count(*) from jobs").fetchone()[0] == before,
                "群消息残缺标题过滤与单来源补查（模拟）",
            )
            check(
                wx_walk.eligible("某证券研究所招聘实习生")
                and not wx_walk.eligible("培训课程")
                and binary().is_file(),
                "主窗口组件完整性与公众号招聘识别（离线）",
            )
        d.close()
    if getattr(__import__("sys"), "frozen", False):
        import local_ocr

        check(
            windows_io.visible_groups([]) == ([], {}),
            "独立群窗口组件启动（空名单，无读取）",
        )
        check(local_ocr.engine() is not None, "离线图片识别模型加载")
    (base / "自检结果.txt").write_text(
        "\n".join(checks) + "\n全程离线，无真实收发。\n", encoding="utf8"
    )
