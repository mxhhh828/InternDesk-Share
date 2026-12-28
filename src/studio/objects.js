/*
 * <desk-object kind="source"></desk-object> · self-contained desktop miniatures.
 * All assets are generated locally. Layers are painted once at their target DPI.
 * Motion is finite, compositor-only, and never attached to a page-wide repaint loop.
 */
const W = 300,
  H = 200
const tau = Math.PI * 2
const radians = (angle) => (Math.PI * angle) / 180
const steel = ['#657991', '#f4faff', '#bbcadb', '#8396ae', '#dceaf9', '#f9fbff', '#8298b4', '#41536d']
const nickel = ['#a0adc4', '#f9fcff', '#687a93', '#bfcbd9', '#ffffff', '#8799b0', '#53647b', '#e6eff8', '#a0adc4']
const edge = '#677d9c89'
const pearl = ['#fff', '#f9fcff', '#e0e9f6', '#b6c7de']
const blue = ['#f1f8ff', '#c6d9f1', '#95b1d5', '#6283af']
const slate = ['#748dad', '#415f83', '#263f60', '#142840']
const white = '#ffffff'
const ink = '#263e5e'
const face = (path) => (typeof path === 'string' ? new Path2D(path) : path)
function rect(x, y, w, h, r = 0) {
  const a = new Path2D()
  a.roundRect(x, y, w, h, r)
  return a
}
function oval(x, y, r, ry = r) {
  const a = new Path2D()
  a.ellipse(x, y, r, ry, 0, 0, tau)
  return a
}
function arc(c, x, y, r, start, end, color, width = 1) {
  const p = new Path2D()
  p.arc(x, y, r, radians(start), radians(end))
  stroke(c, p, color, width)
}
function ramp(g, colors) {
  colors.forEach((stop, i) => {
    if (Array.isArray(stop)) g.addColorStop(...stop)
    else g.addColorStop(i / (colors.length - 1), stop)
  })
  return g
}
const grad = (c, x, y, u, v, colors) => ramp(c.createLinearGradient(x, y, u, v), colors)
const conic = (c, x, y, colors = nickel, rot = -1.35) => ramp(c.createConicGradient(rot, x, y), colors)
const glow = (c, x, y, r, colors) => ramp(c.createRadialGradient(x, y, 0, x, y, r), colors)
function fill(c, path, paint, border, width = 0.72) {
  const p = face(path)
  c.fillStyle = paint
  c.fill(p)
  if (border) stroke(c, p, border, width)
}
function stroke(c, path, paint, width = 1) {
  c.lineWidth = width
  c.strokeStyle = paint
  c.stroke(face(path))
}
function line(c, x, y, u, v, paint, width = 1) {
  c.beginPath()
  c.moveTo(x, y)
  c.lineTo(u, v)
  c.lineWidth = width
  c.strokeStyle = paint
  c.stroke()
}
function local(c, draw) {
  c.save()
  draw()
  c.restore()
}
function place(c, x, y, angle, draw) {
  local(c, () => {
    c.translate(x, y)
    c.rotate(radians(angle))
    draw()
  })
}
function inside(c, path, draw) {
  local(c, () => {
    c.clip(face(path))
    draw()
  })
}
function cast(c, path, paint, dy = 4, blur = 7, alpha = '#172e5045', dx = 1) {
  const ratio = c.canvas.width / W
  local(c, () => {
    c.shadowColor = alpha
    c.shadowOffsetX = dx * ratio
    c.shadowOffsetY = dy * ratio
    c.shadowBlur = blur * ratio
    fill(c, path, paint)
  })
}
function haze(c, x, y, rx, ry, color = '#17335557', tilt = 0) {
  place(c, x, y, tilt, () => {
    c.scale(rx, ry)
    fill(c, oval(0, 0, 1), glow(c, 0, 0, 1, [color, color.slice(0, 7) + '00']))
  })
}
function ground(c, night, x = 153, y = 177, rx = 117, ry = 17, angle = -3) {
  haze(c, x + 3, y, rx, ry, night ? '#000000ba' : '#243d5d45', angle)
  haze(c, x, y - 1, rx * 0.68, ry * 0.52, night ? '#000000a0' : '#172f5148', angle)
}

// A single tiled swatch of long and short fibres, generated once, shared by every sheet.
let grain
const offscreen = typeof OffscreenCanvas === 'function'
function bitmap(w, h) {
  if (offscreen) return new OffscreenCanvas(w, h)
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  return canvas
}
function fibres() {
  if (grain) return grain
  grain = bitmap(168, 168)
  const c = grain.getContext('2d')
  let state = 201978
  const random = () => (state = (Math.imul(1664525, state) + 1013904223) >>> 0) / 4294967296
  const image = c.createImageData(168, 168)
  const pixels = image.data
  for (let j = 0; j < pixels.length; j += 4) {
    const n = random()
    pixels[j] = n < 0.28 ? 35 : 255
    pixels[j + 1] = n < 0.28 ? 53 : 255
    pixels[j + 2] = n < 0.28 ? 87 : 255
    pixels[j + 3] = n < 0.17 ? 19 : n < 0.28 ? 8 : n > 0.58 ? 66 : 0
  }
  c.putImageData(image, 0, 0)
  const strands = [new Path2D(), new Path2D()]
  for (let i = 0; i < 2350; i++) {
    const x = random() * 168,
      y = random() * 168
    const a = tau * random(),
      len = 0.8 + random() ** 3 * 6.5
    const strand = strands[i % 2]
    strand.moveTo(x, y)
    strand.lineTo(x + Math.cos(a) * len, y + Math.sin(a) * len)
  }
  stroke(c, strands[0], '#182d4f25', 0.55)
  stroke(c, strands[1], '#ffffff93', 0.55)
  return grain
}
function texture(c, path, strength = 0.57) {
  local(c, () => {
    c.globalAlpha *= strength
    const pattern = c.createPattern(fibres(), 'repeat')
    pattern.setTransform(new DOMMatrix().scale(0.53))
    fill(c, path, pattern)
  })
}
function stock(c, path, gradient, depth = 4, opacity = 0.6, border = edge) {
  if (depth) cast(c, path, gradient, depth, depth * 1.65)
  else fill(c, path, gradient)
  texture(c, path, opacity)
  if (border) stroke(c, path, border, 0.96)
}
function pins(c, x, y, r = 2.7, angle = -26) {
  place(c, x, y, angle, () => {
    fill(c, oval(0, 0, r + 0.55), grad(c, 0, -r, 0, r, ['#28384c', '#ffffff']))
    fill(c, oval(0, 0, r), conic(c, 0, 0), '#455776af', 0.63)
    line(c, -r * 0.68, 0.6, r * 0.68, 0.6, '#ffffffa0', 0.9)
    line(c, -r * 0.68, 0, r * 0.68, 0, '#314158', 1)
  })
}
function logo(c, x, y, s = 1, light = false) {
  place(c, x, y, 0, () => {
    c.scale(s, s)
    const emblem = 'M1 24 56 4 20 31 Z M26 35 57 7 39 53 Z M22 38 28 46 21 53 Z'
    local(c, () => {
      c.translate(0, 1.6)
      fill(c, emblem, light ? '#1f4266b3' : '#ffffffde')
    })
    fill(c, emblem, grad(c, 4, 2, 49, 45, light ? pearl : ['#8aafd9', '#53759d', '#193a60']))
  })
}
function copyLines(c, x, y, length, count = 4, pitch = 9, col = '#8da4bf') {
  for (let i = 0; i < count; i++) {
    const w = length * (i === count - 1 ? 0.58 : i % 3 === 1 ? 0.89 : 1)
    fill(c, rect(x, y + i * pitch, w, 2.68, 1.34), col)
  }
}
function lathe(c, r, lines = 190) {
  for (let i = 0; i < lines; i++) {
    const a = (137.509 * i) % 360
    arc(c, 0, 0, 4 + ((r - 5) * i) / lines, a, a + 22 + ((i * 101) % 109), i % 3 ? '#ffffff45' : '#263c6329', 0.46)
  }
}

// A radio telescope. The supports and feed move about the physical pivot behind the dish.
function source({ layer, night }) {
  layer((c) => {
    ground(c, night, 176, 176, 96, 16)
    place(c, 177, 162, -6, () => {
      fill(c, oval(0, 6, 54, 12), grad(c, -54, 0, 54, 0, steel), '#52657d')
      fill(c, rect(-54, 1, 108, 7, 2), grad(c, -54, 0, 54, 0, steel))
      fill(c, oval(0, 0, 54, 12), grad(c, -33, -9, 42, 14, pearl), '#758da9')
      stroke(c, oval(0, 0, 52.8, 10.9), '#ffffffcc', 1.4)
      fill(c, oval(0, -0.7, 33, 7), grad(c, -27, 0, 31, 0, steel))
      fill(c, oval(0, -3, 32, 6.5), '#425978', '#ecf3ff')
      for (const x of [-42, 42]) pins(c, x, 0, 2.2)
    })
    fill(c, 'M157 159 L166 105 L192 104 L203 157 Q185 168 157 159', grad(c, 158, 140, 202, 138, steel), edge)
    fill(c, 'M166 111L175 112 L168 159 L157 158Z', grad(c, 157, 120, 168, 140, slate))
    fill(
      c,
      'M177 113 L192 107 L202 156 L182 161 Z',
      grad(c, 179, 144, 203, 139, ['#c2d3e5', '#f9fbff', '#91a7c0']),
    )
    line(c, 183, 137, 187, 156, '#ffffffb8', 1.2)
    pins(c, 193, 151, 3.1, 19)
  })
  layer(
    (c) => {
      place(c, 156, 86, -34, () => {
        const back = 'M-91 0 C-87 74 79 102 91 0 Z'
        cast(
          c,
          back,
          grad(c, -88, 11, 79, 46, ['#c9dbee', '#7a91ae', '#294262', '#6983a6', '#d4e3f3', '#8097b3']),
          3,
          6,
        )
        inside(c, back, () => {
          for (let i = 0; i < 14; i++) {
            const x = 182 * (i / 13) - 91
            stroke(c, 'M' + x + ' 0 Q' + x * 0.9 + ' 49 ' + x * 0.42 + ' 68', '#fff4', 0.87)
          }
          haze(c, -31, 40, 118, 30, '#142b4887')
        })
        fill(c, oval(0, 2, 93, 39.7), grad(c, -90, 8, 89, 13, steel), edge)
        fill(c, oval(0, 0, 93, 39), grad(c, -21, -36, 22, 38, ['#94a8c0', '#f7fbff', '#ffffff', '#c7d7e9']), edge)
        fill(
          c,
          oval(0, -0.2, 89, 35.7),
          grad(c, 10, -36, -26, 39, ['#5e789c', '#94aecf', '#cadaef', '#eff6fe', '#ffffff']),
          white,
          0.9,
        )
        inside(c, oval(0, -0.2, 89, 35.7), () => {
          fill(
            c,
            oval(0, 0, 91, 37),
            conic(c, 0, 5, [
              '#ffffff52',
              '#ffffff00',
              '#1e466422',
              '#ffffff63',
              '#ffffff08',
              '#547aa42a',
              '#fff5',
            ]),
          )
          for (let i = 0; i < 18; i++) {
            const a = (i * tau) / 18
            line(c, 0, 6, 92 * Math.cos(a), 38 * Math.sin(a), '#516c8b36', 0.6)
          }
          for (let i = 1; i < 7; i++) stroke(c, oval(0, 6 - i, 14.6 * i, 5.7 * i), '#ffffff7c', 0.7)
          texture(c, oval(0, 0, 90, 36), 0.35)
          haze(c, 7, 8, 40, 12, '#24375472')
        })
        stroke(c, oval(0, 0, 91.8, 38), '#ffffffcb', 1.1)
        for (let i = 0; i < 36; i++)
          fill(c, oval(91 * Math.cos((i * tau) / 36), 37.5 * Math.sin((i * tau) / 36), 0.62, 0.47), '#485e7c')
        for (const [x, y] of [
          [-74, -16],
          [77, -14],
          [-4, 33],
        ]) {
          line(c, x, y, -2, -53, '#334969', 2.6)
          line(c, x - 0.75, y - 0.3, -2.65, -53, '#f0f7ff', 1.15)
          fill(c, oval(x, y, 3, 1.85), grad(c, x - 2, y, x + 3, y, steel), '#405879')
        }
        fill(c, rect(-10, -62, 17, 21, 4), grad(c, -10, 0, 8, 0, steel), '#435c78')
        fill(c, rect(-13, -65, 23, 10, 3.5), grad(c, -13, 0, 10, 0, slate), '#182f4d')
        fill(c, oval(-1.5, -65, 11.5, 3.7), grad(c, -11, -66, 10, -63, ['#e2f2ff', '#5c7eac']), white, 0.74)
        fill(c, oval(-1.5, -65, 6.5, 2.1), '#1d3552')
      })
      fill(c, oval(176, 133, 12), conic(c, 176, 133), '#68829d')
      fill(c, oval(176, 133, 8.4), grad(c, 169, 126, 185, 142, slate), white, 0.7)
      pins(c, 176, 133, 4.4)
    },
    [176, 133],
    turn(-8),
    turn(4),
    110,
  )
  for (let i = 0; i < 3; i++) {
    layer(
      (c) => {
        const r = 21 + i * 13
        const color = night ? ['#c2deff', '#9cc5f7', '#739acf'] : ['#345886', '#5481b6', '#88a9d3']
        arc(c, 118, 34, r, 141, 207, color[i], 4.7 - i * 0.5)
        arc(c, 118, 34, r + 0.8, 145, 203, '#ffffff6b', 0.8)
      },
      [118, 34],
      move(5, -2),
      move(3, -1),
      75 + i * 65,
      0.5,
    )
  }
}

// Three cut-glass bars, seated on a graduated satin-steel plinth.
function insight({ layer, night }) {
  layer((c) => {
    ground(c, night, 158, 161, 137, 32, -6)
    const slab =
      'M34 125 L205 96 Q209 95 213 98 L264 129 Q269 132 266 138 L263 146 L88 180 Q84 181 80 178 L35 145Q31 142 32 135Z'
    cast(c, slab, grad(c, 33, 131, 260, 144, steel), 3.5, 7)
    fill(
      c,
      'M84 166L267 131 266 143 Q265 147 260 148L85 181Z',
      grad(c, 78, 165, 264, 140, ['#7288a3', '#bccfe5', '#778ead', '#e4efff', '#587394']),
      edge,
    )
    fill(
      c,
      'M35 125 L204 93 Q208 92 212 95 L264 127 Q269 131 262 133 L90 166 Q85 167 80 164 L34 132 Q29 128 35 125Z',
      grad(c, 68, 103, 169, 156, ['#859eb8', '#bdd0e8', '#eff7ff', '#e0eef9']),
      edge,
    )
    line(c, 91, 166, 262, 133, '#ffffffed', 1.4)
    line(c, 89, 178, 263, 145, '#ffffff95', 0.9)
    for (let i = 0; i <= 36; i++) {
      const x = 98 + 4.25 * i,
        y = 169 - 0.8 * i
      line(c, x, y, x, y + (i % 4 ? 1.6 : 4.3), '#4d607d', i % 4 ? 0.55 : 1.2)
    }
    for (const [x, y] of [
      [50, 128],
      [87, 157],
      [248, 128],
    ])
      pins(c, x, y, 2)
    for (let i = 0; i < 3; i++) haze(c, 98 + 53 * i, 143 - 10 * i, 49, 16, '#253e6170', -10)
  })
  for (let i = 0; i < 3; i++) {
    const x = 80 + 53 * i,
      y = 153 - i * 10,
      h = [41, 71, 97][i]
    layer(
      (c) => {
        c.translate(x, y)
        const bright = [
          ['#f6fcff', '#e3effc', '#bdd1eb', '#8ca9ca'],
          ['#dfedff', '#bfd6f5', '#89acd7', '#5378a5'],
          ['#9abde6', '#739ed4', '#4c78ad', '#264874'],
        ][i]
        const front = rect(0, -h, 42, h, 1.6)
        local(c, () => {
          c.transform(1, -0.19, 0, 1, 0, 0)
          fill(c, front, grad(c, -9, -h, 35, 2, bright), edge)
          inside(c, front, () => {
            fill(c, front, grad(c, 0, -h, 0, 1, ['#ffffff86', '#ffffff00', '#bbdcff20', '#16468331', '#faffff53']))
            fill(c, front, grad(c, 0, 0, 42, 0, ['#ffffff93', '#eff9ff00', '#bfd9ff18', '#23467a15', '#ffffff60']))
            for (let k = 1; k < 30; k += 1) line(c, 0, -h + 2.45 * k, 42, -h + 2.45 * k, '#ffffff15', 0.48)
            fill(c, 'M-4 -5 L45 -80 V-53 L0 8Z', '#ffffff20')
            fill(c, 'M0 -18 L45 -86 V-83 L0 -14Z', '#ffffff49')
            stroke(c, rect(1, -h + 1, 40, h - 2, 1), '#ffffffaa', 1.05)
            line(c, 2, -4, 40, -4, '#284d791f', 1.4)
          })
        })
        local(c, () => {
          c.transform(1, 0.64, 0, 1, 0, 0)
          const side = rect(-22, -h, 22, h, 1.2)
          fill(c, side, grad(c, 0, -h, -22, 0, [bright[1], bright[3], ['#6c8bb3', '#37577f', '#183450'][i]]), edge)
          fill(c, side, grad(c, -22, 0, 0, 0, ['#ffffff59', '#26497539', '#12345c05', '#10315d57']))
          stroke(c, rect(-21.3, -h + 0.7, 20.6, h - 1.5, 1), '#ffffff66', 0.9)
          for (let j = 0; j < Math.floor((h - 6) / 9); j++) {
            line(c, -19, -8 - j * 9, j % 5 ? -15 : -11, -8 - j * 9, '#e7f4ffb7', 0.9)
          }
        })
        local(c, () => {
          c.translate(0, -h)
          fill(
            c,
            'M0 0L42 -7.98L20 -22.06L-22 -14.08Z',
            grad(c, 3, -18, 10, 2, [bright[1], '#f6fbff', bright[0]]),
            '#91a9c2',
            0.79,
          )
          stroke(c, 'M-20 -14L0 -.58L40.5 -8', white, 1.35)
          line(c, -13, -13, 18, -19, '#ffffffed', 1.5)
        })
      },
      [x, y],
      move(0, 16),
      move(0, -6 - i * 1.1),
      i * 75,
    )
  }
}

// The calibration notch follows a projected circle on the inclined face of the knob.
function settings({ layer, night, pixels }) {
  const at = (c, draw) =>
    place(c, 149, 80, -11, () => {
      c.scale(1, 0.735)
      draw()
    })
  layer((c) => {
    ground(c, night, 156, 164, 119, 28, -9)
    at(c, () => {
      const side = grad(c, -105, 12, 106, 12, steel)
      for (let i = 41; i >= 29; i -= 2) fill(c, oval(0, i, 105), side, '#52698422')
      fill(c, oval(0, 27, 106), conic(c, 0, 27), edge)
      fill(
        c,
        oval(0, 27, 104),
        grad(c, -68, -55, 48, 123, ['#eff6ff', '#ffffff', '#9aafc9', '#d5e0ee']),
        white,
        0.95,
      )
      fill(c, oval(0, 27, 99.8), grad(c, 0, -76, 0, 126, ['#263e5b', '#132338', '#486481']), '#516783', 1.3)
      stroke(c, oval(0, 27, 98.2), '#a4bad0', 1.3)
      place(c, 0, 27, 0, () => {
        for (let i = 0; i < 72; i++) {
          const a = (i * tau) / 72,
            near = i % 6 ? 90.5 : 84.9
          line(
            c,
            Math.sin(a) * near,
            -Math.cos(a) * near,
            Math.sin(a) * 95,
            -Math.cos(a) * 95,
            i % 6 ? '#c4d3e1' : '#f8fcff',
            i % 6 ? 0.79 : 2.4,
          )
        }
        stroke(c, oval(0, 0, 81), '#081728ba', 4)
        stroke(c, oval(0, 0, 84), '#a7c4e583', 0.76)
      })
      const drum = grad(c, -78, 0, 78, 0, [
        '#344963',
        '#c5d4e3',
        '#fff',
        '#a7bdd7',
        '#65809f',
        '#2e4764',
        '#b7c9e0',
        '#435973',
      ])
      for (let i = 32; i > 0; i -= 1.5) fill(c, oval(0, i, 78.8), drum)
      const grooves = Math.max(26, Math.min(119, Math.round(pixels * 0.28)))
      for (let i = 0; i <= grooves; i++) {
        const f = (Math.PI * i) / grooves,
          x = 78.2 * Math.cos(f),
          y = 78.2 * Math.sin(f)
        const pitch = Math.max(0.4, (Math.sin(f) * 119) / grooves)
        line(c, x, y - 0.9, x, y + 30, '#18334ec4', 1.12 * pitch)
        line(c, x + 0.81 * pitch, y, x + 0.81 * pitch, y + 29, '#f6fbffd5', 0.65 * pitch)
      }
      stroke(c, oval(0, 29, 78.6), '#162b49b3', 1.6)
      stroke(c, oval(0, 31, 78.1), '#dde9ffd1', 1)
      fill(c, oval(0, 0, 79), conic(c, 0, 0, steel), edge)
      fill(c, oval(0, 0, 76.5), grad(c, 0, -78, 0, 76, ['#ffffff', '#8a9db4', '#536a89']), white, 0.74)
      fill(
        c,
        oval(0, 0, 74.5),
        conic(c, 0, 0, [
          '#b5c9df',
          '#f9fbff',
          '#a3b5cd',
          '#f2f8ff',
          '#c4d6ed',
          '#9aadc6',
          '#e4eef7',
          '#ffffff',
          '#b5c9df',
        ]),
        '#ffffffdd',
        1.2,
      )
      lathe(c, 73, 325)
      stroke(c, oval(0, 0, 69), '#455c792d', 0.65)
      stroke(c, oval(0, 0, 68), '#ffffffcc', 0.77)
      fill(c, oval(0, 0, 7), conic(c, 0, 0, steel, 1.4), '#fff9')
      stroke(c, oval(0, 0, 8), '#2f486444', 0.7)
    })
  })
  const project = (a) => 'rotate(-11deg) scaleY(.735) rotate(' + a + 'deg) scaleY(1.3605442) rotate(11deg)'
  layer(
    (c) =>
      at(c, () => {
        place(c, 0, 0, 52, () => {
          fill(
            c,
            rect(-4.1, -66, 8.2, 29, 4.1),
            grad(c, -5, 0, 5, 0, ['#4e5f75', '#859fbd', '#ffffff']),
            white,
            0.76,
          )
          fill(c, rect(-3, -65.5, 6, 27, 3), grad(c, 0, -66, 0, -39, ['#162a49', '#2a5588', '#6493be']), '#153152')
          line(c, -0.45, -62, -0.45, -43, '#99c7fb', 1.12)
        })
      }),
    [149, 80],
    project(-72),
    project(27),
    60,
    1,
  )
  layer(
    (c) =>
      at(c, () => {
        haze(c, 42, 98, 15, 12, '#a4eaffde')
        fill(c, oval(42, 98, 4.5), '#c4edff', '#152b47', 1.6)
        fill(c, oval(41.6, 97.5, 2.5), '#f2fbff')
      }),
    [175, 143],
    still,
    still,
    177,
    0.12,
    0.35,
  )
}

// A 1.25x magnified crop of the stationery is baked under the polished ring.
// The joint rotates around the centre of the glass, keeping the type registered.
function review({ layer, night }) {
  const x = 155,
    y = 78
  const sheet = layer(
    (c) => {
      ground(c, night, 145, 165, 122, 25, -7)
      place(c, 126, 99, -10, () => {
        for (let k = 3; k >= 0; k--) {
          place(c, 2.6 * k, 2.3 * k, 3.4 * k, () => {
            const p = rect(-68, -69, 135, 138, 3)
            stock(
              c,
              p,
              grad(c, -43, -76, 46, 74, k === 3 ? blue : k ? ['#eef6ff', '#adbfda', '#d0deef'] : pearl),
              k ? 3 : 5,
            )
            stroke(c, rect(-67, -68, 133, 136, 2), '#ffffffc2', 1)
          })
        }
        logo(c, -52, -53, 0.5)
        fill(c, rect(-13, -47, 58, 5.2, 2.6), '#6082ac')
        copyLines(c, -13, -36, 48, 1)
        line(c, -51, -17, 52, -17, '#91a9c796', 1.6)
        copyLines(c, -51, -6, 102, 4, 9, '#8ba5c0')
        copyLines(c, -51, 39, 73, 2, 8, '#a3b7d0')
        stroke(c, 'M29 48Q37 35 33 49C32 57 40 42 43 48Q44 51 54 42', '#416593', 1.6)
      })
    },
    [126, 99],
    turn(4, 0, 5),
    still,
  )
  layer(
    (c) => {
      haze(c, x - 2, y + 18, 59, 49, '#1a32488c', -15)
      cast(c, oval(x, y, 52.2), '#223853', 6, 8, '#233f6270', 3)
      fill(c, oval(x, y, 51.8), conic(c, x, y), edge)
      fill(
        c,
        oval(x, y, 49.5),
        grad(c, x - 31, y - 40, x + 32, y + 39, ['#f5fbff', '#7c95b5', '#48627d', '#ecf5ff']),
        white,
      )
      fill(c, oval(x, y, 46.5), conic(c, x, y, steel, 1.3), '#687b96')
      const glass = oval(x, y, 42.8)
      inside(c, glass, () => {
        c.drawImage(sheet, -x * 0.25, -y * 0.25, W * 1.25, H * 1.25)
        fill(c, glass, glow(c, x - 7, y - 12, 56, ['#ccf2ff08', '#a8e1ff24', [0.7, '#82b2db52'], '#274e82c0']))
        fill(
          c,
          glass,
          grad(c, x - 29, y - 35, x + 31, y + 39, ['#30659365', '#bddffd25', '#c3ebff28', '#6999cb62']),
        )
        stroke(c, oval(x, y, 43.5), '#2a476e58', 3.6)
      })
      stroke(c, glass, '#314b66', 1.45)
      stroke(c, oval(x, y, 45.2), '#ffffffbd', 0.9)
      arc(c, x, y, 50.7, 183, 275, white, 1.3)
      arc(c, x, y, 50.7, 15, 134, '#f9fcffcb', 1.4)
    },
    [x, y],
    still,
    still,
    60,
  )
  layer(
    (c) => {
      place(c, x, y, 44, () => {
        const grip = rect(68, -11, 59, 22, 8)
        cast(c, grip, '#203752', 6, 7, '#132e4b5d')
        fill(c, rect(49, -6.5, 26, 13, 2), grad(c, 0, -6, 0, 6, steel), edge)
        fill(c, rect(61, -9, 14, 18, 2), grad(c, 0, -9, 0, 9, steel), '#40536c')
        fill(
          c,
          grip,
          grad(c, 0, -11, 0, 11, ['#243d5c', '#507196', '#8cabc7', '#355675', '#172f48', '#0f2034', '#465f7e']),
          '#162f4b',
        )
        for (let i = 0; i < 29; i++) {
          line(c, 77 + i * 1.36, -9.8, 77 + i * 1.36, 9.8, i % 3 ? '#10274462' : '#ffffff4f', 0.6)
        }
        for (const [u, w] of [
          [66, 7],
          [74, 2],
          [117, 6],
        ]) {
          fill(c, rect(u, -11, w, 22, 1.65), grad(c, 0, -11, 0, 11, steel), '#26425f', 0.54)
        }
        line(c, 80, -6.1, 114, -6.1, '#c7e2ffaf', 0.94)
      })
    },
    [x, y],
    turn(7),
    turn(-7),
    120,
    0.9,
  )
  layer(
    (c) => {
      inside(c, oval(x, y, 42), () => {
        fill(
          c,
          'M109 57 Q124 38 153 31L188 31 Q152 56 113 89Z',
          grad(c, 125, 51, 154, 73, ['#ffffffab', '#ffffff28']),
        )
        arc(c, x, y, 38, 202, 270, '#ffffffce', 2.1)
        arc(c, x, y, 39.5, 31, 97, '#effaffbd', 1.7)
        arc(c, x, y, 34, 45, 76, '#d2f3ff7c', 0.9)
      })
    },
    [x, y],
    turn(-26),
    turn(19),
    85,
    0.2,
  )
}

function plan({ layer, night, when }) {
  const x = 150,
    y = 94
  layer((c) => {
    ground(c, night, x, 176, 111, 16, 0)
    for (const s of [-1, 1]) {
      place(c, x + s * 48, 163, -s * 22, () => {
        fill(c, rect(-7, -14, 14, 30, 4), grad(c, -7, 0, 7, 0, steel), edge)
        fill(c, rect(-8, 12, 16, 4, 1.55), '#223a54')
      })
    }
    place(c, x, y, 0, () => {
      place(c, 73, -23, -16, () => {
        fill(c, rect(0, -8, 17, 16, 3), grad(c, 0, -8, 0, 8, steel), edge)
        for (let i = 0; i < 6; i++) line(c, 4, -6 + 2.1 * i, 15, -6 + 2.1 * i, '#132e5285', 0.9)
      })
      cast(c, oval(3, 3, 80), '#415674', 6, 10, night ? '#0009' : '#172b4959')
      fill(c, oval(3, 3, 81), conic(c, 0, 0, steel), '#536988')
      fill(c, oval(0, 0, 81), conic(c, 0, 0), edge)
      fill(c, oval(0, 0, 78), grad(c, -35, -62, 55, 63, ['#f9fcff', '#acc5df', '#8198b4', '#40536c']), white, 1.3)
      fill(c, oval(0, 0, 76), conic(c, 0, 0, steel, 2.4), edge)
      for (let i = 0; i < 240; i++) {
        const a = (i * tau) / 240
        line(
          c,
          Math.sin(a) * 75,
          -Math.cos(a) * 75,
          Math.sin(a) * 71,
          -Math.cos(a) * 71,
          i % 3 ? '#ffffff77' : '#263e658e',
          0.62,
        )
      }
      fill(c, oval(0, 0, 71.2), grad(c, 0, -71, 0, 71, ['#52657e', '#8fa5be', '#f8fbff']), white, 0.94)
      const deep = night
        ? ['#41577a', '#2c405d', '#192b44', '#0c192b']
        : ['#ffffff', '#f8fbff', '#e6effa', '#c4d7ed']
      fill(c, oval(0, 0, 68), glow(c, -17, -25, 96, deep), '#112b494f')
      texture(c, oval(0, 0, 68), 0.27)
      for (let i = 0; i < 60; i++) {
        const f = (i * tau) / 60,
          tick = i % 5 === 0,
          d = tick ? 50 : 58.6
        line(
          c,
          62 * Math.sin(f),
          -62 * Math.cos(f),
          d * Math.sin(f),
          -d * Math.cos(f),
          tick ? (night ? '#f9fcff' : '#1e3959') : night ? '#a6bad0' : '#718aa3',
          tick ? (i % 15 ? 2.8 : 4) : 1,
        )
      }
      stroke(c, oval(0, 0, 45), '#778fac52', 0.66)
      if (when) logo(c, -8, 21, 0.28, night)
    })
  })
  if (when) {
    const [hour, minute] = when.split(':').map(Number)
    for (const [angle, length, width, color] of [
      [(hour % 12) * 30 + 0.5 * minute, 37, 6.3, night ? '#f5f9ff' : '#1a324d'],
      [minute * 6, 53, 4.5, night ? '#91c5ff' : '#345c8e'],
    ]) {
      layer(
        (c) =>
          place(c, x, y, angle, () => {
            const shape = rect(-width * 0.5, -length, width, length + 5, width * 0.43)
            cast(c, shape, color, 2, 2.2, '#1e365376')
            line(c, -0.2 * width, 1, -0.2 * width, -length + 2, '#ffffff66', 0.82)
          }),
        [x, y],
        still,
        still,
        0,
        0.88,
      )
    }
  } else {
    // No hands without an actual scheduling window. Never invent a delivery time.
    layer((c) => {
      fill(c, oval(x, y, 42.6), conic(c, x, y, steel), edge)
      fill(c, oval(x, y, 40), glow(c, x - 12, y - 11, 53, night ? slate : pearl), night ? '#17253b' : white)
      stroke(c, oval(x, y, 37), '#708aaa52', 0.73)
    })
    layer((c) => logo(c, x - 30, y - 22, 0.93, night), [x, y], turn(-6, -4, 5), turn(3, 2, -2), 110)
  }
  layer((c) => {
    if (when) {
      fill(c, oval(x, y, 7.2), conic(c, x, y), ink, 0.96)
      fill(c, oval(x, y, 4.6), ink)
      fill(c, oval(x, y, 2), white)
    }
    arc(c, x, y, 67, 194, 292, '#ffffff80', 0.98)
  })
  layer(
    (c) => {
      inside(c, oval(x, y, 67.7), () => {
        fill(
          c,
          'M73 82Q85 26 165 18L184 37 Q129 49 82 120Z',
          grad(c, 117, 14, 148, 91, ['#ffffff3c', '#ffffff00']),
        )
        arc(c, x, y, 65, 20, 76, '#dfebff86', 1.6)
      })
    },
    [x, y],
    turn(-18),
    turn(27),
    100,
    0.18,
  )
}

// An accordion of individual index tabs in a deep metal filing tray.
function library({ layer, night }) {
  const tray = (c, draw) => place(c, 149, 98, -6, draw)
  layer((c) => {
    ground(c, night, 151, 173, 124, 18, -6)
    tray(c, () => {
      stock(
        c,
        'M-100 -27Q-102 -39 -92 -39H65Q73 -39 77 -35L98 -9V66Q98 78 86 78H-72Q-80 78 -84 72L-99 52Z',
        grad(c, -104, 12, 96, 30, ['#6a85a3', '#385677', '#233a57', '#6782a6']),
        5,
      )
      fill(
        c,
        'M-100 -29 L-79 -12L-78 74 L-98 55Z',
        grad(c, -105, 0, -77, 0, ['#9bafc4', '#4e6988', '#27405d']),
        edge,
      )
      stroke(c, 'M-98 -29L-94 51L-80 65', '#e0edff8a', 1.1)
      for (let i = 0; i < 7; i++)
        line(c, -96 + i * 2.35, -23 + i * 1.9, -92 + i * 1.8, 51 + i * 1.8, '#e3f1ff6b', 0.7)
    })
  })
  for (let i = 0; i < 3; i++) {
    layer(
      (c) =>
        tray(c, () => {
          c.translate(i * 6 - 8, -57 + i * 12)
          const x = 21 - 47.6 * i
          const p =
            'M-83 5Q-83 0 -78 0H' +
            (x - 5) +
            'q4 0 6 -5l2 -5q2 -5 7 -5h30q6 0 8 6l2 5q1 4 6 4H79Q84 0 84 6V85H-83Z'
          const cols = [['#9eb9dc', '#6589b2', '#405d82'], ['#d8e6fa', '#9fb7d6', '#6a88ad'], pearl][i]
          stock(c, p, grad(c, -67, -42, -43, 60, cols), 3.4)
          line(c, x + 13, -7, x + 34, -7, i === 2 ? '#6b8ab2' : '#edf6ff', 2.75)
          line(c, -80, 2, x - 6, 2, '#f6fcffd6', 1.25)
          line(c, x + 56, 2, 81, 2, '#f6fcffd6', 1.25)
          if (i === 2) {
            logo(c, -68, 9, 0.45)
            copyLines(c, -33, 13, 98, 2, 8, '#9db1cb')
          }
          line(c, -80, 7, -80, 33, '#ffffffd9', 1)
          line(c, 82, 7, 82, 33, '#ffffffd9', 1)
        }),
      [146, 145],
      turn(6 - i * 3, 0, 12),
      turn((i - 1) * 3.2, 0, -5 - i * 2.25),
      i * 63 + 32,
    )
  }
  layer(
    (c) =>
      tray(c, () => {
        const front =
          'M-80 -4 Q-80 -10 -74 -10H-35Q-29 -10 -27 -4Q-25 4 -17 4H34Q41 4 44 -4Q46 -10 53 -10H92Q99 -10 99 -3V70Q99 78 91 78H-72Q-80 78 -80 71Z'
        cast(c, front, '#1f3e64', -3, 6, '#19355940')
        stock(c, front, grad(c, -62, -11, 10, 106, ['#edf5ff', '#c8dbf2', '#96b1d3', '#6889af']), 0, 0.62)
        stroke(
          c,
          'M-78 -4 Q-78 -8 -73 -8H-36Q-31 -8 -29 -3Q-27 6 -17 6H34Q42 6 46 -3Q47 -8 53 -8H92Q97 -8 97 -3',
          '#ffffffdf',
          1.57,
        )
        stroke(c, 'M-78 0V68Q-78 76 -72 76H91Q97 76 97 68V1', '#e1eeffad', 1.1)
        line(c, -73, 72, 92, 72, '#5f7d9f99', 0.85)
        const label = rect(-34, 20, 88, 34, 5)
        cast(c, label, grad(c, -25, 20, 49, 58, steel), 3, 5)
        stroke(c, label, '#536886', 0.85)
        stroke(c, rect(-33, 21, 86, 32, 4.3), '#ffffffdf', 1)
        fill(c, rect(-24, 25, 68, 24, 2.5), grad(c, 0, 25, 0, 49, ['#536685', '#e9f2ff', '#fafdff']), '#526e8a')
        fill(c, rect(-22, 28, 64, 19, 1), grad(c, -22, 25, 40, 48, pearl))
        copyLines(c, -15, 32, 43, 2, 6, '#8097b0')
        for (const q of [-29, 49]) pins(c, q, 36, 2.36)
      }),
    [163, 179],
    turn(-2, 0, 4),
    still,
  )
}

function reply({ layer, night }) {
  const env = (c, draw) => place(c, 151, 113, -8, draw)
  layer((c) => {
    ground(c, night, 156, 173, 125, 17, -7)
    env(c, () => {
      const liner =
        'M-95 49 V-44Q-95 -49 -89 -52L-12 -100Q0 -107 12 -100L90 -51Q95 -49 95 -42V51Q95 57 89 57H-89Q-95 57 -95 49'
      stock(c, liner, grad(c, -8, -104, 13, 56, ['#edf5ff', '#b2c6df', '#577da4', '#203954']), 4)
      stock(
        c,
        'M-93 -44L-9 -98Q0 -103 9 -98L93 -44V54H-93Z',
        grad(c, 0, -98, 0, 6, ['#96b2d0', '#587795', '#243d5d']),
        0,
      )
      line(c, -91, -46, 91, -46, '#d8e7ffb0', 1.4)
    })
  })
  for (let i = 1; i >= 0; i--) {
    layer(
      (c) =>
        env(c, () =>
          place(c, 0, i * 6, i ? 9 : 1, () => {
            const p = rect(-78, -78, 156, 121, 3.7)
            stock(c, p, grad(c, -52, -78, 19, 33, i ? blue : pearl), 4)
            line(c, -74, -76, 74, -76, white, 1.2)
            if (!i) {
              logo(c, -59, -66, 0.53)
              for (let j = 0; j < 19; j++)
                line(c, 27 + j * 1.52, -63, 27 + j * 1.52, -53, '#8099b6', j % 2 ? 0.82 : 0.4)
              copyLines(c, -56, -30, 112, 3, 9, '#92a9c1')
              for (let j = 0; j < 3; j++) fill(c, oval(-14 + j * 14, 2, 2.25), '#7994b0')
            }
          }),
        ),
      [148, 137],
      turn(-1 - i * 5, 0, 20),
      turn(i ? 1 : -1, -1, -(i ? 4 : 12)),
      i ? 44 : 94,
    )
  }
  layer(
    (c) =>
      env(c, () => {
        for (const mirror of [-1, 1])
          local(c, () => {
            c.scale(mirror, 1)
            const p = 'M-95 -42Q-95 -46 -91 -44L14 23L7 59H-88Q-95 59 -95 52Z'
            stock(
              c,
              p,
              grad(
                c,
                -100,
                -43,
                -30,
                51,
                mirror === 1 ? ['#fff', '#e0edfe', '#9ab4d0'] : ['#f2f8ff', '#b5cce5', '#7e98b6'],
              ),
              2,
            )
            line(c, -92, -43, 6, 19, white, 1.3)
          })
        const p = 'M-94 55 L-12 -1Q-1 -8 12 -1L94 55Q92 60 87 60H-88Q-92 60 -94 55Z'
        cast(c, p, '#7d91ad', -2.5, 6, '#25457158')
        stock(c, p, grad(c, -75, 2, 26, 88, ['#f9fcff', '#e7f1ff', '#d1e0f2', '#a5b8d0']), 0, 0.74)
        stroke(c, 'M-92 55 L-12 .5Q-1 -6.5 12 .5L92 55', '#ffffffeb', 1.4)
        line(c, -89, 58, 89, 58, '#ffffffcb', 1.08)
        for (let j = 0; j < 40; j++) line(c, -79 + j * 4, 52, -78 + j * 4, 52, '#7292ae66', 0.65)
      }),
    [151, 171],
    turn(2, 0, 4),
    still,
  )
}

// Slot, entering file and machined + button live on separate planes.
function add({ layer, night }) {
  const dock = (c, draw) => place(c, 143, 138, -5, draw)
  layer((c) => {
    ground(c, night, 146, 171, 126, 21, -3)
    dock(c, () => {
      const deck = 'M-99 1L-81 -26Q-77 -31 -71 -31H65Q72 -31 75 -26L97 -2Q101 2 102 8V28H-101V7Q-101 4 -99 1'
      cast(c, deck, grad(c, -50, -29, 30, 35, blue), 5, 8)
      stroke(c, deck, edge, 0.94)
      stroke(c, 'M-98 2 L-80 -25Q-77 -29 -71 -29H65Q71 -29 74 -24L96 -1', '#f6faffc9', 1.3)
      fill(
        c,
        rect(-81, -14, 162, 20, 10),
        grad(c, 0, -14, 0, 6, ['#52688a', '#1f3856', '#122440', '#4e698e']),
        '#f4f9ffb3',
        1.88,
      )
      fill(c, rect(-76, -10, 152, 13, 6), '#0f243f')
    })
  })
  layer(
    (c) =>
      dock(c, () => {
        c.transform(1, 0, -0.068, 1, 0, 3)
        const page = 'M-63 12V-107Q-63 -112 -58 -112H30L62 -80V12Z'
        stock(c, page, grad(c, -47, -107, 29, 7, pearl), 4)
        stroke(c, 'M-61 0 V-107Q-61 -110 -58 -110H29', white, 1.1)
        const fold = 'M30 -112 L62 -80 L36 -80 Q29 -80 30 -87Z'
        cast(c, fold, grad(c, 32, -88, 49, -103, ['#9bb9dd', '#d5e9ff', '#f8fcff']), 3, 5)
        stroke(c, fold, '#88a3c4', 0.73)
        fill(c, rect(-45, -89, 49, 7, 3.5), '#44688e')
        copyLines(c, -45, -65, 89, 4, 10, '#97afcb')
        haze(c, 0, 7, 122, 23, '#223b5d7c')
      }),
    [144, 134],
    move(0, -12),
    move(-0.3, -8),
    75,
  )
  layer((c) =>
    dock(c, () => {
      const lip = rect(-102, 1, 204, 35, 8)
      cast(c, lip, grad(c, 0, 0, 0, 35, ['#4c6384', '#576f91', '#324d70', '#203756']), 4, 7)
      fill(c, lip, grad(c, -102, 0, 102, 0, ['#0c203d80', '#94aeca34', '#23345000', '#000b2024']))
      texture(c, lip, 0.26)
      stroke(c, lip, '#243e5d')
      line(c, -95, 2, 94, 2, '#f9fcff', 1.25)
      line(c, -95, 33, 94, 33, '#9bb5daab', 0.8)
      fill(c, rect(-31, 11.6, 62, 9, 4.5), '#0e2644', '#a7c4e2af', 1.1)
      line(c, -26, 14, 26, 14, '#07162f', 1.7)
      for (let i = 0; i < 6; i++) line(c, -83 + i * 5, 13, -83 + i * 5, 22, '#0e2443', 2.25)
    }),
  )
  layer(
    (c) => {
      const x = 218,
        y = 121
      cast(c, oval(x, y, 32.7), conic(c, x, y), 5, 8, '#13244064')
      fill(
        c,
        oval(x, y, 30.8),
        grad(c, 200, 89, 232, 149, ['#83aadb', '#537fb7', '#2c588b', '#22456d']),
        white,
        1.85,
      )
      stroke(c, oval(x, y, 28), '#d3e5ff6e', 0.76)
      line(c, x - 13, y, x + 13, y, white, 5.7)
      line(c, x, y - 13, x, y + 13, white, 5.7)
    },
    [218, 121],
    turn(-10),
    turn(7, 1, -4),
    135,
  )
}

function handoff({ layer, night }) {
  const book = (c, draw) =>
    place(c, 145, 91, -12, () => {
      c.transform(1, 0, 0.18, 0.91, 0, 0)
      draw()
    })
  layer((c) => {
    ground(c, night, 157, 162, 119, 26, -7)
    book(c, () => {
      const back = rect(-67, -66, 153, 161, 8)
      stock(c, back, grad(c, -75, -64, 81, 89, slate), 6)
      const block = 'M-70 -56 L67 -74L84 -67V86Q84 92 78 92H-58Q-67 91 -73 84 Z'
      fill(c, block, grad(c, -63, -47, 63, 94, ['#bbc8d9', '#eff6ff', '#b2c6db', '#cedcef']), edge)
      fill(c, 'M69 -74L84 -67V86L69 78Z', grad(c, 68, 0, 84, 0, ['#506987', '#aec0d7', '#d7e4f2', '#91a5bd']))
      for (let j = 0; j < 16; j++) {
        const f = 0.84 * j
        line(c, 69 + f, -72 + f * 0.45, 69 + f, 79 + f * 0.64, j % 2 ? '#e4efff9a' : '#2b456346', 0.57)
        line(c, -65 + f * 0.48, 78 + f, 69 + f, 78 + f, j % 3 ? '#fafdffbf' : '#334e6b4d', 0.58)
      }
      fill(c, 'M-77 -69 Q-79 -76 -68 -77L-55 -69V89L-61 94Q-74 94 -77 84Z', grad(c, -78, 0, -56, 0, slate))
      texture(c, rect(-75, -69, 17, 156, 3), 0.34)
    })
  })
  layer(
    (c) =>
      book(c, () => {
        const tab = 'M25 69H43L47 108L37 101L29 109Z'
        cast(c, tab, grad(c, 24, 74, 39, 106, ['#112941', '#466789', '#7295bc', '#38577c']), 2, 3.5)
        for (let i = 0; i < 6; i++) line(c, 26 + i * 3, 72, 29 + i * 3, 102, '#e1f2ff50', 0.58)
      }),
    [176, 150],
    turn(7),
    turn(-7),
    80,
  )
  layer(
    (c) =>
      book(c, () => {
        const cover = rect(-76, -81, 149, 161, 6)
        stock(c, cover, grad(c, -62, -74, 74, 86, ['#eff6ff', '#ccdef3', '#98b4d3', '#6d8eb6']), 4, 0.8)
        stroke(c, rect(-75, -79.8, 146.5, 158.6, 5.8), '#f6fbffdc', 1.16)
        const spine = 'M-76 -74Q-76 -81 -70 -81H-47V80H-70Q-76 80 -76 73Z'
        fill(c, spine, grad(c, -76, 0, -47, 0, ['#223954', '#537292', '#6f90b1', '#405f84', '#324e70', '#172e4b']))
        texture(c, spine, 0.66)
        for (let j = 0; j < 44; j++) line(c, -51, -76 + 3.5 * j, -51, -74.2 + 3.5 * j, '#dae7f277', 0.9)
        for (let i = 0; i < 13; i++) line(c, -73 + i * 1.85, -78, -73 + i * 1.85, 77, '#d7ebff15', 0.63)
        line(c, -45.5, -78, -45.5, 78, '#f9fbffbf', 1.3)
        line(c, -41, -78, -41, 78, '#4c709766', 0.92)
        line(c, -40, -78, -40, 78, '#ffffff86', 1.4)
        for (const y of [-61, 56, 61]) line(c, -73, y, -55, y, '#dce8f6b9', 1.2)
        logo(c, -17, -45, 1.07)
        fill(c, rect(-16, 29, 63, 4, 2), '#345578')
        line(c, -7, 41, 39, 41, '#5d7da5', 2.24)
        line(c, -7, 42.5, 39, 42.5, '#ffffff75', 0.8)
        for (let i = 0; i < 4; i++) fill(c, oval(7 + 6 * i, 65, 0.81), '#4b7397')
      }),
    [93, 88],
    turn(-4, 0, -5),
    turn(-1, -2, -3),
    120,
  )
}

const catalog = new Map(Object.entries({ source, insight, settings, review, library, plan, reply, add, handoff }))
const still = 'none'
const move = (dx, dy) => 'translate(' + (dx * 100) / W + '%,' + (dy * 100) / H + '%)'
const turn = (angle, dx = 0, dy = 0) => move(dx, dy) + ' rotate(' + angle + 'deg)'
const reduced = matchMedia('(prefers-reduced-motion: reduce)')
const darkScheme = matchMedia('(prefers-color-scheme: dark)')
const html = document.documentElement
const nightTheme = () => (html.dataset.theme ? html.dataset.theme === 'night' : darkScheme.matches)
const canMove = () => !document.hidden && !reduced.matches && html.dataset.motion !== 'off'
const active = new Set()
// A small raster cache for UI refreshes. It never contains elements, contexts from
// attached canvases, listeners or animations. Keys omit selectors and route text.
const rasters = new Map()
let rasterBytes = 0
function releaseRasters() {
  if (active.size && !document.hidden) return
  rasters.clear()
  rasterBytes = 0
  if (!offscreen) grain = null
}
function bake(key, kind, night, when, pixels) {
  if (rasters.has(key)) {
    const entry = rasters.get(key)
    rasters.delete(key)
    rasters.set(key, entry)
    return entry.parts
  }
  const parts = []
  // Supersample once and retain only device-sized surfaces.
  const dpi = pixels <= 176 ? 1 : pixels <= 300 ? 1.5 : 2
  const work = bitmap(W * dpi, H * dpi)
  const c = work.getContext('2d')
  c.scale(dpi, dpi)
  c.lineCap = 'round'
  c.lineJoin = 'round'
  const layer = (draw, origin = [150, 100], intro = still, hover = still, delay = 0, start = 0.33, peak = 1) => {
    const surface = bitmap(pixels, Math.round((pixels * H) / W))
    c.clearRect(0, 0, W, H)
    local(c, () => draw(c))
    if (night && kind !== 'plan')
      local(c, () => {
        c.globalCompositeOperation = 'source-atop'
        c.fillStyle = grad(c, 80, 14, 167, 184, ['#a8d2ff20', '#6384ac26', '#28466642', '#19355565'])
        c.fillRect(0, 0, W, H)
      })
    const output = surface.getContext('2d')
    output.imageSmoothingQuality = 'high'
    output.drawImage(work, 0, 0, surface.width, surface.height)
    parts.push({ surface, origin, intro, hover, delay, start, peak })
    return surface
  }
  const build = catalog.get(kind)
  build({ layer, night, when, pixels })
  work.width = 0
  if (offscreen && pixels <= 300) {
    const bytes = parts.length * pixels * Math.round((pixels * H) / W) * 4
    while (rasters.size && (rasters.size >= 12 || rasterBytes + bytes > 3 * 1024 * 1024)) {
      const first = rasters.keys().next().value
      rasterBytes -= rasters.get(first).bytes
      rasters.delete(first)
    }
    rasters.set(key, { parts, bytes })
    rasterBytes += bytes
  }
  return parts
}
// Keep only scalar stamps. A background innerHTML replacement on the same route
// must not replay the entrance, even when the last refresh was several minutes ago.
const lastSeen = new Map()
let route = '',
  visit = 0
function trackPage() {
  const next = document.body?.dataset.page || ''
  if (route !== next) {
    route = next
    visit++
  }
}
function repeated(obj, remember = false) {
  trackPage()
  const panel = !!obj.closest('#layers,dialog,[role="dialog"]')
  const key = obj.kind + (panel ? ':panel' : ':page')
  const last = lastSeen.get(key)
  const now = performance.now()
  if (remember) lastSeen.set(key, { visit, at: now })
  return !!last && ((!panel && !!route && last.visit === visit) || now - last.at < 8000)
}
const refresh = () => {
  if (document.hidden) releaseRasters()
  for (const obj of active) {
    if (!canMove()) obj.stop()
    obj.paint()
  }
}
const changes = new MutationObserver(refresh)
const size = new ResizeObserver((entries) => {
  for (const entry of entries) {
    const obj = entry.target
    const box = entry.devicePixelContentBoxSize?.[0]
    const width = box?.inlineSize ?? entry.contentRect.width * devicePixelRatio
    const height = box?.blockSize ?? entry.contentRect.height * devicePixelRatio
    const need = Math.min(width, (height * W) / H)
    obj.resize(need <= 0 ? 0 : Math.max(48, Math.min(600, Math.round(need))))
  }
})
const visibility = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    target.visible = isIntersecting
    if (isIntersecting) target.paint()
    else target.stop()
  }
})
function watch(first) {
  const handle = first ? 'addEventListener' : 'removeEventListener'
  if (first) changes.observe(html, { attributes: true, attributeFilter: ['data-theme', 'data-motion'] })
  else changes.disconnect()
  reduced[handle]('change', refresh)
  darkScheme[handle]('change', refresh)
  document[handle]('visibilitychange', refresh)
}

class DeskObject extends HTMLElement {
  static get observedAttributes() {
    return ['kind', 'when']
  }
  constructor() {
    super()
    const shadow = this.attachShadow({ mode: 'open' })
    const css = document.createElement('style')
    css.textContent =
      ':host{display:inline-block;position:relative;width:140px;aspect-ratio:70/47;vertical-align:middle;' +
      'pointer-events:none;user-select:none;contain:layout style paint;container-type:size}' +
      ':host([hidden]){display:none}' +
      'span{position:absolute;display:block;inset:0;margin:auto;width:min(100cqw,150cqh);height:min(66.66667cqw,100cqh)}' +
      'canvas{position:absolute;display:block;inset:0;width:100%;height:100%;pointer-events:none}'
    this.stage = document.createElement('span')
    shadow.append(css, this.stage)
    this.parts = []
    this.pixels = 0
    this.resizing = 0
    this.silentUntil = 0
    this.visible = false
    this.signature = ''
    this.played = false
  }
  get kind() {
    const name = this.getAttribute('kind')
    return catalog.has(name) ? name : 'library'
  }
  set kind(name) {
    this.setAttribute('kind', name)
  }
  connectedCallback() {
    if (active.has(this)) return
    this.setAttribute('aria-hidden', 'true')
    if (!active.size) watch(true)
    active.add(this)
    // ResizeObserver runs before paint. Reconstitute a known header there, so
    // it does not blink while the first IntersectionObserver entry is pending.
    this.visible = repeated(this)
    visibility.observe(this)
    size.observe(this, { box: 'device-pixel-content-box' })
    const target =
      this.closest('[data-object-trigger],button,a[href],[role="button"],[tabindex="0"]') || this.parentElement
    if (!target || target === document.body || target === html) return
    this.binding = new AbortController()
    const opts = { signal: this.binding.signal, passive: true }
    target.addEventListener(
      'pointerenter',
      (e) => {
        if (e.pointerType !== 'touch') this.gesture()
      },
      opts,
    )
    target.addEventListener(
      'focusin',
      (e) => {
        if (!(e.relatedTarget instanceof Node && target.contains(e.relatedTarget))) this.gesture()
      },
      opts,
    )
  }
  disconnectedCallback() {
    trackPage()
    visibility.unobserve(this)
    size.unobserve(this)
    this.binding?.abort()
    this.binding = null
    clearTimeout(this.resizing)
    this.resizing = 0
    this.clear()
    this.pixels = 0
    this.silentUntil = 0
    this.visible = this.played = false
    active.delete(this)
    if (!active.size) {
      watch(false)
      queueMicrotask(releaseRasters)
    }
  }
  attributeChangedCallback(name, was, now) {
    if (was === now) return
    if (name === 'kind') this.played = false
    this.paint()
  }
  resize(pixels) {
    clearTimeout(this.resizing)
    this.resizing = 0
    if (!this.pixels || !pixels || !this.signature) {
      this.pixels = pixels
      this.paint()
    } else if (pixels !== this.pixels) {
      // During a continuous resize the browser scales the old frame. Rebuild once at rest.
      this.resizing = setTimeout(() => {
        this.resizing = 0
        this.pixels = pixels
        this.paint()
      }, 85)
    }
  }
  stop() {
    for (const part of this.parts) {
      part.animation?.cancel()
      part.animation = null
    }
  }
  clear() {
    this.stop()
    for (const part of this.parts) part.canvas.width = 0
    this.parts = []
    this.stage.replaceChildren()
    this.signature = ''
  }
  paint() {
    if (!this.isConnected || !this.visible || !this.pixels || document.hidden) return
    const kind = this.kind,
      night = nightTheme(),
      pixels = this.pixels
    const when =
      kind === 'plan'
        ? (this.getAttribute('when') || '').match(/(?:^|\s)(?:[01]?\d|2[0-3]):[0-5]\d\s*$/)?.[0].trim() || ''
        : ''
    const signature = [kind, night, pixels, when].join('|')
    if (signature === this.signature) return
    this.clear()
    const append = document.createDocumentFragment()
    for (const { surface, origin, ...motion } of bake(signature, kind, night, when, pixels)) {
      const canvas = offscreen ? document.createElement('canvas') : surface
      if (offscreen) {
        canvas.width = surface.width
        canvas.height = surface.height
        canvas.getContext('2d').drawImage(surface, 0, 0)
      }
      canvas.style.transformOrigin = (origin[0] * 100) / W + '% ' + (origin[1] * 100) / H + '%'
      append.append(canvas)
      this.parts.push({ canvas, ...motion })
    }
    this.stage.append(append)
    this.signature = signature
    if (this.played) return
    this.played = true
    if (repeated(this, true)) {
      // A stationary pointer and restored keyboard focus are not user gestures.
      this.silentUntil = performance.now() + 180
      return
    }
    if (canMove()) {
      for (const p of this.parts) {
        if (p.intro === still && p.start === 1) continue
        p.animation = p.canvas.animate(
          [
            { transform: p.intro, opacity: p.start },
            { transform: still, opacity: 1 },
          ],
          { duration: 570, delay: p.delay, easing: 'cubic-bezier(.18,.75,.24,1)', fill: 'backwards' },
        )
      }
    }
  }
  gesture() {
    if (
      !this.visible ||
      !canMove() ||
      performance.now() < this.silentUntil ||
      this.parts.some((p) => p.animation?.playState === 'running')
    )
      return
    for (const p of this.parts) {
      if (p.hover === still && p.peak === 1) continue
      const ease = 'cubic-bezier(.25,.63,.2,1)'
      p.animation = p.canvas.animate(
        [
          { transform: still, opacity: 1, easing: ease },
          { transform: p.hover, opacity: p.peak, offset: 0.44, easing: ease },
          { transform: still, opacity: 1 },
        ],
        { duration: 815, delay: p.delay * 0.52 },
      )
    }
  }
}
if (!customElements.get('desk-object')) customElements.define('desk-object', DeskObject)
