import {
  act,
  h,
  $,
  $$,
  ico,
  A,
  btn,
  arrow,
  badge,
  empty,
  state,
  actions,
  byId,
  source,
  count,
  set,
  onKey,
  onInput,
  onChange,
  hooks,
  rpc,
  jump,
  refresh,
  toast,
  fail,
  region,
} from './ui.js'
import { sheet, check, close, top, closeAll, copy } from './layers.js'
import { tasks } from './home.js'
import { flush, openUrl } from './review.js'
import { hasInput } from './add.js'
export async function native(panel, id) {
  if (state.page === 'review') await flush()
  await rpc('native', { panel, id })
}
function definitions() {
  return sheet({
    object:'insight',
    title: '这些数字怎么算',
    hint: '按北京时间统计。选今天、近 7 天、近 30 天，都会包含当天。',
    content: `<dl class="help-notes">${[
      [
        '新增岗位',
        '按首次入库日期统计，包含 JD 和第三方公开列表线索。重复原文只计一次，旧群消息单列，备选和不符合偏好的岗位也记入。公开线索只有摘要，需在原页自行核实。',
      ],
      [
        '来源与本轮',
        '同一岗位归最先入库的渠道。本轮是该入口最近一次新入库的岗位数。一篇有多个岗位时，每个岗位单列。',
      ],
      ['优先岗', '按申请人的机构与岗位方向判断。招聘方偏好的学历、年级、要求实习时长不会单独拦截。'],
      ['待核对', '仍需处理且尚未明确过期的岗位，含需网申、格式或邮箱待确认。推迟到明天的记录也保留在这里。'],
      ['待投递', '已排进队列的申请。发送前还要核实历史记录、截止时间、资料、上限与开关。'],
      ['已发出', '区间内由 SMTP 服务器接受的申请。手工提交、邮件发送结果待核实和退信单独记录。'],
      ['回信待办', '含自动回复、疑似退信和未匹配线索。通知助理后仍需标记处理。没有查信记录时显示横线。'],
    ]
      .map(([a, b]) => `<dt>${h(a)}</dt><dd>${h(b)}</dd>`)
      .join('')}</dl>`,
    footer: btn('sheet-close', '知道了', '', 'main'),
  })
}
export async function closeDesk() {
  if ($('#ask-to-close')) return
  const live = state.data?.active || []
  const editing =
    $('input[type=password]')?.value || hasInput() || $('#edit-step')?.value || $('[data-unsaved=yes]')
  const session = sheet({
    object:'handoff',
    title: '离开投递台',
    hint: '最小化后，点 Windows 通知区的纸飞机可重新打开。',
    size: 'narrow',
    stay: true,
    content: `<div id="ask-to-close"><p>电脑保持开机、联网时，后台可继续采集、查信和执行已开启的投递任务。</p>
  ${editing ? '<div class="notice">当前有编辑中的内容，退出前请先保存。</div>' : ''}
  ${live.length ? `<div class="notice muted">${ico('clock')}正在处理${h(live.join('、'))}。退出时会等当前步骤结束。</div>` : ''}</div>`,
    footer:
      btn('sheet-close', '取消') +
      btn('quit-now', '退出程序', '', '', null, editing ? 'disabled' : '') +
      btn('send-tray', '最小化到托盘', 'down', 'main'),
  })
}
async function sendTray() {
  if (state.page === 'review') await flush()
  await rpc('tray')
  close()
}
async function quitNow() {
  if (state.page === 'review') await flush()
  const d = await rpc('exit')
  closeAll()
  region().innerHTML = `<div class="opening"><img width="42" src="mark.svg" alt=""><strong>正在安全退出</strong><p>${d?.length ? '正在等' + h(d.join('、')) + '完成当前步骤…' : '正在关闭本机台账…'}</p></div>`
  $('#global').innerHTML = ''
}
function allTasks() {
  const d = state.data
  const control = sheet({
    object:'handoff',
    title: '当前待办',
    hint: '先处理面试、临近截止和结果不明的申请，再处理常规任务。',
    content: tasks(d, true),
  })
}
export function grouped() {
  const groups = state.data.groups
  sheet({
    object:'review',
    title: '同一收件人的岗位',
    hint: '对比工作内容，挑选更想申请的岗位。收起其他草稿不会触发投递。',
    content: groups.length
      ? `<section class="pick-list">${groups
          .map(
            (ids) =>
              `<button ${A('show-compare', ids[0])}><div class="dotbox violet">${ids.length}</div><div class="fill"><b>${h(byId(ids[0]).role)}</b><p class="ellipsis">${h(
                ids
                  .slice(1, 4)
                  .map((i) => byId(i).role)
                  .join(' · '),
              )}</p></div>${ico('right')}</button>`,
          )
          .join('')}</section>`
      : empty('stack', '没有需要比较的岗位'),
  })
}
async function route(i) {
  const x = state.data.todo[Number(i)]
  if (!x) return
  if (top()) close()
  const [base, ...tail] = x.target.split('/')
  const w = tail.join('/')
  if (base === '岗')
    return jump('review', { scope: { 优先勘误: 'focus', 临期勘误: 'soon' }[w] || w.replace(/^分类\//, '') })
  if (base === '信') return jump('reply', { filter: w })
  if (base === '跟进') return jump('reply', { agenda: w })
  if (x.target === '页/5') return jump('source', { tab: 'issues' })
  if (x.target === '页/3' || base === '渠道')
    return jump('source', { tab: base === '渠道' ? 'all' : 'connect' })
  if (x.target === '页/2' || x.target === '页/6')
    return jump('settings', {
      tab:
        x.target === '页/6'
          ? 'health'
          : x.title.includes('助理')
            ? 'friend'
            : x.title.includes('邮箱')
              ? 'account'
              : 'plan',
    })
  if (base === '预演') return jump('plan')
  if (base === '同邮箱') return grouped()
  if (base === '采集') return act.collect()
  return jump('settings')
}
async function pause() {
  const resume = state.data.stats.paused
  if (
    resume &&
    !(await check('解除暂停', '如果已开启自动投递，程序会在下一个有效窗口继续发出申请。', '解除暂停'))
  )
    return
  const data = await rpc('suspend', { pause: !resume, confirmed: resume })
  await refresh(data)
  toast(resume ? '已解除暂停，请核对实投开关' : '已暂停投递。查信和提醒仍会继续。')
}
async function start(op, text) {
  if (op === 'mail' && !state.data.stats.mail) {
    return jump('settings', { tab: 'account' })
  }
  const active = await rpc(op)
  if (Array.isArray(active)) state.data.active = active
  toast(text)
  await refresh()
}
const commands = [
  ['list', '今日安排', 'workday', '', '助理 开工 待办 任务 交接'],
  ['spark', 'AI 助手', 'assistant', '', '工作台 智能助手 Agent 选岗 AI 问答 查询 润色'],
  ['lock', 'AI 与保险箱', 'settings-tab', 'ai', 'API OpenAI Codex 密钥 授权 Agent 密码'],
  ['copy', '复制 AI 接入提示词', 'ai-setup-copy', '', 'Codex WorkBuddy 配置 联网 故障 排障'],
  ['list', '按组连续核对', 'choose-round', '', '邮件 网申 分组 材料 线索 5 10 今日'],
  ['edit', '从优先岗位开始', 'jobs', 'focus', '行研 投研 校对'],
  ['list', '处理剩余岗位', 'jobs', 'tasks', '待核对 勘误 收件箱'],
  ['plus', '补充 JD', 'add', '', '添加 推文 公众号 群聊 链接 截图'],
  ['mail', '回信与跟进', 'page', 'reply', '面试 通知'],
  ['grid', '岗位库 · 分类浏览', 'library-mode', 'cards', '行研 投研 机构 买方 卖方 一级 二级 行业 分类'],
  ['table', '岗位库 · 列表', 'library-mode', 'list', '排序 筛选 表格'],
  ['kanban', '岗位库 · 进度看板', 'library-mode', 'board', '状态 进度 跟进'],
  ['calendar', '岗位库 · 截止日历', 'library-mode', 'calendar', '截止 跟进 日期'],
  ['send', '投递队列与预演', 'page', 'plan', '待发 排期 顺序'],
  ['stack', '同邮箱对比', 'groups', '', '重复 选岗'],
  ['star', '收藏的岗位', 'jobs', 'marked', '星标'],
  ['calendar', '跟进日程', 'schedule', '', '面试 时间'],
  ['calendar','选择到岗时间','term-pick','','日期 寒假 暑假 春季 秋季 实习时间 目标 期间 筛选'],
  ['mail','微信收件台','page','wx','内推群 订阅号 微信群 公众号 粘贴 截图 合集'],
  ['chart','数据总览','page','overview','图表 指标 趋势 来源 每日汇总'],
  ['web', '采集渠道', 'page', 'source', '列表 网站'],
  ['chart', '投递反馈', 'page', 'insight', '复盘 统计'],
  ['copy', '今日交接单', 'digest', '', '总结 日报'],
  ['gear', '设置与外观', 'page', 'settings', '主题 夜间 账号 邮箱 助理 自动投递'],
  ['tune', '自动入队规则', 'manage-rules', '', '来源 放行 名单 已确认 招聘邮箱 群聊'],
  ['star', '岗位偏好', 'writing-open', 'direction', '行业 机构 排除 方向 偏好'],
  ['spark', '试写求职信', 'writing-open', 'voice', '修改 语气 个人经历 历史 参考 申请信'],
  ['edit', '批量更新草稿', 'bulk-open', '', '批量 重写 资料'],
  ['resume', '管理简历版本', 'resume-manager', '', 'PDF 校对 更换'],
  ['folder', '打开补充目录', 'open-drop', '', '导入 目录 文件'],
  ['resume', '查看当前简历', 'open-pdf', '', 'PDF 附件'],
  ['resume','使用手册','open-guide','','教程 帮助 入门 说明书 快捷键'],
  ['lock', '备份与换机', 'native', 'backup', '导出 迁移'],
]
let cmdCursor = 0
function commandItems(q = '') {
  const key = q.trim().toLowerCase()
  const found = []
  const test = (s) => s.toLowerCase().includes(key)
  const d = state.data
  const local=[]
  if(d.companion?.includes('practice'))local.push(['jobs','离线练习','open-practice','','新手 示例 样例 教程 模拟 回信'])
  if(d.companion?.includes('handover'))local.push(['resume','交接首页','open-handover','','视频 演示 速览 助理 入门 交接包'])
  for (const [icon, title, op, v, extra] of [...commands,...local])
    if (test(title + ' ' + extra)) found.push({ icon, title, op, v, type: '操作' })
  if (key)
    for (const j of d.jobs) {
      if (test(j.role) || '#' + j.id === key || String(j.id) === key)
        found.push({ icon: 'jobs', title: j.role, op: 'one', v: j.id, type: '#' + j.id + ' · ' + j.lane })
      if (found.length >= 22) break
    }
  if (key)
    for (const ch of d.channels.filter((ch) => test(ch.name)).slice(0, 5))
      found.push({ icon: 'web', title: ch.name, op: 'channel', v: ch.id, type: '渠道' })
  const box = $('#cmd-results')
  if (!box) return
  box.innerHTML = found.length
    ? found
        .map(
          ({ icon, title, op, v, type }, i) =>
            `<button class="${i === 0 ? 'hot' : ''}" ${A('cmd-go', op)} data-param="${h(v)}">${ico(icon, 17)}<span class="fill ellipsis">${h(title)}</span><small>${h(type)}</small>${ico('ext', 14)}</button>`,
        )
        .join('')
    : empty('search', '没有找到匹配项', '试试机构、岗位、#编号或功能名称')
  cmdCursor = 0
}
onInput['cmd-input'] = (el) => commandItems(el.value)
function search() {
  const box = sheet({
    title: '快速查找',
    size: 'searchbox',
    content: `<div class="row palette">${ico('search', 21)}<input autocomplete="off" spellcheck="false" type="search" placeholder="搜索功能、岗位、渠道或 #编号" id="cmd-input"><kbd>Esc</kbd></div><div id="cmd-results"></div>`,
    footer: '<div class="cmd-key row"><kbd>↑ ↓</kbd>选择 &nbsp; <kbd>Enter</kbd>打开</div>',
  })
  commandItems()
  const field = $('#cmd-input')
  field.addEventListener('keydown', (e) => {
    if (e.isComposing || e.keyCode === 229) return
    const opts = $$('#cmd-results button')
    if (!opts.length) return
    if (e.key === 'Enter') {
      e.preventDefault()
      opts[cmdCursor]?.click()
      return
    }
    if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return
    e.preventDefault()
    cmdCursor = (cmdCursor + (e.key === 'ArrowUp' ? -1 : 1) + opts.length) % opts.length
    opts.forEach((item, i) => item.classList.toggle('hot', i === cmdCursor))
    opts[cmdCursor].scrollIntoView({ block: 'nearest' })
  })
}
onKey.push((e) => {
  if (e.ctrlKey && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    search()
    return true
  }
  if (e.key === 'F5') {
    e.preventDefault()
    refresh()
      .then(() => toast('已刷新本机数据'))
      .catch(fail)
    return true
  }
  if (
    e.key === 'Escape' &&
    state.page !== 'home' &&
    !$('.review.zen') &&
    !['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)
  ) {
    e.preventDefault()
    hooks.back().catch(fail)
    return true
  }
  return false
})
actions({
  'open-pdf': () => rpc('open', { kind: 'pdf' }),
  'open-drop': () => rpc('open', { kind: 'drop' }),
  'open-guide': () => rpc('open', { kind: 'guide' }),
  'open-practice': () => rpc('open', {kind: 'practice'}),
  'open-handover': () => rpc('open', {kind:'handover'}),
  'job-schedule': (id) => jump('reply', { job: +id, agenda: '进行中' }),
  'more-job': (id) => native('record', Number(id)),
  native: (panel) => native(panel),
  classic: async () => {
    if (state.page === 'review') await flush()
    await rpc('classic')
  },
  schedule: () => jump('reply', { agenda: '进行中' }),
  tray: closeDesk,
  'quit-now': quitNow,
  'send-tray': sendTray,
  'source-open': (id) => rpc('source-link', { id }).then((url) => openUrl(url, id, 'source')),
  one: (id) => jump('review', { id: +id, scope: '全部' }),
  search,
  'cmd-go': (op, b, e) => {
    const v = b.dataset.param
    close()
    return act[op](v, b, e)
  },
  groups: grouped,
  'show-compare': (id) => {
    close()
    return act.compare(id)
  },
  todo: allTasks,
  route: route,
  definitions: definitions,
  pause,
  collect: () => start('collect', '开始检查网站、补充目录和已接入的微信入口'),
  mail: () => start('mail', '正在查信，有待通知的回信会发给已登记的助理'),
  refresh: () => refresh(),
})
