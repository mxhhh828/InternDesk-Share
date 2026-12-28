"""识别针对邮件正文的中文篇幅要求，按完整段落选择稿件，不在半句话处截断。"""

import re
import unicodedata
from functools import lru_cache
from posting_name import split_site

TARGET = re.compile(
    r"正文|邮件内容|自我介绍|自荐理由|申请理由|申请动机|个人介绍|求职动机|申请原因|邮件中.{0,9}(?:介绍|说明)|自荐邮件"
)
NON_BODY = re.compile(
    r"摘要|报告|研报|作品|案例分析|附件|简历|论文|周报|写作样本|求职信[（(]?PDF|另附|阅读笔记|实习总结|研究框架|每篇|研究结论"
)
LIMIT = re.compile(
    r"(?:(不得少于|不能少于|不应少于|不少于|不低于|不超过|不得超过|不能超过|不要超过|勿超过|勿超|不超|至多|不多于|最多|少于|低于|控制在|不高于|限|不少于|不低于|至少|多于|超过|约|大约|≤|≥|<|>)\s*)?(?<!\d)([1-9][0-9]{1,3})\s*(?:[-~～至到—–]\s*([1-9][0-9]{1,3})\s*)?(?:个)?(?:汉字|中文字|字数|字符|字)(以内|之内|内|以下|以上|左右|起|上下)?"
)
WHERE = re.compile(r"字数|篇幅|长度|限字")


def read_line(s):
    text = re.sub(r"\s+", "", s)
    matches = list(TARGET.finditer(text))
    if not matches:
        return None
    i = 0
    for found in LIMIT.finditer(text):
        head, num, end, tail = found.groups()
        while i + 1 < len(matches) and abs(
            matches[i + 1].start() - found.start()
        ) < abs(matches[i].start() - found.start()):
            i += 1
        nearby = matches[i]
        start = min(nearby.end(), found.start())
        last = max(nearby.start(), found.end())
        if (
            last - start > 45
            or NON_BODY.search(text[start:last])
            or re.search("不限制|不限字|字数不限", text)
        ):
            continue
        if not (
            head
            or end
            or tail
            or WHERE.search(text)
            or re.search(r"用\d+字|写\d+字", text)
        ):
            if not re.fullmatch(
                r"[:(]?(?:需|为|要求|约为|共)?", text[nearby.end() : found.start()]
            ):
                continue
            if re.match(
                r"(?:的)?(?:报告|研报|摘要|选股思路|小作文|回答|研究|笔记)",
                text[found.end() :],
            ):
                continue
            head = "约"
        lo = hi = aim = 0
        n = int(num)
        if end:
            lo, hi = n, int(end)
            if hi < lo:
                return None
        elif head in (
            "不得少于",
            "不能少于",
            "不应少于",
            "不少于",
            "不低于",
            "至少",
            "≥",
            "多于",
            "超过",
            ">",
        ) or tail in ("以上", "起"):
            lo = n + int(head in ("多于", "超过", ">"))
        elif head in ("约", "大约") or tail in ("左右", "上下"):
            aim = n
        else:
            hi = n - int(head in ("少于", "低于", "<"))
        # “个人介绍限字”可能与签名、固定表格并存。整个邮件写短，但只按正文硬性限字给出超限提示。
        part = (
            nearby[0] not in ("正文", "邮件内容")
            or re.search(
                r"自我介绍|自荐理由|申请理由|申请动机|申请原因", text[start:last]
            )
            is not None
        )
        label = (
            f"约 {aim} 字"
            if aim
            else (
                f"{lo}–{hi} 字"
                if lo and hi
                else f"至少 {lo} 字"
                if lo
                else f"限 {hi} 字"
            )
        )
        return dict(min=lo, max=hi, aim=aim, part=part, label=label, quote=s[:220])
    return None


@lru_cache(maxsize=768)
def parse(raw):
    if not raw or "字" not in raw:
        return None
    normalized = unicodedata.normalize("NFKC", raw)
    options = []
    for line in re.split(
        r"[\n。；;]|,(?=(?:邮件)?(?:正文|申请理由|申请动机|自我介绍))", normalized
    ):
        if "字" not in line:
            continue
        found = read_line(line.strip())
        if found:
            options.append(found)
    if not options:
        return None
    firm = [v for v in options if not v["part"]]
    selected = firm or options
    if len({(v["min"], v["max"], v["aim"]) for v in selected}) > 1:
        return dict(
            min=0,
            max=0,
            aim=0,
            part=False,
            conflict=True,
            label="多处限字",
            quote=" / ".join(x["quote"] for x in selected)[:320],
        )
    result = selected[0]
    parts = [row for row in options if row["part"]]
    if firm and parts:
        return dict(
            result,
            segment=parts[0],
            quote=(result["quote"] + " / " + parts[0]["quote"])[:320],
        )
    return result


def note(rule, text):
    if not rule:
        return ""
    if rule.get("conflict"):
        return "正文有多种篇幅要求，请按原文核对。"
    chars = len(text.strip())
    solid = len(re.sub(r"\s", "", text))
    if rule["part"]:
        return "原文对部分内容规定了篇幅，请选中相应段落核实字数。"
    if rule["max"] and chars > rule["max"]:
        return f"正文{rule['label']}，当前 {chars} 字。请核对篇幅。"
    if rule["min"] and solid < rule["min"]:
        return f"正文{rule['label']}，目前不计空白 {solid} 字，请核对篇幅。"
    if rule.get("segment"):
        return "另有分段要求 " + rule["segment"]["label"] + "，请选中相应段落核实字数。"
    return ""


def focus(role):
    name, _ = split_site(role)
    parts = name.split(" · ")
    one = (
        parts[-2]
        if len(parts) > 1
        and parts[-1]
        in ("实习留用", "留用实习", "实习", "日常实习", "暑期实习", "校招")
        else parts[-1]
    )
    text = re.sub(r"实习生$", "实习", one)
    text = re.sub(r"\(校招\)$", "实习", text)
    text = re.sub(r"(?:岗|岗位)?\(实习生?\)$", "实习", text)
    text = re.sub(r"\((?:日常实习|实习|暑期|实习生|可留用|可转正)\)$", "", text)
    if len(text) > 22:
        text = re.sub(r"\([^()]+\)", "", text)
    return text or role


def brief(role, work):
    # 只陈述简历支持的事实。目标动作都用将来语气，不把岗位要求写成自己的经历。
    cases = [
        (
            "消费|餐饮|食品|零售",
            "关注同店经营",
            "学习跟踪门店和同店销售的变化",
            "我会把新店和老店的经营数据分开，试着找出增长来自新增门店还是单店表现改善。",
        ),
        (
            "新能源|电新|储能|光伏",
            "关注成本传导",
            "学习跟踪产业链的价格传导",
            "我想用不同环节的价格、库存和出货量检验自己的理解，尤其关注价格变化反映到财报中的时间。",
        ),
        (
            "电子|芯片|半导体",
            "关注芯片供需",
            "学习跟踪半导体产业链",
            "我会先整理公司的产品和客户结构，再对照库存、出货量与下游需求，检查三者给出的信号是否一致。",
        ),
        (
            "银行业|非银|保险行业",
            "关注定价差异",
            "学习分析金融机构的风险和盈利",
            "我会把财报中披露的数据与业务结构、监管要求放在一起核对，再分析同业间的口径差别。",
        ),
        (
            "债券|固收|信用|评级",
            "关注偿债来源",
            "学习跟踪偿债能力",
            "我想从债务期限和经营回款入手，弄清风险在报表上是从哪一行开始显现的。",
        ),
        (
            "(?<!量化)(?<!交易)策略(?!研发)|宏观|总量|大类资产",
            "关注行业跟踪",
            "学习从数据变化判断景气拐点",
            "我会把指标当期的变化和上一期判断放在一起看，先找出原来没能解释的地方。",
        ),
        (
            r"量化|因子|CTA|高频|交易策略|策略研发|衍生品|金融工程",
            "关注回测的样本外表现",
            "学习验证信号的稳定性",
            "我很想跟着团队做一次完整的检验，把样本区间、调仓时点和交易成本对结果的影响分别说清楚。",
        ),
        (
            "风控|风险管理|保险精算|定价|农险|精算",
            "关注风险识别",
            "学习核验风险假设",
            "我会特别留意样本口径和异常观测，记录不同假设对测算结果的影响。",
        ),
        (
            "并购|投行|承做|承销|股权融资",
            "关注项目尽调",
            "从核对财报和项目材料做起",
            "我会先将财务数据追溯到原始披露，把不同文件里的差异列成问题清单，方便团队复核。",
        ),
        (
            "创投|投资经理|股权投资|创业投资|产业投资|硬科技",
            "关注客户需求",
            "学习结合客户反馈判断项目价值",
            "我很想用项目实践中遇到的问题去理解早期投资，尤其是团队会怎样验证产品的真实需求。",
        ),
        (
            "行研|行业研究|研究所|投研|公司研究|研究员|研究助理|股票研究|研究部",
            "关注公开披露",
            "继续追踪行业变化对公司利润的影响",
            "我会记录哪些判断能被下一份财报检验，再把实际披露与预期对照，梳理偏差的原因。",
        ),
        (
            "开发|编程|数据分析|人工智能|算法|大模型|机器学习",
            "关注数据质量",
            "用代码改进数据处理",
            "我会先梳理需求和使用场景，再用小样本核对处理前后的差异，把可复用的步骤整理成脚本。",
        ),
        (
            "招聘|人力资源|活动|营销|客户|销售|会务|渠道|运营|市场部",
            "重视团队协作",
            "把沟通和跟进工作做细",
            "我会把每次沟通的结果、待确认的事项和时间点分开记录，尽量让下一次联系更有针对性。",
        ),
        (
            "产品|保险|理赔",
            "关注用户需求",
            "学习把一线问题落实到产品细节",
            "我会把实际使用场景和条款要求逐一对照，先找到最容易让用户误解的环节。",
        ),
        (
            "基金|资产管理|投资|交易",
            "关注组合表现",
            "学习跟踪组合风险",
            "我想理解团队会怎样把行业比较和公司研究转化为组合决策，尤其是在原来假设不再成立的时候。",
        ),
    ]
    return next(
        (
            (proof, wish, plan)
            for text in (role, work[:480])
            for pattern, proof, wish, plan in cases
            if re.search(pattern, text, re.I)
        ),
        (
            "重视资料核对",
            "从资料核对和整理做起",
            "我会保留每个关键数字的出处，把还需要确认的问题及时反馈给带教老师。",
        ),
    )


def adapt(
    rule,
    normal,
    short,
    role,
    work,
    f,
    task,
    story,
    action,
    opening,
    closing,
    custom=False,
    concise=False,
):
    """格式、称呼和用户明示的经历优先；过短或过长的要求留人复核。"""
    if not rule or rule.get("conflict"):
        return short if concise else normal
    lo, hi, aim = rule["min"], rule["max"], rule["aim"]
    goal = aim or (hi if hi else lo)
    if (
        concise
        and not aim
        and (not hi or len(short) <= hi)
        and len(re.sub(r"\s", "", short)) >= lo
    ):
        return short
    if (
        not aim
        and (not hi or len(normal) <= hi)
        and len(re.sub(r"\s", "", normal)) >= lo
    ):
        return normal
    facts = f"我是{f['学校']}{f['专业']}专业的{f['姓名']}，{f['年级']}，{f['毕业']}。"
    schedule = f"{f['到岗']}可到岗，"
    if f["每周"]:
        schedule += "每周" + f["每周"] + "，"
    schedule += f"能实习{f['时长']}。"
    reason, desire, plan = brief(role, work)
    role_name = focus(role)
    heading = f"{opening}{facts}我想申请{role_name}。"
    sign = f"{f['姓名']}\n{f['电话']}".strip()
    end = "谢谢您！"
    samples = [normal, short]
    if not custom:
        samples.extend(
            [
                f"{opening}我是{f['姓名']}，{f['年级']}，{f['毕业']}。我想申请{role_name}。{schedule}",
                f"{opening}{f['姓名']}，{f['年级']}，{f['毕业']}。希望申请{role_name}，{f['到岗']}到岗，实习{f['时长']}。",
            ]
        )
    if custom:
        samples.extend(
            [
                "\n\n".join([heading, task + story, schedule + end]),
                "\n\n".join([heading, story, schedule + end]),
                "\n\n".join([heading, task, schedule + end]),
            ]
        )
    else:
        samples.extend(
            [
                "\n\n".join([heading, task + story, plan, schedule + closing, sign]),
                "\n\n".join(
                    [
                        opening,
                        facts + f"我想申请{role_name}。" + task,
                        story,
                        plan,
                        f"实习期间，我愿意{action}。" + schedule,
                        closing,
                        sign,
                    ]
                ),
                "\n\n".join([heading, task + story, schedule + end, sign]),
                "\n\n".join([heading, story, schedule + end]),
                "\n\n".join([heading, f"我{reason}。" + task, schedule + end]),
                "\n\n".join([heading, f"我{reason}，希望{desire}。", schedule + end]),
                f"{opening}{facts}我想申请{role_name}。我{reason}，希望{desire}。{schedule}{end}",
                f"{opening}我是{f['学校']}{f['姓名']}，{f['年级']}，{f['毕业']}。我{reason}，想应聘{role_name}。{schedule}谢谢！",
                f"{opening}我是{f['姓名']}，{f['年级']}，{f['毕业']}。我{reason}，希望{desire}。{schedule}谢谢！",
            ]
        )
    candidates = [
        m
        for m in samples
        if (not hi or len(m) <= hi) and len(re.sub(r"\s", "", m)) >= lo
    ]
    if not candidates:
        if lo:
            return max(samples, key=len)
        return min(samples, key=len)
    return min(candidates, key=lambda x: abs(goal - len(x)))
