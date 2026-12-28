"""判断一个地址是投递邮箱、网申链接的一部分，还是技术咨询等非投递地址。"""

import re
import unicodedata

URI = re.compile(r"(?:https?|ftps?)://[a-zA-Z0-9~._:/?#\[\]@!$&()*+,;=%\-]+", re.I)
ONLINE = re.compile(
    r"网申|在线申请|线上申请|招聘(?:系统|平台|官网)|官网.{0,9}(?:申请|投递|报名)|扫码.{0,9}(?:申请|投递|报名)|(?:投递|申请|报名).{0,8}(?:二维码|官网|小程序)|(?:zhiye|hotjob|mokahr|wetalent|wecruit|jobs\.feishu)\.|/campus/|/positionDetail|apply\s+online|online\s+application",
    re.I,
)
WEB_ONLY = re.compile(
    r"(?:仅|只|必须|务必|唯一)(?:能|可|允许|支持|限|接受|接收|通过|使用|进行|办理|走|以|渠道|入口|方式|为|是|从|到|在|登陆|登录|访问|本公司|公司|学校|官方|请|[:：]){0,6}(?:网申|官网|招聘系统|招聘平台|在线申请|线上投递|线上申请|官方网站|二维码报名|小程序投递)"
    r"|(?:仅|只|必须|务必)(?:接受|接收|能|可)?(?:通过|经|登录|在|前往|访问)[^。;,!?\n]{1,22}(?:官网|招聘网站|招聘平台)(?:提交|完成|进行)?(?:投递|申请|报名|网申)"
    r"|(?:网申|官网|招聘系统|线上申请)[^。;\n!?,]{0,8}唯一(?:渠道|入口|方式)"
    r"|(?:不(?:再)?(?:接受|接收|受理|支持|开放|收取|收)|禁止|请勿|切勿|不要|不得|拒收|严禁|勿向|请不要)"
    r".{0,17}?(?:邮箱|邮件|email|e-mail)(?:投递|发送|申请|应聘|报名|简历)?"
    r"|(?:请勿|禁止|切勿|不要|不得|勿)(?:向.{0,26})?(?:投递|发送|提交|投送)(?:个人)?简历"
    r"|(?:简历|申请)(?:投递)?(?:不可|不能|不再)(?:通过|使用)?(?:邮箱|邮件)"
    r"|(?:apply\s+online\s+only|online\s+applications?\s+only|no\s+(?:e-?mail|applications?\s+by\s+e-?mail)|do\s+not\s+(?:e-?mail|send\s+your\s+(?:cv|resume)))",
    re.I,
)
NON_HIRING = re.compile(
    r"技术支持|技术咨询|技术问题|(?:系统|登录|注册|报名|上传|网申|投递)(?:时遇到|出现)?(?:问题|故障|支持|维护|异常|出错|失败)|使用问题|报错|(?:异常|错误|故障|反馈|问题|界面)截图|意见反馈|问题反馈|反馈邮箱|服务邮箱|客服(?:邮箱|邮件|支持)?|联系管理员|答疑|咨询(?:联系|邮箱|地址|邮件)|投诉|举报|如有(?:问题|疑问)|疑问请|咨询请|仅供咨询|仅供联系|不收简历|不接受简历|退订|隐私保护|technical\s+support|help\s*desk|for\s+(?:inquiries|enquiries|questions)|support\s*[:：]",
    re.I,
)
APPLICATION = re.compile(
    r"(?:应聘|招聘|投递|简历|申请|收件)(?:材料|接收|投递)?(?:邮箱|邮件地址|地址)"
    r"|(?:简历|材料|履历|cv|resume).{0,32}(?:发至|发送至|发到|发往|寄至|提交到|投递至|投至|投递到|send|e-?mail)"
    r"|(?:简历投递|邮件投递|投递简历|发送简历|直投|投递至|投递到|应聘请发|收简历)"
    r"|(?:send|submit|email).{0,32}(?:cv|resume|application)",
    re.I,
)


def without_urls(text):
    return URI.sub(" ", text)


def exclusive(text):
    text = without_urls(unicodedata.normalize("NFKC", text))
    return bool(WEB_ONLY.search(re.sub(r"[ \t]+", "", text)) or WEB_ONLY.search(text))


def context(text, address):
    """只取相邻投递指令。先前的咨询句不能使下一行真正的简历投递指令失效。"""
    matches = list(re.finditer(re.escape(address), text, re.I))
    support = explicit = False
    for m in matches[:20]:
        near = text[max(m.start() - 135, 0) : m.start()].rstrip()
        near = re.split(r"[。;！？!?]|[\n]{2,}|〚网站〛", near)[-1]
        before = near.split("\n")[-1]
        if not before.strip(" \t:：-（(【[·") and "\n" in near:
            before = near.split("\n")[-2]
        after = re.split(r"[\n。;！？!?]", text[m.end() : m.end() + 42])[0]
        # 忽略前一行、前一地址的角色。只看本地址前后的用途标注。
        if "@" in before:
            before = re.split(r"\S+@\S+\s*", before)[-1]
        direct = bool(APPLICATION.search(before))
        if NON_HIRING.search(before) or re.match(
            r"[\s,(【：:]*?(?:仅供|只供|仅用于|技术支持|技术咨询|咨询|投诉|不接受|不收|反馈|举报|非投递)",
            after,
        ):
            support = True
        elif direct:
            explicit = True
    return bool(matches), support, explicit


def block(raw, recipients, manual=False):
    """返回发前拦截原因。用户核实后可以补全真正的申请地址，不能给标明不收申请的地址发送。"""
    if not recipients:
        return ""
    raw = unicodedata.normalize("NFKC", raw)
    clean = URI.sub("〚网站〛", raw)
    if exclusive(raw):
        return "原文限制投递方式，请通过指定入口申请，不发送邮件"
    online = bool(ONLINE.search(raw))
    for address in recipients.split(","):
        address = address.strip().lower()
        if not address:
            continue
        found, service, apply = context(clean, address)
        if not found and address in raw.lower():
            return "邮箱仅出现在网页地址中，请核对真正的投递入口"
        if service:
            return "此地址用于技术支持、咨询或反馈，不作为简历收件人"
        if online and not apply and not manual:
            return "原文提供网申入口，未明确指定该邮箱接收简历"
    return ""
