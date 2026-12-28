"""Windows 微信的本机收件边界。调用方先精确核对来源，再传入可见文字。

不访问微信、不打开 URL、不发送邮件。仅保存招聘行与已核对的来源。
同一岗位可能经多群再转发。首次收录仍由 job_sources 统计，后续出处单独留在本机。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import pairwise

import article_flow
import intake
import letters
import posting_name
import public_urls
import seasons
import wechat_articles as wx
import work_flow

_MAX_TEXT = 140_000
_MAX_PARTS = 48
_MAX_LINKS = 30
_OCR = "微信截图识别，请对照原文核实岗位、日期和邮箱"
_READER = "公众号阅读器，请核实原文、日期和邮箱"
_FRAGMENT = "招聘信息不完整，请展开原消息，或到微信收件台补充完整文字和截图。"
_BAD_MAIL = "邮箱显示不完整，本次地址未采用，请对照原文补录。"
_HIDDEN = "【投递邮箱】地址未看清。请补录"
_CHECK_LINK = "公众号链接不完整，请在微信内重新复制原文链接。"
_FAILED = "本次内容未写入，请检查本机台账和简历文件后重试。"
_BAD_INPUT = "来源或读取内容不正确，请重新选择群聊或公众号。"
_NO_HIT = "未发现可收录的招聘信息。"
_LOCATION = "标题与正文的工作地点可能不同，请核对"
_CAMPUS_FIRST = "原文推荐通过校招渠道投递，发邮件前请核对原文，避免重复申请"
_REGIONAL_VARIANT = "同岗位同邮箱另有不同版本，请对照原文及命名要求，避免重复申请"
_ARCHIVED = "后续已收齐原文，保留原始片段"
_LABELS = {"group": "微信主窗口", "account": "公众号阅读器"}
_CONTROL = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)
_SECRET = re.compile(
    r"密码|口令|验证码|授权码|私钥|令牌|登录码|银行卡号|身份证号|密钥|扫码登录|转账|账号[:：]"
    r"|(?:手机号码?|联系电话|电话|微信号|邮箱账号|QQ|私信|联系人|登录账号|个人邮箱|姓名|账号)\s*[:：=]"
    r"|(?:cookie|bearer|authorization|token|sessionid|pass(?:word|wd|_ticket)|api[_-]?key|secret|pwd|"
    r"access[_-]?key|wxid)[_:：= -]|(?:sk-|ghp_|xox[baprs]-)[\w-]{8,}"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dX](?!\d)|[a-z0-9_-]{40,}",
    re.IGNORECASE,
)
_LINK = re.compile(
    r"(?:[a-z]{2,12}(?:://|:\\/\\/|%3a%2f%2f)|(?:mp\.weixin\.qq\.com|www\.)|"
    r"(?:javascript|data|mailto|file|weixin):|(?<![@\w])(?:[a-z0-9-]+\.)+[a-z]{2,20}/)",
    re.IGNORECASE | re.ASCII,
)
_SOCIAL = re.compile(
    r"私聊|帮我|我想|我的工作|私人邮箱|[吗呢嘛]$|我的邮箱|我邮箱|我投了|个人邮箱|我已|我是|你们|你看|你的|咱们|谢谢|收到啦|加我|"
    r"加微信|联系我|加好友|家庭住址|明天见|撤回了一条|已添加|聊天记录|发给我|发你|求助|"
    r"再说|晚上见|下班见|哦|[哦呀哈啦吧嘛哟][!！。~～]?$|^今天|^明天|^今晚|^下午|^早上|^昨[晚天]|聚餐|群公告|群二维码|"
    r"求内推|有人知道|有谁|有没有|请问|能不能|怎么样|有没有人|求推荐|吃饭|[?？]"
    r"|^(?:我(?!们(?:公司|团队)|司|行|部|所|组)|你(?!将)|大家|朋友|同学们|老师|兄弟|你好|在吗|"
    r"这[个家]|那[个家]|麻烦|谢谢|好的|收到|转给|想问|请帮|据说|有人|请大家|帮我|谁|晚安)",
    re.IGNORECASE,
)
_EDGE = re.compile(
    r"^(?:[-=#─—]{3,}|\[?(?:图片|语音|动画表情|视频|聊天记录|红包|文件|小程序|链接)\]?"
    r"|(?:.{0,32}\s)?(?:昨天|今天|星期[一二三四五六日天]|20\d\d[-/.年]\d\d?[-/.月]\d\d?日?)?"
    r"\s*(?:上午|下午|晚上)?\s*\d{1,2}:\d\d(?::\d\d)?(?:\s.{0,25})?"
    r"|搜索|发送|文件传输助手|通讯录|朋友圈|微信|聊天信息|群公告|群聊|群成员|订阅号消息|"
    r"公众号|消息免打扰|置顶聊天|以下为新消息|查看全部|向下滑动|转发|撤回|收藏|在看|赞)$"
)
_END = re.compile(
    r"^(?:【|\[)?(?:推荐阅读|往期推荐|更多岗位|相关阅读|往期回顾|精选留言|留言区|留言|写留言|"
    r"阅读原文|微信扫一扫|识别二维码|扫码|长按|点击下方|关注我们|免责声明|商务合作|投诉|广告|"
    r"投稿|版权声明|作者|赞赏|阅读\s*\d|点击关注|分享给朋友|点击名片|原文链接)"
)
_FOLDED = re.compile(r"…|\.{3,}|全文请见|查看原文|" + letters.FOLDED_NOTICE.pattern)
_ROLE = re.compile(
    r"实习|研究助理|行研岗|投研岗|分析师助理|投资助理|研究员|实习招聘|intern(?:ship)?\b",
    re.IGNORECASE,
)
_RECRUIT = re.compile(
    r"实习|内推|招聘|招募|投研|行研|研究助理|网申|投递|应聘|intern(?:ship)?\b",
    re.IGNORECASE,
)
_FIELD = re.compile(
    r"(?:工作|实习|岗位|职位|招聘|投递|简历|应聘|申请|任职|入职|录用|到岗|报名|地址|邮件|"
    r"面试|公司|机构|团队|出勤|薪资|薪酬|待遇|补贴|福利|学历|学历及专业|学历学位|专业|附件|"
    r"标题|主题|正文|命名|联系方式|截止|截至|职责|要求|地点|需求|资格|经验|时间|坐标|发布于|"
    r"发布时间|发布日期|消息日期|网申|邮箱|base|email|e-mail|ddl|deadline)",
    re.IGNORECASE,
)
_DETAIL = re.compile(
    r"地点|描述|职责|内容|待遇|补贴|任职|资格|岗位要求|应聘要求|实习要求|招聘要求|实习时[长间]|"
    r"工作时间|工作日|每周|每星期|每月|个月|[一二三四五六七八九十\d]天|出勤|全勤|元/天|"
    r"招[聘募]人数|预计|尽快|随时|入职|到岗|截止|截至|实习期|实习安排|暑期|暑假|寒假|"
    r"硕士|博士|本科|学位|大[一二三四]|研[一二三]|研究生|在校|在读|毕业|年级|优先|专业|"
    r"跟踪|研究报告|数据|梳理|调研|研报|协助|尽调|尽职调查|融资|IPO|建模|估值|财务|"
    r"个股|行业信息|行业报告|行业研究|模型搭建|研究服务|研究资料|研究所工作|基本面|上市公司|"
    r"项目团队|团队成员|交办|其他工作|工作安排|分配的任务|项目组|项目支持|留用|表现优异|实习收获|"
    r"优秀(?:的)?实习生|实习生可独立|表现优秀|"
    r"路演|纪要|底稿|项目执行|研究框架|信息收集|资料整理|公司分析|市场分析|资产配置|工作环境|"
    r"具备|熟练|沟通|责任心|执行力|表达能力|主动性|逻辑|抗压|严谨|相关经验|英语|英文|"
    r"全日制|高校|留用|实习证明|实习经历|全职实习|不少于|需保证|可长期|至少|在岗|线下|"
    r"负责|参与|撰写|熟悉|掌握|工作能力|学习能力|Excel|PPT|Wind|Python|SQL|base|ddl|deadline",
    re.IGNORECASE,
)
_APPLY = re.compile(
    r"投递|发送至|发送到|请发至|发送简历|应聘方式|申请方式|联系方式|简历接收|报名方式|"
    r"网申|附件|邮件|简历|抄送|邮箱|主题|命名|标题|正文|email|e-mail",
    re.IGNORECASE,
)
_JOINED = re.compile(
    r"实习生|投递邮箱|申请邮箱|收件地址|请勿投递|不符合条件|应聘要求|邮件名称|发送至|简历命名|"
    r"邮件标题|工作环境|研究服务|研究报告|实习证明|毕业时间|岗位描述|工作地点|工作内容|"
    r"行业报告|沟通协调|执行力|责任心强|责任心|研究资料|实习时长|行业信息|学历要求|至少|招聘信息"
)
_CONDITION = re.compile(r"不(?:满足|符合|具备).{0,12}(?:请勿|勿|不要)投递")
_HEAD_STOP = re.compile(
    r"岗位职责|任职要求|岗位要求|岗位描述|工作地点|工作内容|邮件标题|投递|简历|[;。]|【(?:工作|岗位描述|应聘)|@"
    r"|(?:\s|[，,；|｜·:：])(?:每周|要求|需|工作|到岗|硕士|研究生|实习时长|至少|立即|急招|邮箱|简历|坐标)"
)
_BULLET = re.compile(
    r"^(?:[(（]?\d{1,2}[、.．)）]|[一二三四五六七八九十]+[、.]|[①-⑩•◆●])\s*\S"
)
_NON_HEAD = re.compile(
    r"(?:在|跟随|配合|接受|由|跟着)(?:资深|首席|行业|团队|部门|公司|带教|指导|相关){0,3}(?:研究员|研究助理|分析师助理)(?:的)?(?:指导|带教|帮助|带领|安排)|"
    r"(?:研究员|研究助理|分析师助理)(?:的)?(?:指导下|带领下|带教下|安排的|指导的|布置的)|"
    r"实习(?:带教|培养体系|培训体系|管理制度|导师制|补贴福利|报销政策)|"
    r"优秀(?:的)?实习生|实习生(?:可(?:以)?独立|将负责|有机会|独立|负责|表现|留用|待遇)|"
    r"实习(?:起止|期限|结束|经验|情况|时段|开始时间|结束时间)|"
    r"实习(?:收获|待遇|福利|成长|目标|表现|薪金|性质|形式|流程|证明|工作|资格|任务|津贴|价值|亮点|优势|天数|感受|补助|经验|考核|周期|感想|评价|条件|申请)|"
    r"表现优异|有机会推荐|获得推荐|提供证明|可获推荐|优秀者|可开具|出具实习|给予实习|完成实习|实习满|"
    r"每周|经历|经验|要求|岗位职责|申请方式|实习证明|实习时长|实习时间|实习地点|"
    r"实习安排|实习内容|优先|标题|命名|发送|格式|正文|毕业时间|补贴|关注|投递|具备|"
    r"熟悉|掌握|协助|参与|实习期(?!货)|实习津贴|实习时间|实习岗位条件|实习薪酬|实习报酬|实习工资|"
    r"至少|及以上|薪酬|在读|可实习|尽[早快]到岗|实习[一二三四五六七八九十\d]+个月|"
    r"提供实习|实习至少|不少于|每星期|配合研究员|帮助研究员|协同研究员|实习期间|可开具|"
    r"任职资格|具备|相关实习|毕业生优先|在校|实习留用"
)
_MARK = re.compile(r"^[@＠](?:全体成员|所有人|全体|所有成员)\s*[:：,，]?\s*")
_MAIL = re.compile(letters.MAIL, re.ASCII)
_MAIL_ALT = re.compile(
    r"(?:＠|\[\s*at\s*\]|\(\s*at\s*\)|\b[0-9a-z.]+ +at +[0-9a-z.-]+\.)", re.IGNORECASE
)
_CHINESE_SPACE = re.compile(r"(?<=[\u3400-\u9fff])[ \t]+(?=[\u3400-\u9fff])")
_DATE = re.compile(
    r"(?:原文|原帖|文章)?(?:发布于|发布时间|发布日期|推送时间|消息时间|消息日期)[:： ]*20\d\d[-./年]\d{1,2}[-./月]\d{1,2}日?"
)
_CITY = re.compile(posting_name.CITY)
_CITY_LABEL = re.compile(
    r"(?:工作地点|工作城市|实习地点|工作地址|办公地点|base)[】\] :：\t\n]*([^\n;；。]{1,64})",
    re.IGNORECASE,
)
_TITLE_MULTI = re.compile("合集|汇总|合辑|清单|多岗位|精选|汇编|一览")
_SEASON = re.compile("寒假|暑假|寒期|暑期|冬季|夏季")
_AT_SITE = re.compile(
    r"[@＠]\s*" + posting_name.WORKSITE + r"(?=\s|[，,；;。!！】\]）)]|$)",
    re.IGNORECASE,
)
_FINANCE = re.compile(
    r"^[【\[][\u4e00-\u9fff/ ,、]{2,16}[】\]][\u4e00-\u9fffA-Za-z]{1,20}资产(?:人力资源|人事|HR)(?:部)?(?:实习生|招聘岗)|"
    r"期货业协会|证券业协会|基金业协会|固收(?:研究|团队|组|[|｜】])|公募REITs|个股(?:覆盖|深度|研究)|研报撰写|撰写研报|"
    r"(?:协助|支持)分析师(?=[\s\S]{0,150}行业数据)(?=[\s\S]{0,180}(?:会议纪要|负责报告))|"
    r"证券|券商|基金|投研|行研|银行|资管|投行|信托|债券|研究所|研究部|资产管理|投资|创投|IPO|股权|私募|量化|金融|C[Il1]CC|(?:^|\W)(?:PE|VC)(?:\W|$)",
    re.IGNORECASE,
)
_SHARED = re.compile(
    r"(?:统一|全部岗位|所有岗位|以上岗位|各岗位)(?:均|统一)?(?:请)?(?:投递|简历|申请|报名|发送|联系邮箱|邮箱)"
)
_ISSUER = re.compile(
    r"(?:[【\[](?:招继任|招募继任|急招|招聘|内推|直招|招实习生)[】\]]\s*)?"
    r"(?:【)?(?:公司名称|机构名称|公司|单位|雇主)?(?:】|:|：)?\s*"
    r"[\u4e00-\u9fffA-Za-z ]{1,36}(?:证券|券商|银行|基金(?:管理)?|研究所|创投|资本|资管|信托|期货|资产管理)(?:股份)?(?:有限公司)?"
)
_INLINE = re.compile(
    r"(?:【)?(?:每周|每星期|任职要求|应聘要求|工作内容|工作地点|岗位职责|岗位描述|投递邮箱|简历投递|简历发送|邮箱|投递至|请将简历)"
)
_ADDRESS_TAIL = re.compile(r"[a-zA-Z0-9._-]{1,24}(?=[，,；;。]|$)")
_SECTION_START = re.compile(r"^[\d一二三四五六七八九十.、(（)）\s⚫•●◆\-*【\[]*")
_FORM_LINE = re.compile(
    r"^(?:邮件|邮箱|简历|附件|主题|收件人|抄送|命名|请(?:将|在|注明|备注)|投递(?:方式|说明|要求)|"
    r"申请(?:方式|要求|条件)|任职|应聘(?:方式|要求)|薪酬|待遇|福利|工作(?:职责|内容|地点|时间))"
)
_URGENT = re.compile(r"^[【\[]急招(?:[，,、|｜/ ][^】\]]{1,24})?[】\]]\s*")
_ROLE_SECTION = re.compile(
    r"^(?:岗位|工作|实习|职位)(?:职责|内容|描述|介绍)[】\]：:\s]*$"
)
_ANNOUNCEMENT = re.compile(
    r"^[\u4e00-\u9fff]{1,18}(?:期货业协会|证券业协会|基金业协会|银行|证券|基金管理(?:有限公司)?)"
    r"(?:现|拟|将|面向|公开|因工作需要)[^。！？@\n]{0,55}?(?:招聘|招收|招募|诚邀|聘请|选聘)"
    r"[^。！？@\n]{0,20}?实习(?:生|人员|岗位)(?:若干名?|[一二三四五六七八九十\d]+名)?"
)
# 下面的词只能延续已经确认的单条招聘气泡，不能自己发起收录。
_BUBBLE_FIELD = re.compile(
    r"^(?:我们(?:需要|提供|希望|期待|要求)|你将(?:获得|收获|得到)|你的收获|需要你(?:是|具备)|"
    r"研究方向|研究领域|其它工作|其他工作|主要任务|日常任务|投递材料|格式|文件名|"
    r"招聘对象|任职条件|加分项|岗位亮点|收获|备注)[】\]：:]"
)
_TEAM_LABEL = re.compile(
    r"^(?:【|\[)?(?:招聘|实习)?(?:岗位|职位)(?:名称)?(?:】|\])?[:：]?$"
)
_TEAM_DESCRIPTION = re.compile(
    r"^[\u4e00-\u9fffA-Za-z0-9 ]{1,30}(?:证券|券商|基金|资管|银行|资产管理|创投|期货|研究)"
    r"(?:研究所|研究部|研究院|所|院|部|中心|投资部|投行部|投研部|资管部)?"
    r"[-—–·|｜ ]?[\u4e00-\u9fffA-Za-z0-9&、/ +]{1,38}(?:组|方向|团队|行业|部)"
    r"(?:[（(][\u4e00-\u9fffA-Za-z0-9&、/，, +]{1,56}[）)])?$"
)
_PERKS_SECTION = re.compile(
    r"^(?:【|\[)?(?:实习|岗位|你的)?(?:福利项?|福利待遇|待遇|收获)(?:】|\])?[:：]?$"
)
_REQUIREMENT_SECTION = re.compile(
    r"^(?:【|\[)?(?:实习|岗位|任职|招聘|申请|应聘|职位)?(?:要求|资格|条件)(?:】|\])?[:：]?$"
)
_MENTOR = re.compile(
    r"(?:分析师|研究员|导师).{0,12}(?:对应|带教|指导|带领|负责).{0,14}实习生|"
    r"(?:走|通过|正式|完整)\s*HR\s*流程|工作氛围|团队氛围|导师制",
    re.IGNORECASE,
)
_CANDIDATE = re.compile(
    r"口语.{0,12}(?:写作|沟通|表达|能力)|写作能力|"
    r"^(?:有|具有|有过|拥有|曾有|具备|最好有).{0,24}实习(?:背景|经验|经历)"
)
_ANALYST_TASK = re.compile(
    r"支持(?:研究员|分析师)|分析师(?:安排|交办)|行业数据库|维护数据库|临时交办"
)
_BUBBLE_DETAIL = re.compile(
    r"产业链|公开材料|财报|财务报表|统计分析|研究方法|市场动态|行业动态|标的公司|"
    r"金融市场|利率债|信用债|资本市场|固定收益|二级市场|股债|金融工具|债券市场|"
    r"公司公告|辅助研究|估值模型|报告初稿|文献|复盘|整理资料|整合资料|制作图表|"
    r"制作附表|归档|会议记录|现场访谈|专家访谈|专家会议|日报|周报|月报|研讨|课题|"
    r"研究方向|投行项目|精益求精|学习意愿|独立思考|多任务处理|学校课程|"
    r"专项培训|系统培训|培训机会|导师|带教|校招|实习机会|实习津贴|远程|学校考试|"
    r"考试周|实地办公|食宿|工作餐|通勤|安排面试|经济学|会计学|数学|统计学|理工科|"
    r"PowerPoint|Office|Stata|Choice|Bloomberg|iFinD|MATLAB",
    re.IGNORECASE,
)
_BUBBLE_TRAIT = re.compile(
    r"靠谱|踏实|细致|可靠|认真|勤奋|耐心|好奇心|团队合作|积极主动|吃苦耐劳|"
    r"有热情|善于|擅长|思维|学习意愿|钻研|自驱|注重细节|专注|热爱|敏锐|敏感度"
)
_NAME_TEMPLATE = re.compile(
    r"(?:姓名|名字|岗位|职位|院校|学校|年级|专业|到岗|毕业|实习)[\u4e00-\u9fff]{0,8}"
    r"[+＋\-—_｜|、/](?:姓名|名字|岗位|职位|院校|学校|年级|专业|到岗|毕业|实习|本科|硕士)"
)
_RECIPIENT_SEP = re.compile(r"(?:[,，、；;和及或]|\s)+")
# 仅用于带序号和重复栏目标题的公众号合集。普通的工作项目序号不构成分隔符。
_INDEXED_TITLE = re.compile(
    r"^[（(]?\s*(?:0?[1-9]|[1-9]\d)\s*[、.．)）]\s*(\S.{2,149})$"
)
_UPDATE_TAG = re.compile(
    r"^[【\[](?=.{2,}[】\]])(?:(?:20\d\d[-./年])?\d{1,2}[-./月]\d{1,2}日?)?"
    r"(?:最新|更新|发布|新增|上新|新发|急招)?[】\]]$"
)
_CONTENTS = re.compile(r"^[【\[](?:工作|实习|岗位|职位)(?:内容|职责|描述)[】\]][:：]?$")
_QUALIFICATIONS = re.compile(
    r"^[【\[](?:任职|实习|招聘|应聘|岗位|职位|申请)(?:要求|资格|条件)[】\]][:：]?$"
)
_DELIVERY = re.compile(
    r"^[【\[](?:待遇|福利|薪酬|薪资)[·•・、/|｜-]*(?:工作|实习)?地点"
    r"[·•・、/|｜-]*(?:简历)?投递(?:方式)?[】\]][:：]?$"
)
_PROMO = re.compile(
    r"扫码|二维码|入群|进群|群聊|交流群|群主|内推群|添加微信|加微|商务合作|广告|"
    r"领取|推广|免费送|点击关注|关注公众号|关注我们|更多岗位|更多实习|每日推送|"
    r"点击下方|限时优惠|付费|优惠券|购买课程|咨询客服|资料包|简历辅导|简历修改|求职课程"
)
_LIST_DETAIL = re.compile(
    r"实习|研究员|项目地|出差|食宿|住宿|报销|餐补|交通补|转正|饮食|行业|报告|市场|研究|"
    r"业务|专题|材料|信息|图表|团队|部门|分析|企业|同事|学习|文档|金融|证券|数据|财会"
)
_FINANCE_DIGEST = re.compile(r"^(?:【|\[)?金融\s*[*＊×xX]\s*\d{1,3}(?!\d)")
_REGION_COUNT = re.compile(
    r"^(?:【|\[)?(?:"
    + posting_name.WORKSITE
    + r"|其他|异地|海外|多地)(?:】|\])?\s*[*＊×xX]\s*\d{1,3}(?:个|份|岗)?$",
    re.IGNORECASE,
)
_REGION_TITLE = re.compile(
    r"^[【\[]\s*(?:"
    + posting_name.WORKSITE
    + r"|其他|异地|海外|多地)\s*[】\]]\s*(\S.{1,145})$",
    re.IGNORECASE,
)
_POSITION = re.compile(
    r"实习|招聘|校招|社招|应届生|助理|研究员|分析师|承做|人力资源|人事|HR(?:BP)?|(?:岗|专员|经理)[】\])） ]?$",
    re.IGNORECASE,
)
_PUBLISHER = re.compile(
    r"(?:最后[，,、]?)?(?:小编|本平台)(?:要|在此)?(?:郑重)?声明|若在求职过程中遇到|"
    r"所有实习信息(?:为|均|由)|辛勤整理|转载请联系|转载[、，,与及或 ]*岗位发布|"
    r"你可能还想看|防(?:止)?诈骗|付费招聘|编辑(?:部)?(?:联系|投稿)?邮箱|"
    r"(?:投稿|招聘发布|岗位发布|发布岗位|发布招聘|商务合作|转载|供稿|媒体合作)(?:请|联系|邮箱|邮件)|"
    r"小编(?:整理|辛苦|的邮箱)|联系小编|联系方式为编辑|编辑[：:]"
)
_BENEFIT = re.compile(
    r"^(?:【|\[)?(?:你的|你将获得的)?(?:收获|福利|待遇)(?:】|\]|:|：)$"
)
_LETTER_FORMAT = re.compile(r"标题|主题|命名|格式|备注|注明|文件名|重命名")
_DUTY_CAPTION = re.compile(
    r"^(?:【|\[)?(?:工作|实习|岗位|职位)(?:职责|描述|内容|任务)[】\]:：]"
)
_QUAL_CAPTION = re.compile(
    r"^(?:【|\[)?(?:任职|实习|招聘|应聘|岗位|职位|申请)(?:要求|资格|条件)[】\]:：]"
)
_POSTING_ROUTE = re.compile(
    r"^(?:【|\[)?(?:简历投递|投递方式|简历发送|邮箱|投递邮箱|应聘方式|申请方式|投递地址|"
    r"简历接收|简历邮箱|投递简历|联系方式|简历要求|邮件|E-?mail|简历请|应聘邮箱)|"
    r"请(?:将|发送|把|投递).{0,12}简历|发送至|投递至|简历.{0,8}(?:命名|标题|投递)",
    re.IGNORECASE,
)
_ROUTES_LABEL = re.compile(
    r"^(?:【|\[)?(?:简历投递|投递方式|应聘方式|申请方式)(?:】|\]|[:：])$"
)
_CAMPUS_PORTAL = re.compile(
    r"^(?:①|[（(]?1[）)．.、]?)\s*(?:登录|登陆|进入|访问|打开)\s*"
    r"https?://[^\s，,；;。<>\"“”]{1,1600}[\s，,]+"
    r"[^@＠\n]{0,35}(?:校招|校园招聘)[^@＠\n]{0,35}(?:投递|申请)(?:简历|职位|岗位)?"
    r"\s*[（(](?:优先|推荐|首选)[)）][；;。]?$",
    re.IGNORECASE,
)
_CAMPUS_WECHAT = re.compile(
    r"^(?:②|[（(]?2[）)．.、]?)(?:请)?关注[“「\"‘][\u4e00-\u9fffA-Za-z0-9·]{1,32}"
    r"[”」\"’](?:微信)?公众号[，,、]?[^@＠]{0,35}(?:校园招聘|校招)[^@＠]{0,25}(?:投递|申请)"
    r"(?:简历|职位|岗位)?[；;。]?$"
)
_CAMPUS_MAIL = re.compile(
    r"^(?:③|[（(]?3[）)．.、]?)\s*(?:请)?(?:将|把)?(?:个人|应聘)?简历(?:以附件形式)?"
    r"(?:发送至|投递至|发送到|发至|投至)\s*(?:邮箱)?\s*[:：]?\s*$"
)
_CAMPUS_FORMAT = re.compile(
    r"^[（(，,；;]?(?:邮件及|邮件和)?(?:简历|文件|附件|邮件)(?:命名|标题|主题)"
    r"(?:格式|要求)?[：:为]?[“\"‘]?[\u4e00-\u9fff+\-—_、/|·＋ ]{3,88}"
    r"[”\"’]?[)）]?[；;。]?$"
)


def origin(kind, name):
    """调用方已核对精确名单。群窗口和同名的独立群共用一个来源。"""
    if kind == "group":
        return intake.group(name)
    if kind == "account":
        return intake.Origin("公众号/" + letters.key(name), name, "公众号")
    raise ValueError("请指定群聊或公众号。")


def _answer(reason, *, added=0, ids=(), duplicate=0, ignored=0, partial=False, links=0):
    return {
        "added": added,
        "ids": list(dict.fromkeys(ids)),
        "duplicate": duplicate,
        "ignored": ignored,
        "partial": partial,
        "reason": reason,
        "links": links,
    }


def _day(observed):
    if not observed:
        return None
    if len(observed) == 10:
        return date.fromisoformat(observed)
    value = datetime.fromisoformat(observed)
    return (value.astimezone(wx.CHINA) if value.tzinfo else value).date()


def _safe_url(value, c):
    url = wx.article_url(value)
    return (
        url
        if public_urls.public_link(url) and not public_urls.private_feed(url, c)
        else ""
    )


def _sensitive(line):
    clean = letters.norm(line)
    return (
        _CONTROL.search(line)
        or _SECRET.search(clean)
        or _SECRET.search(re.sub(r"\s+", "", clean))
    )


def _valid_name(name):
    return bool(
        name
        and len(name) <= 100
        and name == name.strip()
        and not _sensitive(name)
        and not _LINK.search(letters.norm(name))
        and not re.search(
            r"[@＠\r\n]|消息日期|^(?:文件传输助手|微信团队|服务通知|私聊|联系人|会话列表|聊天记录)$",
            name,
        )
    )


def _heading(line):
    if _FORM_LINE.match(_SECTION_START.sub("", line)):
        return False
    if _ANNOUNCEMENT.match(line):
        return True
    # 急招标签里的到岗要求不是岗位正文；仅在识别时忽略，入账保留原字。
    line = re.sub(r"[|｜]急招(?=[】\]])", "", line)
    rest = _URGENT.sub("", line)
    if _ROLE.search(rest):
        line = rest
    head = _HEAD_STOP.split(line, 1)[0].strip(" 【】|·:，,")
    head = letters.heading_label(head)
    if letters.ROLE_DETAIL.search(head):
        return False
    if re.match(
        r"^实习(?!生|招聘|招募|岗|机会|职位|内推|[】\]|· ])",
        _SECTION_START.sub("", head),
    ):
        return False
    match = _ROLE.search(head)
    if match:
        head = (
            head[: match.end()]
            + re.split(
                r"每周|到岗|岗位要求|任职要求|硕士|研究生|至少|邮箱|每星期",
                head[match.end() :],
                1,
            )[0]
        )
    return bool(
        4 <= len(head) <= 110
        and _ROLE.search(head)
        and not _NON_HEAD.search(head)
        and not _TITLE_MULTI.search(head)
    )


def _safe_title(value):
    s = _CHINESE_SPACE.sub("", value.strip())
    if (
        not 2 <= len(s) <= 130
        or _sensitive(s)
        or _LINK.search(letters.norm(s))
        or _SOCIAL.search(s)
        or re.search(r"[@＠\n\r]", _AT_SITE.sub("", s) if _heading(s) else s)
        or not (_RECRUIT.search(s) or _FINANCE_DIGEST.match(s))
    ):
        return ""
    return s


def _mail_unclear(line):
    """严格检查原字符；不拼接行、补点、补 @、替换全角或修改域名。"""
    # “实习生@北上深”里的 @ 只在本次地址校验中跳过，题头与原文照录。
    if _heading(line):
        line = _AT_SITE.sub("", line)
    if _MAIL_ALT.search(line):
        return True
    if "@" not in line:
        return False
    found = list(_MAIL.finditer(line))
    if len(found) != line.count("@") or _MAIL.findall(line) != _MAIL.findall(
        letters.norm(line)
    ):
        return True
    for m in found:
        local, host = m[0].split("@")
        before, after = line[: m.start()], line[m.end() :]
        if (
            len(local) > 64
            or len(m[0]) > 254
            or local.startswith(".")
            or local.endswith(".")
            or ".." in local
            or any(
                part.startswith("-") or part.endswith("-") or len(part) > 63
                for part in host.split(".")
            )
            or re.search(r"[a-zA-Z0-9._%+-][ \t]*$", before)
            and not re.search(r"(?:e-?mail|to|cc) +$", before, re.IGNORECASE)
            or _FOLDED.search(after[:16])
            or re.match(
                r"(?:[ \t]*[.．][ \t]*[a-zA-Z0-9]|[ \t]+[a-zA-Z0-9]|[.．]{2,}|…|[\uff10-\uff19\uff21-\uff3a\uff41-\uff5a\u200b-\u200f\ufeff])",
                after,
            )
            or re.search(
                r"[\uff10-\uff19\uff21-\uff3a\uff41-\uff5a\u200b-\u200f\ufeff]$", before
            )
        ):
            return True
    return False


def _conflict(raw, title):
    sites = _CITY_LABEL.search(raw)
    if not sites:
        return False
    first = _CITY.findall(title or raw.split("\n", 1)[0])
    listed = _CITY.findall(sites[1])
    return bool(first and listed and set(first).isdisjoint(listed))


@dataclass
class _Scan:
    parts: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ignored: int = 0
    numbered: bool = False
    regional: bool = False
    campus_priority: set[str] = field(default_factory=set)

    def alert(self, note):
        if note not in self.warnings:
            self.warnings.append(note)


def _flatten(lines):
    """滚动截取常重复一小段，按整行相等折叠，不做模糊拼字。"""
    out, keys = [], []
    for line in lines:
        out.append(line)
        keys.append(re.sub(r"\s+", "", line))
        for n in range(1, min(18, len(keys) // 2) + 1):
            if keys[-n:] == keys[-2 * n : -n]:
                del out[-n:]
                del keys[-n:]
                break
    return out


def _caption(line, name, previous=""):
    # 裁去明确的发言人/时钟，不保存昵称，也不把“任职要求:”当作发言人。
    line = _MARK.sub("", line)
    line = re.sub(
        r"^(?:(?:昨天|今天|上午|下午|晚上)\s*)?\d{1,2}:\d{2}(?::\d\d)?\s+", "", line
    )
    if line == name or re.fullmatch(re.escape(name) + r"\s*[(（]\d{1,5}[)）]", line):
        return ""
    prefix = re.match(r"^([^：:\s]{1,20})[：:]\s*(.+)$", line)
    if (
        prefix
        and not _FIELD.search(prefix[1])
        and not _APPLY.search(prefix[1])
        and not _RECRUIT.search(prefix[1])
        and not _FINANCE.search(prefix[1])
        and not (previous and _wrapped(previous, line))
    ):
        line = prefix[2].strip() if _heading(prefix[2]) else ""
    return line


def _pick_links(s, line, c):
    """只排队可独立确认的群分享，不把正文里的推荐链接继续展开。"""
    links = wx.links(line, limit=_MAX_LINKS + 1)
    prefix = _LINK.split(line, 1)[0].strip(" []【】#|:：，,、·.-")
    if _sensitive(prefix) or _SOCIAL.search(prefix):
        return
    if prefix and not (
        _RECRUIT.search(prefix)
        or re.fullmatch(
            r"(?:[一二三四五六七八九十\d]+)?(?:微信|公众号|阅读|文章|原文|查看|分享|推文|详情|链接)*",
            prefix,
        )
    ):
        return
    if not links and "mp.weixin.qq.com" in line.lower():
        s.alert(_CHECK_LINK)
    for item in links:
        url = _safe_url(item, c)
        if not url:
            s.alert(_CHECK_LINK)
        elif len(s.links) >= _MAX_LINKS:
            s.alert(_FRAGMENT)
        elif url not in s.links:
            s.links.append(url)


def _recognize(lines, title, published, kind, s, has_link):
    if not lines:
        return
    raw = "\n".join(_flatten(lines))
    if len(raw) > 40_000 and "---" not in raw:
        s.alert(_FRAGMENT)
        s.ignored += 1
        return
    # 先按消息边界隔离，再由现有公众号拆岗逻辑处理明确共用的投递说明。
    prepared = wx.prepare_body(title, raw, published)
    issuer = (
        lines[0]
        if (
            _ISSUER.fullmatch(lines[0])
            and _SHARED.search(raw)
            and not any(
                _heading(x)
                and re.search(r"证券|券商|基金|银行|资本|资管|信托|期货|创投", x)
                for x in lines[1:]
            )
        )
        else ""
    )
    for item in letters.split_jobs(prepared):
        if issuer and not item.startswith(issuer):
            item = issuer + "\n" + item
        first = item.split("\n", 1)[0]
        role = _heading(first) or any(_heading(x) for x in item.splitlines()[:5])
        has_mail = bool(_MAIL.search(item))
        unsure = _HIDDEN in item
        details = any(
            _DETAIL.search(line) and not _heading(line) for line in item.splitlines()
        )
        route = _APPLY.search(item) is not None
        complete = has_mail and (route or details)
        # 不把单独的标题、邮箱、日程片段或公众号卡片当成岗位。
        if (
            not role
            or len(item) > 40_000
            or not complete
            and not (route and details and (kind == "account" or unsure))
        ):
            if not has_link and (role or _RECRUIT.search(item) and (route or details)):
                s.alert(_BAD_MAIL if unsure else _FRAGMENT)
                s.ignored += 1
            continue
        if unsure:
            s.alert(_BAD_MAIL)
        elif not has_mail or _FOLDED.search(item):
            s.alert(_FRAGMENT)
        if len(s.parts) >= _MAX_PARTS:
            s.alert(_FRAGMENT)
            s.ignored += 1
            return
        if item not in s.parts:
            s.parts.append(item)


def _wrapped(previous, line):
    """识别窄气泡尾行，只在已知招聘词跨行时接收。不会拼接或改写邮箱。"""
    if "@" in previous or "@" in line or len(line) > 80:
        return False
    if re.fullmatch(r"[。，、;；:：!！)]{1,3}", line):
        return True
    left = previous[-16:]
    joined = left + line[:16]
    return any(
        m.start() < len(left) < m.end()
        for rule in (_JOINED, _DETAIL, _APPLY)
        for m in rule.finditer(joined)
    )


def _repeat_in_duties(selected, line):
    """岗位职责的第一项常会重述职位，须与前面的正式标题一致。"""
    if not (
        selected
        and _BULLET.match(line)
        and _heading(line)
        and "@" not in line
        and _ROLE_SECTION.match(_SECTION_START.sub("", selected[-1]))
    ):
        return False
    role = _SECTION_START.sub("", line).strip("。；;】 ")
    cities = set(_CITY.findall(role))
    # 只忽略重复地点和标点。不能仅凭“项目实习生”等共同的后缀跨机构拼接。
    role = re.sub(r"\W", "", _CITY.sub("", role)).removeprefix("市区")
    if len(role) < 5:
        return False
    for title in selected[:5]:
        sites = set(_CITY.findall(title))
        if cities and sites and cities.isdisjoint(sites):
            continue
        if _heading(title) and role in re.sub(r"\W", "", _CITY.sub("", title)):
            return True
    return False


def _recipient_series(line):
    """仅接纳多个原样完整的邮箱。任一地址可疑时整行交给原有的遮蔽逻辑。"""
    if not 2 <= line.count("@") <= 5:
        return False
    hits = list(_MAIL.finditer(line))
    return bool(
        len(hits) == line.count("@")
        and not _mail_unclear(line[: hits[0].end()])
        and not _mail_unclear(line[hits[-1].start() :])
        and all(not _mail_unclear(m[0]) for m in hits)
        and all(
            _RECIPIENT_SEP.fullmatch(line[a.end() : b.start()])
            for a, b in pairwise(hits)
        )
    )


def _continuation(selected, line, field):
    if _NAME_TEMPLATE.search(line):
        return True
    if _MAIL.search(selected[-1]) or _HIDDEN in selected[-1]:
        return bool(field and re.match(r"(?:文件名|格式|备注)", field[0]))
    return bool(
        field
        or _BUBBLE_DETAIL.search(line)
        or _BULLET.match(line)
        and _BUBBLE_TRAIT.search(line)
    )


def _within_bubble_section(selected, line):
    """只供已核实的单一气泡调用。职位值紧跟标签，编号说明受最近栏目约束。"""
    if (
        len(line) > 320
        or re.search(r"[@＠]", line)
        or _discard_line(line)
        or _HIDDEN in selected[-1]
        or _MAIL.search(selected[-1])
    ):
        return False
    if _TEAM_LABEL.fullmatch(selected[-1]):
        return bool(_TEAM_DESCRIPTION.fullmatch(line))
    if not _BULLET.match(line):
        return False
    text = _SECTION_START.sub("", line)
    for label in reversed(selected[-12:]):
        if _BULLET.match(label):
            continue
        return bool(
            _PERKS_SECTION.fullmatch(label)
            and _MENTOR.search(text)
            or _REQUIREMENT_SECTION.fullmatch(label)
            and _CANDIDATE.search(text)
            or _DUTY_CAPTION.match(label)
            and _ANALYST_TASK.search(text)
        )
    return False


def _second_recipient(selected, line):
    if not _MAIL.fullmatch(line.rstrip("。，,;；、 ")):
        return False
    last = _MAIL.search(selected[-1])
    return bool(
        last
        and not selected[-1][last.end() :].strip("。，,;；、 ")
        and (
            _APPLY.search(selected[-1][: last.start()])
            or _MAIL.fullmatch(selected[-1])
            and len(selected) >= 2
            and _APPLY.search(selected[-2])
            and not _MAIL.search(selected[-2])
        )
    )


def _section_marker(line):
    """阅读器有时把【工作内容】展开成工作内容:，只在识别时视为等价。"""
    if len(line) >= 56:
        return ""
    value = re.sub(r"\s+", "", line)
    if value.endswith((":", "：")):
        value = value[:-1]
        if not value.startswith(("【", "[")):
            return "【" + value + "】"
    if value.startswith("[") and value.endswith("]"):
        return "【" + value[1:-1] + "】"
    return value


def _indexed_sections(lines):
    """先按版式找边界，连不可收录的题头也隔离，不能借用其后的投递地址。"""
    compact = [_section_marker(line) for line in lines]
    starts = []
    for pos, line in enumerate(lines):
        match = (
            _INDEXED_TITLE.fullmatch(letters.norm(line)) if len(line) < 160 else None
        )
        if not match:
            continue
        work = pos + 1
        while work < min(len(lines), pos + 4) and _UPDATE_TAG.fullmatch(compact[work]):
            work += 1
        if work < len(lines) and _CONTENTS.fullmatch(compact[work]):
            starts.append((pos, work, match[1]))
    if len(starts) < 2:
        return []
    bounds = []
    complete = False
    for k, (pos, work, role) in enumerate(starts):
        stop = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        demands = next(
            (j for j in range(work + 1, stop) if _QUALIFICATIONS.fullmatch(compact[j])),
            stop,
        )
        delivery = next(
            (j for j in range(demands + 1, stop) if _DELIVERY.fullmatch(compact[j])),
            stop,
        )
        complete |= delivery < stop
        bounds.append((pos, work, demands, delivery, stop, role))
    # 至少一组要出现完整三栏；其余分区缺栏则独立报缺，不能污染相邻岗位。
    return bounds if complete else []


def _discard_line(line):
    return (
        len(line) > 5000
        or _sensitive(line)
        or _LINK.search(letters.norm(line))
        or _SOCIAL.search(line)
        or _SOCIAL.search(_SECTION_START.sub("", line))
        or _PROMO.search(line)
        or _PUBLISHER.search(line)
        or _END.match(line)
        or _EDGE.fullmatch(line)
    )


def _indexed_details(lines):
    details = []
    for line in lines:
        if _BENEFIT.fullmatch(line):
            details.append(line)
            continue
        if (
            _discard_line(line)
            or re.search(r"[@＠]", line)
            or _MAIL_ALT.search(line)
            or _DATE.fullmatch(line)
        ):
            continue
        if (
            _DETAIL.search(line)
            or _LIST_DETAIL.search(line)
            or _BUBBLE_DETAIL.search(line)
            or _BUBBLE_TRAIT.search(line)
            or _FIELD.match(_SECTION_START.sub("", line))
            or details
            and _wrapped(details[-1], line)
        ):
            details.append(line)
    return details


def _indexed_delivery(lines, *, bare_first=False):
    """识别本栏原样给出的投递地址；不从前两栏、广告或下一岗补地址。"""
    out = []
    found = False
    for line in lines:
        if _discard_line(line) or _DATE.fullmatch(line):
            # 文章尾部的推广和留言之后不能再借邮件地址。
            break
        if _CONTENTS.fullmatch(_section_marker(line)) or (
            _INDEXED_TITLE.fullmatch(line)
            and _FINANCE.search(line)
            and re.search(r"[·|｜]", line)
        ):
            break
        if out and re.search(r"@[a-zA-Z\d.-]+$", out[-1]) and _ADDRESS_TAIL.match(line):
            out[-1] = _HIDDEN
            break
        series = _recipient_series(line)
        if not series and _mail_unclear(line):
            out.append(_HIDDEN)
            break
        address = _MAIL.search(line)
        if address:
            prefix, tail = line[: address.start()], line[address.end() :]
            direct = bare_first and not out and _MAIL.fullmatch(line)
            if not direct and not _APPLY.search(prefix):
                if found and _second_recipient(out, line):
                    out.append(line)
                    continue
                if not out or not _APPLY.search(out[-1]) or found or prefix.strip():
                    break
                if re.search(r"[a-zA-Z\d._+-]$", out[-1]) and not re.search(
                    r"e-?mail$", out[-1], re.IGNORECASE
                ):
                    out[-1] = _HIDDEN
                    break
                if not series and tail.strip("。;；,， ") and not _APPLY.search(tail):
                    break
            found = True
            out.append(line)
        elif _APPLY.search(line) or _NAME_TEMPLATE.search(line):
            out.append(line)
        elif found:
            break
        elif (
            _DETAIL.search(line)
            or _LIST_DETAIL.search(line)
            or _FIELD.match(_SECTION_START.sub("", line))
            or _CITY.search(line)
        ):
            out.append(line)
    return out


def _keep_section(s, lines, *, campus_first=False):
    """同篇多地展示的完全相同原文只记一次。不能按邮箱合并不同岗位。"""
    item = letters.norm("\n".join(_flatten(lines)))
    if campus_first:
        s.campus_priority.add(item)
    if item in s.parts:
        return
    if len(item) > 40_000 or len(s.parts) >= _MAX_PARTS:
        s.ignored += 1
        s.alert(_FRAGMENT)
        return
    if _HIDDEN in item:
        s.alert(_BAD_MAIL)
    elif not _MAIL.search(item) or _FOLDED.search(item):
        s.alert(_FRAGMENT)
    s.parts.append(item)


def _indexed_article(body, published):
    """只对重复的完整公众号版式启用。此处一组就是一岗，不能交给通用拆分再次切段。"""
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    sections = _indexed_sections(lines)
    if not sections:
        return None
    s = _Scan(numbered=True)
    for start, work, demands, delivery, stop, role in sections:
        if (
            delivery == stop
            or _discard_line(lines[start])
            or _discard_line(role)
            or re.search(r"[@＠]", _AT_SITE.sub("", role))
            or _NON_HEAD.search(role)
            and not re.search(r"[·|｜]", role)
            or not (_ROLE.search(role) or _FINANCE.search(role))
        ):
            s.ignored += 1
            s.alert(_FRAGMENT)
            continue
        duties = _indexed_details(lines[work + 1 : demands])
        criteria = _indexed_details(lines[demands + 1 : delivery])
        if not duties or not criteria:
            s.ignored += 1
            s.alert(_FRAGMENT)
            continue
        instructions = _indexed_delivery(lines[delivery + 1 : stop])
        # 单独保留发布日。合集标题留在来源记录，绝不替代岗位名或推定到岗季节。
        kept = [
            lines[start],
            *([f"发布于：{published.isoformat()}"] if published else []),
            *lines[start + 1 : work + 1],
            *duties,
            lines[demands],
            *criteria,
            lines[delivery],
            *instructions,
        ]
        _keep_section(s, kept)
    return s


def _regional_boundaries(lines, title):
    """城市计数是目录而非职位。标题只决定边界，敏感或残缺分区也不能串岗。"""
    sections = []
    counted = listed = False
    for index, line in enumerate(lines):
        if listed and (_PUBLISHER.search(line) or _END.match(line)):
            sections.append((index, False))
            break
        if len(line) > 180:
            continue
        norm = letters.norm(line)
        if _REGION_COUNT.fullmatch(norm):
            counted = True
            sections.append((index, False))
            continue
        marker = _REGION_TITLE.fullmatch(norm)
        if marker and (_POSITION.search(marker[1]) or _FINANCE.search(marker[1])):
            listed = True
            sections.append((index, True))
    if not listed or not (counted or _FINANCE_DIGEST.match(title)):
        return []
    sections.append((len(lines), False))
    return [
        (start, stop) for (start, is_post), (stop, _) in pairwise(sections) if is_post
    ]


def _regional_identity(head, body):
    """只交换首行【地点】的顺序；其余字段逐字比较，绝不对邮件、岗位做模糊匹配。"""
    marker = _REGION_TITLE.fullmatch(head)
    if not marker:
        return None
    label = re.split(r"[】\]]", head, 1)[0][1:]
    places = tuple(sorted(part.strip() for part in re.split(r"[/／、,，|｜]", label)))
    if not all(_CITY.fullmatch(part) for part in places):
        return None
    return places, marker[1], tuple(body)


def _campus_options(routes):
    """严格识别三项有序申请方式，略过网址和公众号名称。绝不把某行截断的地址接到下一行。"""
    if not (
        len(routes) >= 4
        and _ROUTES_LABEL.fullmatch(routes[0])
        and _CAMPUS_PORTAL.fullmatch(routes[1])
        and not _CONTROL.search(routes[1])
    ):
        return routes, False
    # 第二个选项有时在公众号名称两侧换行。合并只用于验证栏目，内容不入库。
    for pos in range(3, min(6, len(routes))):
        pieces = routes[2:pos]
        if any(len(x) > 180 or _discard_line(x) for x in pieces):
            break
        notice = re.sub(r"\s+", "", "".join(pieces))
        if not _CAMPUS_WECHAT.fullmatch(notice) or _discard_line(notice):
            continue
        line = routes[pos]
        mail = _MAIL.search(line)
        if (
            not mail
            or line.count("@") != 1
            or _discard_line(line)
            or _mail_unclear(line)
            or not _CAMPUS_MAIL.fullmatch(line[: mail.start()])
        ):
            break
        suffix = line[mail.end() :].strip()
        if suffix.strip("；;。") and not _CAMPUS_FORMAT.fullmatch(suffix):
            break
        keep = [routes[0], line]
        if pos + 1 < len(routes):
            nxt = routes[pos + 1]
            if not suffix and re.match(r"[a-zA-Z\d._%+\-]", letters.norm(nxt)):
                break
            if _CAMPUS_FORMAT.fullmatch(nxt) and not _discard_line(nxt):
                keep.append(nxt)
        return keep, True
    # 有校招推荐，但其余选项未严格匹配时，不能越过链接向后猜收件人。
    return routes[:1], True


def _regional_fields(lines):
    # 先锁定当前职位的正文和投递区。编辑、投稿、公众号声明不属于投递区。
    route = next(
        (
            j
            for j, line in enumerate(lines)
            if _POSTING_ROUTE.search(line)
            or _MAIL.search(line)
            or _MAIL_ALT.search(line)
            or "@" in line
        ),
        len(lines),
    )
    details = _indexed_details(lines[:route])
    duties = any(_DUTY_CAPTION.match(x) for x in details)
    requirements = any(_QUAL_CAPTION.match(x) for x in details)
    if not (duties or requirements) or len(details) < 2:
        return None
    # 如原文直接把完整邮箱放在地点和命名要求之间，前后都要有同岗依据。
    # 不能把上一行的残缺用户名、下一条消息的邮箱或页尾的编辑地址拼进来。
    direct = (
        duties
        and requirements
        and 0 < route < len(lines) - 1
        and bool(_MAIL.fullmatch(lines[route]))
        and lines[route - 1] in details
        and bool(
            _CITY_LABEL.search(lines[route - 1]) or _DETAIL.search(lines[route - 1])
        )
        and not _discard_line(lines[route + 1])
        and bool(
            _LETTER_FORMAT.search(lines[route + 1])
            or _NAME_TEMPLATE.search(lines[route + 1])
        )
    )
    routes, priority = _campus_options(lines[route:])
    return details + _indexed_delivery(routes, bare_first=direct), priority


def _regional_article(body, title, published):
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    regions = _regional_boundaries(lines, title)
    if not regions:
        return None
    s = _Scan(numbered=True, regional=True)
    seen = set()
    for start, stop in regions:
        head = lines[start]
        if _discard_line(head) or re.search(r"[@＠]", _AT_SITE.sub("", head)):
            s.ignored += 1
            s.alert(_FRAGMENT)
            continue
        lines_here = lines[start + 1 : stop]
        key = _regional_identity(head, lines_here)
        if key is not None and key in seen:
            continue
        fields = _regional_fields(lines_here)
        if not fields:
            s.ignored += 1
            s.alert(_FRAGMENT)
            continue
        if key is not None:
            seen.add(key)
        retained, priority = fields
        _keep_section(
            s,
            [
                head,
                *([f"发布于：{published.isoformat()}"] if published else []),
                *retained,
            ],
            campus_first=priority,
        )
    return s


def _scan(kind, name, body, title, published, c, *, single_bubble=False):
    """只对题头和招聘字段建立候选。片段不能穿过聊天分隔符或无关消息。"""
    s = _Scan()
    account = kind == "account"
    if account and (numbered := _indexed_article(body, published)) is not None:
        return numbered
    if account and (regional := _regional_article(body, title, published)) is not None:
        return regional
    isolated = bool(single_bubble and not account)
    selected = []
    shared = account and (
        bool(_SHARED.search(body))
        or len(re.findall(r"(?m)^【[^】\n]{1,32}实习(?:生)?】\s*$", body)) > 1
    )
    # 同一篇“暑期实习汇总”的每一岗都继承标题里的档期。
    # 混合档期只能依照各岗位自己的原文，不能从标题给其余岗位推定。
    seasons_in_title = set(_SEASON.findall(title))
    mixed = bool(seasons_in_title and set(_SEASON.findall(body)) - seasons_in_title)
    first = (
        title
        if account
        and not _FINANCE_DIGEST.match(title)
        and not (mixed and _TITLE_MULTI.search(title))
        else ""
    )
    shared_title = (
        first
        if len(seasons_in_title) == 1 and not mixed and _TITLE_MULTI.search(title)
        else ""
    )
    incomplete = False
    has_link = False

    def flush():
        nonlocal selected, first, incomplete, has_link
        if selected:
            _recognize(
                selected,
                first or (shared_title if _heading(selected[0]) else ""),
                published if account else None,
                kind,
                s,
                has_link,
            )
            if incomplete and not has_link:
                s.alert(_FRAGMENT)
            first = ""
        selected = []
        incomplete = has_link = False

    for original in body.splitlines():
        line = _CHINESE_SPACE.sub("", original.strip())
        if not line:
            continue
        if account and _PUBLISHER.search(line):
            flush()
            if s.parts:
                break
            continue
        if len(line) > 5000 or _CONTROL.search(line):
            incomplete = bool(selected)
            flush()
            continue
        if not _LINK.search(line) and _LINK.search(letters.norm(line)):
            incomplete = True
            continue
        if _LINK.search(line):
            if not account:
                before = len(s.links)
                _pick_links(s, line, c)
                has_link |= len(s.links) > before or bool(wx.links(line))
            # 所有正文 URL 都止于这里；来源只能是独立验证的公众号原文。
            line = _LINK.split(line, 1)[0].strip()
            if not line or not (_heading(line) or _FIELD.search(line)):
                continue
        # 只在有招聘题头且确认来自同一接收气泡时，允许“我们需要：”等栏目。
        # 栏目正文照常查对，禁止把聊天、密码或匿名发言人作为岗位内容接进来。
        anchored = isolated and any(_heading(x) for x in selected[:5])
        plain = _SECTION_START.sub("", line)
        field = _BUBBLE_FIELD.match(plain) if anchored else None
        check = plain[field.end() :].lstrip() if field else line
        if _sensitive(line) or _SOCIAL.search(check):
            flush()
            continue
        if _EDGE.fullmatch(line) or _END.match(line):
            flush()
            if account and _END.match(line) and s.parts:
                break
            continue
        if not field:
            line = _caption(line, name, selected[-1] if selected else "")
        if not line or not field and _SOCIAL.search(_SECTION_START.sub("", line)):
            flush()
            continue
        if account and (
            line == name or title and line.strip("【】[] ") == title.strip("【】[] ")
        ):
            continue
        if _FOLDED.search(line):
            incomplete = True
            if selected and _FOLDED.fullmatch(line.strip("【】[]()（） ")):
                selected.append(line)
                continue
        if (
            selected
            and re.search(r"@[a-zA-Z\d.-]+$", selected[-1])
            and _ADDRESS_TAIL.match(line)
        ):
            selected[-1] = _HIDDEN
            continue
        series = anchored and _recipient_series(line)
        if not series and _mail_unclear(line):
            # 绝不让 NFKC 或下游邮件提取器再从残片猜出一个地址。
            if selected or first:
                selected.append(_HIDDEN)
            elif _heading(line):
                selected.extend([_HEAD_STOP.split(line, 1)[0], _HIDDEN])
            else:
                s.alert(_FRAGMENT)
            continue
        if anchored and _within_bubble_section(selected, line):
            selected.append(line)
            continue
        if _repeat_in_duties(selected, line):
            selected.append(line)
            continue
        if not field and _heading(line):
            if selected and not shared and any(_heading(x) for x in selected):
                if selected[-1] == line:
                    continue
                # 刚才那行即使含“实习生”，仍属于福利或要求。真正的新题头须切段。
                prior_detail = (
                    anchored
                    and len(selected) > 1
                    and _within_bubble_section(selected[-13:-1], selected[-1])
                )
                if (
                    prior_detail
                    or not _heading(selected[-1])
                    or _MAIL.search(selected[-1])
                ):
                    flush()
            announcement = _ANNOUNCEMENT.match(line) if isolated else None
            boundary = _INLINE.search(line, _ROLE.search(line).end())
            if announcement and len(line) > 80 and len(line) > announcement.end():
                # 保留正式通知原句，只在首个完整岗位名后断行；不改写联系方式。
                end = announcement.end()
                if line[end] in "，,。：:；;":
                    end += 1
                selected.extend((line[:end], line[end:]))
            elif boundary and _MAIL.search(line):
                selected.extend(
                    (
                        line[: boundary.start()].rstrip(" ,，;；|·"),
                        line[boundary.start() :],
                    )
                )
            else:
                selected.append(line)
            continue
        if _ISSUER.fullmatch(line):
            if selected and _MAIL.search(selected[-1]):
                flush()
            selected.append(line)
            continue
        if not selected and not first:
            if _RECRUIT.search(line) and (_APPLY.search(line) or _DETAIL.search(line)):
                incomplete = True
            continue
        is_mail = _MAIL.search(line)
        # 单行地址仅跟在明确的投递字段后面，不能将截成两行的地址当作有效地址。
        if is_mail and not _APPLY.search(line[: is_mail.start()]):
            if anchored and _second_recipient(selected, line):
                # 同一气泡内，明确投递栏连续列出两个收件人，由下游标为多邮箱待核对。
                selected.append(line)
                continue
            if (
                selected
                and _APPLY.search(selected[-1])
                and not _MAIL.search(selected[-1])
            ):
                if re.search(r"[a-zA-Z\d._+-]$", selected[-1]) and not re.search(
                    r"e-?mail$", selected[-1], re.IGNORECASE
                ):
                    selected[-1] = _HIDDEN
                    continue
            else:
                flush()
                continue
            if line[: is_mail.start()].strip() or (
                not series
                and line[is_mail.end() :].strip("。;；,， ")
                and not _APPLY.search(line[is_mail.end() :])
            ):
                flush()
                continue
        if (
            _FIELD.match(_SECTION_START.sub("", line))
            or _DETAIL.search(line)
            or (selected or first)
            and not is_mail
            and letters.ROLE_DETAIL.search(line)
            or _APPLY.search(line)
            or is_mail
            or anchored
            and _continuation(selected, line, field)
            or account
            and selected
            and _BULLET.match(line)
            and not _MAIL.search(selected[-1])
            or _DATE.fullmatch(line)
            or _CITY.fullmatch(line.strip("市。 "))
            or selected
            and _wrapped(selected[-1], line)
        ):
            selected.append(line)
        elif selected and (_MAIL.search(selected[-1]) or _HIDDEN in selected[-1]):
            flush()
        elif selected and not account and not _FOLDED.search(line):
            # 未分类的群消息到此结束，尤其禁止把下一个气泡的邮箱拼给上一条。
            flush()
    if incomplete and not (selected or s.links or s.parts):
        s.alert(_FRAGMENT)
    flush()
    if account and not s.parts and (first or _RECRUIT.search(body)):
        s.alert(_FRAGMENT)
    if (
        isolated
        and not s.parts
        and not s.links
        and _APPLY.search(body)
        and _RECRUIT.search(body)
        and (
            letters.ROLE_DETAIL.search(body)
            or _DETAIL.search(body)
            and re.search(r"研究员|实习带教|日常补贴|实习培训", body)
        )
    ):
        # Only raise a counter for a truncated recruitment bubble. Its tail
        # must never become the role, or join a recipient from another post.
        s.alert(_FRAGMENT)
    return s


# 主键中的 job_id=0 表示群里的公开链接。公开文章无论何时补录，都能经
# article_jobs 追溯到先前的群。此表与 articles 同属本机辅助记录。
_TRACE = """
create table if not exists wx_entry_sources(
 job_id integer not null,channel text not null,source_key text not null,
 kind text not null,name text not null,title text not null,url text not null,
 observed text not null,method text not null,at text not null,
 primary key(job_id,channel,source_key))
"""


def traces(d, job_id):
    """读取附加来源，不改变首次收录的归属、数量或时间。"""
    if (
        type(job_id) is not int
        or job_id <= 0
        or not d.q(
            "select 1 from sqlite_master where type='table' and name='wx_entry_sources'"
        ).fetchone()
    ):
        return []
    rows = d.q(
        """select e.kind,e.name,e.title,e.url,e.observed,e.method,e.at
        from wx_entry_sources e join jobs j on j.id=?
        where e.job_id=j.id or (e.job_id=0 and e.url<>'' and
            (e.url=j.src or e.source_key in (select source_key from article_jobs where job_id=j.id)))
        order by e.at desc,e.rowid desc limit 64""",
        (job_id,),
    )
    return [dict(row) for row in rows]


def _article_ids(d, url):
    return [
        r[0]
        for r in d.q(
            """select id from jobs where src=?
        union select aj.job_id from article_jobs aj join jobs j on j.id=aj.job_id
        where aj.source_key=? order by 1""",
            (url, letters.key(url)),
        )
    ]


def _queue(d, url, source, at):
    return d.q(
        "insert or ignore into articles(url,source,added) values(?,?,?)",
        (url, source, at),
    ).rowcount


def _associate(d, url, ids, note):
    state = d.q("select state from articles where url=?", (url,)).fetchone()[0]
    # 再次路过已读文章时保留原来的人工补录标记，不倒退到待补录状态。
    if state == "完成":
        for uid in set(ids).union(_article_ids(d, url)):
            d.q(
                "insert or ignore into article_jobs values(?,?,'读取')",
                (letters.key(url), uid),
            )
    elif ids:
        article_flow.finish(d, url, ids, "读取", partial=note)
    elif note:
        d.q("update articles set state='待补录',retry=0 where url=?", (url,))
        d.issue(url, note)


def _existing(d, raw, item, today):
    import desk

    if item["addr"]:

        def fingerprint(role):
            # 相同真实邮箱、相同岗位，其余字形完全一致时容忍机构题头的 I/l 混淆。
            # 不改原字、不推断真实单位，尤其不把这种容错应用到收件人地址。
            return re.sub(r"^c[il1]cc(?=.{0,24}研究部)", "cicc", desk.compact(role))

        # 复用 Desk 的岗位指纹和档期界限，不为相同正文的另一种换行再加一行“重复”。
        for row in d.q(
            """select id,role,raw,created from jobs where addr=? and state not in
            ('排除','重复','历史群消息') order by id""",
            (item["addr"],),
        ):
            if fingerprint(row["role"]) == fingerprint(
                item["role"]
            ) and not seasons.distinct(row, raw, today):
                return row["id"]
    else:
        # 没有可信收件人时，只归并同名、原文完全相同的记录。
        # 发文日期是来源信息。明确残缺的二次截图不能覆盖已有的完整投递原文。
        def identity(text):
            return re.sub(
                r"\s+",
                "",
                "".join(
                    x
                    for x in text.splitlines()
                    if not _DATE.fullmatch(x)
                    and not (_HIDDEN in raw and (_HIDDEN in x or _MAIL.search(x)))
                ),
            )

        signature = identity(raw)
        if len(signature) >= 20:
            for row in d.q(
                """select id,raw,created from jobs where role=?
                and state not in ('排除','重复','历史群消息') order by id desc limit 128""",
                (item["role"],),
            ):
                if identity(row["raw"]) == signature and not seasons.distinct(
                    row, raw, today
                ):
                    return row["id"]
    return None


def _regional_prior(d, raw, item, today):
    """只在城市合集比对地点集合、完整标题与整篇正文。异稿不覆盖已投或排队的记录。"""

    def signature(text):
        head, *body = text.splitlines()
        if body and _DATE.fullmatch(body[0]):
            body = body[1:]
        return _regional_identity(head, body)

    current = signature(raw)
    if not current or not item["addr"]:
        return None, False
    variant = False
    for row in d.q(
        """select id,role,raw,created from jobs where addr=? and state not in
        ('排除','历史群消息') order by id""",
        (item["addr"],),
    ):
        previous = signature(row["raw"]) if row["raw"] else None
        if not previous or seasons.distinct(row, raw, today):
            continue
        if previous == current:
            return row["id"], False
        if previous[:2] == current[:2] or row["role"] == item["role"]:
            variant = True
    return None, variant


def _revision(d, prior, raw, item):
    """Only enrich an untouched, demonstrably truncated WeChat draft.

    Another city or an altered format is useful evidence, never authority
    to overwrite an existing application or send a second message.
    """
    if not item["addr"] or _FOLDED.search(raw) or _HIDDEN in raw:
        return ""
    old = d.q("select * from jobs where id=?", (prior,)).fetchone()
    if not old or not old["raw"] or old["addr"] != item["addr"]:
        return ""

    def places(text):
        return {
            city
            for match in _CITY_LABEL.finditer(text)
            for city in _CITY.findall(match[1])
        }

    def rules(text):
        return {
            re.sub(r"\s+", "", line).lower()
            for line in text.splitlines()
            if _LETTER_FORMAT.search(line)
            and re.search(
                r"投递|申请|应聘|姓名|简历|邮箱|邮件|附件|毕业|到岗|求职信", line
            )
        }

    before = old["raw"]
    sites, other = places(before), places(raw)
    formats, later = rules(before), rules(raw)
    if (sites and other and sites != other) or (formats and later and formats != later):
        return "variant"
    folded = bool(_FOLDED.search(before))
    if not folded and not (later and not formats or other and not sites):
        return ""
    # Do not upgrade if the other message removed or reordered any visible
    # text. A new city, new deadline or missing fragment is never guessed.
    whole = re.sub(r"\s+", "", raw).casefold()
    start = 0
    for piece in (
        part
        for line in before.splitlines()
        for part in _FOLDED.split(re.sub(r"\s+", "", line).casefold())
    ):
        if not piece:
            continue
        pos = whole.find(piece, start)
        if pos < 0:
            return "variant"
        start = pos + len(piece)
    if (
        old["role"] != item["role"]
        or old["state"] != "待勘误"
        or old["manual"]
        or old["sent"]
        or old["mid"]
        or old["due"]
        and old["due"] not in ("?", item.get("due"))
        or _CONDITION.search(whole)
        or len(set(m[0].lower() for m in _MAIL.finditer(raw))) != 1
        or not d.q("select 1 from wx_entry_sources where job_id=?", (prior,)).fetchone()
        or any(
            d.q(f"select 1 from {table} where job_id=? limit 1", (prior,)).fetchone()
            for table in (
                "review_work",
                "review_events",
                "jd_changes",
                "job_flags",
                "job_documents",
                "class_edits",
                "application_refs",
                "application_credits",
            )
        )
    ):
        return "variant"
    return "complete"


def _register(d, c, raw, src, ref, note, today, *, regional=False, notices=None):
    """在同一事务里完成判重、写入与待勘误检查。绝不传可信放行 origin。"""
    digest = letters.key(re.sub(r"\s+", "", raw).lower())
    if not (
        _FINANCE.search(raw)
        or re.search(c["金融机构"], raw, re.IGNORECASE)
        or re.search(c["优先"], raw, re.IGNORECASE)
    ):
        return None, 0
    prior = work_flow.supplement_id(d, digest)
    if prior:
        return prior, 0
    exact = d.q("select id,state,reason from jobs where uid=?", (digest,)).fetchone()
    archived = exact and exact["state"] == "重复" and exact["reason"] == _ARCHIVED
    if exact and not archived:
        return exact[0], 0
    item = letters.analyze(raw, c, today, note)
    if item["state"] == "排除":
        return None, 0
    prior, variant = _regional_prior(d, raw, item, today) if regional else (None, False)
    replacing = None
    if not prior and not variant:
        prior = _existing(d, raw, item, today)
        if prior and not regional and not archived:
            action = _revision(d, prior, raw, item)
            if action == "complete":
                # One transaction. If the new row cannot be written and
                # verified as pending, ingest rolls back the archive as well.
                replacing = prior
                d.q(
                    "update jobs set state='重复',reason=? where id=?",
                    (_ARCHIVED, prior),
                )
                prior = None
            elif action == "variant":
                prior, variant = None, True
    if prior:
        return prior, 0
    if archived:
        return exact[0], 0
    # Desk 的台账日志只记录通用来源标记。原文、标题和群名不进入日志。
    if (
        d._add(
            raw,
            "微信主窗口" if ref.kind == "群窗口" else "公众号阅读器",
            note,
            c,
            tracking=ref,
        )
        != 1
    ):
        raise ValueError(_FAILED)
    row = d.q("select id,state from jobs where uid=?", (digest,)).fetchone()
    if not row or row["state"] != "待勘误" and not (variant and row["state"] == "重复"):
        raise ValueError(_FAILED)
    if variant:
        # 即使地点顺序改变使通用岗位名判重未命中，也只能保留只读差异供核对。
        d.q(
            "update jobs set state='重复',reason=reason||'；'||? where id=?",
            (_REGIONAL_VARIANT, row["id"]),
        )
        d.q("update job_sources set initial='重复' where job_id=?", (row["id"],))
        if notices is not None:
            notices.append("已保留同岗不同版本，请在重复记录中核对地点和命名要求。")
    d.q(
        "update jobs set src=?,addr=case when ? then '' else addr end where id=?",
        (
            src,
            int(_HIDDEN in raw or bool(_CONDITION.search(re.sub(r"\s+", "", raw)))),
            row["id"],
        ),
    )
    if replacing:
        d.q(
            """insert or ignore into wx_entry_sources
            select ?,channel,source_key,kind,name,title,url,observed,method,at
            from wx_entry_sources where job_id=?""",
            (row["id"], replacing),
        )
        if notices is not None:
            notices.append("已用完整原文重新生成待勘误稿，原始片段已保留。")
    return row["id"], int(not variant and not replacing)


def _apply(d, c, kind, name, scan, title, url, day, method):
    import desk

    ref = origin(kind, name)
    source = _LABELS[kind] + " · " + name
    observed = day.isoformat() if day else ""
    src = (
        (url or source + (" · " + title if title else ""))
        if kind == "account"
        else (source + (" · 消息日期 " + observed if observed else ""))
    )
    now = desk.now()
    at = now.isoformat(timespec="seconds")
    added = duplicate = queued = 0
    notices = []
    ids = []
    if scan.parts or scan.links or url:
        d.q(_TRACE)

    def remember(job_id, link):
        d.q(
            """insert or ignore into wx_entry_sources values(?,?,?,?,?,?,?,?,?,?)""",
            (
                job_id,
                ref.channel,
                letters.key(link or title),
                kind,
                name,
                title,
                link,
                observed,
                method,
                at,
            ),
        )

    for link in scan.links:
        fresh = _queue(d, link, source, at)
        queued += fresh
        if not fresh:
            duplicate += 1
            ids.extend(_article_ids(d, link))
        remember(0, link)
    for raw in scan.parts:
        reasons = [_OCR if method == "ocr" else _READER]
        if raw in scan.campus_priority:
            reasons.append(_CAMPUS_FIRST)
        if _conflict(raw, "" if scan.numbered else title):
            reasons.append(_LOCATION)
        if _CONDITION.search(re.sub(r"\s+", "", raw)):
            reasons.append("原文要求不符合条件者勿投，请核对申请条件和投递邮箱")
        if _HIDDEN in raw:
            reasons.append(_BAD_MAIL.rstrip("。"))
        elif not _MAIL.search(raw) or _FOLDED.search(raw):
            reasons.append(_FRAGMENT.rstrip("。"))
        uid, fresh = _register(
            d,
            c,
            raw,
            src,
            ref,
            "；".join(reasons),
            now.date(),
            regional=scan.regional,
            notices=notices,
        )
        if not uid:
            scan.ignored += 1
            continue
        added += fresh
        duplicate += 1 - fresh
        ids.append(uid)
        remember(uid, url)
    note = "".join(scan.warnings)
    if url and (ids or note):
        _queue(d, url, source, at)
        _associate(d, url, ids, note)
    if not (ids or duplicate or queued or scan.ignored):
        scan.ignored = 1
    reason = (
        note
        or "".join(dict.fromkeys(notices))
        or (
            "已收录，请在待勘误中核对原文。"
            if added
            else "已收下公开文章链接，等待采集。"
            if queued
            else "已有记录，保留原稿。"
            if duplicate
            else _NO_HIT
        )
    )
    return _answer(
        reason,
        added=added,
        ids=ids,
        duplicate=duplicate,
        ignored=scan.ignored,
        partial=bool(note),
        links=queued,
    )


def ingest(
    d,
    c,
    *,
    kind,
    name,
    body,
    title="",
    url="",
    observed="",
    method="ocr",
    single_bubble=False,
):
    """将一次白名单内可见消息或文章入账。ids 包含原有岗位，links 只统计新排队的链接。

    observed 是原文可见日期，未知时留空。调用方负责精确核对群/号和确认消息区域，
    仅确认独立群接收气泡边界后才可传 single_bubble=True。截图、多段拼接和文章不启用。
    不应传入未裁剪的桌面、全部历史或其他会话。所有诊断均来自固定文案。
    """
    if (
        not all(
            isinstance(x, str) for x in (kind, name, body, title, url, observed, method)
        )
        or kind not in _LABELS
        or not isinstance(single_bubble, bool)
        or single_bubble
        and kind != "group"
        or method not in ("ocr", "reader")
        or not _valid_name(name)
        or len(title) > 500
        or len(observed) > 64
        or len(url) > 4096
    ):
        return _answer(_BAD_INPUT, ignored=1, partial=True)
    if len(body) > _MAX_TEXT or body.count("\n") > 4000 or not body.strip():
        return _answer(_FRAGMENT, ignored=1, partial=True)
    try:
        day = _day(observed)
    except (ValueError, OverflowError):
        return _answer("原消息日期无法确认，请核对原文日期。", ignored=1, partial=True)
    try:
        title = _safe_title(title) if kind == "account" else ""
        target = _safe_url(url, c) if url else ""
        scan = _scan(kind, name, body, title, day, c, single_bubble=single_bubble)
        if url and not target:
            scan.alert(_CHECK_LINK)
        if kind == "group":
            if target and target not in scan.links:
                scan.links.append(target)
            target = ""
        if not (scan.parts or scan.links or target and scan.warnings):
            return _answer(
                "".join(scan.warnings) or _NO_HIT,
                ignored=max(1, scan.ignored),
                partial=bool(scan.warnings),
            )
        d.q("savepoint wx_entries")
        try:
            result = _apply(d, c, kind, name, scan, title, target, day, method)
            d.q("release wx_entries")
            return result
        except BaseException:
            d.q("rollback to wx_entries")
            d.q("release wx_entries")
            raise
    except Exception:  # noqa: BLE001
        # 底层解析器/数据库错误中可能夹带输入，禁止把异常详情交给界面或日志。
        return _answer(_FAILED, ignored=1, partial=True)
