// Paper glider and task indicators. Geometry is local, labels never enter SVG/HTML.
// No animation frame loop. Only visible, mounted indicators have active CSS motion.
const delay = 210
const names = new Map([
  ['boot', '正在打开本机记录'],
  ['agent', '助手处理中'],
  ['collect', '正在整理岗位'],
  ['parse', '正在解析'],
  ['inline', '处理中'],
  ['handoff', '正在测试连接'],
  ['mark', ''],
])
const lite = (navigator.hardwareConcurrency || 8) <= 4 || (navigator.deviceMemory || 8) <= 2
let sequence = 0
const svg = (box, body, cls = '') =>
  `<svg viewBox="0 0 ${box}" class="${cls}" aria-hidden="true" focusable="false" fill="none" xmlns="http://www.w3.org/2000/svg">${body}</svg>`

function shine(x, y, size, opacity = 1) {
  return `<path opacity="${opacity}" transform="translate(${x} ${y}) scale(${size})" d="M0-1C.1-.31.27-.13 1 0 .27.13.1.31 0 1-.1.31-.27.13-1 0-.27-.13-.1-.31 0-1Z" fill="currentColor"/>`
}

// The two faces share the same paper grain. Each facet gets a different angle.
function fibre() {
  let seed = 7423
  const sample = () => ((seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0) / 4294967296)
  const paths = ['', '']
  for (let i = 0; i < (lite ? 100 : 300); i++) {
    const x = Math.round(sample() * 50) / 2
    const y = Math.round(sample() * 34) / 2
    const length = Math.round(4 + sample() ** 4 * 25) / 10
    paths[i & 1] += `M${x} ${y}l${length} ${Math.round(sample() * 7 - 3) / 10}`
  }
  return `<path d="${paths[0]}" stroke="#fff" stroke-opacity=".32" stroke-width=".36"/>
    <path d="${paths[1]}" stroke="#192f4f" stroke-opacity=".14" stroke-width=".27"/>`
}

function engravedDial() {
  // A perspective projection of two engraved rings. The fine marks are a single path.
  const xy = (a, r) => `${(180 + Math.cos(a) * r).toFixed(2)} ${(146 + Math.sin(a) * r * .159).toFixed(2)}`
  const paths = ['', '']
  for (let i = 0; i < 144; i++) {
    const a = (i * Math.PI) / 72
    const major = i % 12 === 0
    paths[Number(major)] += `M${xy(a, major ? 117 : 121)}L${xy(a, 124)}`
  }
  return `<g stroke="currentColor" stroke-width=".72">
    <ellipse cx="180" cy="146" rx="131" ry="20.82" opacity=".19"/>
    <ellipse cx="180" cy="146" rx="110" ry="17.49" opacity=".35"/>
    <ellipse cx="180" cy="146" rx="96" ry="15.26" opacity=".16"/>
    <path d="${paths[0]}" opacity=".25"/><path d="${paths[1]}" opacity=".56"/>
    </g>`
}

function glider() {
  const key = 'deskFlight' + ++sequence
  const ref = (name) => `url(#${key}${name})`
  const gradient = (name, axis, colors) => {
    const [x1, y1, x2, y2] = axis
    return `<linearGradient id="${key}${name}" gradientUnits="userSpaceOnUse" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}">${colors.map(([step, color]) => `<stop offset="${step}" stop-color="${color}"/>`).join('')}</linearGradient>`
  }
  const base = svg('360 192', `
    <defs>
      <radialGradient id="${key}shade">
        <stop stop-color="#132b4d" stop-opacity=".3"/>
        <stop offset=".41" stop-color="#284367" stop-opacity=".17"/>
        <stop offset="1" stop-color="#334c6c" stop-opacity="0"/>
      </radialGradient>
      <radialGradient id="${key}sky">
        <stop stop-color="currentColor" stop-opacity=".13"/>
        <stop offset="1" stop-color="currentColor" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <ellipse cx="180" cy="142" rx="165" ry="40" fill="${ref('sky')}"/>
    ${engravedDial()}
    <ellipse cx="181" cy="146" rx="84" ry="11" fill="${ref('shade')}"/>
    <ellipse cx="182" cy="145" rx="63" ry="7" fill="${ref('shade')}" opacity=".65"/>
    <path d="M49 146a131 20.82 0 0 0 131 20.82" stroke="currentColor" stroke-width="1" opacity=".36"/>
    <circle cx="49" cy="146" r="1.55" fill="currentColor" opacity=".63"/>
    <circle cx="311" cy="146" r="1.55" fill="currentColor" opacity=".63"/>`)
  const tip = '275.8 18.3'
  const first = `M94.7 52.1 131.6 93.1 ${tip}Z`
  const second = `M144.8 101.3 213.5 129.2 ${tip}Z`
  const paper = svg('360 192', `
    <defs>
      ${gradient('back', [135, 33, 162, 83], [
        [0,'#a3b7cf'],[.22,'#e1eaf5'],[.43,'#f9fcff'],[.65,'#dce7f3'],[.91,'#a5b9d1'],[1,'#748ca9']
      ])}
      ${gradient('near', [179, 74, 220, 124], [
        [0,'#b6c9e0'],[.14,'#f9fcff'],[.34,'#f2f7fd'],[.74,'#bfcee2'],[1,'#8299b6']
      ])}
      ${gradient('grain', [131, 85, 266, 18], [
        [0,'#53698540'],[.37,'#ffffff9c'],[.57,'#849bbc20'],[.78,'#e8eff832'],[1,'#6982a268']
      ])}
      ${gradient('spine', [132, 99, 144, 118], [
        [0,'#1a304d'],[.39,'#6e8aa9'],[.66,'#405776'],[1,'#16273d']
      ])}
      ${gradient('fold', [136, 97, 258, 27], [
        [0,'#455a72'],[.12,'#142338'],[.55,'#30496a'],[.86,'#7695b5'],[1,'#d8e8fb']
      ])}
      ${gradient('trim', [146, 102, 214, 128], [
        [0,'#243752'],[.19,'#6c86a0'],[.4,'#cad8e8'],[.69,'#48627d'],[1,'#97a8c4']
      ])}
      ${gradient('light', [167, 82, 203, 119], [
        [0,'#faffff00'],[.1,'#ffffffd0'],[.32,'#f7fbff44'],[1,'#d8e6f500']
      ])}
      <pattern id="${key}paper" width="25" height="17" patternUnits="userSpaceOnUse" patternTransform="rotate(-20)">${fibre()}</pattern>
    </defs>
    <g stroke-linejoin="round">
      <path d="M94.7 52.1v1.3l36.5 40.8 10.6 30 3.3-21.6 68.5 27.9L${tip}Z" fill="#537095"/>
      <path d="M131.6 93.1 141.8 124.2 144.8 101.3 ${tip}Z" fill="${ref('spine')}"/>
      <path d="M131.6 93.1 141.8 124.2 ${tip}Z" fill="${ref('fold')}"/>
      <path d="M133.3 96.4 142.9 120.5 ${tip}Z" fill="${ref('spine')}"/>
      <path d="M136 98.1 142.6 115.4 ${tip}Z" fill="${ref('fold')}"/>
      <path d="M142 123.5 144.8 101.3 ${tip}Z" fill="#162d46"/>
      <path d="M133.4 96.4 141.9 123.1 ${tip}" stroke="#c9d9ee" stroke-width=".77"/>
      <path d="${first}" fill="${ref('back')}" stroke="#617e9f" stroke-width=".85"/>
      <path d="${first}" fill="${ref('grain')}"/>
      <path d="${first}" fill="${ref('paper')}"/>
      <path d="M96 53.3 131.6 92.4 ${tip}" stroke="#fff" stroke-width=".88" opacity=".92"/>
      <path d="M131.8 93.4 133.6 96.1 ${tip}Z" fill="#314965"/>
      <path d="M145 101.5 144.8 102.9 213.4 130.7 213.5 129.2Z" fill="${ref('trim')}"/>
      <path d="${second}" fill="${ref('near')}" stroke="#5d7492" stroke-width=".88"/>
      <path d="${second}" fill="${ref('grain')}" opacity=".52"/>
      <path d="${second}" fill="${ref('paper')}"/>
      <path d="${second}" fill="${ref('light')}"/>
      <path d="M147.2 101.5 212.9 128.6 274.6 20.1" stroke="#f9fdff" stroke-width=".87"/>
      <path d="M146 101.5 273.4 20.3" stroke="#ffffff" stroke-width="1.2"/>
    </g>`, 'dl-paper')
  const orbit = svg('260 260', `<path d="M19 130A111 111 0 0 1 130 19" stroke="currentColor" stroke-width="1.1" opacity=".5"/>
    <path d="M90 26.5A111 111 0 0 1 130 19" stroke="currentColor" stroke-width="2.9"/>
    <circle cx="130" cy="19" r="3" fill="currentColor"/>`, 'dl-sweep')
  const stars = svg('360 192', shine(232, 26, 6, .88) + shine(247, 13, 3.3, .65) + shine(75, 76, 4.4, .51), 'dl-glint')
  return base + `<span class="dl-orbit">${orbit}</span>` + paper + stars
}

// A separate optical size for the large assistant insignia. Thin silver edges,
// the folded back and the valley are deliberately omitted in small toolbar marks.
function insignia() {
  const key = 'deskFoil' + ++sequence
  const ref = (id) => `url(#${key}${id})`
  const grade = (id, axis, stops) =>
    `<linearGradient id="${key}${id}" gradientUnits="userSpaceOnUse" ${axis}>${stops.map(([t, c]) => `<stop offset="${t}" stop-color="${c}"/>`).join('')}</linearGradient>`
  const back = 'M6.5 44 90.6 14.1 35 56.4Z'
  const front = 'M40.2 60.3 91.8 16.4 61.9 88.4Z'
  const body = svg('96 96', `
    <defs>
      ${grade('a','x1="36" y1="24" x2="49" y2="49"',[
        [0,'var(--dl-mid)'],[.32,'var(--dl-mist)'],[.48,'var(--dl-pearl)'],
        [.74,'var(--dl-sky)'],[1,'var(--dl-mid)']
      ])}
      ${grade('b','x1="55" y1="46" x2="79" y2="61"',[
        [0,'var(--dl-ink)'],[.13,'var(--dl-mid)'],[.46,'var(--dl-chrome)'],
        [.79,'var(--dl-mid)'],[1,'var(--dl-ink)']
      ])}
      ${grade('c','x1="35" y1="59" x2="48" y2="69"',[
        [0,'var(--dl-deep)'],[.5,'var(--dl-ink)'],[1,'var(--dl-mid)']
      ])}
      ${grade('d','x1="40" y1="61" x2="87" y2="19"',[
        [0,'var(--dl-sky)'],[.29,'#ffffff'],[.61,'var(--dl-mist)'],[1,'#fff']
      ])}
      ${grade('e','x1="20" y1="43" x2="86" y2="21"',[
        [0,'#ffffff00'],[.47,'#ffffff54'],[.79,'#ffffff07'],[1,'#ffffff34']
      ])}
    </defs>
    <g stroke-linejoin="round" stroke-linecap="round">
      <path d="M6.5 44v1.4L34 58.1 34.7 85.4 48.2 73.9 62 90.2 91.8 16.4 90.6 14.1Z" fill="var(--dl-ink)"/>
      <path d="M34.8 54.7 35.2 84.1 48.7 72.7 90.9 14.9Z" fill="${ref('c')}"/>
      <path d="M35.1 57.2 35.4 82.6 90 16.9Z" fill="var(--dl-deep)" opacity=".6"/>
      <path d="M36.6 59.3 35.3 83.5 48 72.3Z" fill="${ref('a')}"/>
      <path d="M36.2 58.8 48 72.1" stroke="var(--dl-ink)" stroke-width="1.2"/>
      <path d="${back}" fill="${ref('a')}" stroke="var(--dl-mid)" stroke-width="1.1"/>
      <path d="${back}" fill="${ref('e')}"/>
      <path d="M8.7 44.1 34.8 55.4 88.5 15.6" stroke="var(--dl-pearl)" stroke-width="1.4"/>
      <path d="M35.8 56.7 38.2 60.8 90.9 14.8Z" fill="var(--dl-deep)"/>
      <path d="M38 60.7 39.3 63 91.6 16.1Z" fill="var(--dl-mid)"/>
      <path d="${front}" fill="${ref('b')}" stroke="var(--dl-ink)" stroke-width="1.1"/>
      <path d="${front}" fill="${ref('e')}" opacity=".53"/>
      <path d="M40.8 60.9 91.5 16.6" stroke="${ref('d')}" stroke-width="1.8"/>
      <path d="M42.6 62.2 61.5 86.5 90.2 19.9" stroke="var(--dl-sky)" stroke-width=".95" opacity=".68"/>
    </g>`, 'dl-wing')
  return body + svg('96 96', `
    <path d="M20 1Q21.8 13.7 34.4 15.4Q21.8 17.6 20 30Q18.2 17.6 5.6 15.4Q18.2 13.7 20 1Z" fill="currentColor"/>
    <path d="M20 1Q21.8 13.7 34.4 15.4L20 15.4Z" fill="var(--dl-sky)" opacity=".67"/>
    <path d="M20 30Q18.2 17.6 5.6 15.4L20 15.4Z" fill="var(--dl-mid)" opacity=".7"/>
    ${shine(40.8, 7.8, 6.9, .77)}`, 'dl-star')
}

function plane() {
  return svg('36 36', `
    <g fill="currentColor" stroke="currentColor" stroke-width=".55" stroke-linejoin="round">
      <path d="M3.1 17.8 32 6.8 13.3 21.3Z" opacity=".78"/>
      <path d="M15.9 23.2 32.5 8.8 23.1 32.4Z"/>
      <path d="M13.9 24.1 17.5 28.2 13.6 31.4Z" opacity=".63"/>
    </g>`, 'dl-wing') + svg('36 36', shine(9.2, 7.4, 6.6) + shine(17, 4.4, 2.7, .78), 'dl-star')
}

function pages(kind) {
  const outline = `<g stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M9 6H21L28 13V28Q28 30 26 30H9Q7 30 7 28V8Q7 6 9 6Z" fill="currentColor" fill-opacity=".055"/>
    <path d="M21 6V12Q21 13 22 13H28"/>
    <path d="M12 13H16M12 18H23M12 23H20" opacity=".78"/>
    </g>`
  if (kind === 'parse') {
    return svg('36 36', outline) + svg('36 36', `
      <rect x="3" y="15" width="29" height="6" fill="currentColor" fill-opacity=".14" rx="3"/>
      <path d="M3.6 18H31.6" stroke="currentColor" stroke-linecap="round" stroke-width="2"/>`, 'dl-scan')
  }
  return svg('36 36', `<g stroke="currentColor" stroke-width="1.75" stroke-linecap="round">
      <path d="M4 21v6a4 4 0 0 0 4 4h20a4 4 0 0 0 4-4v-6"/>
      <path d="M4 22h8l2.5 3h7L24 22h8" opacity=".86"/>
    </g>`) +
    svg('36 36', `<g transform="translate(4.4 -1) scale(.77 .65)">${outline}</g>`, 'dl-inbox')
}

// Two endpoints and a travelling signal, with no implied completion state.
function handoff() {
  return svg('36 36', `<g stroke="currentColor" stroke-width="1.7" stroke-linecap="round">
    <circle cx="5.8" cy="18" r="3.25"/><circle cx="30.2" cy="18" r="3.25"/>
    <path d="M9.1 18H26.9" opacity=".32"/>
    <path d="M9.8 10.7a8.4 8.4 0 0 1 0 14.6M26.2 10.7a8.4 8.4 0 0 0 0 14.6" opacity=".82"/>
    </g>`) + svg('36 36', `
      <circle cx="18" cy="18" r="4.6" fill="currentColor" opacity=".13"/>
      <circle cx="18" cy="18" r="2.4" fill="currentColor"/>`, 'dl-signal')
}

function ring() {
  return svg('24 24', `<g stroke="currentColor" stroke-linecap="round" stroke-width="2.5">
    <circle cx="12" cy="12" r="9" opacity=".2"/>
    <path d="M12 3a9 9 0 0 1 9 9"/>
    <path d="M21 12a9 9 0 0 1-4.5 7.8" opacity=".55"/>
    </g>`, 'dl-ring')
}

const views = { boot: glider, agent: plane, mark: plane, parse: pages, collect: pages, handoff, inline: ring }
const mounted = new Set()
// Store only bounded, fixed keys. Never retain labels, user data or old nodes.
// An innerHTML refresh can replace a still-running task in the same microtask.
const swapping = new Set()
const shownAt = new Map()
function continued(node) {
  if (!node.place) return false
  if (swapping.has(node.place)) return true
  // WebView can upgrade a replacement before dispatching the old node's
  // disconnectedCallback. Both orders represent the same visible request.
  for (const other of mounted) {
    if (other !== node && other.place === node.place && other.hasAttribute('data-shown')) return true
  }
  return false
}
function surface(node) {
  if (node.kind === 'mark') {
    if (node.closest('.ai-star')) return 'welcome'
    if (node.closest('.ai-passport')) return 'passport'
  }
  if (node.kind === 'agent' && node.closest('.agent-wait')) return 'response'
  if (node.kind === 'handoff' && node.closest('.ai-probe-live')) return 'probe'
  if (node.kind === 'collect' && node.classList.contains('scan-orbit')) return 'channels'
  if (node.kind === 'parse' && node.closest('#import-label')) return 'intake'
  return ''
}
const sync = (node) => node.toggleAttribute('data-rest', document.hidden || !node.inView)
const pageVisibility = () => mounted.forEach(sync)
const visible = typeof IntersectionObserver !== 'function' ? null : new IntersectionObserver((changes) => {
  for (const item of changes) {
    if (!mounted.has(item.target)) continue
    item.target.inView = item.isIntersecting
    sync(item.target)
  }
})

class DeskLoading extends HTMLElement {
  static get observedAttributes() { return ['kind', 'label', 'busy', 'detail'] }
  get kind() {
    const key = this.getAttribute('kind')
    return names.has(key) ? key : 'inline'
  }
  set kind(value) { this.setAttribute('kind', value) }
  get label() { return this.getAttribute('label') ?? names.get(this.kind) }
  set label(value) {
    if (value == null) this.removeAttribute('label')
    else this.setAttribute('label', String(value))
  }
  connectedCallback() {
    if (mounted.has(this)) return
    if (!mounted.size) document.addEventListener('visibilitychange', pageVisibility)
    mounted.add(this)
    this.inView = !visible
    visible?.observe(this)
    sync(this)
    this.start()
  }
  disconnectedCallback() {
    clearTimeout(this.tick)
    mounted.delete(this)
    visible?.unobserve(this)
    if (!mounted.size) document.removeEventListener('visibilitychange', pageVisibility)
    const key = this.place
    if (key && this.hasAttribute('data-shown')) {
      swapping.add(key)
      queueMicrotask(() => swapping.delete(key))
    }
    this.removeAttribute('data-shown')
    this.removeAttribute('data-working')
    this.replaceChildren()
    this.caption = this.symbol = null
  }
  attributeChangedCallback(name, old, value) {
    if (!mounted.has(this) || old === value) return
    if (name === 'kind' || name === 'detail') this.start()
    if (name === 'label') this.writeLabel()
    if (name === 'busy' && this.kind === 'mark') this.pulse()
  }
  pulse() {
    clearTimeout(this.tick)
    this.removeAttribute('data-working')
    if (this.hasAttribute('busy')) this.tick = setTimeout(() => {
      if (mounted.has(this)) this.setAttribute('data-working', '')
    }, delay)
  }
  start() {
    clearTimeout(this.tick)
    this.removeAttribute('data-shown')
    this.removeAttribute('data-working')
    this.toggleAttribute('data-lite', lite)
    this.place = surface(this)
    const resume = continued(this)
    const detailed = (this.kind === 'mark' || this.kind === 'agent') &&
      (this.hasAttribute('detail') || ['welcome','passport','response'].includes(this.place))
    this.toggleAttribute('data-detail', detailed)
    this.toggleAttribute('data-quiet', resume)
    // Size the artwork immediately so captions and neighbouring controls do
    // not jump when a long-running operation crosses the 210 ms threshold.
    this.symbol = document.createElement('span')
    this.symbol.className = 'dl-symbol'
    this.symbol.setAttribute('aria-hidden', 'true')
    this.replaceChildren(this.symbol)
    this.caption = null
    if (this.kind === 'mark') {
      this.reveal()
      this.pulse()
    } else {
      // The status live region exists before its text. Short requests stay silent.
      const caption = document.createElement('span')
      caption.className = 'dl-label'
      if (!this.closest('[role="status"],[aria-live]')) {
        caption.setAttribute('role', 'status')
        caption.setAttribute('aria-atomic', 'true')
      }
      this.append(caption)
      this.caption = caption
      this.writeLabel()
      if (resume) this.reveal()
      else this.tick = setTimeout(() => this.reveal(), delay)
    }
  }
  reveal() {
    if (!mounted.has(this)) return
    if (this.place) {
      const now = performance.now()
      if (now - (shownAt.get(this.place) ?? -Infinity) < 7000) this.setAttribute('data-quiet', '')
      shownAt.set(this.place, now)
    }
    const draw = this.hasAttribute('data-detail') ? insignia : views[this.kind]
    // Decorative geometry must not change the textContent of its parent button.
    this.symbol.innerHTML = draw(this.kind).replace(/>\s+</g, '><')
    if (this.kind === 'boot') {
      const title = document.createElement('span')
      title.className = 'dl-title'
      title.textContent = '投递台'
      this.symbol.after(title)
    }
    this.setAttribute('data-shown', '')
    this.writeLabel()
  }
  writeLabel() {
    if (!this.caption) return
    const label = this.label
    if (this.hasAttribute('data-shown')) {
      this.caption.removeAttribute('data-reserve')
      if (this.caption.textContent !== label) this.caption.textContent = label
    } else if (label && this.kind !== 'boot') this.caption.setAttribute('data-reserve', label)
    else this.caption.removeAttribute('data-reserve')
  }
  finish() { this.remove() }
}

if (!customElements.get('desk-loading')) customElements.define('desk-loading', DeskLoading)

// Boot normally leaves with the first replaceChildren()/innerHTML paint of #page.
export function finishLoading(node = document.querySelector('desk-loading[kind="boot"]')) {
  if (node?.localName === 'desk-loading') node.remove()
}
