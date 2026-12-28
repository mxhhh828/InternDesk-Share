// 四种视图共用相同的条件。只从当前工作台快照取数。
import { state, source, byId, h, num, btn, iconbtn, ico, badge, cx, A, empty } from './ui.js'

import {termNames,kindNames,inSeason} from './arrival.js'
export const modes = [
  ['cards', '分组', 'grid'],
  ['list', '列表', 'table'],
  ['board', '进度', 'kanban'],
  ['calendar', '日历', 'calendar'],
]
export const scopes = [
  ['all', '全部'],
  ['research', '行研与投研'],
  ['pending', '待核对'],
  ['today', '今日新增'],
  ['favorite', '已收藏'],
]
export const kinds = {
  track: '岗位方向',
  side: '买卖方',
  market: '市场',
  org: '机构类型',
  industry: '覆盖行业',
  city: '工作地点',
  company: '招聘机构',
  channel: '采集渠道',
  stage: '当前进度',
  via: '投递方式',
  level: '优先程度',
  arrivalType:'实习时间',
  arrivalWindow:'到岗匹配',
  window: '入库时间',
}
export const arrays = (v) => (Array.isArray(v) ? v : [v])
export const stages = {
  待核对: ['edit', 'amber'],
  需网申: ['web', 'violet'],
  待发: ['clock', 'violet'],
  已申请: ['send', 'green'],
  有进展: ['mail', 'green'],
  备选: ['archive', ''],
  需核实: ['warn', 'red'],
  已结束: ['circle', ''],
}
export const workStages = ['待核对', '需网申', '需核实']
export const tasks = (j) => workStages.includes(j.stage)
export const themeFor = (j) => stages[j.stage]?.[1] || ''
export const valueName = (k, v) => (k === 'channel' ? source(v)?.name || '已停用渠道' : String(v))
export const simple = (q) => ({
  mode: q.mode,
  group: q.group,
  sort: q.sort,
  q: q.q,
  scope: q.scope,
  filters: structuredClone(q.filters),
})
export const base = () => ({
  mode: 'cards',
  group: 'track',
  sort: 'rec',
  scope: 'all',
  q: '',
  filters: {},
  month: '',
  date: '',
  limit: 85,
  active: 0,
  saved: 0,
})
export function normalize(v) {
  const s = { ...base(), ...structuredClone(v || {}) }
  if (!modes.some((m) => m[0] === s.mode)) s.mode = 'cards'
  if (!scopes.some((m) => m[0] === s.scope)) s.scope = 'all'
  if (!/^(?:rec|-?(?:new|due|org|type|role|stage))$/.test(s.sort)) s.sort = 'rec'
  if (!Object.hasOwn(kinds, s.group)) s.group = 'track'
  return s
}
// 常用简称只补充搜索索引，不影响分类或投递偏好。
const terms = {
  行业研究: '行研',
  投资研究: '投研',
  证券公司: '券商',
  买方: 'buyside buy-side',
  卖方: 'sellside sell-side',
}
const months = ['一','二','三','四','五','六','七','八','九','十','十一','十二']
const fold = (v) => v.normalize('NFKC').toLowerCase()
  .replace(/(十二|十一|十|[一二三四五六七八九])\s*月/g,(_,m)=>(months.indexOf(m)+1)+'月')
  .replace(/(\d)\s*月\s*(\d+)\s*日/g,'$1月$2日')
export function joinRows(rows) {
  const ranks = new Map(state.data.work.tasks.map((id, i) => [id, i]))
  const deferred = new Set(state.data.work.later)
  return rows.flatMap((o) => {
    const j = byId(o.id)
    if (!j) return []
    const name = source(j.channel)?.name || '其他渠道'
    const level = j.priority ? '优先岗' : '其他'
    const score = fold(
      [
        j.role,
        o.company,
        o.track,
        terms[o.track],
        o.side,
        terms[o.side],
        o.org,
        terms[o.org],
        o.via,
        level,
        o.market,
        inSeason(j)?termNames[j.arrival?.status]:'',
        j.arrival?.label,
        kindNames[j.arrival?.kind],
        j.arrival?.kind==='summer'?'暑假':'',
        ...o.city,
        ...o.industry,
        j.state,
        name,
        o.status,
        String(o.id),
        '#' + o.id,
        o.stage,
      ].join(' '),
    )
    const arrived = j.arrived.slice(0, 10)
    const age = Math.floor((Date.parse(state.data.day) - Date.parse(arrived)) / 86400000)
    const window =
      age === 0
        ? ['今天', '近 7 天', '近 30 天']
        : age >= 1 && age < 7
          ? ['近 7 天', '近 30 天']
          : age >= 7 && age < 30
            ? ['近 30 天']
            : ['更早']
    return [
      {
        ...j,
        ...o,
        arrivalType:kindNames[j.arrival?.kind]||'时间未注明',
        arrivalWindow:inSeason(j)?termNames[j.arrival?.status]||'不限时间':'已结束或已申请',
        search: score,
        arrived,
        level,
        window,
        channelName: name,
        deferred: deferred.has(o.id),
        rank: ranks.get(o.id) ?? (o.stage === '待发' ? 1e6 : o.stage === '备选' ? 2e6 : 3e6),
      },
    ]
  })
}
export function inScope(j, key) {
  if (key === 'research') return ['行业研究', '投资研究'].includes(j.track)
  if (key === 'pending') return tasks(j) && j.stage !== '需核实' && !j.deferred
  if (key === 'today') return j.arrived === state.data.day
  if (key === 'favorite') return state.starred.has(j.id)
  return true
}
export function filtered(rows, q, omit = '') {
  const f = Object.entries(q.filters || {}).filter(([k, v]) => k !== omit && v.length)
  const words = fold(q.q || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
  return rows.filter(
    (j) =>
      inScope(j, q.scope) &&
      words.every((term) => {
        if (term.startsWith('#')) return '#' + j.id === term
        if (['行研与投研', '行研投研', '行研/投研'].includes(term)) return inScope(j, 'research')
        if(/^\d{1,2}月/.test(term)){
          let from=0
          while(from<j.search.length){
            const i=j.search.indexOf(term,from)
            if(i<0)return false
            if(i===0||!/\d/.test(j.search[i-1]))return true
            from=i+1
          }
          return false
        }
        return j.search.includes(term)
      }) &&
      f.every(([k, set]) => arrays(j[k]).some((x) => set.includes(x))),
  )
}
const byDue = (j) => (j.due && j.due !== '?' ? j.due : '9999-12-31')
export function sorted(rows, q) {
  const reverse = q.sort.startsWith('-')
  const key = q.sort.replace(/^-/, '')
  const sort = {
    rec: (a, b) => a.rank - b.rank || b.score - a.score,
    new: (a, b) => b.arrived.localeCompare(a.arrived),
    due: (a, b) => byDue(a).localeCompare(byDue(b)),
    stage: (a, b) => Object.keys(stages).indexOf(a.stage) - Object.keys(stages).indexOf(b.stage),
    org: (a, b) => a.company.localeCompare(b.company, 'zh'),
    type: (a, b) => a.org.localeCompare(b.org, 'zh') || a.company.localeCompare(b.company, 'zh'),
    role: (a, b) => a.role.localeCompare(b.role, 'zh'),
  }[key]
  return rows.slice().sort((a, b) => {
    if (key === 'due' && (byDue(a) === '9999-12-31' || byDue(b) === '9999-12-31'))
      return sort(a, b) || b.id - a.id
    return (reverse ? sort(b, a) : sort(a, b)) || (key === 'new' && reverse ? a.id - b.id : b.id - a.id)
  })
}
export function groupBy(rows, key, choices = []) {
  const by = new Map(choices.map((k) => [k, []]))
  for (const j of rows)
    for (const v of arrays(j[key])) {
      if (!by.has(v)) by.set(v, [])
      by.get(v).push(j)
    }
  const all = [...by].filter(([k, items]) => items.length)
  if (!choices.length || ['company', 'city', 'channel'].includes(key)) {
    all.sort(
      (a, b) =>
        Number(['待判断', '未注明', '机构待确认'].includes(a[0])) -
          Number(['待判断', '未注明', '机构待确认'].includes(b[0])) || b[1].length - a[1].length,
    )
  }
  return all
}
const visuals = {
  行业研究: 'chart',
  投资研究: 'pie',
  量化研究: 'pulse',
  宏观与策略: 'globe',
  固收与信用: 'coins',
  股权与创投: 'branch',
  投行与并购: 'bank',
  交易与衍生品: 'chart',
  风险与合规: 'shield',
  机构与销售: 'people',
  产品与运营: 'grid',
  技术与数据: 'stack',
  职能与支持: 'jobs',
  综合实习: 'school',
  待判断: 'info',
  证券公司: 'chart',
  公募基金: 'pie',
  证券私募: 'coins',
  股权与创投机构: 'branch',
  银行: 'bank',
  银行理财子: 'bank',
  保险及险资: 'shield',
  资管机构: 'stack',
  买方: 'pie',
  卖方: 'chart',
  一级市场: 'branch',
  二级市场: 'pulse',
}
const summaries = {
  买方: '管理资金、选择标的与投资决策',
  卖方: '服务投资者与融资方，提供研究或交易支持',
  一级市场: '股权投资、项目尽调、发行与承销',
  二级市场: '证券研究、组合管理与交易',
  跨市场: '岗位明确同时涉及一级和二级',
  不适用: '通用支持、渠道或职能岗位',
  支持与其他: '运营、人力、产品及后台支持',
  证券公司: '研究所、投行、资管和自营等部门',
  公募基金: '基金管理、投资研究和运营支持',
  证券私募: '证券研究、量化与交易策略',
  股权与创投机构: '项目投资、产业研究与投后管理',
}
// 分组页给「待处理」和「今日新增」使用与列表一致的筛选条件。
// 明天再看属于待处理存量，只有连续核对会按工作台待办排除这些岗位。
function distinct(rows, key) {
  const count = new Map()
  for (const row of rows) {
    for (const raw of arrays(row[key])) {
      const name =
        key === 'company'
          ? raw.replace(/(?:管理)?(?:股份有限公司|有限责任公司|有限公司|合伙企业).*$/, '')
          : raw
      if (!name || ['机构待确认', '待判断', '未指定', '未注明'].includes(name)) continue
      count.set(name, (count.get(name) || 0) + 1)
    }
  }
  return [...count]
    .sort((a, b) => b[1] - a[1])
    .map(([name]) => name)
    .slice(0, 3)
    .join('、')
}
const moreTitle = { track: '更多方向', side: '其他业务', market: '其他市场分类', org: '其他机构类型' }
const subTitle = {
  track: '研究与业务范围',
  side: '主要业务',
  market: '主要业务',
  org: '主要业务',
  industry: '岗位方向',
  city: '岗位方向',
  company: '岗位方向',
  channel: '岗位方向',
}
const statTitles = { all: '全部岗位', work: '待处理', fresh: '今日新增' }
export function groupQuery(q, name, part = 'all') {
  const next = simple(q)
  next.mode = 'list'
  next.filters[q.group] = [name]
  if (part === 'fresh') next.filters.window = ['今天']
  if (part === 'work') {
    next.filters.stage = q.filters.stage?.length
      ? q.filters.stage.filter((s) => workStages.includes(s))
      : [...workStages]
  }
  return next
}
const toStat = (name, label, type, n, hero = false) => {
  const color = n ? '' : ' none'
  const amount = n ? (type === 'fresh' ? '+' : '') + num(n) : '0'
  const title = statTitles[type]
  const hint = type === 'work' ? '，含资料核对、网申和需核实的岗位' : ''
  const stat = `<span class="num">${amount}</span>${hero ? `<small>${title}</small>` : ''}`
  if (!n) return `<span class="book-stat${color}" title="${title} 0" aria-label="${title} 0">${stat}</span>`
  return `<button class="book-stat" ${A('lib-explore', name)} data-part="${type}" title="${h(title + ' ' + n + hint)}" aria-label="${h(label + '，' + title + ' ' + n + ' 个')}">${stat}</button>`
}
const core = ['track', 'side', 'market', 'org']
export function groupRail(group) {
  const grouped = core.includes(group)
  return `<div class="switch-groups" role="group" aria-label="岗位分组">
    ${core.map((k) => `<button ${A('lib-group', k)} aria-pressed="${group === k}" class="${cx(group === k)}">${k === 'market' ? '一级与二级' : kinds[k]}</button>`).join('')}
    <button ${A('lib-more-groups')} aria-pressed="${!grouped}" class="${cx(!grouped)}">${grouped ? '更多' : h(kinds[group])}${ico('down', 14)}</button></div>`
}
export function cards(b, q, rows) {
  const group = q.group
  const pack = groupBy(rows, group, b.choices[group]).filter(
    ([name]) => !q.filters[group]?.length || q.filters[group].includes(name),
  )
  const surface = core.indexOf(group)
  // 同一类别固定使用同一个模型，筛选后不把「待判断」提升为重点分组。
  const lead = surface >= 0 ? b.choices[group].slice(0, 2) : []
  const feature = pack.length === 1 ? 1 : pack.filter(([k]) => lead.includes(k)).length
  const categories = pack.slice(0, q.limit).map(([name, items]) => {
    const label = valueName(group, name)
    const work = items.filter(tasks).length
    const today = items.filter((j) => j.arrived === state.data.day).length
    const total = items.length
    const exampleKey = group === 'company' ? 'city' : 'company'
    const examples = distinct(items, exampleKey)
    const desc =
      (group === 'track' ? b.tracks[name] : surface >= 0 ? summaries[name] : '') || distinct(items, 'track')
    const openTitle = h(`查看${label}的 ${num(total)} 个岗位`)
    const stats = (hero = false) =>
      toStat(name, label, 'all', total, hero) +
      toStat(name, label, 'work', work, hero) +
      toStat(name, label, 'fresh', today, hero)
    return { name, label, desc, examples, openTitle, stats, model: lead.indexOf(name) }
  })
  const showcases = categories
    .slice(0, feature)
    .map(
      ({ name, label, desc, openTitle, stats, model }) =>
        `<article class="book-feature ${model < 0 ? 'concise' : model ? 'lathe' : 'relief'}">
     ${model < 0 ? '' : `<canvas data-folio="${model}" data-phase="${surface}" aria-hidden="true"></canvas>`}
     <div class="book-description">
      <h2><button aria-label="${openTitle}" ${A('lib-explore', name)} title="${openTitle}"><span class="ellipsis">${h(label)}</span>${ico('arrow', 21)}</button></h2>
      <p>${h(desc)}</p>
     </div>
     <div class="book-summary">${stats(true)}</div>
     </article>`,
    )
    .join('')
  const entries = categories
    .slice(feature)
    .map(({ name, label, desc, examples, openTitle, stats }) => {
      const icon =
        visuals[name] ||
        { org: 'bank', city: 'location', industry: 'globe', company: 'company', channel: 'web' }[group] ||
        'tag'
      return `<article class="book-item">
      <h3><button aria-label="${openTitle}" title="${openTitle} · ${h([desc, examples].filter(Boolean).join(' · '))}" ${A('lib-explore', name)}>${ico(icon, 18)}<span class="ellipsis">${h(label)}</span></button></h3>
      <span class="ellipsis book-desc" title="${h(desc)}">${h(desc || '—')}</span>
      <span class="ellipsis book-examples" title="${h(examples)}">${h(examples || '—')}</span>
      ${stats()}
      ${ico('right', 16)}
     </article>`
    })
    .join('')
  const hint = ['city', 'industry'].includes(group) ? '同一岗位可在多组出现' : ''
  const subtitle = feature ? moreTitle[group] : kinds[group]
  return `${showcases ? `<div class="book-shelf ${cx(feature === 1, 'solo')}">${showcases}</div>` : ''}
    ${
      entries
        ? `<div class="book-directory ${cx(['company', 'channel'].includes(group), 'wide-first')}">
     ${hint ? `<p class="book-hint">${h(hint)}</p>` : ''}
     <div class="book-item book-labels"><span>${h(subtitle)}<small>${num(pack.length - feature)}</small></span>
      <span class="book-desc">${h(subTitle[group])}</span><span class="book-examples">${group === 'company' ? '主要地点' : '招聘机构'}</span>
      <span>全部岗位</span><span title="资料核对、网申和需核实的岗位">待处理</span><span>今日新增</span><span></span></div>
     ${entries}</div>`
        : ''
    }
    ${pack.length === 1 ? list(b, q, rows) : ''}
    ${q.limit < pack.length ? `<div class="more-opps">${btn('lib-load', '继续显示 · 还有 ' + num(pack.length - q.limit) + ' 组', 'down')}</div>` : ''}`
}
export const statTag = (j) =>
  badge(j.stage === '需网申' && j.teaser ? '公开线索' : j.stage, themeFor(j), true)
const day = (d) =>
  d?.length === 10 ? d.slice(d.slice(0, 4) === state.data.day.slice(0, 4) ? 5 : 2).replaceAll('-', '/') : ''
const soon = (j) =>
  j.due &&
  j.due !== '?' &&
  Math.abs(Date.parse(j.due) - Date.parse(state.data.day)) < 86400000 * 4 &&
  j.due >= state.data.day
export const deadline = (j) =>
  j.due === state.data.day
    ? '今天截止'
    : day(j.due)
      ? day(j.due) + ' 截止'
      : j.due === '?'
        ? '日期待核'
        : '未注明截止日'
export const star = (j) =>
  iconbtn(
    'lib-star',
    state.starred.has(j.id) ? '取消收藏' : '收藏岗位',
    'star',
    'star-opp ' + cx(state.starred.has(j.id), 'saved'),
    j.id,
  )
export const subtitle = (j) =>
  [j.track, ...j.industry.filter((x) => x !== '未指定'), j.city.join(' / ')].join(' · ')
const rowBtn = (j, cls = '', inner = '') =>
  `<button class="${cls}" ${A('lib-peek', j.id)} title="${h(j.role)}">${inner}</button>`
const tableCols = [
  ['岗位与方向', 'role'],
  ['机构类型', 'type'],
  ['业务类型', ''],
  ['地点', ''],
  ['进度', 'stage'],
  ['截止日期', 'due'],
  ['入库', 'new'],
]
export function list(b, q, rows) {
  const headings = tableCols
    .map(([label, key]) => {
      if (!key) return `<div>${label}</div>`
      const selected = q.sort.replace(/^-/, '') === key
      const descending = (key === 'new') !== (selected && q.sort.startsWith('-'))
      const direction = descending ? '降序' : '升序'
      return `<div><button ${A('lib-sort', key)} class="${cx(selected)}" title="按${label}排序${selected ? '，当前' + direction + '，点击反转' : ''}" aria-pressed="${selected}">${label}${ico(descending ? 'down' : 'up', 13)}</button></div>`
    })
    .join('')
  return `<div class="card library-table">
  <div class="l-head l-row"><span></span>
   <div class="l-cells">${headings}</div>
   <span></span>
  </div>
  ${rows
    .slice(0, q.limit)
    .map(
      (j) => `<div class="l-row ${cx(j.id === q.active)}" data-lib-id="${j.id}">
   ${star(j)}
   ${rowBtn(
     j,
     'l-cells',
     `<div><b class="ellipsis">${j.priority ? '<i class="priority-dot" aria-label="优先岗位" title="优先岗位"></i>' : ''}${h(j.role)}</b>
     <small class="ellipsis">${j.arrival&&(j.arrival.kind!=='unknown'||state.data.arrival?.active)?'<span class="term-note '+j.arrival.status+'">'+h(j.arrival.confirmed?'已核时':j.arrival.label)+'</span> · ':''}${h(j.track)}  ·  ${h(j.channelName)}${j.corrected ? ' · 已校正' : ''}</small></div>
   <div class="ellipsis">${h(j.org)}</div><div><b>${h(j.side)}</b><small>${h(j.market)}</small></div>
   <div class="ellipsis" title="${h(j.city.join(' / '))}">${h(j.city.join(' / '))}</div>
   <div>${statTag(j)}</div>
   <div class="${cx(soon(j), 'clay')}" title="${h(j.due || '未注明')}">${h(j.due === state.data.day ? '今天' : j.due === '?' ? '待核实' : day(j.due) || '—')}</div>
   <div class="dim">${day(j.arrived)}</div>`,
   )}
   <div class="row">${j.url ? iconbtn('lib-source', '打开招聘原文', 'ext', '', j.id) : ''}${iconbtn('lib-review', '进入核对', 'right', '', j.id)}</div>
  </div>`,
    )
    .join('')}
 </div>${q.limit < rows.length ? `<div class="more-opps">${btn('lib-load', '继续显示 · 还有 ' + num(rows.length - q.limit) + ' 个', 'down')}</div>` : ''}`
}
export const roleOnly = (j) => {
  const fields = j.role.split(' · ')
  return fields.length >= 3 &&
    ['实习留用', '实习生', '实习', '暑期实习', '校招', '日常实习'].includes(fields.at(-1))
    ? fields.at(-2)
    : fields.at(-1)
}
function smallItem(j, active) {
  const follow = j.stage === '有进展' || j.stage === '已申请'
  const soonest = j.tasks.filter((x) => x.due).sort((a, b) => a.due.localeCompare(b.due))[0]
  const d = follow
    ? soonest
      ? day(soonest.due.slice(0, 10)) + ' 跟进'
      : j.replied
        ? j.replied + ' 封来信'
        : day(j.applied) + ' 已投'
    : day(j.due) || j.due === '?'
      ? deadline(j)
      : ''
  const title =
    j.company === '机构待确认' ? j.channelName : j.company.replace('有限责任公司', '').replace('有限公司', '')
  const descriptor = j.deferred
    ? '明天看'
    : j.stage === '待发' && j.queue
      ? '顺序 ' + j.queue
      : j.stage === '需网申'
        ? j.teaser
          ? '公开线索'
          : '去网申'
        : j.status || j.stage
  return `<article class="kan-item ${cx(j.id === active)}" data-lib-id="${j.id}">
  <div class="split"><small title="${h(title)}" class="ellipsis">${j.priority ? '<i class="k-priority" title="优先岗位"></i>' : ''}${h(title)}</small>${star(j)}</div>
  ${rowBtn(
    j,
    'kan-body',
    `<strong>${h(roleOnly(j))}</strong><p class="ellipsis">${h([j.city.join(' / '), j.track].filter((x) => x !== '未注明').join(' · '))}</p>
    <div class="split">${badge(descriptor, follow ? themeFor(j) : j.stage === '待核对' ? 'amber' : '')}<span class="ellipsis ${cx(soon(j) || (soonest && soonest.due.slice(0, 10) <= state.data.day), 'clay')}">${h(d)}</span></div>`,
  )}
  </article>`
}
const primary = [
  ['待核对', 'edit', 'amber', '核对中的申请出现在这里'],
  ['需网申', 'web', 'violet', '指定网申渠道的岗位会归入此列'],
  ['待发', 'clock', 'violet', '确认邮件后会进入待发队列'],
  ['跟进', 'mail', 'green', '申请送出后在这里查收进展'],
]
const secondary = ['需核实', '备选', '已结束']
export const stageFilters = (k) => (k === '跟进' ? ['已申请', '有进展'] : [k])
function columns(rows) {
  const grouped = new Map()
  for (const j of rows) {
    const k = ['已申请', '有进展'].includes(j.stage) ? '跟进' : j.stage
    if (!grouped.has(k)) grouped.set(k, [])
    grouped.get(k).push(j)
  }
  const follow = grouped.get('跟进')
  const nextTask = (j) =>
    j.tasks
      .map((task) => task.due)
      .filter(Boolean)
      .sort()[0] || '9999'
  if (follow)
    follow.sort(
      (a, b) =>
        nextTask(a).localeCompare(nextTask(b)) || Number(b.stage === '有进展') - Number(a.stage === '有进展'),
    )
  grouped.get('待发')?.sort((a, b) => a.queue - b.queue)
  return grouped
}
export function laneJobs(rows, id) {
  const list = Array.from(columns(rows).values()).find((group) => group.some((j) => j.id === id))
  return list || rows
}
export function board(b, q, rows) {
  const grouped = columns(rows)
  const main = primary.filter(([k]) => grouped.has(k))
  const other = secondary.filter((k) => grouped.has(k))
  const ribbon =
    main.length && other.length
      ? `<div class="kan-aside row">${other.map((k) => `<button ${A('lib-status', k)} class="${k === '需核实' ? 'alert' : ''}">${ico(stages[k][0], 15)}<span>${k === '需核实' ? '先核实发送结果' : k}</span><b class="num">${num(grouped.get(k).length)}</b>${ico('right', 13)}</button>`).join('')}</div>`
      : ''
  const open = main.length
    ? (q.filters.stage || []).length || q.scope === 'pending' || main.length <= 1
      ? main
      : primary
    : other.map((k) => [k, ...stages[k]])
  return `${ribbon}<div class="kanban ${ribbon ? 'with-aside' : ''}" id="l-kanban" tabindex="0" aria-label="按投递进度分列">
  ${open
    .map(([k, icon, theme, hint]) => {
      const items = grouped.get(k) || []
      const title = `<span class="row"><span class="dotbox ${theme}">${ico(icon, 17)}</span><strong>${k === '待核对' ? '资料核对' : k}</strong><b class="num">${num(items.length)}</b></span>`
      return `<section class="kan-col">
    <div class="kan-heading">${items.length ? `<button class="split" ${A('lib-status', k)} title="用列表查看${k}的岗位">${title}${ico('arrow', 16)}</button>` : title}</div>
    <div class="kan-lane" data-key="${k}">
    ${
      items.length
        ? items
            .slice(0, q.limit)
            .map((j) => smallItem(j, q.active))
            .join('')
        : `<div class="kan-blank">${ico(icon, 24)}<p>${h(hint)}</p></div>`
    }
    ${items.length > q.limit ? btn('lib-load', '还有 ' + num(items.length - q.limit) + ' 个', 'down', 'sm') : ''}
    </div></section>`
    })
    .join('')}</div>`
}
export function visibleItems(rows, query) {
  return sorted(filtered(rows, query), query)
}

const iso = (year, month, index) => new Date(Date.UTC(year, month, index)).toISOString().slice(0, 10)
export function nextMonth(month, n) {
  const [y, m] = month.split('-').map(Number)
  return iso(y, m - 1 + n, 1).slice(0, 7)
}
function events(rows) {
  const result = new Map()
  const add = (date, value) => {
    if (!result.has(date)) result.set(date, [])
    result.get(date).push(value)
  }
  for (const j of rows) {
    if (['待核对', '需网申', '待发', '备选', '需核实'].includes(j.stage))
      add(day(j.due) ? j.due : 'open', { j, type: 'due', name: day(j.due) ? '截止' : '待查日期' })
    if (j.applied) add(j.applied, { j, type: 'sent', name: '已申请' })
    for (const job of j.tasks)
      if (job.due)
        add(job.due.slice(0, 10), {
          j,
          type: 'task',
          name: job.step || job.label,
          task: job.id,
          time: job.due.slice(11, 16),
        })
  }
  const order = { task: 0, due: 1, sent: 2 }
  for (const day of result.values())
    day.sort((a, b) => order[a.type] - order[b.type] || (a.time || '').localeCompare(b.time || ''))
  return result
}
export function dayJobs(rows, date) {
  const items = events(rows).get(date) || []
  return Array.from(new Map(items.map(({ j }) => [j.id, j])).values())
}
const labels = [
  ['due', '截止', 'amber'],
  ['task', '跟进', 'violet'],
  ['sent', '申请', 'green'],
]
export function calendar(b, q, rows) {
  const items = events(rows),
    today = state.data.day
  if (!q.month) q.month = today.slice(0, 7)
  const [year, month] = q.month.split('-').map(Number)
  const offset = (new Date(q.month + '-01T00:00:00Z').getUTCDay() + 6) % 7
  const length = new Date(Date.UTC(year, month, 0)).getUTCDate()
  const cells = Array.from({ length: Math.ceil((length + offset) / 7) * 7 }, (_, i) =>
    iso(year, month - 1, i + 1 - offset),
  )
  const available = [...items.keys()].filter((x) => x.startsWith(q.month)).sort()
  if (!q.date)
    q.date =
      available.find((x) => x >= today) ||
      available.at(-1) ||
      (today.startsWith(q.month) ? (items.has('open') ? 'open' : today) : q.month + '-01')
  const highlight = q.date
  const dateItems = items.get(highlight) || []
  const target = highlight === 'open' ? (today.startsWith(q.month) ? today : q.month + '-01') : highlight
  const heading =
    highlight === 'open' ? '未标日期' : `${Number(highlight.slice(5, 7))} 月 ${Number(highlight.slice(8))} 日`
  const weekday =
    highlight === 'open'
      ? ''
      : today === highlight
        ? '今天'
        : '周' + '日一二三四五六'[new Date(highlight + 'T00:00:00Z').getUTCDay()]
  const unknown = items.get('open')?.length || 0
  const tab = `<button class="flat ${cx(highlight === 'open')}" ${A('lib-day', 'open')} aria-pressed="${highlight === 'open'}" ${unknown ? '' : 'disabled'}>未标日期 ${num(unknown)}${ico('right', 14)}</button>`
  return `<div class="cal-wrapper">
 <div class="card l-calendar"><div class="split cal-head"><div class="hgroup">
  <h2 class="num">${year} 年 ${month} 月</h2>
  <div class="row">${iconbtn('lib-month', '上个月', 'left', 'bordered', -1) + iconbtn('lib-month', '下个月', 'right', 'bordered', 1) + btn('lib-month', '今天', '', 'sm', 0)}</div></div>
  <div class="row cal-key">${labels.map(([k, l, c]) => badge(l, c, true)).join('')}</div></div>
  <div class="days-grid">${Array.from('一二三四五六日')
    .map((day) => `<small>周${day}</small>`)
    .join('')}
  ${cells
    .map((dt) => {
      const list = items.get(dt) || []
      return `<button ${A('lib-day', dt)} tabindex="${dt === target ? 0 : -1}" aria-label="${dt}，${list.length} 项" ${dt === today ? 'aria-current="date"' : ''} aria-pressed="${dt === highlight}" class="l-day ${cx(dt === today, 'today')} ${cx(dt === highlight)} ${cx(!dt.startsWith(q.month), 'outside')}">
   <span class="num">${+dt.slice(-2)}</span><span class="mini-events">
    ${labels
      .map(([k, l, c]) => {
        const n = list.filter((x) => x.type === k).length
        return n ? `<span title="${l} ${n}" class="${c}"><span>${l} </span>${n}</span>` : ''
      })
      .join('')}</span></button>`
    })
    .join('')}</div>
  <div class="split cal-notes"><p>截止日显示尚未完成的申请，时刻以原文为准。</p>${tab}</div>
 </div>
 <div class="card cal-detail"><div class="split"><h2>${heading}<small>${weekday}</small></h2>
  ${badge(num(dateItems.length) + ' 项')}</div>
 <div class="cal-body">
 ${
   dateItems
     .slice(0, q.limit)
     .map(
       ({
         j,
         type,
         name,
         task,
         time,
       }) => `<button ${task ? A('lib-task', task) : A('lib-peek', j.id)} data-lib-id="${j.id}">
 <span class="split">${badge(name, labels.find((x) => x[0] === type)[2], true)}<small class="dim">${h(time || j.stage)}</small></span>
 <b>${h(j.role)}</b><span class="split"><small class="ellipsis">${h(j.track)} · ${h(j.city.join(' / '))}</small>${ico('right', 15)}</span></button>`,
     )
     .join('') || empty('calendar', '这天还没有安排', '点击带标记的日期查看对应岗位。')
 }
 ${dateItems.length > q.limit ? btn('lib-load', '继续显示', 'down', 'sm') : ''}</div></div>
 </div>`
}
