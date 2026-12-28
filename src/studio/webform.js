import {
  state,
  act,
  h,
  $,
  $$,
  ico,
  A,
  cx,
  btn,
  arrow,
  iconbtn,
  badge,
  tabs,
  empty,
  actions,
  rpc,
  jump,
  toast,
  onInput,
  onChange,
} from './ui.js'
import { close, copy, check, sheet, top } from './layers.js'
import { inspectDocument } from './documents.js'
import { variants, destinations } from './applycopy.js'
let kit = null
const keys = {
  姓名: '姓名',
  电话: '手机号',
  邮箱: '电子邮箱',
  学校: '学校',
  专业: '专业',
  年级: '年级',
  毕业: '毕业',
  到岗: '可到岗',
  时长: '持续时间',
  每周: '每周出勤',
  城市: '意向城市',
}
const req = () => ({
  id: kit.j.id,
  version: kit.j.version,
  profile: kit.profile,
  file: $('#apply-file').value.trim(),
})
function locationBlock() {
  const links = kit.links
  const list = links.map(
    (u, i) => `<button ${A('web-target', i)} title="${h(u.url)}" class="web-destination">
  <span class="dotbox ${u.job ? 'green' : ''}">${ico('ext', 18)}</span>
  <span class="fill"><b>${h(u.host)}</b><small class="ellipsis">${h(u.url)}</small></span>
  ${badge(u.kind, u.job ? 'green' : '')}${ico('right', 15)}
 </button>`,
  )
  const primary = links.filter((u) => u.job).length
  if (primary && primary < links.length) {
    const rest = links.slice(primary)
    return `<div class="web-sources"><div class="web-destinations">${list.slice(0, primary).join('')}</div>
    <details><summary>${rest.every((u) => ['岗位说明', '招聘原文'].includes(u.kind)) ? '岗位说明' : '相关链接'}（${rest.length}）</summary>
    <div class="web-destinations">${list.slice(primary).join('')}</div></details></div>`
  }
  return list.length
    ? `<div class="web-destinations">${list.join('')}</div>`
    : empty('web', '未找到公开链接', '如需扫码或登录，请使用原招聘页面提供的入口。')
}
function renderFields() {
  const items = Object.keys(keys).map((k) => [k, kit.fields[k]])
  return items
    .map(
      ([
        k,
        v,
      ]) => `<button class="row" title="${h(v ? '复制' + keys[k] : '没有填写此项')}" ${A('web-copy', k)} ${!v ? 'disabled' : ''}>
 <small>${h(keys[k])}</small><span class="fill ellipsis select">${h(v || '未填写')}</span>${v ? ico('copy', 14) : ''}</button>`,
    )
    .join('')
}
function webFiles() {
  const files = kit.documents.filter((v) => v.kind !== 'resume')
  return files
    .map(
      (v) => `<div class="web-document row">
    <div class="fill"><strong>${h(kit.j.materials.kinds[v.kind])}</strong><small class="ellipsis" title="${h(v.filename)}">${h(v.filename)}</small></div>
    ${iconbtn('web-inspect', '预览 ' + v.filename, 'eye', 'bordered', v.kind)}
    ${btn('web-prepare', '复制路径', 'copy', 'sm', v.kind)}
  </div>`,
    )
    .join('')
}
function bodyText() {
  const { j, mail } = kit
  const custom = kit.documents.some((v) => v.kind === 'resume')
  const missing = j.materials.needs.filter((req) => !kit.documents.some((v) => v.kind === req.kind))
  return `<div id="web-kit">
 <div class="web-grid"><div>
 <div class="section-title split"><h3>申请入口</h3><small class="dim">用默认浏览器打开</small></div>
 ${locationBlock()}
    <div class="section-title split"><h3>${custom ? '本岗专用简历' : '按岗命名的简历'}</h3>${arrow('web-inspect', '预览 PDF', 'resume', 'eye')}</div>
 <input type="text" id="apply-file" autocomplete="off" spellcheck="false" maxlength="115" aria-label="网申简历文件名" value="${h(mail.filename)}">
 <div class="bar file-buttons">${btn('web-prepare', '复制上传路径', 'copy', 'main sm') + btn('web-folder', '打开文件夹', 'folder', 'sm')}</div>
    <div id="web-path" class="web-tip web-upload" aria-live="polite">
    <img src="upload.svg" width="56" height="42" alt="">
    <div class="fill"><b>快速定位简历</b><p>复制路径后，在选文件窗口按 <kbd>Ctrl</kbd> + <kbd>V</kbd>，再按回车。</p></div></div>
    <div class="web-docs">${webFiles()}
      <div class="split"><small class="dim">${missing.length ? '请核对 · ' + h(missing.map((v) => v.label).join('、')) : '本次共 ' + (1 + kit.documents.filter((v) => v.kind !== 'resume').length) + ' 份 PDF'}</small>${arrow('web-docs', '管理材料', null, 'clip')}</div>
    </div>
 </div>
 <div>
 <div class="section-title split"><h3>常用资料</h3><small class="dim">点一项复制</small></div>
 <div class="web-fields">${renderFields()}</div>
 </div></div>
    <div class="web-copytext">${copyBlock()}</div>
 ${j.changedProfile ? '<div class="notice red">资料已经更新，请对照最新简历核对正文后再使用。</div>' : ''}
 </div>`
}
function copyBlock() {
  const choices = kit.views
  const [key, label, text] = choices.find((x) => x[0] === kit.mode) || choices[0]
  const switcher =
    choices.length > 1
      ? tabs(
          choices.map(([v, t]) => [v, t]),
          'web-switch',
          key,
          'proof-tabs',
        )
      : `<h3>${h(label)}</h3>`
  const warning =
    key === 'full' && choices.length === 1 && text.length
      ? '<small class="dim">原信未含可单独摘取的理由，请按网页要求核对。</small>'
      : ''
  return `<div class="section-title split web-line">${switcher}
 <div class="row"><small aria-live="polite" class="dim web-char" title="按网页输入框计数，包括空格、标点和换行">${text.length} 字符</small>
 ${btn('web-cover', '复制' + label.replace('100 字内', '短版'), 'copy', 'sm', null, text && !text.includes('待填') ? '' : 'disabled')}</div></div>
 <p class="select" tabindex="0" id="web-prose">${h(text || '原信正文为空。')}</p>${warning}`
}
export async function openKit(j, mail, submit, edit) {
  const data = await rpc('web-form', { id: j.id, version: j.version })
  if (state.page !== 'review') return
  j.materials.docs = data.documents
  const views = variants(mail.body)
  kit = { j, mail, links: destinations(j), views, mode: views[0][0], submit, edit, ...data }
  const dialog = sheet({
    object:'review',
    title: '网申助手',
    hint: '#' + j.id + ' · ' + j.role + '　请到原站确认招聘单位并提交。',
    size: 'wide',
    stay: true,
    content: bodyText(),
    footer:
      '<small class="dim fill">网申副本保存在本机运行记录中。只有提交成功后才标记手投。</small>' +
      btn('sheet-close', '稍后继续') +
      btn('web-submitted', '已在原站提交', 'check', 'main'),
  })
  kit.dialog = dialog
}
function active() {
  return kit?.dialog && top() === kit.dialog
}
onInput['apply-file'] = (el) => {
  const tip = $('#web-path')
  if (!tip.querySelector('.file-dirty'))
    tip.innerHTML =
      '<img src="upload.svg" width="56" height="42" alt=""><div class="fill file-dirty"><b>文件名有更新</b><p>重新复制上传路径，就会生成新文件。原简历保留在原处。</p></div>'
  tip.className = 'web-tip web-upload'
}
async function prepare(open = false, select = 'resume') {
  if (!active()) return
  const ctx = kit
  const request = req()
  request.select = select
  if (!request.file) return toast('请输入 PDF 文件名', true)
  const result = await rpc(open ? 'web-folder' : 'web-pdf', request)
  if (!active() || kit !== ctx) return
  if (open) return toast('已打开该岗位的网申材料文件夹')
  if (req().file !== request.file) return toast('文件名有更新，请再点一次', true)
  const path = $('#web-path')
  path.className = 'web-tip ready web-upload'
  path.innerHTML = `${ico('circle', 16)}<div class="fill"><b>已准备 · ${h(result.file)}</b><p class="select">${h(result.path)}</p></div>`
  await copy(result.path)
}
actions({
  'web-copy': (v) => {
    if (active() && Object.hasOwn(kit.fields, v)) return copy(kit.fields[v])
  },
  'web-switch': (v) => {
    if (!active() || !kit.views.some((x) => x[0] === v)) return
    kit.mode = v
    $('.web-copytext', kit.dialog.shade).innerHTML = copyBlock()
    $('.web-copytext .active', kit.dialog.shade)?.focus({ preventScroll: true })
  },
  'web-cover': () => {
    if (!active()) return
    const text = kit.views.find((x) => x[0] === kit.mode)?.[2] || kit.views[0][2]
    if (!text.trim() || text.includes('待填')) return toast('请先在核对页补全正文', true)
    return copy(text)
  },
  'web-target': async (v) => {
    if (!active()) return
    const ctx = kit
    const u = ctx.links[+v]
    if (!u) return
    if (
      !u.job &&
      !u.source &&
      !(await check('核对网站', '这条链接来自招聘正文。确认在默认浏览器打开 ' + u.host + ' ？', '打开', {
        extra: '<p class="external-preview select">' + h(u.url) + '</p>',
      }))
    )
      return
    if (!active() || kit !== ctx) return
    await rpc('launch', { url: u.url, id: ctx.j.id, kind: 'job' })
  },
  'web-prepare': (v) => prepare(false, v || 'resume'),
  'web-inspect': (kind) => active() && inspectDocument(kit.j, { ...kit.mail, filename: req().file }, kind),
  'web-docs': async () => {
    if (!active()) return
    const ctx = kit
    const file = req().file
    const revised = await ctx.edit(file)
    if (!active() || ctx !== kit || !revised) return
    const data = await rpc('web-form', { id: ctx.j.id, version: ctx.j.version })
    if (!active() || ctx !== kit) return
    ctx.j.materials.docs = data.documents
    Object.assign(ctx, data, { mail: { ...revised, filename: file }, views: variants(revised.body) })
    $('#web-kit', ctx.dialog.shade).outerHTML = bodyText()
  },
  'web-folder': () => prepare(true),
  'web-submitted': async () => {
    if (!active()) return
    const value = $('#apply-file').value.trim()
    const ctx = kit
    close()
    await ctx.submit(ctx.j.id, value)
  },
})
