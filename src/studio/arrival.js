import { state, $, $$, btn, A, h, ico, actions, arrow, act, rpc, jump, refresh, toast } from './ui.js'
import { check, top, sheet } from './layers.js'

export const termNames = { match: '时间合适', check: '时间待确认', miss: '时间不符', all: '不限时间' }
export const kindNames = {
  winter: '寒假实习',
  summer: '暑期实习',
  spring: '春季实习',
  autumn: '秋季实习',
  rolling: '长期招募',
  immediate: '近期到岗',
  explicit: '指定日期',
  unknown: '时间未注明',
  mixed: '多个时间段',
}
export const inSeason = (j) => ['待发', '待勘误', '备选'].includes(j.state) && j.lane !== '已过期'
export const arrivalFilter = (status = 'match') => ({ arrivalWindow: [termNames[status]] })
export const shortDay = (d, year = false) =>
  d ? (year ? d.slice(0, 4) + ' 年 ' : '') + Number(d.slice(5, 7)) + ' 月 ' + Number(d.slice(-2)) + ' 日' : ''
export const rangeLabel = (a, year = false) =>
  a?.start
    ? shortDay(a.start, year) + ' 至 ' + shortDay(a.end, a.start.slice(0, 4) !== a.end.slice(0, 4))
    : '不限时间'
const today = () => state.data.day
const goal = () => state.data.arrival
const preset = (m) => goal().presets.find((x) => x.mode === m)
const main = (a) => a.start === preset(a.mode)?.start && a.end === preset(a.mode)?.end
const usePreset = (v) => (v === 'all' ? { mode: 'all', start: '', end: '', name: '不限时间' } : preset(v))
const same = (a, b) => a.mode === b.mode && a.start === b.start && a.end === b.end
export function picker(a) {
  const picks = [preset('winter'), preset('summer')]
  return (
    '<div class="term-choices" role="group" aria-label="期望到岗时间">' +
    picks
      .map(
        (p) =>
          '<button ' +
          A('term-quick', p.mode) +
          ' aria-pressed="' +
          same(p, a) +
          '" title="' +
          h(rangeLabel(p, true)) +
          '">' +
          h(p.name.replace(' 年', ' ')) +
          '</button>',
      )
      .join('') +
    '<button ' +
    A('term-pick') +
    ' aria-pressed="' +
    (!!a.active && !picks.some((p) => same(p, a))) +
    '">' +
    ico('calendar', 16) +
    (a.active && !picks.some((p) => same(p, a)) ? '修改日期' : '自选日期') +
    '</button>' +
    '<button ' +
    A('term-quick', 'all') +
    ' aria-pressed="' +
    (a.saved && !a.active) +
    '">不限</button></div>'
  )
}
export function termNotice(a) {
  if (!a) return ''
  if (a.ended)
    return (
      '<div class="period-alert">' +
      ico('calendar', 17) +
      '<span>到岗时间已过，邮件暂停发送。</span>' +
      arrow('term-pick', '重新选择') +
      '</div>'
    )
  if (a.warning)
    return (
      '<div class="period-alert">' +
      ico('info', 17) +
      '<span>' +
      h(a.warning) +
      '</span>' +
      arrow('term-profile', '修改到岗承诺') +
      '</div>'
    )
  if (a.queuedHeld)
    return (
      '<div class="period-alert">' +
      ico('clock', 17) +
      '<span>' +
      a.queuedHeld +
      ' 份待发申请因时间不符或不明暂停，草稿已保留。</span>' +
      arrow('page', '查看队列', 'plan') +
      '</div>'
    )
  return ''
}
export function termFact(j) {
  const a = j.arrival
  if (!a) return ''
  const selected = !!a.target?.start
  if (!selected && a.kind === 'unknown') return ''
  const info = a.warning || a.evidence || a.reason || a.label
  return (
    '<button class="term-proof ' +
    (a.conflict ? 'check' : a.status) +
    '" ' +
    A('term-job', j.id) +
    ' title="' +
    h(info) +
    '">' +
    ico('calendar', 16) +
    '<span><b>' +
    h(selected ? termNames[a.status] : a.label) +
    '</b> ' +
    h(selected ? ' · ' + a.label : '') +
    '<small>' +
    h(info) +
    '</small></span>' +
    ico('right', 14) +
    '</button>'
  )
}
export function termRail(q) {
  const a = goal()
  if (!a) return ''
  const current = q.filters?.arrivalWindow || []
  return (
    '<div class="term-rail">' +
    '<button ' +
    A('term-pick') +
    ' class="term-switch">' +
    ico('calendar', 16) +
    '<b>' +
    h(a.active ? (a.mode === 'custom' ? rangeLabel(a, true) : a.name + '实习') : '选择到岗时间') +
    '</b>' +
    ico('down', 14) +
    '</button>' +
    (a.active
      ? '<div class="term-filters" role="group" aria-label="按到岗时间筛选">' +
        ['match', 'check', 'miss', '']
          .map(
            (k, i) =>
              '<button ' +
              A('lib-time', k) +
              ' aria-pressed="' +
              (k ? current.length === 1 && current[0] === termNames[k] : !current.length) +
              '">' +
              ['合适', '待确认', '不符', '全部时间'][i] +
              '</button>',
          )
          .join('') +
        '</div>'
      : '<span class="dim">区分寒假、暑假和指定日期</span>') +
    '</div>'
  )
}
async function applyPeriod(a, ctx = null) {
  if (!a || (!a.start && a.mode !== 'all')) return
  if (a.mode !== 'all' && (!a.end || a.start > a.end || a.end < today()))
    return toast('请检查可到岗的起止日期，结束日需在今天或以后。', true)
  const old = goal()
  if (old.saved && same(old, a)) {
    ctx?.done()
    return
  }
  if (
    state.data.stats.sending &&
    !(await check(
      '更新到岗时间？',
      (a.mode === 'all'
        ? '取消时间筛选后，原先因到岗时间暂停的邮件可能恢复发送。'
        : '未写明时间或时间不符的待发邮件将暂停。') + '现有单份确认将失效，修改不会改写求职信。',
      '保存时间',
    ))
  )
    return
  if (ctx && top() !== ctx) return
  const snap = await rpc('arrival-set', {
    mode: a.mode,
    start: a.start,
    end: a.end,
    confirmed: true,
    version: old.version,
  })
  ctx?.done()
  await refresh(snap)
  if (state.page === 'library') await act['lib-time']?.(snap.arrival.active ? 'match' : '')
  const x = snap.arrival
  toast(x.active ? x.counts.match + ' 份时间合适，' + x.counts.check + ' 份待确认' : '已显示全部到岗时间')
}
export function chooseTime() {
  const a = goal()
  const initial = a.active ? a : preset('winter')
  const options = [...a.presets, usePreset('all')]
  let selected = initial
  const alternate = a.active && !main(a)
  const ctx = sheet({
    title: '什么时候可以到岗？',
    hint: '选择可开始实习的日期范围。岗位要求的实习时长、年级和学历不会成为筛选条件。',
    content:
      '<div class="term-editor"><div class="term-presets">' +
      options
        .map(
          (x) =>
            '<button data-choice="' +
            x.mode +
            '" type="button" aria-pressed="' +
            (x.mode === (alternate ? 'custom' : a.mode)) +
            '"><b>' +
            h(x.name) +
            '</b>' +
            (x.start ? '<small>' + h(rangeLabel(x)) + '</small>' : '') +
            '</button>',
        )
        .join('') +
      '</div>' +
      '<div class="term-dates"><label>最早到岗<input type="date" id="term-start" required value="' +
      h(initial.start) +
      '"></label><span>至</span><label>最晚到岗<input type="date" id="term-end" required value="' +
      h(initial.end) +
      '"></label></div>' +
      '<div class="term-rule" id="term-preview"></div></div>',
    footer: btn('sheet-close', '取消') + btn('term-save', '保存并筛选', 'check', 'main'),
    start: '[aria-pressed=true]',
  })
  if (!a.active && a.saved) selected = usePreset('all')
  const get = (id) => $(id, ctx.shade)
  const sync = () => {
    for (const x of $$('[data-choice]', ctx.shade))
      x.setAttribute('aria-pressed', String(same(usePreset(x.dataset.choice), selected)))
    get('#term-preview').textContent =
      (selected.mode === 'all' ? '不过滤到岗日期。' : '仅时间合适的岗位可进入待发。时间不明会单独列出。') +
      '邮件中的到岗承诺仍为「' +
      (a.letter || '未填写') +
      '」。'
  }
  for (const x of $$('[data-choice]', ctx.shade))
    x.addEventListener('click', () => {
      selected = usePreset(x.dataset.choice)
      get('#term-start').value = selected.start
      get('#term-end').value = selected.end
      sync()
    })
  for (const x of $$('input', ctx.shade))
    x.addEventListener('input', () => {
      selected = { mode: 'custom', start: get('#term-start').value, end: get('#term-end').value }
      sync()
    })
  if (selected.mode === 'all') {
    get('#term-start').value = ''
    get('#term-end').value = ''
  }
  sync()
  ctx.choose = () =>
    selected.mode !== 'all' && !selected.start
      ? toast('请填写最早到岗日期', true)
      : applyPeriod(selected, ctx)
}
async function termJob(id) {
  const j = await rpc('job', { id: +id })
  const t = j.arrival,
    a = t?.target
  if (!a) return
  const key = t.status
  const eligible = a.start && a.end >= today() && inSeason(j) && ['check', 'miss'].includes(t.rawStatus)
  const parent = top()?.shade?.querySelector('.quick-head') ? top() : null
  const ctx = sheet({
    title: '到岗时间核对',
    hint: j.role,
    content:
      '<div class="term-compare"><div><small>我的目标</small><b>' +
      h(rangeLabel(a, true)) +
      '</b></div><div><small>' +
      h(a.start ? termNames[key] : '原文时间') +
      '</small><b>' +
      h(t.label) +
      '</b></div></div>' +
      (t.evidence ? '<blockquote class="term-excerpt select">' + h(t.evidence) + '</blockquote>' : '') +
      '<p class="confirm-text">' +
      h(t.reason) +
      '</p>' +
      (t.confirmed
        ? '<p class="confirm-text">这份岗位的时间已经单独确认。更新原文、目标或到岗承诺后需重新核实。</p>'
        : '') +
      (t.warning ? '<p class="period-alert">' + h(t.warning) + '</p>' : ''),
    footer:
      (t.warning
        ? btn('term-profile', '修改到岗承诺', '', 'fine')
        : btn('term-another', '修改目标', '', 'fine')) +
      '<span class="fill"></span>' +
      (eligible
        ? btn(
            'term-approve',
            t.confirmed ? '撤销单独确认' : '已核实可以到岗',
            t.confirmed ? 'undo' : 'check',
            'main',
          )
        : btn('sheet-close', '知道了', '', 'main')),
  })
  ctx.approve = async () => {
    const allow = !t.confirmed
    if (
      !eligible ||
      !(await check(
        allow ? '只确认这一份？' : '撤销这份确认？',
        allow
          ? '请确认已向招聘方核实，能在选定时间内开始实习。确认后这份岗位按时间合适处理，其他要求仍需核对。'
          : '将重新按原文判断到岗时间，待发邮件可能暂停。',
        allow ? '确认可以到岗' : '撤销',
      ))
    )
      return
    if (ctx !== top()) return
    const next = await rpc('arrival-confirm', { id: +id, revision: t.revision, confirmed: true, allow })
    ctx.done()
    parent?.done()
    await refresh(next)
    toast(allow ? '已单独确认这份岗位的到岗时间' : '已撤销单独确认')
  }
}
async function updateProfile() {
  if (top()?.approve) top().done()
  if (top()?.shade.querySelector('.quick-head')) top().done()
  const prefs = await rpc('settings'),
    a = goal()
  const ctx = sheet({
    title: '修改到岗承诺',
    hint: '这项会写进新生成的申请邮件。请按实际能够到岗的时间填写。',
    size: 'narrow',
    content:
      '<div class="wx-form"><label>邮件里的到岗时间<input id="letter-date" maxlength="36" value="' +
      h(prefs.data.到岗) +
      '" placeholder="例如，七月中旬" autocomplete="off"></label>' +
      '<div class="term-rule">当前筛选为' +
      h(rangeLabel(a, true)) +
      '。修改后，旧稿需要核对，单独确认过的岗位需再次核实。已经发出的邮件保持原样。</div></div>',
    footer:
      btn('term-settings', '完整个人资料', '', 'fine') +
      '<span class="fill"></span>' +
      btn('sheet-close', '取消') +
      btn('term-change', '保存承诺', 'check', 'main'),
  })
  const el = $('#letter-date', ctx.shade)
  el.select()
  ctx.saveDate = async () => {
    const value = el.value.trim()
    if (!value) return toast('请填写到岗时间', true)
    if (value === prefs.data.到岗) {
      ctx.done()
      return
    }
    if (
      state.data.stats.sending &&
      !(await check('确定更新到岗承诺？', '当前已开启自动投递。旧申请需重新核对。', '保存承诺'))
    )
      return
    if (ctx !== top()) return
    const snap = await rpc('configure', { section: 'profile', version: prefs.version, data: { 到岗: value } })
    ctx.done()
    await refresh(snap)
    toast(snap.arrival.warning || '资料已保存。旧稿中的日期可在核对时更新。', !!snap.arrival.warning)
  }
}
actions({
  'term-change': () => top()?.saveDate?.(),
  'term-settings': () => {
    top()?.done()
    return jump('settings', { tab: 'profile' })
  },
  'term-quick': (v) => applyPeriod(usePreset(v)),
  'term-pick': chooseTime,
  'term-save': () => top()?.choose?.(),
  'term-profile': updateProfile,
  'term-another': () => {
    top()?.done()
    if (top()?.shade.querySelector('.quick-head')) top().done()
    chooseTime()
  },
  'term-job': termJob,
  'term-approve': () => top()?.approve?.(),
  'term-list': (v) => jump('library', { mode: 'list', filters: v && v !== 'all' ? arrivalFilter(v) : {} }),
})
