import {
  state,
  appearance,
  h,
  $,
  $$,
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
  onChange,
  num,
  refresh,
  onKey,
  count,
  labelDate,
} from './ui.js'
import { close, copy, sheet, check, top } from './layers.js'
let tab = 'health',
  epoch = 0,
  model,
  saving = false,
  logQuery = '',
  logKind = '全部'
import { vaultPanel, mountVault, vaultDirty } from './ai_settings.js'
const sections = [
  ['health', '开始使用', 'list'],
  ['profile', '资料与简历', 'resume'],
  ['strategy', '偏好与写信', 'spark'],
  ['account', '163 邮箱', 'mail'],
  ['friend', '助理通知', 'bell'],
  ['plan', '定时投递', 'clock'],
  ['ai', 'AI 与保险箱', 'spark'],
  ['look', '外观与操作', 'sun'],
  ['system', '备份与工具', 'lock'],
  ['logs', '运行记录', 'history'],
]
const navigate = (label, k, icon = 'right') => arrow('settings-tab', label, k, icon)
const quiet = (title, sub, html, icon = '') =>
  `<div class="setting-line">${icon ? `<span class="dotbox">${ico(icon, 18)}</span>` : ''}<div class="fill"><b>${h(title)}</b>${sub ? `<p>${h(sub)}</p>` : ''}</div>${html}</div>`
const cap = (title, more = '') => `<div class="split section-title"><h2>${h(title)}</h2>${more}</div>`
const note = (text, cls = 'muted', symbol = 'info') =>
  `<div class="notice ${cls}">${ico(symbol)}<span>${h(text)}</span></div>`
const beijingUnix = (s) =>
  s && Number.isFinite(Number(s)) ? labelDate(new Date((Number(s) + 28800) * 1000).toISOString()) : ''
const done = (item) => ['就绪', '正常', '已开启', '已设置', '已同步', '已连接'].includes(item)
function steps() {
  const d = state.data,
    s = d.stats
  return [
    [
      'profile',
      '申请资料和简历',
      'resume',
      model.pdf && s.valid >= d.day && model.health[0][1] === '正常',
      s.valid < d.day ? '有效期已过' : model.pdf ? [model.data.年级,model.data.毕业,model.data.到岗+'到岗',model.data.时长].filter(Boolean).join(' · ') : '请添加 PDF',
      '查看资料',
    ],
    [
      'account',
      '连接 163 邮箱',
      'mail',
      s.mail && s.verified,
      s.verified ? '已通过收发测试' : s.mail ? '已加密保存，待验证' : '在本机保存客户端授权码',
      '连接邮箱',
    ],
    [
      'account',
      '同步历史申请',
      'stack',
      s.history && !s.incomplete && !model.historyRetry,
      s.history && !model.historyRetry
        ? '去重记录 ' + num(model.history) + ' 封' + (s.incomplete ? '，正在补查' : '')
        : '查信时读取已发送目录，避免重复申请',
      '同步记录',
    ],
    [
      'friend',
      '设置助理提醒',
      'bell',
      !!s.notify,
      s.notify
        ? s.notify + (s.digest ? '  ·  每天 ' + s.digest + ' 汇总' : '  ·  新回信提醒')
        : '留空时只在本机保留回信',
      '登记邮箱',
    ],
    [
      'plan',
      '启用定时投递',
      'send',
      s.sending && !s.paused,
      s.paused ? '已暂停' : s.sending ? s.ready : '可先在投递页预演 ' + count('待发') + ' 份申请',
      '查看安排',
    ],
  ]
}
function watchLabel(watch) {
  const n = (watch?.groups?.length || 0) + (watch?.accounts?.length || 0)
  if (n) return n + ' 个来源 · ' + (watch.enabled ? '空闲巡检已开' : '仅手动')
  return model.health.find(([title]) => title === '微信渠道')?.[1] === '已设置'
    ? '仅补充来源'
    : '设置接收名单'
}
function health() {
  const list = steps(),
    n = list.filter((s) => s[3]).length,
    next = list.find((x) => !x[3])
  const d = state.data
  const all = n === list.length
  const r = all
    ? ['投递安排已就绪', '查看队列', 'page', 'plan']
    : ['下一步，' + next[1], next[5], 'settings-tab', next[0]]
  return `<div class="setting-front">
 <section class="card pad">${cap('启用清单', '<span class="row">'+(d.companion?.includes('practice')?arrow('open-practice','离线练习',null,'ext'):'')+badge(n + ' / ' + list.length + ' 已就绪', all ? 'green' : 'violet')+'</span>')}
 <div class="progress-lines">${list
   .map(
     (
       [k, title, icon, ok, sub, verb],
       i,
     ) => `<button ${A('settings-tab', k)} class="${cx(ok, 'ok')} ${cx(list[i] === next, 'next')}">
 <div class="waypoint">${ok ? ico('check', 16) : i + 1}</div><div class="fill"><b>${h(title)}</b><p>${h(sub)}</p></div>${list[i] === next ? badge('下一步', 'violet') : ok ? badge(k==='profile'?'已填写':'已就绪', 'green') : ''}${ico('right', 16)}</button>`,
   )
   .join('')}</div></section>
 <div class="col"><section class="nightcard start-card">
 <div class="row"><i class="dot"></i>${h(d.stats.ready)}</div>
 ${next?.[0] === 'account' || next?.[0] === 'friend' ? '<paper-letter></paper-letter>' : `<folio-still data-material="${d.settings.theme}" data-index="2"></folio-still>`}
 <h2>${h(all ? r[0] : next[1])}</h2><p>${h(all ? '投递时会再次核对时效、重复和上限。' : next[4])}</p>${btn(r[2], r[1], 'arrow', 'main', r[3])}</section>
 <section class="card pad">${cap('运行检查', arrow('diagnose', '全部检查'))}
 <div class="checklist">${[
   [d.stats.last ? '上次查信' : '回信同步', d.stats.last ? labelDate(d.stats.last) : '待查信', 'account'],
   ['采集渠道', d.sourceOk + ' / ' + d.sourceCount + ' 正常', 'source'],
   ['微信主窗口', watchLabel(d.watch), 'connect'],
   ['下一窗口', d.stats.next || '未排期', 'plan'],
 ]
   .map(
     ([title, status, k]) =>
       `<button class="split" ${A(k === 'source' ? 'page' : k === 'connect' ? 'join-chat' : 'settings-tab', k)}><b>${h(title)}</b><small class="row dim">${h(status)}${ico('right', 13)}</small></button>`,
   )
   .join('')}</div></section></div></div>
 <div class="card pad set-extra">${quiet('需要交接给另一台电脑？', '可导出加密进度包。换机后请用新电脑的 Windows 用户重新授权。', navigate('备份与换机', 'system'), 'lock')}</div>`
}
const descField = (key, label, placeholder = '', type = 'text', extra = '') => {
  const v = model.data[key]
  return `<label class="form-field ${extra}"><span>${h(label)}</span><input autocomplete="off" spellcheck="false" data-action="setting-change" data-key="${h(key)}" type="${type}" ${type === 'number' ? 'min="1" step="1"' : ''} value="${h(Array.isArray(v) ? v.join('，') : v)}" placeholder="${h(placeholder)}"></label>`
}
const tick = (key, label) =>
  `<label class="switch"><input type="checkbox" data-key="${h(key)}" data-action="setting-change" aria-label="${h(label)}" ${model.data[key] ? 'checked' : ''}><span></span></label>`
function savebar() {
  return `<div class="setting-save"><small class="dim fill" id="save-hint">修改后可按 Ctrl + S 保存</small>${btn('set-cancel', '还原', '', '', null, 'disabled') + btn('set-submit', '保存更改', 'check', 'main', null, 'disabled')}</div>`
}
function profile() {
  const d = state.data,
    s = d.stats
  return `<div class="card pad">
 ${cap('个人资料', badge(s.valid < d.day ? '有效期已过' : '资料有效至 ' + s.valid, s.valid < d.day ? 'red' : 'green'))}
 <div class="form-grid grid3">
 ${[
   ['姓名', '姓名'],
   ['学校', '学校'],
   ['专业', '专业'],
   ['年级', '年级'],
   ['毕业', '毕业时间'],
   ['电话', '手机号', '', 'tel'],
 ]
   .map((a) => descField(...a))
   .join('')}</div>
 <div class="setting-group">${cap('实习安排', navigate('定时投递', 'plan'))}
 <div class="form-grid grid3">${[
   ['到岗', '到岗时间'],
   ['时长', '持续时间'],
   ['有效至', '申请资料有效至', '', 'date'],
   ['城市', '意向城市', '可留空'],
   ['每周', '每周出勤', '如 4 天，可留空'],
 ]
   .map((a) => descField(...a))
   .join('')}</div></div>
 ${note('留空的项目不会自动编造。若岗位要求必填，会在核对时提示。修改申请资料后，旧邮件需要重新核对。')}
 ${savebar()}</div>
 <section class="card pad set-extra">${cap('简历附件', model.pdf ? badge('PDF  ·  ' + Math.ceil(model.pdf / 1024) + ' KB', 'green') : '')}
 ${quiet(model.pdf ? '简历.pdf' : '未找到简历 PDF', model.optional ? '已附两处笔误的校对版本，初次使用沿用原件。可在版本管理中切换。' : '按各岗位要求生成附件名，保留 PDF 内容。', `<div class="row">${model.pdf ? btn('open-pdf', '预览', 'eye', 'sm') : ''}${btn('resume-manager', '管理版本', 'resume', 'sm')}</div>`, 'resume')}
 ${quiet('求职信素材', '按岗位选择经历。可以调整措辞与行业偏好。', navigate('调整素材', 'strategy'), 'edit')}</section>`
}
function strategy() {
  return `<section class="card pad">${cap('偏好与写信', badge('仅本机', 'green'))}
 <div class="strategy-grid">${[
   ['star', '岗位偏好', '调整优先方向、金融机构和排除词，预演每个岗位会如何分组。', '编辑方向', 'direction'],
   ['spark', '求职信试写', '选一条真实 JD，按岗位匹配经历。也可以参考过去的求职信。', '开始试写', 'voice'],
 ]
   .map(
     ([icon, name, about, verb, key]) =>
       `<article><div class="dotbox violet">${ico(icon, 22)}</div><h3>${name}</h3><p>${about}</p>${btn('writing-open', verb, 'arrow', 'main sm', key)}</article>`,
   )
   .join('')}</div>
 ${quiet('已生成的申请', '先查看变动，选中后才会改稿。手工编辑、临时保存与已投记录不参与批量更新。', btn('bulk-open', '批量更新', 'refresh', 'sm'), 'edit')}
 ${quiet('简历版本', '选择校对副本、新 PDF 或恢复留档。切换后会暂停投递，等你核对材料。', btn('resume-manager', '管理版本', 'resume', 'sm'), 'resume')}</section>
 <section class="card pad set-extra">${cap('投递要求')}
 ${quiet('自动入队规则', '管理已确认的招聘邮箱，为固定的群聊与订阅来源指定机构和收件人。', btn('manage-rules', '管理规则', 'tune', 'sm'), 'mail')}
 ${quiet('按招聘原文排版', '邮件主题、附件名和正文按招聘方格式生成。缺失的个人安排会提示核对。', navigate('个人安排', 'profile'), 'list')}
 ${quiet('按本人意向筛选', '优先考虑行研和投研。用人方提出的年级、实习期限不会单独导致排除。', navigate('发送范围', 'plan'), 'tune')}</section>`
}

function account() {
  const d = state.data,
    s = d.stats,
    busy = d.active.includes('邮箱'),
    ready = s.mail && s.verified
  const lock = busy ? 'disabled' : ''
  const verified = ready
    ? badge('登录正常', 'green', true)
    : badge(s.mail ? '待验证' : '未连接', 'amber', true)
  return `<section class="card pad">${cap('网易邮箱', verified)}
 <div class="mail-profile"><span class="dotbox violet">${ico('mail', 24)}</span>
 <div class="fill"><b>${h(model.data.邮箱)}</b><p>${ready ? '已于 ' + beijingUnix(model.stamp) + ' 验证 IMAP 和 SMTP' : '使用网易客户端授权码连接本机'}</p></div>
 ${s.mail ? btn('mail-test', '重新验证', 'refresh', 'sm', null, lock) + btn('account-clear', '断开连接', '', 'sm', null, lock) : ''}</div>
 <div class="mail-password">
 <div class="split"><b>${s.mail ? '更换客户端授权码' : '客户端授权码'}</b>${arrow('where-token', '授权码在哪里？', null, 'info')}</div>
 <div class="row"><input class="fill" id="mail-token" type="password" name="new-client-code" autocomplete="new-password" spellcheck="false" autocapitalize="none" maxlength="32" placeholder="粘贴网易生成的 16 位字母授权码" aria-label="客户端授权码" ${lock}>
 ${btn('account-link', busy ? '正在处理…' : '本机保存并验证', 'lock', 'main', null, lock)}</div>
 <small class="dim">请勿输入网页登录密码。使用当前 Windows 用户加密保存，验证时不发送邮件。</small></div>
 ${s.paused ? note('简历投递处于暂停状态。连接成功后，可去投递页解除暂停。', '') : ''}
 </section>
 <section class="card pad set-extra">${cap('历史去重与查信', badge(s.incomplete || model.historyRetry ? '待补查' : s.history ? '可去重' : '待同步', s.history && !s.incomplete && !model.historyRetry ? 'green' : 'amber'))}
 ${quiet('已记录 ' + num(model.history) + ' 封历史申请', model.histStamp ? '上次核对已发送目录  ' + beijingUnix(model.histStamp) + (model.noFolder ? '  ·  未发现该目录' : '') : '首次连接时检查近 120 天的已发送记录。', btn('native', '导入历史', 'upload', 'sm', 'history'), 'history')}
 ${quiet(s.last ? '上次查信  ' + labelDate(s.last) : '等待首次查信', '首次检查近 30 天。之后每 ' + s.lookup + ' 分钟查信，发现待通知的回信会提醒已登记的助理。', btn('mail', busy ? '查信中…' : '立即查信', 'mail', 'sm main', null, !s.mail || busy ? 'disabled' : ''), 'inbox')}
 ${model.noFolder && !model.manual && ready ? `<div class="notice">${ico('warn')}<div class="fill">邮箱未返回已发送目录。请先导入历史，确认过去的申请已全部记录。${arrow('history-ack', '确认历史已补齐')}</div></div>` : ''}
 ${model.manual && model.noFolder ? note('已由助理确认历史补齐。旧邮件未自动同步时，请继续手动补充。') : ''}
 </section>
 <div class="split setting-bottom"><small class="dim">邮件与简历只用于本机投递和跟进</small>${navigate('下一步，设置助理提醒', 'friend')}</div>`
}
function friend() {
  const d = state.data,
    s = d.stats
  return `<div class="setting-front friend-front"><section class="card pad">
 ${cap('通知助理', badge(s.notify ? '邮件提醒' : '仅本机', s.notify ? 'green' : '', true))}
 <div class="form-grid single">${descField('接收通知', '助理邮箱', '留空时仅记录在本机', 'email') + descField('助理日报时刻', '每日汇总时间 · 北京时间', '留空时不发日报', 'time')}</div>
 <div class="row quick-time">${btn('digest-time', '仅新回信', '', 'sm', '') + btn('digest-time', '17:30', '', 'sm', '17:30') + btn('digest-time', '20:00', '', 'sm', '20:00')}</div>
 ${note('保存助理邮箱后，程序会在查信时发送回信提醒。日报时间留空时不发汇总。更换地址会停止发往旧地址的待发通知。')}
 ${savebar()}</section>
 <div class="col"><section class="nightcard mail-demo"><div class="split"><div class="row">${ico('bell')}提醒示例</div><small>仅示意</small></div><h2>面试邀请</h2><p>行研实习生<br>请打开 163 邮箱，核对原信和回复期限。</p>
 <div class="mail-demo-line">${ico('lock', 16)}不转发原邮件和附件</div></section>
 <section class="card pad">${cap('交接方式', arrow('digest', '看今日摘要'))}
 ${quiet('收到提醒后', '先查看原信，再登记时间、提醒和下一步。', iconbtn('page', '查看回信', 'right', '', 'reply'))}
 ${quiet('日常检查', '每 ' + s.lookup + ' 分钟查信，电脑需保持联网。', navigate('调整', 'plan'))}</section></div></div>
 <section class="card pad set-extra">${quiet('本机提醒', '新回信线索和到期事项会在程序内提示。退到后台时，Windows 通知区只显示数量。', btn('alerts-setting', state.data.settings.alerts ? '已开启' : '已关闭', '', state.data.settings.alerts ? 'accent sm' : 'sm'), 'bell')}</section>
 ${!s.verified ? `<div class="notice set-extra">${ico('info')}<div class="fill">发出提醒前，先完成本机邮箱验证。</div>${navigate('连接邮箱', 'account')}</div>` : ''}`
}
function schedule() {
  const s = state.data.stats
  return `<section class="card pad">
  ${cap('投递安排', `<div class="row">${badge(s.ready, s.sending && !s.paused ? 'green' : 'amber', true)}${btn('startup-help', '电脑启动方式', 'clock', 'sm')}</div>`)}
 ${quiet('自动投递', '只按计划发送待发队列中的申请。关闭后仍可收集岗位、撰写邮件和查信。', tick('自动投递', '自动投递'), 'send')}
 ${quiet('仅自动投优先岗', '打开后，其他金融岗位需人工确认。已人工核对并加入待发的邮件仍按计划投递。', tick('仅自动投优先岗', '仅自动投优先岗'), 'star')}
 <div class="setting-group">
 ${cap('每个工作日', arrow('page', '预演投递', 'plan', 'calendar'))}
 <div class="form-grid grid3">
 ${descField('发送时刻', '发送时刻 · 北京时间', '如 09:00，14:05') + descField('窗口分钟', '每个窗口持续（分钟）', '', 'number') + descField('单日上限', '每天最多申请（份）', '', 'number')}</div>
  <div class="clock-slots" id="clock-preview"></div>
  <div id="queue-preview" role="status" aria-live="polite" class="clock-answer"></div></div>
 <div class="setting-group">${cap('自动检查')}
 <div class="form-grid grid3">${descField('查信分钟', '查信间隔（分钟）', '', 'number') + descField('抓取分钟', '网站采集间隔（分钟）', '', 'number') + descField('来源有效天数', '来源时效（天）', '', 'number')}</div></div>
 ${s.paused ? note('投递已暂停。保存后仍需到投递页解除暂停。', '') : !s.verified ? note('开启实投前，请先连接 163 邮箱。所有计划都需要电脑开机联网，程序保持运行。') : note('关闭窗口时选择最小化到托盘，电脑保持联网。错过时段会等下一个窗口，不会在深夜补发。')}
 ${savebar()}</section>
 <div class="split setting-bottom">${navigate('查信和去重设置', 'account')}${btn('set-suggest', '恢复推荐时段', 'undo', 'sm')}</div>`
}
function startHelp() {
  const data = model.startup
  if (!data) return
  const box = sheet({
    object:'settings',
    title: '电脑启动方式',
    hint: '选一种方式即可。这里只给出本机路径和操作步骤，不改系统设置。',
    content: '<div id="start-mode"></div>',
    footer: btn('sheet-close', '返回投递安排', '', 'main'),
  })
  box.startup = data
  renderStart('tray')
}
function renderStart(mode) {
  const box = top(),
    d = box?.startup
  const view = d && $('#start-mode', box.shade)
  if (!view || !['tray', 'once'].includes(mode)) return
  box.mode = mode
  const last = d.last
  const once = mode === 'once'
  const lastRun = last.at
    ? labelDate(last.at) +
      ' · ' +
      ({ done: '单次运行已结束', started: '有启动记录，尚无结束记录', error: '上次未完成，请看运行记录' }[
        last.outcome
      ] || '状态未知')
    : '本机尚无单次运行记录'
  const interval = 1
  const steps = once
    ? [
        '在任务计划程序里创建任务，选择当前 Windows 用户，并设为仅在该用户登录时运行。',
        '触发器选每天，从 00:00 开始，每 ' +
          interval +
          ' 分钟重复，持续 1 天。若上一次尚未结束，选择不启动新实例。',
        '操作选启动程序，按下面三栏填写。程序每次只处理已到时间的工作，邮件仍按北京时间和工作日排队。',
      ]
    : [
        '按 Win + R，输入 shell:startup，进入当前用户的启动文件夹。',
        '右键空白处，新建快捷方式。把下方整行粘贴到“对象的位置”，命名为投递台。',
        '下次登录后从通知区打开。平时关窗口选“最小化到托盘”，再次双击程序也能回到这个窗口。',
      ]
  const fields = once
    ? [
        ['program', '程序或脚本'],
        ['params', '添加参数'],
        ['folder', '起始位置'],
      ]
    : [['line', '快捷方式目标']]
  view.innerHTML = `<div class="split start-title">${tabs(
    [
      ['tray', '登录后最小化到托盘'],
      ['once', '任务计划程序'],
    ],
    'startup-mode',
    mode,
    'cardtab',
  )}
  ${badge(once ? '每 ' + interval + ' 分钟唤起' : '推荐 · 支持微信窗口', once ? 'violet' : 'green')}</div>
  <ol class="start-guide">${steps.map((t) => `<li>${h(t)}</li>`).join('')}</ol>
  <div class="launch-copy">${fields.map(([k, label]) => `<div class="row"><div class="fill"><small>${label}</small><code class="select">${h(d[mode][k])}</code></div>${btn('startup-copy', '复制', 'copy', 'sm', k)}</div>`).join('')}</div>
  ${once ? `<p class="start-status">${ico('history', 15)}${h(lastRun)}</p>` : ''}
  ${note((once ? '这里仅记录 --once 运行情况，具体结果请看各自页面。' : '') + '电脑需开机、联网并登录。微信空闲巡检需在「微信」单独开启，保持微信登录、电脑未锁屏，检查时会切换前台。移动程序后请更新路径。')}`
}
let previewTick,
  forecastNumber = 0
const calendarMinute = (iso) => iso.slice(5, 16).replace('-', '/').replace('T', ' ')
function schedulePreview(t) {
  const box = $('#queue-preview')
  if (!box) return
  clearTimeout(previewTick)
  const options = Object.fromEntries(
    ['发送时刻', '窗口分钟', '单日上限', '来源有效天数', '仅自动投优先岗'].map((k) => [k, t[k]]),
  )
  const serial = ++forecastNumber
  box.classList.add('working')
  previewTick = setTimeout(async () => {
    try {
      const f = await rpc('plan-preview', { options })
      if (!box.isConnected || serial !== forecastNumber) return
      const summary = f.first
        ? [
            f.days.length > 1
              ? calendarMinute(f.first).slice(0, 5) +
                ' 先投 ' +
                f.days[0][1] +
                ' 份，其余 ' +
                (f.all - f.held - f.days[0][1]) +
                ' 份顺延'
              : '可排 ' + (f.all - f.held) + ' 份',
            '预计 ' + calendarMinute(f.last) + ' 投完',
          ].join('，')
        : f.all
          ? '当前没有可排期的申请'
          : '还没有待发申请'
      const advisory = [
        f.preferred ? '可排期中含 ' + f.preferred + ' 份优先申请' : '',
        f.priority_only ? f.priority_only + ' 份非优先岗需要人工确认' : '',
        f.held > f.priority_only ? f.held - f.priority_only + ' 份另需处理' : '',
        f.overlap ? '重叠时间只算一次，每个窗口最晚到当日结束' : '',
      ]
        .filter(Boolean)
        .join(' · ')
      const reason = dirty() ? '按修改后的安排预演，保存后生效' : '按现有队列预演，每分钟最多一份'
      box.innerHTML = `<div class="split"><div class="row">${ico('calendar', 16)}<b>排期预演</b></div>${badge('完整工作日最多 ' + f.capacity + ' 份', 'green')}</div>
      <p>${h(summary)}。</p><small class="dim">${h(reason)}</small>${advisory ? `<small class="clay">${h(advisory)}</small>` : ''}`
    } catch (e) {
      if (box.isConnected && serial === forecastNumber)
        box.innerHTML = `<small class="clay">${h(e.message || '填写完整后可预演。')}</small>`
    } finally {
      if (box.isConnected && serial === forecastNumber) box.classList.remove('working')
    }
  }, 210)
}
function paintClock() {
  const box = $('#clock-preview')
  if (!box) return
  const t = readFields(),
    times = t.发送时刻,
    m = t.窗口分钟
  schedulePreview(t)
  const format = (n) => String(Math.floor(n / 60)).padStart(2, '0') + ':' + String(n % 60).padStart(2, '0')
  box.innerHTML =
    times.length && times.every((v) => /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(v)) && m >= 1 && m <= 1440
      ? times
          .sort()
          .map((v) => {
            const [a, b] = v.split(':').map(Number)
            return badge(v + ' – ' + format(Math.min(1440, a * 60 + b + m)), 'violet')
          })
          .join('') + '<small class="dim">多个时刻用逗号分隔</small>'
      : '<small class="clay">请检查 24 小时时刻并填写窗口时长</small>'
}
function looks() {
  const p = state.data.settings
  return `<section class="card pad">${cap('外观', badge('即时生效', 'green'))}
 <div class="looks">${[
   ['solar', '云白', '纯白、石墨与雾蓝'],
   ['paper', '书纸', '暖白与鼠尾草绿'],
   ['night', '夜航', '炭黑、银灰与月光蓝'],
 ]
   .map(
     ([
       id,
       title,
       des,
     ]) => `<button class="theme-pick ${cx(id === p.theme)}" ${A('theme', id)} aria-pressed="${p.theme === id}">
 <div class="theme-sample ${id}"><folio-still data-material="${id}"></folio-still><i></i><i></i><i></i></div><div class="split"><b>${title}</b>${p.theme === id ? ico('circle', 17) : ''}</div><small class="dim">${des}</small></button>`,
   )
   .join('')}</div>
 <div class="setting-group">${quiet(
   '显示大小',
   '按屏幕调整文字与界面。',
   tabs(
     [90, 95, 100, 105, 110, 120].map((z) => [z, z + '%']),
     'zoom',
     p.zoom,
   ),
 )}
 ${quiet('紧凑列表', '减小行间距，在一屏内浏览更多岗位。', btn('look-change', p.compact ? '已开启' : '已关闭', '', p.compact ? 'accent sm' : 'sm', 'compact'))}
 ${quiet('界面动效', '控制折纸动画、页面切换与操作反馈。', btn('look-change', p.motion ? '已开启' : '已关闭', '', p.motion ? 'accent sm' : 'sm', 'motion'))}</div>
 </section>
 <section class="card pad set-extra">${cap('键盘操作', arrow('search', '搜索功能', null, 'search'))}
 <div class="shortcut-grid">${[
   ['快速查找', 'Ctrl K'],
   ['补充 JD', 'Ctrl N'],
   ['粘贴招聘文字或截图', 'Ctrl V'],
   ['返回与前进', 'Alt ← / →'],
   ['刷新数据', 'F5'],
   ['关闭弹层', 'Esc'],
   ['保存配置', 'Ctrl S'],
 ]
   .map(([title, k]) => `<div class="split"><span>${title}</span><kbd>${k}</kbd></div>`)
   .join('')}</div></section>`
}

function system() {
  return `<section class="card pad">${cap('备份与换机')}
 ${quiet('加密进度包', '备份申请台账、跟进、暂存和设置。恢复前核对目标文件，授权码不能随包转移。', btn('native', '备份与恢复', 'lock', 'sm main', 'backup'), 'archive')}
 ${quiet('导出申请台账', '包含申请与联系信息，只交给可信的助理。', btn('native', '导出台账', 'download', 'sm', 'export'), 'jobs')}
 ${quiet('导出运行检查', '排查配置和运行状态。分享前请核对报告内容。', btn('native', '导出报告', 'download', 'sm', 'health-report'), 'info')}
 </section><section class="card pad set-extra">${cap('本机工具')}
 ${quiet('微信与补充', '管理主窗口名单与空闲巡检，也可用独立群窗口、通知或导出目录补充。', arrow('join-chat', '管理入口'), 'chat')}
 ${quiet('操作手册', '查看首次启动、勘误要点与投递流程。', arrow('open-guide', '打开手册', null, 'ext'), 'resume')}
 ${quiet('切到兼容窗口', '使用同一份台账。本次运行保留兼容界面，重启后回到工作台。', arrow('classic', '切换窗口'), 'stack')}</section>`
}
function renderLogs() {
  const match =
    /失败|错误|异常|需核实|未能|缺少|暂缓|中断|超时|暂停|拦截|过期|无法|待核实|重试|不可用|检查失败/
  const rows = model.logs.filter(
    (row) =>
      (logKind === '全部' || match.test(row.msg)) &&
      row.msg.toLowerCase().includes(logQuery.toLowerCase().trim()),
  )
  return rows.length
    ? `<div class="set-logs">${rows.map((m) => `<div class="set-log-line"><span class="dim">${h(labelDate(m.t))}</span><i class="dot ${cx(match.test(m.msg), 'alert')}"></i><p>${h(m.msg)}</p></div>`).join('')}</div>`
    : empty(
        'history',
        '没有符合条件的记录',
        logQuery ? '可尝试查找操作或渠道名称' : '这里保留最近 160 条运行记录。',
      )
}
function logs() {
  return `<section class="card pad">${cap('最近的操作', arrow('diagnose', '检查运行情况'))}<div class="split log-query">${tabs(
    ['全部', '需关注'].map((x) => [x, x]),
    'log-kind',
    logKind,
  )}<input type="search" id="log-filter" placeholder="搜索运行记录" value="${h(logQuery)}"></div><div id="sys-logs">${renderLogs()}</div></section>`
}
const blank = { ai:vaultPanel, health, profile, strategy, account, friend, plan: schedule, look: looks, system, logs }
import { heading } from './movement.js'
function draw() {
  const block = blank[tab] || health
  region().innerHTML = `<section class="page frame settings">
 <div class="headbar">${heading(({ai:'settings',profile:'library',account:'reply',friend:'handoff',strategy:'review',plan:'plan',system:'library',logs:'insight'})[tab]||'settings','设置',badge(sections.find(x=>x[0]===tab)?.[1]||'本机工作台','',true),({
    ai:'在本机管理助手连接和项目密钥。',health:'按顺序核对这台电脑的投递设置。',profile:'确认真实信息，更改后可批量更新草稿。',strategy:'按申请人的偏好筛选，按招聘要求准备材料。',account:'使用客户端授权码，先验证收发再同步历史。',friend:'只发送必要提醒，原信和附件留在邮箱。',plan:'先预演，再决定是否启用自动投递。',look:'调整这台电脑的显示与操作方式。',system:'换机时移交投递进度，新设备单独授权。',logs:'按时间检查采集、核对和收发记录。'
   })[tab])}
 <div class="row">${btn('open-guide', '使用手册', 'resume', 'fine') + btn('diagnose', '检查运行情况', 'circle', 'main')}</div></div>
 <div class="setting-layout"><aside class="settings-nav card"><span class="dim">工作偏好</span>${sections
   .map(
     ([k, title, icon], i) =>
       `${i === 6 ? '<span class="dim">应用</span>' : ''}<button ${A('settings-tab', k)} class="${cx(tab === k)}" ${tab === k ? 'aria-current="page"' : ''}>${ico(icon, 17)}<span class="fill">${h(title)}</span>${tab === k ? ico('right', 15) : ''}</button>`,
   )
   .join('')}</aside>
 <div id="setting-editor">${block()}</div></div></section>`
  if (tab === 'ai') mountVault()
  if (tab === 'plan') paintClock()
}
function readFields() {
  const out = {}
  for (const el of $$('#setting-editor [data-key]')) {
    const k = el.dataset.key
    out[k] =
      el.type === 'checkbox'
        ? el.checked
        : el.type === 'number'
          ? Number(el.value)
          : Array.isArray(model.data[k])
            ? [
                ...new Set(
                  el.value
                    .trim()
                    .split(/[\n，,、\s；;]+/)
                    .filter(Boolean),
                ),
              ]
            : el.value.trim()
  }
  return out
}
function changes() {
  return Object.fromEntries(
    Object.entries(readFields()).filter(([k, v]) => JSON.stringify(model.data[k]) !== JSON.stringify(v)),
  )
}
function dirty() {
  if (tab === 'ai') return vaultDirty()
  return !!$('#mail-token')?.value || !!Object.keys(changes()).length
}
function update() {
  const changed = dirty()
  $('#setting-editor').dataset.unsaved = changed ? 'yes' : 'no'
  for (const b of $$('.setting-save button')) b.disabled = saving || !changed
  const tip = $('#save-hint')
  if (tip) tip.textContent = changed ? '尚有修改未保存  ·  Ctrl + S' : '修改后可按 Ctrl + S 保存'
  if (tab === 'plan') paintClock()
}
async function leave() {
  if (saving) return false
  if (!dirty()) return true
  return !!(await check(
    '尚有修改未保存',
    '留在当前页面即可继续编辑，离开会清除本页未保存的内容。',
    '放弃并离开',
    { danger: true },
  ))
}
async function submit() {
  if (!model || saving || !dirty()) return
  const data = changes(),
    v = model.version,
    section = tab,
    actual = { ...model.data, ...data }
  for (const el of $$('#setting-editor [data-key]')) if (!el.reportValidity()) return
  if (section === 'plan' && data.自动投递) {
    if (!state.data.stats.verified || !state.data.stats.mail) {
      const schedule={...data}
      delete schedule.自动投递
      const hasChanges=Object.keys(schedule).length>0
      const proceed=await check('请先验证邮箱',
        (hasChanges?'可以先保存本页其他投递设置。':'')+
        '自动投递将保持关闭。连接邮箱、核对已发送记录后，可回到这里开启。',
        hasChanges?'保存安排，前往邮箱':'前往邮箱')
      if(!proceed)return
      if(hasChanges){
        saving=true
        update()
        try{
          const snap=await rpc('configure',{version:v,section:'plan',data:schedule,confirmed:false})
          savedClean()
          saving=false
          await refresh(snap)
          toast('投递安排已保存，自动投递仍关闭')
        }finally{
          saving=false
          if($('#setting-editor'))update()
        }
      }else draw()
      return jump('settings',{tab:'account'})
    }
    if (
      !(await check(
        '确认开启真实投递',
        `开启后，待发申请会在工作日 ${actual.发送时刻.join('、')} 起的 ${actual.窗口分钟} 分钟内发送，每日最多 ${actual.单日上限} 份。进入窗口时就有可能发信，请先核对队列和附件。`,
        '开启实投',
        {
          extra: `<div class="notice set-extra">${ico('send')}当前待发 ${count('待发')} 份 · ${state.data.stats.paused ? '仍需解除暂停' : '发送后无法撤回'}</div>`,
        },
      ))
    )
      return
  }
  if (section === 'friend' && actual.接收通知) {
    if (
      !(await check(
        '核对通知收件人',
        `回信和已开启的日程提醒将发往\n${actual.接收通知}\n${actual.助理日报时刻 ? '每天 ' + actual.助理日报时刻 + ' 额外发送汇总。' : '不发送每日汇总。'}\n请确认这是可信任的助理邮箱。`,
        '保存并启用',
      ))
    )
      return
  }
  saving = true
  update()
  try {
    const snapshot = await rpc('configure', { version: v, section, data, confirmed: true })
    savedClean()
    saving = false
    await refresh(snapshot)
    toast('已保存' + sections.find((x) => x[0] === section)[1])
  } finally {
    saving = false
    if ($('#setting-editor')) update()
  }
}
function savedClean() {
  const root = $('#setting-editor')
  if (root) {
    root.dataset.unsaved = 'no'
    root.dataset.saved = 'yes'
  }
}
async function paint(force = false) {
  const turn = ++epoch,
    initial = !$('#setting-editor'),
    submitted = $('#setting-editor')?.dataset.saved === 'yes'
  if (
    !force &&
    !initial &&
    !submitted &&
    (saving ||
      dirty() ||
      ($('#setting-editor')?.contains(document.activeElement) &&
        document.activeElement.matches('input,select,textarea')))
  )
    return
  if (tab==='ai' && !force && $('#ai-vault')) return
  const result = await rpc('settings')
  if (turn !== epoch || state.page !== 'settings') return
  if (!force && !initial && !submitted && dirty()) return
  model = result
  draw()
}
async function login() {
  const field = $('#mail-token'),
    token = field?.value.trim()
  if (!/^[a-zA-Z]{16}$/.test(token || '')) {
    field.focus()
    return toast('请使用网易邮箱生成的 16 位字母授权码', true)
  }
  if (
    state.data.stats.mail &&
    !(await check('更换本机授权', '以前的授权会被覆盖。如果已经启用自动投递，会同时暂停投递。', '更换并验证'))
  )
    return
  field.value = ''
  field.disabled = true
  update()
  saving = true
  try {
    const snap = await rpc('login', { token, version: model.version, confirmed: true })
    saving = false
    savedClean()
    await refresh(snap)
    toast('授权已加密，正在验证收发登录')
  } finally {
    saving = false
    field.disabled = false
  }
}
async function unhook() {
  if (
    !(await check(
      '断开本机邮箱',
      '清除本机保存的授权，并暂停自动投递。申请记录会保留，查信与邮件提醒将停止。',
      '断开连接',
      { danger: true },
    ))
  )
    return
  savedClean()
  await refresh(await rpc('unhook', { version: model.version, confirmed: true }))
  toast('已断开连接并暂停投递')
}
async function ack() {
  if (
    !(await check(
      '确认已核对过历史投递',
      '请确认以前的投递都已导入，或没有需要去重的历史邮件。确认后，即使找不到已发送目录，也允许按计划投递。',
      '确认历史已齐全',
    ))
  )
    return
  await refresh(await rpc('ack', { version: model.version, confirmed: true }))
}
async function style(payload) {
  const cfg = await rpc('appearance', payload)
  state.data.settings = cfg
  appearance(cfg)
  if (state.page === 'settings' && tab === 'look') draw()
}

function locateToken() {
  sheet({
    object:'reply',
    title: '获取 163 客户端授权码',
    hint: '只在当前电脑输入，不要把授权码发到聊天里或随便携包分享。',
    content: `<ol class="auth-steps">${[
      ['登录网易邮箱网页版', '进入设置，打开 POP3 / SMTP / IMAP 相关服务。'],
      ['开启 IMAP / SMTP', '按网页提示完成手机验证，申请生成客户端授权码。'],
      ['粘贴 16 位字母', '回到本机工作台，选择“本机保存并验证”。验证通过后，可立即查信。'],
    ]
      .map(
        ([title, label], i) =>
          `<li><span class="waypoint">${i + 1}</span><div><b>${h(title)}</b><p>${h(label)}</p></div></li>`,
      )
      .join('')}</ol>${note('网页版登录密码和客户端授权码用途不同。电脑交接时请在新机器单独授权。')}`,
    footer: btn('sheet-close', '知道了', '', 'main'),
  })
}
async function diagnose() {
  const data = await rpc('settings')
  // 邮箱异常、日报和文字放行都可能增减检查项，不能按行号跳转。
  const route = {
    简历附件: 'profile', 个人安排: 'profile',
    网易授权: 'account', 邮箱连接: 'account', 投递去重: 'account', 查收回信: 'account',
    助理通知: 'friend', 助理日报: 'friend',
    异常投递: 'queue', 投递开关: 'plan', 计划窗口: 'plan',
    网页采集: 'source', 微信渠道: 'wx', 文字放行: 'connect',
  }
  sheet({
    object:'settings',
    title: '运行检查',
    hint: '点开对应项目直接处理。检查只读取本机记录，不连接邮箱。',
    content: `<div class="pick-list set-diagnostics">${data.health.map(([title, value, why]) => `<button ${A('health-jump', route[title] || 'health')}><div class="fill"><div class="row"><b>${h(title)}</b>${badge(value, done(value) ? 'green' : /未|需|检查|失败|过期/.test(value) ? 'amber' : '')}</div><p>${h(why)}</p></div>${ico('right')}</button>`).join('')}</div>`,
    footer: btn('diagnostic-file', '导出检查', 'download') + btn('sheet-close', '完成', '', 'main'),
  })
}
function fieldSet(k, v) {
  const input = $('#setting-editor [data-key="' + k + '"]')
  if (!input) return
  input.value = v
  update()
}
onInput['setting-change'] = update
onInput['mail-token'] = update
onInput['log-filter'] = (el) => {
  logQuery = el.value
  $('#sys-logs').innerHTML = renderLogs()
}
onKey.push((e) => {
  if (state.page !== 'settings' || top()) return false
  if (tab === 'ai' && e.key === 'Enter' && e.target.id === 'vault-pin') {
    e.preventDefault()
    if (!e.repeat) $('[data-go=ai-unlock]')?.click()
    return true
  }
  if (e.key === 'Enter' && e.target.id === 'mail-token') {
    e.preventDefault()
    if (!e.repeat) $('[data-go=account-link]')?.click()
    return true
  }
  if (e.ctrlKey && e.key.toLowerCase() === 's') {
    e.preventDefault()
    if (!e.repeat) $(tab==='ai'?'[data-go=ai-save]':'[data-go=set-submit]')?.click()
    return true
  }
  return false
})
actions({
  'startup-help': startHelp,
  'startup-mode': renderStart,
  'startup-copy': (k) => {
    const box = top()
    if (!box?.startup || !['line', 'params', 'folder', 'program'].includes(k)) return
    return copy(box.startup[box.mode][k])
  },
  'settings-tab': (k) => jump('settings', { tab: k }),
  'alerts-setting': async (v, el) => {
    const enabled = !state.data.settings.alerts
    const snap = await rpc('window-prefs', { enabled })
    el.classList.toggle('accent', enabled)
    el.textContent = enabled ? '已开启' : '已关闭'
    await refresh(snap)
    toast(enabled ? '已开启本机提醒' : '已关闭本机提醒，查信和邮件通知保持不变')
  },
  'join-chat': () => jump('wx', { tab: 'channels' }),
  'set-submit': submit,
  'set-cancel': () => {
    if (!saving) draw()
  },
  'set-suggest': () => {
    fieldSet('发送时刻', '09:00，14:05')
    fieldSet('窗口分钟', '45')
  },
  'digest-time': (v) => fieldSet('助理日报时刻', v),
  'account-link': login,
  'account-clear': unhook,
  'history-ack': ack,
  'where-token': locateToken,
  'mail-test': async () => {
    await rpc('test')
    toast('正在测试登录，不发送邮件')
    await refresh()
  },
  theme: (v) => style({ theme: v }),
  zoom: (v) => style({ zoom: v }),
  'look-change': (k) => style({ [k]: state.data.settings[k] ? 'off' : 'on' }),
  diagnose,
  'diagnostic-file': () => {
    close()
    return rpc('native', { panel: 'health-report' })
  },
  'health-jump': (k) => {
    close()
    if (k === 'wx') return jump('wx', { tab: 'channels' })
    if (k === 'queue') return jump('plan')
    return k === 'source' || k === 'connect'
      ? jump('source', { tab: k === 'source' ? 'all' : k })
      : jump('settings', { tab: k })
  },
  'log-kind': (k) => {
    logKind = k
    draw()
  },
})
export const settings = {
  enter(p) {
    epoch++
    tab = sections.some((x) => x[0] === p.tab) ? p.tab : 'health'
  },
  capture() {
    return { tab }
  },
  paint,
  leaving: leave,
}
