import { h, $, $$, ico, iconbtn, A, btn, onKey, actions, toast } from './ui.js'
import { emblem } from './movement.js'
const stack = []
export function top() {
  return stack.at(-1)
}
export function close(outcome = null) {
  top()?.done(outcome)
}
export function closeAll() {
  while (top()) close()
}
export function sheet({
  title,
  object = '',
  content = '',
  footer = '',
  size = '',
  hint = '',
  init = null,
  stay = false,
  start = '',
  beforeClose = null,
}) {
  const saved = document.activeElement
  for (const tip of $$('#notices .toast:not(.bad)')) if(!tip.querySelector('[data-go=tray-shortcut]'))tip.remove()
  const shade = document.createElement('section')
  shade.className = 'shade ' + size
  shade.innerHTML = `<div class="sheet" role="dialog" aria-modal="true" aria-label="${h(title)}">
 <div class="sheetheading split${object?' has-object':''}" data-object-trigger>${object?emblem(object,'sheet-art'):''}<div class="fill"><h2>${h(title)}</h2>${hint ? '<p>' + h(hint) + '</p>' : ''}</div>${iconbtn('sheet-close', '关闭  Esc', 'close')}</div>
 <div class="sheetbody">${content}</div>${footer ? `<div class="sheetfooter">${footer}</div>` : ''}</div>`
  const last = top()?.shade
  $('#layers').append(shade)
  if (last) last.inert = true
  $('#global').inert = true
  $('#page').inert = true
  document.documentElement.classList.add('locked')
  let resolve
  const ok = new Promise((r) => (resolve = r))
  const ctx = {
    shade,
    ok,
    stay,
    done: (v) => {
      if (ctx !== top()) return
      stack.pop()
      shade.remove()
      if (last) last.inert = false
      if (!stack.length) {
        $('#global').inert = false
        $('#page').inert = false
        document.documentElement.classList.remove('locked')
      }
      if (saved?.isConnected) saved.focus({ preventScroll: true })
      resolve(v)
    },
    request: async () => {
      if (!beforeClose || (await beforeClose())) ctx.done(null)
    },
  }
  stack.push(ctx)
  shade.addEventListener('pointerdown', (e) => {
    if (e.target === shade && !ctx.stay) ctx.request()
  })
  if (init) init(ctx)
  const focus =
    (start && $(start, shade)) ||
    $('input:not([disabled]),textarea:not([disabled]),[autofocus]', shade) ||
    $('button', shade)
  focus?.focus({ preventScroll: true })
  return ctx
}
export async function check(title, text, go = '确认', opts = {}) {
  return await sheet({
    title,
    size: 'narrow',
    content: `<p class="confirm-text">${h(text)}</p>${opts.extra || ''}`,
    footer: btn('sheet-close', '取消') + btn('sheet-ok', go, opts.icon || '', opts.danger ? 'risk' : 'main'),
  }).ok
}
export async function input(title, caption, seed = '', label = '保存', limit = 500) {
  const dlg = sheet({
    title,
    size: 'narrow',
    hint: caption,
    content: `<textarea id="sheet-text" rows="4" maxlength="${limit}">${h(seed)}</textarea>`,
    footer: btn('sheet-close', '取消') + btn('sheet-input', label, '', 'main'),
    stay: true,
  })
  return await dlg.ok
}
actions({
  'sheet-close': () => top()?.request(),
  'sheet-ok': () => close(true),
  'sheet-input': () => close($('#sheet-text', top().shade).value),
})
onKey.push((e) => {
  const f = top()
  if (!f) return false
  if (e.key === 'Escape') {
    e.preventDefault()
    f.request()
  }
  if (e.key === 'Tab') {
    const tab = $$(
      'button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex="0"]',
      f.shade,
    ).filter((b) => b.getClientRects().length)
    const a = tab[0],
      b = tab.at(-1)
    if (e.shiftKey && document.activeElement === a) {
      e.preventDefault()
      b?.focus()
    } else if (!e.shiftKey && document.activeElement === b) {
      e.preventDefault()
      a?.focus()
    }
  }
  if (e.ctrlKey && e.key === 'Enter') {
    const b = $('.sheetfooter button.main:not([disabled])', f.shade)
    if (b && !e.repeat) {
      e.preventDefault()
      b.click()
    }
  }
  return true
})
export async function copy(s,message='已复制') {
  if (!s) return false
  try {
    await navigator.clipboard.writeText(s)
  } catch {
    const area = document.createElement('textarea')
    area.style.cssText = 'position:fixed;top:-2000px;left:-2000px'
    area.value = s
    const parent = top()?.shade || document.body
    const prev = document.activeElement
    parent.append(area)
    area.select()
    const ok = document.execCommand('copy')
    area.remove()
    prev?.focus()
    if (!ok) {toast('请选中文本后按 Ctrl + C 复制', true);return false}
  }
  toast(message)
  return true
}
