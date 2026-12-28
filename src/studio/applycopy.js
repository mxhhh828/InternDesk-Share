// 邮件的草稿始终是唯一文本来源。切换网页短版只选原有完整句子，不覆盖手动编辑。
const personal =
  /@|\b1[3-9]\d{9}\b|待填写?|^(?:电话|邮箱|姓名|学校|联系方式|手机号|此致|敬礼|老师您好|尊敬的|您好|你好|感谢|谢谢|祝|简历随|随信|随函|附件中|附件为|随邮件|期待有机会|盼望您的|我的联系方式|我叫|我想申请|我希望申请|希望申请|我想应聘|写信是想申请|这次来信|我目前就读|本人就读|我是.{0,32}(?:大学|学院|年级|毕业|专业|大二))|(?:到岗|出勤|可实习|能实习|实习时长|连续实习|毕业时间|年毕业|简历附|随信附|随附简历|每周[可能]|^应聘岗位|申请岗位[:：])/
const clean = (s) =>
  String(s || '')
    .replace(/\r\n?/g, '\n')
    .trim()
const sentences = (s) =>
  s
    .match(/[^。？！!?]+[。？！!?]+[”」]?|[^。？！!?]+$/gu)
    ?.map((x) => x.trim())
    .filter(Boolean) || []
export function motivation(raw) {
  const text = clean(raw)
  const english = text.match(
    /Why I am interested in this role:\s*([\s\S]*?)\s*Relevant experience:\s*([\s\S]*?)\s*Past work example/i,
  )
  if (english)
    return [english[1], english[2]]
      .map(clean)
      .filter((x) => x && !personal.test(x))
      .join('\n\n')
  return text
    .split(/\n+/)
    .map((part) => {
      const block = part.trim()
      if (
        !/[\u4e00-\u9fff]/.test(block) ||
        block.includes('待填') ||
        /^(?:岗位|申请信息|性别|附件|电话|姓名|专业|邮箱|年级|学历)[：:]/.test(block)
      )
        return ''
      return sentences(block)
        .filter((x) => !personal.test(x))
        .join('')
    })
    .filter((block) => block.length >= 15 && /[。！？!?][”」]?$/.test(block))
    .join('\n\n')
}
export function brief(core, cap = 100) {
  if (!core || core.length <= cap || !/[\u4e00-\u9fff]/.test(core)) return ''
  const list = sentences(core)
    .filter((x) => x.length <= cap && /[。？！!?][”」]?$/.test(x))
    .slice(0, 24)
  let best = '',
    rank = -1
  for (let i = 0; i < list.length; i++) {
    const first = list[i]
    if (
      /^(?:为此|这个|这些|两段|那|后来|再|也|所以|这件事|这两|顺着|正因|而|它|这段|换成|这让|这次|相比之下|把这|把两)/.test(
        first,
      )
    )
      continue
    for (let j = i; j < list.length; j++) {
      const second = i === j ? '' : list[j]
      if (
        j > i + 1 &&
        /^(?:沿着|这个|这|但|所以|那|两段|把这|把两|这段|顺着|相比之下|它|换成|因此|后来|这样的|再)/.test(
          second,
        )
      )
        continue
      const value = first + second
      if (value.length > cap || value.length < 25) continue
      const interest = /很想|兴趣|好奇|想申请|希望|想学|想弄|愿意|关心|吸引|想试|我想|期待|最想|[？?]/.test(
        value,
      )
      const proof = /做过|参与过|我在|之前|项目时|实习时|独立研究|我关心|我想把|我希望从|我想从/.test(
        value,
      )
      const score =
        (interest ? 115 : 0) + (proof ? 80 : 0) + (i === 0 ? 33 : 0) + (j === i + 1 ? 14 : 0) + value.length
      if (score > rank) {
        rank = score
        best = value
      }
    }
  }
  return best
}
export function variants(body) {
  const full = clean(body),
    core = motivation(full),
    short = brief(core)
  const views = []
  if (core && core !== full) views.push(['core', '申请理由', core])
  if (short) views.push(['brief', '100 字内', short])
  views.push(['full', '邮件全文', full])
  return views
}
const knownBoard = new Set([
  'qzzyd.com',
  'xiaozhaobao.com.cn',
  'jinliqiuzhi.com',
  'www.ruyuejian.com',
  'streetintern.com',
])
const knownHiring = new Set([
  'cmfchina.zhiye.com',
  'campus.51job.com',
  'career.cmbchina.com',
  'wetalent.pingan.com',
  'wecruit.hotjob.cn',
])
export function destinations(j) {
  const rows = [...new Set([...j.links.map((r) => r.url), j.source].filter(Boolean))]
  const options = []
  for (const url of rows) {
    let parsed
    try {
      parsed = new URL(url)
    } catch {
      continue
    }
    if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.port) continue
    const host = parsed.hostname
    const source = url === j.source
    const job = j.links.some((x) => x.url === url && x.direct === true)
    const detail = source || knownBoard.has(host) || /\.edu\.cn$/.test(host)
    const hiring = knownHiring.has(host)
    const kind = job
      ? '岗位申请'
      : hiring
        ? '招聘入口'
        : source
          ? '招聘原文'
          : detail
            ? '岗位说明'
            : '文内链接'
    options.push({ url, host, job, source, kind, order: job ? 0 : hiring ? 1 : source ? 2 : detail ? 3 : 4 })
  }
  return options.sort((a, b) => a.order - b.order)
}
