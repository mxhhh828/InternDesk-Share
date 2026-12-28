import {
  state,
  act,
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

let model,
  selected = '',
  agendaId = 0,
  filter = '待办',
  agenda = '',
  query = '',
  pivot = 0,
  sorting = 'priority',
  pageSize = 55
let drawIndex = 0,
  contentIndex = 0,
  current,
  active,
  initView = null,
  week = 0,
  calendarDay = ''
const live = (r) => r.state === '进行中'
const fmt = (t) =>
  String(t || '')
    .replace('T', ' ')
    .slice(0, 16)
const short = (t) => fmt(t).slice(5).replace('-', '/')
const taskDay = (r) => r.due.slice(0, 10)
const when = (a) => a.mail_date || a.created
const scopes = [
  '待办',
  '面试',
  '退信',
  '未关联',
  '通知待核实',
  '对象已变更',
  '待通知',
  '自动回复',
  '其他',
  '新增',
  '已处理',
  '全部',
]
const agendaScopes = ['进行中', '今天', '已逾期', '七天内', '时间待定', '需核实', '已完成', '全部']
const setName = {
  面试: '面试与进度',
  退信: '疑似退信',
  新增: '区间新增',
  未关联: '未关联申请',
  其他: '其他待办',
  七天内: '未来七天',
}
const role = (a) => a.role || '未关联申请'
const group = (k) =>
  k.includes('面试')
    ? ['calendar', 'violet']
    : k.includes('退信')
      ? ['warn', 'red']
      : k.includes('自动')
        ? ['undo', '']
        : k.includes('未通过')
          ? ['mail', 'amber']
          : ['mail', 'green']
const chip = (s) =>
  s === '已处理' || s === '已通知' || s === '已提醒' || s === '已完成'
    ? 'green'
    : s.includes('核实') || s === '已逾期' || s.includes('变更')
      ? 'red'
      : s === '今天' || s.includes('待')
        ? 'amber'
        : ''
const quickline = (key, text) => `<div><span>${h(key)}</span><b>${h(text || '—')}</b></div>`
const dayKey = (add = 0) =>
  new Date(Date.parse(state.data.day + 'T00:00:00Z') + add * 864e5).toISOString().slice(0, 10)
import { heading,turnPanel } from './movement.js'
function selectedIds(name) {
  return name === '全部' ? model.alerts.map((a) => a.uid) : model.sets[name] || []
}
function tasksIn(name) {
  const now = state.data.day + ' ' + state.data.time,
    edge = dayKey(7) + ' ' + state.data.time
  return model.calendar.filter((m) => {
    if (pivot && m.job_id !== pivot) return false
    if (name === '全部') return true
    if (name === '已完成') return !live(m)
    if (!live(m)) return false
    if (name === '需核实') return ['结果待核实', '对象已变更'].includes(m.bucket)
    if (name === '七天内') return m.due >= now && m.due <= edge
    return name === '进行中' || m.bucket === name
  })
}
function summary() {
  const d = state.data,
    s = d.stats,
    n = tasksIn('今天').length,
    o = tasksIn('已逾期').length
  const cards = [
    ['面试', '面试与进度', 'calendar', 'violet'],
    ['退信', '疑似退信', 'warn', 'red'],
    ['未关联', '未关联申请', 'link', 'amber'],
    [o ? '已逾期' : '今天', o ? '逾期跟进' : '今日跟进', 'clock', o ? 'red' : 'green'],
  ]
  return `<div class="reply-metrics card">${cards
    .map(([key, label, icon, color], i) => {
      const val = i === 3 ? o || n : !s.last && !model.alerts.length ? '—' : selectedIds(key).length
      const extra = i === 3 ? (o ? '今天 ' + n + ' 项' : '进行中 ' + tasksIn('进行中').length + ' 项') : ''
      return `<button ${A(i === 3 ? 'agenda-filter' : 'reply-filter', key)} class="${cx(i === 3 ? agenda === key : !agenda && filter === key)}">
  <div class="dotbox ${color}">${ico(icon, 19)}</div><div class="fill"><small>${label}</small><div class="hgroup"><strong class="num">${val}</strong>${extra ? `<small class="dim">${h(extra)}</small>` : ''}</div></div>${ico('right', 15)}</button>`
    })
    .join('')}</div>`
}
function bar() {
  const count = selectedIds('待办').length,
    n = tasksIn('进行中').length
  if (!agenda && !model.alerts.length) {
    return `<div class="split mail-bar is-quiet">${tabs(
      [
        ['mail', '回信'],
        ['agenda', '日程' + (n ? '  ' + n : '')],
      ],
      'reply-mode',
      'mail',
    )}
    ${n ? btn('agenda-filter', '跟进中 ' + n + ' 项', 'calendar', 'fine sm', '进行中') : ''}</div>`
  }
  const options = (agenda ? agendaScopes : scopes).map((k) => [
    k,
    (setName[k] || k) + '  ' + (agenda ? tasksIn(k).length : selectedIds(k).length),
  ])
  return `<div class="split mail-bar">
 ${tabs(
   [
     ['mail', '回信  ' + count],
     ['agenda', '日程  ' + n],
   ],
   'reply-mode',
   agenda ? 'agenda' : 'mail',
 )}
 ${pivot ? btn('clear-pivot', '申请 #' + pivot, 'close', 'sm') : ''}
 <div class="fill"></div>
 <div class="row">
 ${select('reply-filter-select', options, agenda || filter, '选择分组')}
 ${
   !agenda
     ? select(
         'reply-order',
         [
           ['priority', '重要优先'],
           ['time', '最新优先'],
         ],
         sorting,
         '回信排序',
       )
     : ''
 }
 <div class="mail-search row">${ico('search', 16)}<input id="reply-q" type="search" autocomplete="off" placeholder="岗位、类型、#编号" value="${h(query)}"></div></div>
 </div>`
}
function search(a) {
  return !query || a.toLowerCase().includes(query.toLowerCase().trim())
}
function mails() {
  const ids = new Set(selectedIds(filter)),
    rows = model.alerts.filter(
      (a) =>
        ids.has(a.uid) &&
        search(
          [a.kind, a.role, a.state, a.job_id ? '#' + a.job_id : '', a.match_type, fmt(when(a))].join(' '),
        ),
    )
  if (sorting === 'time' || ['已处理', '全部'].includes(filter))
    rows.sort((a, b) => fmt(when(b)).localeCompare(fmt(when(a))))
  return rows
}
function items() {
  return tasksIn(agenda).filter(
    (m) =>
      (!calendarDay || taskDay(m) === calendarDay) &&
      search([m.step, m.role, m.notice, m.due, m.job_id ? '#' + m.job_id : ''].join(' ')),
  )
}
function mailRow(a) {
  const [symbol, tint] = group(a.kind)
  const entry = model.calendar.find((t) => t.reply_uid === a.uid && live(t))
  return `<button class="letter-item ${cx(selected === a.uid)}" ${A('read-mail', a.uid)} aria-pressed="${selected === a.uid}">
 <div class="dotbox ${tint}">${ico(symbol, 17)}</div>
 <div class="fill"><div class="split"><b class="ellipsis">${h(role(a))}</b><small>${h(short(when(a)))}</small></div>
 <div class="row">${badge(a.kind.replace(/^待核对 · /, ''), tint)}<small class="${cx(chip(a.state) === 'red', 'danger')}">${h(a.state)}</small>${entry ? badge(entry.step) : ''}</div></div></button>`
}
function entryRow(r) {
  return `<button class="letter-item ${cx(agendaId == r.id)}" ${A('read-follow', r.id)} aria-pressed="${agendaId == r.id}">
 <div class="when-column"><strong>${h(r.due.slice(11) || '—')}</strong><small>${h(r.due ? short(r.due).slice(0, 5) : '待定')}</small></div>
 <div class="fill"><div class="split"><b>${h(r.step)}</b>${badge(r.bucket, chip(r.bucket), true)}</div><small class="ellipsis">${h(r.role)}</small></div></button>`
}
function weekstrip() {
  const days = Array.from({ length: 7 }, (_, i) => dayKey(week * 7 + i)),
    arr = tasksIn('进行中')
  return `<div class="week-strip">${iconbtn('agenda-week', '上七天', 'left', '', -1)}
 ${days
   .map((day) => {
     const w = '日一二三四五六'[new Date(day + 'T00:00:00Z').getUTCDay()]
     const count = arr.filter((m) => taskDay(m) === day).length
     return `<button ${A('agenda-date', day)} class="${cx(calendarDay === day)} ${cx(day === dayKey(), 'now')}" title="${day} · ${count} 项进行中">
   <small>${day === dayKey() ? '今天' : '周' + w}</small><strong>${short(day)}</strong>${count ? badge(count + ' 项', 'violet') : '<i></i>'}</button>`
   })
   .join('')}
 ${iconbtn('agenda-week', '下七天', 'right', '', 1)}
 ${btn('agenda-date', calendarDay?'全部日期':'回今天', calendarDay?'close':'calendar','sm',calendarDay?'all':'today')}</div>`
}
function canArchive(list) {
  return list
    .filter(
      (a) =>
        a.kind === '自动回复' &&
        !['已处理', '通知待核实'].includes(a.state) &&
        !model.calendar.some((r) => r.reply_uid === a.uid && live(r)),
    )
    .slice(0, 500)
}
function browserList(rows) {
  const a = agenda ? null : canArchive(rows)
  const actions =
    a?.length && filter === '自动回复'
      ? btn('auto-clear', '收起 ' + a.length + ' 条', 'archive', 'sm')
      : agenda && calendarDay
        ? btn('clear-date', '取消日期', 'close', 'sm')
        : ''
  const header = `<div class="split mail-list-head"><b>${h(calendarDay ? short(calendarDay) : setName[agenda || filter] || agenda || filter)}<span class="dim"> · ${num(rows.length)}</span></b>${actions || '<small class="dim">↑ ↓ 切换</small>'}</div>`
  return (
    header +
    `<div class="letter-scroll">${rows
      .slice(0, pageSize)
      .map(agenda ? entryRow : mailRow)
      .join('')}
 ${rows.length > pageSize ? `<div class="center more-letters">${btn('mail-more', '继续加载 ' + Math.min(rows.length - pageSize, 55) + ' 条', 'down', 'sm')}</div>` : ''}</div>`
  )
}
function guideline() {
  const stats = state.data.stats
  if (!agenda && !model.alerts.length)
    return `<div class="zero-mail card">
 <paper-letter></paper-letter>
 <h2>${!stats.mail ? '集中处理招聘回信' : stats.last ? '暂时没有新的招聘回信' : '准备好查收回信了'}</h2>
 <p>${stats.last ? '收到回复后，可以查看原申请、登记面试或笔试、把进度转达给申请人。' : '首次同步会检查近 30 天的收件箱，并核对可读取的已发送记录。'}</p>
 <div class="row">${stats.mail ? btn('mail', state.data.active.includes('邮箱') ? '正在查信' : '立即查信', 'refresh', 'main', null, state.data.active.includes('邮箱') ? 'disabled' : '') : btn('settings-tab', '连接 163 邮箱', 'mail', 'main', 'account') + btn('settings-tab', '设置助理提醒', 'bell', '', 'friend')}</div>
 <div class="reply-how">${[
   ['link', '关联申请', '通过邮件线程与收件记录定位'],
   ['bell', '提醒助理', '只传递必要提醒，原信留在邮箱'],
   ['calendar', '安排跟进', '登记截止时间，导出日历'],
 ]
   .map(([i, t, p]) => `<div><span class="dotbox">${ico(i)}</span><b>${t}</b><small>${p}</small></div>`)
   .join('')}</div></div>`
  const remain = selectedIds('待办').length
  const wrap = (...args) => '<div class="card" role="status">' + empty(...args) + '</div>'
  if(query) return wrap('search',agenda?'未找到匹配的日程':'没有匹配的回信','清空搜索后，会回到当前分组。',btn('reply-clear','清空搜索','close','main'))
  if(agenda){
    const rows=tasksIn('进行中')
    const button=pivot?btn('clear-pivot','查看所有申请','jobs','main'):rows.length?btn('agenda-filter','查看进行中 '+rows.length+' 项','calendar','main','进行中'):btn('workday','回到今日安排','list','main')
    return wrap('calendar', calendarDay ? short(calendarDay)+' 暂无安排' : '这个分组没有日程', pivot?'当前只看申请 #'+pivot+'。':'可以从申请或回信登记下一步。','<div class="row">'+button+btn('task-new','新建跟进','plus')+'</div>')
  }
  const go = remain?btn('reply-filter','继续处理 '+remain+' 条待办','mail','main','待办')
    : tasksIn('今天').length?btn('agenda-filter','查看今天的跟进','calendar','main','今天')
    : btn('workday','回到今日安排','list','main')
  return wrap('inbox',remain?'这个分组没有待办':'回信待办已清空',remain?'其他分组还有 '+remain+' 条待办。':'需要回看时，可以从全部回信中找到处理记录。','<div class="row">'+go+btn('reply-filter','全部回信','','','全部')+'</div>')
}

const jobButton = (id) => (id ? btn('one', '原申请 #' + id, 'jobs', 'sm', id) : '')
const progressButton = (id) =>
  id && ['已投', '已手投'].includes(byId(id)?.state)
    ? btn('result-detail', '登记进展', 'chart', 'sm', id)
    : ''
function signal(a) {
  if (a.state === '通知待核实') return ['red', '助理提醒可能已发出。先检查已发送记录，再决定是否补发。']
  if (a.state === '对象已变更') return ['amber', '助理邮箱已更换。这条提醒留在本机，确认后才会发往新的地址。']
  if (!a.job && !a.role) return ['amber', '这条线索尚未定位到原申请，请先在邮箱核实来信人和岗位。']
  if (a.kind.includes('退信'))
    return ['red', '请查阅原始退信，核对邮箱拼写、容量和附件限制。程序不会自动重发申请。']
  if (a.kind.includes('面试')) return ['green', '请打开原信核对具体时间和回复期限。确认面试后再登记进展。']
  if (a.kind === '自动回复') return ['muted', '这类回信一般用于确认收件，不计入招聘回信或面试数。']
  if (a.kind.includes('未通过')) return ['muted', '核对原邮件后，再去申请详情登记最终结果。']
  return ['muted', '核实来信人后处理。回信正文与附件保留在原邮箱。']
}
// 转告只使用关联岗位与结构化时间，邮件主题、正文和本机备注均不进入短消息。
function relayText(a,isTask=false){
  const job=byId(a.job)
  const role=String(job?.role || '').split(/[\n\r]/)[0].trim()
  const safe=role&&!/@|https?:|www\.|[\w-]+\.[a-z]{2,}|(?:\d[\s.+-]*){6,}|微信|电话|联系|邮箱|二维码/i.test(role)
  const who=safe?'「'+role.slice(0,52)+'」':job?'申请 #'+job.id+' ':''
  if(isTask){
    const when=a.due?fmt(a.due)+'（北京时间）':'时间待定'
    return who+'有一项跟进需要你留意，'+a.step+'，'+when+'。请确认安排，有变动跟我说。'
  }
  const stamp=a.date?short(a.date)+' ':''
  const intro=who+stamp
  if(a.kind.includes('退信'))return intro+'收到疑似退信。我先核对原信，请先别重复投递。'
  if(a.kind.includes('自动'))return intro+'收到一封疑似自动回复，暂时不用操作。'
  if(a.kind.includes('面试'))return intro+'有一封可能与面试或流程进度有关的邮件。请尽快看一下原信，确认时间和回复期限。'
  if(a.kind.includes('未通过'))return intro+'有招聘结果的来信，请查看原邮件确认。'
  return intro+'收到一封可能与申请有关的邮件。请看一下原信，确认是否需要回复或补材料。'
}
function relayBlock(a,task=false){
  return '<div class="relay-block"><div class="split"><small>转告申请人</small>'+
    '<div class="row">'+(task?'':arrow('ai-reply','AI 梳理',null,'spark'))+arrow('relay-copy','复制短消息',null,'copy')+'</div></div><p class="select">'+h(relayText(a,task))+'</p></div>'
}
function mailDetail(a) {
  const [symbol, tint] = group(a.kind),
    [notice, info] = signal(a)
  const tasks = model.calendar.filter((r) => a.related.includes(r.id)),
    activeTask = tasks.find(live)
  const s = state.data.stats
  return `<div class="letter-caption"><div class="split"><span class="row">${badge(a.kind, tint, true)}${badge(a.state, chip(a.state))}</span>${arrow('webmail', '打开 163 原邮箱', null, 'ext')}</div>
 <h2 title="${h(role(a))}">${h(role(a))}</h2><div class="bar">${jobButton(a.job)}${btn('relink', a.job ? '核对归属' : '关联申请', 'link', 'sm')}${progressButton(a.job)}</div></div>
 <div class="read-body">
 <div class="mail-facts">${quickline('来信时间', fmt(a.date))}${quickline('检测时间', fmt(a.at))}${quickline('归属依据', a.method || '旧版记录')}</div>
 <div class="mail-subject"><div class="split"><small>原信线索</small>${a.summary ? iconbtn('copy-summary', '复制线索', 'copy') : ''}</div><p class="select">${h(a.summary || '请在原邮箱中核对')}</p></div>
 <div class="notice ${notice}">${ico('info')}${h(info)}</div>
 ${relayBlock(a)}
 ${tasks.length ? `<div class="reply-rows"><b>相关日程</b>${tasks.map((t) => `<button class="split" ${A('to-appointment', t.id)}><span class="row">${ico('calendar')}${h(t.step)}</span><small class="dim">${h(t.due || '时间待定')}</small>${badge(t.bucket, chip(t.bucket))}${ico('right', 14)}</button>`).join('')}</div>` : ''}</div>
 <div class="read-footer bar">
 ${a.retry ? (s.notify ? btn('resend-notification', '提醒助理', 'bell', 'sm') : arrow('settings-tab', '设置助理', 'friend')) : ''}<i class="fill"></i>
 ${btn('new-from-mail', activeTask ? '修改跟进' : '添加跟进', 'calendar', a.done ? 'main' : '')}
 ${btn('mark-mail', a.done ? '重开待办' : '标记已处理', a.done ? 'undo' : 'check', a.done ? '' : 'main')}</div>`
}
function followDetail(a) {
  const record = model.calendar.find((r) => r.id === a.id),
    active = live(record)
  const addr = state.data.stats.notify
  const reminder = a.remind ? '提前 ' + a.lead + ' 分钟 · ' + addr : a.notice
  return `<div class="letter-caption">
 <div class="split"><div class="row">${badge('跟进 #' + a.id)}${badge(record.bucket, chip(record.bucket), true)}</div>
 ${a.due && active ? arrow('ics', '导出日历', null, 'download') : ''}</div>
 <h2 title="${h(a.step+' · '+a.role)}">${h(a.step)} · ${h(a.role)}</h2><div class="bar">${jobButton(a.job)}${a.uid ? btn('to-letter', '关联回信', 'mail', 'sm', a.uid) : ''}${progressButton(a.job)}</div></div>
 <div class="read-body">
 <div class="scheduled-box ${cx(chip(record.bucket) === 'red', 'urgent')}"><div class="dotbox">${ico('calendar', 24)}</div>
 <div><small>北京时间</small><strong class="num">${h(a.due || '时间待定')}</strong></div></div>
 <div class="mail-facts follow-info">${quickline('通知方式', reminder)}${quickline('转达时间', a.relayed || '未登记')}</div>
 <div class="mail-subject"><small>本机备注</small><p class="select">${h(a.note || '暂无备注')}</p></div>
 ${active?relayBlock(a,true):''}
 ${record.bucket === '对象已变更' ? '<div class="notice">助理地址已变更，到期不会发送。需要时请重新编辑提醒。</div>' : ''}
 ${a.notice === '结果待核实' ? '<div class="notice red">之前的提醒结果不确定，请先核对已发送记录。</div>' : ''}
 </div><div class="read-footer bar">
 ${a.job ? btn('new-from-task', '下一项', 'plus', 'sm', a.job) : ''}<i class="fill"></i>
 ${active ? btn('modify-task', '修改跟进', 'edit') : ''}${btn('finish-task', active ? '标记完成' : '重新打开', active ? 'check' : 'undo', 'main')}</div>`
}
async function content() {
  const ticket = ++contentIndex
  const target = $('#letter-info')
  if (!target) return
  const read = await rpc(agenda ? 'appointment' : 'alert', agenda ? { id: agendaId } : { uid: selected })
  if (ticket !== contentIndex || !target.isConnected || state.page !== 'reply') return
  if (agenda) {
    active = read
    target.innerHTML = followDetail(active)
  } else {
    current = read
    target.innerHTML = mailDetail(current)
  }
}
async function drawContent(keep = true) {
  const main = $('#inbox-detail')
  if (!main) return
  const rows = agenda ? items() : mails()
  const oldKey = agenda ? agendaId : selected
  const oldList = $$('.letter-item')
  const idx = oldList.findIndex(el=>el.dataset.v===String(oldKey))
  const following = rows[Math.min(Math.max(0,idx),rows.length-1)]
  if (agenda && !rows.some((r) => r.id === agendaId)) agendaId = following?.id || 0
  if (!agenda && !rows.some((a) => a.uid === selected)) selected = following?.uid || ''
  const nextPos = rows.findIndex((r) => (agenda ? r.id === agendaId : r.uid === selected))
  if (nextPos >= pageSize) pageSize = nextPos + 1
  const y = keep ? $('.letter-scroll')?.scrollTop || 0 : 0
  const same = oldKey===(agenda ? agendaId : selected)
  const y2 = keep && same ? $('.read-body')?.scrollTop || 0 : 0
  main.innerHTML = rows.length
    ? `<div class="inbox-columns"><section class="card" id="letter-index">${browserList(rows)}</section>
 <section class="card col" id="letter-info"><div class="opening">正在读取…</div></section></div>`
    : guideline()
  if (!rows.length) return
  $('.letter-scroll').scrollTop = y
  if (!keep || !same) $('.letter-item.active')?.scrollIntoView({ block: 'nearest' })
  await content()
  if ($('.read-body')) $('.read-body').scrollTop = y2
}
async function paint(force = false) {
  const turn = ++drawIndex
  const next = await rpc('inbox')
  if (turn !== drawIndex || state.page !== 'reply') return
  const focused = $('#reply-q') && document.activeElement === $('#reply-q')
  const position = $('#reply-q')?.selectionStart || 0
  const y = !force ? $('.letter-scroll')?.scrollTop || 0 : 0,
    y2 = !force ? $('.read-body')?.scrollTop || 0 : 0
  const oldKey = agenda ? agendaId : selected
  const prevRows = !force && model ? (agenda ? items():mails()) : []
  const prevIndex = prevRows.findIndex(r => (agenda ? r.id:r.uid) === oldKey)
  model = next
  if(prevIndex>=0) {
    const rows=agenda ? items() : mails()
    const item=rows[Math.min(prevIndex,rows.length-1)]
    if(agenda&&!rows.some(r=>r.id===oldKey))agendaId=item?.id || 0
    if(!agenda&&!rows.some(r=>r.uid===oldKey))selected=item?.uid || ''
  }
  const s = state.data.stats,
    busy = state.data.active.includes('邮箱')
  const only = !!s.last && !s.incomplete
  const first = !agenda && !model.alerts.length
  region().innerHTML = `<section class="page frame reply-page ${cx(!!agenda, 'has-schedule')}">
 <div class="headbar">${heading(first?'':'reply','回信与跟进',badge(s.incomplete?'正在补查':!s.mail?'未连接邮箱':only?'上次查信 '+labelDate(s.last):'等待查信', s.mail&&only?'green':'amber',true),agenda?'进行中 '+tasksIn('进行中').length+' 项，今天 '+tasksIn('今天').length+' 项。':first?'接收面试邀请、补件和退信。':selectedIds('待办').length+' 条待处理  ·  '+(s.notify?'助理邮件提醒已设置':'仅在本机提醒'))}
 <div class="row">${!first || s.mail ? iconbtn('settings-tab', '设置助理通知', 'bell', 'bordered', 'friend') : ''}
 ${btn('webmail', '163 邮箱', 'ext', 'fine') + (first ? '' : btn('mail', busy ? '正在查信' : s.mail ? '检查回信' : '连接邮箱', 'mail', 'fine', null, busy ? 'disabled' : '')) + btn('task-new', '新建跟进', 'plus', first ? 'fine' : 'main')}</div></div>
 ${first && !model.calendar.length && !s.last ? '' : summary()}
 ${bar()}${agenda ? weekstrip() : ''}
 <section id="inbox-detail"></section></section>`
  if (focused) {
    const q = $('#reply-q')
    q.focus({ preventScroll: true })
    q.setSelectionRange(position, position)
  }
  await drawContent(!force)
  if (turn !== drawIndex) return
  if (!force && $('.letter-scroll')) {
    $('.letter-scroll').scrollTop = y
    if(oldKey === (agenda?agendaId:selected)){
      if ($('.read-body')) $('.read-body').scrollTop = y2
    }else{
      $('.letter-item.active')?.scrollIntoView({block:'nearest'})
      turnPanel($('#letter-info .letter-caption'))
    }
  }
  if (initView) {
    const route = initView
    initView = null
    if (route.edit) return taskDialog(route.edit)
  }
}
function route(nextAgenda, nextFilter) {
  return jump('reply', { agenda: nextAgenda, filter: nextFilter })
}
function enter(p) {
  drawIndex++
  contentIndex++
  agenda = p.agenda || ''
  filter = p.filter || '待办'
  agendaId = p.task || 0
  selected = p.mail || ''
  query = p.query || ''
  calendarDay = p.day || ''
  pivot = p.job || 0
  pageSize = p.size || 55
  week = p.week || 0
  if (!agendaScopes.includes(agenda) && agenda) agenda = '进行中'
  if (!scopes.includes(filter)) filter = '待办'
  initView = p
}
async function switchRow(key) {
  if (agenda) agendaId = Number(key)
  else selected = key
  let found
  for (const el of $$('.letter-item')) {
    const hot = el.dataset.v === String(key)
    el.classList.toggle('active', hot)
    el.setAttribute('aria-pressed', String(hot))
    if (hot) found = el
  }
  if (found) found.scrollIntoView({ block: 'nearest' })
  await content()
  if(found?.isConnected) turnPanel($('#letter-info .letter-caption'))
}

let linked,
  choices = [],
  form
const notifyContact = () => state.data.stats.notify || ''
function assertMail() {
  if (!current || current.uid !== selected) throw new Error('回信正在更新，请稍后再试')
  return current
}
function assertTask() {
  if (!active || active.id !== agendaId) throw new Error('正在读取最新日程，请稍后再试')
  return active
}
async function changeMail(a, action, params = {}) {
  const result = await rpc('alert-edit', {
    uid: a.uid,
    version: a.version,
    config: a.config,
    action,
    ...params,
  })
  await refresh(result.snapshot)
}
async function markMail() {
  const a = assertMail()
  if (
    !a.done &&
    a.state === '待通知' &&
    !(await check('标记已处理', '这条回信待发送的助理提醒会停止，已登记的后续日程保留。', '已转达或已处理'))
  )
    return
  await changeMail(a, a.done ? 'reopen' : 'done')
  toast(
    a.done ? '已重开，仅在本机显示。' : '已标记为处理完毕',
    false,
    btn('undo-handled', '撤销', '', 'sm', a.uid),
  )
}
async function undoMark(uid) {
  const a = await rpc('alert', { uid })
  if (!a.done) return toast('回信已重新打开')
  await changeMail(a, 'reopen')
  toast('已恢复待办，未重新发出提醒')
}
async function requestNotify() {
  const a = assertMail(),
    addr = notifyContact()
  if (!addr) return jump('settings', { tab: 'friend' })
  const warn = a.state === '通知待核实' ? '上次可能已发送，请先核对已发送记录。\n' : ''
  if (
    await check(
      '确认发送回信提醒',
      warn + '下次查信或巡检时发往 ' + addr + '。\n只包含提醒类型、岗位与时间。请先核对归属。',
      '加入提醒队列',
    )
  ) {
    await changeMail(a, 'remind', { confirmed: true })
    toast('已加入助理提醒队列')
  }
}
async function archive() {
  const entries = canArchive(mails())
  if (!entries.length || filter !== '自动回复') return
  if (
    await check(
      '处理 ' + entries.length + ' 条自动回复',
      '未发送的提醒会停止。正在跟进和通知结果待核实的记录会继续保留。需要时可以从已处理分组重新打开。',
      '确认收起',
    )
  ) {
    const r = await rpc('alert-clear', {
      items: entries.map((x) => ({ uid: x.uid, version: x.version })),
      confirmed: true,
    })
    await refresh(r.snapshot)
    toast('已收起 ' + entries.length + ' 条自动回复')
  }
}
function relinkList(q = '') {
  const key = q.toLowerCase().trim()
  const hits = choices
    .filter((x) => [x.role, '#' + x.id, x.channel, x.addr, x.day].join(' ').toLowerCase().includes(key))
    .slice(0, 90)
  const node = $('#relink-results')
  if (!node) return
  node.innerHTML = hits.length
    ? hits
        .map(
          (
            r,
          ) => `<button ${A('move-mail', r.id)} ${r.id === linked.job ? 'disabled' : ''}><div class="dotbox">${ico('jobs')}</div>
 <div class="fill"><b>${h(r.role)}</b><p>#${r.id} · ${h(r.day || '日期待补')} · ${h(r.channel || '本机')} · ${h(r.addr || r.state)}</p></div>${r.id === linked.job ? badge('当前', 'green') : ico('right')}</button>`,
        )
        .join('')
    : empty('search', '暂无匹配的申请', '只有已投递或已手投的岗位可以关联。')
}
async function linkMail() {
  const a = assertMail()
  const list = await rpc('alert-candidates')
  if (state.page !== 'reply' || a.uid !== selected) return
  linked = a
  choices = list
  sheet({
    object:'review',
    title: '核对原申请',
    hint: '以 163 原信为准。调整申请会同时更新相关跟进，复盘统计随之变化。',
    content: `<div class="panelbox"><small class="dim">当前归属</small><p>${h(a.job ? '#' + a.job + ' · ' + a.role : role(a))}</p></div>
 <div class="relink-input"><input id="relink-q" type="search" autocomplete="off" placeholder="搜岗位、邮箱、日期、#编号"></div>
 <div class="pick-list" id="relink-results"></div>`,
    footer:
      (a.canUndo ? btn('move-mail', '恢复原匹配', 'undo', '', 'original') : '') +
      (a.job || a.role ? btn('move-mail', '取消关联', '', '', '0') : '') +
      '<div class="fill"></div>' +
      btn('sheet-close', '关闭', '', 'main'),
  })
  relinkList()
}
async function moveMail(v) {
  const a = linked,
    id = v === 'original' ? null : +v
  const picked = choices.find((r) => r.id === id)
  const target = picked ? '#' + id + ' ' + picked.role : id === null ? a.original || '原始匹配' : '暂不关联'
  const detail = a.related.length
    ? '关联的 ' + a.related.length + ' 项日程会一并调整。原有到期提醒需要重新核对。'
    : ''
  if (!(await check('确认调整归属', target + '\n' + detail, '确认调整'))) return
  await changeMail(a, 'move', { target: id, selected: picked?.version || '' })
  close()
  toast('已更新回信归属和相关进度')
}
function defaultRemind(a) {
  return a.remind && a.due && a.due > state.data.day + ' ' + state.data.time
}
function taskValues() {
  return {
    step: $('#task-step').value,
    due: $('#task-due').value.replace('T', ' '),
    note: $('#task-note').value,
    lead: +$('#task-lead').value,
    relayed: $('#task-pass').checked,
    mail: $('#task-mail').checked,
  }
}
function dirtyTask() {
  if (!form || !$('#task-editor')) return false
  return form.base !== JSON.stringify(taskValues())
}
function taskChange() {
  const box = $('#task-editor')
  if (!box) return
  const val = taskValues()
  box.dataset.unsaved = dirtyTask() ? 'yes' : 'no'
  $('#task-lead').disabled = !val.mail && !state.data.settings.alerts
  const help = $('#task-lead-hint')
  const t = Date.parse(val.due.replace(' ', 'T') + ':00Z') - 60000 * val.lead
  const show = t && Number.isFinite(t) ? fmt(new Date(t).toISOString()) : ''
  help.textContent = val.mail
    ? !show
      ? '请填写未来时间。'
      : show <= state.data.day + ' ' + state.data.time
        ? '提前量已到，预计下次巡检提醒。'
        : '预计 ' + show + ' 起首次巡检提醒。'
    : state.data.settings.alerts
      ? show
        ? '预计 ' + show + ' 提醒，限本机运行时。'
        : '填写时间后可在本机提醒。'
      : notifyContact()
        ? '打开后会向已登记的助理发送到期提醒。'
        : '未设置助理邮箱，先在本机记录。'
}
async function taskDialog(data) {
  const a = await rpc('appointment', data)
  if (a.id && a.state === '已完成') return jump('reply', { task: a.id, agenda: '已完成' })
  form = { data: a, base: '', busy: false }
  const s = state.data.stats
  const body = `<div id="task-editor">
 <div class="panelbox"><b>${a.job ? '#' + a.job + '  ' : ''}${h(a.role)}</b>${a.replyKind ? badge(a.replyKind, 'violet') : ''}</div>
 <div class="form-grid task-inputs">
 <label class="form-field"><span>下一步</span>${select(
   'task-step',
   a.steps.map((x) => [x, x]),
   a.step,
   '下一步',
 )}</label>
 <label class="form-field"><span>北京时间 · 待定可留空</span><input id="task-due" type="datetime-local" value="${h(a.due.replace(' ', 'T'))}" step="60" min="2000-01-01T00:00" max="2099-12-31T23:59"></label></div>
 <div class="bar quick-time">${[
   ['1 小时后', 'hour'],
   ['明天 09:00', '9'],
   ['明天 14:00', '14'],
   ['三天后', 'three'],
   ['时间待定', 'reset'],
 ]
   .map(([name, k]) => btn('task-time', name, '', 'sm', k))
   .join('')}</div>
 <label class="form-field"><span>本机备注 · 不会进入提醒和日历</span><textarea id="task-note" rows="3" maxlength="600" placeholder="如需回复的材料或待确认事项">${h(a.note)}</textarea></label>
 <div class="task-switch"><div class="split"><label class="switch"><input id="task-mail" type="checkbox" ${defaultRemind(a) ? 'checked' : ''} ${!s.notify ? 'disabled' : ''}><span></span>提醒助理 ${h(s.notify)}</label>
 ${select(
   'task-lead',
   Object.entries(a.leads).map(([k, v]) => [v, k]),
   a.lead,
   '提前提醒',
 )}</div><small id="task-lead-hint" class="dim"></small></div>
 <label class="row task-relay"><input id="task-pass" type="checkbox" ${a.relayed ? 'checked disabled' : ''}>${h(a.relayed ? '已于 ' + a.relayed + ' 转达申请人' : '我已转达给申请人' + (a.uid ? '，同步将此回信标为已处理' : ''))}</label>
 ${a.notice === '结果待核实' ? '<div class="notice red">上次提醒的发送结果未知。重新发送前请核实原邮箱。</div>' : ''}
 </div>`
  const dlg = sheet({
    title: a.id ? '修改跟进' : '新建跟进',
    object:'plan',
    hint: a.id ? '更新现有日程，保留原申请与来信归属。' : '按原信填写时间。留空会进入“时间待定”。',
    stay: true,
    content: body,
    beforeClose: async () =>
      !form?.busy &&
      (!dirtyTask() ||
        (await check('放弃本次修改', '本次填写的跟进内容尚未保存。', '放弃修改', { danger: true }))),
    footer: btn('sheet-close', '取消') + btn('save-task', a.id ? '保存修改' : '创建跟进', 'check', 'main'),
  })
  form.base = JSON.stringify(taskValues())
  form.dlg = dlg
  taskChange()
}
function setWhen(k) {
  const d = state.data
  const date = d.day + 'T' + d.time + ':00Z'
  const input = $('#task-due')
  input.value =
    k === 'reset'
      ? ''
      : k === 'hour'
        ? new Date(Date.parse(date) + 3600000).toISOString().slice(0, 16)
        : k === 'three'
          ? dayKey(3) + 'T' + d.time
          : dayKey(1) + 'T' + k.padStart(2, '0') + ':00'
  taskChange()
}

async function saveTask() {
  const f = form,
    a = f.data,
    inputs = taskValues(),
    wasSent = ['结果待核实', '已提醒'].includes(a.notice)
  const input = $('#task-due')
  if (!input.reportValidity() || f.busy) return
  if (inputs.mail && (!inputs.due || inputs.due <= state.data.day + ' ' + state.data.time)) {
    input.focus()
    return toast('请为邮件提醒选择未来的时间', true)
  }
  let verified = false
  if (inputs.mail) {
    const address = notifyContact(),
      caution = wasSent ? '此事项之前可能已发送过提醒，请先核对已发送邮件。\n' : ''
    if (
      !(await check(
        '设置到期提醒',
        caution +
          inputs.step +
          ' · ' +
          inputs.due +
          '\n会将事项、申请编号和时间提醒发送给 ' +
          address +
          '，不附本机备注。',
        wasSent ? '已核实，再次提醒' : '保存并启用提醒',
      ))
    )
      return
    verified = wasSent
  } else if (a.notice === '结果待核实') {
    verified = !!(await check(
      '是否核实了上次提醒',
      '若不确定，请保留原状态。保存其他修改后仍可继续核对。',
      '已核实，转为本机',
    ))
  }
  const { id, job, uid, version, alertVersion, config } = a
  f.busy = true
  try {
    const r = await rpc('appointment-save', {
      ...inputs,
      id,
      job,
      uid,
      version,
      alertVersion,
      config,
      confirmed: inputs.mail,
      verified,
    })
    f.dlg.done(true)
    form = null
    if (state.page === 'reply' && agenda) {
      agenda = '进行中'
      calendarDay = ''
      agendaId = r.target
      query = ''
      if (pivot && pivot !== job) pivot = 0
    }
    await refresh(r.snapshot)
    toast(a.id ? '跟进已更新' : '已登记跟进', false, btn('to-appointment', '查看', '', 'sm', r.target))
  } finally {
    f.busy = false
  }
}
async function finishTask() {
  const a = assertTask(),
    ending = a.state === '进行中'
  const reminder = a.notice === '待提醒' ? '这条日程尚未发送的到期提醒会停止。' : ''
  if (
    ending &&
    (reminder || (a.uid && !a.relayed)) &&
    !(await check(
      '将此项标记完成',
      reminder + (a.uid && !a.relayed ? ' 未标记转达的回信仍可在回信页处理。' : ''),
      '标记完成',
    ))
  )
    return
  const r = await rpc('appointment-finish', { id: a.id, version: a.version })
  await refresh(r.snapshot)
  toast(
    ending ? '已完成跟进，记录保留在已完成分组' : '已重开跟进，请按需重新设置提醒',
    false,
    btn('task-goto', ending ? '查看记录' : '查看日程', '', 'sm', a.id),
  )
}
async function calendarSave() {
  const a = assertTask()
  if (await rpc('calendar-save', { id: a.id, version: a.version })) {
    sheet({
      object:'plan',
      title: '日历文件已保存',
      size: 'narrow',
      content:
        '<p class="confirm-text">可用日历应用打开 .ics 文件，按需设置闹钟。文件只包含事项类型、编号与时间，日程变更时请同步修改原日历。</p>',
      footer: btn('sheet-close', '完成', '', 'main'),
    })
  }
}
let taskPool = []
function listJobs(q = '') {
  const needle = q.trim().toLowerCase()
  const hits = taskPool
    .filter((j) => (j.role + ' #' + j.id + ' ' + j.state).toLowerCase().includes(needle))
    .slice(0, 70)
  $('#task-picks').innerHTML = hits.length
    ? hits
        .map(
          (j) =>
            `<button ${A('task-select', j.id)}><span class="dotbox">${ico('jobs')}</span><div class="fill"><b>${h(j.role)}</b><p>#${j.id} · ${h(source(j.channel)?.name || '本机')}</p></div>${badge(j.state)}${ico('right', 15)}</button>`,
        )
        .join('')
    : empty('search', '没有匹配的申请', '可以从“补充 JD”导入招聘文字后再创建跟进。')
}
function startTask() {
  if (pivot && agenda) return taskDialog({ job: pivot })
  if (!agenda && selected && current?.uid === selected) return taskDialog({ uid: selected })
  taskPool = [...state.data.jobs].sort(
    (a, b) =>
      Number(['已投', '已手投'].includes(b.state)) - Number(['已投', '已手投'].includes(a.state)) ||
      b.id - a.id,
  )
  sheet({
    object:'plan',
    title: '为哪份申请登记跟进？',
    hint: '也可以在具体回信下添加，自动关联原申请。',
    content:
      '<div class="relink-input"><input id="pick-task-job" placeholder="输入岗位或 #编号" autocomplete="off" type="search"></div><div id="task-picks" class="pick-list"></div>',
  })
  listJobs()
}
for (const key of ['task-step', 'task-due', 'task-lead', 'task-pass', 'task-note', 'task-mail']) {
  onInput[key] = taskChange
  onChange[key] = taskChange
}
onInput['reply-q'] = (el) => {
  query = el.value
  pageSize = 55
  return drawContent(false)
}
onInput['pick-task-job'] = (el) => listJobs(el.value)
onInput['relink-q'] = (el) => relinkList(el.value)
onChange['reply-order'] = (el) => {
  sorting = el.value
  selected = ''
  return drawContent(false)
}
onChange['reply-filter-select'] = (el) =>
  jump('reply', agenda ? { agenda: el.value, job: pivot } : { filter: el.value })
onKey.push((e) => {
  if (
    state.page !== 'reply' ||
    top() ||
    e.ctrlKey ||
    e.altKey ||
    e.metaKey ||
    /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)
  )
    return false
  if (!['ArrowUp', 'ArrowDown'].includes(e.key)) return false
  e.preventDefault()
  const rows = agenda ? items() : mails()
  const i = rows.findIndex((r) => (agenda ? r.id === agendaId : r.uid === selected))
  const target = rows[i + (e.key === 'ArrowDown' ? 1 : -1)]
  if (target) {
    if (i + 1 === pageSize && e.key === 'ArrowDown') {
      pageSize += 55
      drawContent(true)
        .then(() => switchRow(agenda ? target.id : target.uid))
        .catch(fail)
    } else switchRow(agenda ? target.id : target.uid).catch(fail)
  }
  return true
})
actions({
  'reply-mode': (mode) => route(mode === 'mail' ? '' : '进行中', '待办'),
  'reply-filter': (k) => route('', k),
  'agenda-filter': (k) => route(k, ''),
  'read-mail': switchRow,
  'read-follow': switchRow,
  'clear-pivot': () => jump('reply', { agenda: '进行中' }),
  'clear-date': () => jump('reply', { agenda: '进行中', job: pivot }),
  'agenda-week': async (v) => {
    const offset=calendarDay?Math.round((Date.parse(calendarDay)-Date.parse(dayKey()))/864e5):0
    week += +v
    if(calendarDay){
      calendarDay=dayKey(offset+7*Number(v))
      await paint(true)
    }else $('.week-strip').outerHTML = weekstrip()
    if(state.page==='reply'&&agenda)turnPanel($('.week-strip'),Number(v))
  },
  'agenda-date': (v) => {
    if (v==='today')week = 0
    calendarDay = v === 'today'?dayKey(): v==='all'||v===calendarDay ? '' : v
    query = ''
    agenda = '进行中'
    return paint(true)
  },
  'mail-more': () => {
    pageSize += 55
    return drawContent(true)
  },
  webmail: () => rpc('webmail'),
  'ai-reply': () => {
    const a=assertMail()
    return act.assistant('reply', {uid:a.uid,version:a.version,role:a.role,job:a.job})
  },
  'copy-summary': () => copy(assertMail().summary),
  'relay-copy': () => copy(relayText(agenda?assertTask():assertMail(),!!agenda),'短消息已复制，请在聊天中转达'),
  'reply-clear': () => {
    query=''
    $('#reply-q').value=''
    $('#reply-q').focus()
    return drawContent(false)
  },
  relink: linkMail,
  'move-mail': moveMail,
  'mark-mail': markMail,
  'undo-handled': undoMark,
  'resend-notification': requestNotify,
  'auto-clear': archive,
  'task-new': startTask,
  'new-from-mail': () => taskDialog({ uid: assertMail().uid }),
  'new-from-task': (v) => taskDialog({ job: +v }),
  'task-select': (v) => {
    close()
    return taskDialog({ job: +v })
  },
  'modify-task': () => taskDialog({ id: assertTask().id }),
  'finish-task': finishTask,
  ics: calendarSave,
  'to-appointment': (id) => jump('reply', { task: +id, agenda: '全部' }),
  'task-goto': (id) => jump('reply', { task: +id, agenda: '全部' }),
  'to-letter': (uid) => jump('reply', { mail: uid, filter: '全部' }),
  'save-task': saveTask,
  'task-time': setWhen,
})
export { taskDialog }
export const reply = {
  enter,
  paint,
  capture() {
    return {
      agenda,
      filter,
      task: agendaId,
      mail: selected,
      query,
      day: calendarDay,
      job: pivot,
      size: pageSize,
      week,
    }
  },
}
