import { ico } from './icons.js'
export { ico }
export const $ = (s, parent = document) => parent.querySelector(s),
  $$ = (s, parent = document) => [...parent.querySelectorAll(s)]
const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
export const h = (s) => String(s ?? '').replace(/[&<>"']/g, (v) => entities[v])
export const state = {
  page: 'home',
  data: null,
  focus: '',
  day: 1,
  hero: null,
  search: '',
  group: '全部',
  screen: 0,
  sort: 'added',
  direction: -1,
  limit: 7,
  compact: false,
}
export const set = (k) => state.data.sets[k] || []
export const count = (k) => set(k).length
export const byId = (id) => state.ids.get(Number(id))
export const source = (id) => state.sources.get(id)
export const labelDate = (t) =>
  t
    ? t
        .slice(5, 16)
        .replace('T', ' ')
        .replace('-', '/')
        .replace(/(\d\d):(\d\d):\d\d.*/, '$1:$2')
    : '—'
export const num = (x, na = '—') => (x == null ? na : Number(x).toLocaleString('en-US'))
export const val = (id, base = document) => $(id, base)?.value?.trim() || ''
export const region = () => $('#page')
export const A = (name, data) => `data-go="${h(name)}"${data != null ? ' data-v="' + h(data) + '"' : ''}`
export const btn = (name, title, icon = '', cls = '', value = null, extra = '') =>
  `<button type="button" class="btn ${cls}" ${A(name, value)} ${extra}>${icon ? ico(icon) : ''}${h(title)}</button>`
export const iconbtn = (name, title, icon, cls = '', value = null, extra = '') =>
  `<button type="button" class="quick ${cls}" ${A(name, value)} title="${h(title)}" aria-label="${h(title)}" ${extra}>${ico(icon)}</button>`
export const arrow = (name, title, value = null, icon = 'right') =>
  `<button type="button" class="flat" ${A(name, value)}>${h(title)}${ico(icon, 15)}</button>`
export const badge = (text, color = '', dot = false) =>
  `<span class="tag ${color}">${dot ? '<i class="dot"></i>' : ''}${h(text)}</span>`
export const cx = (cond, cl = 'active') => (cond ? cl : '')
export const empty = (symbol, title, caption = '', html = '') =>
  `<section class="empty"><div class="dotbox">${ico(symbol, 23)}</div><strong>${h(title)}</strong>${caption ? '<p>' + h(caption) + '</p>' : ''}${html}</section>`
export const tabs = (entries, action, current, extra = '') =>
  `<div class="tabs ${extra}">${entries.map(([k, l]) => `<button class="${cx(k == current)}" ${A(action, k)} aria-pressed="${k == current}">${h(l)}</button>`).join('')}</div>`
export const select = (id, entries, selected, title) =>
  `<select id="${id}" aria-label="${h(title)}" title="${h(title)}">${entries.map(([k, l]) => `<option value="${h(k)}" ${k == selected ? 'selected' : ''}>${h(l)}</option>`).join('')}</select>`
export const toast = (msg, error = false, optional = '') => {
  const el = document.createElement('section')
  el.className = 'toast' + (error ? ' bad' : '')
  el.setAttribute('role', error ? 'alert' : 'status')
  el.innerHTML = ico(error ? 'warn' : 'circle', 19) + `<span>${h(msg)}</span>` + optional
  const cont = $('#notices')
  // 只保留最近一次同类操作的反馈。提醒和失败信息独立保留。
  if (!error) {
    const type = optional ? $('button', el)?.dataset.go || 'more' : 'state'
    el.dataset.type = type
    for (const old of Array.from(cont.children)) if (old.dataset.type === type) old.remove()
  }
  cont.append(el)
  if (cont.children.length > 3)
    (Array.from(cont.children).find((x) => x.dataset.type === 'state') || cont.firstElementChild).remove()
  setTimeout(
    () => {
      el.classList.add('out')
      setTimeout(() => el.remove(), 210)
    },
    error || optional ? 6300 : 2700,
  )
}
const pending = new Map()
let seq = 0
const view = window.chrome?.webview
export const hooks = {}
export function rpc(op, params = {}) {
  return new Promise((resolve, reject) => {
    if (!view) return reject(new Error('请从投递台桌面程序进入。'))
    const id = ++seq
    const timer = setTimeout(() => {
      pending.delete(id)
      reject(new Error('等待响应超时，请先刷新查看结果。'))
    }, 120000)
    pending.set(id, { resolve, reject, timer })
    view.postMessage({ id, op, params })
  })
}
view?.addEventListener('message', (e) => {
  const r = e.data
  if (r.event) {
    Promise.resolve(hooks.event?.(r)).catch(fail)
    return
  }
  const p = pending.get(r.id)
  if (!p) return
  clearTimeout(p.timer)
  pending.delete(r.id)
  if (r.error) p.reject(new Error(r.error))
  else p.resolve(r.data)
})
export function fail(e) {
  toast(e?.message || '操作未完成，请稍后重试', true)
}
export function setData(data) {
  state.data = data
  state.ids = new Map(data.jobs.map((j) => [j.id, j]))
  state.sources = new Map(data.channels.map((s) => [s.id, s]))
  state.starred = new Set(data.work.marked)
  appearance(data.settings)
}
export function appearance(p) {
  const root = document.documentElement
  root.dataset.theme = p.theme
  root.dataset.motion = p.motion ? 'on' : 'off'
  root.dataset.compact = p.compact ? 'on' : 'off'
  state.compact = p.compact
  const scale = [90, 95, 100, 105, 110, 120].includes(+p.zoom) ? Number(p.zoom) : 100
  if(view){
    if(root.dataset.zoom!==String(scale)){
      root.dataset.zoom=String(scale)
      view.postMessage('scale-'+scale)
    }
  }else root.style.zoom = scale + '%'
}
export function jump(page, params = {}) {
  return hooks.jump(page, params)
}
export function refresh(data = null) {
  return hooks.refresh(data)
}
export const act = {}
export function actions(batch) {
  Object.assign(act, batch)
}
export const onKey = []
export const onChange = {}
export const onInput = {}
export const actionsBlocked = new WeakSet()
export async function run(button, e) {
  const action = button.dataset.go
  if (!act[action]) return toast('此处暂时不可操作，请检查本机组件', true)
  if (actionsBlocked.has(button)) return
  actionsBlocked.add(button)
  try {
    await act[action](button.dataset.v, button, e)
  } catch (err) {
    fail(err)
  } finally {
    actionsBlocked.delete(button)
  }
}
document.addEventListener('click', (e) => {
  const button = e.target.closest('[data-go]')
  if (button && !button.disabled) run(button, e)
})
for (const [event, handlers] of [
  ['change', onChange],
  ['input', onInput],
]) {
  document.addEventListener(event, (e) => {
    const f = handlers[e.target.id] || handlers[e.target.dataset.action]
    if (f)
      Promise.resolve()
        .then(() => f(e.target, e))
        .catch(fail)
  })
}
document.addEventListener('keydown', (e) => {
  if (e.isComposing || e.keyCode == 229) return
  for (const fn of onKey) {
    if (fn(e)) break
  }
})
window.addEventListener('unhandledrejection', (e) => {
  e.preventDefault()
  fail(e.reason)
})
