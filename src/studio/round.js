import {
  state,
  hooks,
  jump,
  h,
  btn,
  iconbtn,
  ico,
  actions,
  num,
  toast,
  rpc,
  fail,
  set,
  tabs,
  $,
  A,
} from './ui.js'
import { sheet, top, close } from './layers.js'

export function pending(run, work = state.data.work) {
  if (!run?.ids) return []
  const valid = new Set(work.tasks)
  return run.ids.filter((i) => valid.has(i) && !run.passed[i])
}

export function createRun(ids, name) {
  const offer = new Set(state.data.work.tasks)
  const batch = Array.from(new Set(ids.filter((i) => offer.has(i)))).slice(0, 5000)
  return { ids: batch, passed: {}, at: batch[0], name: name.slice(0, 36), day: state.data.day }
}

// 内存中的锚点保留最后读到的岗位，即使本轮刚刚结束、持久进度已清空。
let recent = null
export const libraryPoint = () => recent
function position(run, id, start = false) {
  if (!run.library) {
    recent = null
    return
  }
  const active = id || (!start && recent?.active) || run.ids[0]
  recent = { ...run.library, active }
}
const returnAction = (run) =>
  run.library && !run.library.viaLibrary ? 'round-library' : 'return-from-review'

export function begin(run, fromLibrary = false) {
  const ids = pending(run)
  if (!ids.length) return toast('这组已没有待核对岗位')
  const round = structuredClone(run)
  const id = ids.includes(run.at) ? run.at : ids[0]
  if (round.library) round.library.viaLibrary = fromLibrary && state.page === 'library'
  position(round, id, true)
  return jump('review', {
    scope: 'round',
    order: 'keep',
    round,
    id,
  })
}

// 顺序和阅读位置只影响视图。业务状态始终由台账返回，来信和定时刷新可随时让已处理项离开队列。
let last = ''
export function checkpoint(run, id, force = false, undo = null) {
  if (!run || run.day !== state.data.day) return
  const ids = pending(run)
  run.at = ids.includes(id) ? id : ids[0] || 0
  position(run, run.at || id)
  const what = ids.length ? run : {}
  state.data.round = structuredClone(what)
  const identity = JSON.stringify(run)
  if (!force && identity === last) return
  last = identity
  const daily = new Set(state.data.work.revisit || [])
  for (const [key, action] of Object.entries(run.passed)) {
    if (['暂留', '跳过'].includes(action)) daily.add(+key)
    else daily.delete(+key)
  }
  if (undo) daily.delete(+undo)
  state.data.work.revisit = Array.from(daily)
  rpc('round', { run, undo }).catch((e) => {
    last = ''
    fail(e)
  })
}

export function recap(run) {
  const valid = new Set(state.data.work.tasks)
  const stats = new Map(),
    skipped = []
  for (const i of run.ids) {
    const mark = run.passed[i] || (!valid.has(i) ? '状态变化' : '')
    if (!mark) continue
    if (mark === '跳过' && valid.has(i)) skipped.push(i)
    stats.set(mark, (stats.get(mark) || 0) + 1)
  }
  return { stats, skipped }
}

const names = {
  待发: '加入待发',
  已手投: '已手投',
  忽略: '已忽略',
  暂留: '存为待核对',
  跳过: '本轮跳过',
  明天看: '明天看',
  备选: '转入备选',
  状态变化: '状态变化',
}

export function runBar(run, current) {
  const total = run.ids.length,
    left = pending(run).length,
    done = total - left
  const skipped = recap(run).skipped.length
  const back = iconbtn('return-from-review', left ? '保留进度，回到上一页' : '回到上一页', 'back', 'bordered')
  return `<div class="review-title round-head split">
   <div class="hgroup">${back}<desk-object class="review-art" kind="review" aria-hidden="true"></desk-object><h1>连续核对</h1><span class="round-crumb ellipsis" title="${h(run.name)}">${h(run.name)}</span></div>
   <div class="row">${left ? btn('round-skip', '本轮跳过', 'right', 'sm', null, 'title="保留草稿，本轮结束后可以重看  Alt + S" aria-keyshortcuts="Alt+S"' + (!current ? ' disabled' : '')) + btn(returnAction(run), run.library ? '暂停并返回岗位库' : '稍后继续', 'clock', 'sm fine', null, 'title="保留今天的核对进度和已改草稿"') : ''}</div>
   </div>
   <div class="round-trace row"><strong>本轮进度 <b class="num">${done}</b> / <span class="num">${total}</span></strong>
   <progress max="${total}" value="${done}" aria-label="本轮核对进度"></progress>
   <small aria-live="polite">${left ? '还剩 ' + num(left) + ' 个' + (skipped ? ' · 已跳过 ' + num(skipped) : '') : '已走完本轮'}</small>
   </div>`
}
export function finish(run) {
  const { stats, skipped } = recap(run)
  const ids = new Set(run.ids)
  const another = state.data.work.tasks.some((i) => !ids.has(i))
  const untouched = ['跳过', '暂留'].reduce((n, k) => n + (stats.get(k) || 0), 0)
  const note = untouched
    ? '跳过或暂存的 ' + untouched + ' 份仍留在原来的列表，随时可以接着处理。'
    : '本轮结束。新采集到的岗位会留在下一轮。'
  const saved = Object.keys(names)
    .filter((k) => stats.get(k))
    .map((k) => `<div><strong class="num">${num(stats.get(k))}</strong><span>${names[k]}</span></div>`)
    .join('')
  // 原来的编辑器已经离开页面，下一次 Tab 应进入本轮可选操作，避免回到全局导航。
  queueMicrotask(() => {
    if (state.page === 'review' && !top() && document.activeElement === document.body)
      $('.round-end h2')?.focus({ preventScroll: true })
  })
  return `<div class="round-end">
   <div class="round-sign">${ico('check', 30)}</div>
  <div class="round-crumb ellipsis">${h(run.name)}</div><h2 tabindex="-1">本轮核对结束</h2>
   <div class="round-counters">${saved}</div>
   <p>${note}${stats.has('待发') ? '加入待发的邮件仍按发送设置处理。' : ''}</p>
   <div class="row">
   ${btn(returnAction(run), run.library ? '返回岗位库' : '返回上一页', 'back', stats.has('待发') || skipped.length || another ? '' : 'main')}
   ${skipped.length ? btn('round-retry', '再看跳过的 ' + num(skipped.length) + ' 个', 'undo', stats.has('待发') ? '' : 'main') : ''}
   ${another ? btn('choose-round', '换一组继续', 'list', stats.has('待发') || skipped.length ? '' : 'main') : ''}
   ${stats.has('待发') ? btn('page', '查看投递安排', 'send', 'main', 'plan') : ''}</div>
  </div>`
}
actions({
  'round-library': () => (recent ? jump('library', { ...recent, fromRound: true }) : hooks.back()),
  'start-round': (target) => {
    if (target === 'resume') return begin(state.data.round)
    const w = state.data.work
    if (target === 'suggested') {
      const r = recommendation(w)
      if (!r) return toast('目前没有待核对的岗位')
      return begin(createRun(r.first.ids, (r.priority ? '优先岗 · ' : '') + r.first.label))
    }
    const soon = target === 'soon'
    const ids = soon ? set('临期勘误') : target === 'focus' ? w.focus : w.tasks
    return begin(createRun(ids, soon ? '临近截止' : target === 'focus' ? '优先岗位' : '全部待核对'))
  },
})

// 每个编号只在一个分组中出现。被搁置的岗位留在台账，次日重新恢复推荐。
const routes = [
  ['mail', '邮件申请', '核对收件人、时效和格式', 'mail', 'green'],
  ['web', '网申岗位', '完整 JD 已收录，去招聘原站提交', 'web', 'violet'],
  ['materials', '待补材料', '按 JD 补上成绩单、作品或其他材料', 'clip', 'amber'],
  ['info', '待补信息', '补齐个人字段、招聘主体或联系方式', 'edit', ''],
  ['listing', '公开线索', '回到原站看完整内容，可补录到原岗位', 'ext', ''],
  ['revisit', '今天再看', '本日跳过或暂存的申请', 'undo', ''],
]
let picker = null
function sections(w, priority) {
  const live = new Set(w.tasks)
  const focus = new Set(w.focus)
  const aside = new Set(w.revisit)
  return routes
    .map(([key, label, desc, icon, color]) => {
      const ids = (key === 'revisit' ? w.tasks : w.groups[key]).filter(
        (i) =>
          live.has(i) && (!priority || focus.has(i)) && (key === 'revisit' ? aside.has(i) : !aside.has(i)),
      )
      return { key, label, desc, icon, color, ids }
    })
    .filter((item) => item.ids.length)
}
export function recommendation(w) {
  if (!w.tasks.length) return null
  const focused = sections(w, true)
  const everything = sections(w, false)
  const first =
    focused.find((row) => !['revisit', 'listing', 'info'].includes(row.key)) ||
    everything.find((row) => !['revisit', 'listing', 'info'].includes(row.key)) ||
    focused.find((row) => row.key !== 'revisit') ||
    everything.find((row) => row.key !== 'revisit') ||
    everything[0]
  if (!first) return null
  const priority = focused.includes(first)
  const name = {
    mail: '邮件',
    materials: '材料',
    web: '网申',
    listing: '线索',
    info: '待补项',
    revisit: '待回看',
  }[first.key]
  const n = first.ids.length
  const message = {
    mail: '请核对收件人、标题和附件名，确认后加入待发。',
    materials: '按 JD 核对所需材料，缺少文件时可暂存。',
    web: '逐个打开原站，用已命名的 PDF 和个人资料完成网申。',
    listing: '部分来源只公开摘要，请先查看原站。',
    info: '这些岗位缺资料或需要确认招聘主体。',
    revisit: '今天跳过或暂存的申请，仍保留在原列表。',
  }
  let short = {
    mail: '核对 ',
    materials: '核对 ',
    web: '去处理 ',
    listing: '查看 ',
    info: '补全 ',
    revisit: '再看 ',
  }[first.key]
  let units = first.key === 'mail' ? ' 封' : ' 份'
  if (['listing', 'info', 'revisit'].includes(first.key)) units = ' 条'
  const kind = units + (priority ? '优先' : '') + name
  const caption = first.key === 'revisit' ? message.revisit : message[first.key]
  return {
    headline: [
      short,
      n,
      kind,
      caption,
      first.key === 'listing' ? '查看线索' : first.key === 'web' ? '开始网申' : '开始核对',
      'start-round',
      'suggested',
      '选择分组',
      'choose-round',
      null,
    ],
    first,
    priority,
  }
}
function paintPicker() {
  const ctx = picker
  if (!ctx?.box?.shade.isConnected) return
  const w = state.data.work
  const options = sections(w, ctx.priority)
  const visible = ctx.box.shade
  const chosen = ctx.count
  const ongoing = pending(state.data.round, w)
  const rows = options
    .map((r) => {
      const amount = chosen ? Math.min(r.ids.length, chosen) : r.ids.length
      return `<button class="round-group" ${A('pick-group', r.key)}>
      <span class="dotbox ${r.color}">${ico(r.icon, 19)}</span>
      <div class="fill"><strong>${h(r.label)}<span class="num">${num(r.ids.length)}</span></strong><p>${h(r.desc)}</p></div>
      <span class="round-quantity">本轮 ${amount} 个 ${ico('right', 16)}</span>
    </button>`
    })
    .join('')
  $('#round-picker', visible).innerHTML = `
    <div class="split"><h3>选择范围</h3>${tabs(
      [
        ['focus', '优先岗 ' + w.focus.length],
        ['all', '全部 ' + w.tasks.length],
      ],
      'pick-scope',
      ctx.priority ? 'focus' : 'all',
    )}</div>
    <div class="split"><h3>每轮上限</h3>${tabs(
      [
        [5, '5 个'],
        [10, '10 个'],
        [0, '整组'],
      ],
      'pick-size',
      ctx.count,
    )}</div>
    <div class="round-groups">${rows}</div>
    ${ongoing.length ? `<div class="round-ongoing split"><span>上轮还剩 ${ongoing.length} 个。新开一轮只替换进度，保留已改草稿。</span>${btn('pick-pause', '继续上轮', 'arrow', 'sm')}</div>` : ''}`
}
async function chooseRound() {
  if (picker) return
  const w = state.data.work
  const suggestion = recommendation(w)
  if (!suggestion) return toast('没有待处理岗位')
  const box = sheet({
    title: '这一轮先处理什么？',
    object: 'review',
    hint: '每个岗位只出现一次。组内按截止时间、草稿和投研偏好排序。',
    content: '<div id="round-picker"></div>',
    footer:
      btn('sheet-close', '返回', 'back', 'fine') +
      '<i class="fill"></i>' +
      btn('pick-list', '查看待核对列表', 'list'),
  })
  picker = { box, priority: suggestion.priority, count: 0 }
  paintPicker()
  await box.ok
  if (picker?.box === box) picker = null
}
actions({
  'choose-round': chooseRound,
  'pick-size': (n) => {
    if (picker) {
      picker.count = Number(n)
      paintPicker()
    }
  },
  'pick-scope': (v) => {
    if (!picker) return
    if (v === 'focus' && !state.data.work.focus.length) return toast('目前没有待核对的优先岗位')
    picker.priority = v === 'focus'
    paintPicker()
  },
  'pick-pause': () => {
    if (top() === picker?.box) {
      close()
      return begin(state.data.round)
    }
  },
  'pick-list': () => {
    if (top() === picker?.box) {
      close()
      return jump('review', { scope: 'tasks' })
    }
  },
  'pick-group': (v) => {
    if (!picker || top() !== picker.box) return
    const group = sections(state.data.work, picker.priority).find((r) => r.key === v)
    if (!group) {
      paintPicker()
      return toast('这组岗位有更新，请重新选择')
    }
    const list = group.ids.slice(0, picker.count || group.ids.length)
    const name = (picker.priority ? '优先岗 · ' : '') + group.label
    close()
    return begin(createRun(list, name))
  },
})
