import {
  actions,
  rpc,
  h,
  ico,
  btn,
  iconbtn,
  badge,
  tabs,
  select,
  empty,
  val,
  $,
  refresh,
  toast,
  jump,
} from './ui.js'
import { sheet, check, close, top } from './layers.js'

const current = () => $('#rules-manager')
const isKnown = (cfg, addr) => cfg.emails.includes(addr) || cfg.domains.includes(addr.split('@')[1])
const instructions = '只对以后采集的新岗位生效，不会批量放行已有草稿，也不会开启自动发送。'
const hasEdits = () => !!$('[data-unsaved=yes],#setting-editor[data-dirty=yes]') || !!$('#mail-token')?.value
const ruleContent = (c, panel) => {
  const route = panel === 'route'
  const command = btn('rule-create', route ? '添加来源规则' : '添加邮箱', 'plus', 'main sm', panel)
  const emptyTip = route && !c.options.length
  const links = route
    ? c.routes.map(
        (row) => `<article class="route-line">
  <div class="dotbox ${row.active ? 'green' : 'amber'}">${ico(row.active ? 'web' : 'warn', 20)}</div>
  <div class="fill"><div class="row"><b>${h(row.company)}</b>
  ${badge(row.active ? row.kind : '来源已停用', row.active ? 'green' : 'amber')}</div>
  <div class="route-address">${h(row.addr)}</div><p>${h(row.source)}</p></div>
  ${iconbtn('rule-drop', '移除这条规则', 'close', '', row.id)}</article>`,
      )
    : c.emails.map(
        (addr) => `<article class="route-line"><div class="dotbox violet">${ico('mail', 18)}</div>
 <b class="fill route-address">${h(addr)}</b>${iconbtn('rule-forget', '移除这个邮箱', 'close', '', addr)}</article>`,
      )
  const guide = route
    ? `<div class="route-map"><b>指定来源</b>${ico('plus', 13)}<b>机构名</b>${ico('plus', 13)}<b>招聘邮箱</b>${ico('arrow', 17)}<b class="ok">待发</b></div>
 <p>三项都要一致。仅接受有职责、投递要求和完整截止日期的原文，截止时间须在未来 1 至 120 天内。微信通知、截断文字和截图仍需核对。</p>`
    : `<div class="hgroup"><div class="dotbox violet">${ico('mail')}</div><h3>每个收件人只核实一次</h3></div>
 <p>这个设置只免除“新邮箱域名”复核。机构、岗位、格式和来源仍会照常检查，多收件人的邮件仍需核对。</p>`
  return `<div class="route-head split">
 ${tabs(
   [
     ['route', '指定来源  ' + c.routes.length],
     ['remember', '已确认邮箱  ' + c.emails.length],
   ],
   'rule-tab',
   panel,
 )}
 ${emptyTip ? '' : command}</div>
 <section class="rule-guide">${guide}</section>
 <div class="rule-entries">
 ${
   links.join('') ||
   (emptyTip
     ? empty(
         'web',
         '还没有可指定的来源',
         '先启用独立群窗口、群聊导出目录或 HTTPS 订阅源。',
         '<div class="row">' +
           btn('rule-connect', '接入微信与群聊', 'chat', 'sm') +
           btn('rule-feeds', '查看渠道', 'web', 'sm') +
           '</div>',
       )
     : empty(
         route ? 'tune' : 'mail',
         route ? '暂未设置来源规则' : '还没有单独确认的邮箱',
         route
           ? '选一个已接入的来源，填写可辨识的机构名称和邮箱。'
           : '也可在核对岗位时选择「记住这个招聘邮箱」。',
       ))
 }
 </div>
 ${
   route
     ? ''
     : `<details class="rule-domain"><summary>已允许的邮箱域名 · ${c.domains.length}</summary>
 <div>${c.domains.map((d) => badge('@' + d)).join('') || '<small>无</small>'}</div>
 <p>域名下的地址无需逐个记住。域名清单保存在本机设置文件。</p></details>`
 }
 ${route && emptyTip && links.length ? btn('rule-connect', '管理微信与群聊', 'chat', 'sm') : ''}
 `
}

let config = null,
  tab = 'route',
  busy = false
function updatePanel(panel) {
  tab = panel || 'route'
  if (current()) current().innerHTML = ruleContent(config, tab)
}
async function manager(panel = 'route') {
  if (hasEdits()) return toast('请先保存正在编辑的设置，再调整规则', true)
  config = await rpc('rules')
  sheet({
    object:'settings',
    title: '自动入队规则',
    hint: instructions,
    content: '<div id="rules-manager"></div>',
    footer: btn('sheet-close', '完成', 'check', 'main'),
  })
  updatePanel(panel)
}
async function apply(cfg, data, note, editor = null) {
  if (busy) return
  busy = true
  try {
    const snap = await rpc('rules-update', { ...data, confirmed: true, version: cfg.version })
    if (editor) editor.done(true)
    await refresh(snap)
    if (current()) {
      config = await rpc('rules')
      updatePanel(tab)
    }
    toast(note)
  } finally {
    busy = false
  }
}
function newRule(kind) {
  const route = kind === 'route'
  const list = config.options.map((x) => [x.id, x.kind + '  ·  ' + x.label])
  const inputs = `<div class="rule-editor" id="rule-form" data-mode="${h(kind)}">
 ${
   route
     ? `<label>已启用的来源${select('rule-source', [['', '请选择来源'], ...list], '', '指定来源')}</label>
 <label>机构名称<input id="rule-company" type="text" autocomplete="off" placeholder="填写在岗位标题中出现的具体机构名" maxlength="40"></label>`
     : ''
 }
 <label>招聘邮箱<input type="email" id="rule-mail" placeholder="请核对原文中的收件地址" autocomplete="off" spellcheck="false" maxlength="254"></label>
 </div>`
  sheet({
    object:route?'source':'reply',
    title: route ? '添加来源规则' : '添加已确认邮箱',
    hint: route
      ? '机构名和邮箱必须同时匹配，变更来源后要重新设置。'
      : '只确认一个准确的招聘邮箱，不使用通配符。',
    size: 'narrow',
    stay: true,
    content: inputs,
    footer: btn('sheet-close', '取消') + btn('rule-save', '下一步', 'arrow', 'main', kind),
    beforeClose: async () =>
      !(val('#rule-mail') || val('#rule-company') || val('#rule-source')) ||
      (await check('放弃这次填写', '刚才填写的规则还未保存。', '放弃填写')),
  })
}
async function saveRule(kind) {
  const editor = top(),
    data = { action: kind, addr: val('#rule-mail').toLowerCase() }
  const addr = data.addr
  if (!$('#rule-mail')?.validity.valid || !addr.includes('@') || !addr.split('@')[1].includes('.')) {
    $('#rule-mail')?.focus()
    return toast('请填写完整的招聘邮箱', true)
  }
  if (kind === 'route') {
    data.source = val('#rule-source')
    data.company = val('#rule-company')
    const match = config.options.find((x) => x.id === data.source)
    if (!match) return toast('请指定一个已启用的来源', true)
    if (data.company.length < 3) return toast('请填写至少 3 个字的具体机构名', true)
    if (
      !(await check(
        '确认来源和邮箱',
        `来自「${match.label}」的新岗位，标题包含「${data.company}」且招聘邮箱为 ${addr} 时，符合其他条件的完整 JD 将自动进入待发。`,
        '保存规则',
      ))
    )
      return
  } else {
    if (isKnown(config, addr)) return toast('这个地址已在确认范围内')
    if (!(await confirmEmail(addr))) return
  }
  if (top() !== editor) return
  await apply(config, data, kind === 'route' ? '已添加来源规则' : '已记住这个邮箱', editor)
}
const confirmEmail = (addr) =>
  check(
    '记住这个招聘邮箱',
    `我已核对 ${addr} 确实是招聘方地址。以后符合其他条件的新岗位可以寄往这个邮箱。已有申请保持原状态。`,
    '确认并记住',
  )
export async function rememberJob(j, field) {
  const addr = j.mail.addr.trim().toLowerCase()
  if (addr !== field.trim().toLowerCase()) return toast('请先保存对邮箱的修改，再记住地址', true)
  const c = await rpc('rules')
  if (isKnown(c, addr)) {
    if (await check('这个邮箱已在确认范围内', '无需重复添加。其他需要核对的项目仍会提示。', '管理规则'))
      await manager('remember')
    return
  }
  if (!(await confirmEmail(addr))) return
  await apply(
    c,
    { action: 'remember', addr, job: j.id, jobVersion: j.version },
    '已记住招聘邮箱，当前邮件仍按原状态处理',
  )
}
async function removeRule(v, isRoute) {
  const rule = isRoute && config.routes.find((x) => x.id === v)
  const id = rule ? rule.company + ' · ' + rule.addr : v
  if (
    !(await check(
      '移除' + (isRoute ? '来源规则' : '已确认邮箱'),
      `移除「${id}」后，依赖这条设置的未发申请会在投递前重新检查。已投记录保留。`,
      '移除',
      { danger: true },
    ))
  )
    return
  await apply(config, isRoute ? { action: 'drop', id: v } : { action: 'forget', addr: v }, '已移除')
}
actions({
  'manage-rules': manager,
  'rule-tab': updatePanel,
  'rule-create': newRule,
  'rule-save': saveRule,
  'rule-forget': (v) => removeRule(v, false),
  'rule-drop': (v) => removeRule(v, true),
  'rule-connect': () => {
    close()
    return jump('source', { tab: 'connect' })
  },
  'rule-feeds': () => {
    close()
    return jump('source', { tab: 'all' })
  },
})
