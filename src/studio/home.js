import { pending, recommendation } from './round.js'
import {
  labelDate,
  h,
  $,
  ico,
  A,
  actions,
  cx,
  state,
  count,
  set,
  source,
  byId,
  arrow,
  iconbtn,
  btn,
  badge,
  num,
  tabs,
  region,
  jump,
  empty,
} from './ui.js'

import { changeNumbers, turnPanel } from './movement.js'
import { loadPinned } from './library.js'
const stages = [
  ['edit', '岗位核对'],
  ['send', '投递队列'],
  ['mail', '回信跟进'],
  ['list', '今日交接'],
]
function pressing(d) {
  return d.todo.findIndex((r) => r.level === '急' && /^(信|跟进)\//.test(r.target))
}
function heroContent(i, d) {
  const s = d.stats,
    w = d.work,
    r = d.counts
  const ongoing = d.focus?.id && w.tasks.includes(d.focus.id) && w.drafts.includes(d.focus.id)
  const n = w.focus.length,
    all = w.tasks.length
  if (i === 0) {
    if (count('待核实'))
      return [
        '先核实 ',
        count('待核实'),
        ' 封发送结果',
        '避免重复投递，先与 163 已发送记录核对。',
        '查看待核实',
        'jobs',
        '待核实',
        '所有岗位',
        'jobs',
        '全部',
      ]
    const ongoingRun = pending(d.round, w)
    const urgent = new Set(set('临期勘误'))
    if (ongoingRun.length && (!w.tasks.some((i) => urgent.has(i)) || ongoingRun.some((i) => urgent.has(i))))
      return [
        '这轮还剩 ',
        ongoingRun.length,
        ' 个岗位',
        d.round.name + '  ·  停在 #' + d.round.at + '  ·  ' + (byId(d.round.at)?.role || '继续上次核对'),
        '继续核对',
        'start-round',
        'resume',
        '选择分组',
        'choose-round',
        null,
      ]
    if (count('临期勘误') && w.tasks.some((id) => urgent.has(id)))
      return [
        '先看 ',
        w.tasks.filter((id) => set('临期勘误').includes(id)).length,
        ' 个临期岗位',
        '这几份申请将在三天内截止，按截止时间优先排列。',
        '优先核对',
        'start-round',
        'soon',
        ongoingRun.length ? '接着处理上轮' : '全部待核对',
        ongoingRun.length ? 'start-round' : 'jobs',
        ongoingRun.length ? 'resume' : 'tasks',
      ]
    if (all && !ongoing) {
      const r = recommendation(w)
      if (r) return r.headline
    }
    if (all)
      return [
        ongoing ? '继续核对 ' : n ? '优先核对 ' : '还有 ',
        ongoing ? all : n || all,
        n || ongoing ? ' 个岗位' : ' 个岗位待核对',
        ongoing
          ? '上次停在 #' + d.focus.id + '  ·  ' + byId(d.focus.id).role
          : '待核对 ' +
            all +
            ' 个，需看网申入口 ' +
            set('待勘误').filter((i) => byId(i)?.lane === '需要网申' || byId(i)?.teaser).length +
            ' 个。' +
            (d.groups.length ? d.groups.length + ' 组同邮箱岗位可一起对比。' : '按投研偏好和截止时间排列。'),
        ongoing ? '继续处理' : '开始核对',
        ongoing ? 'jobs' : 'start-round',
        ongoing ? 'resume' : n ? 'focus' : 'tasks',
        '选择分组',
        'choose-round',
        null,
      ]
    if (!d.jobs.length && !s.mail)
      return [
        '接手前，先核对 ', '资料', '',
        d.active.includes('网页')?'正在采集公开岗位。先核对简历，连接邮箱后再同步投递记录。':'已带入申请资料。核对简历后，连接 163 邮箱并同步历史记录。',
        '开始设置', 'settings-tab','health',
        d.active.includes('网页')?'查看采集进度':'查看渠道', 'page','source'
      ]
    if (!d.jobs.length && d.active.includes('网页'))
      return [
        '正在汇总',
        '岗位',
        '',
        '已收录的岗位会陆续显示。也可以直接粘贴群聊、文章链接或截图。',
        '查看进度',
        'page',
        'source',
        '补充 JD',
        'add',
        null,
      ]
    if (!d.jobs.length)
      return [
        '从第一份 ',
        'JD',
        ' 开始',
        d.active.length
          ? '正在收集招聘信息，也可以直接贴入一段群聊、链接或截图。'
          : '从公开渠道采集，或粘贴群聊、推文链接和截图。',
        '添加岗位',
        'add',
        null,
        '查看渠道',
        'page',
        'source',
      ]
    return [
      '已看完 ',
      '当前',
      ' 待办',
      w.later.length
        ? '另有 ' + w.later.length + ' 个岗位留到明天。'
        : '可以继续查看发送安排，或补充新岗位。',
      '查看投递',
      'page',
      'plan',
      '所有岗位',
      'jobs',
      '全部',
    ]
  }
  if (i === 1)
    return [
      '有 ',
      count('待发'),
      ' 份申请待发',
      s.ready + '  ·  下一窗口 ' + (s.next || '暂无可用窗口') + '  ·  今日余量 ' + s.left + ' 份',
      '查看队列',
      'page',
      'plan',
      s.verified ? '投递设置' : '连接邮箱',
      'settings-tab',
      s.verified ? 'plan':'account',
    ]
  if (i === 2 && pressing(d) !== -1) {
    const k = pressing(d),
      urgent = d.todo[k]
    const topic = {
      '信/面试': ['条面试或进度回信', '核对回信'],
      '信/退信': ['封疑似退信', '查看退信'],
      '信/通知待核实': ['条提醒要核实', '确认结果'],
      '信/对象已变更': ['条提醒已暂停', '核实收件人'],
      '跟进/需核实': ['项跟进要核实', '核对提醒'],
      '跟进/已逾期': ['项跟进已逾期', '处理逾期'],
      '跟进/今天': ['项今日安排', '查看今天'],
    }[urgent.target]
    if (topic)
      return [
        '先看 ',
        urgent.amount,
        ' ' + topic[0],
        urgent.detail + '。' + (s.notify ? '已设置助理提醒。' : '目前仅在本机提醒。'),
        topic[1],
        'route',
        k,
        '全部回信',
        'page',
        'reply',
      ]
  }
  if (i === 2)
    return r['待办']
      ? [
          '有 ',
          r['待办'],
          ' 条回信待办',
          '面试相关 ' +
            (r['面试'] || 0) +
            ' 条  ·  退信 ' +
            (r['退信'] || 0) +
            ' 条  ·  ' +
            (r['未关联'] || 0) +
            ' 条需要确认归属',
          '查看回信',
          'page',
          'reply',
          '跟进日程',
          'schedule',
        ]
      : s.last
        ? [
            '回信已',
            '处理',
            '完毕',
            '上次查信 ' + labelDate(s.last) + '，约每 ' + s.lookup + ' 分钟检查一次。',
            '查看收件箱',
            'page',
            'reply',
            '跟进日程',
            'schedule',
          ]
        : [
            '让回信',
            '及时',
            '到达',
            s.mail ? '查信后会在这里显示面试和笔试邀请。' : '连接 163 邮箱后，重要回信可以通过邮件提醒助理。',
            s.mail ? '检查回信' : '连接邮箱',
            s.mail ? 'mail' : 'settings-tab',
            s.mail ? null:'account',
            '查看跟进',
            'schedule',
          ]
  const today = d.trend[d.day]
  return [
    '今天已投 ',
    today.sent || 0,
    ' 份申请',
    '核对处理 ' +
      Object.keys(w.handled).length +
      ' 个岗位  ·  新收 ' +
      (today.reply || 0) +
      ' 条线索  ·  ' +
      (s.notify ? '助理提醒已配置' : '助理邮箱待设置'),
    '生成交接单',
    'digest',
    null,
    '查看复盘',
    'page',
    'insight',
  ]
}

import { mountFolio as draw } from './folio-art.js'

function stage(i) {
  const d = state.data
  const [pre, hilite, end, sub, action, op, value, alt, op2, value2] = heroContent(i, d)
  const mode = d.stats.paused ? 'stop' : d.stats.sending ? 'live' : 'dry'
  const month = Number(d.day.slice(5, 7))
  const day = Number(d.day.slice(8))
  return `<div class="hero-copy">
   <div class="dateline"><time datetime="${h(d.day)}">${month} 月 ${day} 日，星期${h(d.weekday)}</time>
    <span class="tiny-line"></span>
    <button class="mode ${mode}" ${A('settings-tab',!d.stats.mail?'account':'plan')} title="查看邮箱与定时设置"><i class="dot"></i>${h(d.stats.ready)}${!d.stats.mail?' · 连接邮箱':d.stats.paused?' · 查看设置':''}${ico('right', 13)}</button>
   </div>
   <h1>${h(pre)}<em>${h(hilite)}</em>${h(end)}</h1>
   <p title="${h(sub)}">${h(sub)}</p>
   <div class="hgroup"><button class="btn main lg" ${A(op, value)}>${h(action)}${ico('right', 16)}</button>
   <button class="plain-more" ${A(op2, value2)}>${h(alt)}${ico('right', 14)}</button></div>
 </div>`
}
export function scanLine(d, compact = false) {
  const step = d.scanStep
  if (!step || !d.active.includes('网页')) return ''
  const heading = step.single ? '单独检查' : '已检查 ' + step.checked + ' / ' + step.count + ' 个来源'
  const meter = step.single
    ? ''
    : `<i class="scan-rule" aria-hidden="true" style="--filled:${(100 * step.checked) / Math.max(step.count, 1)}%"></i>`
  const title = heading + ' · 正在读取 ' + step.current
  const line = `<desk-loading kind="collect" label="" class="scan-orbit"></desk-loading>${meter}<b>${h(heading)}</b><span class="ellipsis">${h(step.current)}</span>`
  return compact
    ? `<button class="scan-line" title="${h(title)} · 打开采集渠道" ${A('page', 'source')}>${line}</button>`
    : `<div class="scan-line" title="${h(title)}" role="status">${line}</div>`
}
function hero() {
  const d = state.data
  if (state.hero == null) state.hero = pressing(d) !== -1 ? 2 : 0
  const i = state.hero
  return `<section class="hero" data-scene="${i}" aria-label="今天的工作">
  <div class="stage">
    <div id="hero-copy" aria-live="polite">${stage(i)}</div>
    <div id="folio-art" aria-hidden="true"></div>
  </div>
  <div class="split stage-nav">
   <div class="steps" role="group" aria-label="切换工作重点">
     ${stages.map(([, label], t) => `<button ${A('stage', t)} aria-pressed="${i === t}" class="${cx(i === t)}">${label}${t === 2 && pressing(d) !== -1 ? '<i class="dot danger"></i>' : ''}</button>`).join('')}
   </div>
   <div class="row stage-meta">${scanLine(d, true) || `<span>北京时间 ${h(d.time)} 更新</span>`}${iconbtn('definitions', '查看统计口径与说明', 'info')}</div>
  </div>
 </section>`
}
function metrics(d) {
  const leads = set('新增').filter((i) => byId(i)?.teaser).length
  const web = set('待勘误').filter((i) => byId(i)?.lane === '需要网申' || byId(i)?.teaser).length
  const r = d.counts
  const data = [
    [
      '新增岗位',
      count('新增'),
      leads ? count('新增') - leads + ' 份 JD · ' + leads + ' 条线索' : '优先 ' + count('优先新增'),
      'jobs',
      '新增',
    ],
    ['待核对', count('待勘误'), web ? '需看原页 ' + web : '未核对的岗位', 'jobs', '待勘误'],
    ['待投递', count('待发'), '今日余量 ' + d.stats.left, 'page', 'plan'],
    [
      '已发出',
      count('已投'),
      count('待核实') ? '另有 ' + count('待核实') + ' 待确认' : d.period + '已投递',
      'jobs',
      '已投',
    ],
    [
      '回信待办',
      d.stats.last || r['待办'] ? r['待办'] || 0 : null,
      d.stats.last ? '面试相关 ' + (r['面试'] || 0) : '尚未查信',
      'page',
      'reply',
    ],
  ]
  return `<section class="stats" aria-label="投递概览，点击数字查看详情">
  ${data
    .map(
      ([label, n, detail, op, v]) => `<button ${A(op, v)} title="${h(label)} · ${h(detail)}">
   <div class="row"><span>${label}</span>${ico('ext', 14)}</div>
   <div class="val"><strong>${num(n)}</strong><small>${h(detail)}</small></div>
  </button>`,
    )
    .join('')}</section>`
}
export function sourceIcon(s) {
  const col = s.web ? (s.kind === '官网' ? 'violet' : s.kind === '列表' ? '' : 'amber') : 'green'
  const symbol = s.web
    ? s.kind === '官网'
      ? 'company'
      : s.kind === '列表'
        ? 'school'
        : 'web'
    : s.kind.includes('群') || s.kind.includes('微信')
      ? 'chat'
      : 'folder'
  return `<div class="dotbox ${col}" title="${h(s.kind)}">${ico(symbol, 17)}</div>`
}
export function statusClass(s) {
  return s.status === '正常' ? 'green' : s.attention ? 'red' : s.status.includes('中') ? 'amber' : ''
}
export function sources(d, full = false) {
  const busy = d.active.some((x) => ['网页', '文件', '微信'].includes(x))
  const key = state.sort
  const rows = d.channels.filter(
    (s) =>
      state.group === '全部' ||
      (state.group === '网站' ? s.web : state.group === '需留意' ? s.attention : !s.web),
  )
  rows.sort((a, b) =>
    a[key] == null && b[key] != null
      ? 1
      : b[key] == null && a[key] != null
        ? -1
        : (Number(a[key]) - Number(b[key])) * state.direction ||
          Number(b.added) - Number(a.added) ||
          Number(b.total) - Number(a.total),
  )
  const n = full ? rows.length : state.limit,
    max = Math.max(...rows.map((s) => s.added || 0), 1)
  state.screen = Math.min(state.screen, Math.max(0, Math.ceil(rows.length / (n || 1)) - 1))
  const start = full ? 0 : state.screen * n
  const th = (k, title) =>
    `<th><button ${A('reorder', k)} class="${cx(k === key)}">${h(title)}${key === k ? (state.direction === 1 ? ' ↑' : ' ↓') : ''}</button></th>`
  return `<div class="split section-title">
 <div class="hgroup"><h2>渠道动态</h2><small class="channel-state"><i class="dot"></i>${d.sourceOk} / ${d.sourceCount} 正常</small></div>
 ${full ? '' : '<div class="row">' + btn(busy ? 'page' : 'collect', busy ? '采集中' : '立即采集', 'refresh', 'sm source-collect ' + cx(busy, 'spin'), busy ? 'source' : null) + arrow('page', '全部渠道', 'source', 'ext') + '</div>'}</div>
 <div class="source-filter">${tabs(
   ['全部', '网站', '微信与补充', '需留意'].map((k) => [k, k]),
   'scope',
   state.group,
 )}<span>${h(d.period)}新增</span></div>
 ${
   !rows.length
     ? empty('circle', '这里没有待处理的渠道', '可以切回全部，或添加新的招聘来源。')
     : `<table class="source-table"><thead><tr><th>来源</th>${th('latest', '本轮') + th('added', '新增') + th('review', '待核对')}${full ? th('priority', '优先') + th('ready', '待发') + th('total', '累计') : ''}<th>状态</th>${full ? '<th>管理</th>' : ''}</tr></thead>
 <tbody>${rows
   .slice(start, start + n)
   .map(
     (s) => `<tr>
 <td><div class="row">${sourceIcon(s)}<button ${A('channel', s.id)} class="s-name ellipsis" title="${h(s.name)} · 查看岗位"><span class="ellipsis">${h(s.name)}${full ? '<small class="s-time">' + h(s.kind) + ' · ' + h(s.at ? s.at.slice(5, 16).replace('T', ' ') : '尚未检查') + '</small>' : ''}</span></button>
 ${s.openable ? iconbtn('source-open', '在浏览器中打开 ' + s.name, 'link', 'small-link', s.id) : ''}</div></td>
 <td><button ${A('channel-latest', s.id)} class="num">${num(s.latest)}</button></td>
 <td><button ${A('channel-added', s.id)} class="num t-added"><span>${num(s.added)}</span><i style="--bar:${Math.round((100 * (s.added || 0)) / max)}%"></i></button>
 ${s.references?.length ? `<button class="source-ref-count" ${A('source-references', s.id)} title="查看${h(d.period)}已收录的同一岗位，不计入新增">${full ? '同岗补充' : '同岗'} ${s.references.length}</button>` : ''}</td>
 <td><button ${A('channel-review', s.id)} class="num ${s.review ? 'clay' : 'low'}">${num(s.review)}</button></td>
 ${full ? ['priority', 'ready', 'total'].map((k) => `<td><button ${A('channel-' + k, s.id)} class="num">${num(s[k])}</button></td>`).join('') : ''}
 <td><button ${A('channel-detail', s.id)} title="查看采集记录">${badge(s.status || '未检查', statusClass(s), true)}</button></td>${full ? '<td>' + iconbtn('channel-detail', '查看渠道记录和设置', 'more', '', s.id) + '</td>' : ''}
 </tr>`,
   )
   .join('')}</tbody></table>`
 }
 ${rows.length && !full ? `<div class="split foot-row">显示 ${start + 1}–${Math.min(rows.length, start + n)}，共 ${rows.length} 个入口 <div class="row">${iconbtn('walk', '上一页', 'left', '', -1, start ? '' : 'disabled')}<b class="num">${state.screen + 1} / ${Math.ceil(rows.length / n)}</b>${iconbtn('walk', '下一页', 'right', '', 1, start + n >= rows.length ? 'disabled' : '')}</div></div>` : ''}`
}

export function tasks(d, full = false) {
  const todo = full ? d.todo : d.todo.slice(0, 4)
  return `<div class="split section-title"><h2>下一步</h2>${full ? badge(todo.length + ' 项') : arrow('todo', '全部 ' + d.todo.length, null)}</div>
 <div class="tasks">${
   todo
     .map((x, k) => {
       const icon = x.target.startsWith('信/')
         ? 'mail'
         : x.target.startsWith('跟进/')
           ? 'calendar'
           : x.target === '页/2'
             ? 'gear'
             : x.target === '预演'
               ? 'clock'
               : x.target.includes('同邮箱')
                 ? 'stack'
                 : x.target.includes('岗/')
                   ? 'edit'
                   : 'list'
       return `<button ${A('route', k)} class="task"><div class="dotbox ${x.level === '急' ? 'red' : ['green', 'violet', 'amber', ''][k % 4]}">${ico(icon, 18)}</div>
 <div class="fill"><strong class="ellipsis">${h(x.title)}${x.amount != null ? ' <b class="num">' + x.amount + '</b>' : ''}</strong>
 <p class="ellipsis" title="${h(x.detail)}">${h(x.detail)}</p></div>${ico('right', 15)}</button>`
     })
     .join('') || empty('circle', '目前没有其他待办')
 }</div>`
}
function plan(d) {
  const s = d.stats
  return `<section class="card today">
 <div class="split section-title"><h2>发送安排</h2>${arrow('page', '查看预演', 'plan', 'ext')}</div>
 <div class="when"><strong class="num">${h(s.next || '无可用窗口')}</strong><span>下一窗口 · 北京时间</span></div>
 <dl>${[
   ['clock', '上次查信', s.last || '尚未查信'],
   ['bell', '助理提醒', s.notify || '未设置'],
   ['calendar', '助理日报', s.digest || '未开启'],
 ]
   .map(
     ([icoName, k, v]) =>
       `<div class="split"><dt class="row">${ico(icoName, 15)}${k}</dt><dd>${h(v)}</dd></div>`,
   )
   .join('')}</dl></section>`
}
let homeTable = null
export const home = {
  leaving(){
    homeTable={group:state.group,sort:state.sort,direction:state.direction,screen:state.screen,period:state.day}
    return true
  },
  enter(p) {
    if (!p.replay) {
      state.hero = null
      const t=homeTable || {group:'全部',sort:'added',direction:-1,screen:0}
      Object.assign(state,{group:t.group,sort:t.sort,direction:t.direction,screen:t.period===state.day?t.screen:0})
    }
  },
  paint(change) {
    const d = state.data
    const top = window.scrollY
    const old = $('#folio-art')
    const oldNumbers = change ? null : Array.from(document.querySelectorAll('.stats .val strong'),x=>x.textContent)
    region().innerHTML = `<div class="launch-zone"><div class="frame">${hero()}</div></div>
    <section class="page frame desk-body">
    <div class="split data-title"><div class="row"><h2>投递概览</h2>
     <small title="待核对、待投递与回信待办不受日期范围限制">待办按当前数显示</small></div>
     ${tabs(
       [
         [1, '今天'],
         [7, '近 7 天'],
         [30, '近 30 天'],
       ],
       'period',
       state.day,
     )}
    </div>
    ${metrics(d)}${d.pinned ? '<div id="pinned-views"></div>' : ''}
    <div class="columns"><section class="card channel-card" id="source-card">${sources(d)}</section>
     <aside class="col"><section class="card">${tasks(d)}</section>${plan(d)}</aside></div>
    <div class="split bottomnote"><div class="row">${ico('lock', 14)}记录保存在本机</div>${arrow('page', '投递复盘', 'insight', 'ext')}</div>
    </section>`
    const root = $('#folio-art')
    if (old && old.childNodes.length) root.replaceWith(old)
    else draw(root)
    if (d.pinned) loadPinned(d)
    changeNumbers(oldNumbers)
    if (!change) window.scrollTo(0, top)
  },
}
function changeTable() {
  const card = $('#source-card')
  if (card) card.innerHTML = sources(state.data, state.page === 'source')
}
actions({
  stage: (val) => {
    const i = Number(val)
    if (state.hero === i) return
    const direction = i>state.hero?1:-1
    state.hero = i
    $('.hero').dataset.scene = i
    $('#hero-copy').innerHTML = stage(i)
    turnPanel($('#hero-copy'),direction)
    document.querySelectorAll('.steps button').forEach((b, n) => {
      b.classList.toggle('active', n === i)
      b.setAttribute('aria-pressed', n === i)
    })
  },
  reorder: (key) => {
    state.direction = key === state.sort ? -state.direction : -1
    state.sort = key
    state.screen = 0
    changeTable()
  },
  scope: (k) => {
    state.group = k
    state.screen = 0
    changeTable()
  },
  walk: (n) => {
    state.screen = Math.max(0, state.screen + Number(n))
    changeTable()
  },
  channel: (id) => jump('review', { channel: id, scope: '渠道全部' }),
  'channel-total': (id) => jump('review', { channel: id, scope: '渠道全部' }),
  'channel-priority': (id) => jump('review', { channel: id, scope: '优先新增' }),
  'channel-ready': (id) => jump('review', { channel: id, scope: '待发' }),
  'channel-latest': (id) => jump('review', { channel: id, scope: 'last' }),
  'channel-added': (id) => jump('review', { channel: id, scope: '新增' }),
  'channel-review': (id) => jump('review', { channel: id, scope: '待勘误' }),
  jobs: (scope) => jump('review', { scope }),
})
