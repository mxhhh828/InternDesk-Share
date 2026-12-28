import { btn, h, ico, badge, actions, $, $$, rpc, toast } from './ui.js'
import { sheet, top, check } from './layers.js'
const names = { addr: '收件人', subject: '标题', filename: '附件名', body: '正文' }
let active = null

export async function amend(j) {
  const box = sheet({
    object:'add',
    title: '补充这份 JD',
    hint: j.role,
    size: '',
    stay: true,
    content: `<div class="amend-form">
  <p>只粘贴该岗位新增的部分，如投递邮箱、命名要求或截止时间。</p>
  <textarea id="amend-text" rows="7" spellcheck="false" maxlength="12000" placeholder="例如，简历投至…&#10;邮件标题与附件按「姓名-学校-实习时间」命名"></textarea>
  <div class="notice">${ico('info', 17)}<span>保留原岗位、来源和编号。确认前不会改动草稿，补充后仍需核对。</span></div></div>`,
    footer:
      (j.source ? btn('open-raw', '看招聘原文', 'ext', 'fine') : '') +
      '<div class="fill"></div>' +
      btn('sheet-close', '取消') +
      btn('amend-inspect', '先看变化', 'arrow', 'main'),
    beforeClose: async () =>
      !$('#amend-text')?.value.trim() ||
      check('放弃这次补充', '新粘贴的要求还没有保存。', '放弃补充', { danger: true }),
  })
  active = { box, j, base: { id: j.id, version: j.version, at: j.cacheAt } }
  const result = await box.ok
  if (active?.box === box) active = null
  return result
}
export function previewCards(info) {
  return (
    info.changed
      .map((key) => {
        const old = info.saved[key],
          next = info.new[key]
        const use = info.chosen.includes(key)
        return `<section class="amend-delta">
      <label><input type="checkbox" data-delta="${key}" ${use ? 'checked' : ''}><strong>${names[key]}</strong>${!use ? badge('默认保留原稿') : ''}</label>
      <div class="amend-cols">
      <div><b>当前</b><p class="select">${h(old || '未填')}</p></div>
      <div><b>按新原文生成</b><p class="select">${h(next || '留空')}</p></div>
      </div></section>`
      })
      .join('') || `<div class="notice">${ico('check')}<p>申请字段没有变化，本次只补充招聘原文。</p></div>`
  )
}
async function inspect() {
  const a = active
  if (!a || top() !== a.box) return
  const request = { ...a.base, text: $('#amend-text').value }
  const info = await rpc('jd-preview', request)
  if (!a.box.shade.isConnected || top() !== a.box) return
  a.request = request
  a.preview = info
  a.delta = sheet({
    object:'review',
    title: '预览补充后的申请',
    hint: '只替换勾选的字段。未勾选的部分保留当前草稿，新增原文会一并保存。',
    size: 'wide',
    stay: true,
    content: `<div class="amend-tips">${info.due !== info.previousDue ? badge('截止日期 ' + (info.previousDue || '未注明') + ' → ' + (info.due || '未注明'), 'amber') : ''}${info.paired ? badge('有抄送要求', 'violet') : ''}</div>
    ${info.reason ? `<div class="notice">${ico('warn', 17)}<span>${h(info.reason)}</span></div>` : ''}
    <div id="amend-diff">${previewCards(info)}</div>
    <details class="peek-raw"><summary>本次补充内容</summary><p class="select amend-original">${h(request.text)}</p></details>`,
    footer:
      btn('sheet-close', '返回修改', 'back', 'fine') +
      '<div class="fill"></div>' +
      btn('amend-confirm', '保存到原岗位', 'check', 'main'),
    beforeClose: () => !a.saving,
  })
}
async function confirm() {
  const a = active
  if (!a || top() !== a.delta || a.saving) return
  const use = $$('#amend-diff input:checked').map((el) => el.dataset.delta)
  a.saving = true
  try {
    const snap = await rpc('jd-amend', { ...a.request, use, token: a.preview.token })
    a.delta.done(true)
    a.box.done(snap)
  } finally {
    a.saving = false
  }
}
export async function undoAddition(j) {
  if (!j?.addition?.canUndo || j.cacheAt) return toast('已修改过申请，不能直接撤销补充。', true)
  if (
    !(await check('撤销最近一次补充', '将恢复当时的原文和邮件草稿，保留收藏和便签。', '撤销补充', {
      danger: true,
    }))
  )
    return
  return rpc('jd-undo', { id: j.id, version: j.version, at: j.cacheAt, seq: j.addition.seq })
}
actions({ 'amend-inspect': inspect, 'amend-confirm': confirm })
