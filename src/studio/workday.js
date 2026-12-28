// 今日安排取自正在使用的本机台账。打开或查看它都不会启动收发或采集。
import { $, A, act, actions, byId, count, h, ico, jump, labelDate, num, onKey, set, state, toast, fail } from './ui.js'
import { close, sheet, top } from './layers.js'
import { pending } from './round.js'

export function workdayButton() {
  const urgent = state.data.todo.some((x) => x.level === '急' && (/^跟进\//.test(x.target) || x.target === '岗/待核实'))
  return '<button type="button" class="today-trigger" ' + A('workday') +
    ' aria-haspopup="dialog" aria-label="今日安排" title="今日安排与交接  Ctrl + J">' +
    ico('list',17) + '<span>今日安排</span>' + (urgent ? '<i aria-hidden="true"></i>' : '') + '</button>'
}
function currentRows() {
  const d = state.data, s = d.stats, w = d.work, r = d.counts
  const rows=[]
  const handled = Object.keys(w.handled).length
  const today=d.trend[d.day] || {}
  const run=pending(d.round,w)
  const incoming=r['待办']||0
  const issues=d.todo.find(x=>x.target==='页/5')?.amount||0
  const needs=d.todo.find(x=>x.level==='急' && x.target.startsWith('跟进/'))
  const attention=d.channels.filter(x=>x.attention).length
  const nReady=count('待发')
  const important=set('待发').filter(id=>byId(id)?.priority).length
  function add(key,icon,title,detail,action,tone=''){
    rows.push({key,icon,title,detail,action,tone})
  }
  if (count('待核实')) add('verify','warn','先查 '+count('待核实')+' 份发送结果','对照已发送记录，避免重复投递。','去核实','red')
  if(incoming){
    const flags = ['面试','退信','未关联'].filter(k=>r[k]).map(k=>(k==='面试'?'面试或进度':k)+' '+r[k])
    add('inbox','mail','回信待办 '+incoming+' 条',flags.join('  ·  ')||'核对原信和归属，再登记下一步。','看回信',r['面试']||r['退信']?'red':'')
  }else if(!s.verified||!s.mail){
    add('account','mail',s.mail?'验证 163 邮箱':'连接 163 邮箱','用客户端授权码连接后，先同步历史投递。','去设置','amber')
  }else{
    add('inbox','mail',s.last&&!s.incomplete?'回信待办已清空':'检查历史和新回信',s.incomplete?'历史查信尚未完成。':s.last?'上次查信 '+labelDate(s.last):'进入回信页，核对邮箱状态。','看回信',s.last&&!s.incomplete?'green':'')
  }
  if(needs || s.events) add('schedule','calendar',needs?needs.title+' '+needs.amount+' 项':s.events+' 项跟进中',needs?.detail||'核对面试、笔试和补件时间。','看日程',needs?'red':'')
  if(!d.jobs.length&&!s.scan){
    add('channel','web','查看首次采集',d.active.includes('网页')?'新岗位会逐批加入岗位库。':'检查公开渠道，也可以直接补充群消息。','看渠道')
  }else{
    add(issues?'issues':'channel','web','今天新增 '+num(today.new||0)+' 条',
      (s.scan?'完整采集 '+labelDate(s.scan):'尚无完整采集记录')+
      (issues?'  ·  '+issues+' 项异常待看':attention?'  ·  '+attention+' 个入口需留意':''),
      issues?'看异常':'看渠道',issues||attention?'amber':'')
  }
  if(run.length){
    add('resume','edit','继续上轮 · 还剩 '+run.length+' 个',d.round.name+'  ·  '+(byId(d.round.at)?.role||'回到上次的位置'),'继续核对')
  }else if(w.tasks.length){
    add('group','edit','核对岗位 · '+w.tasks.length+' 个可处理',
      (w.focus.length?'优先 '+w.focus.length+' 个  ·  ':'')+'今天已核对 '+handled+' 个','选择分组')
  }else add('library','jobs','岗位库',w.later.length?w.later.length+' 个已留到明天':'当前没有需要核对的岗位。','看岗位')
  add('plan','clock',nReady?'投递队列 · '+nReady+' 份待发':'查看投递安排',
    (important?'优先 '+important+' 份  ·  ':'')+s.ready+(s.next?'  ·  '+s.next:''),'看预演',s.paused?'amber':'')
  return rows
}
const routes={
  verify:()=>jump('review',{scope:'待核实'}),
  account:()=>jump('settings',{tab:'account'}),
  inbox:()=>jump('reply',{filter:'待办'}),
  schedule:()=>{
    const x=state.data.todo.find(x=>x.level==='急'&&x.target.startsWith('跟进/'))
    return jump('reply',{agenda:x?.target?.slice(3)||'进行中'})
  },
  channel:()=>jump('source',{tab:'all'}),
  issues:()=>jump('source',{tab:'issues'}),
  library:()=>jump('library'),
  resume:()=>pending(state.data.round,state.data.work).length?act['start-round']('resume'):act['choose-round'](),
  group:()=>act['choose-round'](),
  plan:()=>jump('plan'),
  handover:()=>act.digest(),
  add:()=>act.add(),
}
function drawRows() {
  const here=state.page
  const selected={review:['resume','group'],reply:['inbox','schedule'],plan:['plan'],source:['channel','issues'],library:['library'],settings:['account']}[here]||[]
  return currentRows().map(({key,icon,title,detail,action,tone})=>
    '<button type="button" class="day-step" '+A('day-go',key)+'>'+
      '<span class="dotbox '+tone+'">'+ico(icon,18)+'</span>'+
      '<span class="fill"><b class="ellipsis">'+h(title)+'</b><small class="ellipsis" title="'+h(detail)+'">'+h(detail)+'</small></span>'+
      '<span class="step-jump'+(selected.includes(key)?' on-page':'')+'">'+h(action)+ico('right',14)+'</span></button>').join('')
}
function workday() {
  if(top())return
  const d=state.data
  sheet({
    title:'今日安排',
    hint:Number(d.day.slice(5,7))+' 月 '+Number(d.day.slice(8))+' 日  ·  星期'+d.weekday+'  ·  北京时间 '+d.time,
    size:'day-sheet',
    start:'.day-step',
    object:'handoff',
    content:'<div class="day-steps">'+drawRows()+'</div>',
    footer:'<button class="btn fine" '+A('day-go','add')+'>'+ico('plus')+'补充 JD</button><i class="fill"></i><button class="btn main" '+A('day-go','handover')+'>'+ico('copy')+'今日交接</button>'
  })
}
actions({
  workday,
  'day-go':async (which)=>{
    if(!top()?.shade.classList.contains('day-sheet'))return
    close()
    if(!routes[which])return toast('请重新打开今日安排')
    return await routes[which]()
  }
})
onKey.push((e)=>{
  if(!top()&&e.ctrlKey&&!e.altKey&&!e.shiftKey&&e.key.toLowerCase()==='j'){
    e.preventDefault()
    if(!e.repeat)Promise.resolve().then(workday).catch(fail)
    return true
  }
  return false
})
export function updateWorkday(){
  const card=$('.day-steps')
  if(!card)return
  const old=$('.day-step:focus',card)?.dataset.v
  const next=drawRows()
  if(card.dataset.snapshot===next)return
  card.dataset.snapshot=next
  card.innerHTML=next
  if(old)$('[data-go="day-go"][data-v="'+CSS.escape(old)+'"]',card)?.focus({preventScroll:true})
}
