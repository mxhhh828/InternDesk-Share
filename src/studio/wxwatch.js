// The desktop process owns the inspection. Closing a sheet never cancels a run.
// Suggestions live only in the editor until an explicit save.
import { state, $, $$, h, ico, A, btn, arrow, badge, actions, act, rpc, refresh, jump, toast, byId } from './ui.js'
import { sheet, top, check } from './layers.js'

const defaults = ['08:30', '13:35', '20:30']
const unique = (values) => [...new Set(values)]
const lines = (value) =>
  unique(
    value
      .split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean),
  )
const entries = (items) => (Array.isArray(items) ? items : [])
const count = (value) => (Number.isSafeInteger(value) && value > 0 ? value : 0)
const title = (kind) => (kind === 'account' ? '公众号' : '微信群')
const total = (w) => w.groups.length + w.accounts.length
const names = (w) => `${w.groups.length} 个群 · ${w.accounts.length} 个公众号`
const same = (a, b) => a.length === b.length && a.every((item, i) => item === b[i])
const sameList = (a, b) => same(a.groups, b.groups) && same(a.accounts, b.accounts)
const sameConfig = (a, b) => sameList(a, b) && a.enabled === b.enabled && same(a.times, b.times)
const splitName = (name) => /[\u0000-\u001f\u007f-\u009f\u2028\u2029]/u.test(name)
const invalidLength = (name) => name.length > 160 || [...name].length < 2 || [...name].length > 80
const linkName = (name) => /^(?:https?:\/\/|www\.)/i.test(name)

function suggestions(items) {
  // A single tick must never add two lines to the authorization list.
  const found = new Map()
  for (const item of entries(items)) {
    if (!['group', 'account'].includes(item?.kind) || typeof item.name !== 'string') continue
    const name = item.name.trim()
    if (invalidLength(name) || splitName(name) || linkName(name)) continue
    found.set(item.kind + '/' + name, { kind: item.kind, name })
  }
  return [...found.values()]
}

export function watchData(raw = null) {
  const groups = entries(raw?.groups),
    accounts = entries(raw?.accounts)
  const roster = new Set([...groups.map((v) => 'group/' + v), ...accounts.map((v) => 'account/' + v)])
  const known = new Map(
    entries(raw?.rows)
      .filter(Boolean)
      .map((item) => [item.kind + '/' + item.name, item]),
  )
  return {
    groups,
    accounts,
    times: entries(raw?.times).length || roster.size ? entries(raw?.times) : defaults,
    enabled: !!raw?.enabled,
    busy: !!raw?.busy,
    stage: String(raw?.stage || ''),
    version: raw?.version || '',
    mode: raw?.mode || '',
    last: raw?.last || '',
    lastSuccess: raw?.lastSuccess || '',
    missed: raw?.missed || '',
    next: raw?.next || '',
    reason: String(raw?.reason || ''),
    today: count(raw?.today),
    added: count(raw?.added),
    suggestions: suggestions(raw?.suggestions),
    rows: [...roster].map(
      (key) =>
        known.get(key) || {
          kind: key.split('/')[0],
          name: key.slice(key.indexOf('/') + 1),
          status: '尚未检查',
        },
    ),
  }
}

function stamp(value) {
  const text = String(value || '')
  const m = text.match(/^(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d)/)
  if (!m) return text
  const day = state.data?.day || ''
  const date = m[1].slice(0, 4) === day.slice(0, 4) ? m[1].slice(5) : m[1]
  return (m[1] === day ? '今天' : date.replaceAll('-', '/')) + ' ' + m[2]
}
function nextTime(w) {
  if (!w.enabled || !total(w)) return '仅手动'
  return w.next ? stamp(w.next) : '等待安排'
}
const alertRow = (row) =>
  row.problem || count(row.missing) > 0 || entries(row.problemIds).some(knownJob) ||
  /失败|异常|重名|未找到|未定位|未能|未识别|不可|跳过|中断|受限|需核|核实|未打开|错误/.test(row.status || '')
const failed = (message) =>
  /失败|异常|未找到|找不到|无法|未能|未识别|未登录|未完成|中断|不可|受限|需核|错误/.test(message)
const issues = (w) => !!w.missed || w.rows.some(alertRow) || failed(w.stage) || failed(w.reason)
const preview = (w) => ['probe', 'discover'].includes(w.mode)
const earlier = (w) => !!w.last && String(w.last).slice(0, 10) !== state.data?.day
function problem(w) {
  if (w.missed && !w.busy) {
    const reminder = stamp(w.missed) + ' 巡检未完成，请用「检查全部」补查。'
    // Preserve fresh diagnostic feedback and any new source suggestions.
    const relevant = preview(w) || String(w.last).slice(0, 16) >= String(w.missed).slice(0, 16)
    return relevant && w.reason ? w.reason + ' ' + reminder : reminder
  }
  const row = w.rows.find(alertRow)
  if (row && !w.reason) return row.name + ' · ' + (row.detail || row.status)
  if (!w.busy && !preview(w) && w.last && w.reason) {
    const text = earlier(w) ? w.reason.replace(/^本轮检查/, '上次检查').replace(/^本次(试读|补查)/, '上次$1') : w.reason
    return stamp(w.last) + ' · ' + text
  }
  return w.reason
}
function stage(w) {
  if (w.busy) return w.stage || '检查中'
  if (w.missed) return '需补查'
  if (earlier(w) && w.stage === '本轮完成') return w.mode === 'page' ? '上次试读' : '上次完成'
  if (w.mode === 'page' && w.stage === '本轮完成')
    return w.rows.some((row) => row.current) ? '已试读' : '当前页未匹配'
  if (failed(w.stage)) return w.stage
  if (issues(w)) return w.rows.some(alertRow) ? w.rows.filter(alertRow).length + ' 个来源需检查' : '需处理'
  if (w.mode === 'one' && w.stage === '本轮完成') return '补查完成'
  if (!total(w)) return w.stage && !/空闲|尚未|未启用|等待|未设置/.test(w.stage) ? w.stage : '未设置名单'
  if (w.stage && !/空闲|就绪|未启用|^等待$/.test(w.stage)) return w.stage
  return w.enabled ? '定时已开启' : '手动检查'
}
function signal(w) {
  const mood = w.busy ? 'working' : issues(w) ? 'issue' : total(w) && !earlier(w) ? 'ready' : ''
  return `<span class="ww-signal ${mood}" title="${h(stage(w))}"><i></i><span>${h(stage(w))}</span></span>`
}
function action(w, home = false) {
  if (w.busy) return btn('wx-watch-stop', '停止本次', 'pause', 'ww-stop')
  if (!total(w)) return btn('wx-watch', home ? '设置主窗口' : '设置接收名单', 'plus', 'main')
  return btn('wx-watch-all', '检查全部', 'refresh', 'main')
}

let editor
export function syncWatch(raw) {
  if (raw && editor?.shade.isConnected) editor.updateWatch(raw)
}
export function watchHome(raw) {
  syncWatch(raw)
  const w = watchData(raw)
  const message = total(w)
    ? names(w) + (w.enabled ? ' · 下次 ' + nextTime(w) : ' · 仅手动')
    : '按名称接入群和公众号，无需单独开窗'
  return `<div class="ww-home">
    <div class="ww-home-line"><b>微信主窗口</b>${signal(w)}</div>
    <span class="ww-home-detail" title="${h(problem(w) || message)}">${h(message)}</span>
    </div>
    <div class="gate-ops">${action(w, true)}${btn('add', '粘贴微信内容', 'clip', 'wx-pastel', 'wechat')}</div>`
}

export function watchIntro(raw) {
  syncWatch(raw)
  const w = watchData(raw),
    ready = total(w) > 0
  const last = w.last ? `上次 ${stamp(w.last)} · 新增 ${w.added} 份` : '尚未检查'
  const message = w.busy
    ? '请暂时不要动鼠标或键盘。检查结束后可切回投递台查看结果。'
    : problem(w) || (!ready ? 'Windows 本地识别，无需 AI 或密钥。按完整名称接收群和公众号，无需单独开群。' : last)
  const next = nextTime(w).split(' ')
  const clock = next.length === 2 ? next[1] : nextTime(w)
  const description =
    !ready || !w.enabled ? '可设空闲巡检' : next.length === 2 ? next[0] + ' · 空闲时' : '电脑空闲时运行'
  return `<section class="card wx-cards ww-hero" aria-label="微信主窗口">
      <div class="ww-hero-copy">
        <div class="ww-head"><h2>微信主窗口</h2>${signal(w)}</div>
        <p class="${issues(w) && !w.busy ? 'ww-warn' : ''}" role="status">${h(message)}</p>
        <div class="ww-controls">
          ${action(w)}
          ${ready ? btn('wx-watch', '管理名单', 'tune', 'fine') : btn('wx-watch-probe', '检测微信', 'search', 'fine', null, w.busy ? 'disabled' : '')}
          ${ready && !w.busy ? arrow('wx-watch-page', '试读当前页', null, 'eye') : ''}
        </div>
      </div>
      <div class="ww-metrics">
        <button ${A('wx-tab', 'channels')} aria-label="查看主窗口来源状态">
          <small>接收来源</small><b>${total(w)}</b><span>${h(names(w))}</span></button>
        <button ${A('wx-watch')} aria-label="编辑空闲巡检时间">
          <small>下次检查</small><b class="ww-time">${h(clock)}</b>
          <span>${h(description)}</span></button>
        <button ${A('wx-tab', 'channels')} aria-label="查看今日各来源新增">
          <small>今日新增</small><b class="ww-plus">${w.today}</b><span>仅主窗口</span></button>
      </div>
    </section>`
}

function knownJob(id) {
  return Number.isSafeInteger(id) && id > 0 && !!byId(id)
}
function rowIds(row, onlyProblems = false) {
  // Never fall back from a missing reference to the first historical job.
  const problems = entries(row?.problemIds)
  const list = onlyProblems ? problems : [...entries(row?.ids), ...problems]
  return unique(list.filter(knownJob))
}
function report(w, allowOne = false) {
  return w.rows
    .map((row, i) => {
      const ids = rowIds(row)
      const problems = rowIds(row, true)
      const missing = count(row.missing)
      const needs = problems.length > 0 || missing > 0
      const current = row.current === true
      const note = [row.at ? (current ? '' : '上次 ') + stamp(row.at) : '', row.detail].filter(Boolean).join(' · ')
      const full = ['auto', 'all'].includes(w.mode)
      const missed = !current && !!w.missed
      const absent = !current && full && !w.busy && !earlier(w) && (failed(w.stage) || w.stage === '已停止')
      const status = missed ? '待补查' : absent ? '本次未查'
        : full && w.busy && !current ? '等待检查'
          : needs && (!row.status || /^(已收录|已检查|已完成|尚未检查)$/.test(row.status)) ? '需核对' : row.status || '尚未检查'
      const tone = missed || absent || alertRow(row) ? 'amber' : current && row.at && row.status !== '检查中' ? 'green' : ''
      const amount = row.at ? (current ? '本次 +' : '上次 +') + count(row.added) : '—'
      const source = h(row.name)
      const all = needs && ids.length > problems.length
        ? `<button class="ww-inline" ${A('wx-watch-items', i)} aria-label="查看「${source}」的全部 ${ids.length} 份岗位">全部 ${ids.length} 份</button>`
        : ''
      const fill = missing
        ? `<button class="${problems.length ? 'ww-inline' : 'btn sm ww-attention'}" ${A('wx-watch-missing', i)}
            aria-label="补录原文，${source}有 ${missing} 条未入库" aria-haspopup="dialog"
            title="回微信复制完整招聘文字或截图，再粘贴补录">补录原文</button>`
        : ''
      const jobs = problems.length
        ? btn('wx-watch-problems', `核对 ${problems.length} 份`, '', 'sm ww-attention', i,
            `aria-label="核对 ${problems.length} 份岗位，来源为${source}"`)
        : fill || (ids.length
          ? btn('wx-watch-items', '查看岗位', 'right', 'sm', i)
          : '<span class="ww-none">暂无岗位</span>')
      const retry = tone === 'amber'
      const label = retry ? '补查' : '查这个'
      const one = allowOne ? btn(
        'wx-watch-one', label, '', 'sm ww-one' + (retry ? ' ww-retry' : ''), i,
        `aria-haspopup="dialog" aria-label="${label}${title(row.kind)}「${h(row.name)}」" data-version="${h(w.version)}" ` +
          (w.busy || !w.version ? 'disabled' : ''),
      ) : ''
      return `<div class="ww-result">
      <i class="ww-kind" title="${title(row.kind)}">${ico(row.kind === 'account' ? 'resume' : 'people', 17)}</i>
      <div><div class="ww-name"><b>${source}</b>${all}</div>
        <small>${h(title(row.kind))}${note ? ' · ' + h(note) : ''}</small>
        ${missing ? `<div class="ww-missing"><span>${missing} 条原文未入库</span>${problems.length ? fill : '<span>可粘贴原文或截图</span>'}</div>` : ''}
      </div>
      ${badge(status, tone)}
      <div class="ww-amount${count(row.today) ? '' : ' is-quiet'}"><b>今日 +${count(row.today)}</b><small>${amount}</small></div>
      ${allowOne ? `<div class="ww-row-actions">${one}${jobs}</div>` : jobs}
    </div>`
    })
    .join('')
}
let pageWatch
export function watchSources(raw) {
  const w = watchData(raw)
  pageWatch = w
  return `<section class="ww-sources">
    <div class="split"><h3>微信主窗口 · ${total(w)} 个来源</h3>${arrow('wx-watch', total(w) ? '管理名单' : '设置名单')}</div>
    ${total(w) ? report(w, true) : '<p>添加群聊和公众号后，在这里查看每个来源的检查结果。</p>'}
    </section>`
}

const caution =
  '请先登录 Windows 微信。检查时会将微信切到前台，必要时从任务栏或托盘恢复已登录的主窗口，在微信搜索框查找名单、切换会话，可能打开公众号原文、将未读标为已读。请暂时不要动鼠标或键盘，结束后可切回投递台查看结果。'
const unsupported = '当前版本缺少主窗口组件。请使用同一版本的完整软件包。'
let submitting = false
async function getWatch() {
  const current = (await rpc('wx-panel')).watch
  if (!current) throw new Error(unsupported)
  return watchData(current)
}
function confirmAccess(w, auto = false, run = false) {
  const message = run ? '本次会检查名单里的全部来源。' : '定时巡检会在电脑空闲时检查名单里的全部来源。'
  const schedule = auto
      ? '\n' + (run ? '同时启用空闲巡检。' : '') + '每天 ' + w.times.join('、') + ' 检查。投递台可留在托盘。微信保持登录，建议最小化到任务栏。电脑需登录、未锁屏且空闲至少 65 秒，错过时段请手动补查。'
    : ''
  const lines = (label, items) => items.map((name) => `<li><span>${label}</span>${h(name)}</li>`).join('')
  const extra = `<details class="ww-confirm-list"><summary>核对名单 · ${h(names(w))}</summary>
    <ul>${lines('微信群', w.groups)}${lines('公众号', w.accounts)}</ul></details>`
  return check(
    run ? '检查全部来源？' : '开启空闲巡检？',
    message + caution + schedule,
    run ? (auto ? '开启并检查' : '确认检查') : '开启巡检',
    { extra },
  )
}
async function refreshWatch(snap) {
  await refresh(snap)
  // wx-panel is read after the view snapshot. Never replace its newer
  // progress (including a fast completion) with the initial RPC result.
  if (editor && editor.lastView !== state.data?.watch) syncWatch(state.data?.watch || snap.watch)
  return editor?.snapshot || state.data?.watch || snap.watch
}
async function runWatch(mode, version) {
  return refreshWatch(await rpc('wx-watch-run', { mode, version, confirmed: mode === 'all' || mode === 'discover' }))
}
async function runOne(value, button) {
  if (submitting || top() || state.page !== 'wx' || !button?.isConnected || button.disabled ||
      !button.closest('.ww-sources') || !/^(0|[1-9]\d?)$/.test(value)) return
  // Capture the exact saved order before awaiting. A live update may replace
  // the row while the confirmation is open, even within the same second.
  const index = Number(value)
  const row = pageWatch?.rows[index]
  if (!row || pageWatch.busy || !pageWatch.version || pageWatch.version !== button.dataset.version) return
  const { kind, name } = row
  const { version } = pageWatch
  const list = { groups: [...pageWatch.groups], accounts: [...pageWatch.accounts] }
  const sameSource = (w) => w?.version === version && sameList(list, w)
    && w.rows[index]?.kind === kind && w.rows[index]?.name === name
  async function ready() {
    const latest = await getWatch()
    if (top() || state.page !== 'wx' || !$('.ww-sources')) return false
    if (!sameSource(latest) || !sameSource(pageWatch)) {
      toast('名单已更新，请重新选择要补查的来源。', true)
      await refresh()
      return false
    }
    if (latest.busy || pageWatch.busy) {
      toast('主窗口正在检查，请等待本轮结束')
      return false
    }
    return true
  }
  submitting = true
  try {
    if (!(await ready())) return
    if (!(await check('只补查这个来源？', `仅补查${title(kind)}「${name}」，定时安排保持不变。\n${caution}`, '确认补查'))) return
    if (!(await ready())) return
    const result = await refreshWatch(await rpc('wx-watch-run', { mode: 'one', index, version, confirmed: true }))
    if (!result?.busy && result?.reason) toast(result.reason, issues(watchData(result)))
  } finally {
    submitting = false
  }
}
async function runAll() {
  if (submitting) return
  submitting = true
  try {
    const w = await getWatch()
    if (w.busy) return toast('主窗口正在检查，请等待本轮结束')
    if (!total(w)) return openEditor()
    if (!(await confirmAccess(w, false, true))) return
    const current = await getWatch()
    if (current.version !== w.version || !sameList(w, current))
      return toast('名单有变动，请重新核对后再检查', true)
    if (current.busy) return toast('主窗口已开始检查')
    const result = await runWatch('all', current.version)
    if (!result?.busy && result?.reason) toast(result.reason, issues(watchData(result)))
  } finally {
    submitting = false
  }
}

function editorBody() {
  return `<div class="ww-editor">
    <section class="ww-monitor">
      <div class="ww-monitor-top">
        <div id="ww-now" role="status"></div>
        <div class="ww-monitor-actions">
          ${btn('wx-watch-discover', '找招聘源', 'people', 'sm', null, 'title="按实习、内推、招聘等关键词查找候选，不进入聊天"')}
          ${btn('wx-watch-probe', '检测微信', 'search', 'sm', null, 'title="仅检测连接并查找当前页可选来源，不会读取正文或切换会话"')}
          ${btn('wx-watch-stop', '停止本次', 'pause', 'sm', null, 'hidden')}
        </div>
      </div>
      <p id="ww-reason"></p>
      <div id="ww-discovered" hidden></div>
    </section>
    <section>
      <div class="ww-section-title"><h3>接收名单</h3><small id="ww-size"></small></div>
      <p class="ww-instruction">Windows 本地识别，无需 AI 或密钥。每行填一个完整名称，勾选的来源保存后才会接收。</p>
      <div class="ww-fields">
        <label><span>${ico('people', 16)}微信群</span>
          <textarea id="ww-groups" rows="3" spellcheck="false" autocomplete="off" placeholder="例如，金融实习内推群" aria-describedby="ww-group-help"></textarea>
          <small id="ww-group-help">填完整群名或备注。找不到时可置顶并展开左栏。</small>
        </label>
        <label><span>${ico('resume', 16)}公众号</span>
          <textarea id="ww-accounts" rows="3" spellcheck="false" autocomplete="off" placeholder="例如，证券研究所招聘" aria-describedby="ww-account-help"></textarea>
          <small id="ww-account-help">先关注，再填微信「公众号」列表里的账号名。</small>
        </label>
      </div>
    </section>
    <section class="ww-schedule">
      <div class="ww-schedule-row">
        <label class="ww-auto"><input id="ww-enabled" type="checkbox" aria-controls="ww-times"><span>空闲时自动巡检</span></label>
        <label class="ww-clock">${ico('clock', 16)}
          <input id="ww-times" type="text" autocomplete="off" spellcheck="false" aria-label="定时巡检时刻" aria-describedby="ww-time-help" placeholder="08:30  13:35  20:30">
        </label>
      </div>
      <small id="ww-time-help"></small>
      <p class="ww-policy">${ico('info', 15)}<span>巡检会将微信切到前台，在微信搜索框查找名单并切换会话，可能打开公众号原文、将未读标为已读。检查期间请勿操作电脑。</span></p>
    </section>
    <div id="ww-report"></div>
  </div>`
}

function editorFooter() {
  return `<div id="ww-validation" role="status" hidden></div>
    ${btn('wx-watch-page', '试读当前页', 'eye', 'fine', null, 'title="不切换会话，只检查名单内的当前页面"')}
    <span class="fill"></span>
    ${btn('sheet-close', '取消', '', 'fine')}
    ${btn('wx-watch-save', '保存')}
    ${btn('wx-watch-save-all', '保存并检查全部', 'check', 'main')}`
}
function readTimes(value) {
  return unique(
    value
      .trim()
      .split(/[\s、，,;；]+/)
      .filter(Boolean)
      .map((v) => v.replace(/：/g, ':').replace(/^(\d):/, '0$1:')),
  ).sort()
}
function validation(w) {
  if (total(w) > 24) return '名单最多包含 24 个群和公众号，请减少来源。'
  for (const [kind, names] of [
    ['微信群', w.groups],
    ['公众号', w.accounts],
  ]) {
    const i = names.findIndex(invalidLength)
    if (i >= 0) return kind + '名称需为 2 至 80 个字符，请检查「' + names[i].slice(0, 22) + '」。'
    if (names.some(splitName)) return kind + '名称含有特殊分隔符，请每行填写一个完整名称。'
    if (names.some(linkName)) return kind + '只填写完整名称。文章链接请用「粘贴微信内容」。'
  }
  if (!total(w) && w.enabled) return '自动巡检需要至少一个来源。清空名单时请同时关闭自动巡检。'
  if (w.enabled && !w.times.length) return '请填写至少一个巡检时刻，或取消自动巡检。'
  if (w.times.length > 8) return '一天最多安排 8 个巡检时刻。'
  if (w.times.some((x) => !/^([01]\d|2[0-3]):[0-5]\d$/.test(x)))
    return '请使用 24 小时制，例如 08:30、13:35。'
  return ''
}
let opening = false
async function openEditor(mode = '') {
  if (opening || editor?.shade.isConnected) return
  opening = true
  const page = state.page,
    previous = top()
  let saved
  try {
    saved = await getWatch()
  } finally {
    opening = false
  }
  if (page !== state.page || previous !== top()) return
  const ctx = sheet({
    title: '微信主窗口',
    size: 'ww-sheet',
    content: editorBody(),
    footer: editorFooter(),
    start: '[data-go=wx-watch-probe]',
    beforeClose: leave,
  })
  editor = ctx
  const get = (selector) => $(selector, ctx.shade)
  const button = (key) => get('[data-go=wx-watch-' + key + ']')
  const groups = get('#ww-groups'),
    accounts = get('#ww-accounts')
  const enabled = get('#ww-enabled'),
    times = get('#ww-times')
  let live = saved,
    waiting = false,
    stale = false,
    error = '',
    feedback = '',
    choices = [],
    rendered = '',
    reportKey = ''
  ctx.lastView = state.data?.watch
  const available = () => ctx.shade.isConnected && top() === ctx
  const config = () => ({
    groups: lines(groups.value),
    accounts: lines(accounts.value),
    enabled: enabled.checked,
    times: enabled.checked ? readTimes(times.value) : saved.times,
  })
  const changed = () => !sameConfig(saved, config())
  function prefill(w) {
    groups.value = w.groups.join('\n')
    accounts.value = w.accounts.join('\n')
    enabled.checked = w.enabled
    times.value = w.times.join('  ')
  }
  async function leave() {
    if (waiting) return false
    if (!changed()) return true
    return check(
      '放弃尚未保存的修改？',
      '原有名单和定时安排将保持不变。已经在运行的检查不会被停止。',
      '放弃修改',
    )
  }
  function paintSuggestions() {
    const box = get('#ww-discovered')
    const list = live.suggestions
    const sig = JSON.stringify(list.map((v) => [v.kind, v.name]))
    if (sig === rendered) return
    choices = list
    rendered = sig
    box.hidden = !choices.length
    box.innerHTML = choices.length
      ? `<div class="ww-suggestion-title">当前可选来源 <small>勾选后请保存</small></div><div class="ww-options">` +
        choices
          .map(
            (item, i) =>
              `<label><input type="checkbox" value="${i}"><span>${h(item.name)}</span><small>${title(item.kind)}</small></label>`,
          )
          .join('') +
        '</div>'
      : ''
  }
  function paintStatus() {
    const recent = live.busy && !preview(live)
      ? '本次 +' + live.added
      : live.lastSuccess ? '上次完整检查 ' + stamp(live.lastSuccess)
        : live.last ? '最近尝试 ' + stamp(live.last) : '尚未检查'
    get('#ww-now').innerHTML =
      `<div>${signal(live)}<b>今日新增 ${live.today}</b></div><small>${h(recent)} · ${h(live.enabled ? '下次 ' + nextTime(live) : '仅手动')}</small>`
    const reason = get('#ww-reason')
    const body = live.busy
      ? '请暂时不要动鼠标或键盘，结束后可切回投递台。停止本次会保留定时安排。'
      : problem(live) ||
        feedback ||
        (total(saved)
          ? '试读不切换会话，只读名单内的当前群或已打开的公众号文章。公众号列表仅检测。'
          : '检测只识别当前页的可选来源，不切换会话，不保存正文。')
    reason.textContent = body
    reason.classList.toggle('ww-warn', issues(live) && !live.busy)
    const signature = JSON.stringify([live.rows, live.mode, live.busy, live.missed, live.stage, live.last])
    if (signature !== reportKey) {
      reportKey = signature
      const slot = get('#ww-report'),
        opened = $('details', slot)?.open || false
      const errors = live.rows.filter(alertRow).length
      slot.innerHTML = !live.rows.length
        ? ''
        : `<details ${opened ? 'open' : ''}><summary>来源记录 · ${live.rows.length}${errors ? '　' + errors + ' 个需检查' : ''}</summary>${report(live)}</details>`
    }
    paintSuggestions()
    update()
  }
  function update() {
    const p = config(),
      n = total(p),
      locked = waiting || live.busy
    const bad = validation(p)
    const edits = changed()
    const tryPage = total(saved) > 0 && sameList(p, saved) && !stale
    groups.disabled = accounts.disabled = enabled.disabled = locked
    times.disabled = locked || !p.enabled
    button('probe').hidden = live.busy
    button('probe').disabled = locked
    button('discover').hidden = live.busy
    button('discover').disabled = locked
    button('stop').hidden = !live.busy
    button('stop').disabled = waiting
    const submit = button('save'),
      run = button('save-all'),
      read = button('page')
    submit.textContent = !n && total(saved) ? '清空名单' : '保存'
    submit.disabled = locked || stale || !!bad || !edits || (!n && !total(saved))
    run.disabled = locked || stale || !!bad || !n
    run.innerHTML = ico(edits || !n ? 'check' : 'refresh') + (edits || !n ? '保存并检查全部' : '检查全部')
    read.innerHTML = ico('eye') + (tryPage ? '试读当前页' : '仅识别当前页')
    read.title = tryPage
      ? '仅识别当前页。可读取已保存名单内的当前群或已打开文章，公众号列表仅检测。'
      : '检测当前页可选来源，不保存正文或新增岗位'
    read.disabled = locked
    read.dataset.mode = tryPage ? 'page' : 'probe'
    get('#ww-size').textContent = n + ' / 24 个来源'
    get('#ww-time-help').textContent = p.enabled
          ? '最多 8 个时刻，用空格或顿号分隔。投递台可留在托盘。微信保持登录，巡检可尝试从托盘恢复。电脑未锁屏且空闲至少 65 秒。'
      : '只在手动检查时读取。勾选后可编辑巡检时刻。'
    get('[data-go=sheet-close].fine').textContent = live.busy || !edits ? '关闭' : '取消'
    for (const el of $$('input', get('#ww-discovered'))) {
      const candidate = choices[+el.value]
      const found = (candidate.kind === 'group' ? p.groups : p.accounts).includes(candidate.name)
      el.checked = found
      el.disabled = locked || (!found && n >= 24)
    }
    const banner = get('#ww-validation')
    const issue = stale
      ? '名单或定时安排已在其他窗口更改，请重新载入。'
      : error ||
        bad ||
        (!n
          ? total(saved)
            ? '保存后将移除全部主窗口来源，保留已收岗位。'
            : '先填写名单，或检测微信后勾选可见来源。'
          : '')
    banner.hidden = !issue
    banner.classList.toggle('ww-warn', !!(error || bad || stale))
    banner.innerHTML = h(issue) + (stale ? arrow('wx-watch-reload', '重新载入') : '')
  }
  function accept(raw) {
    if (!raw || !ctx.shade.isConnected) return
    live = watchData(raw)
    stale = live.version !== saved.version
    if (stale && !waiting && !changed()) {
      saved = live
      prefill(saved)
      stale = false
    }
    paintStatus()
  }
  ctx.updateWatch = (raw) => {
    ctx.lastView = state.data?.watch
    ctx.snapshot = raw
    accept(raw)
  }
  ctx.reloadWatch = async () => {
    if (waiting || !stale || !(await leave()) || !available()) return
    saved = await getWatch()
    if (!available()) return
    prefill(saved)
    error = feedback = ''
    accept(saved)
  }
  function edited() {
    error = ''
    update()
  }
  groups.oninput = accounts.oninput = times.oninput = edited
  enabled.onchange = () => {
    if (enabled.checked && !times.value.trim()) times.value = defaults.join('  ')
    edited()
  }
  get('#ww-discovered').onchange = (event) => {
    const box = event.target,
      candidate = choices[+box.value]
    if (!candidate || waiting || live.busy) return
    const field = candidate.kind === 'group' ? groups : accounts
    const clean = lines(field.value).filter((v) => v !== candidate.name)
    if (box.checked) clean.push(candidate.name)
    field.value = clean.join('\n')
    edited()
  }
  async function request(fn) {
    if (waiting || !available()) return
    error = feedback = ''
    waiting = true
    update()
    try {
      await fn()
    } catch (e) {
      error = e?.message || '操作未完成，请稍后重试。'
      if (!ctx.shade.isConnected) toast(error, true)
      else if (/版本|变更|已更改|已修改|其他窗口|重新载入|重新加载/.test(error)) {
        // Conflict replies can arrive before a changed event. Keep the
        // local draft intact until the user chooses to reload.
        try {
          accept(await getWatch())
        } catch {}
      }
    } finally {
      waiting = false
      if (ctx.shade.isConnected) update()
    }
  }
  ctx.tryWatch = (requested) =>
    request(async () => {
      if (live.busy) return
      const mode = requested || button('page').dataset.mode
      if (mode === 'discover' && !(await check(
        '在微信里找招聘来源？',
        '微信会切到前台，按「实习、招聘、内推、投研、行研」查找本机群聊和公众号名称，不进入会话。请暂时不要动鼠标或键盘，结束后可切回投递台勾选候选。',
        '查找候选',
      ))) return
      if (!available()) return
      const out = await runWatch(mode, live.version)
      feedback = out?.busy
        ? ''
        : mode === 'probe' || mode === 'discover'
          ? live.suggestions.length
            ? '检测完成，请勾选需要接收的来源。'
            : '未发现可选来源，可在微信中打开目标页面再检测。'
          : '已试读当前页，未切换会话。'
      paintStatus()
    })
  ctx.saveWatch = (run) =>
    request(async () => {
      const values = config()
      if (live.busy || stale || validation(values)) return
      const auto = values.enabled && changed()
      if ((auto || run) && !(await confirmAccess(values, auto, run))) return
      if (
        !total(values) &&
        total(saved) &&
        !(await check(
          '清空主窗口名单？',
          '将移除已选群和公众号，已收录的岗位与其他来源不受影响。',
          '清空名单',
        ))
      )
        return
      if (!available() || live.busy || stale) return
      if (changed()) {
        const snap = await rpc('wx-watch-save', { ...values, version: saved.version, confirmed: true })
        saved = watchData(snap.watch)
        prefill(saved)
        accept(snap.watch)
        await refresh(snap)
        if (!run) {
          ctx.done()
          return toast(
            !total(saved)
              ? '已清空主窗口名单'
              : saved.enabled
                ? '名单和定时巡检已保存'
                : '已保存名单，当前仅手动检查',
          )
        }
      }
      const latest = await getWatch()
      if (latest.version !== saved.version || !sameList(values, latest)) {
        accept(latest)
        throw new Error('名单已改变，请重新核对后再检查。')
      }
      if (!available() || latest.busy) return accept(latest)
      await runWatch('all', latest.version)
    })
  ctx.openWatchJobs = async (i, target) => {
    const row = live.rows[i]
    if (!row || !(await leave()) || !available()) return
    ctx.done()
    return openResult(row, target)
  }
  prefill(saved)
  paintStatus()
  // Changed events update the underlying page. A dialog opened from another
  // screen can follow that same snapshot without polling the desktop or
  // rebuilding the form while someone types.
  const monitor = setInterval(() => {
    const next = state.data?.watch
    if (next && next !== ctx.lastView) ctx.updateWatch(next)
  }, 550)
  ctx.ok.then(() => {
    clearInterval(monitor)
    if (editor === ctx) editor = null
  })
  if (mode) await ctx.tryWatch(mode === 'probe' ? 'probe' : button('page').dataset.mode)
}

function openResult(row, target) {
  if (!row) return toast('来源已更新，请重新选择')
  if (target === 'missing') return act.add('wechat')
  const problems = target === 'problems'
  const ids = rowIds(row, problems)
  if (!ids.length) return toast(problems ? '待核对岗位已更新，请刷新来源状态' : '这个来源还没有可查看的岗位')
  const caption = problems ? '需核对 · ' + row.name : row.name
  return jump('review', { id: ids[0], ids, scope: 'group', order: 'keep', caption, keepStep: true })
}
function selectResult(value, target) {
  return editor && top() === editor
    ? editor.openWatchJobs(+value, target)
    : openResult(pageWatch?.rows[+value], target)
}
async function stop() {
  if (submitting) return
  submitting = true
  try {
    const current = await refreshWatch(await rpc('wx-watch-stop'))
    toast(current?.busy ? '正在停止，定时安排保持不变' : '本次检查已停止，定时安排保持不变')
  } finally {
    submitting = false
  }
}
actions({
  'wx-watch': () => openEditor(),
  'wx-watch-all': runAll,
  'wx-watch-one': runOne,
  'wx-watch-stop': stop,
  'wx-watch-probe': () => (editor && top() === editor ? editor.tryWatch('probe') : openEditor('probe')),
  'wx-watch-discover': () => top()?.tryWatch?.('discover'),
  'wx-watch-page': () => (editor && top() === editor ? editor.tryWatch() : openEditor('page')),
  'wx-watch-save': () => top()?.saveWatch?.(false),
  'wx-watch-save-all': () => top()?.saveWatch?.(true),
  'wx-watch-reload': () => top()?.reloadWatch?.(),
  'wx-watch-items': (v) => selectResult(v, 'all'),
  'wx-watch-problems': (v) => selectResult(v, 'problems'),
  'wx-watch-missing': (v) => selectResult(v, 'missing'),
})
