// 动画只对主动导航、键盘选择和用户操作播放。后台刷新始终不动阅读位置。
import { $, $$, h, state } from './ui.js'
const quiet = matchMedia('(prefers-reduced-motion: reduce)')
export function animated(){
  return !document.hidden && document.documentElement.dataset.motion!=='off' && !quiet.matches
}
const managed=new Set()
function stopMotion(){
  if(animated())return
  for(const anim of managed)anim.cancel()
  managed.clear()
}
quiet.addEventListener('change',stopMotion)
document.addEventListener('visibilitychange',stopMotion)
new MutationObserver(stopMotion).observe(document.documentElement,{attributes:true,attributeFilter:['data-motion']})
function move(node,frames,duration,delay=0){
  if(!node||!animated()||typeof node.animate!=='function')return
  const a=node.animate(frames,{duration,delay,easing:'cubic-bezier(.19,.76,.26,1)',fill:'backwards'})
  managed.add(a)
  a.onfinish=a.oncancel=()=>managed.delete(a)
}
export function markNavigation(){
  const old=$('#global .nav button.here')
  return old&&animated()?{go:old.dataset.v,box:old.getBoundingClientRect()}:null
}
export function glideNavigation(old){
  const next=$('#global .nav button.here')
  if(!old||!next||old.go===next.dataset.v||!animated())return
  const now=next.getBoundingClientRect()
  const zoom=now.width/Math.max(1,next.offsetWidth)
  if(!now.width||!old.box.width||!zoom)return
  const delta=old.box.left-now.left
  const rail=document.createElement('i')
  rail.className='nav-runner';rail.ariaHidden='true'
  next.appendChild(rail)
  const a=rail.animate([{transform:'translateX('+delta/zoom+'px) scaleX('+old.box.width/now.width+')'},{transform:'translateX(0) scaleX(1)'}],{duration:310,easing:'cubic-bezier(.16,.72,.26,1)'})
  managed.add(a)
  a.oncancel=a.onfinish=()=>{managed.delete(a);rail.remove()}
}
export function arrivePage(previous,back){
  const p=$('#page')
  if(!p||!animated())return
  if(p.dataset.entered===state.page&&previous===state.page){
    const parts={wx:'.wx-content',settings:'#setting-editor',reply:'#inbox-detail',review:'#work-content',source:'.connect-grid,#source-card,.extra-rows',library:'#library-body',plan:'#plan-list'}
    const selector=parts[state.page]
    if(selector)turnPanel($(selector,p),back?-1:1)
    return
  }
  p.dataset.entered=state.page
  const entries=state.page==='home'?$$('.hero-copy,.launch-pair,.daily-dock',p):
    state.page==='overview'?$$('.hero-copy,.stats,.columns',p):
    state.page==='wx'?$$('.wx-top,.wx-cards,.wx-stream',p):
    state.page==='review'?$$('#review-top,.review-body',p):
    $$('.headbar,.plan-layout,.channels-top,#source-card,.connect-grid,.extra-rows,.setting-layout,.inbox-columns,.zero-mail,.reply-metrics,#lib-tools,#library-body,.analysis-columns,.analysis-caps',p)
  if(!entries.length) entries.push(p.firstElementChild)
  for(const [k,node] of entries.entries()){
    if(!node)continue
    move(node,[{opacity:.58,transform:back?'translateX(-7px)':'translateY(8px)'},{opacity:1,transform:'none'}],290,k*22)
  }
}
export function turnPanel(node,direction=1){
  move(node,[{opacity:.38,transform:'translateX('+direction*7+'px)'},{opacity:1,transform:'none'}],204)
}
export function revealRows(host){
  if(!animated()||!host)return
  const rows=$$('.plan-item,.day-step,.pick-list>button,.job-row,.letter-item,.analysis-row',host).slice(0,7)
  rows.forEach((row,i)=>move(row,[{opacity:.6,transform:'translateY(5px)'},{opacity:1,transform:'none'}],204,i*19))
}
export function emblem(kind,cls='',when=''){
  return '<desk-object kind="'+h(kind)+'" aria-hidden="true" class="'+h(cls)+'"'+(when?' when="'+h(when)+'"':'')+'></desk-object>'
}
export function heading(kind,title,bits='',line='',props={}){
  return '<div class="heading desk-heading" data-object-trigger>'+
    (kind?emblem(kind,'heading-art',props.when):'')+
    '<div class="desk-title"><div class="title-items"><h1>'+h(title)+'</h1>'+bits+'</div>'+
    (line?'<p class="subtitle ellipsis" title="'+h(line)+'">'+h(line)+'</p>':'')+'</div></div>'
}
export function chartMotion(){
  if(!animated())return
  const plot=$('.analysis-chart')
  if(!plot)return
  const bars=$$('.vertical-bars button:not(.zero)>i',plot)
  const ring=$('.ring-parts',plot)
  if(ring)move(ring,[{opacity:.42,transform:'rotate(-99deg) scale(.95)'},{opacity:1,transform:'rotate(-90deg) scale(1)'}],338)
  else for(const [i,bar] of bars.entries()){
    bar.style.transformOrigin='center bottom'
    move(bar,[{opacity:.5,transform:'scaleY(.78)'},{opacity:1,transform:'scaleY(1)'}],245,Math.min(i,16)*7)
  }
}
export function changeNumbers(old){
  if(!old||!animated())return
  const now=$$('.stats .val strong')
  now.forEach((n,i)=>{
    if(old[i]!=null&&n.textContent!==old[i])
      move(n,[{opacity:.22,transform:'translateY(4px)'},{opacity:1,transform:'none'}],300)
  })
}
