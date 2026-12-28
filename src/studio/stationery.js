/* 两件桌面纸品，按原生分辨率离线绘制。普通折页与纸纤维分开烘焙，切入动画只做一次合成。
   所有标记均是几何图元，不从网络加载字体、纹理或图片，也不读取任何邮件内容。 */
const tau = 2 * Math.PI
function dice(seed) {
  let word = seed
  return () => {
    word = (Math.imul(word, 1664525) + 1013904223) >>> 0
    return word / 4294967296
  }
}
function sketch(w, h) {
  const ca = document.createElement('canvas')
  const dpi = Math.min(3, Math.max(2, window.devicePixelRatio * 1.45))
  ca.width = Math.round(w * dpi)
  ca.height = Math.round(h * dpi)
  const ctx = ca.getContext('2d')
  ctx.scale(ca.width / w, ca.height / h)
  ctx.lineJoin = 'round'
  ctx.lineCap = 'round'
  return { ca, ctx }
}
function mix(c, box, stops) {
  const ramp = box.length === 4 ? c.createLinearGradient(...box) : c.createRadialGradient(...box)
  stops.forEach((stop, i) => {
    if (Array.isArray(stop)) ramp.addColorStop(...stop)
    else ramp.addColorStop(i / (stops.length - 1), stop)
  })
  return ramp
}
function trace(c, a, b, col, width = 1) {
  c.beginPath()
  c.moveTo(...a)
  c.lineTo(...b)
  c.lineWidth = width
  c.strokeStyle = col
  c.stroke()
}
function shade(c, color, blur, y = 1, x = 0) {
  const d = c.getTransform()
  const scale = Math.hypot(d.a, d.b)
  c.shadowColor = color
  c.shadowBlur = blur * scale
  c.shadowOffsetY = y * scale
  c.shadowOffsetX = x * scale
}
function surface(c, path, fill, edge, width = 0.64) {
  c.fillStyle = fill
  c.fill(path)
  if (edge) {
    c.save()
    c.shadowColor = 'transparent'
    c.strokeStyle = edge
    c.lineWidth = width
    c.stroke(path)
    c.restore()
  }
}
function paper(c, shape, colors, rect, rng, count = 2300) {
  c.save()
  surface(c, shape, mix(c, rect, colors), '#8491a350')
  c.clip(shape)
  c.shadowColor = 'transparent'
  c.lineWidth = 0.38
  for (let i = 0; i < count; i++) {
    const x = rng() * 230 - 105,
      y = rng() * 204 - 115
    const angle = tau * rng(),
      size = rng() ** 3 * 4 + 0.2
    c.strokeStyle = i % 2 ? '#26446113' : '#ffffff66'
    c.beginPath()
    c.moveTo(x, y)
    c.lineTo(x + Math.cos(angle) * size, y + Math.sin(angle) * size)
    c.stroke()
  }
  c.restore()
}
function floor(c, x, y, w, h, dark) {
  c.save()
  c.translate(x, y)
  c.scale(w, h)
  c.fillStyle = mix(
    c,
    [0, 0, 0, 0, 0, 1],
    [dark ? '#0009' : '#354b6e4f', dark ? '#0003' : '#60749925', '#60749900'],
  )
  c.fillRect(-1, -1, 2, 2)
  c.restore()
}
const envelopeTransform = (c) => c.transform(0.88, -0.075, 0.068, 0.845, 210, 118)
function sleeve(c, dark) {
  const r = dice(10273)
  floor(c, 221, 176, 126, 14, dark)
  floor(c, 218, 177, 95, 7, dark)
  c.save()
  envelopeTransform(c)
  c.save()
  shade(c, '#132a4b35', 12, 4, 0)
  paper(
    c,
    new Path2D('M-104 55V-53 Q-104 -57 -100 -59 L-11 -115 Q-1 -121 9 -115 L99 -58 Q104 -56 104 -49 V55 Z'),
    ['#f7fafc', '#d3dfed', '#a7b6cc', '#495a79'],
    [-56, -102, 10, 62],
    r,
    6400,
  )
  c.restore()
  // 内衬与开口折线
  paper(
    c,
    new Path2D('M-103 -54 L-30 -105 Q0 -124 27 -106L103 -54V52H-103Z'),
    ['#edf2f7', '#a7b7ce', '#526788', '#233653'],
    [0, -117, 0, 44],
    r,
  )
  trace(c, [-102, -53], [102, -53], '#ffffffae', 1)
  c.restore()
}
function mailLeaf(c) {
  const r = dice(773)
  c.save()
  envelopeTransform(c)
  c.rotate(0.042)
  for (let i = 2; i >= 0; i--) {
    c.save()
    c.translate(i * 3 - 1, i * 6)
    c.rotate(i * 0.029)
    const note = new Path2D()
    note.roundRect(-84, -97, 168, 131, [4, 4, 2, 2])
    shade(c, '#1c365939', i === 0 ? 5 : 8, 1, 1)
    paper(
      c,
      note,
      i ? ['#fff', '#dae5f2'] : ['#fff', '#f6f9fe', '#cfdbea'],
      [-80, -97, 42, 29],
      r,
      i ? 1400 : 8100,
    )
    c.shadowColor = 'transparent'
    trace(c, [-81, -96], [80, -96], '#fff', 1.12)
    c.restore()
  }
  c.save()
  c.translate(-63, -82)
  c.scale(0.42, 0.42)
  surface(
    c,
    new Path2D('M3 26.4 59.1 6.3 22.3 34.3Z M28.7 38.6 60.4 9.9 42.6 56.4Z M24.8 41.1 31.3 49.3 24.3 55.9Z'),
    mix(c, [0, 0, 46, 37], ['#c4d2e4', '#536984', '#253f5e']),
  )
  c.restore()
  for (let i = 0; i < 4; i++) {
    const x = -59,
      y = -45 + i * 10
    trace(c, [x, y], [i === 3 ? 3 : 58, y], i ? '#9baec450' : '#8198b597', i ? 2.7 : 3.7)
  }
  // 右上角银色细排虚压纹
  for (let i = 0; i < 29; i++) trace(c, [20 + 1.5 * i, -74], [20 + 1.5 * i, -66], '#91a3bf72', 0.36)
  c.restore()
}
function cover(c) {
  const r = dice(748412)
  c.save()
  envelopeTransform(c)
  for (let side = 0; side < 2; side++) {
    c.save()
    if (side) c.scale(-1, 1)
    const flap = new Path2D('M-104 -53 Q-104 -57 -99 -54L11 21L7 65 H-98Q-104 65 -104 57Z')
    shade(c, '#2337584c', 6, 0, 1)
    paper(
      c,
      flap,
      side ? ['#f3f7fd', '#deE7f1', '#bccce0', '#dae3f2'] : ['#fff', '#eef3fb', '#bac9de', '#f5f7fb'],
      [-98, -55, -58, 56],
      r,
      8700,
    )
    c.shadowColor = 'transparent'
    trace(c, [-102, -54], [1, 15], '#fff', 1.15)
    c.restore()
  }
  const front = new Path2D('M-103 62 L-13 -.5 Q-1 -8.1 12 -.6 L103 61 Q102 65 97 65 H-96Q-102 65 -103 62Z')
  c.save()
  shade(c, '#19345435', 7, -2, -0.3)
  paper(c, front, ['#fff', '#f0f4fb', '#e4edf9', '#c9d5e5'], [-80, 9, 27, 104], r, 13500)
  c.shadowColor = 'transparent'
  c.strokeStyle = '#ffffffdc'
  c.lineWidth = 1
  c.stroke(new Path2D('M-102 62 L-12 .3 Q-1 -7.4 11 .4L102 61'))
  trace(c, [-96, 64], [96, 64], '#fff9', 1.2)
  c.restore()
  c.restore()
}
const letters = new Map()
class PaperLetter extends HTMLElement {
  connectedCallback() {
    const night = document.documentElement.dataset.theme === 'night'
    if (!letters.has(night)) {
      const cached = [sleeve, mailLeaf, cover].map((fn) => {
        const { ca, ctx } = sketch(420, 201)
        fn(ctx, night)
        return ca
      })
      letters.set(night, cached)
    }
    this.setAttribute('aria-hidden', 'true')
    const layers = letters.get(night).map((source) => {
      const out = source.cloneNode(false)
      out.getContext('2d').drawImage(source, 0, 0)
      return out
    })
    this.replaceChildren(...layers)
  }
}
customElements.define('paper-letter', PaperLetter)

// 精钢表圈由 360 道细刻、同心拉丝和两道明暗倒角组成。时、分针只接受排期接口返回的时分。
function circle(r) {
  const p = new Path2D()
  p.arc(0, 0, r, 0, tau)
  return p
}
function caseDial(c, night) {
  const r = dice(86210)
  c.save()
  c.translate(120, 112)
  c.scale(1, 0.98)
  c.save()
  shade(c, night ? '#0009' : '#34446350', 10, 10, 2)
  surface(c, circle(95), '#747a83')
  c.restore()
  c.save()
  c.translate(0, 4)
  surface(
    c,
    circle(96),
    mix(c, [-96, 0, 96, 0], ['#606f80', '#d8e1ee', '#9daeba', '#edf2fc', '#707c92', '#455061', '#a1afc1']),
  )
  c.restore()
  const bezel = c.createConicGradient(-1.3, 0, 0)
  ;[
    '#dde5ef',
    '#939dab',
    '#fafcfd',
    '#ffffff',
    '#798292',
    '#cfd6e1',
    '#ffffff',
    '#b5bdcb',
    '#e6eaf3',
    '#75869a',
    '#eaedf4',
    '#dde5ef',
  ].forEach((col, i) => bezel.addColorStop(i / 11, col))
  surface(c, circle(96.6), bezel, '#8697a969', 0.9)
  surface(
    c,
    circle(94.7),
    mix(c, [-36, -93, 61, 99], ['#fff', '#858e9d', '#f5f9fe', '#afb9c8']),
    '#ffffffc0',
    1.35,
  )
  surface(c, circle(93.7), bezel)
  for (let i = 0; i < 360; i++) {
    c.save()
    c.rotate((i / 360) * tau)
    trace(c, [0, -93], [0, -86.8], i % 5 === 0 ? '#43496063' : '#dfe4ed5c', i % 5 === 0 ? 0.9 : 0.45)
    c.restore()
  }
  surface(c, circle(87.8), '#fff6')
  surface(c, circle(86), mix(c, [-20, -86, 0, 90], ['#758396', '#fff']), '#3643513d')
  surface(
    c,
    circle(83.8),
    mix(
      c,
      [-29, -37, 0, 0, 0, 84],
      night ? ['#536175', '#353f52', '#293245', '#1e2534'] : ['#ffffff', '#fbfcff', '#f1f6fa', '#e1e6f0'],
    ),
    '#556d8842',
  )
  for (let i = 0; i < 400; i++) {
    c.beginPath()
    const phi = r() * tau
    c.arc(0, 0, 8 + r() * 74, phi, phi + (r() ** 2 * 0.5 + 0.01))
    c.strokeStyle = i % 3 === 0 ? '#fff2' : '#667b930d'
    c.lineWidth = 0.38
    c.stroke()
  }
  const ink = night ? '#eaf0fe' : '#233145'
  for (let i = 0; i < 60; i++) {
    c.save()
    c.rotate((tau * i) / 60)
    if (i % 5 === 0) {
      shade(c, '#132c4522', 1.3, 0.78)
      trace(c, [0, -74], [0, -61.5], ink, i % 15 === 0 ? 5 : 3.2)
    } else trace(c, [0, -75], [0, -70.4], night ? '#a4b3c5' : '#6c7b8b', 1.05)
    c.restore()
  }
  c.restore()
}
function needles(c, hour, minute, night) {
  c.save()
  c.translate(120, 112)
  c.scale(1, 0.98)
  const graphite = night ? '#f0f5ff' : '#202734'
  function hand(turns, reach, weight, shadeColor) {
    c.save()
    c.rotate(turns * tau)
    c.lineCap = 'round'
    shade(c, night ? '#090c20b3' : '#132d4863', 2.5, 2.6, 1.3)
    trace(c, [0, 4], [0, -reach], shadeColor, weight)
    c.shadowColor = 'transparent'
    trace(c, [-weight * 0.26, 0], [-weight * 0.26, -reach], '#ffffff50', 0.9)
    c.restore()
  }
  hand((0.5 * (hour + minute / 60)) / 6, 43, 7.4, graphite)
  hand(minute / 60, 63, 4.6, night ? '#c9e3ff' : '#385978')
  surface(c, circle(6.9), graphite)
  surface(c, circle(3.2), mix(c, [-4, -6, 2, 3], ['#ffffff', '#d5e0ef', '#7089a5']))
  c.restore()
}
const clockCache = new Map()
class DeskTime extends HTMLElement {
  connectedCallback() {
    const m = /(\d{1,2}):(\d\d)\s*$/.exec(this.getAttribute('when') || '')
    this.setAttribute('aria-hidden', 'true')
    if (!m || +m[1] > 23 || +m[2] > 59) return this.replaceChildren()
    const night = document.documentElement.dataset.theme === 'night'
    const { ca, ctx } = sketch(240, 234)
    const key = ca.width + '-' + night
    if (!clockCache.has(key)) {
      caseDial(ctx, night)
      clockCache.set(key, ca)
      const { ca: copy, ctx: own } = sketch(240, 234)
      own.drawImage(ca, 0, 0, 240, 234)
      needles(own, +m[1], +m[2], night)
      this.replaceChildren(copy)
    } else {
      ctx.drawImage(clockCache.get(key), 0, 0, 240, 234)
      needles(ctx, +m[1], +m[2], night)
      this.replaceChildren(ca)
    }
  }
}
customElements.define('desk-time', DeskTime)
