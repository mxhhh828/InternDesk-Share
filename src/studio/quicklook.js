import {
  state,
  h,
  ico,
  btn,
  iconbtn,
  badge,
  cx,
  A,
  arrow,
  select,
  $,
  $$,
  jump,
  toast,
  fail,
  rpc,
  actions,
  onKey,
  num,
  byId,
  refresh,
  act,
} from './ui.js'
import { sheet, top, close } from './layers.js'
import { kinds, statTag, stages, arrays, deadline } from './collection.js'

import { blocks, openUrl, currentNotice } from './review.js'
let context = null,
  tags = null
function tagFields() {
  const { data, value } = tags
  return `<div class="adjust-grid">
 ${['track', 'side', 'market', 'org']
   .map(
     (k) => `<label><strong>${kinds[k]}</strong>
 ${select(
   'class-' + k,
   data.choices[k].map((x) => [x, x]),
   value[k],
   kinds[k],
 )}<small>${h(data.base.why[k])}</small></label>`,
   )
   .join('')}
 </div>
 <div class="adjust-extra"><strong>覆盖行业</strong><div class="adjust-industries">
 ${data.choices.industry.map((name) => `<button ${A('class-industry', name)} aria-pressed="${value.industry.includes(name)}" class="${cx(value.industry.includes(name))}">${h(name)}</button>`).join('')}</div>
 <label><strong>工作地点</strong><input id="class-city" type="text" maxlength="156" autocomplete="off" value="${h(value.city.join('、'))}" placeholder="多个城市用顿号分隔"></label>
 <p class="dim">分类只用于整理。这里修改的城市不会写入申请材料，招聘偏好也保持原样。</p></div>`
}
function readTags() {
  if (!tags || !$('#class-city')) return
  for (const key of ['track', 'side', 'market', 'org']) tags.value[key] = $('#class-' + key).value
  const city = $('#class-city')
    .value.split(/[,，、;；|]/)
    .map((x) => x.trim())
    .filter(Boolean)
  tags.value.city = city.length ? city : ['未注明']
}
export async function correct(id) {
  const from = top()
  const data = await rpc('class-info', { id })
  if (from !== top() || (context && context.pending !== id)) return
  const r = (tags = { data, value: structuredClone(data.values) })
  r.box = sheet({
    object:'library',
    title: '分类依据与调整',
    hint: byId(id).role,
    stay: true,
    content: '<div id="adjust-fields">' + tagFields() + '</div>',
    footer:
      btn('class-auto', '恢复自动分类', 'undo', 'fine') +
      '<div class="fill"></div>' +
      btn('sheet-close', '取消') +
      btn('class-save', '保存分类', 'check', 'main'),
  })
  r.box.ok.then(() => {
    if (r === tags) tags = null
  })
}
async function saveTags() {
  const { data, box, value } = tags
  readTags()
  const fields = Object.fromEntries(Object.keys(data.dimensions).map((k) => [k, value[k]]))
  const changed = await rpc('class-edit', {
    id: data.id,
    version: data.version,
    revision: data.revision,
    values: fields,
  })
  box.done(true)
  await refresh()
  if (context?.item?.id === data.id) {
    Object.assign(context.item, changed.values, { corrected: changed.manual.length > 0 })
    paintPreview(context)
  }
  toast(changed.manual.length ? '分类已保存，投递状态保持原样' : '已恢复自动判断')
}
function chips(j) {
  return `<div class="quick-facets">${['track', 'side', 'market', 'org', 'industry', 'city']
    .flatMap((k, i) =>
      arrays(j[k])
        .filter((v) => v !== '未指定')
        .map(
          (v) =>
            `<button class="tag ${['violet', 'green', '', '', '', ''][i]}" ${A('lib-related', v)} data-key="${k}" title="按${h(kinds[k])}筛选，保留其他条件">${h(v)}</button>`,
        ),
    )
    .join('')}</div>`
}
function nextStep(r) {
  const id = r.id,
    j = r.item
  if (j.latest) return ['查看回信', 'mail', 'msg']
  if (j.applied || ['已投', '已手投'].includes(j.state)) return ['登记与查看进展', 'chart', 'result']
  if (j.state === '待发') return ['查看待发邮件', 'eye', 'review']
  if (j.state === '待核实') return ['核实发送记录', 'warn', 'review']
  if (j.stage === '需网申' && j.teaser && r.full?.source) return ['查看完整岗位', 'ext', 'origin']
  if (j.stage === '需网申') return ['打开网申助手', 'web', 'web']
  return ['进入核对', 'arrow', 'review']
}
function relatedRows(r) {
  const j = r.item
  const others = r.rows()
  const result = [
    ['同机构', 'company', j.company],
    ['同方向', 'track', j.track],
    ['同一市场', 'market', j.market],
  ]
    .filter(([, k, v]) => !['机构待确认', '待判断', '不适用'].includes(v))
    .map(([title, k, v]) => [title, k, v, others.filter((x) => x[k] === v).length])
    .filter((x) => x[3] > 1)
  if (!result.length) return ''
  return `<div class="related-shelf">${result
    .slice(0, 3)
    .map(
      ([title, k, v, n]) =>
        `<button ${A('lib-related', v)} data-key="${k}" title="当前范围内的${h(v)}岗位"><span>${title}</span><b class="num">${num(n)}</b>${ico('right', 14)}</button>`,
    )
    .join('')}</div>`
}
import {termFact} from './arrival.js'
function paintPreview(r, change = false) {
  if (r !== context || !r.full || !r.box.shade.isConnected) return
  const j = r.item,
    f = r.full,
    id = j.id,
    all = r.items.length,
    i = r.items.findIndex((x) => x.id === id)
  const [label, icon, action] = nextStep(r)
  const mark = state.starred.has(id)
  const ctl = r.box.shade
  const heading = $('.sheetheading h2', ctl)
  heading.setAttribute('aria-live', 'polite')
  heading.textContent = '岗位速览 · #' + id
  const body = $('.sheetbody', ctl)
  const offset = change ? 0 : body.scrollTop
  const opened = change || $('.peek-raw', body)?.open !== false
  const focus = document.activeElement
  const previous = ctl.contains(focus) ? focus.dataset.go : ''
  body.innerHTML = `<div class="quick-head"><div class="split"><div class="row">${statTag(j)}${j.priority ? badge('优先', 'green') : ''}<small class="dim">${h(j.channelName)}</small></div>
 <div class="row">${f.source ? arrow('lib-source', '查看原文', id, 'ext') : ''}${iconbtn('peek-star', mark ? '取消收藏' : '收藏这个岗位', 'star', cx(mark, 'saved') + ' star-opp', id)}</div></div>
 <h2 class="select">${h(j.role)}</h2>
 <div class="split"><p class="dim">${h(deadline(j))} · ${h(j.via)}${j.replied ? ' · ' + j.replied + ' 封回信' : ''}</p>${arrow('tags-edit', j.corrected ? '已校正' : '分类依据', id, 'tune')}</div>
 ${chips(j)}</div>
 ${termFact(f)}
 ${f.note ? `<div class="quick-note select">${h(f.note)}</div>` : ''}
 <div class="peek-status"><div class="dotbox ${stages[j.stage][1]}">${ico(stages[j.stage][0])}</div>
 <div class="fill"><b>${h(j.status || j.state)}</b><p>${h(j.stage === '已申请' || j.stage === '有进展' ? (j.replied ? '已关联 ' + j.replied + ' 封来信，可查看邮件或登记进度。' : '可直接安排跟进时间，后续回信会自动归入本条记录。') : f.warn || currentNotice(f,f.decision || f.hint,f.cache) || '请核对招聘内容')}</p></div>
 ${j.replied || ['已投', '已手投'].includes(j.state) ? arrow('peek-agenda', '跟进', id) : ''}</div>
 <details class="peek-raw" ${opened ? 'open' : ''}><summary>${j.teaser ? '已收录的招聘摘要' : '招聘原文'}</summary><div class="raw select">${blocks(f.raw, f)}</div></details>
 ${relatedRows(r)}`
  body.scrollTop = offset
  r.anchor()
  $('.sheetfooter', ctl).innerHTML = `<div class="row">
 ${iconbtn('peek-step', '上一个  ↑', 'up', 'bordered', '-1', i <= 0 ? 'disabled' : '')}
 <small class="dim num">${i + 1} / ${all}</small>
 ${iconbtn('peek-step', '下一个  ↓', 'down', 'bordered', '1', i + 1 >= all ? 'disabled' : '')}</div>
 <div class="fill"></div>
 ${['msg', 'result', 'web'].includes(action) ? btn('peek-continue', action === 'web' ? '核对材料' : '看邮件', '', '', 'review') : ''}
 ${btn('peek-continue', label, icon, 'main', action, 'title="Ctrl + Enter" aria-keyshortcuts="Control+Enter"')}`
  if (top() !== r.box) return
  const restore =
    !change &&
    previous &&
    $$('button[data-go]', ctl).find((el) => el.dataset.go === previous && el.dataset.v === focus.dataset.v)
  ;(restore || $('.sheetfooter .main', ctl)).focus({ preventScroll: true })
}
function busy(r, yes) {
  const root = r.box.shade
  root.setAttribute('aria-busy', String(yes))
  $('.sheetbody', root).inert = yes
  for (const button of $$('[data-go=peek-continue]', root)) button.disabled = yes
}
async function loadItem(r, id) {
  const j = r.items.find((x) => x.id === id)
  if (!j) return
  const token = ++r.seq
  r.pending = id
  busy(r, true)
  let f
  try {
    f = await rpc('job', { id })
  } catch (err) {
    if (context !== r || token !== r.seq) return
    r.pending = r.id
    busy(r, false)
    if (!r.full) r.box.done(null)
    else $('.sheetfooter .main', r.box.shade)?.focus({ preventScroll: true })
    throw err
  }
  if (context !== r || token !== r.seq) return
  busy(r, false)
  r.item = j
  r.full = f
  r.id = id
  r.change(id)
  paintPreview(r, true)
}
export async function peek(id, ops) {
  const box = sheet({
    object:'library',
    title: '岗位速览',
    hint: '按 ↑ ↓ 切换岗位',
    size: 'quicklook',
    content: '<section class="opening">正在打开…</section>',
    footer: '<span></span>',
  })
  const r = (context = { ...ops, id, box, seq: 0, pending: id })
  const bar = $('.sheetheading', box.shade)
  const caption = $('p', bar)
  const pane = $('.sheetbody', box.shade)
  caption.className = 'peek-caption'
  r.anchor = () => {
    const name = $('.quick-head h2', pane)
    const moved = !!name && name.getBoundingClientRect().bottom <= pane.getBoundingClientRect().top
    const label = moved && r.item ? r.item.role : '按 ↑ ↓ 切换岗位'
    if (caption.textContent !== label) {
      caption.textContent = label
      caption.title = label
      bar.classList.toggle('peek-scroll-title', moved)
    }
  }
  pane.addEventListener('scroll', r.anchor, {passive:true})
  box.ok.then(() => {
    if (context === r) context = null
  })
  await loadItem(r, id)
}
function step(by) {
  const r = context
  if (!r || top() !== r.box) return
  const i = r.items.findIndex((x) => x.id === r.pending)
  const next = r.items[i + Number(by)]
  if (next) return loadItem(r, next.id)
}
export function peekSource(id) {
  const r = context
  if (r?.full && r.id === +id && r.pending === r.id && r.box === top()) return openUrl(r.full.source, r.id)
}
async function advance(type) {
  const r = context
  if (!r?.full || r.pending !== r.id || top() !== r.box) return
  const id = r.id,
    j = r.item
  if (type === 'origin') return peekSource(id)
  r.box.done(true)
  if (type === 'msg') return jump('reply', { mail: j.latest, filter: '全部' })
  if (type === 'agenda') return jump('reply', { job: id, agenda: '进行中' })
  if (type === 'result') return act['result-detail'](id)
  await r.review(id)
  if (type === 'web' && state.page === 'review' && $('#mail-body')) await act['web-apply']()
}
actions({
  'class-auto': () => {
    tags.value = structuredClone(tags.data.base)
    $('#adjust-fields').innerHTML = tagFields()
  },
  'class-save': saveTags,
  'class-industry': (k, b) => {
    const old = tags.value.industry
    const choice =
      k === '未指定'
        ? ['未指定']
        : old.includes(k)
          ? old.filter((v) => v !== k)
          : [...old.filter((v) => v !== '未指定'), k]
    tags.value.industry = choice.length ? choice : ['未指定']
    for (const el of $$('.adjust-industries button')) {
      const on = tags.value.industry.includes(el.dataset.v)
      el.classList.toggle('active', on)
      el.setAttribute('aria-pressed', on)
    }
  },
  'peek-step': step,
  'peek-continue': advance,
  'peek-agenda': () => advance('agenda'),
  'peek-star': async (id) => {
    const r = context
    await act['lib-star'](id)
    if (r === context && r.pending === +id && r.id === +id) paintPreview(r)
  },
  'lib-related': (v, el) => {
    const r = context
    if (!r?.full || r.pending !== r.id || top() !== r.box) return
    r.box.done(true)
    return r.drill(el.dataset.key, v)
  },
})
onKey.unshift((e) => {
  if (!context || context.box !== top()) return false
  if (e.key === 'ArrowLeft' && e.altKey) {
    e.preventDefault()
    if (!e.repeat) close()
    return true
  }
  if (e.key === 'Enter' && (e.repeat || !context.full || context.pending !== context.id)) {
    e.preventDefault()
    return true
  }
  if (e.ctrlKey || e.metaKey || e.altKey || !['ArrowDown', 'ArrowUp'].includes(e.key)) return false
  e.preventDefault()
  step(e.key === 'ArrowDown' ? 1 : -1)?.catch(fail)
  return true
})
