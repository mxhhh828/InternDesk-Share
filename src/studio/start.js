import { state, $, region, ico, A, h, arrow, count, actions, jump, byId, toast } from './ui.js'
import { sheet, top } from './layers.js'
import { picker, rangeLabel, termNotice, inSeason } from './arrival.js'
import { mountFolio } from './folio-art.js'
import { watchHome } from './wxwatch.js'

export function moreMenu() {
  const links = [
    ['overview', 'chart', '数据总览', '今天的进度、来源排名和待办'],
    ['source', 'globe', '采集渠道', '网站、订阅、补充目录与异常'],
    ['insight', 'pie', '投递复盘', '对比渠道、申请与回信表现'],
  ]
  sheet({
    title: '更多工具',
    size: 'narrow',
    content:
      '<div class="module-list">' +
      links
        .map(
          ([key, icon, title, sub]) =>
            '<button ' +
            A('module-open', key) +
            '><i>' +
            ico(icon, 21) +
            '</i><span><b>' +
            title +
            '</b><small>' +
            sub +
            '</small></span>' +
            ico('right', 16) +
            '</button>',
        )
        .join('') +
      '</div>',
    start: '[data-go=module-open]',
  })
}
export function chatEmblem() {
  return '<span class="bubbles" aria-hidden="true"><i><b></b></i><i><b></b></i></span>'
}
function lead(d) {
  const a = d.arrival,
    s = d.stats
  const ready = a.saved
  const title = a.ended
    ? '请重新选择到岗时间'
    : !ready
      ? '什么时候可以到岗？'
      : !a.active
        ? '全部实习机会'
        : a.mode === 'custom'
          ? '自选到岗时间'
          : a.name + '实习'
  const note = a.active
    ? '可到岗日期' + (a.mode === 'custom' ? ' · ' + rangeLabel(a, true) : ' · ' + rangeLabel(a))
    : '按开始实习的日期筛选，未写明时间的岗位单独核对。'
  return (
    '<div class="launch-zone simple-launch"><section class="frame hero" data-scene="0"><div class="stage"><div id="hero-copy"><div class="hero-copy">' +
    '<div class="dateline"><time>' +
    Number(d.day.slice(5, 7)) +
    ' 月 ' +
    Number(d.day.slice(-2)) +
    ' 日，星期' +
    h(d.weekday) +
    '</time><span class="tiny-line"></span>' +
    '<button class="mode ' +
    (s.paused ? 'stop' : s.sending ? 'live' : 'dry') +
    '" ' +
    A('settings-tab', !s.mail ? 'account' : 'plan') +
    '><i class="dot"></i>' +
    h(s.ready) +
    (!s.mail ? ' · 连接邮箱' : '') +
    ico('right', 13) +
    '</button></div>' +
    '<h1>' +
    h(title) +
    '</h1><p>' +
    h(note) +
    (a.active
      ? ' <button class="term-inline" ' + A('term-pick') + '>调整' + ico('right', 13) + '</button>'
      : '') +
    '</p>' +
    picker(a) +
    '</div></div><div id="folio-art" aria-hidden="true"></div></div></section></div>'
  )
}
function inbox(d) {
  const w = d.wechat
  const todo = w.needs ? w.needs + ' 篇文章需补录' : w.pending ? w.pending + ' 篇文章待采集' : ''
  return `<section class="card gate wx-gate">
      <div class="gate-cap"><button ${A('page', 'wx')}>${chatEmblem()}<h2>微信收件台</h2>${ico('right', 16)}</button>
        <button class="fresh" ${A('wx-list', 'today')}>今日新增 <b>${w.today.length}</b></button>
      </div>
      ${watchHome(d.watch)}
      <div class="gate-foot">
        ${d.watch?.groups?.length || d.watch?.accounts?.length || d.watch?.busy ? arrow('wx-watch', '名单与定时') : arrow('wx-watch-probe', '检测微信')}
        ${todo ? arrow('wx-articles', todo) : arrow('page', '所有采集渠道', 'source')}
      </div>
    </section>`
}
function jobs(d) {
  const a = d.arrival
  const ready = d.jobs.filter(inSeason)
  const research = ready.filter((j) => j.priority).length
  const rows = a.active
    ? [
        ['match', '时间合适', a.counts.match],
        ['check', '时间待确认', a.counts.check],
        ['miss', '时间不符', a.counts.miss],
      ]
    : [
        ['live', '可处理岗位', a.total],
        ['focus', '其中优先岗', research],
        ['unsure', '未注明时间', ready.filter((j) => j.arrival.kind === 'unknown').length],
      ]
  const topTitle = a.active ? '本期岗位' : '岗位库'
  return (
    '<section class="card gate opening-gate"><div class="gate-cap"><button ' +
    A('page', 'library') +
    '><desk-object kind="library" aria-hidden="true" class="launch-file"></desk-object><h2>' +
    topTitle +
    '</h2>' +
    ico('right', 16) +
    '</button>' +
    '<span>共 ' +
    a.total +
    ' 份</span></div>' +
    '<div class="gate-tally">' +
    rows
      .map(
        ([k, label, n]) =>
          '<button ' +
          A(['match', 'check', 'miss'].includes(k) ? 'term-list' : 'launch-list', k) +
          ' class="' +
          k +
          '"><small><i class="dot"></i>' +
          label +
          '</small><b>' +
          n +
          '</b></button>',
      )
      .join('') +
    '</div>' +
    '<div class="gate-foot">' +
    (a.active ? arrow('launch-check', '核对合适的岗位') : arrow('term-pick', '按到岗时间筛选')) +
    arrow('term-list', '查看全部', 'all') +
    '</div></section>'
  )
}
function daily(d) {
  const tasks = [
    ['mail', '回信待办', d.counts['待办'] || 0, 'page', 'reply'],
    ['send', '投递队列', count('待发'), 'page', 'plan'],
    ['globe', '采集渠道', d.sourceCount, 'page', 'source'],
    ['chart', '数据总览', '', 'page', 'overview'],
  ]
  return (
    '<section class="daily-dock" aria-label="日常工作">' +
    tasks
      .map(
        ([icon, label, n, op, v]) =>
          '<button ' +
          A(op, v) +
          '>' +
          ico(icon, 18) +
          '<span>' +
          label +
          '</span>' +
          (n !== '' ? '<b>' + n + '</b>' : '') +
          ico('right', 14) +
          '</button>',
      )
      .join('') +
    '</section>'
  )
}
function quickSetup(d) {
  const s = d.stats
  const t = !s.mail
    ? '确认简历，连接邮箱'
    : !s.verified
      ? '验证收发邮箱'
      : !s.history
        ? '导入历史投递记录'
        : ''
  if (!t) return ''
  return (
    '<div class="assist-strip"><div>' +
    ico('shield', 17) +
    '<span>首次使用</span><i></i><span>' +
    t +
    '</span></div>' +
    arrow('settings-tab', '继续设置', 'health') +
    '</div>'
  )
}
export const start = {
  paint(change) {
    const d = state.data
    const old = $('#folio-art')
    const left = window.scrollY
    region().innerHTML =
      lead(d) +
      '<div class="frame page launch-inner">' +
      termNotice(d.arrival) +
      '<div class="launch-pair">' +
      inbox(d) +
      jobs(d) +
      '</div>' +
      daily(d) +
      quickSetup(d) +
      '</div>'
    const spot = $('#folio-art')
    if (old?.childNodes.length) spot.replaceWith(old)
    else mountFolio(spot)
    if (!change) window.scrollTo(0, left)
  },
}
actions({
  'module-open': (v) => {
    top()?.done()
    return jump(v)
  },
  'launch-list': (v) => {
    return jump('library', {
      mode: 'list',
      filters: {
        arrivalWindow: ['不限时间'],
        ...(v === 'focus' ? { level: ['优先岗'] } : v === 'unsure' ? { arrivalType: ['时间未注明'] } : {}),
      },
    })
  },
  'launch-check': () => {
    const ids = state.data.work.tasks.filter(
      (id) => byId(id)?.arrival?.status === 'match' && inSeason(byId(id)),
    )
    if (!ids.length) {
      if (!state.data.arrival.counts.match) toast('暂无时间合适的岗位，可查看待确认的岗位或补充 JD')
      return jump('library', { mode: 'list', filters: { arrivalWindow: ['时间合适'] } })
    }
    return jump('review', {
      scope: 'group',
      caption: '时间合适',
      order: 'keep',
      ids,
      id: ids[0],
      keepStep: true,
    })
  },
})
