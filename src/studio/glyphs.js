// 岗位分组的纸雕。几何图形只作装饰，不能解读为实际行情或权重。
// 每次用当前视角重新投影切片的顶边和侧面。只在鼠标或焦点进出时短暂运动。
const { PI, cos, sin, exp } = Math
const W = 300,
  H = 226
const bell = (x, width) => exp((-x * x) / (width * width))
const shade = (brightness, warm, dark) => {
  const n = dark ? 21 + 0.89 * Math.max(0, brightness - 60) : brightness
  const strength = 1 - Math.min(1, Math.max(0, (n - 195) / 60))
  const colors = warm
    ? [n + 5 * strength, n - 1 * strength, n - 10 * strength]
    : [n - 11 * strength, n - 2 * strength, n + 11 * strength]
  return 'rgb(' + colors.map(Math.round).join(',') + ')'
}
function pen(ctx, warm, dark) {
  const paint = (v) => shade(v, warm, dark)
  const fade = (x, y, tx, ty, points) => {
    const g = ctx.createLinearGradient(x, y, tx, ty)
    for (const [n, v] of points) g.addColorStop(n, paint(v))
    return g
  }
  const line = (coords, color, width = 0) => {
    ctx.beginPath()
    for (const [x, y] of coords) ctx.lineTo(x, y)
    if (width) {
      ctx.strokeStyle = color
      ctx.lineWidth = width
      ctx.stroke()
    } else {
      ctx.fillStyle = color
      ctx.fill()
    }
  }
  const shadow = (x, y, w, h, intensity, rotation = 0) => {
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(rotation)
    ctx.scale(w, h)
    const g = ctx.createRadialGradient(0, 0, 0, 0, 0, 1)
    const rgb = dark ? '5,6,10' : warm ? '74,65,47' : '40,57,79'
    g.addColorStop(0, 'rgba(' + rgb + ',' + intensity + ')')
    g.addColorStop(0.55, 'rgba(' + rgb + ',' + intensity * 0.42 + ')')
    g.addColorStop(1, 'rgba(' + rgb + ',0)')
    ctx.fillStyle = g
    ctx.fillRect(-1, -1, 2, 2)
    ctx.restore()
  }
  return { paint, fade, line, shadow }
}

function landscape(ctx, t, dark) {
  const { paint, fade, line, shadow } = pen(ctx, false, dark)
  const s = 0.42 + t * 0.11
  const axisX = 96 * cos(s),
    axisZ = 88 * sin(s)
  const projection = (u, v) => [150 + axisX * u + axisZ * v, 148 - 77 * sin(s) * u + 39 * cos(s) * v]
  shadow(150, 160, 139, 47, dark ? 0.58 : 0.17, -0.18)
  shadow(162, 171, 115, 35, dark ? 0.56 : 0.24, -0.22)
  // 在相邻的两层纸之间保留少量深色纸芯，分别绘制顶边反光和切口。
  const layers = 54
  const steps = 86
  for (let i = 0; i <= layers; i++) {
    const v = (2 * i) / layers - 1
    const spine = []
    const tint = cos(v * 2) * 10
    const left = projection(-1, v),
      right = projection(1, v)
    for (let m = 0; m <= steps; m++) {
      const u = (m / steps) * 2 - 1
      const [x, y] = projection(u, v)
      const h =
        24 +
        13 * (u + 1) +
        30 * bell(u + 0.37 - v * 0.29, 0.31) * bell(v + 0.05, 1) +
        51 * bell(u - 0.55 + v * 0.25, 0.37) * bell(v + 0.2, 0.95) +
        6 * sin(6 * u + v * 2.3)
      spine.push([x, y - h])
    }
    const back =
      i === layers
        ? fade(...left, ...right, [
            [0, 176],
            [0.23, 213],
            [0.46, 240],
            [0.66, 250],
            [0.88, 228],
            [1, 196],
          ])
        : fade(...left, ...right, [
            [0, 95 + tint],
            [0.09, 165],
            [0.27, 201],
            [0.4, 143],
            [0.58, 206],
            [0.76, 222],
            [0.91, 166],
            [1, 97],
          ])
    line([...spine, right, left], back)
    const edge = spine.map(([x, y]) => [x + 0.67, y + 0.48])
    line([...spine, ...edge.reverse()], paint(248))
    line(spine, paint(255), 0.43)
    line(
      [left, spine[0]],
      fade(...left, ...spine[0], [
        [0, 149],
        [0.45, 222],
        [1, 246],
      ]),
      0.84,
    )
    line([right, spine[steps]], paint(149), 0.5)
    if (i === layers) {
      for (let j = 1; j <= 16; j++) {
        const f = j / 17
        const yarn = spine.map(([x, y], k) => [x, y + (projection((k / steps) * 2 - 1, v)[1] - y) * f])
        line(yarn, 'rgba(255,255,255,.18)', 0.48)
      }
    }
  }
}

function orbit(ctx, t, dark) {
  const { fade, line, shadow } = pen(ctx, true, dark)
  const rot = -0.22 + t * 0.25
  const layers = 164
  const tilt = 0.43 + 0.06 * t
  shadow(153, 171, 138, 43, dark ? 0.6 : 0.16)
  shadow(153, 177, 112, 27, dark ? 0.55 : 0.24)
  const blades = Array.from({ length: layers }, (_, i) => {
    const theta = (2 * PI * i) / layers + rot
    const f = theta - rot
    const height = 55 + 18 * cos(2 * f + 1.7) + 8 * sin(3 * f + 0.7)
    const skew = 0.26 + 0.21 * cos(f)
    const proj = (r, p) => {
      const a = theta + skew * (p - 0.5)
      const radius = 39 + 59 * r + 8 * sin(f * 2.0 + p * 2)
      return [150 + radius * cos(a), 145 + radius * tilt * sin(a) - p * (height + 22 * r - 12)]
    }
    const ti = proj(0, 1),
      to = proj(1, 1),
      bo = proj(1, 0),
      bi = proj(0, 0)
    return { ti, to, bo, bi, depth: sin(theta), theta }
  }).sort((a, b) => a.depth - b.depth)
  for (const { ti, to, bo, bi, depth, theta } of blades) {
    const d = 49 * cos(theta * 2.3 - 0.8)
    const paper = fade(...ti, ...bo, [
      [0, 229],
      [0.18, 162 + d],
      [0.48, 118 + d],
      [0.76, 133],
      [1, 71],
    ])
    line([ti, to, bo, bi], paper)
    line(
      [ti, to],
      fade(...ti, ...to, [
        [0, 233],
        [0.25, 253],
        [0.56, 243],
        [1, 254],
      ]),
      1.05,
    )
    if (depth > -0.1)
      line(
        [to, bo],
        fade(...to, ...bo, [
          [0, 248],
          [0.35, 211 + d / 2],
          [0.84, 198 + d / 2],
          [1, 167],
        ]),
        1.23,
      )
    if (depth < 0.1)
      line(
        [ti, bi],
        fade(...ti, ...bi, [
          [0, 232],
          [0.54, 162],
          [1, 112],
        ]),
        0.96,
      )
  }
}

// 买卖方共用同一条收放的轮廓线。每张纸由沿法向倾转的截面构成。
const signPower = (v, p) => Math.sign(v) * Math.pow(Math.abs(v), p)
function crossSection(n, power) {
  return Array.from({ length: n + 1 }, (_, i) => {
    const a = (2 * PI * i) / n
    return [signPower(cos(a), power), signPower(sin(a), power)]
  })
}
function sweep(ctx, t, warm, dark) {
  const { line, fade, shadow, paint } = pen(ctx, warm, dark)
  const coords = crossSection(64, warm ? 0.44 : 0.75)
  const layers = 76
  const s = 0.47 + t * 0.14
  shadow(149, 168, 130, 41, dark ? 0.7 : 0.18, -0.03)
  shadow(166, 178, 99, 22, dark ? 0.55 : 0.22, -0.05)
  for (let i = 0; i <= layers; i++) {
    const u = i / layers
    const z = 2 * u - 1
    const a = warm ? u * 2.24 - 0.75 + t * 0.23 : 1.77 - u * 2.92 + t * 0.23
    const radius = warm ? 46 + 17 * bell(z - 0.02, 0.48) : 37 + 18 * z * z
    const cx = 150 + 197 * cos(s) * (u - 0.5)
    const cy = warm ? 111 + 25 * sin(u * PI * 2) - 14 * z : 119 - 26 * cos(u * PI * 2) + 8 * z
    const coords2 = coords.map(([p, q]) => {
      const x = radius * (p * cos(a) - q * sin(a))
      const y = radius * (q * cos(a) + p * sin(a))
      return [cx + sin(s) * x, cy + y + 0.2 * x]
    })
    const fill =
      i === layers
        ? fade(cx - 34, cy - 23, cx + 30, cy + 24, [
            [0, 153],
            [0.45, 205],
            [1, 252],
          ])
        : fade(cx - 28, cy - radius, cx + 35, cy + radius, [
            [0, 237],
            [0.23, 132],
            [0.4, 186],
            [0.57, 144],
            [0.83, 104],
            [1, 87],
          ])
    line(coords2, fill)
    line(coords2, paint(i === layers ? 215 : 249), 1.13)
    if (i === layers) {
      for (let j = 1; j < 21; j++)
        line(
          coords2.map(([x, y]) => [cx + ((x - cx) * j) / 21, cy + ((y - cy) * j) / 21]),
          'rgba(255,255,255,.23)',
          0.36,
        )
    }
  }
}

// 横向层片既能生成一组递增台阶，也能生成两种转角不同的纸塔。
function stack(ctx, t, warm, dark, market = false) {
  const { line, fade, shadow, paint } = pen(ctx, warm, dark)
  const coords = crossSection(76, market ? 0.19 : warm ? 0.74 : 0.31)
  const tilt = 0.4 + t * 0.055
  const layers = 43
  shadow(150, 172, 136, 47, dark ? 0.75 : 0.2, market ? -0.12 : 0.03)
  shadow(149, 176, 103, 38, dark ? 0.65 : 0.23, market ? -0.1 : 0)
  const blocks = market
    ? [
        [224, 152, 25, 43, 119],
        [174, 162, 25, 43, 93],
        [124, 172, 25, 43, 68],
        [74, 182, 25, 43, 42],
      ]
    : [[150, 169, 75, 73, 108]]
  for (const [x0, y0, w, d, h] of blocks) {
    const n = Math.ceil((layers * h) / 115)
    for (let i = 0; i <= n; i++) {
      const f = i / n
      const waist = market ? 1 : warm ? 1 + 0.21 * cos(f * PI * 5) - 0.1 * f : 1 - 0.21 * sin(f * PI)
      const a = market ? -0.55 + t * 0.11 : warm ? 0.45 + f * 2.08 + t * 0.3 : -0.42 - 1.74 * f + t * 0.25
      const cx = x0 + (warm ? 10 * sin(f * PI * 2) : 0)
      const cy = y0 - f * h
      const points = coords.map(([p, q]) => {
        const r = waist * (warm ? 1 + 0.13 * cos(3 * Math.atan2(p, q)) : 1)
        const dx = r * w * p,
          dy = r * d * q
        return [cx + cos(a) * dx - sin(a) * dy, cy + tilt * (sin(a) * dx + cos(a) * dy)]
      })
      const width = market ? 44 : w
      const fill =
        i === n
          ? fade(cx - width, cy - 12, cx + width, cy + 21, [
              [0, 204],
              [0.45, 236],
              [0.8, 248],
              [1, 201],
            ])
          : fade(cx - width, cy, cx + width, cy, [
              [0, 104],
              [0.16, 176],
              [0.31, 106],
              [0.56, 226],
              [0.78, 159],
              [1, 97],
            ])
      line(points, fill)
      line(points, paint(i === n ? 245 : 251), 1.04)
      if (i === n)
        for (let j = 1; j < 22; j++) {
          line(
            points.map(([x, y]) => [cx + ((x - cx) * j) / 22, cy + ((y - cy) * j) / 22]),
            'rgba(255,255,255,.36)',
            0.48,
          )
        }
    }
  }
}

// 二级市场用一圈倾斜的闭合截面，保持内侧和外侧的透视关系。
function wreath(ctx, t, warm, dark) {
  const { line, fade, shadow, paint } = pen(ctx, warm, dark)
  shadow(150, 175, 137, 40, dark ? 0.7 : 0.15, -0.09)
  shadow(150, 174, 101, 29, dark ? 0.61 : 0.21, -0.1)
  const coords = crossSection(56, 0.37)
  const layers = 152
  const tilt = 0.67 + t * 0.04
  const core = []
  const tail = []
  const plates = Array.from({ length: layers }, (_, i) => {
    const u = (2 * PI * i) / layers
    const theta = u + t * 0.32
    const a = u * 1.5 + 0.42
    const distance = 76 + 8 * sin(2 * u - 0.44)
    const cx = 150 + distance * cos(theta)
    const cy = 111 + distance * tilt * sin(theta) - 15 * cos(theta)
    const path = coords.map(([p, q]) => {
      const dx = 28 * (p * cos(a) - q * sin(a))
      const dy = 28 * (q * cos(a) + p * sin(a))
      return [cx + cos(theta) * dx, cy + dy + sin(theta) * dx * tilt]
    })
    const nx = cos(theta),
      ny = sin(theta)
    const reach = Math.max(...path.map(([x, y]) => (x - cx) * nx + (y - cy) * ny)) * (0.72 + 0.24 * ny ** 6)
    core.push([cx + reach * nx, cy + reach * ny])
    tail.push([cx - reach * nx, cy - reach * ny])
    return { path, cx, cy, theta, depth: distance * sin(theta) }
  }).sort((a, b) => a.depth - b.depth)
  line(
    [...core, core[0], tail[0], ...tail.reverse()],
    fade(145, 20, 145, 200, [
      [0, 119],
      [0.37, 82],
      [0.55, 132],
      [0.68, 204],
      [1, 132],
    ]),
  )
  for (const { path, cx, cy, theta } of plates) {
    const d = 28 * cos(2 * theta)
    line(
      path,
      fade(cx - 25, cy - 39, cx + 31, cy + 39, [
        [0, 226 + d],
        [0.33, 136],
        [0.48, 176],
        [0.8, 93 + d],
        [1, 77],
      ]),
    )
    line(path, paint(249), 0.73 + 0.34 * Math.sqrt(Math.abs(cos(theta))))
  }
}
function renderSculpture(ctx, t, variant, dark, warm) {
  if (variant === 1) sweep(ctx, t, warm, dark)
  else if (variant === 2 && warm) wreath(ctx, t, warm, dark)
  else if (variant === 2 || variant === 3) stack(ctx, t, warm, dark, variant === 2)
  else (warm ? orbit : landscape)(ctx, t, dark)
}

const plates = new Map()
let palette = null
function mount(canvas) {
  const type = Number(canvas.dataset.folio)
  const variant = Number(canvas.dataset.phase) || 0
  const dark = document.documentElement.dataset.theme === 'night'
  if (palette !== dark) {
    plates.clear()
    palette = dark
  }
  const key = [type, variant].join('/')
  const res = 2.5
  const width = W * res,
    height = Math.round(H * res)
  const render = (target, t) => {
    const ctx = target.getContext('2d')
    ctx.setTransform(res, 0, 0, res, 0, 0)
    ctx.clearRect(0, 0, W, H)
    ctx.lineJoin = 'round'
    renderSculpture(ctx, t, variant, dark, Boolean(type))
  }
  canvas.width = width
  canvas.height = height
  if (!plates.has(key)) {
    const base = document.createElement('canvas')
    base.width = width
    base.height = height
    render(base, 0)
    if (plates.size >= 8) plates.delete(plates.keys().next().value)
    plates.set(key, base)
  }
  canvas.getContext('2d').drawImage(plates.get(key), 0, 0)
  const holder = canvas.parentElement
  const reduced = matchMedia('(prefers-reduced-motion: reduce)')
  const quiet = () => document.documentElement.dataset.motion === 'off' || reduced.matches
  let t = 0,
    goal = 0,
    job = 0
  function shift() {
    const end = holder.matches(':hover, :focus-within') ? 1 : 0
    if (goal === end || quiet()) return
    goal = end
    cancelAnimationFrame(job)
    const start = performance.now()
    const from = t
    let last = 0,
      cadence = 15
    const update = (now) => {
      if (!canvas.isConnected || document.hidden || quiet()) return
      const u = Math.min(1, Math.max(0, (now - start) / 540))
      if (u === 1 || now - last >= cadence) {
        last = now
        t = from + (goal - from) * u * u * (3 - 2 * u)
        const stamp = performance.now()
        render(canvas, t)
        cadence = performance.now() - stamp < 9 ? 15 : 30
      }
      if (u !== 1) job = requestAnimationFrame(update)
    }
    job = requestAnimationFrame(update)
  }
  for (const ev of ['pointerenter', 'pointerleave', 'focusin', 'focusout']) holder.addEventListener(ev, shift)
}
export function mountSculptures(root) {
  for (const canvas of root.querySelectorAll('canvas[data-folio]')) {
    // 桌面组件禁用图形上下文时，保留所有分类和可点击的数据。
    if (!canvas.getContext('2d')) {
      canvas.hidden = true
      continue
    }
    mount(canvas)
  }
}
