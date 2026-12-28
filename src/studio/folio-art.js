// Original procedural paper glider. All dimensions are in a 520 × 220 design space.
// X is forward along the centre fold, Y crosses the sheet, Z is height.
const { sin, cos, min, max, PI } = Math
const deg = PI / 180
const mounts = new WeakMap()
const scenes = [
  // camera azimuth, elevation, dihedral bank, nose pitch, wind phase
  [40, 30, -1, 7, 0],
  [35, 34, 2, 5, 0.57],
  [42, 31, -3, 3, 1.13],
  [36, 33, 1, 8, 1.66],
]

function pose(t, scene) {
  const [az, el, roll, pitch] = scene
  const lift = sin(t * 0.82)
  const yaw = deg * (az + 1.6 * sin(t * 0.57))
  const elev = deg * (el - 0.7 * lift)
  const bank = deg * (roll + 2.35 * sin(t * 0.72))
  const tilt = deg * (pitch + 1.45 * sin(t * 0.82 + 0.22))
  const cx = 276 + 3.9 * sin(t * 0.47),
    cy = 97 - 4.4 * lift
  const c1 = cos(yaw),
    s1 = sin(yaw),
    c2 = cos(elev),
    s2 = sin(elev)
  const c3 = cos(bank),
    s3 = sin(bank),
    c4 = cos(tilt),
    s4 = sin(tilt)
  return (forward, side, height) => {
    const v = side * c3 - height * s3
    const h = side * s3 + height * c3
    const u = (forward - 76) * c4 - h * s4
    const w = (forward - 76) * s4 + h * c4
    const depth = v * c1 - u * s1
    const f = 1120 / (1120 - depth * c2 - w * s2)
    return [cx + (u * c1 + v * s1) * f, cy + (depth * s2 - w * c2) * f]
  }
}

function between(a, b, t) {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
}

function shade(ctx, a, b, colors) {
  const fill = ctx.createLinearGradient(...a, ...b)
  colors.forEach((color, i) => {
    if (typeof color === 'string') fill.addColorStop(i / (colors.length - 1), color)
    else fill.addColorStop(color[0], color[1])
  })
  return fill
}

function area(ctx, points, fill) {
  ctx.beginPath()
  ctx.moveTo(...points[0])
  for (let i = 1; i < points.length; i++) ctx.lineTo(...points[i])
  ctx.closePath()
  ctx.fillStyle = fill
  ctx.fill()
}

function edge(ctx, a, b, color, thickness = 0.55) {
  ctx.beginPath()
  ctx.moveTo(...a)
  ctx.lineTo(...b)
  ctx.lineWidth = thickness
  ctx.strokeStyle = color
  ctx.stroke()
}

function glow(ctx, x, y, w, h, colors, angle = 0) {
  ctx.save()
  ctx.translate(x, y)
  ctx.rotate(angle)
  ctx.scale(w, h)
  const gradient = ctx.createRadialGradient(0, 0, 0, 0, 0, 1)
  colors.forEach((c, i) => gradient.addColorStop(i / (colors.length - 1), c))
  ctx.fillStyle = gradient
  ctx.fillRect(-1, -1, 2, 2)
  ctx.restore()
}

// A seeded, tiled fibre texture. The fibres stay fixed to their own facet as the sheet banks.
function paper(ctx) {
  const tile = document.createElement('canvas')
  tile.width = 256
  tile.height = 128
  const brush = tile.getContext('2d')
  if (!brush) return null
  const pixels = brush.createImageData(tile.width, tile.height)
  const data = pixels.data
  let seed = 744781
  function next() {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
    return seed / 4294967296
  }
  for (let i = 0; i < data.length; i += 4) {
    const value = (next() + next() + next()) / 3
    const color = value < 0.5 ? 26 : 255
    data[i] = data[i + 1] = data[i + 2] = color
    data[i + 3] = Math.round(32 * Math.abs(value - 0.5))
  }
  brush.putImageData(pixels, 0, 0)
  for (let i = 0; i < 900; i++) {
    const x = next() * tile.width,
      y = next() * tile.height
    edge(
      brush,
      [x, y],
      [x + next() * 7, y + (next() - 0.5) * 3],
      i % 2 ? '#ffffff1a' : '#2c4d7709',
      next() * 0.7,
    )
  }
  return ctx.createPattern(tile, 'repeat')
}

function texture(ctx, fibre, a, b, nose) {
  if (!fibre) return
  fibre.setTransform(
    new DOMMatrix([
      (nose[0] - a[0]) / 360,
      (nose[1] - a[1]) / 360,
      (b[0] - a[0]) / 114,
      (b[1] - a[1]) / 114,
      a[0],
      a[1],
    ]),
  )
  area(ctx, [a, b, nose], fibre)
}

function glider(ctx, t, scene, night, fibre) {
  const p = pose(t, scene)
  const tip = p(235, 0, 0)
  const far = p(19, -116, 3.5),
    left = p(0, -13, 0)
  const keel = p(0, 0, -41.5),
    right = p(0, 13, 0),
    near = p(19, 116, 3.5)
  const lip = p(0, -10, -3.8),
    inner = p(0, 10, -3.8)
  const deep = p(2, 0.5, -38)
  const down = ([x, y], n = 1.25) => [x, y + n]
  const glint = sin(t * 0.76)
  const bright = night ? '#ffffffc4' : '#ffffffff'
  const rim = night ? '#d9eefccc' : '#455b7f7c'

  // Physical edge thickness and the two faces inside the central valley.
  area(ctx, [far, down(far), down(left), down(keel), down(right), down(near), tip], '#547196')
  area(
    ctx,
    [far, down(far), down(left), left],
    shade(ctx, far, left, ['#8fa4bc', '#556986', '#c7d5e4', '#5a718f']),
  )
  area(ctx, [left, keel, right, tip], shade(ctx, left, keel, ['#192740', '#495d77', '#19263f', '#7589a3']))
  area(ctx, [keel, right, tip], shade(ctx, keel, inner, ['#34455d', '#7893af', '#35465e', '#15233a']))
  area(ctx, [deep, right, tip], shade(ctx, deep, right, ['#778eac', '#293850', '#131e30']))
  area(
    ctx,
    [left, down(keel), tip],
    shade(ctx, left, down(keel), ['#142540', '#546987', '#93a7c2', '#486182']),
  )
  area(ctx, [lip, keel, tip], shade(ctx, keel, tip, ['#51637c', '#172c43', '#70869e', '#bdd3ed']))
  area(ctx, [lip, deep, tip], shade(ctx, lip, deep, ['#294061', '#8196b1', '#c9d7ea']))
  // Highlight on the rolled edge catches a different part of the sky.
  area(
    ctx,
    [lip, deep, tip],
    shade(ctx, lip, tip, [
      [0, '#d8e6f81d'],
      [0.09, '#d8e2ed22'],
      [0.24 + 0.04 * glint, '#26405a3e'],
      [0.44, '#10243b30'],
      [0.65, '#95b1d376'],
      [0.92, '#7196c293'],
      [1, '#ffffffbb'],
    ]),
  )
  area(
    ctx,
    [deep, between(deep, lip, 0.19), tip],
    shade(ctx, keel, tip, [
      [0, '#58678236'],
      [0.2, '#172a4433'],
      [0.8, '#abcaf52a'],
      [1, '#e4f3fc14'],
    ]),
  )
  area(
    ctx,
    [left, lip, tip],
    shade(ctx, left, tip, [
      [0, '#1a233b4f'],
      [0.24, '#1326402e'],
      [0.86, '#29436b56'],
      [1, '#b9c8ddcc'],
    ]),
  )
  edge(ctx, keel, tip, shade(ctx, keel, tip, ['#cedef9', '#fff', '#fff0']), 0.7)
  edge(ctx, left, keel, '#7088ab', 0.65)
  edge(ctx, lip, deep, '#eaf4ff', 0.6)
  edge(ctx, between(inner, tip, 0.035), tip, '#182e49', 0.88)
  edge(ctx, lip, tip, shade(ctx, lip, tip, ['#2c476725', '#deeaff37', '#b1c9de42']), 0.42)

  // Back wing. Light travels along the grain and drops toward the fold.
  const crease = between(left, tip, 0.03)
  area(
    ctx,
    [far, left, tip],
    shade(ctx, far, crease, [
      [0, '#c4d2e0'],
      [0.21, '#f8fbff'],
      [0.38, '#eff3fa'],
      [0.66, '#ced8e6'],
      [0.95, '#849cb9'],
      [1, '#647c9c'],
    ]),
  )
  area(
    ctx,
    [far, left, tip],
    shade(ctx, left, tip, [
      [0, '#6b8aba2a'],
      [0.22 + 0.06 * glint, '#fafcff2b'],
      [0.55, '#e8f2ffcf'],
      [0.85, '#d9e5f1d1'],
      [1, '#f5f8faed'],
    ]),
  )
  area(
    ctx,
    [between(far, left, 0.044), far, tip],
    shade(ctx, far, tip, ['#ffffffec', '#dae7f85c', '#fffffff4']),
  )
  area(ctx, [between(far, left, 0.94), left, tip], shade(ctx, left, tip, ['#354a6c68', '#fff5', '#89a0c4b8']))
  const reflected = between(far, tip, 0.6 + 0.03 * glint)
  const side = between(left, tip, 0.49 + 0.06 * glint)
  area(
    ctx,
    [far, left, tip],
    shade(ctx, left, reflected, [
      [0, '#657fa619'],
      [0.15, '#c5d6f012'],
      [0.42, '#ffffffab'],
      [0.62, '#ffffffc0'],
      [0.86, '#aac2e229'],
      [1, '#9ab0d628'],
    ]),
  )
  area(
    ctx,
    [left, between(far, tip, 0.43), tip],
    shade(ctx, left, side, [
      [0, '#18366227'],
      [0.5, '#7e9ab61c'],
      [1, '#f9fbffd2'],
    ]),
  )
  area(
    ctx,
    [far, between(far, left, 0.16), tip],
    shade(ctx, far, tip, [
      [0, '#f7faff30'],
      [0.16, '#ebf3ff1a'],
      [0.52, '#a6c3d52c'],
      [0.86, '#f2f9ff1e'],
      [1, '#e6f1ff6a'],
    ]),
  )
  texture(ctx, fibre, left, far, tip)
  edge(ctx, far, tip, shade(ctx, far, tip, [rim, '#8b97a87c', '#57719791', rim]), 0.65)
  edge(ctx, far, left, bright, 0.58)
  edge(ctx, left, tip, '#243857bc', 0.65)
  edge(ctx, between(left, far, 0.017), tip, '#eaf2ffcc', 0.7)

  // Near wing. A cool reflected horizon is visible on the long bevel.
  area(
    ctx,
    [right, down(right), down(near), near],
    shade(ctx, right, near, ['#374661', '#93a7c0', '#5b708c', '#69829e']),
  )
  area(ctx, [near, down(near), tip], shade(ctx, near, tip, ['#4a668b', '#bbcddd', '#3f587a']))
  area(
    ctx,
    [right, near, tip],
    shade(ctx, right, near, [
      [0, '#bbcde4'],
      [0.07, '#fdfefe'],
      [0.22, '#f2f6fc'],
      [0.6, '#dee7f1'],
      [0.83, '#b2c4d8'],
      [1, '#6784a6'],
    ]),
  )
  area(
    ctx,
    [right, near, tip],
    shade(ctx, near, tip, [
      [0, '#6486b464'],
      [0.12, '#cadcf04a'],
      [0.4 + 0.08 * glint, '#fff9'],
      [0.74, '#f9faffc0'],
      [1, '#f9fbffff'],
    ]),
  )
  area(
    ctx,
    [right, between(right, near, 0.07), tip],
    shade(ctx, right, tip, ['#667fa158', '#fbfdff70', '#fff3']),
  )
  area(
    ctx,
    [near, between(near, right, 0.063), tip],
    shade(ctx, near, tip, ['#3b527780', '#a3b5c875', '#ffffffec']),
  )
  area(
    ctx,
    [right, near, tip],
    shade(ctx, near, between(right, tip, 0.38 + 0.06 * glint), [
      [0, '#35476147'],
      [0.16, '#6375994a'],
      [0.35, '#a1bfd84d'],
      [0.57, '#d4e5f622'],
      [0.8, '#ffffffd4'],
      [1, '#ffffffab'],
    ]),
  )
  area(
    ctx,
    [right, between(near, tip, 0.33), tip],
    shade(ctx, right, tip, [
      [0, '#e8f6ff35'],
      [0.68, '#f9fdff12'],
      [1, '#718cb15c'],
    ]),
  )
  texture(ctx, fibre, right, near, tip)
  edge(ctx, right, near, bright, 0.72)
  edge(
    ctx,
    between(right, tip, 0.043),
    between(near, tip, 0.045),
    shade(ctx, right, near, ['#fff0', '#ffffff4a', '#fff3', '#fff0']),
    0.4,
  )
  edge(ctx, right, tip, '#fafcff', 1.15)
  edge(ctx, near, tip, rim, 0.68)
  edge(
    ctx,
    between(near, right, 0.018),
    tip,
    shade(ctx, near, tip, ['#fff1', '#fefefe', '#fff1', '#fff1']),
    0.66,
  )
  edge(ctx, between(near, right, 0.014), tip, '#f2f9ffcd', 0.67)
  edge(ctx, between(right, near, 0.032), tip, '#fff8', 0.6)
}

// Each row is a streamline on a curved surface. Reusing the geometry keeps the
// thousands of round dashes moving without maintaining a per-particle DOM.
function wind(ctx, scene, night, width) {
  const phase = scene[4]
  const rows = []
  const ink = night ? '177,210,246' : '76,114,158'
  const fade = (strength) => {
    const g = ctx.createLinearGradient(260 - width / 2, 0, 260 + width / 2, 0)
    for (const [at, a] of [
      [0, 0],
      [0.04, 0],
      [0.09, 0.095],
      [0.16, 0.45],
      [0.25, 0.91],
      [0.34, 1],
      [0.56, 0.72],
      [0.72, 0.75],
      [0.79, 0.54],
      [0.88, 0.19],
      [0.95, 0.015],
      [1, 0],
    ]) {
      g.addColorStop(at, `rgba(${ink},${strength * a})`)
    }
    return g
  }
  for (let j = 0; j < 26; j++) {
    const v = j / 25
    const path = new Path2D()
    for (let i = 0; i <= 110; i++) {
      const u = i / 110
      const x = 260 + width * (u - 0.5)
      const w = (x - 260) / (374 + 0.28 * width) + 0.5
      const mid =
        147 + 24 * sin(2 * PI * (w * 1.29 + 0.288) + phase * 0.18) - 58 * (w - 0.5) ** 2 + 5 * sin(w * 13)
      const spread = 46 + 24 * cos(2 * PI * (w * 1.5 - 0.2) + phase * 0.4)
      const y = mid + (v - 0.5) * spread + sin(v * PI) * min(4.6, spread * 0.18) * cos(w * 9 + 0.3 * phase)
      if (i === 0) path.moveTo(x, y)
      else path.lineTo(x, y)
    }
    const a = (0.075 + 0.46 * v * v) * (1 - 0.78 * Math.pow(v, 14))
    rows.push({
      path,
      fill: fade(a * (night ? 0.88 : 1)),
      size: 0.76 + 0.84 * v,
      step: 4.37 + 0.38 * v,
      speed: 8 + 3 * v,
      offset: 3.75 * j,
    })
    if (j % 5 === 1 || j === 0) rows.push({ path, fill: fade(0.15 - 0.07 * v), size: 0.41, step: 0 })
  }
  return rows
}

function paint(ctx, time, s, rows, width, height, night, fibre) {
  ctx.clearRect(260 - width / 2 - 1, 110 - height / 2 - 1, width + 2, height + 2)
  const t = time
  const shadow = sin(t * 0.82)
  const center = 261 + 3 * sin(t * 0.47)
  glow(
    ctx,
    272,
    131,
    193,
    84,
    night ? ['#6f9bd035', '#5274b122', '#4658ad00'] : ['#d5e8ffaf', '#e3efff66', '#f4f7ff00'],
    -0.053,
  )
  glow(
    ctx,
    center,
    176,
    133 + 3 * shadow,
    24,
    night ? ['#03080fb9', '#0712216a', '#090f1e00'] : ['#58749933', '#738fb81c', '#7f99c000'],
    -0.032,
  )
  glow(
    ctx,
    center - 14,
    179,
    79 + 4 * shadow,
    8,
    night ? ['#080c15b8', '#0a142d49', '#0000'] : ['#55729d30', '#91a6c81f', '#678cb000'],
    -0.031,
  )
  // Narrow reflected band on the floor beneath the nearest wing.
  const near = pose(t, s)(19, 116, 3.5)
  const y = 184 + (177 - near[1]) * 0.19
  glow(
    ctx,
    near[0] - 11,
    y,
    56,
    6.4,
    night ? ['#8aabc22e', '#5271960c', '#668cbe00'] : ['#5780b32a', '#89a6cc18', '#a5b7cc00'],
    0.09,
  )
  glow(
    ctx,
    near[0] - 11,
    y + 1.5,
    91,
    12.8,
    night ? ['#8aadc517', '#688ab609', '#6b8dbb00'] : ['#8eafdc1e', '#7696c319', '#98b4d600'],
    0.038,
  )
  ctx.lineCap = 'round'
  for (const r of rows) {
    if (r.step) {
      ctx.setLineDash([0.025, r.step])
      ctx.lineDashOffset = t * r.speed + r.offset
    } else ctx.setLineDash([])
    ctx.lineWidth = r.size
    ctx.strokeStyle = r.fill
    ctx.stroke(r.path)
  }
  ctx.setLineDash([])
  // Wake narrows in perspective as it approaches the two tail folds.
  const p = pose(t, s)
  const start = 260 - width / 2
  for (let j = 0; j < 9; j++) {
    const v = j / 8
    const tail = p(0, -13 + 26 * v, 1)
    const path = new Path2D()
    const a = j === 0 || j === 8 ? 0.43 : 0.18
    const wash = ctx.createLinearGradient(start, 0, tail[0], 0)
    wash.addColorStop(0.125, '#8ba9c700')
    wash.addColorStop(0.27, '#8ba9c715')
    wash.addColorStop(0.65, `rgba(111,156,203,${a})`)
    wash.addColorStop(0.995, '#bad6f14d')
    path.moveTo(start, 70 + 104 * v + 6 * sin(s[4] + 0.5 * t))
    path.bezierCurveTo(51, 106 + 59 * v, 143, 142 + 30 * v, ...tail)
    ctx.strokeStyle = wash
    ctx.lineWidth = 0.5 + 0.46 * v
    ctx.stroke(path)
  }
  glider(ctx, t, s, night, fibre)
}

/**
 * Mount in a dedicated container with a CSS width and height. Calling again
 * on the same element is harmless. Removing it or invoking the returned
 * disposer releases all observers and stops the frame loop.
 */
export function mountFolio(root) {
  if (!root) return () => {}
  const previous = mounts.get(root)
  if (previous?.canvas.parentNode === root) return previous.dispose
  previous?.dispose()
  const canvas = document.createElement('canvas')
  canvas.setAttribute('aria-hidden', 'true')
  canvas.style.cssText = 'display:block;width:100%;height:100%;pointer-events:none'
  const ctx = canvas.getContext('2d', { alpha: true })
  if (!ctx) return () => {}
  root.replaceChildren(canvas)
  const doc = document.documentElement
  const reduced = matchMedia('(prefers-reduced-motion: reduce)')
  const fibre = paper(ctx)
  const sceneNow = () => scenes[Number(root.closest('[data-scene]')?.dataset.scene)] || scenes[0]
  const staticMode = () => reduced.matches || doc.dataset.motion === 'off'
  const isAttached = () => root.isConnected && canvas.parentNode === root
  const shown = () => visible && !document.hidden
  let width = 0,
    height = 0,
    rows = [],
    night = false,
    theme = 'solar'
  let current = sceneNow(),
    origin = current,
    target = current,
    progress = 1
  let time = 0,
    last = 0,
    fid = 0,
    visible = true,
    done = false
  let w = 0,
    h = 0,
    dpr = 0,
    still = staticMode()
  const density = () => min(2.25, max(1.5, window.devicePixelRatio || 1), 1850 / w, 950 / h)
  const draw = () => paint(ctx, time, current, rows, width, height, night, fibre)
  function advance(dt) {
    time += dt
    if (progress >= 1) return
    progress = min(1, progress + dt / 0.61)
    const u = (1 - cos(PI * progress)) / 2
    current = origin.map((v, i) => v + (target[i] - v) * u)
    // Brief bank into the new heading, then settle without overshoot.
    current[2] += sin(u * PI) * (target[0] - origin[0]) * 0.22
    if (progress === 1) current = target
    rows = wind(ctx, current, night, width)
  }
  function frame(now) {
    fid = 0
    if (done || !shown() || still || !width || !height) return
    if (now - last >= 1000 / 30 - 1) {
      if (last) advance(min(0.08, (now - last) / 1000))
      last = now
      draw()
    }
    fid = requestAnimationFrame(frame)
  }
  function restart() {
    if (done || !isAttached()) return dispose()
    cancelAnimationFrame(fid)
    fid = last = 0
    if (!shown()) return
    w = root.clientWidth
    h = root.clientHeight
    if (!w || !h) {
      width = height = 0
      return
    }
    const scale = min(w / 423, h / 220)
    dpr = density()
    const cw = max(1, Math.round(w * dpr)),
      ch = max(1, Math.round(h * dpr))
    if (canvas.width !== cw) canvas.width = cw
    if (canvas.height !== ch) canvas.height = ch
    width = w / scale
    height = h / scale
    ctx.setTransform(cw / width, 0, 0, ch / height, cw / 2 - (260 * cw) / width, ch / 2 - (110 * ch) / height)
    theme = doc.dataset.theme
    night = theme === 'night'
    canvas.style.filter = theme === 'paper' ? 'hue-rotate(-45deg) saturate(.54)' : 'none'
    still = staticMode()
    if (still) {
      time = 0
      current = target = sceneNow()
      progress = 1
    } else if (target !== sceneNow()) {
      origin = current
      target = sceneNow()
      progress = 0
    }
    rows = wind(ctx, current, night, width)
    draw()
    if (!still) fid = requestAnimationFrame(frame)
  }
  function resized() {
    if (root.clientWidth !== w || root.clientHeight !== h || (w && h && density() !== dpr)) restart()
  }
  function preferenceChanged() {
    if (staticMode() !== still) restart()
  }
  const resize = new ResizeObserver(resized)
  // A refresh moves the old canvas inside a new header. Observe the nearest
  // live scene after the DOM update, without retaining the discarded header.
  const mutations = new MutationObserver(() => {
    if (!isAttached()) return dispose()
    if (staticMode() !== still || doc.dataset.theme !== theme || sceneNow() !== target) restart()
  })
  const intersection = new IntersectionObserver(([entry]) => {
    if (entry.isIntersecting !== visible) {
      visible = entry.isIntersecting
      restart()
    }
  })
  function dispose() {
    if (done) return
    done = true
    cancelAnimationFrame(fid)
    resize.disconnect()
    mutations.disconnect()
    intersection.disconnect()
    document.removeEventListener('visibilitychange', restart)
    reduced.removeEventListener('change', preferenceChanged)
    window.removeEventListener('resize', resized)
    mounts.delete(root)
    canvas.remove()
  }
  resize.observe(root)
  intersection.observe(root)
  mutations.observe(doc, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['data-motion', 'data-theme', 'data-scene'],
  })
  document.addEventListener('visibilitychange', restart)
  reduced.addEventListener('change', preferenceChanged)
  window.addEventListener('resize', resized)
  mounts.set(root, { canvas, dispose })
  restart()
  return dispose
}

// 主题预览使用与首页相同的纸纹、投影和粒子，只绘制静帧，避免在设置页运行后台帧循环。
const stills = new Map()
class FolioStill extends HTMLElement {
  connectedCallback() {
    const theme = this.dataset.material || 'solar'
    const night = theme === 'night'
    const index = Number(this.dataset.index) || 0
    const s = scenes[index] || scenes[0]
    const key = theme + '/' + index
    if (!stills.has(key)) {
      const orig = document.createElement('canvas')
      orig.width = 780
      orig.height = 330
      const ctx = orig.getContext('2d'),
        material = paper(ctx)
      ctx.scale(1.5, 1.5)
      paint(ctx, 0, s, wind(ctx, s, night, 520), 520, 220, night, material)
      stills.set(key, orig)
    }
    const img = stills.get(key)
    const copy = img.cloneNode()
    copy.getContext('2d').drawImage(img, 0, 0)
    if (theme === 'paper') copy.style.filter = 'hue-rotate(-45deg) saturate(.54)'
    this.setAttribute('aria-hidden', 'true')
    this.replaceChildren(copy)
  }
}
customElements.define('folio-still', FolioStill)
