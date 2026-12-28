"""记录每份 JD 初次进入台账的渠道。渠道归属与是否放行投递相互独立。"""

from typing import NamedTuple
from urllib.parse import urlsplit

from letters import key


class Origin(NamedTuple):
    channel: str
    name: str
    kind: str
    batch: str = ""


def web(source, label, batch=""):
    return Origin(
        "web/" + key(source["mode"] + "\n" + source["url"]),
        label,
        source["mode"],
        batch,
    )


WX_PASTE = Origin("local/wx-paste", "微信粘贴", "微信")
MANUAL = Origin("local/paste", "粘贴补充", "手动")
DROP = Origin("local/files", "补充 JD 文件夹", "文件")
MAIL = Origin("local/mail", "邮箱补充", "邮件")
GROUP = Origin("local/groups", "群聊导出目录", "群聊")
ARTICLE = Origin("local/links", "补充文章链接", "文章")
WECHAT = Origin("local/weixin", "补充公众号链接", "公众号")


def group(name, notice=False):
    mode = "微信通知" if notice else "群窗口"
    return Origin(mode + "/" + key(name), name, mode)


def host(value):
    try:
        return (urlsplit(value).hostname or "").lower()
    except (ValueError, TypeError):
        return ""


def identify(src, origin=None):
    if origin and origin[0] == "导出":
        return GROUP
    if src.startswith("微信通知 · "):
        return group(src.split(" · ", 1)[1], True)
    if src.startswith("微信独立窗口 · "):
        return group(src.split(" · ", 1)[1])
    if src == "微信粘贴":
        return WX_PASTE
    if src == "手动补充":
        return MANUAL
    if src == "邮箱补充":
        return MAIL
    if src.startswith("https://"):
        return WECHAT if host(src) == "mp.weixin.qq.com" else ARTICLE
    if " · 消息日期 " in src:
        return GROUP
    return DROP


def save(d, job_id, ref, arrived, initial):
    d.q(
        """insert or replace into job_sources(job_id,channel,name,kind,batch,arrived,initial)
           values (?,?,?,?,?,?,?)""",
        (job_id, *ref, arrived, initial),
    )


def legacy(src, origins):
    """旧台账只在来源唯一时归到网站。同域多份列表的旧记录不猜归属。"""
    if src.startswith("https://"):
        choices = origins.get(host(src), [])
        if len(choices) == 1:
            return choices[0]
        if len(choices) > 1:
            name = host(src)
            return Origin("legacy/" + key(name), name + " · 旧记录", "未细分")
    return identify(src)
