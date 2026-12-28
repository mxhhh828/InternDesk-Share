import {
  state,
  byId,
  source,
  act,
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
  onKey,
  num,
  labelDate,
  refresh,
  fail,
} from './ui.js'
import { close, sheet, check, top, copy } from './layers.js'
import { flush } from './review.js'

const labels = { 优先: '优先方向', 金融机构: '金融机构名称和类型', 排除: '排除的招聘主体' }
const titles = { 动机: '为什么想申请', 个人经历: '自己的真实经历', 想做的工作: '愿意承担的工作' }
const help = {
  动机: '写成完整句。可以说说最想弄清的一个问题。',
  个人经历: '放一件实际做过的事，写清你是怎么做的。',
  想做的工作: '接在“我愿意”之后，例如整理财报，跟踪行业销量',
}
const comparisons = ['subject', 'filename', 'body']
const caption = { subject: '标题', filename: '附件', body: '正文' }
let editor = null,
  batch = null,
  proposal = null,
  serial = 0,
  delay = null
function changed() {
  const r = editor
  return !!r && (JSON.stringify(r.data) !== r.initial || $$('.write-terms').some((x) => x.value.trim()))
}
function invalidate(retry = true) {
  const node = $('#write-main')
  if (!node || !editor) return
  const dirty = changed()
  node.dataset.unsaved = dirty ? 'yes' : 'no'
  const save = $('[data-go="write-save"]', editor.dlg.shade)
  if (save) save.disabled = !dirty || editor.busy
  clearTimeout(delay)
  if (retry) delay = setTimeout(() => runTrial().catch(fail), 330)
}
function pickJobs() {
  const rows = state.data.jobs
    .filter((x) => !['重复', '历史群消息'].includes(x.state))
    .sort((a, b) => Number(b.priority) - Number(a.priority) || b.id - a.id)
  const first = rows.find((x) => x.id === editor.id)
  const other = rows.filter((x) => x.id !== editor.id).slice(0, 450)
  const list = first ? [first, ...other] : other
  return `<label class="form-field"><span>用一条 JD 试试</span>${select('write-source', [['0', '自填岗位名称'], ...list.map((x) => [x.id, '#' + x.id + ' · ' + x.role])], editor.id || 0, '选择试写岗位')}</label>`
}
function drawSample() {
  const r = editor
  return `<section id="writing-test">
 ${pickJobs()}
 <input type="text" id="write-test" value="${h(r.sample)}" style="display:${r.id ? 'none' : 'block'}" autocomplete="off" maxlength="130" placeholder="填入机构和岗位名称">
 <div id="trial-output"><div class="opening">正在试写…</div></div></section>`
}
function ruleList() {
  const list = editor.data.写信偏好
  return `<div class="split heading-mini"><b>岗位专属经历</b>${btn('custom-rule', '添加', 'plus', 'sm', 'new')}</div>
 <p class="chart-note">用岗位关键词选择素材。按从上到下首次命中的一组写信，空白部分继续用简历里已有的内容。</p>
 <div class="write-rules">${
   list
     .map(
       (r, i) => `<div class="row">
 <button class="fill" ${A('custom-rule', i)}><b class="ellipsis">${h(r.匹配.replaceAll('|', ' · '))}</b><p class="ellipsis">${h(r.个人经历 || r.动机 || r.想做的工作)}</p></button>
 ${iconbtn('raise-rule', '优先使用', 'up', '', i, i ? '' : 'disabled') + iconbtn('drop-rule', '移除规则', 'close', '', i)}
 </div>`,
     )
     .join('') ||
   `<div class="base-writing"><span class="dotbox violet">${ico('spark', 18)}</span><div><b>正在按简历和 JD 匹配</b><p>比如行业研究会结合基本面分析，量化岗会结合数据与回测经历。</p></div></div>`
 }</div>`
}
function voiceFields() {
  const c = editor.data
  return `<div class="split"><b>默认篇幅</b>${tabs(
    [
      ['标准', '标准'],
      ['精简', '精简'],
    ],
    'write-flavor',
    c.信件篇幅,
  )}</div>
 <div class="heading-mini col">
 <label class="form-field"><span>称呼</span><input type="text" id="write-greet" autocomplete="off" maxlength="50" placeholder="老师您好！" value="${h(c.称呼)}"></label>
 <label class="form-field"><span>结尾 · 留空时按岗位选择</span><textarea id="write-farewell" maxlength="180" rows="2" placeholder="例如，谢谢您抽时间阅读我的申请！">${h(c.结尾)}</textarea></label>
 </div>
 <div class="bar style-ref">${btn('sample-history', '参考 163 旧信', 'mail', 'sm', 'online') + btn('sample-history', '本机 EML', 'folder', 'sm', 'local')}<small class="dim">只提取称呼与结尾</small></div>
 <div class="rule-area">${ruleList()}</div>`
}
function chipGroup(k) {
  const values = editor.data[k]
  return `<div class="split"><b>${labels[k]}</b>${badge(values.length + ' 项')}</div>
 <div class="preference-chips">${values.map((v, i) => `<button ${A('keyword-remove', i)} data-name="${h(k)}" title="移除 ${h(v)}"><span>${h(v)}</span>${ico('close', 12)}</button>`).join('')}</div>
 <div class="row"><input class="fill write-terms" data-action="add-keyword" type="text" autocomplete="off" id="keywords-${h(k)}" placeholder="输入名称，回车添加" data-name="${h(k)}" maxlength="450">${btn('keyword-add', '添加', 'plus', 'sm', k)}</div>`
}
function ranking() {
  const order = editor.data.同邮箱排序
  return `<b>同一邮箱优先考虑</b><p class="chart-note">一组岗位共用同一收件人时，优先岗按下列顺序排序。</p>
 <div class="pref-order">${order
   .map(
     (
       v,
       i,
     ) => `<div class="row"><span class="num">${i + 1}</span><span class="fill">${h(v.split('|').join('、'))}</span>
 ${iconbtn('rank-up', '向上移动', 'up', '', i, i ? '' : 'disabled') + iconbtn('rank-down', '向下移动', 'down', '', i, i + 1 === order.length ? 'disabled' : '')}</div>`,
   )
   .join('')}</div>`
}
function directionFields() {
  return `<div class="dir-fields">${Object.keys(labels)
    .map((k) => `<section id="keybox-${k}">${chipGroup(k)}</section>`)
    .join('')}<section id="write-rank">${ranking()}</section></div>`
}
function drawEditor() {
  return `<div class="write-layout" id="write-main"><div class="write-inputs">${editor.mode === 'voice' ? voiceFields() : directionFields()}</div>${drawSample()}</div>`
}
function payload() {
  const r = editor
  return { id: r.id, sample: r.sample, mode: r.mode, data: r.data, version: r.version }
}
async function writing(mode) {
  if (state.page === 'review') await flush()
  const setup = await rpc('writing-template')
  const voice = mode === 'voice'
  const r = (editor = {
    mode,
    id: setup.sample || 0,
    sample: '示例证券 · 行业研究实习生',
    version: setup.version,
    data: setup.data,
    initial: JSON.stringify(setup.data),
    busy: false,
  })
  r.dlg = sheet({
    object:voice?'review':'library',
    title: voice ? '求职信试写' : '投递方向',
    hint: voice
      ? '新设置用在后续草稿中。招聘方要求的标题、附件名、正文模板或留空要求始终优先。'
      : '用机构和岗位方向筛选。招聘方的年级、学历和最低实习时长不单独作为排除理由。',
    size: 'wide',
    content: drawEditor(),
    stay: true,
    beforeClose: async () =>
      !r.busy &&
      (!changed() ||
        (await check('离开编辑', '修改尚未保存，当前试写内容也不会进入投递队列。', '放弃修改', {
          danger: true,
        }))),
    footer:
      '<small class="dim fill">只预览，不会发信。确认保存后可以选择更新的旧稿。</small>' +
      btn('sheet-close', '取消') +
      btn('write-save', '保存偏好', 'check', 'main', null, 'disabled'),
  })
  r.dlg.ok.then(() => {
    if (editor === r) {
      editor = null
      clearTimeout(delay)
      serial++
    }
  })
  await runTrial()
}
function trialText(value) {
  const voice = editor.mode === 'voice'
  const items = Object.keys(labels)
    .map(
      (k) =>
        `<div class="rule-why"><small>${labels[k]}</small><b>${h(value.matched[k]?.join(' · ') || '无直接命中')}</b></div>`,
    )
    .join('')
  return `<div class="split preview-cap">
 <div class="row">${badge(value.choice, value.score >= 100 && value.choice !== '排除行业' ? 'green' : 'amber', true)}
 ${voice ? badge(value.body.length + ' 字') : ''}</div>${voice && value.body ? iconbtn('trial-copy', '复制正文', 'copy') : ''}</div>
 ${
   voice
     ? `<div class="sample-msg">
 <div><small>主题</small><p class="select">${h(value.subject)}</p></div>
 <div><small>附件</small><p class="select">${h(value.filename)}</p></div>
 <article class="select">${h(value.body || '招聘方要求正文留空')}</article></div>
 <p class="chart-note">${value.source ? '已命中自定义素材 · ' + h(value.source) : '使用简历经历及岗位信息生成'}</p>`
     : `<section class="sample-msg direction-preview"><h3>${h(value.role)}</h3>${items}
 <p><small>识别结果</small></p>
 <p>${h(value.choice === '排除行业' ? '该招聘主体在排除范围。' : value.choice === '核对机构' ? '招聘主体的金融属性还需核实。' : value.score >= 100 ? '优先处理。同一地址时还会对照方向顺序和历史投递记录。' : '保留为金融机构的其他机会。')}</p></section>
 <div class="notice muted">${ico('info')}预演展示岗位归类。是否进入待发还取决于格式、来源、地址、时效和去重结果。</div>`
 }

`
}
async function runTrial() {
  const token = ++serial
  const r = editor,
    slot = $('#trial-output')
  if (!r || !slot) return
  if (!r.id && !r.sample) {
    slot.innerHTML = empty('edit', '填入机构和岗位名称')
    return
  }
  try {
    const value = await rpc('writing-trial', payload())
    if (!slot.isConnected || token !== serial || r !== editor) return
    r.preview = value
    slot.innerHTML = trialText(value)
  } catch (e) {
    if (slot.isConnected && token === serial)
      slot.innerHTML = `<div class="notice set-extra">${ico('info')}${h(e.message)}</div>`
  }
}
onChange['write-source'] = (node) => {
  editor.id = +node.value
  $('#write-test').style.display = editor.id ? 'none' : 'block'
  return runTrial()
}
onInput['write-test'] = (node) => {
  editor.sample = node.value
  invalidate()
}
onInput['write-greet'] = (node) => {
  editor.data.称呼 = node.value
  invalidate()
}
onInput['write-farewell'] = (node) => {
  editor.data.结尾 = node.value
  invalidate()
}
function shift(rule, direction, kind) {
  const group = editor.data[kind],
    index = Number(rule),
    to = index + direction
  if (to < 0 || to >= group.length) return
  ;[group[index], group[to]] = [group[to], group[index]]
  if (kind === '写信偏好') $('.rule-area').innerHTML = ruleList()
  else $('#write-rank').innerHTML = ranking()
  invalidate()
}
function chooseRule(v) {
  const group = editor.data.写信偏好,
    create = v === 'new',
    r = create ? {} : group[+v]
  const body = `<div id="piece-editor" class="col">
 <label class="form-field"><span>岗位关键词 · 多个词可用顿号分开</span><input type="text" autocomplete="off" id="rule-name" value="${h(r.匹配 || '')}" placeholder="如 新能源、储能、光伏" maxlength="150"></label>
 ${Object.entries(titles)
   .map(
     ([k, title]) =>
       `<label class="form-field"><span>${title}</span><textarea rows="3" maxlength="450" id="rule-${k}" placeholder="${h(help[k])}">${h(r[k] || '')}</textarea></label>`,
   )
   .join('')}</div>`
  const form = sheet({
    object:'review',
    title: create ? '添加专属经历' : '编辑专属经历',
    hint: '只使用真实信息。修改会先出现在试写预览，保存偏好后用于新稿。',
    content: body,
    stay: true,
    beforeClose: async () =>
      !$('#piece-editor')?.dataset.unsaved ||
      (await check('关闭这组素材', '本次修改尚未加入试写。', '放弃修改', { danger: true })),
    footer: btn('sheet-close', '取消') + btn('piece-add', '加入试写', 'spark', 'main', v),
  })
  form.shade.addEventListener('input', () => {
    $('#piece-editor').dataset.unsaved = 'yes'
  })
}
async function addRule(v) {
  const group = editor.data.写信偏好
  const rule = Object.fromEntries(
    Object.keys(titles).map((k) => [
      k,
      $('#rule-' + k)
        .value.trim()
        .replace(/\r?\n/g, ' '),
    ]),
  )
  rule.匹配 = $('#rule-name')
    .value.trim()
    .replace(/[,，、；;]/g, '|')
  const next = group.slice()
  if (v === 'new') next.unshift(rule)
  else next[+v] = rule
  const req = payload()
  req.data = { ...req.data, 写信偏好: next }
  await rpc('writing-trial', req)
  editor.data.写信偏好 = next
  close()
  $('.rule-area').innerHTML = ruleList()
  invalidate()
}
async function removeRule(v) {
  if (!(await check('从试写中移除这组素材', '保存偏好前可以取消本轮修改。', '移除'))) return
  editor.data.写信偏好.splice(+v, 1)
  $('.rule-area').innerHTML = ruleList()
  invalidate()
}
onInput['add-keyword'] = () => invalidate(false)
function term(el) {
  const k = el.dataset.name
  const words = el.value
    .split(/[,，、|;；\n]/)
    .map((x) => x.trim())
    .filter(Boolean)
  if (!words.length) {
    el.value = ''
    invalidate(false)
    return false
  }
  if (words.some((w) => w.length > 40)) return toast('单个关键词限 40 字', true)
  const rules = new Set([...editor.data[k], ...words])
  editor.data[k] = [...rules]
  $('#keybox-' + k).innerHTML = chipGroup(k)
  $('#keywords-' + k).focus()
  invalidate()
  return true
}
function removeKeyword(index, b) {
  const k = b.dataset.name,
    record = editor.data[k]
  if (record.length <= 1) return toast('请至少保留一个关键词', true)
  const text = $('#keywords-' + k).value
  record.splice(+index, 1)
  $('#keybox-' + k).innerHTML = chipGroup(k)
  $('#keywords-' + k).value = text
  invalidate()
}
async function useHistory(source) {
  const r = editor,
    online = source === 'online'
  if (online && !state.data.stats.verified)
    return toast('请先连接 163 并完成登录验证。也可选择本机 EML。', true)
  if (
    online &&
    !(await check(
      '从本人的求职信提取措辞',
      '只读查看近 120 天内最近 200 封已发邮件的邮件头，最多选择 8 封本人求职信的前 64 KB。在本机提取通用问候和结束语，不保存原文，不发信。',
      '只读提取',
    ))
  )
    return
  if (online) toast('正在只读提取常用措辞')
  const result = await rpc(online ? 'sample-online' : 'sample-local', { confirmed: true })
  if (!result || r !== editor || top() !== r.dlg) return
  const [hello, bye, count] = result
  if (!count) return toast('没有提取到适合复用的问候语或结束语')
  if (
    !(await check(
      '从 ' + count + ' 封旧信找到这些表达',
      `称呼　${hello || '沿用当前设置'}\n结尾　${bye || '沿用当前设置'}\n\n请核对后加入试写。`,
      '加入试写',
    ))
  )
    return
  if (hello) $('#write-greet').value = r.data.称呼 = hello
  if (bye) $('#write-farewell').value = r.data.结尾 = bye
  invalidate()
}
async function saveWriting() {
  const e = editor
  if (!e || e.busy) return
  const pending = $$('.write-terms').filter((x) => x.value.trim())
  for (const el of pending) if (!term(el)) return
  if (!changed()) return
  if (
    !(await check(
      '保存新的偏好',
      '新导入的职位会立即使用这套偏好。原台账邮件不会被覆盖，受资料变化影响的旧稿会在发送前拦下。',
      '保存偏好',
    ))
  )
    return
  e.busy = true
  invalidate(false)
  try {
    const updated = await rpc('writing-update', payload())
    e.dlg.done(true)
    await refresh(updated)
    toast('已保存，可对照更新过去的草稿', false, btn('bulk-open', '查看旧稿', '', 'sm'))
  } finally {
    e.busy = false
  }
}
onKey.unshift((e) => {
  if (e.key === 'Enter' && e.target.classList?.contains('write-terms')) {
    e.preventDefault()
    term(e.target)
    return true
  }
  return false
})
actions({
  'writing-open': writing,
  'trial-copy': () => copy(editor.preview?.body || ''),
  'write-flavor': (v) => {
    editor.data.信件篇幅 = v
    $$('[data-go=write-flavor]').forEach((b) => {
      b.classList.toggle('active', b.dataset.v === v)
      b.setAttribute('aria-pressed', String(b.dataset.v === v))
    })
    invalidate()
  },
  'raise-rule': (v) => shift(v, -1, '写信偏好'),
  'custom-rule': chooseRule,
  'piece-add': addRule,
  'drop-rule': removeRule,
  'keyword-add': (k) => term($('#keywords-' + k)),
  'keyword-remove': removeKeyword,
  'rank-up': (v) => shift(v, -1, '同邮箱排序'),
  'rank-down': (v) => shift(v, 1, '同邮箱排序'),
  'sample-history': useHistory,
  'write-save': saveWriting,
})

let pdfManager
async function resumeManager() {
  const r = await rpc('resume-stats')
  const listing = r.versions
    .map(
      (
        name,
      ) => `<button ${A('resume-choose', 'prior')} data-file="${h(name)}"><span class="dotbox">${ico('history')}</span>
 <span class="fill"><b>留档 · ${h(name.slice(0, 4))}/${h(name.slice(4, 6))}/${h(name.slice(6, 8))} ${h(name.slice(9, 11))}:${h(name.slice(11, 13))}</b>
 <p>${h(name)}</p></span>${badge('核对版本')}${ico('right', 15)}</button>`,
    )
    .join('')
  pdfManager = sheet({
    object:'library',
    title: '简历版本',
    hint: '切换时会先保存旧版、暂停投递，并把待发邮件退回核对。不会改写来源文件。',
    content: `<div class="resume-current row"><span class="dotbox green">${ico('resume', 19)}</span><div class="fill"><b>${r.size ? '简历.pdf' : '缺少 PDF'}</b><p>${r.size ? '当前版本 ' + h(r.fingerprint) + ' · ' + Math.ceil(r.size / 1024) + ' KB' : '请选择本机简历'}</p></div>${r.size ? btn('open-pdf', '打开现用版', 'eye', 'sm') : ''}</div>
 ${r.option ? `<div class="row resume-option"><div class="fill"><b>校对副本</b><p>仅修正「逻辑。。」和「以以香港」的重复字。先核对，再选择是否切换。</p></div>${btn('resume-choose', '核对版本', 'resume', 'sm', 'optional')}</div>` : ''}
 <div class="resume-archives"><div class="section-title split"><h3>本机留档</h3>${badge(r.versions.length + ' 份')}</div>
 <div class="pick-list">${listing || '<p class="chart-note">首次更换后会在这里显示旧版，可以选回。</p>'}</div></div>`,
    footer: btn('sheet-close', '完成') + btn('resume-choose', '选择新 PDF', 'upload', 'main', 'file'),
  })
}
async function prepareResume(kind, b) {
  const x = await rpc('resume-propose', { kind, item: b.dataset.file || '' })
  if (!x) return
  proposal = x
  const held = state.data.sets['待发']?.length || 0
  sheet({
    object:'review',
    title: '核对要使用的简历',
    hint: '建议先打开这份 PDF，确认版本和联系方式。',
    stay: true,
    content: `<div class="resume-current row"><div class="dotbox violet">${ico('resume', 19)}</div><div class="fill"><b>${h(x.file)}</b>
 <p>${x.pages} 页 · 新版本 ${h(x.version)}</p></div>${btn('resume-see', '打开新 PDF', 'eye', 'sm')}</div>
 ${x.match ? '<div class="notice green">首页识别到申请人姓名。</div>' : '<div class="notice red">没有在首页识别到当前姓名，请手动查看原文。</div>'}
 <div class="notice set-extra">${ico('warn')}本次将暂停自动投递，当前 ${held} 份待发申请需要重新核对。旧简历会自动留档。</div>`,
    footer: btn('sheet-close', '返回') + btn('replace-pdf', '确认切换并暂停投递', 'check', 'risk'),
  })
}
async function changeResume() {
  const result = await rpc('resume-change', { nonce: proposal.nonce, confirmed: true })
  close()
  pdfManager.done(true)
  await refresh(result.snapshot)
  toast(
    '已启用新简历并暂停投递，' + result.held + ' 份旧稿待核对',
    false,
    btn('bulk-open', '查看草稿', '', 'sm'),
  )
}
actions({
  'resume-manager': resumeManager,
  'resume-choose': prepareResume,
  'replace-pdf': changeResume,
  'resume-see': () => rpc('resume-preview', { nonce: proposal.nonce }),
})
function pairMarkup(mail, keys = comparisons) {
  return keys
    .map(
      (key) =>
        `<section><small>${caption[key]}</small><p class="select">${h(mail[key] || '（留空）')}</p></section>`,
    )
    .join('')
}
function updateBatch() {
  const x = batch
  if (!x || !x.box.shade.isConnected) return
  const n = x.pick.size,
    ready = x.list.filter((r) => x.pick.has(r.id) && r.state === '待发').length
  $('#bulk-tally').textContent = `已选 ${n} 份，其中待发 ${ready} 份`
  $('[data-go=apply-bulk]').disabled = !n || x.busy
  const all = $('#check-all-bulk')
  all.checked = n > 0 && n === x.list.length
  all.indeterminate = n > 0 && n < x.list.length
}
async function showPair(id) {
  const x = batch,
    index = +id
  const pair = await rpc('bulk-pair', { id: index, nonce: x.nonce })
  if (batch !== x || !x.box.shade.isConnected) return
  const r = x.list.find((r) => r.id === index),
    keys = comparisons.filter((k) => pair[0][k] !== pair[1][k])
  sheet({
    object:'review',
    title: '对照申请 #' + index,
    hint: r.role,
    size: 'wide',
    content: keys.length
      ? `<div class="preview-pair"><div><b>原稿</b>${pairMarkup(pair[0], keys)}</div><div><b>新稿</b>${pairMarkup(pair[1], keys)}</div></div>`
      : `<div class="notice muted">只有资料、筛选偏好或简历版本变化，邮件文字保持一致。</div>` +
        pairMarkup(pair[1]),
    footer:
      btn('sheet-close', '返回') +
      btn('bulk-one', x.pick.has(index) ? '移出选择' : '选中这份', 'check', 'main', index),
  })
}
function batchList() {
  const x = batch
  const items = x.list
  $('.sheetbody', x.box.shade).innerHTML = items.length
    ? `<div class="notice">${ico('info')}仅更新选中项，全部转成待核对。不会直接发信或覆盖人工修改。</div>
 <div class="split bulk-head"><label class="row"><input type="checkbox" id="check-all-bulk">全选变动项</label><small class="dim">已跳过无变化或需单独核对的申请 ${x.ids.length - items.length} 份</small></div>
 <div class="bulk-items">${items
   .map(
     (
       r,
     ) => `<div class="row"><label class="row fill"><input type="checkbox" data-action="batch-choice" value="${r.id}" ${x.pick.has(r.id) ? 'checked' : ''}>
 <div class="fill"><b class="ellipsis">${h(r.role)}</b><p>#${r.id} · ${h(r.changed.join('、'))}</p></div>
 ${badge(r.state, r.state === '待发' ? 'amber' : '')}</label>${btn('bulk-detail', '对照', 'eye', 'sm', r.id)}</div>`,
   )
   .join('')}</div>`
    : empty(
        'circle',
        '没有可直接更新的草稿',
        '与当前设置相同、人工修改、收件人变化、时效变化等记录不会被覆盖。',
      )
  $('.sheetfooter', x.box.shade).innerHTML = items.length
    ? '<small class="dim fill" id="bulk-tally"></small>' +
      btn('sheet-close', '取消') +
      btn('apply-bulk', '更新选中项', 'check', 'main')
    : btn('sheet-close', '完成', '', 'main')
  if (items.length) updateBatch()
}
async function bulkRun(x) {
  x.busy = true
  try {
    const start = await rpc('bulk-start', { ids: x.ids, version: x.setup.version })
    x.nonce = start.nonce
    if (!x.box.shade.isConnected) {
      await rpc('bulk-cancel', { nonce: x.nonce })
      return
    }
    let progress
    do {
      progress = await rpc('bulk-slice', { nonce: x.nonce })
      if (batch !== x || !x.box.shade.isConnected) return
      $('#bulk-wait').textContent = `正在对比 ${progress.total - progress.remaining} / ${progress.total} 份`
    } while (progress.remaining)
    x.list = progress.items
    batchList()
  } catch (e) {
    if (x.box.shade.isConnected)
      $('.sheetbody', x.box.shade).innerHTML = empty('warn', '无法生成预览', e.message)
  } finally {
    x.busy = false
  }
}
async function startBulk(v, button) {
  if (state.page === 'review') await flush()
  const setup = await rpc('writing-template'),
    defaults = setup.outdated.filter((i) => setup.mutable.includes(i))
  const ids = (
    Array.isArray(v) ? v.filter((i) => setup.mutable.includes(i)) : defaults.length ? defaults : setup.mutable
  ).slice(0, 150)
  if (!ids.length)
    return sheet({
      object:'review',
    title: '更新草稿',
      content: empty(
        'circle',
        '没有符合条件的旧稿',
        '只更新此前自动生成、没有手动修改或暂存的待发、待核对、备选。',
      ),
    })
  const x = (batch = { setup, nonce: '', pick: new Set(), list: [], ids, busy: false, committed: false })
  x.box = sheet({
    object:'review',
    title: '批量对比旧稿',
    hint: '只按当前已保存的个人资料和岗位要求生成新稿。一次处理前 150 份，选中后才会更改。',
    stay: true,
    content: `<div class="opening"><span class="row spin">${ico('refresh', 18)}<b id="bulk-wait">正在准备 ${ids.length} 份草稿</b></span></div>`,
    footer: btn('sheet-close', '取消'),
    beforeClose: () => !x.committing,
  })
  x.box.ok.then(() => {
    if (x.nonce && !x.committed) rpc('bulk-cancel', { nonce: x.nonce }).catch(() => {})
    if (batch === x) batch = null
  })
  await bulkRun(x)
}
async function applyBulk() {
  const x = batch,
    n = x.pick.size
  if (!n || x.busy) return
  if (
    !(await check(
      '更新 ' + n + ' 份草稿',
      '这会替换选中记录的自动生成内容，全部退回待核对。标题、正文和简历名会使用已保存的最新资料。',
      '确认更新',
    ))
  )
    return
  x.busy = true
  x.committing = true
  updateBatch()
  try {
    const r = await rpc('bulk-apply', { nonce: x.nonce, ids: [...x.pick], confirmed: true })
    x.committed = true
    x.box.done(true)
    await refresh(r.snapshot)
    if (state.page === 'review')
      await jump('review', { ids: [...x.pick], scope: 'group', caption: '已更新待核对' })
    toast(
      '已更新 ' + r.changed + ' 份草稿，等待核对',
      false,
      btn('check-updated', '查看', '', 'sm', [...x.pick].join(',')),
    )
  } finally {
    x.busy = false
    x.committing = false
    if (batch) updateBatch()
  }
}
onChange['check-all-bulk'] = (el) => {
  batch.pick = new Set(el.checked ? batch.list.map((r) => r.id) : [])
  for (const c of $$('.bulk-items input')) c.checked = el.checked
  updateBatch()
}
onChange['batch-choice'] = (el) => {
  if (el.checked) batch.pick.add(+el.value)
  else batch.pick.delete(+el.value)
  updateBatch()
}
actions({
  'bulk-open': startBulk,
  'bulk-detail': showPair,
  'apply-bulk': applyBulk,
  'bulk-one': (v) => {
    close()
    $('.bulk-items input[value="' + Number(v) + '"]')?.click()
  },
  'check-updated': (v) =>
    jump('review', { ids: v.split(',').map(Number), scope: 'group', caption: '已更新待核对' }),
})

export async function chooseDraft(j, before) {
  const pair = await Promise.all(
    ['标准', '精简'].map((flavor) => rpc('redraft', { id: j.id, version: j.version, flavor })),
  )
  if (state.page !== 'review') return
  const identical = JSON.stringify(pair[0]) === JSON.stringify(pair[1])
  const versions = [['标准版', pair[0]], ...(identical ? [] : [['精简版', pair[1]]])]
  let choice = 0
  const changedKeys = (key) => comparisons.filter((k) => before[k] !== versions[key][1][k])
  const render = () => {
    const changed = changedKeys(choice)
    return `<div class="version-choice"><div class="split">
    <b>当前草稿 · ${num(before.body.length)} 字</b>
    ${
      identical
        ? badge('按招聘原文固定格式', 'violet')
        : tabs(
            versions.map(([label, v], i) => [String(i), label + ' ' + v.body.length + ' 字']),
            'swap-draft',
            choice,
          )
    }</div>
    <div class="draft-change">${changed.length ? changed.map((k) => badge(caption[k] + '有更新', 'violet')).join('') : badge('与当前稿一致', 'green')}</div>
    <div class="preview-pair"><div>${pairMarkup(before)}</div><div>${pairMarkup(versions[choice][1])}</div></div>
    </div>`
  }
  const dialog = sheet({
    object:'review',
    title: '对照新稿',
    hint: j.role + ' · 核对后只会暂存，原台账稿仍可恢复。',
    content: render(),
    size: 'wide',
    stay: true,
    footer:
      btn('sheet-close', '保留现稿') +
      btn('sheet-ok', '使用这版', 'spark', 'main', null, changedKeys(choice).length ? '' : 'disabled'),
  })
  dialog.swap = (v) => {
    choice = +v
    $('.sheetbody', dialog.shade).innerHTML = render()
    $('[data-go=sheet-ok]', dialog.shade).disabled = !changedKeys(choice).length
  }
  if (await dialog.ok) return versions[choice][1]
}
actions({ 'swap-draft': (v) => top()?.swap?.(v) })
