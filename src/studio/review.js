import {
  state,
  byId,
  source,
  set,
  ico,
  h,
  cx,
  $,
  $$,
  A,
  btn,
  badge,
  tabs,
  select,
  iconbtn,
  empty,
  region,
  actions,
  onKey,
  onChange,
  onInput,
  rpc,
  toast,
  setData,
  fail,
  jump,
  labelDate,
  refresh,
} from './ui.js'
import { sheet, close, check, input, copy, top } from './layers.js'
import { turnPanel } from './movement.js'
import { openKit } from './webform.js'
import { destinations } from './applycopy.js'
import { attachmentChip, confirmation, openDocuments } from './documents.js'
import { amend, undoAddition } from './amend.js'
import { loadProof, updateProof, alignEvidence } from './proof.js'
import { splitEditor, splitter } from './split-editor.js'
import { act } from './ui.js'
import { hooks } from './ui.js'
import { pending, recap, runBar, createRun, checkpoint, finish } from './round.js'
const inRun = () => f.scope === 'round' && f.round
const scopes = {
  渠道全部: '渠道累计',
  tasks: '待处理',
  focus: '优先岗',
  soon: '临期',
  marked: '收藏',
  drafts: '未改完',
  later: '明天再看',
  group: '同邮箱',
  last: '本轮新增',
  新增: '新增岗位',
  已投: '区间已发',
  全部: '全部岗位',
  待勘误: '待核对',
  待发: '待发',
  需要网申: '网申',
  核对邮箱: '核对邮箱',
  确认时效: '确认时效',
  核对机构: '核对机构',
  补全原文: '补全原文',
  核对格式: '格式要求',
  待核实: '待核实',
  备选: '备选',
  忽略: '已忽略',
  已手投: '已手投',
  排除: '已排除',
  已过期: '已过期',
  临近截止: '临近截止',
}
const labels = { addr: '收件人', subject: '标题', filename: '附件名', body: '正文' }
const common = ['tasks', 'focus', '需要网申', 'marked', 'drafts', 'later', '全部']
const listState = {
  scope: 'tasks',
  channel: '',
  q: '',
  order: 'rec',
  lane: '',
  dir: '',
  within: '',
  marked: false,
  day: 1,
}
let f = { ...listState },
  current = null,
  visible = [],
  selected = new Set(),
  saving = Promise.resolve(),
  editing = false,
  cachedAt = '',
  baseContent = '',
  dirty = false,
  autosave = 0,
  installed = 0,
  navigating = false,
  loading = false,
  further = null,
  searchTimer = 0,
  groupOnly = [],
  indexForScroll = 0,
  lastCache = '',
  usingDraft = false
let serial = 0,
  firstId = 0,
  selectionMode = false,
  activeSide = 'mail',
  origin = 'home',
  lastScroll = 0,
  wordSeq = 0
const keyNames = Object.keys(labels)
let lastField = ''
document.addEventListener('focusin',e=>{
  if(state.page!=='review')return
  const id=e.target.id||''
  if(id.startsWith('mail-')&&keyNames.includes(id.slice(5))) lastField=id
  else if(e.target.closest('#work-content')&&e.target.matches('input,textarea,select')) lastField=''
})
function captureEditor(){
  const here=document.activeElement?.id||''
  if(here.startsWith('mail-') && keyNames.includes(here.slice(5)))lastField=here
  const field=lastField&&document.getElementById(lastField)
  if(!field||!current||!field.offsetWidth||field.selectionStart==null)return null
  return {key:lastField,job:current.id,begin:field.selectionStart,end:field.selectionEnd,
    direction:field.selectionDirection,y:field.scrollTop,x:field.scrollLeft,outer:field.closest('.letter')?.scrollTop||0}
}
function replayEditor(mark){
  if(!mark||mark.job!==current?.id||!current||!keyNames.includes(mark.key.slice(5)))return
  const field=document.getElementById(mark.key)
  if(!field||!field.offsetWidth||field.disabled||field.selectionStart==null||top())return
  field.focus({preventScroll:true})
  field.setSelectionRange(mark.begin,mark.end,mark.direction)
  field.scrollTop=mark.y
  field.scrollLeft=mark.x
  const letter=field.closest('.letter')
  if(letter)letter.scrollTop=mark.outer||0
}
const nextDate = (x) => (x ? x.slice(5).replace('-', '/') : null)
function stamp() {
  return state.data.day
}
function keyOf(x) {
  return JSON.stringify(keyNames.map((k) => x[k] || ''))
}
function form() {
  const fields = Object.fromEntries(keyNames.map((k) => [k, $('#mail-' + k)?.value || '']))
  return fields
}
function allowed(id) {
  return current?.id === id && !!$('#mail-body')
}
function same(j) {
  return j && current && current.id === j.id
}
function reflect(lock) {
  const node = $('#scratch-status')
  if (!node) return
  node.className = lock === 'error' ? 'danger' : lock === 'done' ? 'grass' : 'dim'
  node.textContent =
    lock === 'done'
      ? '已暂存到本机'
      : lock === 'pending'
        ? '正在暂存…'
        : lock === 'error'
          ? '暂存失败，保留当前窗口'
          : ''
}
export async function flush() {
  clearTimeout(autosave)
  if (!current?.editable || !allowed(current.id) || !dirty) return saving
  const j = current,
    mail = form()
  const id = j.id,
    k = keyOf(mail)
  dirty = false
  if (k === lastCache) return saving
  reflect('pending')
  const work = saving
    .catch(() => {})
    .then(async () => {
      try {
        const newKey = await rpc('scratch', { id, version: j.version, mail, at: j.cacheAt })
        j.cacheAt = newKey
        j.cache = newKey ? mail : null
        if (j !== current) return
        lastCache = k
        const ws = state.data.work
        ws.drafts = ws.drafts.filter((i) => i !== id)
        if (newKey) ws.drafts.unshift(id)
        if (!dirty) reflect(newKey ? 'done' : 'none')
      } catch (e) {
        if (current === j) {
          dirty = true
          reflect('error')
        }
        throw e
      }
    })
  saving = work
  return work
}
function textChange(node) {
  if (node?.classList.contains('single') && !node.readOnly) {
    if (/[\r\n]/.test(node.value)) node.value = node.value.replace(/[\r\n]+/g, ' ')
  }
  if (!current?.editable) return
  if(node?.id?.startsWith('mail-')&&keyNames.includes(node.id.slice(5)))lastField=node.id
  dirty = true
  reflect('pending')
  clearTimeout(autosave)
  autosave = setTimeout(() => flush().catch(fail), 520)
  updateFields()
}
for (const k of keyNames) onInput['mail-' + k] = textChange
function updateMeter() {
  const area = $('#mail-body'),
    meter = $('#word-count')
  if (!area || !meter || !current) return
  const rule = current.sizeRule
  const selected =
    document.activeElement === area ? area.value.slice(area.selectionStart, area.selectionEnd).trim() : ''
  const text = selected || area.value.trim()
  const size = [...text].length,
    solid = [...text.replace(/\s/g, '')].length
  const leg = selected ? (rule?.part ? rule : rule?.segment) : rule
  const full = [...area.value.trim()].length
  const off =
    leg &&
    (leg.conflict ||
      ((selected || !leg.part) && ((leg.max && size > leg.max) || (leg.min && solid < leg.min))))
  const extra = leg ? ' / ' + leg.label : selected ? ' · 全文 ' + full + ' 字' : ''
  const label = selected ? '选中 ' : rule?.part ? '请选段 · ' : ''
  const message = label + size + ' 字' + extra
  if (meter.textContent !== message) meter.textContent = message
  meter.title =
    (rule ? rule.quote + '　' : '') +
    (selected ? '选中部分 ' : '全文 ') +
    size +
    ' 字，不计空白 ' +
    solid +
    ' 字。' +
    (rule?.part || rule?.segment ? '选中相应段落即可核对分段字数。' : '选中文字可单独计数。')
  meter.classList.toggle('size-limited', !!leg || !!selected)
  meter.classList.toggle('outside', !!off)
  meter.classList.toggle('pending-limit', !!rule?.part && !selected)
}
document.addEventListener('selectionchange', () => {
  if (document.activeElement?.id === 'mail-body') updateMeter()
})
document.addEventListener('focusout', (e) => {
  if (e.target?.id === 'mail-body') updateMeter()
})
export function currentNotice(j, text, mail) {
  if (!text || !mail || !j.editable || j.stale || !/缺少(?:城市|每周)/.test(text) ||
      !keyNames.some(k => j.mail[k].includes('待填')) ||
      keyNames.some(k => mail[k].includes('待填'))) return text
  const parts = text.split('；').filter(v => !/^缺少(?:城市|每周)$/.test(v.trim()))
  return ['初稿缺项已改动，请核对填写内容', ...parts].join('；')
}
function updateFields() {
  if (!current || !$('#mail-body')) return
  const mail = form()
  const staleDate=$('#retime-mail')
  if(staleDate)staleDate.hidden=!hasDrift(current,mail)
  const missing = keyNames.filter((k) => mail[k].includes('待填'))
  updateMeter()
  for (const k of keyNames) {
    const el = $('#mail-' + k)
    el.classList.toggle('incomplete', missing.includes(k) || (!mail[k].trim() && k !== 'body'))
  }
  const warning = $('.mail-panel .reason-box[data-original]')
  if (warning && current.editable && !current.stale) {
    const text = currentNotice(current, warning.dataset.original, mail)
    const label = $('span', warning)
    if (label && label.textContent !== text) {
      label.textContent = text
      warning.title = text
    }
  }
  const el = $('#field-issues')
  if (el) el.textContent = missing.length ? '待补全 ' + missing.map((k) => labels[k]).join('、') : ''
  const primary = $('#review-choice')
  if (primary && current.editable) {
    const html = primaryButton(current, mail)
    if (primary.dataset.choice !== html) {
      primary.dataset.choice = html
      primary.innerHTML = html
    }
  }
  updateProof()
}
function sortIds(ids) {
  const d = state.data,
    order = f.order
  const entry = ids.map(byId).filter(Boolean)
  if (order === 'date') entry.sort((a, b) => b.arrived.localeCompare(a.arrived) || b.id - a.id)
  if (order === 'due')
    entry.sort(
      (a, b) =>
        (a.due && a.due !== '?' ? a.due : '9999').localeCompare(b.due && b.due !== '?' ? b.due : '9999') ||
        b.score - a.score,
    )
  if (order === 'rec' && !['tasks', 'focus', '新增', '已投', 'soon'].includes(f.scope)) {
    const ranks = new Map(d.work.tasks.map((i, j) => [i, j]))
    entry.sort(
      (a, b) => (ranks.get(a.id) ?? 1e9) - (ranks.get(b.id) ?? 1e9) || b.score - a.score || b.id - a.id,
    )
  }
  return entry.map((v) => v.id)
}
function idsFor(k) {
  const d = state.data
  if (k === '渠道全部') return set('counted')
  if (k === 'last') return set('last').filter((id) => !f.channel || byId(id)?.channel === f.channel)
  if (k === 'group') return groupOnly
  if (k === 'round') return pending(f.round)
  if (k === 'soon') return set('临期勘误').filter((i) => !d.work.later.includes(i))
  if (k === '全部') return d.jobs.map((x) => x.id)
  if (Array.isArray(d.work[k])) return d.work[k]
  if (
    d.sets[k] ||
    ['新增', '已投', '待核实', '临近截止', '临期勘误', '已过期', '优先新增', '待勘误'].includes(k)
  )
    return set(k)
  return d.jobs.filter((j) => j.state === k || j.lane === k).map((j) => j.id)
}
function relevant(ids, keywords = true) {
  const d = state.data,
    needle = f.q.trim().toLowerCase()
  return ids.filter((id) => {
    const j = byId(id)
    if (
      !j ||
      (f.channel && j.channel !== f.channel) ||
      (f.lane && j.lane !== f.lane) ||
      (f.dir === 'yes' && !j.priority) ||
      (f.dir === 'no' && j.priority) ||
      (f.marked && !state.starred.has(j.id))
    )
      return false
    if (f.within && j.arrived.slice(0, 10) < f.within) return false
    if (
      keywords &&
      needle &&
      !further?.has(id) &&
      !(
        '#' + id === needle ||
        [j.role, j.lane, j.state, source(j.channel)?.name || ''].some((s) => s.toLowerCase().includes(needle))
      )
    )
      return false
    return true
  })
}
function groupName() {
  return f.channel ? source(f.channel)?.name || '单个渠道' : ''
}
function filterCount() {
  return [f.channel, f.lane, f.dir, f.within, f.marked, !['rec', 'keep'].includes(f.order)].filter(Boolean)
    .length
}
function header() {
  if (inRun()) return runBar(f.round, visible.length)
  const d = state.data,
    groups = [...common]
  if (!groups.includes(f.scope)) groups.splice(0, 0, f.scope)
  const tabsHtml = groups
    .map((k) => {
      const n = relevant(idsFor(k)).length
      return `<button ${A('review-scope', k)} aria-pressed="${k === f.scope}" class="${cx(k === f.scope)}">${h(k === 'group' && f.caption ? f.caption : scopes[k] || k)}<span class="num">${n}</span></button>`
    })
    .join('')
  return `<div class="review-title split"><div class="hgroup"><button class="icon-btn" ${A('return-from-review')} title="返回上一页">${ico('back')}</button><desk-object class="review-art" kind="review" aria-hidden="true"></desk-object><h1>岗位收件箱</h1>
 ${btn('to-library', '岗位库', 'grid', 'sm fine')}</div>
 <div class="row">${btn('select-many', selectionMode ? '完成多选' : '批量整理', 'list', 'fine') + btn('add', '补充 JD', 'plus', 'main')}</div></div>
 <div class="workbar split"><div class="queue-tabs">${tabsHtml}</div><div class="row">
 ${iconbtn('more-scopes', '更多状态', 'down', 'bordered')}
 ${btn('filters', '筛选' + (filterCount() ? ' · ' + filterCount() : ''), 'tune', filterCount() ? 'main sm' : 'sm')}
 </div></div>`
}
function listItem(id) {
  const j = byId(id),
    starred = state.starred.has(id),
    pending = state.data.work.drafts.includes(id)
  const today = j.due?.slice(0, 10) === stamp()
  const tag = j.lane === '需要网申' ? '网申' : j.state === '待勘误' ? j.lane : j.state
  const channel = source(j.channel)?.name
  return `<div class="job-row ${cx(id === current?.id)} ${cx(selected.has(id), 'picked')}" data-id="${id}">
  ${selectionMode ? `<input aria-label="选择岗位 ${id}" type="checkbox" data-action="batch-id" value="${id}" ${selected.has(id) ? 'checked' : ''}>` : ''}
  <button class="choose-job" ${A(selectionMode ? 'check-one' : 'open-job', id)}>
  <span class="job-mini ellipsis" title="${h(channel)}">${j.priority && j.state !== '排除' ? '<i></i>' : ''}#${id} &nbsp;·&nbsp; ${h(channel)}</span>
  <strong title="${h(j.role)}">${h(j.role)}</strong>
  <span class="job-tail">${badge(pending ? '有暂存' : tag, pending ? 'violet' : j.state === '待发' ? 'green' : j.lane === '需要网申' ? 'amber' : '')}
  ${j.duplicate > 1 ? `<small title="同收件人的候选岗位">${ico('stack', 12)}${j.duplicate}</small>` : ''}
  <small class="right ${today ? 'danger' : ''}">${today ? '今日截止' : j.due && j.due !== '?' ? h(nextDate(j.due.slice(0, 10))) + ' 截止' : ''}</small>
  </span></button>
  ${selectionMode ? '' : `<button ${A('star', id)} class="tiny-star ${cx(starred)}" title="${starred ? '取消收藏' : '收藏'}" aria-label="收藏岗位 ${id}" aria-pressed="${starred}">${ico('star', 16, starred)}</button>`}
 </div>`
}
function setList(reset = false) {
  const box = $('#work-list')
  if (!box) return
  const old = reset ? 0 : box.scrollTop
  const selectedId = visible.indexOf(current?.id)
  installed = Math.min(visible.length, Math.max(reset ? 0 : installed, 55, selectedId + 15))
  box.innerHTML =
    visible.slice(0, installed).map(listItem).join('') +
    (visible.length === 0
      ? inRun()
        ? pending(f.round).length
          ? empty(
              'search',
              '未匹配本轮岗位',
              '可清空搜索再查看',
              btn('reset-round-search', '清空搜索', '', 'sm'),
            )
          : ''
        : empty('search', '没有匹配项', '试试更少的条件', btn('clear-job-filter', '清空筛选', '', 'sm'))
      : '')
  box.scrollTop = old
  box.onscroll = () => {
    if (installed < visible.length && box.scrollTop + box.clientHeight > box.scrollHeight - 260) {
      const shown = installed
      installed = Math.min(visible.length, installed + 60)
      box.insertAdjacentHTML('beforeend', visible.slice(shown, installed).map(listItem).join(''))
    }
  }
  if (selectionMode) bulkBar()
}
function focusList() {
  const box = $('#work-list')
  if (!box || !current) return
  $$('.job-row.active', box).forEach((el) => el.classList.remove('active'))
  let row = $('.job-row[data-id="' + current.id + '"]', box)
  if (!row) {
    setList()
    row = $('.job-row[data-id="' + current.id + '"]', box)
  }
  row?.classList.add('active')
  if (row) {
    const rc = row.getBoundingClientRect(),
      limit = box.getBoundingClientRect()
    if (rc.top < limit.top || rc.bottom > limit.bottom)
      box.scrollTop += Math.round(rc.top - limit.top - (limit.height - rc.height) * 0.4)
  }
}
function bulkBar() {
  const box = $('#batchbar')
  if (!box) return
  box.innerHTML = `<label class="row"><input type="checkbox" data-action="all-ids" ${selected.size === Math.min(visible.length, 300) && selected.size ? 'checked' : ''}>选中 ${selected.size}</label><div class="row">${iconbtn('bulk-redraft', '批量对比并重写', 'spark') + iconbtn('bulk-mark', '收藏选中项', 'star', '', 'star') + iconbtn('bulk-mark', '明天再看', 'clock', '', 'tomorrow') + iconbtn('bulk-mark', '移回待处理', 'undo', '', 'return')}</div>`
}
function makeList() {
  return `<aside class="card queue"><div class="list-query">${ico('search', 16)}<input type="search" id="query-job" aria-label="搜索当前岗位" placeholder="搜岗位、邮箱或编号" value="${h(f.q)}"></div>
 ${selectionMode ? '<div id="batchbar" class="split"></div>' : ''}
 <div id="work-list" tabindex="-1"></div></aside>`
}

const highlight =
  /https:\/\/[A-Za-z0-9_.~:/?%&=+#\[\]()-]+|[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?:邮件主题|邮件标题|邮件名称|正文|格式要求|附件名|简历命名|命名格式|邮件名|投递格式|抄送|附上|成绩单|作品集|中英文简历|写作样本)[^\n。；;]{0,105}|(?:截止|截至|DDL|deadline)[^\n。；;]{0,40}/gi
function formatted(text) {
  let pos = 0,
    answer = ''
  for (const m of text.matchAll(highlight)) {
    const k = m[0],
      type = k.startsWith('https://')
        ? 'web'
        : k.includes('@')
          ? 'mail'
          : /^(?:截止|截至|ddl|deadline)/i.test(k)
            ? 'date'
            : 'fmt'
    answer += h(text.slice(pos, m.index)) + `<mark class="hl-${type}">${h(k)}</mark>`
    pos = m.index + k.length
  }
  return answer + h(text.slice(pos))
}
import {termFact} from './arrival.js'
export function blocks(raw, j) {
  const clean = raw
    .replace(/\r/g, '')
    .replace(
      /([^。！？;\n])\s+(岗位要求|岗位职责|福利待遇|投递方式|申请方式|实习地点|工作要求|任职要求|岗位说明|工作内容|简历投递|联系人|工作地点)[:：]/g,
      '$1\n$2：',
    )
    .replace(
      /([^\n])\s+(?=(?:岗位要求|资格要求|任职要求|投递要求|工作地点|简历邮箱|职责描述|投递方式|应聘流程|联系方式|任职资格|主要工作|职位要求|职位描述|工作描述|岗位描述|申请方式)[:：])/g,
      '$1\n',
    )
    .replace(/([。;；:：])\s*(?=\d{1,2}[.、](?!\d))/g, '$1\n')
    .replace(
      /([。；;])\s*(?=(?:任职要求|工作内容|投递方式|岗位说明|岗位职责|实习时间|工作地点|岗位要求)[:：])/g,
      '$1\n',
    )
  return (
    clean
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
      .map((line, i) => {
        if (!i && line === j.role) return ''
        const m = line.match(
          /^([【\[（]?(?:任职要求|实习要求|岗位职责|工作内容|职位描述|职位要求|职责描述|简历邮箱|任职资格|主要工作|工作描述|岗位描述|投递要求|岗位要求|公司名称|工作性质|工作地点|实习地点|福利待遇|申请方式|投递方式|岗位说明|简历邮箱|投递邮箱|简历投递|人员要求|招聘要求|实习时间|申请材料|联系方式)[】\]）]?[:：]?)(.*)$/,
        )
        if (
          m &&
          m[1].length >= 4 &&
          (m[1].endsWith(':') || m[1].endsWith('：') || !m[2] || m[1].includes('】'))
        ) {
          const side = m[2].trim()
          return `<div class="jd-block"><b>${h(m[1].replace(/[:：]$/, ''))}</b>${side ? (side.length < 26 ? ' &nbsp;' : '<br>') + formatted(side) : ''}</div>`
        }
        return `<p>${formatted(line)}</p>`
      })
      .join('') || formatted(raw)
  )
}
let exact = false,
  checking = false,
  rawY = 0
function showCheck(j) {
  if (!checking) return
  return loadProof(j, form, textChange, (k) => {
    if (current !== j) return
    const el = $('#mail-' + k)
    if (!el) return
    if (!el.getClientRects().length) act.side('mail')
    el.focus({ preventScroll: true })
    const idx = el.value.indexOf('待填')
    if (idx >= 0) el.setSelectionRange(idx, idx + 2)
    el.scrollIntoView({ block: 'nearest' })
  })
}
function jd(j) {
  const g = j.group.length
  const primaryLinks = destinations(j).filter((x) => !x.source)
  const sourceBar = `<div class="jd-links">${j.source ? btn('open-raw', '招聘原文', 'link', 'sm') : ''}
 ${primaryLinks
   .slice(0, 3)
   .map((x, i) =>
     btn(
       'open-link',
       x.kind +
         (primaryLinks.filter((y) => y.kind === x.kind).length > 1
           ? ' ' + (primaryLinks.filter((y) => y.kind === x.kind).indexOf(x) + 1)
           : ''),
       'ext',
       'sm',
       j.links.findIndex((y) => y.url === x.url),
       'title="' + h(x.host) + '"',
     ),
   )
   .join('')}
  ${primaryLinks.length > 3 ? btn('jd-links', '全部链接', '', 'sm') : ''}
  ${j.referenced?.length ? btn('related-articles', '关联文章 ' + j.referenced.length, 'link', 'sm') : ''}</div>`
  return `<section class="ref-panel area"><div class="panel-top split">
 ${tabs(
   [
     ['raw', '原文'],
     ['proof', '格式对照'],
   ],
   'ref-mode',
   checking ? 'proof' : 'raw',
   'proof-tabs',
 )}
  <div class="row">${g > 1 ? btn('compare', '同邮箱 ' + g, 'stack', 'sm', j.id) : ''}${['待勘误', '备选'].includes(j.state) ? iconbtn('amend', '给这份 JD 补充原文', 'plus') : ''}${iconbtn('copy-raw', '复制原文', 'copy')}</div></div>
 ${
   checking
     ? '<div class="ref-scroll proof" id="proof-list" tabindex="0" aria-label="格式对照"><small class="dim">正在读取原文中的要求…</small></div>'
     : `<div class="ref-scroll" tabindex="0" aria-label="职位描述">
 <div class="row ref-meta wrap">${byId(j.id)?.priority && j.state !== '排除' ? badge('优先', 'green') : ''}${badge(j.lane, j.lane === '已过期' ? 'red' : '')}${j.due && j.due !== '?' ? badge(j.due + ' 截止', 'amber') : ''}</div>
 <h2 class="job-name select">${h(j.role)}</h2><p class="ref-from">${h(j.channel)} · ${h(labelDate(j.recorded))} 入库</p>
   ${termFact(j)}
   ${j.wxSimilar?.length ? `<button class="edition-link ww-pair" ${A('wx-compare')}>${ico('warn', 15)}<span class="fill">疑似同岗，核对收件人</span>对照 ${ico('right', 14)}</button>` : ''}
   ${j.wxOrigins?.length ? `<details class="ww-history"><summary>${ico('chat', 15)}微信出处 · ${j.wxOrigins.length} 处</summary>${j.wxOrigins.map(x => `<div><b>${h(x.name)}</b> · ${x.method==='ocr'?'群消息识别':'公众号原文'} · ${x.observed?h(x.observed)+' 发布':h(labelDate(x.at))+' 收录'}${x.title ? '<br>'+h(x.title) : ''}</div>`).join('')}</details>` : ''}
   ${j.editions?.length ? `<button class="edition-link" ${A('same-opening')}>${ico('stack', 15)}<span class="fill">另有 ${j.editions.length} 份同岗原文</span>对照 ${ico('right', 14)}</button>` : ''}
  ${j.addition ? `<div class="jd-added row"><span>${h(j.addition.source || '已补充')} · ${h(labelDate(j.addition.at))}</span>${j.addition.canUndo ? btn('amend-undo', '撤销', 'undo', 'sm fine') : ''}</div>` : ''}
  <section class="raw select" id="jd-text">${exact ? '<div class="exact">' + formatted(j.raw) + '</div>' : blocks(j.raw, j)}</section>
 </div>`
 }
 <div class="ref-foot split">${sourceBar}<div class="row">${(checking ? iconbtn('ref-mode', '回到招聘原文', 'undo', '', 'raw') : iconbtn('exact', exact ? '恢复分段阅读' : '查看未分段原文', 'list', cx(exact, 'dark-ico')) + iconbtn('jump-field', '跳至投递要求', 'down')) + iconbtn('note', j.note ? '查看或编辑便签' : '添加便签', 'edit', j.note ? 'noted' : '')}</div></div></section>`
}
function webOnly(j, mail) {
  return !j.teaser && !mail.addr?.trim() && !j.cc && j.lane === '需要网申' && j.editable
}
function writer(j) {
  const view = !j.editable
  const payload = j.cache && !j.stale && j.editable ? j.cache : j.mail
  const web = webOnly(j, payload)
  const issue = [j.decision !== '人工处理' ? j.decision : '', j.warn].filter(Boolean).join(' · ')
  const very = j.stale || j.state === '待核实'
  const message = j.stale
    ? '另有旧版本暂存，点击查看差异'
    : j.state === '待核实'
      ? '上次结果未知，请在 163 邮箱核实。'
      : j.state === '待发'
        ? '已排队。需要修改时，请先将此申请移回待核对。'
        : j.state === '已投'
          ? '发送服务器已接受，此处保留投递时的邮件。'
          : web && !j.warn && !/截止|过期|风险|缺少|成绩单|英文|待核|时效|附件|注意/.test(issue)
            ? '请到原站申请，成功后回网申助手登记。'
            : issue || j.hint
  const fields = keyNames
    .slice(0, 3)
    .map(
      (
        k,
      ) => `<div class="mail-line" ${web && k !== 'filename' ? 'hidden' : ''}><button class="field-link" ${A('focus-format', k)} title="对照原文的${labels[k]}要求">${k === 'addr' && j.cc ? '收 / 抄' : labels[k]}</button>
 <textarea class="single" rows="1" spellcheck="false" autocomplete="off" aria-label="${labels[k]}" id="mail-${k}" placeholder="${k === 'addr' ? '无明确邮箱，请核对网申入口' : '请按原文补充'}" ${view ? 'readonly' : ''} maxlength="${{ addr: 1024, subject: 1200, filename: 480 }[k]}">${h(payload[k])}</textarea>
 ${iconbtn('copy-one', '复制' + labels[k], 'copy', '', k)}</div>`,
    )
    .join('')
  return `<section class="mail-panel area"><div class="panel-top split">
 <div class="row"><h3>${web ? '网申材料' : view ? '邮件记录' : '申请邮件'}</h3><small id="scratch-status" class="grass">${j.cache && !j.stale ? '已暂存到本机' : ''}</small></div>
  <div class="row mail-toolbar">${iconbtn('ai-job', !view && ['待勘误','备选'].includes(j.state) && !web ? 'AI 润色求职信' : 'AI 核对岗位', 'spark','ai-job-action')}${!view ? btn('rewrite', '重写', '', 'sm') : ''}${(web ? iconbtn('mail-fields', '展开邮件字段', 'mail') : iconbtn('read-letter', '预览邮件', 'eye')) + attachmentChip(j)}</div>
 </div>
 ${message ? `<button class="reason-box ${very ? 'red' : view || (web && message.startsWith('请到原站')) ? 'muted' : ''}" ${A('mail-issue')} data-original="${h(message)}" title="${h(message)}">${ico(very ? 'warn' : 'info', 15)}<span>${h(message)}</span>${ico('right', 14)}</button>` : ''}
 ${j.dateAdjustment?.note&&!j.stale&&!view?'<button class="reason-box date-fix" id="retime-mail" '+A('mail-retime')+'><span>'+h(j.dateAdjustment.note)+'</span>'+ico('right',15)+'</button>':''}
 <section class="letter" aria-label="${web ? '网申材料' : '邮件字段'}">${fields}
 <div class="mail-line m-body"><button ${A('focus-format', 'body')} class="field-link" title="对照原文的正文要求">正文</button><small id="field-issues" class="danger"></small><small class="right dim" id="word-count"></small>${iconbtn('copy-one', '复制正文', 'copy', '', 'body')}</div>
 <textarea id="mail-body" aria-label="正文" spellcheck="false" autocomplete="off" maxlength="32000" placeholder="如 JD 要求留空，此处可以留空" ${view ? 'readonly' : ''}>${h(payload.body)}</textarea>
 </section>
 <div class="fact-line">${j.fixed.map((t) => `<span>${h(t)}</span>`).join('')}</div></section>`
}
function hasDrift(j,mail){
  return !!j.dateAdjustment?.changes?.some(x=>['subject','filename','body'].some(k=>mail?.[k]?.includes(x.old)))
}
function primaryButton(j, mail) {
  if (j.teaser && !j.addition && j.source && !mail.addr?.trim())
    return btn('open-raw', '查看完整岗位', 'ext', 'main')
  if (j.lane === '需要网申') return btn('web-apply', '网申助手', 'ext', 'main')
  if (!mail.addr?.trim()) {
    if (j.lane === '核对邮箱') return btn('locate-email', '确认收件人', 'mail', 'main')
    if (['待勘误', '备选'].includes(j.state)) return btn('amend', '补全原文', 'plus', 'main')
    return btn('locate-email', '填写收件人', 'mail', 'main')
  }
  if (keyNames.some((k) => mail[k].includes('待填'))) return btn('fill-gaps', '补齐缺项', 'edit', 'main')
  if(j.arrival?.target?.start&&j.arrival.status!=='match')return btn('term-job','核实到岗时间','calendar','main',j.id)
  if(j.arrival?.warning)return btn('term-profile','修改到岗承诺','calendar','main',j.id)
  if(hasDrift(j,mail)&&!j.stale)return btn('mail-retime','更新到岗信息','calendar','main')
  return btn('send-check', '加入待发', 'check', 'main', null, 'title="先预览，再确认放入队列  Ctrl + Enter"')
}
function footer(j) {
  const position = visible.indexOf(j.id)
  const next = position >= 0 && position < visible.length - 1
  const initial = allowed(j.id) ? form() : j.mail
  const edit = btn('job-commit', '保存待核对', '', '', '待勘误', 'title="将当前内容保存为待核对稿  Ctrl + S"')
  let ops = ''
  if (j.editable) {
    ops =
      iconbtn('review-actions', '更多操作', 'more', 'bordered') +
      (j.state === '待勘误' || j.state === '备选'
        ? btn('tomorrow', j.later > stamp() ? '移回待处理' : '明天看', 'clock', 'fine')
        : '') +
      (j.teaser && !j.addition ? btn('amend', '补全 JD', 'plus') : edit) +
      `<span class="row" id="review-choice">${primaryButton(j, initial)}</span>`
  } else if (j.state === '待发') {
    ops =
      btn('job-commit', '取回修改', 'edit', '', '待勘误') +
      btn('page', '查看发送顺序', 'send', 'main', 'plan')
  } else {
    ops =
      (['已投', '已手投'].includes(j.state)
        ? btn('result-detail', '投递进展', 'chart', '', j.id)
        : btn('more-job', '原记录', 'jobs', '', j.id)) +
      btn('job-schedule', '跟进安排', 'calendar', 'main', j.id)
  }
  return `<div class="split review-foot">
 <div class="row">${iconbtn('prev-job', '上一条  Alt + ↑', 'left', 'bordered', null, position > 0 ? '' : 'disabled')}
 <span class="num">${position < 0 ? '—' : position + 1} / ${visible.length}</span>
 ${iconbtn('next-job', '下一条  Alt + ↓', 'right', 'bordered', null, next ? '' : 'disabled')}
  <button ${A('toggle-focus')} class="flat focus-toggle">${ico('expand', 16)}<span>${$('.review.zen') ? '退出专注' : '专注'}</span></button></div>
 <div class="row">${ops}</div></div>`
}
function content(j) {
  lastField=''
  const panel = $('#work-content')
  if (!panel) return
  if (!j) {
    if (inRun()) {
      if (pending(f.round).length)
        panel.innerHTML = empty(
          'search',
          '本轮没有匹配的岗位',
          '清空搜索后可继续核对。',
          btn('reset-round-search', '清空搜索', 'undo', 'main'),
        )
      else panel.innerHTML = finish(f.round)
      return
    }
    panel.innerHTML = empty(
      'circle',
      '这批岗位已看完',
      '可以换一组继续，也可以去看今天的投递安排。',
      `<div class="row">${btn('jobs', '回到待处理', 'list', '', 'tasks') + btn('page', '看投递安排', 'arrow', 'main', 'plan')}</div>`,
    )
    return
  }
  panel.dataset.side = activeSide
  panel.innerHTML = `<div class="narrow-title split">${tabs(
    [
      ['jd', '职位原文'],
      ['mail', '申请邮件'],
    ],
    'side',
    activeSide,
  )}
 <strong class="ellipsis">${h(j.role)}</strong></div><div class="splitwork">${jd(j)}${splitter}${writer(j)}</div>${footer(j)}`
  splitEditor($('.splitwork', panel))
  lastCache = keyOf(form())
  baseContent = keyOf(j.mail)
  dirty = false
  updateFields()
  rawY = 0
  showCheck(j)
}

async function load(id, remember = true) {
  const n = ++serial
  if (dirty || current) await flush()
  if (n !== serial || state.page !== 'review') return
  if (!id) {
    current = null
    if (inRun()) checkpoint(f.round, f.round.at)
    content(null)
    return
  }
  const previous = current?.id
  const j = await rpc('job', { id })
  if (n !== serial || state.page !== 'review') return
  current = j
  saving = Promise.resolve()
  content(j)
  if(previous && previous!==j.id){
    const direction=visible.indexOf(j.id)<visible.indexOf(previous)?-1:1
    turnPanel($('#work-content .ref-scroll'),direction)
    turnPanel($('#work-content .letter'),direction)
  }
  focusList()
  if (inRun()) checkpoint(f.round, id)
  else if (remember && ['待勘误', '备选'].includes(j.state)) {
    state.data.focus = { id, scope: f.scope, channel: f.channel }
    rpc('resume', state.data.focus).catch(fail)
  }
}
async function updateList(preferred = null, reset = false, preserve = true) {
  if (state.page !== 'review') return
  visible = sortIds(relevant(idsFor(f.scope)))
  const complete = !!inRun() && !pending(f.round).length
  $('.review').classList.toggle('round-complete', complete)
  if (complete) $('.review').classList.remove('zen')
  const use = visible.includes(preferred)
    ? preferred
    : visible.includes(current?.id)
      ? current.id
      : visible[0]
  const list = $('#work-list')
  const pos = list && !reset ? list.scrollTop : 0
  selected = new Set([...selected].filter((id) => visible.includes(id)))
  $('#review-top').innerHTML = header()
  if (!list || !!$('#batchbar') !== selectionMode) $('#queue-anchor').innerHTML = makeList()
  const field = $('#query-job')
  if (field.value !== f.q) field.value = f.q
  setList(reset)
  if (list && !reset) $('#work-list').scrollTop = pos
  if (preserve && use && use === current?.id && allowed(use)) {
    $('.review-foot').outerHTML = footer(current)
    if (preferred || reset) focusList()
  } else if (!inRun() && preserve && current && allowed(current.id) && editing && !reset && !preferred) {
    $('.review-foot').outerHTML = footer(current)
  } else await load(use)
}
async function switchFilters(options = {}, newId = null) {
  await flush()
  Object.assign(f, options)
  if (f.q === '') {
    further = null
    clearTimeout(searchTimer)
    wordSeq++
  }
  selected.clear()
  editing = false
  await updateList(newId, true)
}
async function changeTo(id) {
  if (id === current?.id) return
  await flush()
  editing = false
  await load(id)
}
async function move(by) {
  if (!current || navigating) return
  const i = visible.indexOf(current.id)
  const target = visible[i + by]
  if (!target) return
  navigating = true
  try {
    await changeTo(target)
  } finally {
    navigating = false
  }
}
async function skipRun() {
  if (!current || !inRun() || navigating) return
  navigating = true
  const id = current.id,
    idx = visible.indexOf(id)
  try {
    await flush()
    if (!allowed(id)) return
    f.round.passed[id] = '跳过'
    editing = false
    const next = visible[idx + 1] || visible.find((i) => i !== id)
    if (f.q && !next) {
      f.q = ''
      further = null
      wordSeq++
      clearTimeout(searchTimer)
    }
    toast('已从本轮跳过，保留岗位和草稿', false, `<button ${A('round-undo', id)}>撤销</button>`)
    await updateList(next, false, false)
  } finally {
    navigating = false
  }
}
async function restartSkipped() {
  if (!inRun()) return
  const ids = recap(f.round).skipped
  if (!ids.length) return
  const round = createRun(ids, f.round.name.replace(/ · 跳过$/, '') + ' · 跳过')
  if (f.round.library) round.library = structuredClone(f.round.library)
  await switchFilters({ ...listState, scope: 'round', order: 'keep', round }, ids[0])
}
function payload(j, target) {
  return { id: j.id, version: j.version, target, mail: form(), at: j.cacheAt }
}
function displayMail(mail, j, p = {}) {
  const field = (name, v) => `<div class="recap row"><b>${name}</b><span class="select">${h(v)}</span></div>`
  return `<div class="recap-job">${h(j.role)}</div>
 <section class="recap-box">${field(j.cc ? '收 / 抄' : '收件人', mail.addr || '未填写') + field('标题', mail.subject) + field('附件', mail.filename + (p.size ? '  ·  ' + Math.ceil(p.size / 1024) + ' KB' : ''))}</section>
 <p class="mailview select">${h(mail.body || '（按要求留空）')}</p>`
}
export async function commit(target) {
  if (!current || navigating) return
  const j = current,
    id = j.id,
    idx = visible.indexOf(id),
    another = visible[idx + 1]
  navigating = true
  try {
    await flush()
    if (!allowed(id)) return
    let detail = payload(j, target)
    if (target === '待发') {
      const p = await rpc('prepare', detail)
      if (!allowed(id)) return
      const risk = p.external || p.changed || p.special || p.warning || p.lengthNote
      const warnings = [
        p.changed ? '你改过收件人，请再次核实。' : '',
        p.external ? '请确认 JD 中未直接列出的地址。' : '',
        p.special ? '这条来自已排除或较早的记录。' : '',
        p.warning,
        p.lengthNote,
        p.queued.length ? '同一主收件人的其他待发岗位会转为备选。' : '',
      ]
        .filter(Boolean)
        .map(h)
        .join('<br>')
      const confirm = sheet({
        object:'review',
    title: '核对后加入待发',
        hint: p.live ? '已启用实投，进入窗口后将按规则发送。' : '当前没有启用实投。本次操作只加入待发队列。',
        stay: true,
        content:
          (warnings ? `<div class="notice red">${ico('warn')}<div>${warnings}</div></div>` : '') +
          confirmation(p.materials) +
          displayMail(detail.mail, j, p),
        footer:
          `<small class="dim fill">${risk ? '请核实投递对象及历史记录。' : '确认当前岗位、格式和收件人无误'}</small>` +
          btn('sheet-close', '返回修改') +
          btn(
            'sheet-ok',
            '确认加入待发',
            'check',
            risk ? 'risk' : 'main',
            null,
            p.materialKey ? 'disabled' : '',
          ),
      })
      const addDocument = $('#review-add-document', confirm.shade)
      if (addDocument) addDocument.addEventListener('click', () => confirm.done('documents'), { once: true })
      const approval = await confirm.ok
      if (approval === 'documents') {
        if (!allowed(id)) return
        navigating = false
        return editDocs()
      }
      if (!approval || p.materials?.separate?.length) return
      detail.checkedFiles = !!$('#doc-confirmed', confirm.shade)?.checked
      detail.nonce = p.nonce
    } else if (target === '已手投') {
      if (
        !(await check(
          '已完成手动投递',
          '只有已通过网申或其他方式提交后才需要标记。此操作会移出待发和待核对列表。',
          '标记已手投',
        ))
      )
        return
    } else if (target === '忽略') {
      if (
        !(await check(
          '忽略这份岗位',
          '将保存现有修改并移至已忽略。需要时可以在更多状态中找回。',
          '移至已忽略',
        ))
      )
        return
    }
    const snap = await rpc('commit', detail)
    if (!allowed(id)) return
    setData(snap)
    current = null
    dirty = false
    editing = false
    if (inRun()) {
      f.round.passed[id] = target === '待勘误' ? '暂留' : target
      if (f.q && !relevant(idsFor('round')).length) {
        f.q = ''
        further = null
        wordSeq++
        clearTimeout(searchTimer)
      }
    }
    const remaining = sortIds(relevant(idsFor(f.scope)))
    const next = remaining.includes(another)
      ? another
      : remaining.find((v, k) => k >= idx && v !== id) || remaining.find((v) => v !== id) || remaining[0]
    toast(
      j.state === '待发'
        ? '已取回，当前不会投递'
        : {
            待发: '已放入待发队列',
            已手投: '已记录手工提交',
            待勘误: '核对稿已保存',
            忽略: '已忽略此岗位',
            备选: '已移到备选',
          }[target],
    )
    if (f.originDetail && f.scope === 'group' && j.state !== '待发') {
      navigating = false
      return hooks.back()
    }
    await updateList(j.state === '待发' && remaining.includes(id) ? id : next, false, false)
    if (j.state === '待发' && !remaining.includes(id))
      await switchFilters({ ...listState, scope: 'tasks' }, id)
  } finally {
    navigating = false
  }
}
function filters() {
  const opts = [['', '全部渠道'], ...state.data.channels.map((s) => [s.id, s.name])]
  const kinds = [...new Set(state.data.jobs.map((j) => j.lane))]
  const from = (k) => new Date(Date.parse(stamp()) - (k - 1) * 86400000).toISOString().slice(0, 10)
  const field = (title, node) => `<label class="filter-elem"><span>${title}</span>${node}</label>`
  sheet({
    object:'review',
    title: '筛选岗位',
    size: 'narrow',
    hint: '对当前分组生效，可组合多个条件。',
    content: `<div class="col">
 ${field('采集渠道', select('f-channel', opts, f.channel, '渠道'))}
 ${field('处理方式', select('f-lane', [['', '不限'], ...kinds.map((k) => [k, k])], f.lane, '处理方式'))}
 ${field(
   '岗位方向',
   select(
     'f-dir',
     [
       ['', '全部'],
       ['yes', '优先方向'],
       ['no', '其他方向'],
     ],
     f.dir,
     '偏好',
   ),
 )}
 ${field(
   '首次入库',
   select(
     'f-time',
     [
       ['', '不限'],
       [from(1), '今天'],
       [from(7), '近 7 天'],
       [from(30), '近 30 天'],
     ],
     f.within,
     '日期',
   ),
 )}
 ${field('排序', select('f-order', [...(f.scope === 'group' ? [['keep', '沿用岗位库顺序']] : []), ['rec', '按推荐顺序'], ['date', '最新入库优先'], ['due', '最早截止优先']], f.order, '排序'))}
 <label class="row"><input id="f-star" type="checkbox" ${f.marked ? 'checked' : ''}>只看收藏</label></div>`,
    footer: btn('reset-filter', '清空条件') + btn('apply-filter', '应用筛选', 'check', 'main'),
  })
}
function moreScopes() {
  const entries = Object.entries(scopes).filter(([k]) => !['last', 'group', '渠道全部'].includes(k))
  sheet({
    object:'library',
    title: '选择岗位分组',
    hint: '分组统计保留当前筛选条件。',
    content: `<div class="more-grid">${entries.map(([k, title]) => `<button ${A('apply-scope', k)} class="${cx(f.scope === k)}">${h(title)}<small>${relevant(idsFor(k)).length}</small></button>`).join('')}</div>`,
  })
}
function moreActions() {
  const ops = [
    ['star', state.starred.has(current.id) ? '取消收藏' : '收藏这个岗位', 'star', current.id],
    ['note', '写便签', 'edit'],
    ['tags-edit', '查看与调整分类', 'tag', current.id],
    ...(['待勘误', '备选'].includes(current.state) ? [['amend', '给这份 JD 补充原文', 'plus']] : []),
    ['web-apply', '网申资料与简历', 'web'],
    ...(current.mail.addr && !current.mail.addr.includes(',')
      ? [['remember-job', '记住这个招聘邮箱', 'mail']]
      : []),
    ['send-check', '预览并加入待发', 'send'],
    ['job-commit', '已手动投递', 'check', '已手投'],
    ['job-commit', '移到备选', 'archive', '备选'],
    ['job-commit', '忽略这份岗位', 'close', '忽略'],
    ['revert', '丢弃暂存，恢复上次保存的版本', 'undo'],
    ['more-job', '打开完整记录', 'folder', current.id],
  ]
  sheet({
    object:'review',
    title: '这份申请',
    size: 'narrow',
    hint: current.role,
    content: `<div class="compact-links">${ops.map(([a, title, icoName, k]) => `<button ${A('pick-action', a)} data-key="${h(k || '')}">${ico(icoName, 18)}${h(title)}${ico('right', 15)}</button>`).join('')}</div>`,
  })
}
onInput['query-job'] = (el) => {
  const n = ++wordSeq
  clearTimeout(searchTimer)
  searchTimer = setTimeout(async () => {
    try {
      const q = el.value
      if (n !== wordSeq) return
      const ids = q.trim() ? await rpc('keywords', { query: q }) : null
      if (n !== wordSeq || !el.isConnected) return
      further = ids ? new Set(ids) : null
      await switchFilters({ q })
    } catch (e) {
      fail(e)
    }
  }, 185)
}

async function flag(ids, action, note) {
  if (!ids.length) {
    toast('请先选中岗位', true)
    return
  }

  await flush()

  const data = await rpc('mark', { ids, action, note })
  setData(data)
  if (current && ids.includes(current.id)) {
    if (action === 'note') current.note = note
    if (action === 'tomorrow') current.later = '9999'
    if (action === 'return') current.later = ''
  }
  selected.clear()
  editing = false
  if (action === 'tomorrow' || action === 'return') {
    if (inRun())
      for (const id of ids) {
        if (!f.round.ids.includes(id)) continue
        if (action === 'tomorrow' && data.work.later.includes(id)) f.round.passed[id] = '明天看'
        if (action === 'return' && f.round.passed[id] === '明天看') delete f.round.passed[id]
      }
    toast(
      action === 'tomorrow' ? ids.length + ' 个岗位已留到明天' : '已移回待处理',
      false,
      action === 'tomorrow' ? `<button ${A('return-bulk', ids.join(','))}>撤销</button>` : '',
    )
  }
  if (inRun() && action === 'tomorrow' && ids.includes(current?.id)) {
    const preferred = visible[visible.indexOf(current.id) + 1]
    if (f.q && !relevant(idsFor('round')).length) {
      f.q = ''
      further = null
      wordSeq++
      clearTimeout(searchTimer)
    }
    await updateList(preferred, false, false)
  } else if (f.originDetail && f.scope === 'group' && action === 'tomorrow' && ids.includes(current?.id))
    return hooks.back()
  else await updateList(current?.id, false, true)
  if (inRun() && action === 'return') checkpoint(f.round, current?.id)
  if (action === 'note' && current)
    $('#work-content [data-go="note"]')?.classList.toggle('noted', !!note.trim())
}
onChange['batch-id'] = (el) => {
  const id = Number(el.value)
  if (el.checked && selected.size >= 300) {
    toast('每次最多选 300 条', true)
    el.checked = false
    return
  }
  if (el.checked) selected.add(id)
  else selected.delete(id)
  el.closest('.job-row').classList.toggle('picked', el.checked)
  bulkBar()
}
onChange['all-ids'] = (el) => {
  selected = el.checked ? new Set(visible.slice(0, 300)) : new Set()
  setList()
}
let aiUndo = null
export function activeApplication() {
  if (state.page !== 'review' || !current || !allowed(current.id)) return null
  return {id:current.id, role:current.role, canWrite:current.editable &&
    ['待勘误','备选'].includes(current.state) && !webOnly(current, form()) && !current.stale}
}
export async function putAssistantDraft(token) {
  if (!activeApplication()?.canWrite) throw new Error('请回到这份待核对的申请。')
  const j=current
  await flush()
  const proposal=await rpc('ai-replacement',{token})
  if (j !== current || activeApplication()?.id !== proposal.id ||
      proposal.version !== current.version || proposal.saved !== current.cacheAt ||
      form().body !== proposal.original || dirty) throw new Error('当前草稿已变，请重新核对。')
  aiUndo={id:j.id, version:j.version, before:proposal.original, after:proposal.body}
  $('#mail-body').value=proposal.body
  textChange($('#mail-body'))
  await flush()
  act.side('mail')
  return j.id
}
export function canUndoAssistant() {
  return !!(aiUndo && activeApplication()?.id === aiUndo.id && current.version === aiUndo.version && form().body === aiUndo.after)
}
export async function undoAssistant() {
  if(!canUndoAssistant())return toast('正文已变化，不能直接撤销这次替换。',true)
  $('#mail-body').value=aiUndo.before
  textChange($('#mail-body'))
  aiUndo=null
  await flush()
  toast('已恢复润色前的正文')
}
function applyText(mail) {
  const j = current
  if (!j?.editable) return
  for (const k of keyNames) {
    $('#mail-' + k).value = mail[k] || ''
  }
  textChange()
}
async function compare(id) {
  await flush()
  const c = await rpc('compare', { id: Number(id) })
  const summary = c.jobs
    .map(
      (
        j,
      ) => `<article class="compare-job ${cx(current?.id === j.id)}"><div class="split"><div class="row">${badge(j.state, j.state === '待发' ? 'green' : '')}${j.star ? badge('优先', 'violet') : ''}<small class="dim">#${j.id}</small></div>
 <div class="row">${btn('jump-compared', '核对', '', 'sm', j.id)}${j.editable ? btn('hide-others', '保留此项', 'check', 'sm', j.id) : ''}</div></div>
 <h3>${h(j.role)}</h3><p class="select">${h(j.snippet)}</p></article>`,
    )
    .join('')
  sheet({
    size: 'wide',
    object:'review',
    title: '同邮箱对比 · ' + c.jobs.length + ' 个岗位',
    hint: c.addr + '  ·  保留只收起同组未人工编辑的待核对稿，不会把所选岗位加入待发。',
    content: `<div class="compare-jobs">${summary}</div>`,
    footer:
      (c.jobs.some((j) => j.hidden) ? btn('restore-others', '恢复同组备选', 'undo', '', id) : '') +
      btn('sheet-close', '返回核对', '', 'main'),
  })
}
async function shift(id, undo) {
  if (
    !undo &&
    !(await check(
      '只保留这条候选',
      '其他未人工核对的同组待核对稿将移至备选。已在待发队列的岗位不受影响。',
      '收起其他草稿',
    ))
  )
    return
  const d = await rpc('group', { id: +id, undo })
  setData(d)
  close()
  toast(undo ? '已恢复同组候选' : '其他未改动的候选已收起')
  if (state.page === 'review') await updateList(+id, true, false)
  else await refresh(d)
}
function issue() {
  const j = current
  sheet({
    object:'review',
    title: '核对提示',
    hint: j.cache || dirty ? '以下是原稿的核对记录，请对照当前编辑内容。' : '',
    content: `<div class="col">${[j.hint, j.decision, j.warn]
      .filter(Boolean)
      .map((v) => `<p class="select">${h(v)}</p>`)
      .join('')}
 ${j.changedProfile ? '<div class="notice">资料或简历版本已更新，建议对照正文后再排队。</div>' : ''}
 ${j.stale ? '<div class="notice red">请核对旧版暂存，当前显示的是台账里的新版本。旧内容仅用于参考，不能直接放行。</div>' + displayMail(j.cache, j) : ''}</div>`,
    footer: btn('sheet-close', '知道了', '', 'main'),
  })
}
function webLinks(j) {
  return destinations(j).map((x) => ({ title: x.kind + ' · ' + x.host, url: x.url }))
}
export async function openUrl(url, id, k = 'job') {
  if (!url) return
  const host = new URL(url).host
  if (
    await check('在浏览器打开 ' + host, '请核对地址，外部网页会使用默认浏览器打开。', '打开网页', {
      icon: 'link',
      extra: '<p class="select external-preview">' + h(url) + '</p>',
    })
  ) {
    await rpc('launch', { kind: k, id, url })
  }
}
async function webApply() {
  const j = current,
    u = webLinks(j)
  if (!u.length) {
    issue()
    return
  }
  if (u.length === 1) return openUrl(u[0].url, j.id)
  sheet({
    object:'source',
    title: '原文提供的链接',
    hint: '请核对实际招聘主体和域名后再进入。',
    content:
      '<div class="external-list">' +
      u
        .map((l, i) => `<button ${A('visit-job', i)}><b>${h(l.title)}</b><span>${h(l.url)}</span></button>`)
        .join('') +
      '</div>',
  })
}
async function editDescription(undo) {
  const j = current
  if (!j || navigating || !['待勘误', '备选'].includes(j.state)) return
  navigating = true
  try {
    await flush()
    if (!allowed(j.id)) return
    const snap = await (undo ? undoAddition(j) : amend(j))
    if (!snap || !allowed(j.id)) return
    setData(snap)
    current = null
    dirty = editing = false
    if (!inRun() && f.scope !== 'group' && !relevant(idsFor(f.scope)).includes(j.id))
      f = { ...listState, scope: '全部' }
    await updateList(j.id, false, false)
    toast(
      undo ? '已恢复上一版 JD 和草稿' : '已补充原文，仍保留在原岗位',
      false,
      undo ? '' : `<button ${A('amend-undo', j.id)}>撤销</button>`,
    )
  } finally {
    navigating = false
  }
}
async function webKit() {
  const j = current
  if (!j?.editable) return
  await flush()
  if (!allowed(j.id)) return
  return openKit(
    j,
    form(),
    async (id, name) => {
      if (!allowed(id)) return toast('当前申请已变化，请重新核对', true)
      if (name && form().filename !== name) {
        $('#mail-filename').value = name
        textChange()
      }
      return commit('已手投')
    },
    async (file) => {
      await editDocs(file)
      return allowed(j.id) ? form() : null
    },
  )
}
async function editDocs(filename) {
  if (!current || navigating) return
  const j = current
  await flush()
  if (!allowed(j.id)) return
  const fields = form()
  if (filename) fields.filename = filename
  await openDocuments(j, fields, (media, after, before) => {
    if (!allowed(j.id)) return
    j.materials = media
    $('#doc-label').outerHTML = attachmentChip(j)
    if (after?.kind === 'work' || before?.kind === 'work') {
      const body = $('#mail-body')
      const prev = before?.filename || '待填作品链接或附件名'
      const next = after?.filename || '待填作品链接或附件名'
      const lines = body.value.split('\n')
      const slot = lines.findIndex((x) => x.trim() === 'Past work example (attachment or link):')
      if (slot !== -1 && lines[slot + 1]?.trim() === prev) {
        lines[slot + 1] = next
        body.value = lines.join('\n')
        textChange(body)
      }
    }
    updateFields()
  })
}
actions({
  'reset-round-search': () => switchFilters({ q: '' }, f.round?.at),
  'round-skip': skipRun,
  'round-undo': async (id) => {
    if (state.page!=='review' || !inRun() || f.round.passed[id] !== '跳过') return toast('岗位仍在待核对列表')
    delete f.round.passed[id]
    checkpoint(f.round, +id, true, +id)
    await switchFilters({ q: '' }, +id)
  },
  'round-retry': restartSkipped,
  'review-scope': (k) => switchFilters({ scope: k }),
  'apply-scope': (k) => {
    close()
    return switchFilters({ scope: k })
  },
  'remember-job': async () => {
    await flush()
    const { rememberJob } = await import('./rules.js')
    return rememberJob(current, form().addr)
  },
  'more-scopes': moreScopes,
  'review-actions': moreActions,
  filters,
  'pick-action': async (a, b, e) => {
    const k = b.dataset.key
    close()
    const { act } = await import('./ui.js')
    await act[a](k, b, e)
  },
  'apply-filter': () => {
    const p = {
      channel: $('#f-channel').value,
      lane: $('#f-lane').value,
      within: $('#f-time').value,
      dir: $('#f-dir').value,
      order: $('#f-order').value,
      marked: $('#f-star').checked,
    }
    close()
    return switchFilters(p)
  },
  'reset-filter': () => {
    close()
    return switchFilters({ ...listState, scope: f.scope })
  },
  'clear-job-filter': () => switchFilters({ ...listState, scope: '全部' }),
  'select-many': () => {
    selectionMode = !selectionMode
    selected.clear()
    return updateList()
  },
  'check-one': (k) => $('.job-row[data-id="' + Number(k) + '"] input')?.click(),
  'bulk-mark': (a) => flag([...selected], a),
  'bulk-redraft': async () => {
    if (!selected.size) return toast('请先勾选需要更新的草稿')
    if (selected.size > 150) return toast('一次可更新 150 份，请减少选择后重试')
    const { act } = await import('./ui.js')
    return act['bulk-open']([...selected])
  },
  'return-bulk': (ids) =>
    state.page === 'review'
      ? flag(ids.split(',').map(Number), 'return')
      : rpc('mark', { ids: ids.split(',').map(Number), action: 'return' }).then(refresh),
  'open-job': (k) => changeTo(+k),
  'prev-job': () => move(-1),
  'next-job': () => move(1),
  'return-from-review': () => hooks.back(),
  'to-library': () => hooks.openLibrary(),
  side: (side) => {
    activeSide = side
    $('#work-content').dataset.side = side
    $$('.narrow-title [data-go="side"]').forEach((b) => {
      b.classList.toggle('active', b.dataset.v === side)
      b.setAttribute('aria-pressed', b.dataset.v === side)
    })
  },
  'toggle-focus': () => {
    $('.review').classList.toggle('zen')
    $('.focus-toggle span').textContent = $('.review').classList.contains('zen') ? '退出专注' : '专注'
  },
  star: (id) => flag([+id], state.starred.has(+id) ? 'unstar' : 'star'),
  tomorrow: () => flag([current.id], current.later > stamp() ? 'return' : 'tomorrow'),
  note: async () => {
    const s = await input(
      '本机便签',
      '只有你和使用这台电脑的助理能在台账看到，内容不会放入邮件。',
      current.note,
    )
    if (s != null) {
      await flag([current.id], 'note', s)
      toast('便签已保存')
    }
  },
  'copy-raw': () => copy(current.raw),
  'mail-fields': (_, button) => {
    const rows = ['addr', 'subject'].map((k) => $('#mail-' + k)?.closest('.mail-line'))
    if (!rows.every(Boolean)) return
    const open = rows[0].hidden
    for (const row of rows) row.hidden = !open
    button.title = open ? '收起邮件字段' : '展开邮件字段'
    button.setAttribute('aria-label', button.title)
    button.setAttribute('aria-expanded', String(open))
    if (open) $('#mail-addr').focus()
  },
  'copy-one': (k) => copy(form()[k]),
  'read-letter': () =>
    sheet({
      object:'reply',
    title: '邮件预览',
      hint: '正文按纯文本发送，附件为已选 PDF 的副本。',
      content: displayMail(form(), current),
      footer: btn('sheet-close', '返回核对', '', 'main'),
    }),
  'mail-issue': issue,
  'open-raw': () => openUrl(current.source, current.id),
  'wx-compare': () => {
    const group = current?.wxSimilar
    if (!group?.length) return
    return sheet({
      object:'source',
      title:'核对相似岗位的收件人',
      hint:'岗位名称相同，正文相似。请先核实团队和邮箱，再决定是否分别投递。',
      size:'wide',
      content:`<div class="edition-grid">${group.map((x,i)=>`<section>
        <div class="split"><strong>${i?'相似岗位':'当前岗位'} · #${x.id}</strong>${badge(x.state,i ? '' : 'green')}</div>
        <small class="dim">${h(x.channel||'微信')} · ${h(x.day || labelDate(x.time))}</small>
        <div class="edition-line different"><small>原文邮箱</small><b class="select ww-address">${x.contacts.map(v=>h(v)).join('<br>')||'未能完整识别'}</b></div>
        <div class="edition-line"><small>岗位</small><div class="select">${h(x.role)}</div></div>
        <details><summary>查看原文</summary><p class="select">${h(x.raw)}</p></details></section>`).join('')}</div>`,
      footer:btn('sheet-close','返回核对','','main'),
    })
  },
  'same-opening': () => {
    const j = current
    if (!j?.editions?.length) return
    const docs = [{ channel: j.channel, at: j.recorded, text: j.raw, ...j.original }, ...j.editions]
    const loc = docs.map((d) => (d.locations || []).slice().sort().join('、')).filter(Boolean)
    const differ = new Set(loc).size > 1
    const first = j.links.findIndex((x) => x.direct)
    const place = (k) => (k?.length ? h(k.join('、')) : '此份未注明')
    return sheet({
      object:'source',
    title: '同一岗位的不同出处',
      hint: j.role,
      size: 'wide',
      content: `<div class="edition-key split"><span>企业申请编号相同，沿用原草稿和投递记录。</span>
      ${first >= 0 ? btn('open-link', j.links[first].host, 'ext', 'sm', first) : ''}</div>
      ${differ ? `<div class="notice">${ico('info', 16)}<span>各处列出的地点不同，请以企业页面为准。</span></div>` : ''}
      <div class="edition-grid">${docs
        .map(
          (v, i) => `<section>
       <div class="split"><strong>${h(v.channel)}</strong>${badge(i ? '补充出处' : '主记录', i ? '' : 'green')}</div>
       <small class="dim">${v.posted ? h(v.posted) + ' 发布' : h(labelDate(v.at)) + ' 收录'}</small>
       <div class="edition-line${differ ? ' different' : ''}"><small>工作地点</small><b>${place(v.locations)}</b></div>
       <div class="edition-line"><small>岗位职责</small><div class="select">${h(v.duties || '见下方原文')}</div></div>
       <div class="edition-line"><small>招聘条件</small><div class="select">${h(v.conditions || '这份资料未单列条件')}</div></div>
       <details><summary>完整记录</summary><p class="select">${h(v.text)}</p>${btn('copy-edition', '复制这份记录', 'copy', 'sm', i)}</details>
      </section>`,
        )
        .join('')}</div>`,
    })
  },
  'copy-edition': (i) => {
    const text = +i === 0 ? current.raw : current.editions?.[+i - 1]?.text
    if (text) return copy(text)
  },
  'related-articles': () => {
    const list = current?.referenced
    if (!list?.length) return
    return sheet({
      object:'source',
    title: '关联文章',
      hint: '同一岗位从多个渠道收到，沿用一份申请。',
      content: `<div class="extra-rows">${list
        .map(
          (r) => `<div class="split">
      <div class="dotbox violet">${ico('link')}</div>
      <div class="fill"><b class="select">${h(r.source)}</b><p>${h(r.at.slice(0, 10))} · ${h(r.origin)}</p></div>
      ${btn('related-link', '打开原文', 'ext', 'sm', r.id)}</div>`,
        )
        .join('')}</div>`,
      footer: btn('sheet-close', '返回岗位', '', 'main'),
    })
  },
  'related-link': async (id) => {
    if (!current?.referenced.some((item) => item.id === +id)) return
    const url = await rpc('extra-link', { id: +id, kind: 'article' })
    return openUrl(url, +id, 'article')
  },
  'open-link': (i) => openUrl(current.links[+i].url, current.id),
  'visit-job': (i) => {
    close()
    return openUrl(webLinks(current)[+i].url, current.id)
  },
  'jd-links': webApply,
  'web-apply': webKit,
  'docs-open': () => editDocs(),
  amend: () => editDescription(false),
  'amend-undo': (id) => (id && +id !== current?.id ? toast('请打开原岗位撤销补充') : editDescription(true)),
  'locate-email': () => {
    if (checking) act['ref-mode']('raw')
    act['jump-field']()
    act.side('mail')
    $('#mail-addr')?.focus()
    toast('请对照原文填写招聘邮箱，咨询地址不用于投递')
  },
  'fill-gaps': async () => {
    const job = current
    if (!job) return
    if (!checking) await act['ref-mode']('proof')
    if (current !== job || top() || !checking || state.page !== 'review') return
    const fields = form()
    const key = keyNames.find((k) => fields[k].includes('待填'))
    if (!key) return
    const guided = $('#proof-list [data-go=proof-fill]')
    if (guided && !guided.hidden && act['proof-fill']() === true) return
    act.side('mail')
    const node = $('#mail-' + key),
      start = node.value.indexOf('待填')
    node.focus()
    node.setSelectionRange(
      start,
      start +
        (node.value.slice(start).startsWith('待填作品链接或附件名') ? '待填作品链接或附件名'.length : 2),
    )
  },
  exact: () => {
    exact = !exact
    $('.ref-panel').outerHTML = jd(current)
  },
  'focus-format': async (k) => {
    const j = current
    if (!j || !keyNames.includes(k)) return
    if (!$('.ref-panel')?.offsetWidth) act.side('jd')
    if (!checking) await act['ref-mode']('proof')
    if (j !== current) return
    const input = $('#mail-' + k)
    if (input?.offsetWidth) input.focus({ preventScroll: true })
    alignEvidence(k, true)
  },
  'ref-mode': (v) => {
    const b = v === 'proof'
    if (b === checking || !current) return
    if (b) rawY = $('.ref-scroll').scrollTop
    checking = b
    $('.ref-panel').outerHTML = jd(current)
    if (b) return showCheck(current)
    else $('.ref-scroll').scrollTop = rawY
  },
  'jump-field': () => {
    const a = $('.ref-scroll'),
      mark = $('mark.hl-fmt', a) || $('mark.hl-mail,mark.hl-web', a)
    if (mark) mark.scrollIntoView({ block: 'center', behavior: 'smooth' })
    else a.scrollTo({ top: a.scrollHeight, behavior: 'smooth' })
  },
  'send-check': () => commit('待发'),
  'job-commit': (k) => commit(k),
  'mail-retime':async()=>{
    const j=current
    if(!j?.editable||j.stale)return
    const old=form()
    const result=await rpc('arrival-adjust',{id:j.id,version:j.version,mail:old})
    if(j!==current||keyOf(old)!==keyOf(form()))return
    if(!result.note){j.dateAdjustment={};updateFields();return toast('当前草稿的日期已更新')}
    if(!Object.keys(result.edits||{}).length)return toast(result.note,true)
    const edits=[...new Set(result.changes.map(x=>x.field+'　'+x.old+'  →  '+x.new))].join('\n')
    if(!await check('更新这份草稿的到岗时间？',edits+'\n\n只调整列出的日期，保留其余内容。核对后再加入待发。','更新草稿'))return
    if(j!==current||keyOf(old)!==keyOf(form()))return toast('草稿已变化，请重新核对',true)
    const valid=await rpc('arrival-adjust',{id:j.id,version:j.version,mail:old})
    if(j!==current||keyOf(old)!==keyOf(form())||JSON.stringify(result)!==JSON.stringify(valid))return toast('资料已改变，请刷新后再操作',true)
    j.dateAdjustment={}
    applyText({...old,...result.edits})
    await flush()
    toast('已调整到岗日期，草稿已暂存')
  },
  rewrite: async () => {
    const j = current
    await flush()
    const { chooseDraft } = await import('./writing.js')
    if (j !== current) return
    const next = await chooseDraft(j, form())
    if (!next || j !== current) return
    applyText(next)
    await flush()
    toast('新稿已暂存')
  },
  revert: async () => {
    if (await check('放弃暂存改动', '恢复到最近一次保存进台账的内容。', '恢复')) {
      applyText(current.mail)
      await flush()
      toast('已恢复原稿')
    }
  },
  compare: compare,
  'jump-compared': (id) => {
    close()
    return jump('review', { id: +id, scope: '全部' })
  },
  'hide-others': (id) => shift(id, false),
  'restore-others': (id) => shift(id, true),
})
onKey.push((e) => {
  if (state.page !== 'review') return false
  if (e.key === 'Enter' && e.target.classList?.contains('single') && !e.ctrlKey) {
    e.preventDefault()
    const k = keyNames.indexOf(e.target.id.slice(5))
    $('#mail-' + keyNames[k + 1])?.focus()
    return true
  }
  const handle = (fn) => {
    e.preventDefault()
    if (!e.repeat) Promise.resolve().then(fn).catch(fail)
    return true
  }
  if (e.altKey && e.key === 'ArrowDown') return handle(() => move(1))
  if (e.altKey && e.key.toLowerCase() === 's' && inRun()) return handle(skipRun)
  if (e.altKey && e.key === 'ArrowUp') return handle(() => move(-1))
  if (e.altKey && e.key === '1' && current)
    return handle(() => {
      act.side('jd')
      act['ref-mode'](checking ? 'raw' : 'proof')
    })
  if (e.ctrlKey && e.key.toLowerCase() === 's' && current?.editable) return handle(() => commit('待勘误'))
  if (e.ctrlKey && e.key === 'Enter' && current?.editable)
    return handle(() => $('#review-choice button')?.click())
  if (e.key === 'Escape' && $('.review.zen')) return handle(() => $('.focus-toggle').click())
  if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName))
    return handle(() => $('#query-job')?.focus())
  return false
})
export const review = {
  capture() {
    return {
      ...f,
      round: f.round ? structuredClone(f.round) : null,
      id: current?.id || (f.originDetail && f.scope==='group' && Number($('#work-list .job-row.active')?.dataset.id)) || 0,
      ids: groupOnly.slice(),
      zen: !!$('.review.zen'),
      side: activeSide,
      refocus: captureEditor(),
      proof: checking,
      rawY,
    }
  },
  async leaving() {
    if (navigating) return false
    await flush()
    if (inRun()) checkpoint(f.round, current?.id || f.round.at)
    $('[data-go=round-undo]')?.closest('.toast')?.remove()
    serial++
    wordSeq++
    clearTimeout(searchTimer)
    return true
  },
  async enter(params) {
    if (params.from && params.from !== 'review') origin = params.from
    const d = state.data
    const resume = params.scope === 'resume' ? d.focus : null
    f = { ...listState, ...params }
    delete f.from
    if (resume)
      f = { ...listState, scope: resume.scope || 'tasks', channel: resume.channel || '', id: resume.id }
    groupOnly = params.ids || []
    firstId = Number(f.id || 0)
    if (firstId && !inRun() && !relevant(idsFor(f.scope), false).includes(firstId))
      f = { ...listState, scope: '全部' }
    installed = 0
    current = null
    selected.clear()
    selectionMode = false
    further = null
    dirty = false
    editing = false
    activeSide = params.side || 'mail'
    if (params.replay || params.proof === true) checking = !!params.proof
    if (f.q) further = new Set(await rpc('keywords', { query: f.q }))
  },
  async paint(change) {
    if (change || !$('#work-content')) {
      region().innerHTML = `<section class="review"><div id="review-top"></div><div class="review-body"><div id="queue-anchor"></div><div id="work-content" class="card"></div></div></section>`
      if (f.zen) $('.review').classList.add('zen')
      await updateList(firstId, true, false)
      if(f.replay && current?.id===firstId){
        if(checking)rawY=f.rawY||0
        replayEditor(f.refocus)
      }
      delete f.refocus
    } else {
      const item = byId(current?.id)
      if (item && current && item.state !== current.state) {
        if (dirty || current.cache) {
          toast('当前记录已更新。本机暂存仍保留，请核对最新状态。', true)
          return
        }
        current = null
      }
      if(current&&item&&(
        current.arrival?.target?.version!==state.data.arrival?.version||
        ['confirmed','status','conflict','label'].some(k=>current.arrival?.[k]!==item.arrival?.[k]))){
        await updateList(current.id,false,false)
        return
      }
      editing = !!current
      await updateList()
    }
  },
}
