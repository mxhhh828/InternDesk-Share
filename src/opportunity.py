"""按招聘文本给实习岗位做浏览分类。这里的判断只用于展示，不能决定投递。"""

import re
import unicodedata
from functools import lru_cache

UNKNOWN = "待判断"
DIMENSIONS = {
    "track": "岗位方向",
    "side": "买卖方",
    "market": "市场",
    "org": "机构类型",
    "industry": "覆盖行业",
    "city": "工作地点",
}
TRACKS = {
    "行业研究": "行研、行业组和产业链研究",
    "投资研究": "个股、基金、组合及其他投研",
    "量化研究": "因子、系统化策略和量化投研",
    "宏观与策略": "宏观、商品与资产配置",
    "固收与信用": "债券、利率与信用研究",
    "股权与创投": "投资分析、项目尽调与投后",
    "投行与并购": "承销、保荐与财务顾问",
    "交易与衍生品": "投资交易、执行与衍生品",
    "风险与合规": "风险分析、合规与审计",
    "机构与销售": "机构客户、渠道与财富销售",
    "产品与运营": "基金运营、产品与客户服务",
    "技术与数据": "开发、数据、模型工程与运维",
    "职能与支持": "财务、人力、行政与支持岗位",
    "综合实习": "轮岗、暑期项目和管培计划",
    UNKNOWN: "方向需要补充",
}
SIDES = ("买方", "卖方", "支持与其他", UNKNOWN)
MARKETS = ("一级市场", "二级市场", "跨市场", "不适用", UNKNOWN)
ORGS = (
    "证券公司",
    "公募基金",
    "证券私募",
    "股权与创投机构",
    "银行",
    "银行理财子",
    "保险及险资",
    "资管机构",
    "期货公司",
    "信托公司",
    "财务顾问",
    "金融科技",
    "其他机构",
    UNKNOWN,
)
COVERAGE = {
    "科技与互联网": r"软件|互联网|计算机|人工智能|大模型|\bTMT\b|(?<![A-Z])AI(?![A-Z])|数据中心|云计算|网络安全|机器人",
    "电子与通信": r"半导体|电子|芯片|集成电路|通信|光模块|光通信|消费电子|算力硬件",
    "消费与零售": r"消费(?!电子)|零售|餐饮|食品|饮料|白酒|家电|纺服|纺织服装|美妆|社服|轻工",
    "医药与健康": r"医药|生物科技|医疗|创新药|器械|生命科学|生物技术|大健康",
    "新能源与电力": r"新能源|光伏|风电|电池|储能|电新|公用|电力|电网|电气设备|环保",
    "高端制造与汽车": r"高端制造|先进制造|装备|自动化|智能制造|汽车|智能驾驶|机械|军工|国防|航天|航空航天",
    "周期与材料": r"化工|材料|有色|金属|商品|煤炭|钢铁|黑色系|农业|农产品|农林牧渔|能源|石油|石化|能化|矿产",
    "金融与地产": r"非银|(?<!投资)银行业(?!务)|银行组|保险组|金融地产|大金融|房地产|地产|金融行业",
    "建筑与建材": r"建筑|建材|基建|水泥|基础设施建设",
    "交通与物流": r"交通运输|交运|航运|快递|物流|港口|铁路",
    "传媒与文化": r"传媒|文化娱乐|文娱|影视|游戏|出版|广告",
}
OPTIONS = {
    "track": list(TRACKS),
    "side": list(SIDES),
    "market": list(MARKETS),
    "org": list(ORGS),
    "industry": [*COVERAGE, "未指定"],
}
CITIES = """北京 上海 广州 深圳 杭州 南京 宁波 成都 武汉 天津 重庆 苏州 西安 合肥 济南 青岛 厦门 福州 大连 沈阳 长沙 郑州 昆明 南昌 香港 澳门 台北 珠海 佛山 东莞 惠州 中山 常州 嘉兴 无锡 南通 石家庄 哈尔滨 长春 太原 呼和浩特 乌鲁木齐 兰州 海口 三亚 南宁 贵阳 西宁 银川 拉萨 温州 金华 绍兴 湖州 江门 广东 浙江 江苏 山东 福建 新加坡 纽约 伦敦 东京 多伦多 悉尼""".split()
METRO = re.compile("|".join(CITIES))
ORG_RE = re.compile(
    r"(?m)^[ \t]*(?:公司名称|招聘单位|用人单位|招聘机构|雇主|企业名称|机构名称|所属公司|单位名称|公司简称)[】\]]?\s*[:：]\s*([^\n；;|]{2,76})"
)
ROLE_CUE = re.compile(
    r"(?m)^[ \t]*(?:【|\[)?(?:岗位职责|工作内容|实习内容|主要职责|职位描述|工作职责|实习职责|岗位描述|研究方向|投资方向|职责描述)(?:】|\])?\s*[:： ]?"
)
STOP = re.compile(
    r"(?:任职资格|岗位要求|任职要求|实习要求|相关要求|申请要求|应聘要求|投递邮箱|申请方式|实习地点|福利待遇|申请材料|投递方式|专业要求|职位要求|毕业时间)"
)
LOCATION = re.compile(
    r"(?:工作(?:城市|地点|地址|地)|办公(?:地址|地点|城市|地)|实习(?:地点|城市|地址|工作地|地)|可选地点|岗位地点|所在城市|base\s*(?:地|城市|在)?|location|(?:^|[\s【\[])(?:城市|地点|地址))(?:】|\])?[ \t]*[:：为]?[ \t]*\n?[ \t]*([^\n；;。]{1,145})",
    re.I | re.M,
)
# 只把熟悉的招聘简称作为分类提示。公司全文中的服务对象和覆盖行业不能替代招聘主体。
ORG_HINT = [
    (
        "股权与创投机构",
        r"创业投资|创投|风险投资|私募股权|产业投资基金|股权投资(?:基金|管理)|天使投资|创业基金|股权基金|创业资本|产业基金|创业投資|松禾资本|华映资本|源码资本|洪泰基金|金鼎资本|深创投|高瓴创投|红杉中国|经纬创投|启明创投|IDG资本|创新工场|嘉程资本|国泰海通开元|海通开元投资|国泰海通证裕投资",
    ),
    (
        "银行理财子",
        r"(?:银行)?理财(?:子公司|有限|股份|公司)|招银理财|工银理财|中银理财|农银理财|建信理财|兴银理财|信银理财|交银理财|平安理财|光大理财",
    ),
    (
        "保险及险资",
        r"人寿|财险|保险|再保|险资|国寿资产|平安资产|泰康资产|太保资产|人保资产|养老险",
    ),
    (
        "证券私募",
        r"私募证券|证券私募|证券投资私募|对冲基金|量化私募|凯丰投资|盛泉恒元|久铭投资|高毅资产|千象资产|茂源量化|安贤投资|量派投资|念空科技|幻方量化|九坤投资|明汯投资|衍复投资|卓识投资|宽德投资|灵均投资|淡水泉|景林资产|重阳投资|海宸投资|太衍基金|信璞投资|聚宽投资|洛书投资",
    ),
    (
        "公募基金",
        r"公募基金|公募机构|基金管理(?:有限|股份)|招商基金|泓德基金|平安基金|华夏基金|嘉实基金|易方达|南方基金|富国基金|广发基金|博时基金|中欧基金|华安基金|汇添富|万家基金|建信基金|鹏华基金|景顺长城|兴证全球|银华基金|华泰柏瑞基金|中庚基金|睿远基金|交银施罗德|国泰基金|工银瑞信|中银基金|华宝基金|汇丰晋信|安信基金|兴业基金|景顺长城基金|华商基金|永赢基金|东方红资产管理",
    ),
    ("期货公司", r"期货(?:有限公司|公司|股份|研究所|研究院|资管)?"),
    ("信托公司", r"信托"),
    (
        "银行",
        r"银行|汇丰中国|农商行|农信社|政策性行|渣打中国|招行|工行|交行|建设银行|中行|农行",
    ),
    (
        "证券公司",
        r"证券(?:集团|公司|有限|股份|研究所|研究院|资管)?|券商|中金公司|中金研究|中信建投|国泰海通|国泰君安|申万宏源|中泰研究|华泰联合|海通国际|中金财富|高盛|摩根士丹利|瑞银集团|麦格理",
    ),
    ("财务顾问", r"财务顾问|并购顾问|华兴资本|望华|并购咨询|独立FA|精品投行"),
    ("金融科技", r"金融科技|金融信息服务|金融数据|东方财富|同花顺|万得信息|恒生电子"),
    (
        "资管机构",
        r"广东民营投资|资产管理|资管|资产经营|投资管理|私募基金|资产运营|(?:资产|基金)$",
    ),
]

# 标题中明确的职能优先于部门和机构名称。例如“研究所机构销售”属于销售。
ROLE_RULES = [
    (
        "职能与支持",
        r"人力资源|人事|招聘岗|培训|组训|财务(?:部|实习|会计|岗|分析)|会计|行政|文秘|综合管理部|办公室助理|董办|综合支持|党务|法务|品宣",
    ),
    (
        "风险与合规",
        r"风控|合规|审计|风险管理|风险分析|风险控制|反洗钱|风险计量|内控|风险监控|精算",
    ),
    (
        "机构与销售",
        r"机构.{0,8}销售|机构业务|渠道|客户经理|财富顾问|理财经理|市场营销|销售交易|固定收益销售|FICC销售|债券销售|企业客户覆盖|机构服务|客户服务|销售支持|投资者关系|募资|资金募集|基金销售|市场部|金融产品销售|零售业务",
    ),
    (
        "产品与运营",
        r"运营|产品(?:部|岗|设计|实习生|经理|开发实习|支持|管理|策划)|估值核算|基金清算|体系运营|交易结算",
    ),
    (
        "技术与数据",
        r"数据库|数据(?:工程|开发|分析|平台|挖掘|科学)|算法(?:工程|研发|实习)|运维|系统开发|量化开发|模型.{0,4}开发|IT支持|软件(?:开发|实习)|程序员|前端|后端|C\+\+|开发工程|技术开发|机器学习工程|研发工程|测试工程",
    ),
    (
        "投行与并购",
        r"投资银行|投行|债承|债券承销|承做|承揽|保荐|并购(?:重组|顾问|咨询)|财务顾问|股权融资|发行承销|资本市场部|\b(?:ECM|DCM|IPO|M&A|FA)\b",
    ),
    (
        "股权与创投",
        r"创投|风险投资|创业投资|投资孵化|私募股权|股权投资|产业投资|创业基金|并购投资|投后|早期投资|投资部.{0,4}(?:医疗|新能源)|(?<![A-Za-z])(?:PE|VC|PEVC)(?![A-Za-z])",
    ),
    (
        "量化研究",
        r"量化|量投|量价|多因子|因子研究|高频研究|统计套利|金融工程|金工|数理研究|算法交易|策略回测|CTA|Alpha|Quant",
    ),
    (
        "固收与信用",
        r"固定收益|固收|信用研究|信用分析|利率研究|利率策略|信用债|可转债|转债研究|债券研究|债券投资|债券分析|票据投资|ABS研究",
    ),
    (
        "行业研究",
        r"行业研究|行研|产业研究|行业分析|行业组|产业分析|行业实习|产业链研究|行业助理|行业研究所",
    ),
    (
        "宏观与策略",
        r"宏观|总量|大类资产|策略研究|资产配置|商品研究|商品策略|期货研究|策略组|海外策略|首席经济学家",
    ),
    ("交易与衍生品", r"交易员|交易|衍生品|做市|期权|场外业务|套利"),
    (
        "投资研究",
        r"投研|投资研究|股票|权益投资|基金研究|权益研究|研究员|投资经理|研究助理|研究岗|分析师|投资组合|基金经理|组合管理|个股|基金评价|投资分析|指数研究|研究实习|指数投资|FOF|MOM|研究部实习|研究所实习|自营二级|二级买方|自营投资",
    ),
    (
        "综合实习",
        r"管培|轮岗|(?:暑期|寒假)实习生?(?:项目|计划)?$|实习生项目|实习生计划|实习生岗位|实习计划|暑期项目",
    ),
]
PRIMARY = r"一级市场|私募股权|创业投资|创投(?:项目|基金)|未上市|投资项目尽调|项目尽职调查|项目源|项目筛选|项目评估|投后管理|投前|初创企业|拟投项目|被投企业|种子轮|成长期项目|IPO|财务顾问|承销|股权融资|股权投资|Pre-?IPO|早期投资|尽调报告|融资顾问|融资项目"
SECONDARY = r"二级市场|期货因子|商品期货|股指期货|高频盘口|成交分析|CTA策略|证券组合|股票池|公募基金研究|持仓跟踪|股票|个股|A股|港股|美股|因子(?:挖掘|研究|策略)|收益率曲线|可转债|基金净值|估值模型.{0,12}股价|日频|日内交易|实盘|高频(?:策略|交易)|交易策略|配置组合|证券交易|证券研究报告|衍生品|资产定价"
HEDGE = r"证券投资基金|量化基金|量化投资|对冲基金|证券私募|私募证券|量化私募"
RESEARCH = (
    "行业研究",
    "投资研究",
    "宏观与策略",
    "量化研究",
    "固收与信用",
    "交易与衍生品",
)
SUPPORT = ("职能与支持", "风险与合规", "产品与运营", "技术与数据")


def match(pattern, text):
    return re.search(pattern, text, re.I)


def first_match(rules, text):
    for value, pattern in rules:
        q = match(pattern, text)
        if q:
            return value, q[0]
    return UNKNOWN, ""


def clean(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()


def company_name(role, text):
    source = ORG_RE.search(text)
    if source:
        name = re.split(
            r"(?:工作性质|工作地点|职位类别|招聘职位|职位名称|实习地点|招聘人数|岗位职责|岗位名称)[ :：]",
            source[1],
        )[0]
        if len(name) <= 58 and "@" not in name:
            return clean(name)
    parts = re.split(r"[·｜|]|(?:\s+[—-]\s+)", role)
    if (
        len(parts) > 1
        and 2 <= len(parts[0].strip()) <= 38
        and not match(r"实习|招聘|行研|暑期", parts[0])
    ):
        return clean(parts[0])
    value = re.sub(
        r"^(?:[\[【(][^\]】)]{1,18}[\]】)]|202\d年?|寒假|暑期|招募|日常|全职|北京|上海|深圳|广州|急招|实习|[·:\- /])+",
        "",
        role,
    )
    link = match(
        r"^(.{1,25}?(?:银行理财子|理财有限责任公司|证券|券商|中金公司|资本|基金管理有限公司|基金|保险|人寿|信托|资产管理|投资管理|期货|创投|银行(?!部)|集团|资管|(?:私募|公募|投行|机构)))(?:[ ·\–-]?)(.*)$",
        value,
    )
    if link and not match(r"岗位|实习|工作|助理|行业|投资银行|研究所", link[1]):
        return link[1]
    return ""


def cities(role, text):
    fields = []
    for m in LOCATION.finditer(text):
        prefix = text[max(m.start() - 12, 0) : m.start()]
        if match(
            r"邮件|标题|主题|期望|意向|申请人|填写|注明|文件名|命名|姓名|投递|简历",
            prefix,
        ):
            continue
        val = re.split(
            r"职责|应聘|任职|邮件|薪资|投递|职位描述|邮箱|学历|简历|专业要求|申请条件|工作时间|岗位要求|公司简介|联系人|工作内容",
            m[1],
        )[0]
        if val.strip():
            fields.append(val[:86])
    fields += re.findall(r"[\[【(（]([^\]】)）]{1,22})[\]】)）]", role)
    fields += re.findall(
        r"(?im)^\s*(?:地点|城市)?\s*(?:base|坐标)\s*[:： ]*([^\n；。]{1,34})", text
    )
    if not fields and match(r"\bremote\b|支持远程|可远程|远程实习|线上实习", text):
        fields = ["远程"]
    out = []
    for line in fields:
        names = list(dict.fromkeys(METRO.findall(line)))
        if any(x not in ("广东", "浙江", "江苏", "山东", "福建") for x in names):
            names = [
                v for v in names if v not in ("广东", "浙江", "江苏", "山东", "福建")
            ]
        out.extend(x for x in names if x not in out)
        if (
            not match(
                "不接受远程|不支持远程|不可远程|不支持线上|不能远程|不能线上", line
            )
            and match(r"远程|线上|remote", line)
            and "远程" not in out
        ):
            out.append("远程")
    if not out and match(r"不限|全国", " ".join(fields)):
        out = ["全国 / 不限"]
    if len(out) > 1:
        out = [
            x for x in out if x not in ("广东", "浙江", "江苏", "山东", "福建")
        ] or out
    return out[:12] or ["未注明"]


def job_text(role, text, employer):
    pieces = role.split(" · ")
    title = pieces[-1].strip()
    if len(pieces) >= 3 and title in {
        "实习留用",
        "日常实习",
        "留用实习",
        "实习",
        "实习生",
        "暑期实习",
        "校招",
    }:
        title = pieces[-2].strip()
    if (
        employer
        and title.startswith(employer)
        and len(title) > len(employer) + 1
        and not match(r"^(?:私募|公募|券商|基金|证券|创投|保险|投资银行)$", employer)
    ):
        title = title[len(employer) :]
    hit = ROLE_CUE.search(text)
    duties = STOP.split(
        text[hit.end() : hit.end() + 900]
        if hit
        else "\n".join(text.splitlines()[1:])[:420]
    )[0]
    duties = re.sub(
        r"(?m)^(?:公司名称|招聘单位|公司介绍|机构名称|工作地点|岗位名称|公司简介|单位简介).*",
        "",
        duties,
    )
    return title, duties


def kind_of(employer, role, raw):
    # 防止把“某证券投资银行部”和“银行业研究”误作银行。
    root = (
        employer
        or re.split(
            r"行业研究|投研|研究所|投资银行部|资管部|研究部|投行部|研究院|金融工程|量化研究|研究员|实习生|策略组|银行业",
            role,
        )[0]
    )
    if match(
        r"期货业协会|银行业协会|证券业协会|基金业协会|基金行业协会|保险行业协会|投资基金业协会|交易所$",
        root,
    ):
        return "其他机构", "行业自律组织或交易场所"
    if match("证券|券商", root) and not match(
        "证券投资基金|私募证券|证券私募|证券投资私募", root
    ):
        return "证券公司", "招聘主体或岗位前缀含证券、券商"
    for kind, pattern in ORG_HINT:
        if kind == "公募基金" and match("私募|创投|创业|股权|产业基金", root):
            continue
        if kind == "银行" and match(r"投资银行|银行业|银行组", root):
            continue
        m = match(pattern, root)
        if m:
            return kind, "机构名称线索 · " + m[0]
    if root and match(r"资管|基金|投资|资本|资产|量化", root):
        if match(
            r"私募股权|创业投资基金|创业投资机构|早期投资机构|产业投资基金|风险投资机构",
            raw,
        ):
            return "股权与创投机构", "机构介绍提及创业投资或私募股权"
        if match(r"私募证券|证券私募|对冲基金|量化私募", raw):
            return "证券私募", "机构介绍提及证券类私募"
    if employer and match(
        r"美团|字节跳动|腾讯|阿里巴巴|京东|百度|拼多多|生命科学|制造有限公司|药业",
        employer,
    ):
        return "其他机构", "已识别为产业或互联网公司"
    return UNKNOWN, "招聘主体信息不足，未从研究对象推断机构"


def direction_of(title, work, org, role):
    q = match(
        r"投行部|投资银行部|投行实习生|精品投行|投行项目|债券融资|债务融资|兼并收购",
        role,
    )
    main, term = first_match(ROLE_RULES, title)
    if (
        match("资管|资产管理|基金研究|基金投资", title)
        and not match("运营|行政|销售|合规|风控|产品经理", title)
        and match("业绩归因|收益归因|基金遴选|基金筛选|基金评价", work)
    ):
        return "投资研究", "基金遴选、评价或业绩归因"
    if (
        org == "财务顾问"
        and match("PTA|实习", title)
        and match("并购交易|财务顾问|兼并收购|融资咨询", work)
    ):
        return "投行与并购", "财务顾问岗位涉及并购交易或融资咨询"
    if (
        main in (UNKNOWN, "综合实习", "投资研究")
        and match("投资经理|投资团队", work)
        and match("项目尽调|项目尽职调查", work)
        and not match(SECONDARY, work)
    ):
        return "股权与创投", "职责包含协助投资经理尽调项目"
    if (
        main == UNKNOWN
        and match("实习生?", title)
        and match("各部门辅助|多个部门|轮岗培训|部门根据", work)
    ):
        return "综合实习", "多个部门的综合实习安排"
    if (
        org == "股权与创投机构"
        and match(
            r"投资(?!者)|投研|投资助理|项目助理|投资分析|行业分析|股权|项目经理|实习生$",
            title,
        )
        and main in (UNKNOWN, "投资研究", "综合实习")
    ):
        if not match(r"二级市场|股票|证券投资|量化|个股|行业研究|行研", title):
            return "股权与创投", "创投机构的投资或项目岗位"
    if q and main not in SUPPORT and main != "机构与销售":
        return "投行与并购", "岗位名称 · " + q[0]
    if main != UNKNOWN:
        return main, "岗位名称 · " + term
    if match(r"研究所|研究部|研究院|研究中心|行业组", role) and any(
        match(v, title) for v in COVERAGE.values()
    ):
        return "行业研究", "研究部门和标题中的行业方向"
    if match(r"投资实习|投资助理|投资项目|投资岗|投资业务", title):
        if match(PRIMARY, work) and not match(SECONDARY, work):
            return "股权与创投", "投资岗位涉及项目筛选、尽调或投后"
        return "投资研究", "岗位名称含投资或投资助理"
    if match("并购|财顾|融资实习", title) and org in ("证券公司", "财务顾问"):
        return "投行与并购", "招聘机构与并购融资方向"
    if match(r"研究所|研究部|研究院|研究组|研究中心", role) and org == "证券公司":
        return "投资研究", "券商研究部门，具体覆盖行业未明"
    if work:
        if match(r"量化策略|量价因子|量化因子|策略回测|信号研究", work):
            return "量化研究", "工作内容涉及因子或策略回测"
        if match(
            r"行业研究|深度研究报告|产业链调研|行业数据库|行业研报|行业跟踪", work
        ):
            return "行业研究", "职责涉及持续行业研究"
        if match(r"个股研究|投资组合|权益研究|股票研究|投资研究", work):
            return "投资研究", "工作内容含个股或组合研究"
        if match(r"投资尽调|项目挖掘|投资项目|拟投项目", work) and match(PRIMARY, work):
            return "股权与创投", "工作内容含项目投资与尽调"
    return UNKNOWN, "岗位名称和职责未明确具体职能"


def side_of(role, work, track, org):
    if track in SUPPORT:
        return "支持与其他", "按本岗位职能归入支持岗位"
    if match("买方.{0,6}卖方|卖方.{0,6}买方", role):
        return UNKNOWN, "标题同时提及买卖双方"
    if org == "证券公司" and track in RESEARCH:
        owning = match(
            r"自营(?:业务|投资|账户|组合|产品|部门|团队)|直投业务|自有资金|投委会|服务基金经理|为.{0,6}(?:持仓|组合经理)",
            work,
        )
        clients = match(r"向机构客户|客户路演|对外发布|卖方研报|发布研究报告", work)
        if owning and not clients:
            return "买方", "岗位职责明确围绕" + owning[0]
        if clients and not owning and not match(r"自营|买方|券商资管", role):
            return "卖方", "岗位职责明确面向外部客户或发布研究"
    if match(
        r"自营|买方|券商资管|资管(?:计划|业务部|部|投研|子公司|投资)|资产管理(?:部|业务|计划)|直投|另类投资|自有资金",
        role,
    ):
        return "买方", "岗位明示资管、自营、直投或买方职责"
    if match("卖方|承销|保荐|债承|承做|研究所.{0,12}机构销售", role):
        return "卖方", "岗位明示卖方研究或承销销售职责"
    if track == "投行与并购" and org != "股权与创投机构":
        return "卖方", "投行业务或融资顾问"
    if track == "机构与销售":
        if org in ("证券公司", "期货公司"):
            return "卖方", "券商或期货机构销售"
        return "支持与其他", "募资、渠道和客户服务单列"
    if org == "其他机构" and match("协会|交易所", role):
        return "支持与其他", "行业组织，未从事直接投资或销售"
    if track == "综合实习":
        return UNKNOWN, "综合项目尚未指定业务部门"
    if org == "证券公司" and (
        track in RESEARCH or match("研究所|研究部|研究中心|研究院", role)
    ):
        if match(
            r"研究所|研究部|研究院|研究中心|研究团队|首席经济学家办公室|对外发布|机构客户|客户路演|卖方研报|行业组",
            role + " " + work,
        ):
            return "卖方", "券商研究部门或服务机构客户"
        if track == "行业研究":
            return "卖方", "券商行业研究，未见自营或资管标注"
    if track == "股权与创投" and org not in ("证券公司", "财务顾问", "其他机构"):
        return "买方", "股权投资和项目筛选方向"
    if track in RESEARCH and org in (
        "公募基金",
        "证券私募",
        "股权与创投机构",
        "资管机构",
        "银行理财子",
        "保险及险资",
        "信托公司",
    ):
        return "买方", "投资管理机构的研究或交易岗位"
    if track in RESEARCH and match(
        r"基金经理|组合经理|实盘交易|投委会|投资组合管理", work
    ):
        return "买方", "工作直接支持组合管理或投资决策"
    if track in RESEARCH and match(
        r"为.{0,6}机构客户|向客户提供|卖方研究|客户路演", work
    ):
        return "卖方", "职责面向外部研究客户"
    return UNKNOWN, "未明确服务对象，不凭行研或投研字样猜测"


def market_of(role, work, track, org, side):
    if match(r"一二级|一级.{0,6}二级|二级.{0,6}一级|一、二级|一二联动", role):
        return "跨市场", "标题同时提及一级和二级"
    if match(r"一级市场|一级投资|一级研究", role):
        return "一级市场", "标题明确一级市场"
    if match(r"二级市场|二级投资|二级研究|自营二级|二级买方|二级投研", role):
        return "二级市场", "标题明确二级市场"
    if track in SUPPORT and not match(
        r"量化开发|投资系统|交易系统|交易运维|量化风控", role
    ):
        return "不适用", "通用职能岗位不强制分市场"
    if track == "投行与并购":
        return "一级市场", "按招聘中的融资、发行及交易顾问方向归组"
    if track == "股权与创投":
        return "一级市场", "项目、股权或创投方向"
    if track == "机构与销售" and org == "证券公司" and match("研究所|研究部", role):
        return "二级市场", "证券研究部门的机构服务岗位"
    if (
        track == "机构与销售"
        and org == "证券公司"
        and match("FICC|固收|固定收益|衍生品", role)
    ):
        return "二级市场", "固定收益或衍生品销售"
    if track == "量化研究" and match(
        "CTA|期货因子|商品期货|实盘|二级市场", role + " " + work
    ):
        return "二级市场", "量化交易或期货策略研究"
    if track in ("机构与销售", "综合实习"):
        return "不适用" if track == "机构与销售" else UNKNOWN, "未指定具体投资市场"
    if match(
        r"一级市场|投资项目尽调|拟投项目|私募股权|投前|投后|一级项目|未上市企业|初创企业",
        work,
    ) and not match(SECONDARY, work):
        return "一级市场", "职责围绕一级市场项目"
    if match(SECONDARY, role) or match(SECONDARY, work):
        return "二级市场", "标题或职责涉及公开交易品种"
    if org == "股权与创投机构" and track in RESEARCH:
        return "一级市场", "创投机构研究，未标注二级市场"
    if track in ("量化研究", "固收与信用", "交易与衍生品") or match(
        r"量化开发|交易系统|交易运维|量化风控", role
    ):
        return "二级市场", "按量化、债券研究或交易方向归组"
    if track in RESEARCH and (
        side == "卖方"
        or org in ("证券私募", "公募基金", "证券公司", "银行理财子", "期货公司")
    ):
        return "二级市场", "证券研究与投资管理方向"
    return UNKNOWN, "未发现足够的一级或二级市场线索"


@lru_cache(maxsize=3072)
def classify(role, text):
    role = clean(role)
    text = unicodedata.normalize("NFKC", text)
    company = company_name(role, text)
    org, og = kind_of(company, role, text)
    title, work = job_text(role, text, company)
    track, tg = direction_of(title, work, org, role)
    side, sg = side_of(role, work, track, org)
    market, mg = market_of(role, work, track, org, side)
    focus = re.sub(r"新能源", "电新", title)
    ind = []
    if track in (*RESEARCH, "股权与创投", "投行与并购"):
        extra = re.findall(
            r"(?:聚焦|专注|研究方向|所属行业|行业方向|投资方向|跟踪行业|重点行业|重点覆盖|主要覆盖|研究领域|覆盖方向|覆盖板块)[:：为在于 ]?([^。；;\n]{1,55})",
            work,
        )
        focus += " " + " ".join(extra)
        ind = [k for k, p in COVERAGE.items() if match(p, focus)]
    topics = ind[:4] or ["未指定"]
    city = cities(role, text)
    return dict(
        company=company or "机构待确认",
        track=track,
        side=side,
        market=market,
        org=org,
        industry=topics,
        city=city,
        why=dict(
            track=tg,
            side=sg,
            market=mg,
            org=og,
            industry="按岗位名称或明确覆盖方向" if ind else "未找到明确的覆盖行业",
            city="按地点字段和岗位标注"
            if city != ["未注明"]
            else "未识别地点，未推测机构所在地",
        ),
    )
