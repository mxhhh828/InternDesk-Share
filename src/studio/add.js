import {
  state,
  byId,
  h,
  $,
  $$,
  ico,
  A,
  cx,
  btn,
  badge,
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
  fail,
  setData,
} from './ui.js'
import { close, copy, sheet, top, check } from './layers.js'
import { flush } from './review.js'
import { onKey } from './ui.js'
import { previewCards } from './amend.js'

let addState, lastBatch
const accept = '.png,.jpg,.jpeg,.bmp,.pdf,.txt,.md,.url,.docx,.xlsx,.eml,.htm,.html,.csv,.tsv,.json,.jsonl'
import {termNames} from './arrival.js'
export function hasInput() {
  return !!(addState?.dialog?.shade?.isConnected && (addState.busy || addState.text.trim()))
}
function describe() {
  const x = addState,
    live = x.busy
  if (!x.dialog.shade.isConnected) return
  const editor = $('#add-text')
  if (editor) {
    editor.readOnly = live
    for (const action of ['separator', 'clear-add']) {
      const b = $('[data-go=' + action + ']')
      if (b) b.disabled = live
    }
    const label = $('#import-label')
    label.className = 'row'
    label.innerHTML = live
      ? `<desk-loading kind="parse" label="${h(x.message)}"></desk-loading>`
      : `<b>${x.files} 个文件</b>　${num(x.text.length)} 字${x.held ? '　·　需要核对' : ''}`
    $('#inspect').disabled = live || !x.text.trim()
    $('.add-options>button').disabled = live
    $('#choose-file').disabled = live
  }
}
function compose() {
  const x = addState
  x.read = null
  $('.sheetbody', x.dialog.shade).innerHTML = `<div class="add-options split">
 <button class="add-upload" data-go="pick-file">
 <span class="dotbox violet">${ico('upload', 20)}</span><span class="fill"><b>选择文件或招聘截图</b>
 <small>支持 PDF、图片、Word、Excel、群聊导出等，每个文件不超过 5 MB</small></span>${ico('plus', 20)}</button>
 <input type="file" hidden id="choose-file" multiple accept="${accept}"></div>
  <div class="split add-label"><b>${x.article ? '这篇文章里的岗位' : '职位原文或公开链接'}</b><button class="flat" data-go="separator">${ico('plus', 14)}分隔下一条</button></div>
 <textarea id="add-text" class="addbox" placeholder="在这里按 Ctrl + V 粘贴文字、公众号链接或截图。&#10;&#10;同一批有多个岗位时，单独一行写 --- 可以手动分隔。&#10;只有链接时，每行一个。" spellcheck="false" maxlength="155000">${h(x.text)}</textarea>
 <div class="split add-sub"><small class="dim" id="import-label"></small><button class="flat" data-go="clear-add">清空</button></div>
 ${x.notice ? `<div class="notice">${ico('info')}<span>${h(x.notice)}</span></div>` : ''}
  <small class="dim">${x.article ? '原链接会随岗位保存，确认导入后同步处理该篇异常。其他文章不受影响。' : '文件在电脑本地识别。预览不会投递，公开链接确认导入后才开始读取。'}</small>`
  if (x.article)
    $('#add-text').placeholder =
      '粘贴这篇文章的岗位原文，也可以按 Ctrl + V 粘贴截图。多份岗位用单独一行的 --- 隔开。'
  $('.sheetfooter', x.dialog.shade).innerHTML =
    btn('open-drop', '补充目录', 'folder', 'fine') +
    '<div class="fill"></div>' +
    btn('sheet-close', '取消') +
    btn('inspect', '识别并预览', 'spark', 'main', null, 'id="inspect"')
  const field = $('#add-text')
  field.focus()
  field.setSelectionRange(x.text.length, x.text.length)
  if (x.text) field.scrollTop = field.scrollHeight
  describe()
}
export function attachArticle(entry) {
  return add({ id: entry.id, version: entry.version, source: entry.source })
}
async function add(parent) {
  const article = parent?.version ? parent : null
  const wechat=parent==='wechat' || parent?.wechat===true || (!article&&state.page==='wx')
  if (state.page === 'review') await flush()
  if (addState?.dialog?.shade?.isConnected) return
  const x = (addState = {
    article,wechat,
    text: wechat&&parent?.text?parent.text:'',
    files: 0,
    busy: false,
    held: false,
    notice: '',
    read: null,
    message: '正在读取…',
  })
  x.dialog = sheet({
    title: article ? '补录文章内容' : wechat?'粘贴微信内容':'补充 JD',
    object:'add',
    hint: article ? article.source : wechat?'粘贴群消息、公众号链接或截图。公开文章会在确认后读取。':'直接粘贴群消息、招聘链接或截图，预览后再加入台账。',
    footer: ' ',
    stay: true,
    beforeClose: async () => {
      if (x.busy) {
        toast('正在读取文件，请稍候')
        return false
      }
      if (!x.text.trim()) return true
      if (x.read) {
        compose()
        return false
      }
      return !!(await check('退出补充', '已输入的内容还未加入台账。', '放弃本次补充', { danger: true }))
    },
  })
  compose()
  x.dialog.ok.then(() => {
    if (x === addState) {
      addState = null
      rpc('intake-cancel').catch(() => {})
    }
  })
}
function encode(file) {
  return new Promise((res, rej) => {
    const r = new FileReader()
    r.onload = () => res(String(r.result).split(',')[1])
    r.onerror = () => rej(new Error('这份文件无法读取'))
    r.readAsDataURL(file)
  })
}
async function readFiles(files) {
  const x = addState
  if (!x || x.busy || !files.length) return
  x.busy = true
  let notes = []
  const start = x.files
  try {
    for (const [i, file] of files.entries()) {
      if (!file.size || file.size > 5 * 1024 * 1024) {
        notes.push('有文件为空或大于 5 MB，未导入。')
        continue
      }
      x.message = '本机提取 ' + (i + 1) + ' / ' + files.length
      describe()
      let name = file.name || 'clipboard.png'
      try {
        const content = await encode(file)
        if (!name.includes('.') && file.type === 'image/png') name += '.png'
        const result = await rpc('intake-file', { name, content })
        if (x !== addState) return
        const text = (x.text.trim() ? x.text.trim() + '\n\n---\n\n' : '') + result.text
        if (text.length > 155000) {
          notes.push('全文较长，余下文件请分批或放入补充目录。')
          break
        }
        x.text = text
        x.held = true
        x.files++
        if (result.note) notes.push(result.note)
        const field = $('#add-text')
        if (field) {
          field.value = x.text
          field.scrollTop = field.scrollHeight
        }
      } catch (e) {
        notes.push(name + ' · ' + e.message)
      }
    }
  } finally {
    if (x === addState) {
      x.busy = false
      x.notice = [...new Set(notes)].join('  ').slice(0, 350)
      compose()
      if (x.files > start) toast('已提取 ' + (x.files - start) + ' 个文件，可以直接修改识别文字')
    }
  }
}
function pasteSource(e) {
  if (!e.clipboardData || e.defaultPrevented) return
  if (top() && !$('#add-text', top().shade)) return
  if (
    !top() &&
    (/^(TEXTAREA|INPUT|SELECT)$/.test(document.activeElement.tagName) ||
      document.activeElement.isContentEditable)
  )
    return
  const files = Array.from(e.clipboardData.files || []).filter(
    (f) => f.type.startsWith('image/') || accept.split(',').some((t) => f.name.toLowerCase().endsWith(t)),
  )
  const text = e.clipboardData.getData('text/plain')?.trim() || ''
  if (
    !files.length &&
    (top() ||
      state.page!=='wx'&&!/(招聘|简历|投递|实习|网申|校招|岗位|内推|https:\/\/mp\.weixin\.qq\.com\/|internship|intern\b|^https:\/\/\S+$)/i.test(
        text,
      ))
  )
    return
  e.preventDefault()
  ;(async () => {
    if (!addState) await add()
    if (!addState) return
    if (files.length) return readFiles(files)
    if (text.length > 155000) return toast('这段招聘消息过长，请拆成几批导入。', true)
    if (!addState.text) {
      addState.text = text
      compose()
    }
  })().catch(fail)
}
document.addEventListener('paste', pasteSource)
onKey.push((e) => {
  if (e.ctrlKey && !e.altKey && e.key.toLowerCase() === 'n' && !top()) {
    e.preventDefault()
    if (!e.repeat) add().catch(fail)
    return true
  }
  return false
})
onInput['add-text'] = (el) => {
  if (!addState) return
  addState.text = el.value
  describe()
}
onChange['choose-file'] = (el) => readFiles(Array.from(el.files || []))
async function inspect() {
  const x = addState
  if (!x || x.busy || !x.text.trim()) return
  const before = x.text
  x.busy = true
  x.message = '正在核对岗位和重复项…'
  describe()
  try {
    const read = await rpc('intake-preview', { text: before, held: x.held, article: x.article, wechat:x.wechat })
    if (x !== addState || x.text !== before) return
    showBatch(x, read)
  } finally {
    x.busy = false
    describe()
  }
}
function connection(j, i) {
  if (j.merged || j.separate)
    return `<div class="incoming-decision split"><span class="row">${ico('check', 15)}${j.merged ? '补到 #' + j.id + ' · 确认后仍需核对' : '作为新岗位单独保留'}</span>${btn('intake-reset', '撤回选择', 'undo', 'sm fine', i)}</div>`
  if (!j.candidates?.length) return ''
  return `<div class="incoming-match">
    <div class="split"><strong>可能已收录</strong>${btn('intake-distinct', '是不同岗位', '', 'fine sm', i)}</div>
    ${j.candidates
      .map(
        (r) => `<button class="incoming-anchor" ${A('intake-match', i + '.' + r.id)}>
      <span class="fill"><b>#${r.id} · ${h(r.role)}</b><small>${h(r.why)} · ${h(r.origin)} · ${h(r.date.slice(5))}</small></span><span class="row">对照${ico('right', 14)}</span>
    </button>`,
      )
      .join('')}
  </div>`
}
function undecided(j) {
  return !!(j.candidates?.length && !j.separate)
}
function importOptions(items){
  const local=items.some(j=>!j.link && !j.exists && j.state!=='重复')
  const links=items.some(j=>j.link && !j.exists)
  const registered=items.some(j=>j.id&&j.exists)
  const target=local?'导入并核对':links?'导入并看采集':registered?'查看原记录':''
  const interrupted=['review','reply','settings','plan'].includes(state.page)||!local&&!links
  const stay=btn('store-stay',local||links?'导入并留在本页':'确认并留在本页',interrupted?'check':'',interrupted||!target?'main':'')
  if(!target)return stay
  const open=btn('store-add',target,interrupted?'':'arrow',interrupted?'':'main')
  return interrupted?open+stay:stay+open
}
function showBatch(x, read, preserve = false) {
  const part = $('.sheetbody', x.dialog.shade)
  const pos = part.scrollTop
  x.read = read
  const items = read.items
  const repeats = items.filter((j) => j.exists || j.state === '重复').length
  const queued = items.filter((j) => j.state === '待发' && !j.exists && !undecided(j)).length
  const pending = items.filter(undecided).length
  const merged = items.filter((j) => j.merged).length
  const contents = items
    .map(
      (j, i) => `<article class="incoming">
        <div class="split"><div class="row"><small class="num dim">${String(i + 1).padStart(2, '0')}</small>
        ${j.priority ? badge('优先', 'violet') : ''}${j.merged ? badge('待补全', 'green') : undecided(j) ? badge('待区分', 'amber') : badge(j.exists ? '已登记' : j.state==='待勘误'?'待核对':j.state, j.exists ? '' : j.state === '待发' ? 'green' : j.state === '排除' || j.state === '重复' ? '' : 'amber')}</div>
        <small class="dim">${j.exists && j.id ? (j.sameOpening ? '同一企业岗位 · 关联到 #' : '已有 #') + j.id : ''}</small></div>
        <b class="select">${h(j.role)}</b>
        ${j.arrival&&(j.arrival.target.start||j.arrival.kind!=='unknown')?'<div class="term-note '+j.arrival.status+'">'+ico('calendar',14)+h((j.arrival.target.start?termNames[j.arrival.status]+' · ':'')+j.arrival.label)+'</div>':''}
        <p class="select dim">${h(j.sameOpening ? (j.reason?.includes('同岗补充限制') ? '新原文限制邮件投递。保留草稿，先移回待核对。' : '企业申请编号一致，补充出处，保留原稿。') : j.link ? '读取后才可判断岗位和邮箱。' : j.addr || '未提取到唯一投递邮箱')}</p>
        ${j.reason && !j.merged ? `<small>${h(j.reason)}</small>` : ''}
        ${connection(j, i)}</article>`,
    )
    .join('')
  part.innerHTML = `<div class="split incoming-title"><h3>识别出 ${items.length} 项</h3><small class="dim">${merged ? '补全 ' + merged + ' 项 · ' : ''}重复或已登记 ${repeats} 项</small></div>
    ${queued ? `<div class="notice">${ico('info')}<span>${queued} 份符合当前投递规则，将进入待发队列。${state.data.stats.sending ? '已开启自动投递，请先核对收件人。' : '当前不会发信。'}</span></div>` : ''}
    <section class="incoming-list">${contents}</section>`
  $('.sheetfooter', x.dialog.shade).innerHTML =
    btn('edit-add', '返回修改', 'back') +
    '<i class="fill"></i>' +
    (pending
      ? btn('next-maybe', '还需区分 ' + pending + ' 项', 'arrow', 'main')
      : importOptions(items))
  if(!preserve)$('.sheetfooter .main',x.dialog.shade)?.focus({preventScroll:true})
  part.scrollTop = preserve ? pos : 0
}
async function revise(op, index, info = {}, dialog = null) {
  const x = addState
  if (!x || !x.read || x.busy || top() !== (dialog || x.dialog)) return
  x.busy = true
  try {
    const data = await rpc(op, { nonce: x.read.nonce, index: +index, ...info })
    if (x !== addState) return
    dialog?.done(true)
    showBatch(x, data, true)
    if (op === 'intake-link') toast('已选择补入原岗位，确认整批导入后生效')
  } finally {
    x.busy = false
  }
}
async function match(value) {
  const x = addState
  if (!x || !x.read || x.busy) return
  const [index, id] = value.split('.').map(Number)
  let detail
  x.busy = true
  try {
    detail = await rpc('intake-match', { nonce: x.read.nonce, index, id })
  } finally {
    x.busy = false
  }
  if (top() !== x.dialog || x !== addState) return
  const { title, delta, previous, incoming } = detail
  const box = sheet({
    object:'review',
    title: '是同一个岗位吗？',
    hint: '确认后沿用 #' + id + ' 的编号、收藏、备注和来源。勾选要更新的邮件字段。',
    stay: true,
    size: 'wide',
    beforeClose: () => !x.busy,
    content: `<div class="match-up">
      <section><strong>原岗位 · #${id}</strong><p class="select">${h(previous)}</p></section>
      <section><strong>这次补充的内容</strong><p class="select">${h(incoming)}</p></section></div>
      ${delta.reason ? `<div class="notice">${ico('info')}<span>${h(delta.reason)}</span></div>` : ''}
      ${delta.due !== delta.previousDue ? `<div class="amend-tips">${badge('截止时间 ' + (delta.previousDue || '未注明') + ' → ' + delta.due, 'amber')}</div>` : ''}
      <div id="pending-merge">${previewCards(delta)}</div>`,
    footer:
      btn('sheet-close', '返回') +
      '<i class="fill"></i>' +
      btn('intake-side', '单独保留', '', '', index) +
      btn('intake-tie', '补到 #' + id, 'check', 'main', index),
  })
  x.comparison = { box, index, id, token: delta.token }
  await box.ok
  if (x.comparison?.box === box) x.comparison = null
}
function confirmLink(merge) {
  const x = addState?.comparison
  if (!x || top() !== x.box) return
  const use = $$('#pending-merge input:checked', x.box.shade).map((v) => v.dataset.delta)
  return revise(merge ? 'intake-link' : 'intake-distinct', x.index, { id: x.id, token: x.token, use }, x.box)
}
async function openBatch(batch){
  if(!batch)return toast('没有待打开的本批记录')
  const {ids,oldId,links}=batch
  const available=ids.filter(id=>byId(id))
  if(available.length)return jump('review',{ids:available,scope:'group',order:'keep',id:available[0],caption:'本次导入',keepStep:true})
  if(links&&batch.wechat)return jump('wx',{tab:'articles',keepStep:true})
  if(links)return jump('source',{tab:'articles',keepStep:true})
  if(oldId&&byId(oldId))return jump('review',{id:oldId,scope:'全部',keepStep:true})
  return toast('没有新增的岗位或文章')
}
async function store(stay=false) {
  const x = addState
  if (!x || !x.read || x.busy || top()!==x.dialog || x.read.items.some(undecided)) return
  x.busy = true
  const footer=$('.sheetfooter',x.dialog.shade)
  for(const b of $$('button',footer))b.disabled=true
  let res
  try {
    res = await rpc('intake-save', { nonce: x.read.nonce })
  } catch(e) {
    x.busy=false
    if(x===addState && x.dialog.shade.isConnected)compose()
    throw e
  }
  {
    const items = res.items
    const ids = [...new Set(items.filter((j) => j.id && j.state !== '重复' && !j.exists).map((j) => j.id))]
    const linked = items.filter((j) => j.merged).length
    const links = items.filter((j) => j.link && !j.exists).length
    const additions = items.filter((j) => j.sameOpening).length
    const existed = items.filter((j) => !j.sameOpening && (j.exists || j.state === '重复')).length
    const old = items.find((j) => j.exists && j.id)
    x.dialog.done(true)
    lastBatch={ids,links,oldId:old?.id||0,wechat:x.wechat}
    const batch=lastBatch
    const text = [
      x.article ? '已关联原文章' : '',
      ids.length > linked ? '已入库或更新 ' + (ids.length - linked) + ' 个岗位' : '',
      linked ? '已补全 ' + linked + ' 条原记录' : '',
      additions ? '已关联 ' + additions + ' 份同岗原文' : '',
      links ? links + ' 篇文章待采集' : '',
      existed ? '已跳过 ' + existed + ' 个重复项' : '',
    ]
      .filter(Boolean)
      .join('，')
    const possible=ids.length||links||old?.id
    for(const el of $$('[data-go=last-batch]')) el.closest('.toast')?.remove()
    if(stay||!possible||state.page==='settings'){
      await refresh(res.snapshot)
    }else setData(res.snapshot)
    if(!stay&&possible)await openBatch(batch)
    toast(text || '已检查，没有新增岗位',false,stay&&possible?
      btn('last-batch',ids.length?'查看本批':links?'查看采集':'原记录','','sm'):'')
  }
}
actions({
  add,
  'pick-file': () => $('#choose-file').click(),
  'edit-add': async () => {
    const x = addState
    if (!x || x.busy) return
    if (
      x.read?.items.some((j) => j.separate || j.merged) &&
      !(await check('返回修改原文', '已选的对应关系会重置，保留全部输入内容。', '修改原文'))
    )
      return
    compose()
  },
  'next-maybe': () => {
    const first = $('.incoming-match')
    first?.scrollIntoView({ block: 'center' })
    $('.incoming-anchor', first)?.focus({ preventScroll: true })
  },
  'intake-match': match,
  'intake-distinct': (k) => revise('intake-distinct', k),
  'intake-reset': (k) => revise('intake-unlink', k),
  'intake-tie': () => confirmLink(true),
  'intake-side': () => confirmLink(false),
  separator: () => {
    const field = $('#add-text'),
      a = field.selectionStart,
      b = field.selectionEnd
    field.setRangeText('\n\n---\n\n', a, b, 'end')
    field.focus()
    addState.text = field.value
    describe()
  },
  'clear-add': async () => {
    if (await check('清空输入区', '本次未导入的文字会被清空。', '清空')) {
      Object.assign(addState, { text: '', files: 0, held: false, notice: '' })
      compose()
    }
  },
  inspect,
  'store-add': () => store(false),
  'store-stay': () => store(true),
  'last-batch': (_,el) => {
    el.closest('.toast')?.remove()
    return openBatch(lastBatch)
  },
})
