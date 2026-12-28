import {
  state,
  byId,
  source,
  h,
  $,
  ico,
  A,
  cx,
  btn,
  badge,
  tabs,
  arrow,
  iconbtn,
  empty,
  region,
  actions,
  rpc,
  jump,
  toast,
  onInput,
  num,
  refresh,
} from './ui.js'
import { close, copy, check, sheet, top } from './layers.js'
import { flush } from './review.js'
let filter = 'all',
  focusDay = '',
  offset = 0,
  model = null,
  draw = 0
const dn = (t) => t.slice(5, 10).replace('-', '/')
import { heading, emblem, revealRows, turnPanel } from './movement.js'
function daystrip(p) {
  const dates = p.dates.slice(offset, offset + 7)
  const d = state.data
  return `<div class="split section-title"><div class="hgroup"><h2>发送日历</h2><small class="dim">北京时间 · 点击日期查看队列</small></div>
 <div class="row">${focusDay ? btn('plan-day', '取消选日', '', 'sm', '') : ''}
 ${iconbtn('week', '前七天', 'left', 'bordered', 0, offset === 0 ? 'disabled' : '')}
 ${iconbtn('week', '后七天', 'right', 'bordered', 7, offset === 7 ? 'disabled' : '')}</div></div>
 <div class="daystrip">${dates
   .map((day) => {
     const perf = p.jobs.filter((j) => j.when.startsWith(day.day))
     const active = focusDay === day.day
     return `<button class="${cx(day.off, 'off')} ${cx(active)} ${cx(!!perf.length, 'has')}" ${A('plan-day', day.day)} title="${day.day} · ${day.valid ? (day.off ? '非投递日' : '投递日') : '设置过期'}">
  <span>周${day.weekday} ${day.day === d.day ? '· 今天' : day.override ? '· 补班' : ''}</span><strong>${dn(day.day)}</strong>
  <small>${!day.valid ? '已过期' : day.off ? '休息' : perf.length ? perf.length + ' 份' : '可投递'}</small></button>`
   })
   .join('')}</div>`
}
export function miniGrid(values) {
  return `<div class="mini-stats">${values.map(([title, val, foot]) => `<div><p>${h(title)}</p><strong>${h(val)}</strong>${foot ? `<small>${h(foot)}</small>` : ''}</div>`).join('')}</div>`
}
function details(p) {
  const d = state.data,
    s = d.stats
  const selected = focusDay ? p.jobs.filter((j) => j.when.startsWith(focusDay)) : p.jobs
  const blocked = selected.filter((j) => !j.when).length
  const important=selected.filter(j=>j.priority==='优先')
  const list=filter==='priority'?important:selected.filter((j) => filter === 'all' || (filter === 'ok' ? j.when : !j.when))
  let last = ''
  return `<div class="split section-title"><h2>${focusDay ? dn(focusDay) + ' 的预演' : '投递预演'}</h2>
 ${tabs(
   [
     ['all', '全部 ' + selected.length],
     ['priority','优先 '+important.length],
     ['ok', '可排期 ' + (selected.length - blocked)],
     ['hold', '需处理 ' + blocked],
   ],
   'plan-filter',
   filter,
 )}</div>
 <p class="dim section-hint">${filter==='priority'?'只筛选当前视图。其他申请仍保留原排期。':s.sending&&!s.paused?'行研、投研优先，同档按截止时间排列。':'以下时间为预演，当前不会发送申请。'}</p>
 <div class="plan-rows">${
   list
     .map((j) => {
       const day = j.when.slice(0, 10) || '需处理'
       const heading =
         day !== last ? `<div class="plan-separator">${day === '需处理' ? '暂缓' : h(day)}</div>` : ''
       last = day
       return (
         heading +
         `<button class="plan-item" ${A('queue-open',j.id)}><div class="rail ${j.when ? '' : 'danger'}"><i></i></div><strong class="num">${j.when ? h(j.when.slice(11, 16)) : '—'}</strong>
  <div class="fill"><div class="row">${j.priority === '优先' ? badge('优先', 'green') : ['技术与数据', '综合职能'].includes(j.priority) ? badge(j.priority) : ''}<b class="ellipsis">${h(j.role)}</b></div>
  <p class="ellipsis">#${j.id} &nbsp;·&nbsp; ${h(source(byId(j.id)?.channel)?.name)}${j.cutoff && j.cutoff !== '?' ? ' &nbsp;·&nbsp; ' + h(j.cutoff) + ' 截止' : ''}</p></div>
  <span class="plan-status ${j.when ? '' : 'danger'}" title="${h(j.note)}">${h(j.note)}</span>${ico('right', 16)}</button>`
       )
     })
     .join('') ||
   empty(
     'calendar',
     filter==='priority'?'这里暂时没有优先岗':filter==='hold'?'这里暂时没有需处理的记录':focusDay?'这天暂时没有排期':'当前列表为空',
     filter!=='all'&&selected.length?'可以切回全部查看其他申请。':focusDay?'重新选择日期，或回到全部队列。':'核对好的申请会在这里排队。',
     filter!=='all'&&selected.length?btn('plan-filter','查看全部','','sm','all'):focusDay ? btn('plan-day', '全部日期', '', 'sm', '') : btn('jobs', '查看岗位', 'jobs', 'sm', 'tasks'),
   )
 }</div>`
}

function windowFace(p, d) {
  const s = d.stats
  const next = /^(\d\d) 月 (\d\d) 日 (\d\d:\d\d)$/.exec(s.next || '')
  const running = s.next === '当前在窗口内'
  const time = running ? d.time : next?.[3]
  const when = running ? d.day.slice(5) : next ? next[1] + '-' + next[2] : ''
  const target = p.dates.find((x) => x.day.slice(5) === when)
  const hint = running ? '当前投递窗口' : '下一投递窗口'
  const date = running ? '今天' : next ? Number(next[1]) + ' 月 ' + Number(next[2]) + ' 日' : ''
  const detail =
    s.ready === '自动投递已开'
      ? '发送前将再次检查收件人、截止时间和重复记录。'
      : s.paused
        ? '已暂停投递，当前仅显示预演。'
        : '当前仅显示预演，邮件不会发出。'
  const dial = time
    ? `<div class="time-read"><span>${h(hint)}</span><strong class="num">${h(time)}</strong><span>${h(date)}${target ? ' · 周' + h(target.weekday) : ''} · 北京时间</span></div>${emblem('plan','plan-art',time)}`
    : `<div class="time-read"><span>${h(hint)}</span><h2>${h(s.next || '暂无可用窗口')}</h2></div>${emblem('plan','plan-art')}`
  return `<section class="card pad schedule-face">
 <button class="split clock-row" ${A(target ? 'roll-day' : 'settings-tab', target?.day || 'plan')} title="${target ? '查看这一天的排期' : '调整投递时段'}">${dial}</button>
 <p>${h(detail)}</p>
 <div class="cap-line"><i style="width:${Math.max(0, Math.min(100, 100 * (1 - s.left / Math.max(1, s.limit))))}%"></i></div>
 <div class="split"><small>今日剩余名额</small><strong class="num">${s.left} / ${s.limit}</strong></div>
 </section>`
}

function drawPlan(p) {
  const d = state.data,
    s = d.stats
  const first = p.jobs.find((j) => j.when)
  const timed = p.jobs.filter((j) => j.when)
  const firstDate = first?.when.slice(0, 10)
  const onFirst = timed.filter((j) => j.when.startsWith(firstDate)).length
  const later = timed.slice(onFirst)
  const last = timed.at(-1)?.when
  const eta = last ? `${dn(last)} ${last.slice(11, 16)}` : ''
  const hold = p.jobs.filter((j) => !j.when).length
  return `<section class="page frame">
 <div class="headbar">${heading('', '投递队列',badge(s.ready,s.ready==='自动投递已开'?'green':'amber',true),p.jobs.length ? p.jobs.length+' 份待发，优先 '+p.jobs.filter(j=>j.priority==='优先').length+' 份'+(hold?'，需处理 '+hold+' 份':'')+'。':'通过核对的申请会在这里预演。')}
 <div class="row">${btn('settings-tab', '时段与上限', 'tune', 'fine', 'plan') + btn('pause', s.paused ? '解除暂停' : '暂停投递', s.paused ? 'play' : 'pause', s.paused ? 'main' : 'fine') + btn('jobs', '核对岗位', 'edit', 'main', 'tasks')}</div></div>
 <div class="plan-layout"><div class="col">
 <section class="card pad" id="plan-days">${daystrip(p)}</section>
 <section class="card pad" id="plan-list">${details(p)}</section></div>
 <aside class="col">${windowFace(p, d)}
 <section class="card pad"><div class="split section-title"><h2>发信前</h2>${arrow('settings-tab', '检查设置', 'health', 'ext')}</div>
 <div class="checklist">${[
   [s.mail && s.verified, '163 收发登录', s.mail ? '测试登录' : '连接邮箱', 'account'],
   [s.history && !s.incomplete, '已发送历史', s.mail ? '检查回信' : '等待连接', 'account'],
   [s.valid >= d.day, '资料有效至 ' + s.valid, '更新', 'profile'],
   [s.sending && !s.paused, '定时投递', s.paused ? '已暂停' : '未开启', 'plan'],
 ]
   .map(
     ([ok, label, task, go]) =>
       `<button ${A('settings-tab', go)} class="split"><span class="row">${ico(ok ? 'circle' : 'clock', 17)}${h(label)}</span>${badge(ok ? '正常' : task, ok ? 'green' : 'amber')}</button>`,
   )
   .join('')}</div>
 ${hold ? `<button class="notice" ${A('plan-filter', 'all-hold')}>${ico('warn')}${hold} 份暂时无法排期，点击查看</button>` : ''}</section>
 <section class="card pad"><div class="section-title"><h2>每个投递日</h2></div>
 <div class="window-tags">${s.clock.map((t) => `<b>${h(t)}</b>`).join('')}</div>
  <p class="dim paragraph">窗口开放 ${p.length} 分钟，常驻约每分钟处理一份。${last && !later.length ? '可排的 ' + onFirst + ' 份预计 ' + eta + ' 投完。' : ''}</p>
  ${later.length ? `<button class="roll-plan" ${A('roll-day', later[0].when.slice(0, 10))}><span><b>${dn(firstDate)} 排 ${onFirst} 份，顺延 ${later.length} 份</b><small>从 ${dn(later[0].when)} 继续，预计 ${eta} 投完</small></span>${ico('right', 15)}</button>` : ''}
 ${arrow('jobs', '查看发送结果待核实的记录', '待核实', 'right')}
 </section></aside></div></section>`
}
export const plan = {
  capture() {
    return { filter, focusDay, offset }
  },
  enter(params) {
    filter = params.filter || 'all'
    focusDay = params.focusDay || ''
    offset = params.offset || 0
  },
  async paint(change) {
    const ticket = ++draw
    if (change) region().innerHTML = '<div class="opening">正在读取发送安排…</div>'
    const reply = await rpc('plan')
    if (state.page !== 'plan' || ticket !== draw) return
    model = reply
    const scroll = window.scrollY
    region().innerHTML = drawPlan(model)
    if (!change) window.scrollTo(0, scroll)
  },
}
function replan() {
  $('#plan-days').innerHTML = daystrip(model)
  $('#plan-list').innerHTML = details(model)
  revealRows($('#plan-list'))
}
let draft = null,
  doc = null,
  tab = 'brief',
  draftDay = '',
  original = '',
  handoverPending = false
function handoffChanged(){
  if(!$('#digest-state'))return
  const edited = draft !== original
  const changed = doc.short !== original
  const text = changed?'台账有更新，保留了你的文字。':edited?'已保留修改，可在本次打开期间继续编辑。':'可以直接改写，复制后在你们的聊天中转达。'
  $('#digest-state').textContent=text
  $('#digest-state').classList.toggle('important',changed)
  $('#digest-reset').hidden=!edited&&!changed
  $('#digest-reset').textContent=changed?'使用最新进度':'恢复原文'
  $('#digest-copy').disabled=!draft.trim()
}
function setHandoff(d,reset=false){
  if(reset||draftDay!==d.day||draft===original){
    draft=original=d.short
    draftDay=d.day
  }
  doc=d
}
function recapGrid(d){
  return miniGrid([['新增',d.new],['已发出',d.sent],['手投',d.hand],['邮件线索',d.fresh?d.alerts:'—']])
}
function questionList(gaps) {
  return `<section class="handoff-questions"><div class="relay-block"><small>只复制这段问题，岗位清单留在本机</small><p class="select">${h(gaps.question)}</p></div>
    <div class="split question-hint"><b>等待补充的申请</b><small class="dim">点岗位核对格式</small></div>
    <div class="pick-list">${gaps.items.map(item =>
      `<button ${A('handoff-fill',item.id)}><span class="dim num">#${item.id}</span><span class="fill ellipsis">${h(item.title)}</span>${badge(item.needs.join(' · '),'amber')}${ico('right',15)}</button>`
    ).join('')}</div></section>`
}
function brief() {
  if (!doc) return
  const d = doc
  const waiting = d.gaps?.items.length || 0
  if (tab === 'gaps' && !waiting) tab = 'brief'
  $('#digest-pane').innerHTML =
    tabs(
      [
        ['brief', '转给申请人'],
        ...(waiting ? [['gaps','待补资料 ' + waiting]] : []),
        ['audit', '已处理清单 ' + d.review],
        ['detail', '助理日报预览'],
      ],
      'digest-tab',
      tab,
    ) +
    (tab === 'gaps' ? questionList(d.gaps) : tab === 'brief'
      ? `<div class="split handoff-state"><small class="dim" id="digest-state" aria-live="polite"></small><button class="flat" id="digest-reset" ${A('digest-reset')}>恢复原文</button></div>
 <textarea id="handoff" spellcheck="false" class="digest-box" aria-label="转告申请人的文字">${h(draft)}</textarea>`
      : tab === 'detail'
        ? `<p class="section-hint dim">${state.data.stats.digest ? '每天 ' + h(state.data.stats.digest) + ' 起首次符合条件的巡检发送。' : '当前未开启定时日报。'}</p><p class="select mailview">${h(d.title + '\n\n' + d.detail)}</p>`
        : `<div class="pick-list">${d.items.map((j) => `<button ${A('handoff-job', j.id)}><div class="fill ellipsis">#${j.id}　${h(j.title)}</div>${badge(j.action, 'green')}${ico('right', 15)}</button>`).join('') || empty('list', '今天还没有核对记录', '每个岗位只列出当天最后一次核对结果。')}</div>`)
  $('#digest-copy').innerHTML=ico('copy')+(tab==='gaps'?'复制问题':'复制文字')
  $('#digest-copy').disabled=false
  if(tab==='brief')handoffChanged()
  $('#digest-copy').hidden = tab === 'audit'
  $('#digest-copy').style.display = tab === 'audit' ? 'none' : ''
}
export async function handoff() {
  if(handoverPending || top())return
  handoverPending=true
  let result
  try {
    if (state.page === 'review') await flush()
    result = await rpc('digest')
  } finally { handoverPending=false }
  if(top())return
  setHandoff(result)
  tab = 'brief'
  sheet({
    title: '今日交接',
    object:'handoff',
    size:'handoff-dialog',
    hint: '截至北京时间 ' + doc.day + ' ' + doc.time + '  ·  仅供复制，不会自动发送。',
    stay: true,
    content:
      '<div id="digest-grid">'+recapGrid(doc)+'</div><div id="digest-pane"></div>',
    footer:
      btn('digest-setting', '助理通知', 'gear') +
      '<i class="fill"></i>' +
      btn('sheet-close', '完成') +
      btn('copy-handoff', '复制文字', 'copy', 'main', null, 'id="digest-copy"'),
  })
  brief()
}
onInput.handoff = node => {
  draft=node.value
  handoffChanged()
}
async function confirmQuestions(layer) {
  const latest = await rpc('digest')
  if (layer !== top() || tab !== 'gaps') return false
  if (latest.day !== doc.day) {
    toast('日期已变更。请先保留所需文字，再重开今日交接。', true)
    return false
  }
  if (JSON.stringify(latest.gaps) === JSON.stringify(doc.gaps)) return true
  setHandoff(latest)
  $('#digest-grid').innerHTML = recapGrid(latest)
  $('.sheetheading p',layer.shade).textContent = '截至北京时间 ' + doc.day + ' ' + doc.time + '  ·  仅供复制，不会自动发送。'
  brief()
  toast(latest.gaps.items.length ? '待补资料有变化，请看过最新清单再继续。' : '当前没有可合并的资料问题。')
  return false
}
async function copyHandoff(){
  const layer=top()
  if(!layer?.shade.classList.contains('handoff-dialog')||tab==='audit')return
  if(tab==='gaps'){
    if(await confirmQuestions(layer)) return copy(doc.gaps.question, '已复制问题，请转给申请人确认')
    return
  }
  const savedTab=tab
  const latest=await rpc('digest')
  if(layer!==top()||savedTab!==tab)return
  if(latest.day!==doc.day){
    return toast('日期已变更。请先保留所需文字，再重开今日交接。',true)
  }
  if(tab==='brief'?latest.short!==doc.short:latest.detail!==doc.detail||latest.title!==doc.title){
    const area=$('#handoff')
    const y=area?.scrollTop||0
    setHandoff(latest)
    $('#digest-grid').innerHTML=recapGrid(latest)
    $('.sheetheading p',layer.shade).textContent='截至北京时间 '+doc.day+' '+doc.time+'  ·  仅供复制，不会自动发送。'
    brief()
    if($('#handoff'))$('#handoff').scrollTop=y
    return toast('台账刚有更新，请看过内容再复制。')
  }
  return copy(tab==='brief'?draft:doc.title+'\n\n'+doc.detail,tab==='brief'?'交接文字已复制，请在聊天中转达':'助理日报已复制')
}
actions({
  'queue-open': (raw)=>{
    const id=Number(raw)
    if(!model.jobs.some(j=>j.id===id))return toast('这份申请的排期已更新')
    const ids=model.jobs.filter(j=>(!focusDay||j.when.startsWith(focusDay))&&
      (filter==='all'||(filter==='priority'?j.priority==='优先':filter==='ok'?j.when:!j.when))).map(j=>j.id)
    if(!ids.includes(id))return toast('申请已不在当前视图，重新选择后再打开。')
    return jump('review',{id,ids,scope:'group',order:'keep',caption:filter==='priority'?'优先待发':'投递队列'})
  },
  'roll-day': (day) => {
    let n = model.dates.findIndex((d) => d.day === day)
    if (n >= 0 && n < 14) offset = n < 7 ? 0 : 7
    focusDay = day
    filter = 'all'
    replan()
    $('#plan-list').scrollIntoView({ block: 'nearest' })
  },
  'plan-day': (day) => {
    focusDay = focusDay === day ? '' : day
    filter = 'all'
    replan()
  },
  'plan-filter': (value) => {
    if(value==='all-hold'){focusDay='';value='hold'}
    filter = value
    replan()
  },
  week: (value) => {
    offset = Number(value)
    focusDay = ''
    filter = 'all'
    replan()
  },
  digest: handoff,
  'digest-tab': (k) => {
    if(tab===k)return
    tab = k
    brief()
    turnPanel($('#digest-pane').lastElementChild)
  },
  'copy-handoff': copyHandoff,
  'digest-reset': async ()=>{
    if(draft!==original && !(await check('恢复为交接原文','这会替换你改写的交接文字，岗位和投递记录不会受影响。','替换文字')))return
    setHandoff(doc,true)
    brief()
    $('#handoff')?.focus()
  },
  'handoff-fill': async raw => {
    const layer = top()
    if (!layer?.shade.classList.contains('handoff-dialog') || !(await confirmQuestions(layer))) return
    const id = Number(raw)
    const ids = doc.gaps.items.map(item => item.id)
    if (!ids.includes(id)) return
    close()
    return jump('review', {scope:'group', ids, caption:'资料核对', id, proof:true, order:'keep'})
  },
  'handoff-job': (id) => {
    close()
    return jump('review', { scope: '全部', id: Number(id) })
  },
  'digest-setting': () => {
    close()
    return jump('settings', { tab: 'friend' })
  },
})
