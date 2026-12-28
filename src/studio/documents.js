import {
  state,
  $,
  h,
  btn,
  A,
  badge,
  actions,
  ico,
  iconbtn,
  toast,
  rpc,
  fail,
  onChange,
  onInput,
} from './ui.js'
import { sheet, top, check } from './layers.js'

const kb = (n) => Math.ceil(n / 1024) + ' KB'
const currentFile = (j) => j.materials.docs.find((x) => x.kind === 'resume')
const fileCount = (j) => 1 + j.materials.docs.filter((x) => x.kind !== 'resume').length
const base = (j) => ({ id: j.id, version: j.version })
const title = (m, k) => m.kinds[k] || '材料'
let panel = null,
  preview = null,
  letter = null

export function attachmentChip(j) {
  const m = j.materials
  const needs = m.needs.some((v) => !m.docs.some((x) => x.kind === v.kind))
  return `<button id="doc-label" class="doc-chip ${needs ? 'notice-doc' : ''}" ${A('docs-open')} title="查看简历及本岗其他材料">${ico('clip', 15)}${needs ? '核对材料' : '附件 ' + fileCount(j)}</button>`
}
export function confirmation(media) {
  if (!media?.docs?.length && !media?.needs?.length) return ''
  const main = media.docs.find((d) => d.kind === 'resume')
  const englishDefault = !main && media.needs.some((x) => x.kind === 'resume' && x.label.startsWith('仅英文'))
  const separate = media.separate || []
  const missing = media.needs.filter(n => n.kind !== 'resume' && !media.docs.some(d => d.kind === n.kind)).map(n => n.label)
  const explanation = separate.length
    ? '原文要求单独附上' + separate.join('、') + '。补齐后再加入待发。'
    : missing.length ? '未单独添加' + missing.join('、') + '。请确认原文是否允许合并在简历或正文中。' : ''
  return `<section class="doc-confirm">
   <b>随信材料</b>${main ? badge('已替换本岗位简历', 'amber') : ''}
   ${media.docs
     .filter((d) => d !== main)
     .map(
       (d) =>
         `<p><span class="select">${h(d.filename)}</span><small>${d.pages} 页 · ${kb(d.amount)}</small></p>`,
     )
     .join('')}
   ${media.needs.length ? `<p>原文要求 · ${h(media.needs.map((n) => n.label).join('、'))}</p>` : ''}
${englishDefault ? badge('仍为默认简历，请确认这份 PDF 是英文版', 'amber') : ''}
   ${explanation || englishDefault ? `<div class="split"><span>${h(explanation)}</span><button type="button" id="review-add-document" class="btn sm">${separate.length ? '去补件' : '检查附件'}</button></div>` : ''}
   ${separate.length ? '' : `<label><input type="checkbox" id="doc-confirmed">${missing.length ? '我已对照原文，确认这些要求已在随信材料中满足。' : '我已核对所有附件，额外要求已通过附件或正文满足。'}</label>`}
  </section>`
}
onChange['doc-confirmed'] = (el) => {
  const go = $('[data-go=sheet-ok]', el.closest('.sheet'))
  if (go) go.disabled = !el.checked
}

function rowFor(v, q, ctx) {
  const { j, mail } = ctx
  const m = j.materials
  const kind = v?.kind || q?.kind || 'resume'
  const main = kind === 'resume'
  const ready = main || v
  const defaultForEnglish = main && !v && q?.label.startsWith('仅英文')
  const attention = !ready || defaultForEnglish
  const name = main ? mail.filename : v?.filename
  const label = main ? (v ? '本岗专用简历' : '默认简历') : title(m, kind)
  const english =
    m.editable && !v && m.companion && (kind === 'english' || (main && q?.label.startsWith('仅英文')))
  return `<section class="doc-row ${attention ? 'absent' : ''}"><div class="split">
<div class="row"><span class="dotbox ${attention ? 'amber' : 'green'}">${ico(attention ? 'warn' : 'resume', 17)}</span><div class="fill"><strong>${h(defaultForEnglish ? '仅英文 · 当前仍为默认简历' : label)}</strong>
    <p class="ellipsis select" title="${h(name)}">${ready ? h(name || '请核对简历文件名') : '请核对原文是否需要单独附上'}</p></div></div>
    <div class="row">
    ${v ? `<small class="dim">${v.pages} 页</small>` : ''}
    ${ready ? btn('docs-see', '预览', 'eye', 'sm', v?.kind || 'original') : ''}
    ${m.editable && kind === 'letter' && !v ? btn('docs-letter', '生成', 'spark', 'sm main') : ''}
      ${english ? btn('docs-english', '预览英文版', 'eye', 'sm main', kind) : ''}
    ${m.editable ? btn('docs-pick', ready ? '替换' : '选 PDF', '', 'sm', kind) : ''}
    ${m.editable && v ? iconbtn('docs-remove', main ? '恢复默认简历' : '移除此附件', 'close', '', kind) : ''}
    </div></div>
    ${q?.quote ? `<div class="doc-quote"><b>原文</b><span class="select">${h(q.quote)}</span></div>` : ''}
   </section>`
}
function redraw(ctx) {
  if (ctx !== panel || !ctx.box.shade.isConnected) return
  const m = ctx.j.materials,
    chosen = (k) => m.docs.find((v) => v.kind === k)
  const seen = new Set()
  const need = (k) => {
    const q = m.needs.find((n) => n.kind === k)
    if (!q || seen.has(q.quote)) return q ? { ...q, quote: '' } : null
    seen.add(q.quote)
    return q
  }
  const kinds = Array.from(new Set(['resume', ...m.needs.map((n) => n.kind), ...m.docs.map((v) => v.kind)]))
  let extra = Object.keys(m.kinds).filter((k) => !kinds.includes(k))
  const canAdd = m.editable && extra.length && m.docs.length < 4
  const box = $('#doc-body', ctx.box.shade)
  box.innerHTML =
    kinds.map((k) => rowFor(chosen(k), need(k), ctx)).join('') +
    (canAdd
      ? `<div class="split doc-add"><select id="doc-type" aria-label="附加材料类型">${extra.map((k) => `<option value="${k}">${h(m.kinds[k])}</option>`).join('')}</select><div class="row">
    <span id="doc-draw"></span>${btn('docs-pick', '选择 PDF', 'plus', 'sm')}</div></div>`
      : '') +
    `<p class="doc-tip">简历命名跟随邮件里的附件名。更换简历只影响本岗。${m.editable ? '每个额外 PDF 最多 8 MB，整封附件合计最多 15 MB。' : '如需修改待发申请，请先将它取回。'}</p>`
  if (canAdd) paintChoice()
}
function paintChoice() {
  const val = $('#doc-type')?.value
  if ($('#doc-draw'))
    $('#doc-draw').innerHTML = val === 'letter' ? btn('docs-letter', '生成求职信', 'spark', 'sm') : ''
}
onChange['doc-type'] = paintChoice
export async function openDocuments(j, mail, onUpdate) {
  if (panel) return
  const box = sheet({
    object:'library',
    title: '投递材料',
    hint: j.role,
    stay: true,
    content: '<div id="doc-body"></div>',
    footer:
      '<small class="fill dim">文件保存在本机，仅关联当前申请。</small>' +
      btn('sheet-close', '完成', 'check', 'main'),
  })
  panel = { box, j, mail, onUpdate }
  redraw(panel)
  await box.ok
  panel = null
}
function picked(ctx, item) {
  return { kind: item.kind, digest: item.digest, at: item.at, ...base(ctx.j) }
}
async function remove(kind) {
  const ctx = panel,
    item = ctx.j.materials.docs.find((x) => x.kind === kind)
  if (!item) return
  if (
    !(await check(
      kind === 'resume' ? '恢复默认简历' : '移除这份附件',
      '只取消本岗位关联，保留原始文件。',
      '确认移除',
      { danger: true },
    ))
  )
    return
  ctx.j.materials = await rpc('doc-remove', picked(ctx, item))
  ctx.onUpdate(ctx.j.materials, null, item)
  redraw(ctx)
}
async function openCover() {
  const ctx = panel
  const body = await rpc('doc-draft', { ...base(ctx.j), mail: ctx.mail })
  if (panel !== ctx || top() !== ctx.box) return
  const box = sheet({
    object:'review',
    title: '生成独立求职信',
    hint: ctx.j.role,
    size: 'wide',
    stay: true,
    content: `<textarea maxlength="4200" rows="13" spellcheck="false" id="cover-document">${h(body)}</textarea>
    <p class="doc-tip">请核对内容与经历。只生成这份申请的单页 PDF，修改不会替换邮件正文。</p>`,
    footer: btn('sheet-close', '取消') + btn('docs-build', '预览 PDF', 'eye', 'main'),
    beforeClose: async () =>
      !letter?.busy &&
      ($('#cover-document')?.value === body ||
        check('离开求职信编辑', '离开后不会保留本次编辑。', '放弃编辑', { danger: true })),
  })
  letter = { ctx, box, busy: false }
  await box.ok
  if (letter?.box === box) letter = null
}
async function create() {
  const edit = letter
  if (!edit || edit.busy) return
  edit.busy = true
  try {
    const c = await rpc('doc-create', {
      ...base(edit.ctx.j),
      kind: 'letter',
      text: $('#cover-document').value,
    })
    if (top() === edit.box) await present(edit.ctx, c, null, edit)
  } finally {
    edit.busy = false
  }
}
async function loadPage(ctx, n) {
  const view = ctx.box.shade
  const token = ++ctx.sequence
  const el = $('.doc-page', view)
  if (!el) return
  el.innerHTML = '<span>正在本机生成预览…</span>'
  const accept = $('[data-go="docs-confirm"]', view)
  if (accept) accept.disabled = true
  ctx.rendered = false
  const info = $('#doc-scale', view)
  try {
    const r = await rpc('doc-preview', { ...ctx.input, page: n })
    if (ctx !== preview || ctx.sequence !== token || !view.isConnected) return
    ctx.number = r.number
    ctx.pages = r.pages
    info.innerHTML = `${iconbtn('docs-step', '上一页', 'left', 'bordered', -1, n === 1 ? 'disabled' : '')}<span class="num">${n} / ${r.pages}</span>${iconbtn('docs-step', '下一页', 'right', 'bordered', 1, n === r.pages ? 'disabled' : '')}${iconbtn('docs-zoom', '切换整页或实际宽度', 'expand', 'bordered')}`
    const img = document.createElement('img')
    img.alt = 'PDF 第 ' + n + ' 页'
    img.src = 'data:image/png;base64,' + r.image
    await img.decode()
    if (ctx !== preview || ctx.sequence !== token || !view.isConnected) return
    el.replaceChildren(img)
    el.scrollTop = 0
    ctx.rendered = true
    if (accept) accept.disabled = false
  } catch (e) {
    if (ctx === preview && ctx.sequence === token)
      el.innerHTML = `<p>${h(e.message || '无法生成预览，请检查 PDF。')}</p>`
  }
}
async function present(ctx, offer, doc, edit = null) {
  const main = offer?.kind === 'resume' || doc?.kind === 'resume' || (!offer && !doc)
  const input = {
    ...base(ctx.j),
    ...(offer ? { nonce: offer.nonce } : doc ? picked(ctx, doc) : { kind: 'original' }),
  }
  const name = main ? ctx.mail.filename : offer?.name || doc?.filename
  const title = offer ? '核对这份材料' : '实际附件预览'
  const hint = offer ? offer.original + '  ·  ' + kb(offer.amount) + '  ·  仅用于本岗' : name
  const box = sheet({
    size: 'pdf-reader',
    title,
    hint,
    stay: !!offer,
    content: `<div class="doc-page" aria-label="PDF 预览"></div>`,
    footer: `<div id="doc-scale" class="row"></div>
    ${offer ? (main ? '<small class="fill dim">只替换本岗位简历，保留邮件中指定的附件名。</small>' : `<label class="doc-name">附件名<input id="doc-filename" maxlength="111" value="${h(name)}"></label>`) : '<span class="fill"></span>'}
    ${btn('sheet-close', offer ? '返回' : '关闭') + (offer ? btn('docs-confirm', main ? '使用此简历' : '附在本申请', 'check', 'main') : '')}`,
    beforeClose: () => !preview?.saving,
  })
  const active = (preview = { ctx, box, offer, edit, input, number: 1, pages: 0, sequence: 0, saving: false })
  loadPage(active, 1).catch(fail)
  const ok = await box.ok
  if (active === preview) preview = null
  if (!ok && offer) rpc('doc-dismiss', { ...base(ctx.j), nonce: offer.nonce }).catch(fail)
}
async function approve() {
  const active = preview
  if (!active || active.saving || !active.offer || !active.rendered) return
  const { offer, ctx, box, edit } = active
  active.saving = true
  try {
    const filename = $('#doc-filename')?.value?.trim() || ''
    const before = ctx.j.materials.docs.find((x) => x.kind === offer.kind)
    const files = await rpc('doc-attach', { ...base(ctx.j), nonce: offer.nonce, kind: offer.kind, filename })
    ctx.j.materials = files
    const after = files.docs.find((x) => x.kind === offer.kind)
    ctx.onUpdate(files, after, before)
    if (offer.kind === 'work') ctx.mail.body = $('#mail-body')?.value || ctx.mail.body
    box.done(true)
    edit?.box.done(true)
    redraw(ctx)
  } finally {
    active.saving = false
  }
}
export function inspectDocument(j, mail, kind) {
  if (preview) return
  const doc = j.materials.docs.find((x) => x.kind === kind)
  if (!doc && !['resume', 'original'].includes(kind)) return toast('材料有更新，请重新打开', true)
  return present({ j, mail }, null, doc)
}
actions({
  'docs-english': async (kind) => {
    const ctx = panel
    if (!ctx || ctx.box !== top()) return
    const offer = await rpc('doc-english', { ...base(ctx.j), kind })
    if (offer && panel === ctx && top() === ctx.box) return present(ctx, offer, null)
  },
  'docs-remove': remove,
  'docs-see': (kind) =>
    present(
      panel,
      null,
      panel.j.materials.docs.find((x) => x.kind === kind),
    ),
  'docs-pick': async (k) => {
    const ctx = panel
    const kind = k || $('#doc-type').value
    const offer = await rpc('doc-pick', { ...base(ctx.j), kind })
    if (offer && ctx === panel && top() === ctx.box) return present(ctx, offer, null)
  },
  'docs-letter': openCover,
  'docs-build': create,
  'docs-confirm': approve,
  'docs-step': (n) => {
    if (!preview) return
    const page = preview.number + Number(n)
    if (page >= 1 && page <= preview.pages) return loadPage(preview, page)
  },
  'docs-zoom': () => $('.doc-page')?.classList.toggle('full'),
})
