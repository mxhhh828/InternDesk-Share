import {
  state,
  h,
  ico,
  btn,
  iconbtn,
  cx,
  A,
  empty,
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
  onChange,
  onInput,
  num,
  region,
  refresh,
  act,
} from './ui.js'
import { sheet, top, check, close } from './layers.js'
import {
  base,
  normalize,
  scopes,
  modes,
  arrays,
  kinds,
  filtered,
  visibleItems,
  simple,
  joinRows,
  groupBy,
  groupRail,
  groupQuery,
  workStages,
  valueName,
  cards,
  list,
  board,
  calendar,
  dayJobs,
  laneJobs,
  stageFilters,
  nextMonth,
} from './collection.js'
import { mountSculptures } from './glyphs.js'
import { peek, peekSource, correct } from './quicklook.js'
import { begin, createRun, libraryPoint, pending } from './round.js'
const choices = { cards, list, board, calendar }
const ordering = [
  ['rec', '推荐顺序'],
  ['new', '最新入库'],
  ['due', '最早截止'],
  ['org', '机构名称'],
  ['type', '机构类型'],
  ['role', '岗位名称'],
  ['stage', '当前进度'],
]
let b = null,
  q = base(),
  rows = [],
  found = [],
  turn = 0,
  initialized = false,
  enterTo = null,
  reviewEntry = '',
  searchTimer = 0,
  filterForm = null
const allWork = (k, v) =>
  k === 'stage' && v.length === workStages.length && workStages.every((s) => v.includes(s))
const segments = () => Object.entries(q.filters).reduce((n, [k, v]) => n + (allWork(k, v) ? 1 : v.length), 0)
const orderedFilters = () =>
  Object.keys(kinds)
    .filter((k) => q.filters[k]?.length)
    .map((k) => [k, q.filters[k]])
function sortChoices() {
  if (!q.sort.startsWith('-')) return ordering
  const original = ordering.find(([key]) => key === q.sort.slice(1))
  const label = q.sort === '-new' ? '最早入库' : q.sort === '-due' ? '最晚截止' : original[1] + ' ↓'
  return [...ordering, [q.sort, label]]
}
const isChanged = () => segments() || q.scope !== 'all' || q.q.trim() || q.matches
// 当日重启时保留自由搜索命中的岗位编号。不会把搜索词写入轮次或视图名称。
function within(view) {
  if (!view.matches) return rows
  const ids = new Set(view.matches)
  return rows.filter((j) => ids.has(j.id))
}
const named = () => b.saved.find((s) => s.id === q.saved)
// WebView 在往返主程序时可能调整对象键序，筛选条件的先后也不改变结果。
function fingerprint(view) {
  const data = simple(view)
  const fields = Object.entries(data.filters).sort(([a], [b]) => a.localeCompare(b))
  return JSON.stringify({ ...data, filters: fields.map(([k, values]) => [k, values.sort()]) })
}
const frozen = () => !q.matches && !!named() && fingerprint(named().query) === fingerprint(q)
function updateSaved(saved) {
  b.saved = saved
  state.data.pinned = saved.filter((v) => v.pinned).length
}
const titleFor = () => named()?.name || ''
const active = () => state.page === 'library' && $('#lib-app')
const forward = (params, step = true) => jump('library', { ...params, keepStep: step })
function modesRail() {
  const slot = modes.findIndex(([key]) => key === q.mode)
  const options = modes
    .map(
      ([k, title, name]) =>
        `<button class="${cx(q.mode === k)}" aria-pressed="${q.mode === k}" ${A('lib-mode', k)} title="${title}视图">${ico(name, 15)}<span>${title}</span></button>`,
    )
    .join('')
  return `<div class="tile-rail" role="group" aria-label="视图切换" style="--views:${modes.length};--slot:${slot}">${options}</div>`
}
function syncMode() {
  const rail = $('#lib-views .tile-rail')
  for (const [i, button] of $$('button', rail).entries()) {
    const selected = button.dataset.v === q.mode
    button.classList.toggle('active', selected)
    button.setAttribute('aria-pressed', String(selected))
    if (selected) rail.style.setProperty('--slot', i)
  }
}
function scopeRail() {
  const title = scopes.find(([key]) => key === q.scope)?.[1]
  const compact = q.mode === 'cards'
  const choices = scopes
    .map(([key, label]) => {
      const pressed = q.scope === key
      return `<button ${A('lib-scope', key)} class="${cx(pressed)}" aria-pressed="${pressed}">${h(label)}${compact ? `<span class="lib-scope-count num"></span>` : ''}</button>`
    })
    .join('')
  const content = `<div class="lib-scopes" role="group" aria-label="岗位范围">${choices}</div>`
  if (!compact) return content
  return `<details id="lib-scope-menu" class="${cx(q.scope !== 'all')}">
    <summary title="切换岗位范围">${h(q.scope === 'all' ? '全部岗位' : title)}${ico('down', 14)}</summary>
    ${content}</details>`
}
function rail() {
  const cards = q.mode === 'cards'
  const n = segments()-(state.data.arrival?.active&&q.filters.arrivalWindow?.length===1?1:0)
  return `<div class="split lib-rail">
    ${cards ? groupRail(q.group) : scopeRail()}
    <div class="row lib-actions">
      <div class="lib-search"><label for="lib-search">${ico('search', 16)}</label><input type="search" autocomplete="off" id="lib-search" maxlength="120" aria-label="搜索岗位库" title="例如 行研 上海 券商，也可以输入 #编号。按回车定位结果。" placeholder="岗位、机构、城市" value="${h(q.q)}"><kbd>/</kbd>${iconbtn('lib-search-clear', '清除搜索词', 'close')}</div>
      ${cards ? scopeRail() : ''}
      ${btn('lib-filter', '筛选' + (n ? ' · ' + n : ''), 'tune', n ? 'filter-on' : '')}
      ${q.mode === 'list' ? select('lib-sortby', sortChoices(), q.sort, '排列顺序') : ''}
      ${iconbtn('lib-save', frozen() ? '管理常用视图' : '保存当前视图', 'pin', cx(frozen(), 'bookmarked'))}
    </div></div>`
}
function toolbar() {
  const tips = orderedFilters().filter(([k,v])=>k!=='arrivalWindow'||v.length!==1||!state.data.arrival?.active).flatMap(([k, values]) =>
    allWork(k, values)
      ? `<button class="lib-chip" ${A('lib-unset', 'stage')} data-index="-1" title="资料核对、网申和需核实">待处理${ico('close', 12)}</button>`
      : values.map(
          (v, i) =>
            `<button class="lib-chip" ${A('lib-unset', k)} data-index="${i}" aria-label="${h('移除' + kinds[k] + valueName(k, v))}" title="${h(kinds[k] + ' · ' + valueName(k, v))}"><span class="ellipsis">${h(valueName(k, v))}</span>${ico('close', 12)}</button>`,
        ),
  )
  if (q.matches)
    tips.unshift(
      `<button class="lib-chip" ${A('lib-unset', 'matches')} title="仅保留当时命中的岗位编号。点击移除此限制">上轮搜索结果${ico('close', 12)}</button>`,
    )
  const resetCount = tips.length + !!q.q.trim() + (q.scope !== 'all')
  const clear = resetCount > 1 ? arrow('lib-reset', '清空条件', null, 'undo') : ''
  const scroll =
    q.mode === 'board'
      ? `<div class="row lib-scroll">${iconbtn('lib-scroll', '上一列', 'left', 'bordered', -1) + iconbtn('lib-scroll', '下一列', 'right', 'bordered', 1)}</div>`
      : ''
  if (!tips.length && !clear && !scroll) return ''
  return `<div class="lib-tokens split">
    <div class="row active-filters">${tips.slice(0, 4).join('')}${tips.length > 4 ? btn('lib-filter', '+' + (tips.length - 4), '', 'sm') : ''}${clear}</div>
    ${scroll}</div>`
}
function headerActions() {
  const plan = batchPlan()
  const amount = plan.ids.length
  const run = (plan.run || q.mode !== 'cards' || isChanged() || $('#library-body .library-table')) && amount
  const action = run
    ? btn(
        'lib-review-all',
        plan.label + ' · ' + num(Math.min(5000, amount)),
        'arrow',
        'main',
        null,
        `title="${h(plan.tip)}"`,
      )
    : ''
  return (
    btn('lib-saved', '常用视图', 'folder', 'fine', null, 'title="常用视图"') +
    btn('add', '补充 JD', 'plus', run ? 'fine' : 'main', null, 'title="补充 JD"') +
    action
  )
}
const visibleSaved = () =>
  titleFor()
    ? `<div class="lib-name row" title="${h(titleFor())} · ${num(found.length)} 个岗位"><span class="ellipsis">${h(titleFor())}</span><span class="num">${num(found.length)}</span>${frozen() ? '' : '<small>已调整</small>'}${iconbtn('lib-reset', '退出当前视图', 'close')}</div>`
    : `<div class="meta" aria-live="polite">${num(found.length)} 个岗位</div>`
import {termRail,arrivalFilter} from './arrival.js'
function frame() {
  return `<section class="page frame library" id="lib-app">
    <div class="headbar">
      <div class="heading">
        ${enterTo?.keepStep ? iconbtn('previous-view', '返回上一步', 'back', 'bordered') : ''}
        <desk-object kind="library" class="library-art" aria-hidden="true"></desk-object><h1>岗位库</h1><div id="lib-name">${visibleSaved()}</div>
        <div id="lib-views">${modesRail()}</div></div>
      <div id="lib-header-actions" class="row"></div></div>
    <div id="lib-time"></div>
    <div id="lib-tools">${rail()}</div>
    <section id="lib-tokenbar"></section>
    <section id="library-body"></section>
    </section>`
}
function neighbors(items, id) {
  const index = items.findIndex((j) => j.id === id)
  return { index, nearby: index < 0 ? [] : [items[index + 1]?.id, items[index - 1]?.id].filter(Boolean) }
}
function keep() {
  const button = document.activeElement?.closest('#lib-app button[data-go]')
  const anchor = Number(button?.closest('[data-lib-id]')?.dataset.libId) || q.active
  return {
    x: $('#l-kanban')?.scrollLeft || 0,
    calendar: $('.cal-body')?.scrollTop || 0,
    lanes: $$('.kan-lane').map((el) => [el.dataset.key, el.scrollTop]),
    focus: $('#lib-search') === document.activeElement,
    caret: $('#lib-search')?.selectionStart || 0,
    end: $('#lib-search')?.selectionEnd || 0,
    direction: $('#lib-search')?.selectionDirection,
    button: button ? { ...button.dataset } : null,
    ...neighbors(anchor ? groupRows(anchor) : [], anchor),
  }
}
function selectJob(id) {
  q.active = id
  for (const row of $$('#library-body [data-lib-id].active')) {
    if (Number(row.dataset.libId) !== id) row.classList.remove('active')
  }
  if (id) for (const row of $$(`#library-body [data-lib-id="${id}"]`)) row.classList.add('active')
}
function showRow(node) {
  if (!node) return
  if (node.dataset.go === 'lib-peek') selectJob(Number(node.dataset.v))
  node.focus({ preventScroll: true })
  ;(node.closest('[data-lib-id],.book-item') || node).scrollIntoView({ block: 'nearest', inline: 'nearest' })
}
function focusJob(id, pos) {
  if (!active() || top()) return
  const button = id ? $(`#library-body [data-go=lib-peek][data-v="${id}"]`) : null
  if (button) return showRow(button)
  if (q.mode === 'cards' && id) {
    const job = found.find((j) => j.id === id)
    const group =
      job &&
      $$('#library-body [data-go=lib-explore]').find(
        (el) => !el.dataset.part && arrays(job[q.group]).includes(el.dataset.v),
      )
    if (group) return showRow(group)
  }
  // 当前岗位被移出待办或收藏时，优先选同一列、同一天的相邻岗位。
  for (const next of pos?.nearby || []) {
    const adjacent = $(`#library-body [data-go=lib-peek][data-v="${next}"]`)
    if (adjacent) return showRow(adjacent)
  }
  const available = $$('#library-body [data-go=lib-peek]')
  const index = pos?.index ?? -1
  const sibling = index >= 0 ? available[Math.min(index, available.length - 1)] : null
  if (sibling) return showRow(sibling)
  const fallback = $('#library-body [data-go=lib-reset], #library-body .l-day.active')
  if (fallback) showRow(fallback)
}
function restore(x) {
  if (!x) return
  const bar = $('#l-kanban')
  const detail = $('.cal-body')
  if (detail) detail.scrollTop = x.calendar || 0
  if (bar) {
    bar.scrollLeft = x.x || 0
    for (const lane of $$('.kan-lane')) {
      const value = (x.lanes || []).find(([key]) => key === lane.dataset.key)
      if (value) lane.scrollTop = value[1]
    }
  }
  if (x.focus && $('#lib-search') && !top()) {
    const el = $('#lib-search')
    el.focus({ preventScroll: true })
    el.setSelectionRange(x.caret, x.end ?? x.caret, x.direction)
  } else if (x.button && !top()) {
    const target = $$('#lib-app button[data-go]').find((el) =>
      Object.entries(x.button).every(([k, v]) => el.dataset[k] === v),
    )
    if (target) target.focus({ preventScroll: true })
    else if (x.index >= 0) focusJob(0, x)
  }
}
function draw({ first = false, tools = false, pos = null } = {}) {
  if (state.page !== 'library') return
  clearTimeout(searchTimer)
  searchTimer = 0
  const initial = first || !active()
  const source = within(q)
  found = visibleItems(source, q)
  if (q.active && found.length > q.limit) {
    const index = groupRows(q.active).findIndex((j) => j.id === q.active)
    if (index >= q.limit) q.limit = Math.ceil((index + 1) / 85) * 85
  }
  if (initial) region().innerHTML = frame()
  else if (tools) {
    syncMode()
    $('#lib-tools').innerHTML = rail()
  }
  $('#lib-time').innerHTML=termRail(q)
  $('#lib-name').innerHTML = visibleSaved()
  const pin = $('[data-go=lib-save]')
  pin.classList.toggle('bookmarked', frozen())
  pin.disabled = !!q.matches
  pin.title = q.matches ? '移除「上轮搜索结果」后可保存动态视图' : frozen() ? '管理常用视图' : '保存当前视图'
  pin.setAttribute('aria-label', pin.title)
  for (const el of $$('.lib-scope-count')) {
    const key = el.closest('[data-go=lib-scope]').dataset.v
    el.textContent = num(key === q.scope ? found.length : filtered(source, { ...q, scope: key }).length)
  }
  const container = $('#library-body')
  container.inert = false
  container.removeAttribute('aria-busy')
  container.innerHTML = found.length
    ? choices[q.mode](b, q, found)
    : empty(
        'search',
        rows.length ? '没有符合条件的岗位' : '先收集一批岗位',
        rows.length ? '可以去掉一个筛选条件，或扩大搜索范围。' : '官网采集和手动补充的 JD 都会在这里分组。',
        rows.length
          ? btn('lib-reset', '清空条件', 'undo')
          : `<div class="row">${btn('page', '查看渠道', 'web', '', 'source') + btn('add', '补充 JD', 'plus', 'main')}</div>`,
      )
  $('#lib-tokenbar').innerHTML = toolbar()
  $('#lib-header-actions').innerHTML = headerActions()
  if (q.mode === 'cards') mountSculptures(container)
  if (q.mode === 'board') {
    const scroller = $('#l-kanban')
    scroller?.addEventListener(
      'wheel',
      (e) => {
        if (
          !e.shiftKey &&
          !e.deltaX &&
          !e.target.closest('.kan-lane') &&
          scroller.scrollWidth > scroller.clientWidth
        ) {
          scroller.scrollLeft += e.deltaY
          e.preventDefault()
        }
      },
      { passive: false },
    )
  }
  restore(pos)
}
function modify(opts = {}, reset = true) {
  clearTimeout(searchTimer)
  searchTimer = 0
  const trigger = document.activeElement
  const go = trigger?.dataset.go
  const value = trigger?.dataset.v
  if (reset) Object.assign(q, { limit: 85, date: '', active: 0 })
  const switching = (opts.mode && opts.mode !== q.mode) || (opts.group && opts.group !== q.group)
  Object.assign(q, opts)
  draw({ tools: true })
  if (switching) for (const child of $('#library-body').children) child.classList.add('enter-library')
  if (top()) return
  if (go === 'lib-unset' || go === 'lib-reset') {
    const next = go === 'lib-unset' ? $('[data-go=lib-unset]') : null
    ;(next || $('#lib-search')).focus({ preventScroll: true })
  }
  if (trigger?.id === 'lib-sortby') $('#lib-sortby')?.focus({ preventScroll: true })
  if (['lib-mode', 'lib-group', 'lib-scope', 'lib-sort', 'lib-filter', 'lib-more-groups'].includes(go)) {
    const target =
      go === 'lib-scope' && q.mode === 'cards'
        ? $('#lib-scope-menu summary')
        : $$('#lib-app [data-go]').find((el) => el.dataset.go === go && el.dataset.v === value)
    target?.focus({ preventScroll: true })
  }
}
function mode(which) {
  if (which === q.mode) return
  modify({ mode: which }, false)
  rpc('view-pref', { mode: q.mode, group: q.group }).catch(fail)
}
function group(k) {
  if (k === q.group) return
  modify({ group: k })
  rpc('view-pref', { mode: q.mode, group: q.group }).catch(fail)
}
function moreGroups() {
  const others = ['industry', 'city', 'company', 'channel']
  sheet({
    object:'library',
    title: '选择分组方式',
    hint: '覆盖行业和工作地点允许一份岗位出现在多组。',
    size: 'narrow',
    content: `<div class="compact-links">${others.map((k, i) => `<button ${A('lib-subgroup', k)}>${ico(['globe', 'location', 'company', 'web'][i])}${kinds[k]}${ico(q.group === k ? 'check' : 'right')}</button>`).join('')}</div>`,
  })
}
async function load(change = false) {
  const idx = ++turn
  const resp = await rpc('library')
  if (idx !== turn || state.page !== 'library') return
  const pos = change ? enterTo?.pos : keep(),
    scroll = window.scrollY
  b = resp
  rows = joinRows(b.rows)
  let anchor = 0
  if (change) {
    const p = enterTo || {}
    const run = state.data.round
    const item = b.saved.find((s) => s.id === Number(p.viewId))
    if (item) q = normalize({ ...item.query, saved: item.id })
    else if (p.replay || p.filters) q = normalize(p)
    else if (state.data.arrival?.active&&!p.viewId&&!p.fromRound&&p.from!=='review') q=normalize({mode:p.mode||'list',group:p.group||b.group,filters:arrivalFilter()})
    else if (!initialized && !p.mode && !p.viewId && run?.library)
      q = normalize({ ...run.library, active: run.at })
    else if (!initialized) q = normalize({ mode: p.mode || b.mode, group: p.group || b.group })
    else if (p.mode) q = normalize({ ...q, mode: p.mode })
    if (p.from === 'review' || p.fromRound || !initialized) anchor = q.active
    reviewEntry = ''
    initialized = true
  }
  draw({ first: change, pos })
  if (!change) window.scrollTo(0, scroll)
  if (anchor)
    requestAnimationFrame(() => {
      if (idx === turn && q.active === anchor) focusJob(anchor, pos)
    })
}
export const library = {
  enter(p) {
    const single = p.reviewEntry === 'single'
    const anchor = single ? p.reviewAnchor : p.reviewEntry === 'round' && libraryPoint()?.active
    if (p.replay && p.from === 'review' && Number.isSafeInteger(anchor) && anchor > 0) {
      // 单条核对里也能连续翻页。只在旧范围确实包含该岗位时更新返回位置。
      const place = neighbors(groupRows(single ? p.active : anchor), anchor)
      if (place.index >= 0) {
        enterTo = { ...p, active: anchor, pos: { ...p.pos, ...place, button: null, focus: false } }
        return
      }
    }
    enterTo = p
  },
  paint: load,
  capture() {
    return {
      ...q,
      filters: structuredClone(q.filters),
      reviewEntry,
      keepStep: enterTo?.keepStep,
      pos: keep(),
    }
  },
  leaving() {
    turn++
    clearTimeout(searchTimer)
    searchTimer = 0
    return true
  },
}

const options = (k) => {
  if (k === 'stage') return b.stages
  if (k === 'window') return ['今天', '近 7 天', '近 30 天', '更早']
  if (k === 'company') return []
  return b.choices[k] || []
}
function drawFilters() {
  const { draft } = filterForm
  const source = within(draft)
  const choices = [
    'arrivalType',
    ...(state.data.arrival?.active?['arrivalWindow']:[]),
    'track',
    'side',
    'market',
    'org',
    'industry',
    'city',
    'via',
    'stage',
    'level',
    'channel',
    'company',
    'window',
  ]
  const dest = $('#filter-fields')
  const focused = dest.contains(document.activeElement) ? document.activeElement.dataset : null
  const expanded = focused?.go === 'facet-more'
  const previous = expanded
    ? $$('[data-go=facet]', dest).filter((node) => node.dataset.key === focused.v).length
    : 0
  const body = choices
    .map((k, i) => {
      const sub = filtered(source, draft, k)
      const counts = new Map(groupBy(sub, k, options(k)).map(([k, r]) => [k, r.length]))
      const active = draft.filters[k] || []
      const order = Array.from(
        new Set([
          ...groupBy(source, k, options(k))
            .map(([x]) => x)
            .filter((v) => counts.has(v)),
          ...active,
        ]),
      )
      const limit = filterForm.show.has(k) ? Infinity : k === 'track' ? 18 : 9
      const values = order.filter((v, i) => i < limit || active.includes(v))
      if (!order.length) return ''
      return `<div class="facet-line"><strong>${kinds[k]}</strong><div>
   ${values
     .map((v) => {
       const yes = active.includes(v),
         n = counts.get(v) || 0
       return `<button data-key="${k}" ${A('facet', v)} class="${cx(yes)}" aria-pressed="${yes}" ${!yes && !n ? 'disabled' : ''} title="${h(valueName(k, v))}"><span class="ellipsis">${h(valueName(k, v))}</span><b class="num">${n}</b></button>`
     })
     .join('')}
   ${values.length < order.length ? arrow('facet-more', '另 ' + (order.length - values.length) + ' 项', k, 'down') : ''}
  </div></div>`
    })
    .join('')
  const scope = scopes.find(([k]) => k === draft.scope)?.[1]
  const chips = [
    ['scope', draft.scope !== 'all' ? scope : ''],
    ['matches', draft.matches ? '上轮搜索结果' : ''],
    ['q', draft.q.trim()],
  ].filter(([, v]) => v)
  const context = chips.length
    ? `<div class="facet-line"><strong>当前范围</strong><div>${chips.map(([k, v]) => `<button title="移除${h(v)}" class="active" ${A('facet-drop', k)}><span class="ellipsis">${h(v)}</span>${ico('close', 13)}</button>`).join('')}</div></div>`
    : ''
  dest.innerHTML = context + body
  const n = filtered(source, draft).length
  const next = $('[data-go=facet-ready]', filterForm.box.shade)
  next.innerHTML = '查看 ' + num(n) + ' 个岗位 ' + ico('arrow')
  next.setAttribute('aria-live', 'polite')
  next.disabled = !n
  if (expanded) {
    const target = $$('[data-go=facet]', dest).filter((node) => node.dataset.key === focused.v)[previous]
    ;(target || next).focus({ preventScroll: true })
    target?.scrollIntoView({ block: 'nearest' })
  } else if (focused?.go === 'facet-drop')
    ($('[data-go=facet-drop]', dest) || $('[data-go=facet]:enabled', dest) || next).focus({
      preventScroll: true,
    })
}
function filters() {
  flushSearch()
  const box = sheet({
    object:'library',
    title: '筛选岗位',
    hint: '同一行可以多选，不同行同时生效。只显示仍有岗位的选项和已选条件。',
    size: 'wide',
    content: '<div id="filter-fields"></div>',
    footer:
      btn('facet-empty', '清空筛选', 'undo', 'fine') +
      '<div class="fill"></div>' +
      btn('sheet-close', '取消') +
      btn('facet-ready', '确认', 'arrow', 'main'),
  })
  filterForm = { box, draft: { ...simple(q), matches: q.matches }, show: new Set() }
  drawFilters()
  box.ok.then(() => {
    if (filterForm?.box === box) filterForm = null
  })
}
function flip(out, k, v) {
  const prev = out.filters[k] || []
  const next = prev.includes(v) ? prev.filter((x) => x !== v) : [...prev, v]
  if (next.length) out.filters[k] = next
  else delete out.filters[k]
}
function selectedSet(privateSearch = false) {
  const scope = q.scope !== 'all' ? scopes.find(([key]) => key === q.scope)?.[1] : ''
  const filters = orderedFilters().flatMap(([key, values]) =>
    allWork(key, values)
      ? '待处理'
      : privateSearch && key === 'channel'
        ? '指定渠道'
        : values.map((v) => valueName(key, v)),
  )
  const text = q.matches || (privateSearch && q.q.trim()) ? '搜索结果' : q.q.trim()
  return [text, scope, ...filters].filter(Boolean).join('、') || '全部'
}
function saveView() {
  if (frozen()) {
    savedPanel()
    return
  }
  const title = (titleFor() || selectedSet()).slice(0, 22)
  const allow = b.saved.filter((v) => v.pinned).length < 3
  sheet({
    object:'library',
    title: '保存这组岗位',
    hint: '保存视图、排序和筛选条件，新入库的岗位会自动归入。',
    size: 'narrow',
    stay: true,
    content: `<div class="rule-editor"><label>视图名称<input type="text" autocomplete="off" maxlength="22" value="${h(title)}" id="lib-save-name"></label></div>
  <div class="lib-save-details"><span>${h(modes.find(([id]) => id === q.mode)[1])} · ${num(found.length)} 个岗位</span><p>${h(selectedSet())}</p></div>
  ${allow ? '<label class="row lib-save-pin"><input type="checkbox" id="pin-active" checked>' + (named() ? '另存时固定到工作台' : '固定到工作台') + '</label>' : '<p class="dim">工作台已有三个常用视图，也可在常用视图中替换。</p>'}`,
    footer:
      btn('sheet-close', '取消') +
      (named() ? btn('lib-write', '更新这组', '', '', named().id) : '') +
      btn('lib-write', named() ? '另存一组' : '保存视图', 'check', 'main', 'new'),
  })
  $('#lib-save-name').select()
}
async function storeView(v) {
  const box = top(),
    id = v === 'new' ? 0 : Number(v),
    entry = b.saved.find((s) => s.id === id)
  const data = await rpc('view-save', {
    name: $('#lib-save-name').value.trim(),
    id,
    query: simple(q),
    version: entry?.version,
    pinned: !!$('#pin-active')?.checked,
  })
  box.done(true)
  updateSaved(data.saved)
  q.saved = data.id
  draw({ tools: true })
  toast(data.saved.find((s) => s.id === q.saved)?.pinned ? '已固定到工作台' : '常用视图已保存')
}
function displaySaved() {
  const node = $('#lib-collections')
  if (!node) return
  node.innerHTML =
    b.saved
      .map((s) => {
        const cfg = s.query,
          group = filtered(rows, cfg)
        const title = modes.find((m) => m[0] === cfg.mode)[1]
        const today = group.filter((j) => j.arrived === state.data.day).length
        return `<div class="lib-saved-line row"><button class="lib-saved-open fill" ${A('lib-view', s.id)}>
    <div class="dotbox ${s.pinned ? 'green' : ''}">${ico(modes.find((m) => m[0] === cfg.mode)[2], 20)}</div>
    <div class="fill"><b class="ellipsis">${h(s.name)}</b><p>${title} · ${num(group.length)} 个岗位 · 今日 +${today}</p></div>
   </button>${iconbtn('lib-pin', s.pinned ? '从工作台取消固定' : '固定到工作台', 'pin', s.pinned ? 'bookmarked' : '', s.id) + iconbtn('lib-remove', '删除视图', 'close', '', s.id)}</div>`
      })
      .join('') || empty('pin', '还没有保存视图', '选好常用条件，保存后可以从工作台直接进入。')
}
function savedPanel() {
  sheet({
    object:'library',
    title: '常用视图',
    hint: '最多固定三组到工作台。删除视图不会移除岗位。',
    content: '<div id="lib-collections"></div>',
    footer:
      btn('sheet-close', '完成') +
      btn('lib-new-view', '保存当前视图', 'plus', 'main', null, frozen() || q.matches ? 'disabled' : ''),
  })
  displaySaved()
}
async function savedEdit(id, op) {
  const item = b.saved.find((s) => s.id === Number(id))
  if (!item) return
  if (
    op === 'drop' &&
    !(await check('删除常用视图', `只删除「${item.name}」的视图设置，保留全部申请。`, '删除', {
      danger: true,
    }))
  )
    return
  const data = await rpc('view-' + op, { id: item.id, version: item.version })
  updateSaved(data.saved)
  if (q.saved === item.id && op === 'drop') q.saved = 0
  draw({ tools: true })
  displaySaved()
}

export function assistantLibraryIds(){
  if (!active()) return []
  return groupRows().map(j=>j.id).slice(0,2000)
}
function groupRows(id = null) {
  if (q.mode === 'calendar') return dayJobs(found, q.date)
  if (q.mode === 'board' && id) {
    return laneJobs(found, Number(id))
  }
  return found
}
function inSameScope(view) {
  if (!view || !!view.matches !== !!(q.matches || q.q.trim())) return false
  if ((view.mode === 'calendar' ? view.date : '') !== (q.mode === 'calendar' ? q.date : '')) return false
  // 排序、分组和列表切换不改变该轮的待办范围。搜索则要求实际命中集合一致。
  const shape = (s) => fingerprint({ ...s, mode: '', group: '', sort: '', q: '' })
  if (shape(view) !== shape(q)) return false
  if (view.matches) {
    const old = new Set(view.matches)
    const live = searchMatches()
    return live.length === old.size && live.every((i) => old.has(i))
  }
  return true
}
function searchMatches() {
  return filtered(within(q), { ...base(), q: q.q }).map((j) => j.id)
}
function sourceView(ids) {
  const view = { ...simple(q), q: '', saved: q.saved }
  if (q.mode === 'calendar') Object.assign(view, { month: q.month, date: q.date })
  if (q.q.trim() || q.matches) view.matches = Array.from(new Set([...ids, ...searchMatches()])).slice(0, 5000)
  return view
}
function batchPlan() {
  const tasks = new Set(state.data.work.tasks)
  const ids = groupRows()
    .filter((j) => tasks.has(j.id))
    .map((j) => j.id)
  const previous = state.data.round
  const left = pending(previous)
  if (left.length && inSameScope(previous.library)) {
    const current = new Set(ids)
    if (left.every((i) => current.has(i))) {
      const at = left.includes(previous.at) ? previous.at : left[0]
      return {
        ids: left,
        run: previous,
        label: '继续核对',
        tip: '从 #' + at + ' 继续上轮，新增岗位留到下一轮',
      }
    }
  }
  const aside = new Set(state.data.work.revisit || [])
  const next = ids.filter((i) => !aside.has(i))
  const tip = left.length
    ? '新一轮将替换上轮进度，保留草稿和今日跳过项'
    : '按当前范围核对，已设为明天看的岗位除外'
  if (!next.length)
    return {
      ids,
      label: left.length ? '另开一轮' : '重新核对',
      tip: left.length ? tip : '回看今天跳过或暂存的岗位',
    }
  return {
    ids: next,
    label: left.length ? '另开一轮' : '连续核对',
    tip: ids.length > next.length ? tip + '。跳过和暂存项可稍后回看' : tip,
  }
}
function groupLabel() {
  const group = q.mode === 'calendar' ? (q.date === 'open' ? '待查日期' : q.date) : ''
  return [titleFor() || selectedSet(true), group].filter(Boolean).join(' · ')
}
async function reviewBatch(id = null, scope = null) {
  flushSearch()
  if (!id) {
    const { ids, run } = batchPlan()
    if (!ids.length) return toast('当前没有需要核对的岗位')
    const round = run ? structuredClone(run) : createRun(ids, groupLabel())
    round.library = sourceView(round.ids)
    q.active = ids.includes(round.at) ? round.at : ids[0]
    reviewEntry = 'round'
    return begin(round, true)
  }
  const ids = (scope || groupRows(id)).map((j) => j.id)
  const start = Number(id)
  if (!start || !ids.includes(start)) return toast('岗位列表已更新，请重新选择')
  reviewEntry = 'single'
  q.active = start
  await jump('review', {
    id: start,
    ids,
    scope: 'group',
    order: 'keep',
    caption: groupLabel().slice(0, 15),
    originDetail: true,
  })
}
function openPeek(id) {
  flushSearch()
  selectJob(Number(id))
  const subset = groupRows(id)
  const items = subset.some((j) => j.id === q.active) ? subset : found
  if (!items.some((j) => j.id === q.active)) return toast('岗位列表已更新，请重新选择。')
  const pending = peek(q.active, {
    items,
    rows: () => found,
    review: (id) => reviewBatch(id, items),
    change: (id) => {
      q.active = id
      // 在速览里连续翻过当前屏时，关闭侧栏后仍能回到正在看的岗位。
      if (items.length > q.limit && items.findIndex((j) => j.id === id) >= q.limit) {
        q.limit += 85
        draw({ pos: keep() })
      }
      selectJob(id)
    },
    drill: (k, v) => {
      // 弹层关闭会先归还原按钮焦点。下钻前改用最后实际读到的岗位。
      focusJob(q.active)
      return drill(k, v)
    },
  })
  top()?.ok.then((out) => {
    if (out != null || top() || !active()) return
    focusJob(q.active, neighbors(items, q.active))
  })
  return pending
}
function drill(k, v) {
  const values = arrays(v)
  if (
    q.mode === 'list' &&
    q.filters[k]?.length === values.length &&
    values.every((x) => q.filters[k].includes(x))
  )
    return focusJob(q.active)
  return forward({
    ...simple(q),
    matches: q.matches,
    filters: { ...q.filters, [k]: values },
    mode: 'list',
    saved: 0,
    active: 0,
  })
}
function clearKeyword() {
  const field = $('#lib-search')
  field.value = q.q = ''
  q.date = ''
  q.active = 0
  q.limit = 85
  clearTimeout(searchTimer)
  searchTimer = 0
  draw()
  field.focus()
}
function explore(name, button) {
  flushSearch()
  return forward({ ...groupQuery(q, name, button?.dataset.part), matches: q.matches })
}
actions({
  'library-mode': (mode) => jump('library', { mode }),
  'lib-sort': (sort) => {
    modify({ sort: sort === q.sort ? '-' + sort : sort })
    const area = $('#library-body')
    if (area.getBoundingClientRect().top < $('#global').getBoundingClientRect().bottom)
      area.scrollIntoView({ block: 'start' })
  },
  'lib-mode': mode,
  'lib-group': group,
  'lib-more-groups': moreGroups,
  'lib-subgroup': (k) => {
    close()
    group(k)
  },
  'lib-time':v=>{
    const filters={...q.filters}
    delete filters.arrivalWindow
    if(v)Object.assign(filters,arrivalFilter(v))
    modify({filters})
  },
  'lib-scope': (scope) => modify({ scope }),
  'lib-explore': explore,
  'lib-status': (status) => {
    const keys = stageFilters(status)
    return drill('stage', q.filters.stage ? keys.filter((s) => q.filters.stage.includes(s)) : keys)
  },
  'lib-filter': filters,
  'lib-unset': (k, el) => {
    if (k === 'matches') q.matches = null
    else if (el.dataset.index === '-1') delete q.filters[k]
    else flip(q, k, q.filters[k][+el.dataset.index])
    modify()
  },
  'lib-reset': () => modify({ ...base(), mode: q.mode, group: q.group, matches: null }),
  'lib-search-clear': clearKeyword,
  'facet-drop': (k) => {
    if (k === 'scope') filterForm.draft.scope = 'all'
    else if (k === 'matches') filterForm.draft.matches = null
    else filterForm.draft.q = ''
    drawFilters()
  },
  facet: (v, el) => {
    const key = el.dataset.key
    const top = el.getBoundingClientRect().top
    const scroll = el.closest('.sheetbody')
    flip(filterForm.draft, key, v)
    drawFilters()
    const target = $$('[data-go=facet]', filterForm.box.shade).find(
      (b) => b.dataset.key === key && b.dataset.v === v,
    )
    if (target && scroll) {
      const factor = scroll.getBoundingClientRect().width / scroll.offsetWidth
      scroll.scrollTop += (target.getBoundingClientRect().top - top) / (factor || 1)
      target.focus({ preventScroll: true })
    }
  },
  'facet-more': (k) => {
    filterForm.show.add(k)
    drawFilters()
  },
  'facet-empty': () => {
    Object.assign(filterForm.draft, { filters: {}, q: '', scope: 'all', matches: null })
    drawFilters()
  },
  'facet-ready': () => {
    const draft = filterForm.draft
    close()
    modify(draft)
  },
  'lib-save': saveView,
  'lib-saved': savedPanel,
  'lib-write': storeView,
  'lib-new-view': () => {
    close()
    saveView()
  },
  'lib-remove': (v) => savedEdit(v, 'drop'),
  'lib-pin': (v) => savedEdit(v, 'pin'),
  'lib-view': (v) => {
    if ($('#lib-collections')) close()
    return forward({ viewId: +v }, false)
  },
  'lib-load': (_, trigger) => {
    const pos = keep(),
      y = window.scrollY
    const lane = trigger?.closest('.kan-lane')?.dataset.key
    const start = q.limit
    q.limit += 85
    draw({ pos })
    window.scrollTo(0, y)
    if (trigger) {
      const root = (lane && $$('.kan-lane').find((el) => el.dataset.key === lane)) || $('#library-body')
      const next =
        $$('[data-lib-id]', root)[start] || $$('[data-go=lib-explore]:not([data-part])', root)[start]
      const control = next?.matches('button') ? next : next && $('[data-go=lib-peek]', next)
      if (control) control.focus({ preventScroll: true })
    }
  },
  'lib-scroll': (v) =>
    $('#l-kanban')?.scrollBy({
      left: 280 * Number(v),
      behavior: state.data.settings.motion ? 'smooth' : 'instant',
    }),
  'lib-day': (v) => {
    q.date = v
    if (v !== 'open') q.month = v.slice(0, 7)
    draw()
    $$('#library-body [data-go=lib-day]')
      .find((el) => el.dataset.v === v)
      ?.focus({ preventScroll: true })
  },
  'lib-month': (s) => {
    const n = Number(s)
    q.month = n ? nextMonth(q.month, n) : state.data.day.slice(0, 7)
    q.date = n ? '' : state.data.day
    draw()
    $$('#library-body [data-go=lib-month]')
      .find((el) => el.dataset.v === s)
      ?.focus({ preventScroll: true })
  },
  'lib-task': (id) => jump('reply', { task: +id, agenda: '进行中' }),
  'lib-review-all': () => reviewBatch(),
  'lib-review': (id) => reviewBatch(id),
  'lib-peek': openPeek,
  'lib-star': async (id) => {
    const value = Number(id)
    const on = state.starred.has(value)
    await refresh(await rpc('mark', { action: on ? 'unstar' : 'star', ids: [value] }))
    toast(on ? '已取消收藏' : '已收藏岗位')
  },
  'tags-edit': (id) => correct(+id),
  'lib-source': async (id, button) => {
    if (button?.closest('.quicklook')) return peekSource(id)
    const j = await rpc('job', { id: +id })
    if (!active() || top() || (button && !button.isConnected)) return
    if (!j.source) return toast('原文链接已不可用，可在速览中查看招聘内容')
    const { openUrl } = await import('./review.js')
    return openUrl(j.source, j.id)
  },
})
function dismissScopeMenu(e) {
  const menu = $('#lib-scope-menu[open]')
  if (menu && !menu.contains(e.target)) menu.open = false
}
document.addEventListener('pointerdown', dismissScopeMenu)
document.addEventListener('focusin', dismissScopeMenu)
onChange['lib-sortby'] = (el) => modify({ sort: el.value })
function flushSearch() {
  if (searchTimer && active()) draw()
}
onInput['lib-search'] = (el, e) => {
  if (!active() || !el.isConnected || q.q === el.value) return
  q.q = el.value
  q.limit = 85
  q.date = ''
  q.active = 0
  clearTimeout(searchTimer)
  if (!e?.isComposing && rows.length <= 300) return draw()
  // 大库与拼音组词期间禁止点击上一批结果，确认输入或回车时立即刷新。
  const container = $('#library-body')
  container.inert = true
  container.setAttribute('aria-busy', 'true')
  const batch = $('[data-go=lib-review-all]')
  if (batch) batch.disabled = true
  searchTimer = setTimeout(flushSearch, e?.isComposing ? 220 : 100)
}
document.addEventListener('compositionend', (e) => {
  if (e.target.id === 'lib-search') flushSearch()
})
onKey.push((e) => {
  if (!active() || top()) return false
  const menu = $('#lib-scope-menu[open]')
  if (menu && e.key === 'Escape') {
    e.preventDefault()
    menu.open = false
    $('summary', menu).focus()
    return true
  }
  if (menu && ['ArrowUp', 'ArrowDown'].includes(e.key)) {
    e.preventDefault()
    const entries = $$('button', menu)
    const ix = entries.indexOf(document.activeElement)
    const d = e.key === 'ArrowDown' ? 1 : -1
    entries[
      ix === -1 ? (d === 1 ? 0 : entries.length - 1) : (ix + d + entries.length) % entries.length
    ].focus()
    return true
  }
  if (!e.altKey && !e.ctrlKey && !e.metaKey && e.target?.closest?.('#lib-app')) {
    const offsets = { ArrowLeft: -1, ArrowRight: 1, ArrowDown: 7, ArrowUp: -7 }
    const move = offsets[e.key]
    if (move && e.target.matches('.l-day')) {
      e.preventDefault()
      const date = new Date(e.target.dataset.v + 'T00:00:00Z')
      date.setUTCDate(date.getUTCDate() + move)
      act['lib-day'](date.toISOString().slice(0, 10))
      $('.l-day.active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
      return true
    }
    const rail = e.target.closest('.tile-rail,.switch-groups,.lib-rail>.lib-scopes')
    if (rail && Math.abs(move) === 1) {
      e.preventDefault()
      const buttons = $$('button', rail)
      buttons[(buttons.indexOf(e.target) + move + buttons.length) % buttons.length].focus()
      return true
    }
    const directory = e.target.dataset.go === 'lib-explore'
    const shelf = directory ? $('#library-body') : e.target.closest('.library-table,.kan-lane,.cal-body')
    if (shelf && move && e.target.matches('button')) {
      const columns = shelf.matches('.kan-lane')
        ? getComputedStyle(shelf).gridTemplateColumns.split(' ').length
        : 1
      const across = Math.abs(move) === 1
      const { go, part } = e.target.dataset
      const siblings = (root) =>
        $$('button', root).filter((el) => el.dataset.go === go && el.dataset.part === part)
      const buttons = siblings(shelf)
      const index = buttons.indexOf(e.target)
      const target = index + Math.sign(move) * (across ? 1 : columns)
      if (
        across &&
        (Math.floor(index / columns) !== Math.floor(target / columns) ||
          (!buttons[target] && !$('[data-go=lib-load]', shelf)))
      ) {
        if (!shelf.matches('.kan-lane')) return false
        const lanes = $$('.kan-lane').filter((el) => siblings(el).length)
        const adjacent = lanes[lanes.indexOf(shelf) + Math.sign(move)]
        if (!adjacent) return false
        const items = siblings(adjacent)
        const width = getComputedStyle(adjacent).gridTemplateColumns.split(' ').length
        const destination = Math.floor(index / columns) * width + (move > 0 ? 0 : width - 1)
        e.preventDefault()
        showRow(items[Math.min(destination, items.length - 1)])
        return true
      }
      let next = buttons[target]
      const paging = shelf.matches('.library-table,.book-directory') ? shelf.parentElement : shelf
      if (!next && target >= buttons.length && $('[data-go=lib-load]', paging)) {
        const lane = shelf.dataset.key
        const selector = directory
          ? '#library-body'
          : shelf.matches('.library-table')
            ? '.library-table'
            : '.cal-body'
        act['lib-load']()
        const fresh = lane ? $$('.kan-lane').find((el) => el.dataset.key === lane) : $(selector)
        if (fresh) next = siblings(fresh)[target]
      }
      if (!next) return false
      e.preventDefault()
      showRow(next)
      return true
    }
  }
  if (['Enter', 'ArrowDown'].includes(e.key) && e.target.id === 'lib-search') {
    e.preventDefault()
    flushSearch()
    if (found.length === 1 && e.key === 'Enter') Promise.resolve(openPeek(found[0].id)).catch(fail)
    else {
      const first =
        $('#library-body [data-go=lib-peek]') ||
        $('#library-body :is([data-go=lib-explore],button.l-day.active,[data-go=lib-reset])')
      showRow(first)
    }
    return true
  }
  if (e.key === '/' && !e.ctrlKey && !e.altKey && !e.target.closest('input,select,textarea')) {
    e.preventDefault()
    $('#lib-search').focus()
    $('#lib-search').select()
    return true
  }
  if (e.key === 'Escape' && e.target.id === 'lib-search') {
    e.preventDefault()
    clearKeyword()
    e.target.blur()
    return true
  }
  return false
})
export async function loadPinned(d) {
  const node = $('#pinned-views')
  if (!node || !d.pinned) return
  try {
    const info = await rpc('library')
    if (!node.isConnected || state.data !== d) return
    const all = joinRows(info.rows)
    node.innerHTML = info.saved
      .filter((s) => s.pinned)
      .map((s) => {
        const ready = filtered(all, s.query),
          today = ready.filter((j) => j.arrived === d.day).length
        return `<button ${A('lib-view', s.id)} title="打开${h(s.name)}">${ico('pin', 16)}<strong class="ellipsis">${h(s.name)}</strong><span class="num">${num(ready.length)}</span><small>今日 +${today}</small>${ico('right', 15)}</button>`
      })
      .join('')
  } catch (err) {
    if (node.isConnected) fail(err)
  }
}
