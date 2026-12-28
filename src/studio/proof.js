import { A, actions, h, ico, badge, btn, iconbtn, cx, $, $$, rpc, toast, fail } from './ui.js'
import { check, copy, sheet, top } from './layers.js'

const names = { addr: '收件人', subject: '标题', filename: '附件名', body: '正文' }
const modes = {
  strict: '指定格式',
  empty: '要求留空',
  prefix: '正文开头',
  default: '通用格式',
  check: '原文待核对',
}
const field = (k) => $('#mail-' + k)
let now = null,
  version = 0,
  position = 'body'
const lit = (value) => h(value).replaceAll('待填', '<mark>待填</mark>')
const onPage = (node) => !!node && node.isConnected
function signals(k, r, mail, d) {
  const text = mail[k].trim()
  if (text.includes('待填')) return ['待补全', 'red']
  if (r?.conflict) return ['部门需核实', 'amber']
  if (k === 'body' && d.sizeRule) {
    const b = d.sizeRule
    if (b.conflict || b.part) return ['核对分段', 'amber']
    if (b.max && [...text].length > b.max) return ['超过字数', 'red']
    if (b.min && [...text.replace(/\s/g, '')].length < b.min) return ['篇幅不足', 'red']
    if (b.segment) return ['核对分段', 'amber']
    if (r.mode === 'check' && !b.aim && r.quotes.length === 1) return ['字数符合', 'green']
  }
  if (k === 'addr') {
    if (!text) return [d.addresses.length ? '请指定' : '无邮箱', 'amber']
    if (d.known && text.toLowerCase() === d.known && d.addresses.length === 1) return ['原文一致', 'green']
    return [d.addresses.length > 1 ? '多个地址' : '手动核实', 'amber']
  }
  if (k === 'filename' && (!/\.pdf$/i.test(text) || /[<>:"/\\|?*]/.test(text) || text.length > 112))
    return ['请检查文件名', 'red']
  if (k !== 'body' && !text) return ['未填写', 'red']
  if (r.mode === 'default') return [k === 'body' && !text ? '正文留空' : '未识别要求', '']
  if (!r.safe || r.mode === 'check') return ['请核对', 'amber']
  if ((r.mode === 'prefix' && text.startsWith(r.value)) || text === r.value) return ['格式一致', 'green']
  return ['有差异', 'amber']
}
function quotes(list) {
  return list.map((s) => `<blockquote class="select">${h(s)}</blockquote>`).join('')
}
// 只有原文同一行明确二选一时提供快捷键。并列地址、不同方向或有其他警告均保留原来的手工核对。
function chooseOne(d, j) {
  if (!j.editable || j.state !== '待勘误' || j.lane !== '核对邮箱' || j.stale || j.teaser || j.warn ||
      j.cc || d.cc || d.known || d.warnings.length || d.addresses.length !== 2 ||
      j.wxOrigins?.some((x) => x.method === 'ocr') || j.wxSimilar?.length) return false
  if (!/^(?:公众号阅读器，请核实原文、日期和邮箱；)?多个邮箱，请分开或核对$/.test(j.decision)) return false
  const raw = j.raw || ''
  const normalized = (raw + '\n' + (j.hint || '')).normalize('NFKC')
  const scan = normalized.replace(/\s/g, '')
  if (/(?:^|[^a-z])(?:b\s*)?c\s*c\b/i.test(normalized) ||
      /抄送|密送|同时|分别|各自|对应|前者|后者|第[一二12]个|均需|都要|咨询|举报|投诉|联系邮箱|反馈|网申|扫码|官网|投稿|编辑/.test(scan) ||
      /勿|不符|不满|不具|不要|禁止|拒|仅|限|必须|条件|资格|若|如需|大[三四]|硕士|博士|研究生|以上|至少/.test(scan) ||
      /缺字|残缺|不完整|未看清|识别|补录|待核|[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufffd]/.test(scan)) return false
  const [a, b] = d.addresses
  const valid = /^[a-z0-9]+(?:[._+-][a-z0-9]+)*@(?:[a-z0-9]+(?:-[a-z0-9]+)*\.)+[a-z]{2,24}$/
  if (a === b || d.addresses.some((x) =>
    x.length > 254 || x.indexOf('@') > 64 || !valid.test(x) || x.split('@')[1].split('.').some((p) => p.length > 63)
  )) return false
  const lines = raw.split(/[\r\n]/).filter((x) => /[@＠]/.test(x))
  if (lines.length !== 1 || (lines[0].match(/@/g) || []).length !== 2) return false
  const line = lines[0].toLowerCase().replace(a, '①').replace(b, '②').replace(/\s/g, '')
  const pair = line.replace(/^(?:【(?:简历投递|投递邮箱)】|简历投递|投递邮箱|应聘邮箱|招聘邮箱|请将简历发送至)[:：]?/, '')
  if (pair === line) return false
  return /^①或者?②[。.]?$/.test(pair) || /^①(?:或者?|[、，,；;])②[（(]?(?:二选一|任选其一)[）)]?[。.]?$/.test(pair)
}
function addressRows(d) {
  return d.addresses.map((x, i) =>
    '<div class="split"><p class="select">' + h(x) + '</p>' +
    btn('proof-address', '填入', '', 'sm', i, 'aria-label="填入 ' + h(x) + '"') + '</div>',
  ).join('') + '<small>原文有多个投递地址，请对照原文选一个。</small>'
}
function item(k, r, d, j) {
  const addr = k === 'addr'
  const value = addr ? d.addresses.join('\n') : r.value
  const mode = addr ? (d.cc ? '含抄送' : '原文地址') : modes[r.mode]
  const desc = addr
    ? value
      ? ''
      : '未找到明确邮箱，请查看申请入口。'
    : r.mode === 'empty'
      ? '正文须留空'
      : r.mode === 'check'
        ? '有相关说明，请按原文确认。'
        : r.mode === 'default'
          ? k === 'body'
            ? '按岗位生成的求职信'
            : '未识别到特定模板，采用通用格式'
          : ''
  const apply = !addr && j.editable && r.safe
  return `<section class="proof-item" data-proof="${k}">
   <div class="split"><button class="proof-jump" ${A('proof-jump', k)}>${names[k]}${ico('arrow', 14)}</button>
   <span class="proof-signal"></span></div>
   ${!addr ? quotes(r.quotes) : ''}
   <div class="proof-example">
   <div class="split"><span>${h(mode)}</span>${apply ? btn('proof-fix', r.mode === 'empty' ? '清空正文' : r.mode === 'prefix' ? '补到开头' : '使用此格式', '', 'sm', k) : ''}</div>
   ${addr && chooseOne(d, j) ? addressRows(d) : value ? `<p class="select">${lit(value)}</p>` : ''}
   ${desc ? `<small>${h(desc)}</small>` : ''}</div>
 </section>`
}
function render(d, j) {
  return `<div class="proof-title"><button id="proof-total" ${A('proof-next')} title="跳到下一项需要核对的内容"></button><h3 class="select">${h(j.role)}</h3></div>
 ${d.extra.length ? `<div class="proof-add"><div class="split"><div class="row">${ico('warn')}<b>另有说明，请查看原文</b></div>${btn('docs-open', '查看附件', 'clip', 'sm')}</div>${quotes(d.extra)}<small>可在本岗位单独更换简历，或附上求职信、成绩单等 PDF。</small></div>` : ''}
 ${d.warnings.length ? `<div class="proof-note split"><span>${h(d.warnings.join(' · '))}</span>${j.editable && Object.values(d.fields).some((r) => r.slots.length) ? btn('proof-fill', '补全这份', 'edit', 'sm') : ''}</div>` : ''}
 ${Object.keys(names)
   .map((k) => item(k, d.fields[k], d, j))
   .join('')}
 <div class="proof-also">
 <b>常用资料</b><small>${j.editable ? '先在邮件中放好光标，再点击插入。' : '点击即可复制。'}</small>
 <div>${d.tokens.map(([k, x], i) => `<button ${A('proof-token', i)} title="${h(k + '　' + x)}"><span>${h(k)}</span>${h(x)}</button>`).join('')}</div></div>
 <p class="proof-fine">对照基于已识别的模板和本机资料。请按完整原文确认单位、时效、额外问题与申请方式。</p>`
}
export function updateProof() {
  const root = $('#proof-list')
  if (!root || !now || root !== now.node) return
  const { d, form } = now,
    mail = form()
  let warn = 0
  for (const k of Object.keys(names)) {
    const r = d.fields[k],
      node = $('[data-proof=' + k + ']', root)
    if (!node) continue
    const [msg, cls] = signals(k, r, mail, d)
    const needs = cls === 'amber' || cls === 'red'
    if (needs) warn++
    node.toggleAttribute('data-needs', needs)
    $('.proof-signal', node).innerHTML = badge(msg, cls, !!cls)
    const act = $('[data-go=proof-fix]', node)
    if (act) act.hidden = cls === 'green'
    if (k === 'addr') {
      const input = field(k)
      for (const b of $$('[data-go=proof-address]', node)) {
        b.hidden = !input || input.readOnly || input.disabled || /[;,、，；]/.test(mail.addr)
        b.disabled = mail.addr.trim().toLowerCase() === d.addresses[b.dataset.v]
        b.textContent = b.disabled ? '已填' : '填入'
      }
    }
  }
  $('#proof-total').innerHTML = warn ? h(warn + ' 项请留意') + ico('down', 13) : '按招聘要求核对'
  $('#proof-total').disabled = !warn
  const change = $('[data-go=proof-fill]', root)
  if (change)
    change.hidden = !Object.keys(d.fields).some((k) => d.fields[k].slots.length && mail[k].includes('待填'))
  if (change) {
    const left = change.hidden ? [d.departmentWarning].filter(Boolean) : d.warnings
    change.parentElement.hidden = !left.length
    $('span', change.parentElement).textContent = left.join(' · ')
  }
}
export async function loadProof(j, form, write, reveal) {
  const node = $('#proof-list')
  const serial = ++version
  now = null
  if (!node) return
  try {
    const d = await rpc('requirements', { id: j.id, version: j.version })
    if (serial !== version || !onPage(node)) return
    position = 'body'
    now = { node, d, j, form, write, reveal, serial, undo: null }
    node.innerHTML = render(d, j)
    updateProof()
    if (document.activeElement?.matches?.('.mail-panel textarea[id^=mail-]')) {
      position = document.activeElement.id.slice(5)
      alignEvidence(position)
    }
  } catch (e) {
    if (onPage(node)) node.textContent = e?.message || '请重新打开这份申请'
  }
}

function put(s, k, text, insert = false, undo = false) {
  if (!s || s !== now || !onPage(now.node) || !s.j.editable) return
  const el = field(k)
  if (!el || el.readOnly) return
  const old = el.value,
    start = el.selectionStart,
    end = el.selectionEnd
  const result = insert ? old.slice(0, start) + text + old.slice(end) : text
  if (result.length > el.maxLength) return toast('超过输入长度，请先删减内容', true)
  if (old === result) return
  if (insert) el.setRangeText(text, start, end, 'end')
  else el.value = result
  s.write(el)
  s.reveal(k)
  if (undo) {
    el.setSelectionRange(undo.start, undo.end)
    s.undo = null
    return toast('已撤销')
  }
  s.undo = { k, old, start, end, next: el.value, key: s.serial + '.' + Date.now() }
  toast(
    (insert ? '已插入' : '已更新') + ' · ' + names[k],
    false,
    btn('proof-undo', '撤销', '', 'sm', s.undo.key),
  )
}
function include(k, value) {
  if (!now || !onPage(now.node)) return
  if (k === 'addr' || !now.j.editable) return copy(value)
  put(now, k, value, true)
}
export function alignEvidence(key, explicit = false) {
  const root = $('#proof-list')
  if (!now || root !== now.node || !names[key] || !root.offsetWidth) return
  const item = $('[data-proof=' + key + ']', root)
  if (!item) return
  for (const block of $$('[data-proof]', root)) block.toggleAttribute('data-paired', block === item)
  // 只在左栏范围内定位，避免页面、正文光标和右侧的选择范围被带走。
  const a = root.getBoundingClientRect(),
    b = item.getBoundingClientRect()
  const scale = a.height / root.offsetHeight || 1
  if (explicit || b.top < a.top || b.bottom > a.bottom) {
    const y =
      root.scrollTop +
      (b.top - a.top) / scale -
      Math.max(8, Math.min(62, ((a.height - b.height) / scale) * 0.32))
    const animate =
      document.documentElement.dataset.motion !== 'off' &&
      !matchMedia('(prefers-reduced-motion:reduce)').matches
    root.scrollTo({ top: Math.max(0, y), behavior: animate ? 'smooth' : 'instant' })
  }
}
document.addEventListener('focusin', (e) => {
  if (e.target.matches?.('.mail-panel textarea[id^=mail-]')) {
    position = e.target.id.slice(5)
    alignEvidence(position)
  }
})
actions({
  'proof-next': () => {
    if (!now || !onPage(now.node)) return
    const pending = $$('[data-needs]', now.node)
    const index = pending.findIndex((x) => x.hasAttribute('data-paired'))
    const next = pending[(index + 1) % pending.length]
    if (next) alignEvidence(next.dataset.proof, true)
  },
  'proof-jump': (k) => now?.reveal(k),
  'proof-address': async (i, button) => {
    const s = now, el = field('addr')
    if (!s || top() || !onPage(s.node) || !s.node.contains(button) || !/^[01]$/.test(i) ||
        button.hidden || button.disabled || !el || el.readOnly || el.disabled || !chooseOne(s.d, s.j)) return
    const address = s.d.addresses[i], before = el.value
    if (before.trim().toLowerCase() === address) return
    const prompt = '请对照原文确认收件人。\n' + (before ? '当前：' + before + '\n' : '') +
      '填入：' + address + '\n只修改暂存稿，不会入队或发送。'
    if (!(await check('填入这个收件人？', prompt, '确认填入'))) return
    if (s !== now || !s.node.contains(button) || field('addr') !== el || el.disabled || el.value !== before ||
        !chooseOne(s.d, s.j) || s.d.addresses[i] !== address) return toast('草稿已变化，请重新核对', true)
    put(s, 'addr', address)
  },
  'proof-token': (i) => {
    if (now) include(position, now.d.tokens[+i][1])
  },
  'proof-fix': (k) => {
    if (!now || !onPage(now.node)) return
    const r = now.d.fields[k]
    if (!r?.safe) return
    const existing = field(k).value
    let next = r.value
    if (r.mode === 'prefix' && existing.trim() && !existing.trim().startsWith(next)) next += '\n\n' + existing
    put(now, k, next)
  },
  'proof-undo': (key) => {
    const u = now?.undo
    if (!u || !onPage(now.node) || u.key !== key || field(u.k).value !== u.next)
      return toast('内容已更改，请检查当前字段', true)
    put(now, u.k, u.old, false, u)
  },
})

let fillContext
const fillLabels = { 每周: '每周出勤', 城市: '期望城市', 组别: '申请组别' }
function openFills() {
  const s = now
  if (!s || !s.j.editable || !onPage(s.node)) return
  const mail = s.form(),
    fields = s.d.fields
  const keys = Object.keys(fields).filter((k) => fields[k].slots.length && mail[k].includes('待填'))
  if (!keys.length) return
  if (keys.some((k) => mail[k].split('待填').length !== fields[k].slots.length + 1))
    return toast('填写位置有变化，请手工补全剩余项', true)
  const slots = [...new Set(keys.flatMap((k) => fields[k].slots))]
  const box = sheet({
    object:'review',
    title: '仅补全这份申请',
    hint: '#'+s.j.id+' · '+s.j.role+'　同一项只填一次，不改变全局设置。',
    start: '#slot-value-0',
    stay: true,
    content: `<div class="rule-editor">${slots.map((name, i) => `<label>${h(fillLabels[name] || name)}<input type="text" maxlength="40" autocomplete="off" id="slot-value-${i}" placeholder="填写${h(fillLabels[name] || name)}"></label>`).join('')}</div><div id="slot-changes"></div>`,
    footer: btn('sheet-close', '取消') + btn('proof-place', '应用到邮件', 'check', 'main'),
  })
  const values = () => Object.fromEntries(slots.map((name, i) => [name, $('#slot-value-' + i).value.trim()]))
  function preview() {
    const r = values()
    const result = {}
    for (const k of keys) {
      let n = 0
      result[k] = mail[k].replaceAll('待填', () => r[fields[k].slots[n++]] || '待填')
    }
    $('#slot-changes').innerHTML = keys
      .map((k) => `<div class="proof-example"><small>${names[k]}</small><p>${lit(result[k])}</p></div>`)
      .join('')
    return result
  }
  fillContext = { s, keys, box, values, preview, mail }
  box.shade.addEventListener('input', preview)
  box.ok.then(() => {
    if (fillContext?.box === box) fillContext = null
  })
  preview()
  return true
}
function place() {
  const { s, keys, box, values, preview, mail } = fillContext
  if (top() !== box || s !== now || !onPage(s.node)) return
  const data = values()
  if (Object.values(data).some((v) => !v || v.includes('待填') || /[\r\n\x00-\x1F]/.test(v)))
    return toast('请填好每个项目', true)
  const update = preview()
  if (update.filename && (/[<>:"/\\|?*]/.test(update.filename) || update.filename.length > 112))
    return toast('生成的文件名过长或含有不支持的字符', true)
  if (keys.some((k) => update[k].length > field(k).maxLength || mail[k] !== field(k).value))
    return toast('邮件长度超过限制或编辑内容有变化', true)
  box.done(true)
  for (const k of keys) {
    const item = s.d.fields[k]
    let n = 0
    item.value = item.value.replaceAll('待填', () => data[item.slots[n++]] || '待填')
    item.safe = !item.conflict && !item.value.includes('待填')
    item.slots = []
    field(k).value = update[k]
  }
  s.d.warnings = [s.d.departmentWarning].filter(Boolean)
  s.node.innerHTML = render(s.d, s.j)
  s.write()
  toast('已补全 ' + keys.map((k) => names[k]).join('、') + '，只在这份申请生效')
}
actions({ 'proof-fill': openFills, 'proof-place': place })
