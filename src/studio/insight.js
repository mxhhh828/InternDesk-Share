import {
  state,
  byId,
  source,
  h,
  $,
  $$,
  ico,
  A,
  cx,
  btn,
  badge,
  tabs,
  select,
  arrow,
  iconbtn,
  empty,
  region,
  actions,
  rpc,
  jump,
  toast,
  onInput,
  onChange,
  onKey,
  num,
  labelDate,
  refresh,
  fail,
} from './ui.js'
import { close, sheet, check, top, copy } from './layers.js'
import { taskDialog } from './reply.js'

let data,
  days = 30,
  mode = 'leads',
  channel = '',
  only = false,
  metric = '',
  sortBy = 'volume',
  ascending = false
let cursor = 0,
  seq = 0,
  items = 10,
  query = '',
  cases,
  chartKey = 'auto',
  showFull = false
let rings = []
let detail = null
const channelName = (id) => source(id)?.name || '其他渠道'
const periods = [
  ['7', '7 天'],
  ['30', '30 天'],
  ['90', '90 天'],
  ['0', '全部'],
]
const leadKeys = ['新增 JD', '优先岗位', '待核对', '待发']
const leadTitles = ['新增岗位', '优先岗位', '待核对', '已入队']
const leadNotes = [
  '含公开列表线索。按首次入库日统计，重复内容和旧消息不计。',
  '同时匹配申请人的方向和机构偏好。',
  '当前仍需处理的岗位，已过期项除外。',
  '当前已在待发队列的申请。',
]
const tones = ['', 'violet', 'amber', 'green', 'red']
const styles = ['stack', 'mail', 'calendar', 'star', 'clock']
const formOf = (m) => (m === 'leads' ? '收集岗位' : '申请结果')
function rate(n, d) {
  return d ? ((100 * n) / d).toFixed(1) + '%' : '—'
}
function leadMatch(r, m) {
  return m === leadKeys[0] || !!r[['all', 'priority', 'check', 'ready'][leadKeys.indexOf(m)]]
}
function label(k) {
  return mode === 'leads' ? leadTitles[leadKeys.indexOf(k)] || k : k
}
function statsOf(rows, kind = mode) {
  const names = kind === 'leads' ? leadKeys : [...data.headings, ...data.more]
  const result = Object.fromEntries(names.map((k) => [k, 0]))
  for (const row of rows) {
    if (kind === 'leads') {
      for (const k of leadKeys) if (leadMatch(row, k)) result[k]++
    } else {
      for (const key of row.metrics) result[key]++
    }
  }
  return result
}
function filterBase(kind = mode) {
  return data[kind].filter((e) => (!only || e.priority) && (!channel || e.channel === channel))
}
function matched() {
  const needle = query.trim().toLowerCase()
  return filterBase().filter(
    (e) =>
      (mode === 'leads' ? leadMatch(e, metric) : e.metrics.includes(metric)) &&
      (!needle ||
        [byId(e.id)?.role, channelName(e.channel), '#' + e.id, e.stage, e.state, e.label]
          .join(' ')
          .toLowerCase()
          .includes(needle)),
  )
}
import { heading,turnPanel,chartMotion } from './movement.js'
function bar() {
  const all = new Set([...data.leads, ...data.cases].map((x) => x.channel))
  if (channel) all.add(channel)
  return `<div class="split summary-tools">
 <div class="row">${tabs(
   [
     ['leads', '岗位来源'],
     ['cases', '投递结果'],
   ],
   'insight-mode',
   mode,
 )}
 <span class="dim">${mode === 'leads' ? '按首次入库日期' : '按投递日期'}${data.first ? ' · ' + data.first.slice(5).replace('-', '/') + ' – ' + data.day.slice(5).replace('-', '/') : ''}</span></div>
 <div class="row">${btn('insight-priority', '只看优先岗', only ? 'check' : 'star', only ? 'sm accent' : 'sm')}
 ${select('insight-channel', [['', '全部渠道'], ...[...all].map((id) => [id, channelName(id)]).sort((a, b) => a[1].localeCompare(b[1], 'zh-CN'))], channel, '选择来源')}
 ${tabs(periods, 'insight-period', days)}</div></div>`
}
function statCards() {
  const leads = mode === 'leads',
    totals = statsOf(filterBase()),
    keys = leads ? leadKeys : data.headings
  return `<div class="card analysis-caps">${keys
    .map((k, i) => {
      const denom = totals[keys[0]],
        count = totals[k]
      const snippets = i === 0 && leads ? filterBase().filter((r) => byId(r.id)?.teaser).length : 0
      const text =
        i === 0
          ? leads
            ? snippets
              ? '含 ' + snippets + ' 条线索'
              : '去重后'
            : '含手投'
          : denom
            ? '占比 ' + rate(count, denom)
            : '暂无样本'
      const icon = leads ? ['stack', 'star', 'edit', 'send'][i] : styles[i]
      return `<button ${A('insight-index', k)} class="${cx(metric === k)}" aria-pressed="${metric === k}" title="${h(leads ? leadNotes[i] : data.notes[k])}">
    <div class="row"><span class="dotbox ${tones[i]}">${ico(icon, 15)}</span>${h(label(k))}</div><div class="row"><strong class="num">${num(count)}</strong><small>${text}</small></div>
   </button>`
    })
    .join('')}</div>`
}
function buckets(rows) {
  const lead = mode === 'leads',
    map = new Map()
  const dates = rows.map((e) => e.day || e.date).filter(Boolean)
  const start = data.first || (dates.length ? dates.sort()[0] : data.day),
    end = data.day
  const ms = 86400000,
    limit = Math.min(36525, 1 + Math.round((Date.parse(end) - Date.parse(start)) / ms))
  const split = limit <= 31 ? 1 : limit <= 98 ? 7 : Math.ceil(limit / 26)
  const dateAt = (i) => new Date(Date.parse(start) + i * ms).toISOString().slice(0, 10)
  const groups = []
  for (let i = 0; i < limit; i += split) {
    const g = { from: dateAt(i), to: dateAt(Math.min(limit - 1, i + split - 1)), ids: [], sub: [] }
    groups.push(g)
    for (let j = 0; j < split && i + j < limit; j++) map.set(dateAt(i + j), g)
  }
  for (const r of rows) {
    const dataGroup = map.get(r.day || r.date)
    if (!dataGroup) continue
    dataGroup.ids.push(r.id)
    if (lead ? r.priority : r.metrics.includes('招聘回信')) dataGroup.sub.push(r.id)
  }
  return groups
}
function dateLabel(v) {
  return v.slice(5).replace('-', '/')
}
function chartCaption(k) {
  const g = cases?.[+k]
  if (!g) return ''
  return `<span><b>${dateLabel(g.from)}${g.from !== g.to ? ' – ' + dateLabel(g.to) : ''}</b>　${mode === 'leads' ? '新增' : '申请'} ${g.ids.length} · ${mode === 'leads' ? '优先' : '有回信'} ${g.sub.length}</span>`
}
function chart() {
  const lead = mode === 'leads',
    rows = filterBase(),
    groups = buckets(rows)
  cases = groups
  const maximum = Math.max(1, ...groups.map((r) => r.ids.length))
  const stride = maximum <= 10 ? 2 : 10
  const top = maximum === 1 ? 1 : Math.ceil(maximum / stride) * stride
  const at = groups.findLastIndex((g) => g.ids.length > 0)
  const populated = groups.filter((g) => g.ids.length).length
  const distribution = chartKey === 'mix' || (chartKey === 'auto' && populated < 3)
  if (distribution && rows.length) return share(rows)
  const interval = Math.ceil(groups.length / 6)
  return `<section class="card pad analysis-chart"><div class="split section-title"><h2>${lead ? '新岗位趋势' : '申请批次与回信'}</h2>
 <div class="row legend">${rows.length ? btn('insight-chart', '分布', 'chart', 'sm', 'mix') : ''}<span><i></i>${lead ? '全部' : '已申请'}</span><span><i></i>${lead ? '优先' : '有招聘回信'}</span></div></div>
 ${
   rows.length && at >= 0
     ? `<div id="chart-caption">${chartCaption(at)}</div>
 <div class="plot-area" id="interest-plot"><div class="plot-lines">${[top, Math.ceil(top / 2), 0].map((v, i) => `<span>${i === 1 && top < 2 ? '' : v}</span>`).join('')}</div>
 <div class="vertical-bars">${groups
   .map(
     (
       g,
       i,
     ) => `<button ${A('chart-date', i)} class="${cx(!g.ids.length, 'zero')}" title="${g.from}${g.from !== g.to ? ' 至 ' + g.to : ''}　${g.ids.length} / ${g.sub.length}" data-point="${i}" aria-label="从 ${g.from} 起的 ${g.ids.length} 项">
 <i style="height:${(100 * g.ids.length) / top}%">${g.sub.length ? `<b style="height:${(100 * g.sub.length) / g.ids.length}%"></b>` : ''}</i>
 ${(i % interval === 0 && groups.length - i > Math.floor(interval / 2)) || i === groups.length - 1 ? `<small>${dateLabel(g.from)}</small>` : ''}</button>`,
   )
   .join('')}</div>
 </div>`
     : empty(
         'chart',
         lead ? '这段时间还没收集到新岗位' : '这段时间还没有投递记录',
         lead ? '可放宽时间段或清空渠道筛选。' : '手投也可以计入。请在岗位页如实标记已手投。',
         btn('insight-reset', '查看全部时间', 'refresh', 'sm'),
       )
 }</section>`
}
function opportunities() {
  const totals = statsOf(filterBase())
  const count = filterBase('cases').length
  if (mode === 'leads') {
    const options = [
      ['优先待核对', '优先岗位中还需要确认的申请', 'edit', filterBase().filter((x) => x.check && x.priority)],
      [
        '需看原站',
        '查看网申入口和仅有摘要的岗位',
        'web',
        filterBase().filter((x) => x.check && byId(x.id)?.lane === '需要网申'),
      ],
      ['已入队', '查看这批岗位的收件人和附件', 'send', filterBase().filter((x) => x.ready)],
    ]
    return `<section class="card pad insight-actions"><div class="section-title split"><h2>从这批岗位开始</h2>${arrow('page', '投递队列', 'plan')}</div>
   ${options
     .map(
       (
         [title, hint, symbol, items],
         i,
       ) => `<button ${A('insight-quick', i)} ${items.length ? '' : 'disabled'}>
     <div class="dotbox ${['violet', 'amber', 'green'][i]}">${ico(symbol)}</div><span class="fill"><b>${title}</b><small>${hint}</small></span><strong class="num">${items.length}</strong>${ico('right', 15)}</button>`,
     )
     .join('')}</section>`
  }
  return `<section class="card pad insight-actions">
 <div class="section-title split"><h2>跟进线索</h2>${arrow('page', '查看回信', 'reply')}</div>
 ${[
   ['有进度提示', '核实面试、笔试或补材料', 'calendar'],
   ['疑似退信', '检查原邮箱，避免重复投递', 'warn'],
   ['七天未回', '仅列出，无自动催信', 'clock'],
 ]
   .map(
     ([title, hint, symbol], i) =>
       `<button ${A('insight-index', title)}><div class="dotbox ${['violet', 'red', 'amber'][i]}">${ico(symbol)}</div><span class="fill"><b>${title}</b><small>${hint}</small></span><strong class="num">${totals[title]}</strong>${ico('right', 15)}</button>`,
   )
   .join('')}</section>`
}
function channels() {
  const src = new Map()
  for (const [k, kind] of [
    ['leads', 'leads'],
    ['cases', 'cases'],
  ]) {
    for (const row of filterBase(kind)) {
      if (!src.has(row.channel)) src.set(row.channel, { id: row.channel, leads: [], cases: [] })
      src.get(row.channel)[k].push(row)
    }
  }
  const lines = []
  for (const item of src.values()) {
    const l = statsOf(item.leads, 'leads'),
      c = statsOf(item.cases, 'cases')
    const base = l['新增 JD'],
      all = c.已申请,
      part = c.招聘回信
    lines.push({
      name: channelName(item.id),
      id: item.id,
      volume: base,
      preferred: l.优先岗位,
      waiting: l.待核对,
      ready: l.待发,
      sent: all,
      replied: part,
      invited: c.面试,
      offer: c.录用,
      rate: all ? part / all : null,
    })
  }
  const order =
    mode === 'leads'
      ? [
          ['volume', '新增'],
          ['preferred', '优先'],
          ['waiting', '待核对'],
          ['ready', '待发'],
        ]
      : [
          ['sent', '申请'],
          ['replied', '招聘回信'],
          ['invited', '面试'],
          ['offer', '录用'],
          ['rate', '回信占比'],
        ]
  const metricMap = {
    volume: '新增 JD',
    preferred: '优先岗位',
    waiting: '待核对',
    ready: '待发',
    sent: '已申请',
    replied: '招聘回信',
    invited: '面试',
    offer: '录用',
    rate: '招聘回信',
  }
  const sorted = lines
    .filter((r) => (mode === 'leads' ? r.volume : r.sent))
    .sort((a, b) => {
      if (a[sortBy] === null || b[sortBy] === null) return (a[sortBy] === null) - (b[sortBy] === null)
      return (
        (a[sortBy] - b[sortBy]) * (ascending ? 1 : -1) ||
        b[order[0][0]] - a[order[0][0]] ||
        a.name.localeCompare(b.name, 'zh-CN')
      )
    })
  const largest = Math.max(1, ...sorted.map((x) => x[order[0][0]]))
  return `<section id="insight-sources" class="card pad">
 <div class="split section-title"><h2>渠道表现 <small class="dim">· ${sorted.length}</small></h2>${arrow('page', '管理渠道', 'source', 'ext')}</div>
 ${
   sorted.length
     ? `<table class="analysis-table"><thead><tr><th>来源</th>${order.map(([k, n]) => `<th><button ${A('rank-sort', k)}>${n}${sortBy === k ? (ascending ? ' ↑' : ' ↓') : ''}</button></th>`).join('')}</tr></thead>
 <tbody>${sorted
   .slice(0, showFull ? sorted.length : 5)
   .map(
     (
       row,
     ) => `<tr><td><div class="row"><button class="ellipsis" ${A('inspect-source', row.id)} title="只看这个渠道">${h(row.name)}</button>
 ${source(row.id)?.openable ? iconbtn('source-open', '打开来源网站', 'ext', '', row.id) : ''}</div></td>
 ${order
   .map(
     (
       [k, n],
       i,
     ) => `<td><button class="rank-num" data-channel="${h(row.id)}" ${A('rank-cases', metricMap[k])} ${!row[k] ? 'disabled' : ''}>
 ${i === 0 ? `<i style="width:${(100 * row[k]) / largest}%"></i>` : ''}<span class="num">${k === 'rate' ? rate(row.replied, row.sent) : row[k]}</span></button></td>`,
   )
   .join('')}</tr>`,
   )
   .join('')}</tbody></table>
 ${sorted.length > 5 ? `<div class="center rank-more">${arrow('toggle-rank', showFull ? '收起渠道' : '查看全部 ' + sorted.length + ' 个渠道', null, 'down')}</div>` : ''}
 ${mode === 'cases' ? '<p class="chart-note">回信占比按已回复岗位数除以申请数计算。样本少或刚投递时，请先看具体记录。</p>' : ''}`
     : empty('web', '还没有可比较的渠道', '收集并投递后，可以看到每一个来源的表现。')
 }</section>`
}

function rowsPanel() {
  const rows = matched(),
    leads = mode === 'leads'
  const tag = leads ? leadKeys : [...data.headings, ...data.more]
  const header = `<div class="split section-title"><h2>${h(label(metric))} <small class="dim">· ${rows.length} 份</small></h2>
 ${leads && rows.length ? btn('all-in-scope', '连续核对', 'arrow', 'sm main') : ''}</div>
 <div class="row case-tools">${select(
   'insight-metric',
   tag.map((k) => [k, label(k)]),
   metric,
   '查看同组申请',
 )}
 <input type="search" autocomplete="off" id="insight-q" placeholder="岗位、渠道、#编号" value="${h(query)}"></div>
 <p class="chart-note">${h(leads ? leadNotes[leadKeys.indexOf(metric)] : data.notes[metric])}</p>`
  return (
    header +
    (rows.length
      ? `<div class="case-short">${rows
          .slice(0, items)
          .map((r) => {
            const j = byId(r.id)
            return `<button ${A(leads ? 'one' : 'result-detail', r.id)}><div class="fill"><b class="ellipsis">${h(j?.role || r.role)}</b>
    <small class="ellipsis">${h(r.day || r.date ? dateLabel(r.day || r.date) : '待补日期')} · ${h(channelName(r.channel))} · #${r.id}</small></div>
   ${badge(leads ? j?.lane || '待确认' : r.stage || r.label, leads ? (j?.priority ? 'violet' : '') : r.metrics.includes('录用') ? 'green' : r.metrics.includes('面试') ? 'violet' : r.metrics.includes('疑似退信') ? 'red' : '')}
   ${ico('right', 14)}</button>`
          })
          .join('')}</div>
 ${rows.length > items ? `<div class="center rank-more">${btn('show-more-cases', '再看 ' + Math.min(rows.length - items, 20) + ' 份', 'down', 'sm')}</div>` : ''}`
      : empty(
          'list',
          '暂无对应记录',
          leads ? '试试更换时间范围或清空筛选。' : '确认进展后会归到对应申请。',
          leads ? btn('insight-reset', '清空筛选', '', 'sm') : btn('page', '查看投递', 'send', 'sm', 'plan'),
        ))
  )
}
function draw(changed=false) {
  const engaged = $('#insight-q') === document.activeElement,
    z = $('#insight-q')?.selectionStart || 0
  region().innerHTML = `<section class="page frame insight">
 <div class="headbar">${heading('insight','投递复盘',iconbtn('metric-notes','统计说明','info'),mode==='leads'?'看哪些渠道带来了更多优先岗位。':'对照已投申请，了解哪些渠道收到回信和面试。')}
 <div class="row">${btn('native', '导出台账', 'download', 'fine', 'export') + btn('digest', '今日交接', 'copy', 'main')}</div></div>
 ${bar()}${statCards()}
 ${data.noDay && mode === 'cases' ? `<div class="notice insight-note"><span class="fill">${data.noDay} 份手投缺日期，仅在全部时间统计。</span>${arrow('missing-days', '去补日期')}</div>` : ''}
 ${data.noWatch && mode === 'cases' && data.total ? `<div class="notice insight-note"><span class="fill">当前还没有查信记录，招聘回信统计可能不完整。</span>${arrow('settings-tab', '邮箱设置', 'account')}</div>` : ''}
 <div class="analysis-columns">${chart()}${opportunities()}${channels()}<section class="card pad" id="result-records">${rowsPanel()}</section></div>
 </section>`
  if (engaged) {
    const q = $('#insight-q')
    q.focus({ preventScroll: true })
    q.setSelectionRange(z, z)
  }
  if(changed)chartMotion()
  const chartEl = $('#interest-plot')
  if (chartEl) {
    for (const event of ['pointerover', 'focusin'])
      chartEl.addEventListener(event, (e) => {
        const point = e.target.closest('[data-point]')
        if (point) $('#chart-caption').innerHTML = chartCaption(point.dataset.point)
      })
  }
}
function showRows() {
  $('#result-records').innerHTML = rowsPanel()
}
function first() {
  metric = mode === 'leads' ? '新增 JD' : '已申请'
  items = 10
  query = ''
  sortBy = mode === 'leads' ? 'volume' : 'sent'
  ascending = false
}
function chooseMetric(k, move = false) {
  metric = k
  items = 10
  query = ''
  draw()
  if (move) $('#result-records').scrollIntoView({ block: 'nearest' })
  turnPanel($('#result-records'))
}
function groupOpen(title, ids) {
  if (!ids.length) return toast('这组暂时没有岗位')
  return jump('review', { scope: 'group', caption: title, ids })
}
function quick(v) {
  const entries = filterBase('leads')
  const rows = entries.filter((x) =>
    v === '0' ? x.check && x.priority : v === '1' ? x.check && byId(x.id)?.lane === '需要网申' : x.ready,
  )
  return groupOpen(
    ['优先待核对', '需看原站', '已入队'][+v],
    rows.map((r) => r.id),
  )
}
function dateGroup(key) {
  const g = cases[+key]
  if (!g.ids.length) return toast('这段时间暂无记录')
  const when = dateLabel(g.from) + (g.from === g.to ? '' : ' – ' + dateLabel(g.to)),
    leads = mode === 'leads'
  sheet({
    object:'insight',
    title: when + ' · ' + (leads ? '首次收集' : '已申请') + ' ' + g.ids.length + ' 份',
    hint: leads ? '按入库日查看岗位，含后来已申请的记录。' : '从这批申请查看目前已确认的回信、面试和结果。',
    content: `<div class="pick-list">${g.ids
      .map((id) => {
        const j = byId(id),
          r = !leads && data.cases.find((v) => v.id === id)
        return `<button ${A('from-graph', id)}><div class="fill"><b>${h(j?.role)}</b><p>#${id} · ${h(channelName(j?.channel))}</p></div>${badge(leads ? j?.state : r?.stage || r?.label, j?.priority ? 'violet' : '')}${ico('right')}</button>`
      })
      .join('')}</div>`,
    footer: btn('sheet-close', '关闭') + (leads ? btn('batch-graph', '连续核对', 'arrow', 'main', key) : ''),
  })
}
function notes() {
  const titles = mode === 'leads' ? Object.fromEntries(leadKeys.map((k, i) => [k, leadNotes[i]])) : data.notes
  sheet({
    object:'insight',
    title: '统计口径',
    hint:
      mode === 'leads'
        ? '新增按首次入库日归组。待核对、待发表示这些岗位的现状。'
        : '结果跟随实际投递日，按岗位去重，各项可能重叠。不会自动给招聘人发催办邮件。',
    content: `<dl class="help-notes">${Object.entries(titles)
      .map(([k, v]) => `<dt>${h(k)}</dt><dd>${h(v)}</dd>`)
      .join('')}</dl>`,
    footer: btn('sheet-close', '知道了', '', 'main'),
  })
}
function historyRows(r) {
  const lines = [
    {
      at: r.day || '',
      key: '投递',
      title: r.state === '已手投' ? '手动提交' : '服务器已接收',
      body: r.state === '已手投' ? '可补录或修正实际申请日期' : r.subject,
      kind: 'send',
      cmd: r.state === '已手投' ? 'manual-day' : 'case-job',
      value: r.id,
      action: r.state === '已手投' ? '修改日期' : '查看申请',
    },
    ...r.records.map((m) => ({
      at: m.day,
      key: '进展',
      title: m.kind,
      body: '登记于 ' + m.recorded,
      kind: 'star',
      cmd: 'undo-progress',
      value: m.id,
      action: '撤销',
    })),
    ...r.replies.map((m) => ({
      at: (m.mail_date || m.created).replace('T', ' ').slice(0, 16),
      key: '回信',
      title: m.kind,
      body: m.state,
      kind: 'mail',
      cmd: 'case-letter',
      value: m.uid,
      action: '打开回信',
    })),
    ...r.agenda.map((a) => ({
      at: a.due,
      key: '跟进',
      title: a.step,
      body: a.bucket,
      kind: 'calendar',
      cmd: 'case-follow',
      value: a.id,
      action: '查看日程',
    })),
  ].sort((a, b) => b.at.localeCompare(a.at))
  return `<div class="case-story">${lines.map((r) => `<div class="event-point"><span class="dotbox ${r.key === '进展' ? 'violet' : r.key === '回信' ? 'green' : ''}">${ico(r.kind, 16)}</span><div class="fill"><small>${r.key} · ${h(r.at || '时间待定')}</small><b>${h(r.title)}</b><p class="ellipsis">${h(r.body)}</p></div>${arrow(r.cmd, r.action, r.value, r.action === '撤销' ? 'undo' : 'right')}</div>`).join('')}</div>`
}
function detailBody(r) {
  return `<div class="case-stamp"><div class="bar">${badge(r.state, 'green') + badge(r.stage || r.label, 'violet')}<small class="dim">${h(channelName(r.channel))}</small></div>
 <h3>${h(r.role)}</h3>
 <div class="split"><span class="select dim ellipsis">${h(r.addr || '手投记录')}</span>${arrow('case-job', '查看原申请', r.id, 'ext')}</div></div>
 <div class="split section-title"><h3>进度记录</h3>${btn('case-task', '安排跟进', 'calendar', 'sm', r.id)}</div>
 ${historyRows(r)}`
}
async function caseSheet(id) {
  const value = await rpc('result', { id: +id })
  const box = sheet({
    object:'insight',
    title: '申请 #' + value.id,
    content: detailBody(value),
    stay: true,
    footer: btn('sheet-close', '关闭') + btn('add-progress', '登记已确认进展', 'plus', 'main'),
  })
  detail = { value, box }
}
async function refreshCase(r, view) {
  const context = detail
  await refresh(view)
  if (context.box.shade.isConnected && context === detail) {
    const value = await rpc('result', { id: r.id })
    context.value = value
    $('.sheetbody', context.box.shade).innerHTML = detailBody(value)
  }
}
function factSheet(manual = false) {
  const r = detail.value,
    today = state.data.day
  const body = `<div class="col" id="fact-sheet">
 ${manual ? '' : `<label class="form-field"><span>确认进展</span>${select('event-type', [['', '请选择实际发生的进展'], ...r.choices.map((k) => [k, k])], '', '确认进展')}</label>`}
 <label class="form-field"><span>${manual ? '实际手投日期' : '发生日期'} · 北京时间</span>
 <input type="date" id="fact-day" value="${manual ? r.day || today : today}" min="${manual ? '2000-01-01' : r.day || '2000-01-01'}" max="${today}" required></label>
 <p class="chart-note">只记录已经发生的事实。安排未来的面试或笔试请使用跟进日程。</p></div>`
  sheet({
    object:'plan',
    title: manual ? '更正手投日期' : '记录进展',
    size: 'narrow',
    stay: true,
    hint: '#' + r.id + ' · ' + r.role,
    content: body,
    footer:
      btn('sheet-close', '取消') + btn('save-fact', '保存记录', 'check', 'main', manual ? 'manual' : 'mark'),
  })
}
async function saveFact(type) {
  const r = detail.value,
    field = $('#fact-day')
  if (!field.reportValidity()) return
  const manual = type === 'manual',
    kind = $('#event-type')?.value || ''
  if (!manual && !kind) return toast('请选择已经确认的进展', true)
  const snap = await rpc(manual ? 'result-date' : 'result-log', {
    id: r.id,
    before: r.day,
    kind,
    day: field.value,
  })
  close()
  await refreshCase(r, snap)
  toast('已更新申请进度')
}
async function undoFact(id) {
  const r = detail.value,
    item = r.records.find((v) => v.id === Number(id))
  if (
    !item ||
    !(await check(
      '撤销登记',
      item.day + ' · ' + item.kind + '\n只撤销这条人工记录，原信和相关日程将保留。',
      '撤销登记',
      { danger: true },
    ))
  )
    return
  const snap = await rpc('result-undo', { id: r.id, item })
  await refreshCase(r, snap)
  toast('已撤销此条登记')
}
async function paint(changed=false) {
  const token = ++seq
  const value = await rpc('analysis', { days })
  if (state.page !== 'insight' || seq !== token) return
  data = value
  draw(changed)
}
onInput['insight-q'] = (el) => {
  const pos = el.selectionStart || 0
  query = el.value
  items = 10

  const wrap = document.createElement('div')
  wrap.innerHTML = rowsPanel()
  const parent = $('#result-records')
  const marker = parent.querySelector('.chart-note')
  while (marker.nextElementSibling) marker.nextElementSibling.remove()
  const anchor = wrap.querySelector('.chart-note')
  while (anchor.nextElementSibling) parent.append(anchor.nextElementSibling)
  $('h2 small', parent).textContent = $('h2 small', wrap).textContent
}
onChange['insight-metric'] = (el) => chooseMetric(el.value)
onChange['insight-channel'] = (el) => {
  channel = el.value
  query = ''
  draw(true)
}
actions({
  'insight-period': (v) => {
    days = +v
    query = ''
    return paint(true)
  },
  'insight-mode': (v) => {
    mode = v
    chartKey = 'auto'
    first()
    draw(true)
  },
  'insight-chart': (v) => {
    chartKey = v
    draw(true)
  },
  'open-share': (id) => openShare(Number(id)),
  'insight-priority': () => {
    only = !only
    draw(true)
  },
  'insight-index': (k) => chooseMetric(k, true),
  'insight-quick': quick,
  'insight-reset': () => {
    only = false
    channel = ''
    days = 0
    first()
    return paint(true)
  },
  'inspect-source': (id) => {
    channel = channel === id ? '' : id
    first()
    draw(true)
  },
  'rank-sort': (k) => {
    ascending = k === sortBy ? !ascending : false
    sortBy = k
    $('#insight-sources').outerHTML = channels()
  },
  'rank-cases': (k, button) => {
    channel = button.dataset.channel
    chooseMetric(k, true)
  },
  'toggle-rank': () => {
    showFull = !showFull
    $('#insight-sources').outerHTML = channels()
  },
  'show-more-cases': () => {
    items += 20
    showRows()
  },
  'all-in-scope': () =>
    groupOpen(
      label(metric),
      matched().map((e) => e.id),
    ),
  'missing-days': async () => {
    days = 0
    channel = ''
    only = false
    metric = '手投日期待补'
    query = ''
    await paint()
    $('#result-records')?.scrollIntoView({ block: 'start' })
  },
  'metric-notes': notes,
  'chart-date': dateGroup,
  'batch-graph': (v) => {
    const g = cases[+v]
    close()
    return groupOpen(dateLabel(g.from) + ' 入库', g.ids)
  },
  'from-graph': (id) => {
    close()
    return mode === 'leads' ? jump('review', { scope: '全部', id: +id }) : caseSheet(id)
  },
  'result-detail': caseSheet,
  'case-job': (id) => {
    close()
    return jump('review', { scope: '全部', id: +id })
  },
  'case-letter': (uid) => {
    close()
    return jump('reply', { mail: uid, filter: '全部' })
  },
  'case-follow': (id) => {
    close()
    return jump('reply', { task: +id, agenda: '全部' })
  },
  'case-task': (id) => {
    close()
    return taskDialog({ job: +id })
  },
  'manual-day': () => factSheet(true),
  'add-progress': () => factSheet(false),
  'save-fact': saveFact,
  'undo-progress': undoFact,
})
export const insight = {
  capture() {
    return { mode, days, channel, only, metric, sortBy, ascending, query, items, showFull, chartKey }
  },
  enter(p) {
    if (p.replay) {
      ;({ mode, days, channel, only, metric, sortBy, ascending, query, items, showFull, chartKey } = p)
      return
    }
    chartKey = 'auto'
    mode = p.mode || 'leads'
    channel = p.channel || ''
    only = false
    days = p.days ?? 30
    first()
    if (p.metric) metric = p.metric
  },
  paint,
}

function share(rows) {
  const lead = mode === 'leads'
  const groups = new Map(),
    palette =
      document.documentElement.dataset.theme === 'night'
        ? ['#e5edfa', '#8eafda', '#72bbaf', '#d2a984', '#afa0d3', '#96a5b7', '#d99199', '#818895']
        : ['#283443', '#6184ae', '#5c9d91', '#be9466', '#9b89b9', '#93aec0', '#bd7b83', '#abb0b9']
  for (const r of rows) {
    const j = byId(r.id)
    const name = lead
      ? j?.state === '待发'
        ? '已入队'
        : j?.teaser
          ? '公开线索'
          : j?.lane || '其他岗位'
      : r.stage || r.label || '暂无进展'
    if (!groups.has(name)) groups.set(name, [])
    groups.get(name).push(r.id)
  }
  rings = [...groups].sort((a, b) => b[1].length - a[1].length)
  if (rings.length > 8) rings = [...rings.slice(0, 7), ['其他', rings.slice(7).flatMap((x) => x[1])]]
  let total = 0
  // 阿拉伯数字与扇区角度共用分母。分界线覆盖在真实角度上，不扣除小组面积。
  const segments = rings
    .map(([label, list], i) => {
      const n = (100 * list.length) / rows.length,
        space = 0,
        start = total
      total += n
      return `<circle cx="94" cy="94" r="78" stroke="${palette[i]}" stroke-dasharray="${n - space} ${100 - (n - space)}" stroke-dashoffset="${-start}" pathLength="100" data-share="${i}" ${A('open-share', i)}><title>${h(label)} · ${list.length} 份</title></circle>`
    })
    .join('')
  return `<section class="card pad analysis-chart"><div class="split section-title"><h2>${lead ? '岗位处理分布' : '当前进展分布'}</h2>${btn('insight-chart', '查看趋势', 'chart', 'sm', 'time')}</div>
 <div class="mix-layout"><div class="mix-image">
 <svg viewBox="0 0 188 188" fill="none" stroke-width="19" class="ring-parts" role="img" aria-label="${lead ? '岗位处理' : '投递进度'}分布">${segments}${radialLines()}</svg>
 <div id="mix-total"><strong class="num">${num(rows.length)}</strong><span>${lead ? '份岗位' : '份申请'}</span></div></div>
 <div class="mix-legend">${rings
   .map(
     ([label, list], i) => `<button class="row" ${A('open-share', i)} data-share="${i}">
 <i style="background:${palette[i]}"></i><span class="ellipsis fill">${h(label)}</span><strong class="num">${list.length}</strong><small>${rate(list.length, rows.length)}</small></button>`,
   )
   .join('')}</div></div></section>`
}
let engraved = ''
function radialLines() {
  if (engraved) return engraved
  const lines = [[], [], []]
  const p = (v, a) => (94 + Math.cos(a) * v).toFixed(2) + ',' + (94 + Math.sin(a) * v).toFixed(2)
  for (let i = 0; i < 360; i++) {
    const a = (Math.PI * i) / 180
    lines[0].push('M' + p(69, a) + 'L' + p(87, a))
    lines[1].push('M' + p(86.3, a) + 'L' + p(87, a))
    if (i % 18 === 0) lines[2].push('M' + p(i % 90 === 0 ? 61 : 63, a) + 'L' + p(65, a))
  }
  engraved = `<g pointer-events="none"><path stroke="white" opacity=".21" stroke-width=".37" d="${lines[0].join('')}"/><path stroke="white" opacity=".7" stroke-width=".42" d="${lines[1].join('')}"/><path stroke="currentColor" opacity=".25" stroke-width=".66" d="${lines[2].join('')}"/></g>`
  return engraved
}
function openShare(i) {
  const [label, ids] = rings[i] || []
  if (!ids?.length) return
  if (mode === 'leads') return groupOpen(label, ids)
  sheet({
    object:'insight',
    title: label + ' · ' + ids.length + ' 份',
    content: `<div class="pick-list">${ids.map((id) => `<button ${A('from-graph', id)}><div class="fill"><b>${h(byId(id)?.role)}</b><p>#${id} · ${h(channelName(byId(id)?.channel))}</p></div>${ico('right')}</button>`).join('')}</div>`,
  })
}
function emphasis(el, index) {
  const box = $('#mix-total', el)
  if (!box) return
  const entry = rings[index]
  const number = entry ? entry[1].length : rings.reduce((sum, r) => sum + r[1].length, 0)
  $('strong', box).textContent = num(number)
  $('span', box).textContent = entry ? entry[0] : mode === 'leads' ? '份岗位' : '份申请'
  $$('[data-share]', el).forEach((x) => {
    x.classList.toggle('active', x.dataset.share === index)
    x.classList.toggle('faint', !!entry && x.dataset.share !== index)
  })
}
for (const name of ['pointerover', 'focusin', 'pointerout', 'focusout']) {
  document.addEventListener(name, (e) => {
    const part = e.target.closest?.('[data-share]')
    if (!part) return
    const next = e.relatedTarget?.closest?.('[data-share]')
    if (next === part) return
    const parent = part.closest('.mix-layout')
    if (parent) emphasis(parent, name.endsWith('out') ? next?.dataset.share : part.dataset.share)
  })
}
