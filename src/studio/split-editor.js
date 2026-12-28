import { state, rpc, fail } from './ui.js'
const normal = 44,
  minimum = 32,
  maximum = 59
const sane = (x) => Math.round(Math.min(maximum, Math.max(minimum, Number(x) || normal)))
const current = () => sane(state.data.settings.split)
function resize(nodes, value) {
  const ratio = sane(value)
  nodes.style.setProperty('--docwidth', ratio + '%')
  const handle = nodes.querySelector('.resize-doc')
  handle.setAttribute('aria-valuenow', ratio)
  handle.setAttribute('aria-valuetext', '原文区占比 ' + ratio + '%')
}
async function save(nodes, value) {
  const newWidth = sane(value)
  if (newWidth === current()) return
  state.data.settings.split = String(newWidth)
  try {
    await rpc('appearance', { split: String(newWidth) })
  } catch (e) {
    if (nodes.isConnected) fail(e)
  }
}
export function splitEditor(nodes) {
  const handle = nodes?.querySelector('.resize-doc')
  if (!handle) return
  resize(nodes, current())
  let active = null
  handle.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 || active !== null) return
    e.preventDefault()
    active = e.pointerId
    nodes.classList.add('drag-pane')
    handle.setPointerCapture(e.pointerId)
  })
  handle.addEventListener('pointermove', (e) => {
    if (active !== e.pointerId) return
    const rect = nodes.getBoundingClientRect()
    if (rect.width) resize(nodes, ((e.clientX - rect.left) * 100) / rect.width)
  })
  function release(e) {
    if (active !== e.pointerId) return
    active = null
    nodes.classList.remove('drag-pane')
    if (e.type === 'pointercancel') resize(nodes, current())
    else save(nodes, handle.getAttribute('aria-valuenow'))
  }
  for (const action of ['pointerup', 'lostpointercapture', 'pointercancel'])
    handle.addEventListener(action, release)
  function jump(n) {
    resize(nodes, n)
    save(nodes, n)
  }
  handle.addEventListener('dblclick', () => jump(normal))
  handle.addEventListener('keydown', (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return
    const to = {
      ArrowLeft: current() - (e.shiftKey ? 5 : 1),
      ArrowRight: current() + (e.shiftKey ? 5 : 1),
      Home: minimum,
      End: maximum,
      Enter: normal,
    }
    if (Object.hasOwn(to, e.key)) {
      e.preventDefault()
      e.stopPropagation()
      jump(to[e.key])
    }
  })
}
export const splitter = `<div tabindex="0" role="separator" aria-orientation="vertical" aria-label="原文和邮件的宽度" aria-valuemin="${minimum}" aria-valuemax="${maximum}" title="拖动或按左右键调整宽度，双击或按回车恢复" class="resize-doc"></div>`
