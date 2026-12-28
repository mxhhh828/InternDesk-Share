import {
  state,
  $,
  $$,
  region,
  h,
  ico,
  A,
  btn,
  iconbtn,
  arrow,
  badge,
  tabs,
  empty,
  val,
  source,
  byId,
  actions,
  act,
  rpc,
  jump,
  refresh,
  toast,
} from './ui.js'
import { sheet, check, top } from './layers.js'
import { termNames } from './arrival.js'
import { attachArticle } from './add.js'
import { chatEmblem } from './start.js'
import { openUrl } from './review.js'
import { watchIntro, watchSources } from './wxwatch.js'

let tab = 'jobs',
  limit = 24,
  panel,
  revision = 0
const data = () => state.data.wechat
const fmt = (t) =>
  t
    ? (t.slice(0, 10) === state.data.day ? '今天 ' : t.slice(5, 10).replace('-', '/') + ' ') + t.slice(11, 16)
    : '尚未更新'
const busy = () => state.data.active.includes('微信')
const selected = () => [...data().selected, ...data().feeds].map(source).filter(Boolean)
const all = () =>
  data()
    .ids.map(byId)
    .filter(Boolean)
    .sort((a, b) => b.arrived.localeCompare(a.arrived) || b.id - a.id)
const problem = (ch) =>
  ch.status !== '已停用' && (ch.attention || ch.status === '读取异常' || panel?.readings?.[ch.id]?.error)
function supplements(w) {
  const feeds = w.feeds.map(source).filter((s) => s && s.status !== '已停用').length
  const issue = selected().filter(problem).length
  const alerts = [
    issue ? issue + ' 个补充来源需检查' : '',
    w.needs ? w.needs + ' 篇文章需补录' : '',
    w.waiting ? w.waiting + ' 篇文章等待重试' : '',
  ].filter(Boolean)
  const focus = issue && (tab !== 'channels' || !(w.needs || w.waiting)) ? 'channels' : 'articles'
  const can = !!(w.windows || w.notices || w.folder || feeds || w.pending)
  const running = busy()
  return (
    `<div class="ww-extras">
      <span>补充方式</span>
      <div>
        ${arrow('wx-join', '独立群窗口' + (w.windows ? ' · ' + w.windows : ''))}
        ${arrow('wx-advanced', '通知与导出')}
        ${arrow('wx-feed', '合集与订阅' + (feeds ? ' · ' + feeds : ''))}
      </div>
      ${can ? btn('wx-pull', running ? '检查中' : '更新补充来源', 'refresh', 'sm wx-update', null, running ? 'disabled' : '') : ''}
    </div>` +
    (alerts.length
      ? `<div class="period-alert">${ico('info', 17)}<span>${h(alerts.join('，'))}</span>${arrow('wx-tab', '查看原因', focus)}</div>`
      : '')
  )
}
function countToday(channel) {
  return data().today.filter((id) => byId(id)?.channel === channel).length
}
function friendly(text) {
  if (text.includes('缺少微信窗口组件')) return '微信窗口组件缺失，请先完整解压整个软件包'
  return text.replace(
    /^(?:URLError|OSError|ConnectionError|TimeoutError|ConnectionResetError)，请检查网络、设置及文件权限/,
    '暂时无法连接，请检查网络和来源地址',
  )
}
function sourceNote(ch, read) {
  if (ch.status === '已停用') return '已暂停检查，可在来源设置中启用。'
  if (read?.error) {
    const text = friendly(read.error)
    if (ch.kind === '微信通知')
      return '未能读取系统通知。请在「通知与导出」检查 Windows 通知权限，或改用群聊导出目录。'
    if (ch.kind === '群窗口') {
      if (text.includes('人数后缀'))
        return '标题或人数有变化。请在「管理群窗口」重新查找、选择新标题并取消旧标题。'
      if (text.includes('重名')) return '已跳过重名或列表不明确的窗口。请只保留一个同名窗口，或直接粘贴原文。'
      if (text.includes('未找到同名'))
        return '请登录 Windows 微信，单独打开这个群，并在「管理群窗口」核对完整标题。'
      if (text.includes('窗口切换')) return '窗口已切换，本轮未读取。请保持指定群窗口可见后再更新。'
    }
    return text
  }
  if (problem(ch)) {
    if (!ch.web) return '请点「通知与导出」检查目录、文件和读取权限。'
    if (ch.status === '记录过期' || ch.status === '可能中断')
      return '上次检查已过期或中断。请点「更新补充来源」重新检查。'
    return '请检查网络和订阅地址。也可直接粘贴文章链接、文字或截图。'
  }
  if (read?.at) return '上次识别 ' + read.read + ' 条 · 新增记录 ' + read.added + ' 份'
  if (ch.web && ch.latest != null && ch.status === '正常') return '最近检查 ' + ch.latest + ' 份新增'
  return ch.status === '尚未检查' ? '点击「更新补充来源」开始检查' : ch.status
}
function channels() {
  const rows = selected()
  if (!rows.length)
    return empty(
      'people',
      '还没有持续接收的来源',
      '可以选一个群窗口或添加公开合集。随时可以粘贴补充。',
      btn('wx-join', '查找微信窗口', 'people', 'main'),
    )
  return (
    '<div class="wx-list">' +
    rows
      .map((ch) => {
        const read = panel.readings[ch.id]
        const bad = problem(ch)
        const summary = sourceNote(ch, read)
        const stamp = bad ? (ch.last ? '上次成功 ' + fmt(ch.last) : '尚未成功读取') : fmt(ch.at)
        return (
          '<div class="wx-line"><div class="wx-symbol">' +
          ico(ch.web ? 'resume' : read ? 'people' : 'folder', 19) +
          '</div>' +
          '<button class="wx-body" ' +
          A('wx-items', ch.id) +
          '><b>' +
          h(ch.name) +
          '</b><small class="' +
          (bad ? 'wx-error' : '') +
          '">' +
          h(summary) +
          '</small></button>' +
          '<div class="wx-facts">' +
          badge(ch.status, bad ? 'amber' : ch.status === '正常' || ch.status === '已检查' ? 'green' : '') +
          '<small>' +
          h(stamp) +
          '</small></div>' +
          '<button class="wx-units" ' +
          A('wx-today', ch.id) +
          '>今日 +' +
          countToday(ch.id) +
          '</button>' +
          iconbtn(
            ch.web ? 'channel-detail' : ch.kind === '群窗口' ? 'wx-join' : 'wx-advanced',
            '管理来源',
            'tune',
            '',
            ch.id,
          ) +
          '</div>'
        )
      })
      .join('') +
    '</div>'
  )
}
function articleNote(row) {
  if (row.state === '完成') return ''
  let note = friendly(row.error || '').replace(/，一小时后重试$|，暂停至 \d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/, '')
  if (!row.fillable) return '链接不可直接读取，请粘贴岗位正文或截图。'
  if (row.retryAt) {
    if (note.includes('已暂停至')) note = '网站限制访问'
    return (note ? note + ' · ' : '') + fmt(row.retryAt) + ' 后自动重试（北京时间）'
  }
  if (row.state === '待补录') return note || '请打开原文，粘贴未收录的岗位文字或截图。'
  return note
}
function articles() {
  const list = [...panel.articles].sort((a, b) => (a.state === '完成') - (b.state === '完成') || b.id - a.id)
  if (!list.length)
    return empty(
      'resume',
      '还没有公众号文章',
      '复制一篇招聘文章的公开链接，可一次粘贴多篇。',
      btn('add', '粘贴微信内容', 'clip', 'main', 'wechat'),
    )
  return (
    '<div class="wx-list">' +
    list
      .slice(0, limit)
      .map((row) => {
        const note = articleNote(row)
        return (
          '<div class="wx-line"><div class="wx-symbol">' +
          ico('link', 18) +
          '</div>' +
          '<div class="wx-body"><b>' +
          h(row.first || row.source) +
          '</b><small>' +
          h(row.via) +
          ' · ' +
          h(fmt(row.at)) +
          (row.manual ? ' · 手动补录' : '') +
          '</small>' +
          (note ? '<small class="wx-error">' + h(note) + '</small>' : '') +
          '</div>' +
          badge(row.state, row.state === '完成' ? 'green' : row.state === '待采集' ? '' : 'amber') +
          '<div class="wx-ops">' +
          (row.ids.length ? btn('wx-jobs', row.ids.length + ' 份岗位', '', 'sm', row.id) : '') +
          (row.fillable ? btn('wx-fill', row.ids.length ? '补截图' : '补原文', 'plus', 'sm', row.id) : '') +
          (row.open ? iconbtn('wx-open', '打开公众号原文', 'ext', '', row.id) : '') +
          (row.fillable && (row.attempts || row.retryAt || row.state === '待补录')
            ? iconbtn('retry-article', '重新检查公众号文章', 'refresh', '', row.id)
            : '') +
          '</div></div>'
        )
      })
      .join('') +
    '</div>' +
    more(list)
  )
}
function more(list) {
  return list.length > limit
    ? '<div class="wx-more">' +
        btn('wx-more', '查看更多（剩余 ' + (list.length - limit) + '）', 'down', 'sm') +
        '</div>'
    : ''
}
function messages() {
  const list = all()
  if (!list.length)
    return (
      '<div class="wx-empty"><div class="wx-page-art"><desk-object kind="library" aria-hidden="true"></desk-object></div><b>等第一份微信岗位进来</b><p>群消息、文章和截图会汇总到这里，重复原文只保留一份。</p>' +
      btn('add', '粘贴微信内容', 'clip', '', 'wechat') +
      '</div>'
    )
  return (
    '<div class="wx-list">' +
    list
      .slice(0, limit)
      .map((j) => {
        const a = j.arrival
        const text = a?.status === 'all' ? a.label : termNames[a?.status]
        return (
          '<button class="wx-line" ' +
          A('wx-review', j.id) +
          '><div class="wx-symbol">' +
          ico(j.channel === data().public ? 'resume' : j.channel === data().paste ? 'clip' : 'chat', 18) +
          '</div>' +
          '<div class="wx-body"><b>' +
          h(j.role) +
          '</b><small>' +
          h(source(j.channel)?.name || '微信') +
          ' · ' +
          h(fmt(j.arrived)) +
          '</small></div>' +
          '<span class="term-note ' +
          a?.status +
          '">' +
          h(text) +
          '</span>' +
          badge(j.state === '待勘误' ? '待核对' : j.state, j.state === '待发' ? 'green' : '') +
          ico('right', 16) +
          '</button>'
        )
      })
      .join('') +
    '</div>' +
    more(list)
  )
}
function render() {
  const w = data()
  const watch = panel?.watch || state.data.watch
  const articleCount = w.pending + w.needs
  const tabsHtml = tabs(
    [
      ['jobs', '收到的岗位'],
      ['articles', '公众号文章' + (articleCount ? ' · ' + articleCount : '')],
      ['channels', '来源状态'],
    ],
    'wx-tab',
    tab,
  )
  const tools =
    tab === 'jobs'
      ? arrow('wx-list', '今日新增 ' + w.today.length, 'today')
      : tab === 'articles'
        ? arrow('wx-feed', '添加合集或订阅')
        : arrow('page', '全部渠道', 'source')
  const statuses =
    tab === 'channels'
      ? watchSources(watch) +
        (selected().length ? '<h3 class="ww-secondary-title">补充来源</h3>' + channels() : '')
      : ''
  region().innerHTML = `<section class="frame page wx-page">
    <div class="split wx-top"><div>${chatEmblem()}
      <div><h1>微信收件台</h1><p>群聊、公众号与手动补充的岗位汇总在这里。</p></div></div>
      <div class="wx-ops">${btn('add', '粘贴微信内容', 'clip', '', 'wechat')}</div>
    </div>
    ${watchIntro(watch)}
    ${supplements(w)}
    <section class="card wx-stream">
      <div class="split wx-switch">${tabsHtml}${tools}</div>
      <div class="wx-content">${tab === 'jobs' ? messages() : tab === 'articles' ? articles() : statuses}</div>
    </section>
    <div class="split wx-bottom"><small>${ico('lock', 14)}只检查授权来源。图片、受限文章和历史消息可粘贴补充。</small>
      ${arrow('wx-help', '获取帮助')}
    </div></section>`
}
export const wx = {
  enter(p) {
    tab = ['jobs', 'articles', 'channels'].includes(p.tab) ? p.tab : 'jobs'
    limit = p.limit || 24
  },
  capture() {
    return { tab, limit }
  },
  async paint(change) {
    const token = ++revision
    const next = await rpc('wx-panel')
    if (token !== revision || state.page !== 'wx') return
    panel = next
    const y = window.scrollY
    render()
    if (!change) window.scrollTo(0, y)
  },
}
function section(v) {
  if (state.page !== 'wx') return jump('wx', { tab: v })
  tab = v
  limit = 24
  render()
  $('.wx-stream')?.scrollIntoView({ block: 'nearest' })
  $('.wx-switch button.active')?.focus({ preventScroll: true })
}
async function pull() {
  const w = data()
  if (!w.active && (!w.pending || w.pending === w.waiting)) {
    if (state.page !== 'wx') await jump('wx')
    if (w.waiting || w.needs) {
      section('articles')
      return toast(
        w.waiting
          ? '下一次自动重试在 ' + fmt(w.nextRetry) + ' 之后，也可以单篇重试。'
          : '这些文章需要粘贴原文或截图。',
      )
    }
    return act['wx-watch']()
  }
  if (busy()) return toast('微信检查正在进行')
  if (state.page !== 'wx') await jump('wx')
  await refresh(await rpc('wx-pull'))
  toast('已开始检查微信来源')
}
function showJobs(ids, caption) {
  if (!ids.length) return toast('这个范围暂时没有新增岗位')
  return jump('review', { id: ids[0], ids, scope: 'group', order: 'keep', caption, keepStep: true })
}
function row(id) {
  return panel.articles.find((a) => a.id === +id)
}
function wxHelp() {
  sheet({
    title: '怎样收齐微信里的岗位？',
    content: `<div class="wx-help">
      <h3>先在主窗口设置名单</h3>
      <p>登录 Windows 微信，群聊不用单独开窗。填写完整群名或备注，程序会在微信内查找。若找不到，可将目标群置顶并展开左栏。公众号请先关注，再填写「公众号」列表里的完整名称。只添加有权读取的来源。</p>
      <h3>检测、试读和检查全部</h3>
      <p>检测只列出当前可选来源，不收录正文。保存名单后可试读当前群或已打开的公众号文章，不切换会话。公众号列表只做检测。</p>
      <p>检查全部或空闲巡检会把微信切到前台，在微信搜索框查找名单、切换会话，可能打开公众号原文、将未读标为已读。请等检查结束再操作微信。</p>
      <h3>补充方式</h3>
      <p>独立群窗口、通知和群聊导出可以继续使用。公众号也可以通过公开合集或获授权的 RSS / Atom 订阅更新。单篇推文直接粘贴链接即可。</p>
      <h3>正文或图片没有读到</h3>
      <p>微信版本、窗口布局和系统权限会影响可读范围。可复制文字，或用 Win + Shift + S 截图后粘贴，补录后核对邮箱和日期。</p>
    </div>`,
    footer: btn('sheet-close', '知道了', '', 'main'),
  })
}

async function connect(search = false) {
  const f = await rpc('wx-panel')
  const prev = f.connect['独立群窗口名单']
  const existing = new Set(prev)
  const kept = new Set(f.connect['独立群窗口'] ? prev : [])
  let report = null,
    reading = false
  const ctx = sheet({
    title: '补充方式 · 独立群窗口',
    hint: '请先在微信中把内推群单独打开，保持窗口可见。只勾选允许读取的群。',
    content:
      '<div class="wx-connect"><div class="wx-guide"><span>' +
      ico('people', 22) +
      '</span><div><b>查找已打开的独立窗口</b><p>查找时只列窗口名。保存后每分钟检查所选窗口里可见的消息。</p></div>' +
      btn('wx-find', '查找窗口', 'search', 'sm') +
      '</div>' +
      '<div id="wx-find-message" role="status"></div><div id="wx-candidates"></div><details class="wx-manual"><summary>手动加入窗口名</summary><div class="row"><input id="wx-title" type="text" autocomplete="off" maxlength="100" placeholder="按窗口完整标题填写，含标题内人数" aria-label="独立群窗口标题">' +
      btn('wx-insert', '添加', 'plus', 'sm') +
      '</div></details>' +
      '<div class="wx-disclaimer">只读取能识别的可见文字和公开链接，不读取聊天数据库。重名窗口会跳过，图片和受限卡片请粘贴补充。</div></div>',
    footer:
      btn('wx-alt', '通知与导出', '', 'fine') +
      '<div class="fill"></div>' +
      btn('sheet-close', '取消') +
      btn('wx-save', '保存并更新', 'check', 'main'),
    start: '[data-go=wx-find]',
  })
  const find = (s) => $(s, ctx.shade)
  const manual = new Set()
  function show() {
    const names = [...new Set([...existing, ...manual, ...kept, ...(report?.names || [])])]
    if (!ctx.shade.isConnected) return
    const html = names
      .map((n, k) => {
        const detected = report?.names?.includes(n)
        const label = detected
          ? '窗口可见'
          : manual.has(n)
            ? '手动加入'
            : report
              ? '本次未找到'
              : existing.has(n)
                ? '已保存'
                : '未确认可见'
        return (
          '<label><input type="checkbox" value="' +
          k +
          '" ' +
          (kept.has(n) ? 'checked' : '') +
          '><span>' +
          h(n) +
          '</span><small class="' +
          (detected ? 'wx-on' : '') +
          '">' +
          label +
          '</small></label>'
        )
      })
      .join('')
    const block = find('#wx-candidates')
    block.innerHTML = names.length
      ? '<div class="split wx-candidate-head"><b>选择需要的群</b><small id="wx-selected"></small></div>' +
        html
      : ''
    const update = () => {
      if (find('#wx-selected')) find('#wx-selected').textContent = '已选 ' + kept.size + ' / 12'
      const save = find('[data-go=wx-save]')
      save.disabled = reading || (!kept.size && !prev.length) || kept.size > 12
      save.textContent = kept.size ? '保存并更新' : '停用群窗口'
    }
    update()
    for (const box of $$('input', block))
      box.onchange = () => {
        const name = names[+box.value]
        if (box.checked) kept.add(name)
        else kept.delete(name)
        update()
      }
  }
  ctx.discover = async () => {
    if (reading) return
    const status = find('#wx-find-message')
    const go = find('[data-go=wx-find]')
    report = null
    go.disabled = reading = true
    status.innerHTML = '<span class="wx-progress"><i></i>正在查找微信窗口…</span>'
    show()
    try {
      const r = await rpc('wx-discover')
      if (!ctx.shade.isConnected) return
      report = r
      status.textContent = !r.running
        ? '尚未发现 Windows 微信。请启动并登录后再查找。'
        : [
            r.names.length
              ? '找到 ' + r.names.length + ' 个可选窗口。'
              : '还没有找到可读的独立群窗口。请将群从主窗口单独打开。',
            r.minimized ? '有窗口已最小化，请恢复。' : '',
            r.ambiguous ? '已跳过重名或列表不明确的窗口。请只保留一个同名窗口后再查找。' : '',
            r.unsupported ? '部分窗口不可读，可使用通知、导出或粘贴。' : '',
            r.overflow ? '窗口较多，请关闭不需要的独立窗口。' : '',
          ]
            .filter(Boolean)
            .join('')
    } catch (e) {
      status.textContent = friendly(e?.message || '查找失败') + '。也可使用「通知与导出」或直接粘贴。'
    } finally {
      go.disabled = reading = false
      show()
    }
  }
  ctx.insert = () => {
    const field = find('#wx-title')
    const n = field.value.trim()
    if (!n) return toast('填写要读取的群窗口标题', true)
    if (kept.size >= 12 && !kept.has(n)) return toast('最多同时读取 12 个群窗口', true)
    manual.add(n)
    kept.add(n)
    field.value = ''
    show()
  }
  find('#wx-title').addEventListener('keydown', (e) => {
    if (!e.isComposing && e.key === 'Enter') {
      e.preventDefault()
      ctx.insert()
    }
  })
  ctx.saveWx = async () => {
    if (reading) return
    if (!kept.size && !(await check('停用已选群窗口？', '已接收的岗位和通知设置都会保留。', '停用'))) return
    if (ctx !== top()) return
    const changes = { 独立群窗口: !!kept.size, 独立群窗口名单: kept.size ? [...kept] : prev }
    const snap = await rpc('configure', { section: 'connect', data: changes, version: f.version })
    ctx.done()
    await refresh(snap)
    if (!kept.size) return toast('群窗口已停用，其他来源不受影响')
    await section('channels')
    if (!busy()) await pull()
    else toast('已保存，本轮结束后按新名单检查')
  }
  show()
  if (search) await ctx.discover()
}
async function feed() {
  const f = await rpc('wx-panel')
  const ctx = sheet({
    title: '补充方式 · 合集与订阅',
    hint: '适用于定期更新的公开合集，或你已获授权的 RSS / Atom 订阅。',
    content:
      '<div class="wx-form"><label>来源名称<input autofocus id="wx-alias" maxlength="50" autocomplete="off" placeholder="例如，投研实习内推"></label>' +
      '<label>合集或订阅地址<input id="wx-url" type="password" autocomplete="new-password" maxlength="2000" spellcheck="false" placeholder="https://…"></label>' +
      '<div id="wx-type" role="status"></div><div class="wx-disclaimer">只有公众号名称时，请在「微信主窗口」设置名单。此处地址会保存在本机，请勿粘贴登录口令或含凭据的链接。</div></div>',
    footer:
      btn('wx-to-paste', '只有单篇文章？', '', 'fine') +
      '<span class="fill"></span>' +
      btn('sheet-close', '取消') +
      btn('wx-save-feed', '添加并更新', 'plus', 'main'),
  })
  const get = (id) => val(id, ctx.shade)
  function type() {
    try {
      const u = new URL(get('#wx-url'))
      if (u.protocol !== 'https:' || u.username || u.password) return 'invalid'
      return u.hostname === 'mp.weixin.qq.com'
        ? u.pathname === '/mp/appmsgalbum'
          ? 'album'
          : 'single'
        : 'feed'
    } catch {
      return 'invalid'
    }
  }
  const input = $('#wx-url', ctx.shade)
  input.oninput = () => {
    const k = type()
    $('#wx-type', ctx.shade).textContent = !get('#wx-url')
      ? ''
      : {
          album: '公开合集 · 保存后定期检查新文章',
          single: '单篇文章可以直接导入，无需添加订阅',
          feed: '将作为 RSS / Atom 订阅检查，请确认此地址可供订阅。',
          invalid: '请填写完整的 HTTPS 地址',
        }[k]
    $('[data-go=wx-save-feed]', ctx.shade).textContent = k === 'single' ? '转到粘贴' : '添加并更新'
  }
  ctx.toPaste = () => {
    const text = type() === 'single' ? get('#wx-url') : ''
    ctx.done()
    return act.add({ wechat: true, text })
  }
  ctx.saveFeed = async () => {
    if (type() === 'single') return ctx.toPaste()
    if (!get('#wx-alias')) return toast('请给这个来源起一个便于辨认的名称', true)
    const res = await rpc('wx-feed', { name: get('#wx-alias'), url: get('#wx-url'), version: f.version })
    ctx.done()
    await refresh(res.snapshot)
    await section('channels')
    if (!busy()) await pull()
    else toast('已添加，将在下一轮更新时检查')
  }
}
actions({
  'wx-join': () => connect(!data().windows),
  'wx-pull': pull,
  'wx-feed': feed,
  'wx-find': () => top()?.discover?.(),
  'wx-insert': () => top()?.insert?.(),
  'wx-save': () => top()?.saveWx?.(),
  'wx-to-paste': () => top()?.toPaste?.(),
  'wx-save-feed': () => top()?.saveFeed?.(),
  'wx-help': wxHelp,
  'wx-advanced': () => jump('source', { tab: 'connect' }),
  'wx-alt': () => {
    top()?.done()
    return jump('source', { tab: 'connect' })
  },
  'wx-articles': () => section('articles'),
  'wx-list': (v) => {
    const ids = v === 'today' ? data().today : data().ids
    if (!ids.length && state.page !== 'wx') return jump('wx')
    return showJobs(ids, v === 'today' ? '微信今日新增' : '微信岗位')
  },
  'wx-tab': section,
  'wx-more': () => {
    limit += 24
    render()
  },
  'wx-open': async (id) => {
    const url = await rpc('extra-link', { id: +id, kind: 'article' })
    return openUrl(url, +id, 'article')
  },
  'wx-jobs': (id) => showJobs(row(id).ids, '公众号文章'),
  'wx-fill': (id) => attachArticle(row(id)),
  'wx-today': (id) =>
    showJobs(
      data().today.filter((uid) => byId(uid)?.channel === id),
      '本来源今日新增',
    ),
  'wx-items': (id) =>
    showJobs(
      all()
        .filter((j) => j.channel === id)
        .map((j) => j.id),
      source(id)?.name || '微信',
    ),
  'wx-review': (id) =>
    jump('review', {
      scope: 'group',
      order: 'keep',
      id: +id,
      ids: all().map((j) => j.id),
      caption: '微信收件台',
      keepStep: true,
    }),
})
