"""不覆盖式换机。导出时只读 SQLite 一致快照，恢复时仅写新目录。"""

import base64
import contextlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

import catalog
import work_flow
from desk import Desk, config, stamp

MAGIC = b"InternDesk/1\n"
TABLES = (
    "jobs",
    "history",
    "alerts",
    "reply_meta",
    "job_sources",
    "followups",
    "calendar_keys",
    "hand_dates",
    "progress_events",
    "reply_original",
    *work_flow.TABLES,
)
MAX_PAYLOAD = 64 * 1024 * 1024
MAX_FILE = 90 * 1024 * 1024
FIELDS = (
    "姓名",
    "学校",
    "专业",
    "电话",
    "邮箱",
    "年级",
    "毕业",
    "到岗",
    "到岗窗口",
    "时长",
    "每周",
    "城市",
    "称呼",
    "结尾",
    "写信偏好",
    "信件篇幅",
    "已确认收件地址",
    "仅自动投优先岗",
    "发送时刻",
    "窗口分钟",
    "单日上限",
    "有效至",
    "休息日",
    "补班日",
    "查信分钟",
    "抓取分钟",
    "来源有效天数",
    "优先",
    "金融机构",
    "排除",
    "允许自动投递域名",
    "同邮箱排序",
)
GUIDES = (
    "先读我.txt",
    "使用手册.html",
    "第三方声明.txt",
    "自检.cmd",
    "AI 接入提示词.txt",
)


def safe_pdf(data):
    if not (
        data.startswith(b"%PDF-")
        and b"%%EOF" in data[-2048:]
        and len(data) <= 15 * 1024 * 1024
    ):
        raise ValueError("简历 PDF 文件失效或过大")


def snapshot(d):
    with d.lock():
        c = config(d.root)
        pdf = (d.root / "简历.pdf").read_bytes()
        safe_pdf(pdf)
        result = {
            "schema": 1,
            "created": stamp(),
            "settings": {k: c[k] for k in FIELDS if k in c},
            "resume": base64.b64encode(pdf).decode("ascii"),
        }
        d.q("begin")
        try:
            if d.q("pragma quick_check").fetchone()[0] != "ok":
                raise ValueError("原台账检查失败，已取消备份")
            size = len(result["resume"])
            for table in TABLES:
                rows = []
                for row in d.q("select * from " + table):
                    size += (
                        sum(
                            len(x.encode("utf8")) if isinstance(x, str) else 8
                            for x in row
                        )
                        + 160
                    )
                    if size > MAX_PAYLOAD or len(rows) >= 50000:
                        raise ValueError("台账过大，无法一次导出")
                    rows.append(dict(row))
                result[table] = rows
        finally:
            d.q("rollback")
    return result


def export(d, destination):
    destination = Path(destination)
    if destination.suffix.lower() != ".fjd" or destination.exists():
        raise ValueError("请选择未使用的 .fjd 文件名，不会覆盖旧文件")
    data = snapshot(d)
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    if len(encoded) > MAX_PAYLOAD:
        raise ValueError("台账超过 64 MiB，无法一次导出")
    recovery_key = Fernet.generate_key()
    token = Fernet(recovery_key).encrypt(encoded)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "snapshot.fjd"
        with stage.open("xb") as f:
            f.write(MAGIC)
            f.write(token)
            f.flush()
            os.fsync(f.fileno())
        if read(stage, recovery_key.decode()) != data:
            raise ValueError("备份校验失败")
        if destination.exists():
            raise FileExistsError("文件已存在")
        stage.rename(destination)
    return recovery_key.decode("ascii")


def read(path, recovery_key):
    path = Path(path)
    if not 0 < path.stat().st_size <= MAX_FILE:
        raise ValueError("备份大小异常")
    with path.open("rb") as f:
        if f.read(len(MAGIC)) != MAGIC:
            raise ValueError("文件类型不符")
        encrypted = f.read(MAX_FILE + 1)
    if len(encrypted) > MAX_FILE:
        raise ValueError("备份大小异常")
    try:
        if (
            base64.urlsafe_b64encode(
                base64.b64decode(encrypted, altchars=b"-_", validate=True)
            )
            != encrypted
        ):
            raise ValueError("备份不完整")
        decoded = Fernet(recovery_key.strip().encode("ascii")).decrypt(encrypted)
    except (ValueError, InvalidToken, UnicodeError):
        raise ValueError("恢复码不正确或文件损坏") from None
    if len(decoded) > MAX_PAYLOAD:
        raise ValueError("备份内容过大")
    data = json.loads(decoded)
    if isinstance(data, dict):
        data.setdefault("reply_meta", [])
        data.setdefault("job_sources", [])
        data.setdefault("followups", [])
        data.setdefault("calendar_keys", [])
        data.setdefault("hand_dates", [])
        data.setdefault("progress_events", [])
        data.setdefault("reply_original", [])
        for table in work_flow.TABLES:
            data.setdefault(table, [])
    if (
        not isinstance(data, dict)
        or data.get("schema") != 1
        or not isinstance(data.get("settings"), dict)
        or not set(data["settings"]).issubset(FIELDS)
        or any(
            not isinstance(data.get(t), list) or len(data[t]) > 50000 for t in TABLES
        )
    ):
        raise ValueError("不支持的备份结构或版本")
    return data


def transfer_rows(db, data):
    db.q("begin immediate")
    try:
        for table in TABLES:
            columns = [r[1] for r in db.q("pragma table_info(" + table + ")")]
            sql = (
                "insert into "
                + table
                + " ("
                + ",".join(columns)
                + ") values ("
                + ",".join("?" for _ in columns)
                + ")"
            )
            for row in data[table]:
                if (
                    not isinstance(row, dict)
                    or set(row) != set(columns)
                    or any(type(v) not in (str, int, type(None)) for v in row.values())
                ):
                    raise ValueError("备份字段与本版不符，未写入")
                db.q(sql, tuple(row[k] for k in columns))
        db.q(
            "update jobs set state='待核实',reason='换机时状态未定，先核对已发送' where state='发送中'"
        )
        db.q(
            "update jobs set state='待勘误',reason='换机后请核对个人安排、原文与投递历史' where state='待发'"
        )
        db.q("update alerts set state='仅本机' where state='待通知'")
        db.q("""update followups set notice=case when notice='待提醒' then '仅本机' else notice end,
             receiver='',version=version+1""")
        db.q("commit")
    except BaseException:
        db.q("rollback")
        raise
    if db.q("pragma integrity_check").fetchone()[0] != "ok":
        raise ValueError("恢复台账校验失败，请保留原目录")
    for table in TABLES:
        if db.q("select count(*) from " + table).fetchone()[0] != len(data[table]):
            raise ValueError("恢复记录数不符，请保留原目录")
    db.pause.touch()
    db.log("已恢复加密台账。请重新配置邮箱、助理、私有渠道并核实历史。")


def copy_runtime(root, stage):
    if not getattr(sys, "frozen", False):
        return
    shutil.copyfile(Path(sys.executable), stage / "InternDesk.exe")
    source = Path(sys.executable).parent / "_internal"
    if stage.is_relative_to(source) or source.is_symlink():
        raise ValueError("请选择程序文件夹以外的新位置")
    shutil.copytree(source, stage / "_internal")
    for name in GUIDES:
        if (root / name).is_file():
            shutil.copyfile(root / name, stage / name)


def restore(root, path, recovery_key, destination):
    """Never merge records or credentials into the active desk."""
    destination = Path(destination).resolve()
    root = Path(root).resolve()
    if destination.exists() or destination.is_relative_to(root):
        raise ValueError("请在当前程序目录之外选择一个未使用的新文件夹")
    data = read(path, recovery_key)
    pdf = base64.b64decode(data["resume"], validate=True)
    safe_pdf(pdf)
    c = config(root)
    # 网络来源沿用本机的非私有内置列表。本机路径、群和个人邮箱授权须重新设置。
    c = {
        **{k: c[k] for k in FIELDS if k in c},
        **data["settings"],
        "自动投递": False,
        "接收通知": "",
        "群聊导出目录": "",
        "微信通知名单": [],
        "独立群窗口": False,
        "独立群窗口名单": [],
        "读取系统通知": False,
        "信任补充目录": False,
        "来源": catalog.only_public(c),
    }
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "restore"
        stage.mkdir()
        (stage / "设置.json").write_text(
            json.dumps(c, ensure_ascii=False, indent=2), encoding="utf8"
        )
        (stage / "简历.pdf").write_bytes(pdf)
        config(stage)
        with contextlib.closing(Desk(stage)) as db:
            transfer_rows(db, data)
        if (stage / "运行记录" / "本机授权.bin").exists():
            raise ValueError("意外的授权文件")
        copy_runtime(root, stage)
        if destination.exists():
            raise FileExistsError("目标目录已存在")
        stage.rename(destination)
    return {t: len(data[t]) for t in ("jobs", "history", "alerts")}
