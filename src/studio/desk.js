import {
  state,
  $,
  h,
  ico,
  A,
  actions,
  rpc,
  toast,
  setData,
  hooks,
  region,
  jump,
  refresh,
  fail,
} from './ui.js'
import { top } from './layers.js'
import { act, btn, iconbtn, onKey } from './ui.js'
import './stationery.js'
import './objects.js'
import { workdayButton, updateWorkday } from './workday.js'
import { markNavigation, glideNavigation, arrivePage } from './movement.js'
import './add.js'
import './writing.js'
import './rules.js'
import { closeDesk } from './commands.js'
import { assistantButton, lockAssistantDisplay } from './assistant.js'
import { sourcePane } from './source.js'
import { plan } from './plan.js'
import { settings } from './settings.js'
import { reply } from './reply.js'
import { insight } from './insight.js'
import { review } from './review.js'
import { home } from './home.js'
import { library } from './library.js'
import { start, moreMenu } from './start.js'
import { wx } from './wx.js'
const nav = [
  ['home', '工作台', 'home'],
  ['wx', '微信', 'mail'],
  ['library', '岗位', 'jobs'],
  ['plan', '投递', 'send'],
  ['reply', '回信', 'mail'],
  ['more', '更多', 'more'],
]
const panes = { home:start, wx, overview:home, review, library, plan, settings, reply, insight, source: sourcePane }
const history = [],
  future = []
let moving = false
const titleFor = (page) => (page === 'review' ? '岗位核对' : nav.find(([key]) => key === page)?.[1] || ({source:'渠道',insight:'复盘',overview:'数据总览'})[page] || '设置')
function capture() {
  const p = state.page
  return {
    page: p,
    params: panes[p]?.capture?.() || {},
    scroll: window.scrollY,
    list: $('.letter-scroll')?.scrollTop || 0,
    note: $('.read-body')?.scrollTop || 0,
    side: $('.ref-scroll')?.scrollTop || 0,
    jobs: $('#work-list')?.scrollTop || 0,
    table: {
      group: state.group,
      sort: state.sort,
      direction: state.direction,
      screen: state.screen,
      hero: state.hero,
    },
  }
}
function arrows() {
  if (!history.length && !future.length) return ''
  return `<div class="history-arrows">${iconbtn('previous-view', history.length ? '返回' + titleFor(history.at(-1).page) + '  Alt + ←' : '没有上一步', 'left', '', null, history.length ? '' : 'disabled')}
 ${iconbtn('next-view', future.length ? '前往' + titleFor(future.at(-1).page) + '  Alt + →' : '没有下一步', 'right', '', null, future.length ? '' : 'disabled')}</div>`
}
function header() {
  const d = state.data
  const oldTab=markNavigation()
  const headerFocus=document.activeElement?.closest('#global [data-go]')
  const oldButton=headerFocus?.dataset.go
  const oldValue=headerFocus?.dataset.v
  document.body.dataset.page = state.page
  const active = state.page === 'review' ? 'library' : ['source','insight','overview'].includes(state.page)?'more':state.page
  const mode = state.page === 'settings' ? 'active' : ''
  $('#global').innerHTML = `<nav class="frame" aria-label="主导航">
 <div class="row"><button class="logo" aria-label="投递台，返回工作台" data-go="page" data-v="home" title="返回工作台"><img width="34" height="34" src="mark.svg" alt=""><span>投递台</span></button></div>
 <div class="nav">${nav.map(([page, label]) => `<button class="${active === page ? 'here' : ''}" ${A('page', page)} ${active === page ? 'aria-current="page"' : ''}>${label}${page==='more'?ico('down',12):''}${page === 'reply' && d.counts['待办'] ? '<i class="count">' + d.counts['待办'] + '</i>' : ''}</button>`).join('')}</div>
 <div class="row global-tools">${arrows()}${assistantButton()}${workdayButton()}<button class="searchbtn" data-go="search" title="搜索岗位和功能  Ctrl + K">${ico('search', 17)}<span>搜索</span><kbd>Ctrl K</kbd></button>
 <button class="circlebtn ${mode}" ${A('page', 'settings')} title="个人资料与设置" aria-label="设置">${ico('gear', 18)}</button>${btn('add','补充 JD','plus','newjd',null,'title="补充 JD  Ctrl + N" aria-label="补充 JD"')}</div></nav>`
  if(oldButton){
    const replacement=Array.from(document.querySelectorAll('#global [data-go]')).find(x=>x.dataset.go===oldButton&&x.dataset.v===oldValue)
    replacement?.focus({preventScroll:true})
  }
  glideNavigation(oldTab)
  updateWorkday()
}
function rememberScroll() {
  document.body.toggleAttribute('data-scrolled', window.scrollY > 5)
}
window.addEventListener('scroll', rememberScroll, { passive: true })
let ticket = 0
function paint(change = false) {
  header()
  const pane = panes[state.page] || home
  return pane.paint(change)
}
hooks.jump = async (page, params = {}, direction = 0) => {
  if (moving) return
  const fromHistory = direction === -1 ? history : future
  const recovery = direction ? fromHistory.at(-1) : null
  if (direction && !recovery) return
  if (recovery) {
    page = recovery.page
    params = { ...recovery.params, replay: true }
  }
  const next = panes[page]
  if (!next) return toast('请在主菜单打开此项')
  moving = true
  try {
    const last = capture()
    if ((await panes[state.page]?.leaving?.()) === false) return
    if (direction) fromHistory.pop()
    const trail = direction === -1 ? future : history
    if (!direction) future.length = 0
    if (direction || page !== last.page || params.keepStep) {
      trail.push(last)
      if (trail.length > 25) trail.shift()
    }
    state.page = page
    const enterWith = { ...params, from: last.page }
    if(page==='library')enterWith.reviewAnchor=last.page==='review'&&!last.params.round?Number(last.params.id||0):0
    await next.enter?.(enterWith)
    if (recovery) Object.assign(state, recovery.table)
    await paint(true)
    arrivePage(last.page, direction===-1)
    window.scrollTo(0, recovery?.scroll || 0)
    if (recovery) {
      for (const [selector, value] of [
        ['.letter-scroll', recovery.list],
        ['.read-body', recovery.note],
        ['.ref-scroll', recovery.side],
        ['#work-list', recovery.jobs],
      ]) {
        const node = $(selector)
        if (node) node.scrollTop = value
      }
    }
  } finally {
    moving = false
  }
}
hooks.back = () => (history.length ? hooks.jump(null, {}, -1) : jump('home'))
hooks.forward = () => hooks.jump(null, {}, 1)
hooks.openLibrary = () =>
  state.page === 'review' && history.at(-1)?.page === 'library' ? hooks.back() : jump('library')
actions({ 'previous-view': hooks.back, 'next-view': hooks.forward })
onKey.push((e) => {
  if (top() || !e.altKey || !['ArrowLeft', 'ArrowRight'].includes(e.key)) return false
  e.preventDefault()
  if (!e.repeat) (e.key === 'ArrowLeft' ? hooks.back() : hooks.forward()).catch(fail)
  return true
})
document.addEventListener('mouseup', (e) => {
  if (!top() && (e.button === 3 || e.button === 4)) {
    e.preventDefault()
    ;(e.button === 3 ? hooks.back() : hooks.forward()).catch(fail)
  }
})
hooks.refresh = async (data) => {
  const index = ++ticket
  const snap = data || (await rpc('view', { days: state.day }))
  if (index !== ticket) return
  setData(snap)
  await paint()
}
hooks.event = async (msg) => {
  if (msg.event === 'ping') {
    const isDay = msg.where === 'agenda'
    toast(
      msg.amount + (isDay ? ' 项跟进到了提醒时间' : ' 条新回信线索'),
      false,
      btn('tray-shortcut', '查看', '', 'sm', msg.where),
    )
  }
  if (msg.event === 'ai-locked') lockAssistantDisplay()
  if (msg.event === 'tray-action') await shortcut(msg.key)
  if (msg.event === 'changed') await refresh()
  if (msg.event === 'message') toast(msg.text, msg.bad)
  if (msg.event === 'close-request') await closeDesk()
}
async function shortcut(key) {
  if (top()) return toast('先完成当前操作，再打开其他工具。')
  if (key === 'assistant') return act.assistant()
  if (key === 'workday') return act.workday()
  if (key === 'handover') return act.digest()
  if (key === 'add') return act.add()
  if (key === 'agenda') return jump('reply', { agenda: '进行中' })
  if (key === 'reply' || key === 'plan' || key === 'wx') return jump(key)
}
actions({ 'tray-shortcut': shortcut })
actions({
  page: (page) => (page === 'more'?moreMenu():page === 'library' ? hooks.openLibrary() : jump(page)),
  period: async (days) => {
    state.day = Number(days)
    state.screen = 0
    await refresh()
  },
})
async function init() {
  await refresh()
  await rpc('loaded')
}
init().catch((e) => {
  fail(e)
  region().innerHTML = `<div class="opening"><img width="38" src="mark.svg" alt=""><h2>无法打开本机记录</h2><p>${h(e.message)}</p><button class="btn main" data-go="classic">切换到兼容窗口</button></div>`
})
