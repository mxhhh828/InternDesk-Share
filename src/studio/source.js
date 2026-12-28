import {
  state,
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
  iconbtn,
  arrow,
  empty,
  region,
  actions,
  rpc,
  jump,
  toast,
  onInput,
  onChange,
  num,
  refresh,
  setData,
  labelDate,
} from './ui.js'
import { close, copy, sheet, top, check, input } from './layers.js'
import { miniGrid } from './plan.js'
import { scanLine, sources, statusClass, sourceIcon } from './home.js'
import { native } from './commands.js'
import { openUrl } from './review.js'
import { attachArticle } from './add.js'

let tab = 'all',
  extra = null,
  details = null,
  loaded = 0,
  connectDirty = false,
  touched = '',
  historyKey = ''
export function resetSource() {
  state.group = '全部'
  state.sort = 'added'
  state.direction = -1
  state.screen = 0
}
function showConnect(c) {
  const list = (key, title, caption, example, toggle) => `<section class="card pad">
 <div class="split section-title"><div class="hgroup"><div class="dotbox green">${ico('chat', 18)}</div><h2>${title}</h2></div>
 <label class="switch"><input type="checkbox" id="${toggle}" data-action="connect" ${c[toggle] ? 'checked' : ''}><span></span>启用</label></div>
 <p class="dim paragraph">${h(caption)}</p>
 <textarea class="names" data-action="connect" id="${key}" aria-label="${title}名单" spellcheck="false" placeholder="${h(example)}">${h(c[key].join('\n'))}</textarea>
 <small class="dim">只匹配完整名称，每行一个。留空时不会读取。</small>
 </section>`
  return `<div class="connect-grid">
 ${list('微信通知名单', '微信通知', '处理你指定的群聊或公众号发来的新通知。微信和 Windows 都需要允许显示通知正文。', '示例　金融行业实习内推群', '读取系统通知')}
 ${list('独立群窗口名单', '独立群窗口', '把群聊单独打开，尝试读取该窗口中可见的消息。被折叠的历史记录或纯图片可能读不到。', '示例　优质行研实习交流群', '独立群窗口')}
 </div>
 <div class="card pad folder-card"><h3>群聊导出目录</h3>
 <p class="paragraph dim">把有权使用的群消息按日期导出。程序会自动读取这个文件夹里的 TXT、MD、CSV、TSV、JSON 和 JSONL。</p>
 <div class="row"><input type="text" class="fill" id="archive-dir" data-action="connect" aria-label="群聊导出目录" placeholder="选择一个专门存放群聊导出的文件夹" value="${h(c['群聊导出目录'])}">${btn('choose-chat', '选择目录', 'folder')}</div></div>
 <div class="split connect-bottom"><div class="row">${btn('request-notice', '检查系统通知权限', 'bell') + btn('manage-rules', '自动入队规则', 'tune') + btn('native', '更多设置', 'more', '', 'feeds')}</div>
 <div class="row"><small class="dim" id="connect-hint"></small>${btn('save-chat', '保存接入设置', 'check', 'main')}</div></div>`
}
function extraRows(list, issue) {
  if (!list.length)
    return empty(
      issue ? 'circle' : 'link',
      issue ? '没有未处理的采集异常' : '还没有单独补录的文章',
      issue
        ? '如果某个入口需要验证或无法读取，会保留在这里。'
        : '补充公开链接后，可以在这里打开提取出的岗位。',
      btn('add', '补充 JD', 'plus', 'sm'),
    )
  return `<div class="extra-rows">${list
    .map((r) => {
      const a = issue ? extra.articles.find((x) => x.id === r.article) : r
      const open = r.open ? iconbtn('visit-extra', '打开原网页', 'link', '', r.id) : ''
      const placed = a?.fillable ? btn('article-fill', '补原文', 'plus', 'sm main', a.id) : ''
      const ready = a?.state === '完成'
      const result = ready && !!a.ids.length
      const alert = issue || a?.state === '待补录'
      const desc = issue
        ? r.error
        : result
          ? [
              a.source,
              a.manual ? '手动补录' : '已读取',
              a.priority ? a.priority + ' 个优先' : '',
              a.todo ? a.todo + ' 个待核对' : '',
            ]
              .filter(Boolean)
              .join(' · ')
          : r.state + (r.attempts ? ' · 已尝试 ' + r.attempts + ' 次' : '')
      const action = issue
        ? btn('resolve', '标为已处理', 'check', 'fine sm', r.id) + placed
        : result
          ? btn(
              'article-jobs',
              '查看 ' + a.ids.length + ' 个岗位',
              'arrow',
              'sm ' + (a.todo ? 'main' : ''),
              a.id,
            )
          : !ready
            ? (r.attempts || alert ? btn('retry-article', '重试', 'refresh', 'sm', r.id) : '') + placed
            : badge('已读取', 'green')
      return `<div class="split article-item">
      <div class="dotbox ${alert ? 'amber' : ready ? 'green' : 'violet'}">${ico(alert ? 'warn' : ready ? 'check' : 'link')}</div>
      <div class="fill"><b class="select">${h(result ? a.first + (a.ids.length > 1 ? ' 等' : '') : r.source)}</b>
      <p title="${h(desc)}">${h(labelDate(r.at))} &nbsp;·&nbsp; ${h(desc)}</p></div>
      <div class="row">${open}${action}</div>
      </div>`
    })
    .join('')}</div>`
}
import { heading, turnPanel } from './movement.js'

function footprints() {
  const d = state.data
  const busy = d.active.filter((x) => x !== '邮箱')
  const dates = d.channels.filter((s) => s.web && s.status !== '已停用')
  const bad = dates.filter((s) => s.attention)
  const root = region()
  const scroll = window.scrollY
  const main =
    tab === 'connect'
      ? showConnect(extra.connect)
      : tab === 'all'
        ? `<section class="card pad channels-full" id="source-card">${sources(d, true)}</section>`
        : `<section class="card pad"><div class="split section-title"><h2>${tab === 'issues' ? '采集异常' : '文章读取记录'}</h2>
 ${btn('add', '手动补录', 'plus', 'sm')}</div>
  <p class="section-hint dim">${tab === 'issues' ? '可直接补原文，关联成功后异常自动清除。需登录或验证时请在原应用处理。' : '最近 200 篇。点查看岗位继续核对，无法读取时可在原记录上补入文字或截图。'}</p>
 ${extraRows(tab === 'issues' ? extra.issues : extra.articles, tab === 'issues')}</section>`
  root.innerHTML = `<section class="page frame">
  <div class="headbar">${heading('source','采集渠道',scanLine(d) || (busy.length ? badge('正在采集 '+busy.join(' · '),'green',true) : badge('每 '+d.stats.interval+' 分钟','',true)),
    tab==='connect'?'这里是补充来源。群和公众号名单、空闲巡检请到「微信主窗口」设置。':tab==='issues'?'先看异常原因，已有原文可直接补录。':tab==='articles'?'查看文章里的岗位，缺少原文时可从这里补录。':bad.length?bad.length+' 个入口需要留意，点状态查看原因。':'点新增数量查岗位，点来源旁的箭头打开原站。')}
 <div class="row">${btn('manage-rules', '自动入队规则', 'tune', 'fine') + btn('collect', busy.length ? '采集中' : '立即采集', 'refresh', 'fine ' + cx(busy.length, 'spin'), null, busy.length ? 'disabled' : '') + btn('new-source', '添加渠道', 'plus', 'fine')}</div></div>
 <div class="channels-top">
 <div class="split">
   <button class="hgroup channel-jump" ${A('channel-set',bad.length?'需留意':'网站')} title="${bad.length?'只看需留意的来源':'查看公开网站'}"><div class="dotbox ${bad.length?'amber':'green'}">${ico('web',22)}</div><div><small>正常入口 ${ico('right',12)}</small><strong>${d.sourceOk} / ${d.sourceCount}</strong></div></button>
   <button class="hgroup channel-jump" ${A('jobs','新增')} title="查看所选日期内的新增岗位"><div class="dotbox violet">${ico('stack',22)}</div><div><small>${h(d.period)}新增岗位 ${ico('right',12)}</small><strong>${num(d.sets['新增']?.length || 0)}</strong></div></button>
   <button class="hgroup channel-jump" ${A('channel-set','recent')} title="按本轮新增排序"><div class="dotbox">${ico('clock',22)}</div><div><small>上次完整采集 ${ico('right',12)}</small><strong>${h(labelDate(d.stats.scan))}</strong></div></button>
   <button class="hgroup channel-jump" ${A('channel-set','微信与补充')} title="查看补充目录与群消息"><div class="dotbox">${ico('chat',22)}</div><div><small>补充新增 ${ico('right',12)}</small><strong>${num(d.channels.filter(ch=>!ch.web).reduce((sum,ch)=>sum+(ch.added||0),0))}</strong></div></button></div></div>
 <div class="split across">
 ${tabs(
   [
     ['all', '全部渠道'],
     ['connect', '微信与群聊'],
     ['articles', '补充文章'],
     ['issues', '采集异常 ' + extra.issues.length],
   ],
   'source-tab',
   tab,
   'cardtab',
 )}
 ${
   tab === 'all'
     ? tabs(
         [
           [1, '今天'],
           [7, '近 7 天'],
           [30, '近 30 天'],
         ],
         'period',
         state.day,
         'cardtab',
       )
      : tab === 'connect' ? arrow('join-chat', '微信主窗口') : ''
 }</div>
 ${extra.missing.length && tab === 'all' ? `<div class="split notice green more-sites"><span class="row">${ico('spark')}可再接入 ${extra.missing.length} 个内置招聘渠道</span>${btn('restore-sources', '选择渠道', 'plus', 'sm')}</div>` : ''}
 ${main}
 ${tab === 'all' ? `<div class="split bottomnote"><span>点来源看岗位，点状态看历史和重查。区间会影响新增和已发，待核对与待发始终显示当前值。</span>${arrow('native', '高级采集设置', 'feeds', 'ext')}</div>` : ''}
 </section>`
  window.scrollTo(0, scroll)
}
export const sourcePane = {
  capture() {
    return { tab }
  },
  async leaving() {
    if (connectDirty && !(await check('尚未保存', '这次编辑的微信接入设置还未保存。', '放弃修改')))
      return false
    connectDirty = false
    return true
  },
  enter(p) {
    tab = p.tab || 'all'
    resetSource()
    if (p.view==='recent')state.sort='latest'
    else if(['需留意','网站','微信与补充'].includes(p.view))state.group=p.view
    connectDirty = false
    extra = null
  },
  async paint(change) {
    if (connectDirty) return
    const rev = ++loaded
    const more = await rpc('source-extra')
    if (state.page !== 'source' || rev !== loaded || connectDirty) return
    extra = more
    footprints()
  },
}
function historyRows(info) {
  const rows = info.history
  if (!rows.length) return empty('history', '暂无检查记录', '开始采集后会显示本轮的处理量、耗时和结果。')
  return `<section class="batches">${rows
    .map(
      (row) => `<article>
  <div class="split"><div class="row">${badge(row.status, row.status === '正常' ? 'green' : 'amber')}<b>${h(row.started.slice(0, 16).replace('T', ' '))}</b></div><small class="dim">${row.seconds} 秒</small></div>
  <p class="dim">检查 ${num(row.examined)} &nbsp;·&nbsp; 已见 ${num(row.cached)} &nbsp;·&nbsp; 解析 ${row.posts} &nbsp;·&nbsp; 优先 ${row.priority} &nbsp;·&nbsp; 异常 ${row.errors}</p>
  ${row.note ? `<p>${h(row.note)}</p>` : ''}${row.problem ? `<p class="clay">${h(row.problem)}</p>` : ''}
  ${row.nd ? arrow('batch-jobs', '查看本轮新增 ' + row.nd + ' 个岗位', row.batch) : '<small class="dim">本轮没有新增岗位</small>'}</article>`,
    )
    .join('')}</section>`
}
async function channelDetails(id) {
  const ch = source(id)
  const info = await rpc('source-detail', { id })
  details = { ch, info }
  const paused = ch.status === '已停用',
    busy = state.data.active.includes('网页')
  const tabTitle = ch.web ? '采集记录' : '本机来源'
  const content = `<div class="split source-intro"><div class="row">${sourceIcon(ch)}${badge(ch.status, statusClass(ch), true)}
 <small class="dim">${h(ch.kind)} · ${h(ch.at ? labelDate(ch.at) : '尚无检查时间')}</small></div>
 <div class="row">${ch.openable ? btn('source-open', '原站', 'ext', 'sm', id) : ''}${ch.web ? btn('rename-source', '改名', 'edit', 'sm', id) : ''}</div></div>
 ${miniGrid([
   ['本轮新增', ch.latest ?? '—'],
   [state.data.period + '新增', ch.added ?? '—'],
   ['待核对', ch.review],
   ['待投递', ch.ready],
 ])}
 ${ch.references?.length ? `<div class="source-credits split"><span class="dim">同一岗位已在其他出处收录，未重复计入新增。</span>${arrow('source-references', state.data.period + '同岗补充 ' + ch.references.length, id)}</div>` : ''}
 ${info.cooldown ? `<section class="notice muted">${ico('clock')}<div><b>${h(info.cooldown)}</b><p>暂缓期间仍可核对已收录的岗位。之后会在下一轮巡检中重新检查。</p></div></section>` : ''}
 <div class="section-title split"><h3>${tabTitle}</h3>${arrow('source-jobs', '首次收录 ' + ch.total, id)}</div>
 ${ch.web ? historyRows(info) : `<section class="notice muted">${ico('info')}补充目录、群通知和粘贴内容按实际入库计数。订阅与网站才有按批次的检查记录。</section>`}`
  sheet({
    object: 'source',
    title: ch.name,
    hint: info.description,
    content,
    footer: ch.web
      ? btn('toggle-channel', paused ? '启用' : '暂停此渠道', paused ? 'play' : 'pause', 'fine', id) +
        '<i class="fill"></i>' +
        btn('source-review', '核对岗位', 'jobs', '', id) +
        btn('recheck', info.cooldown ? '访问暂缓' : busy ? '采集中' : '单独重查', info.cooldown ? 'clock' : 'refresh', 'main', id, paused || busy || info.cooldown ? 'disabled' : '')
      : btn('source-jobs', '查看岗位', 'jobs', '', id) + btn('source-config', '接入设置', 'gear', 'main', id),
  })
}
async function newSource() {
  const dialog = sheet({
    object:'add',
    title: '添加采集渠道',
    size: 'narrow',
    hint: '网站内容需能公开读取。公众号可贴单篇推文，也可接入你有权使用的 RSS 或 Atom 订阅。',
    stay: true,
    content: `<div class="col source-form">
 <label>渠道类型${select(
   'add-mode',
   [
     ['列表', '公开招聘列表'],
     ['文章', '单篇文章 / 公众号推文'],
     ['订阅', 'RSS / Atom 订阅'],
   ],
   '列表',
   '渠道类型',
 )}</label>
 <label>显示名称<input id="source-alias" maxlength="26" placeholder="如 中信证券研究所"></label>
 <label>HTTPS 网址<input id="new-url" type="url" spellcheck="false" autocomplete="off" placeholder="https://"></label>
 <label id="list-match">标题包含任一关键词<input id="source-key" placeholder="实习、行研、投研、研究助理"></label>
 <small class="dim" id="source-help">公开列表只跟随同站职位链接。复杂的登录页、动态搜索页请改用原文补充。</small></div>`,
    footer: btn('sheet-close', '取消') + btn('save-new-source', '保存渠道', 'check', 'main'),
  })
  dialog.version = (await rpc('source-extra')).version
}

async function writeSource(action, fields, version) {
  const res = await rpc('source-edit', { action, ...fields, version })
  close()
  connectDirty = false
  await refresh(res.snapshot)
  toast(action === 'new' ? '渠道已添加，可单独采集' : '已保存渠道设置')
  if (res.new && source(res.new)) await channelDetails(res.new)
}
function restore() {
  sheet({
    object:'source',
    title: '内置招聘渠道',
    hint: '只补充你选中的入口，已接入或已暂停的来源保持不变。',
    content: `<div class="check-sources">${extra.missing.map((row) => `<label><input type="checkbox" value="${h(row.id)}" checked><span><b>${h(row.name)}</b> ${badge(row.kind)}<p>${h(row.desc)}</p></span></label>`).join('')}</div>`,
    footer: btn('sheet-close', '取消') + btn('save-source-list', '接入选中的渠道', 'check', 'main'),
  })
}
async function resolutions(id) {
  const row = extra.issues.find((r) => r.id === Number(id))
  if (!row) return
  if (
    !(await check('标为已处理', '补充过原文或确认可以略过后再标记。不会删除台账或原始文件。', '标为已处理'))
  )
    return
  await refresh(await rpc('resolve', { id: row.id, key: row.key }))
  toast('已更新异常记录')
}
function markDirty() {
  connectDirty = true
  const v = $('#connect-hint')
  if (v) {
    v.textContent = '有未保存的修改'
    v.dataset.unsaved = 'yes'
  }
}
onInput.connect = markDirty
onChange.connect = markDirty
onChange['add-mode'] = (e) => {
  const k = e.value
  $('#list-match').style.display = k === '列表' ? '' : 'none'
  $('#new-url').type = k === '订阅' ? 'password' : 'url'
  $('#source-help').textContent =
    k === '订阅'
      ? '订阅地址会写入本机设置文件。请不要转发包含私人链接的配置。'
      : k === '文章'
        ? '只读取该文章的公开正文。需验证时可改用截图或文字。'
        : '只跟随同站职位链接。多个关键词可用顿号分开。'
}
async function saveChat() {
  const arr = (k) =>
    $('#' + k)
      .value.split('\n')
      .map((s) => s.trim())
      .filter(Boolean)
  const checked = (k) => $('#' + k).checked
  const data = {
    微信通知名单: arr('微信通知名单'),
    独立群窗口名单: arr('独立群窗口名单'),
    读取系统通知: checked('读取系统通知'),
    独立群窗口: checked('独立群窗口'),
    群聊导出目录: $('#archive-dir').value.trim(),
  }
  if (
    (data['独立群窗口'] || (data['读取系统通知'] && data['微信通知名单'].length)) &&
    !(await check(
      '启用选定的微信入口',
      '请确认以上名单和目录是可以读取的招聘信息来源。只处理你指定的入口，原文保存在本机。',
      '保存',
    ))
  )
    return
  const snap = await rpc('configure', { data, section: 'connect', version: extra.version })
  connectDirty = false
  await refresh(snap)
  toast('微信与群聊接入设置已保存')
}
actions({
  'source-tab': (k) => jump('source', { tab: k }),
  'channel-set': async (view) => {
    if (tab!=='all') return jump('source',{tab:'all',view,keepStep:true})
    resetSource()
    if(view==='recent')state.sort='latest'
    else state.group=view
    footprints()
    const table=$('#source-card')
    turnPanel(table)
    const anchor=view==='recent'?table?.querySelector('[data-go="reorder"][data-v="latest"]'):table?.querySelector('[data-go="scope"].active')
    anchor?.focus({preventScroll:true})
    if(table?.getBoundingClientRect().top>window.innerHeight*.59)table.scrollIntoView({block:'start'})
  },
  'channel-detail': channelDetails,
  'source-references': (id) => {
    const ch = source(id)
    if (!ch?.references?.length) return toast('暂无同岗补充')
    if (top()) close()
    return jump('review', {
      ids: ch.references,
      scope: 'group',
      id: ch.references[0],
      caption: ch.name + ' · 同岗补充',
    })
  },
  'source-review': (id) => {
    close()
    return jump('review', { channel: id, scope: '待勘误' })
  },
  'source-jobs': (id) => {
    close()
    return jump('review', { channel: id, scope: '渠道全部' })
  },
  'source-config': (id) => {
    close()
    // 主窗口与同名独立群共用来源，单独接入的旧窗口仍回补充设置。
    if (id === 'unlinked/weixin' || id.startsWith('公众号/') ||
        (id.startsWith('群窗口/') && state.data.watch?.groups?.includes(source(id)?.name)))
      return jump('wx', { tab: 'channels' })
    return id === 'local/mail'
      ? jump('settings', { tab: 'account' })
      : id === 'local/paste' || id === 'local/files'
        ? jump('source', { tab: 'articles' })
        : jump('source', { tab: 'connect' })
  },
  'batch-jobs': async (batch) => {
    const ids = await rpc('batch', { batch })
    const name = details.ch.name
    close()
    return jump('review', {
      ids,
      scope: 'group',
      caption: '本轮新增',
      channel: details.ch.id,
      sourceName: name,
    })
  },
  'rename-source': async (id) => {
    const name = await input(
      '修改渠道名称',
      '仅改变工作台显示名。清空可恢复默认名称。',
      details.info.alias || details.ch.name,
      '保存',
      26,
    )
    if (name != null) await writeSource('rename', { id, name }, details.info.version)
  },
  'toggle-channel': async (id) => {
    if (
      details.ch.status !== '已停用' &&
      !(await check(
        '暂停采集',
        '该渠道的自动待发稿将重新核对。人工已确认的申请仍会按原安排处理。',
        '暂停此渠道',
      ))
    )
      return
    await writeSource('toggle', { id }, details.info.version)
  },
  recheck: async (id) => {
    const a = await rpc('channel-work', { channel: id })
    close()
    toast('正在检查 ' + source(id).name)
    await refresh()
  },
  'new-source': newSource,
  'save-new-source': async () =>
    writeSource(
      'new',
      {
        mode: $('#add-mode').value,
        url: $('#new-url').value,
        name: $('#source-alias').value,
        include: $('#source-key').value,
      },
      top().version,
    ),
  'restore-sources': restore,
  'save-source-list': () =>
    writeSource(
      'restore',
      { ids: $$('.check-sources [type=checkbox]:checked').map((e) => e.value) },
      extra.version,
    ),
  resolve: resolutions,
  'article-jobs': (id) => {
    const a = extra.articles.find((x) => x.id === +id)
    if (a?.ids.length)
      return jump('review', { ids: a.ids, id: a.ids[0], scope: 'group', caption: '文章内的岗位' })
  },
  'article-fill': (id) => {
    const a = extra.articles.find((x) => x.id === +id)
    if (a?.fillable) return attachArticle(a)
    toast('文章状态刚有变化，正在刷新')
    return refresh()
  },
  'visit-extra': async (id) => {
    const row = (tab === 'issues' ? extra.issues : extra.articles).find((item) => item.id === +id)
    const kind = tab === 'issues' ? 'issue' : 'article'
    const url = await rpc('extra-link', { id: +id, kind })
    if (row) await openUrl(url, +id, kind)
  },
  'retry-article': async (id) => {
    await rpc('article-retry', { id: +id })
    toast('已加入文章读取队列')
    await refresh()
  },
  'request-notice': async () => {
    await rpc('notice-access')
    toast('Windows 通知权限可用')
  },
  'choose-chat': async () => {
    const dir = await rpc('choose-chat')
    if (dir && $('#archive-dir')) {
      $('#archive-dir').value = dir
      markDirty()
    }
  },
  'save-chat': saveChat,
})
