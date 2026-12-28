import { $, $$, h, ico, btn, iconbtn, arrow, A, select, byId, act, actions, hooks, onKey, rpc, toast, fail, jump, state } from './ui.js'
import { assistantLibraryIds } from './library.js'
import { top, sheet, copy, closeAll } from './layers.js'
import { activeApplication, flush, putAssistantDraft, canUndoAssistant, undoAssistant } from './review.js'
import { linkName, providers, viaAPI, pendingTask, requestAI, stopRequest, wipeVault } from './ai_settings.js'

const mark = '<desk-loading kind="mark"></desk-loading>'
const templates = {check:'帮我核对投递要求',write:'润色求职信',reply:'梳理这封回信',day:'梳理今天的安排',handover:'拟一份交接文字',ask:'分析当前问题'}
const routePage = {library:'library',plan:'plan',insight:'insight',source:'source',settings:'settings'}
const routeBox = {review:'tasks',priority:'focus',soon:'soon',verify:'待核实'}
const routeMail = {reply:'待办',interview:'面试',bounce:'退信'}
const privacy = '只在当前窗口保留对话，锁定或退出后清空。'
let desk=null, parked=null, thread=[], input='', mode='local', running=null, counter=0
const pane=()=>$('#assistant-panel')
const alive=x=>desk===x && x.box.shade.isConnected && !!pane()
const letter=()=>activeApplication()
const safeId=v=>Number.isSafeInteger(v)&&v>0&&byId(v)
export function assistantButton(){
  return '<button class="assistant-trigger" '+A('assistant')+' title="AI 助手  Ctrl + Shift + A" aria-label="AI 助手" aria-haspopup="dialog">'+mark+'<span>AI 助手</span></button>'
}
export function lockAssistantDisplay(){
  if(desk){
    if(desk.box.shade.isConnected)closeAll()
  }
  stopRequest(running)
  thread=[]; mode='local'; input=''; running=null; desk=null; counter++
  parked=null
  wipeVault()
}
window.addEventListener('desk-ai-lock',lockAssistantDisplay)
function context(x){
  const job=letter()
  const quick=job && !running && !x.preparing && !x.ticket && thread.length
  const tools=quick?arrow('ai-suggest','核对要求','check:核对要求','jobs')+
    (job.canWrite?arrow('ai-suggest','润色','write:润色','spark'):''):''
  if(job)return '<div class="ai-context" title="'+h(job.role)+'">'+ico('jobs',15)+'<span class="ellipsis">#'+job.id+'　'+h(job.role)+'</span>'+tools+(canUndoAssistant()&&!running&&!x.ticket&&!x.preparing?arrow('ai-undo','撤销上次润色',null,'undo'):'')+'</div>'
  if(x.ids?.length && !x.ticket && !running && !x.preparing)return '<div class="ai-context">'+ico('jobs',15)+'<span class="ellipsis">当前岗位视图 · '+(x.ids.length===2000?'前 ':'')+x.ids.length+' 个岗位</span>'+arrow('ai-compare','比较这批岗位',null,'spark')+'</div>'
  return ''
}
function chips(){
  const job=letter()
  const hints=job? [
      ['check','核对岗位要求','review'],
      ...(job.canWrite?[['write','润色求职信','spark']]:[]),
      ['query','核对这份申请的风险','info'],
    ] : [
      ['query','今天先做什么','calendar'],['query','哪些岗位临期','clock'],
      ...(state.page==='wx'?[['query','微信今天收到哪些岗位','chat'],['query','时间待确认','search']]:
        state.page==='home'||state.page==='library'?[['query',state.data.arrival?.mode==='summer'?'暑期投研':'寒假行研','search'],['query','微信今天收到哪些岗位','chat']]:
        [['query','上海 卖方 券商 行研','search'],['query','本周统计','chart']]),
    ]
  if(!job)hints.push(['handover','AI 整理交接','edit'])
  return hints.map(([task,label,icon])=>btn('ai-suggest',label,icon==='review'?'jobs':icon,'ai-chip sm',task+':'+label)).join('')
}
function intro(){
  const job=letter()
  return '<div class="ai-intro"><div class="ai-star">'+mark+'</div><h2>'+(job?'这份申请，想先看哪里？':'今天从哪件事开始？')+'</h2>'+
    '<p>'+(job?'对照原文，或只改一段求职信。':'先查本机台账，也可以选一个外部助手深入分析。')+'</p>'+
    '<div class="ai-suggestions">'+chips()+'</div></div>'
}
function notice(x){
  if(!x.error)return ''
  return '<aside class="ai-problem" role="alert"><div class="row">'+ico('warn',16)+'<b>'+h(x.error)+'</b></div><div class="row">'+
    arrow('ai-vault','连接设置',null,'gear')+arrow('ai-setup-copy','复制接入提示词',null,'copy')+
    (x.ticket&&mode!=='handoff'?arrow('ai-switch','改用手动接力','handoff','arrow'):'')+'</div></aside>'
}
function preview(x){
  const t=x.ticket
  const rows=Object.entries(JSON.parse(t.preview))
  const ready=x.status
  const profile=ready.vault.profiles[mode]
  const method=viaAPI(mode)?(ready.vault.unlocked&&profile?.source?'':'请先解锁保险箱并保存 '+linkName(mode)+' 的密钥。'):mode==='codex'&&!ready.codex?'这台电脑尚未检测到 Codex 命令行。':''
  const manual=mode==='handoff'
  const selectable=t.options.length>1
  return '<section class="ai-preview"><div class="ai-preview-top"><span class="ai-small">'+ico('lock',14)+' 发送前预览</span>'+
      (selectable?select('ai-paragraph',t.options.map((s,i)=>[i,'第 '+(i+1)+' 段 · '+s]),t.selection,'选择润色段落'):'')+'</div>'+
    '<h3>'+h(t.title)+'</h3><p>'+h(rows.find(([k])=>k==='要求')?.[1]||'')+'</p>'+
    '<div class="ai-outbound">'+rows.filter(([k])=>!['任务','要求','字数参考'].includes(k)).map(([k,v])=>
      '<div class="ai-data"><b>'+h(k)+'</b><p class="select">'+h(v)+'</p></div>').join('')+'</div>'+
    (manual?'<div class="relay-steps"><b>用其他助手处理</b><p>先复制任务，粘贴到 Codex 或 WorkBuddy。把完整答复粘回下方，也可只粘贴'+(t.task==='write'?'润色后的一个自然段':'纯文字答复')+'。</p>'+
       btn('ai-relay','复制这次任务','copy','sm')+'<textarea id="ai-paste" maxlength="38000" autocomplete="off" spellcheck="false" rows="3" placeholder="在这里粘贴答复" aria-label="粘贴外部助手答复">'+h(x.pasted||'')+'</textarea></div>':
     '<div class="ai-boundary">'+ico('info',16)+'<span>'+h(method || ('请检查上方信息，敏感字段已尽量隐去。'+(viaAPI(mode)?'将交给 '+linkName(mode)+' · '+profile.model+'，本次可能计费。':'使用当前设备的 Codex 额度。')))+' 不会发送简历文件。</span></div>')+
    notice(x)+'</section>'
}
function viewActions(data,index){
  return (data.actions||[]).map((x,k)=>btn('ai-route',x.label,'arrow','sm ai-action',index+'.'+k)).join('')
}
function comparison(item,index){
  // Links only come from the local query. Never interpret model or pasted text as an action.
  if(item.mode!=='local'||!item.params?.ids)return ''
  const a=item.data
  const lines=a.text.split('\n'), row=[], detail=[]
  for(let i=0;i<lines.length;i++){
    const line=lines[i]
    const match=line.match(/^(\d+)\.\s*#(\d+)\s+(.+)$/)
    const key=match?a.actions.findIndex(p=>p.kind==='job'&&p.id===Number(match[2])):-1
    if(key===-1 || i+1===lines.length){detail.push(line);continue}
    const [tags,...steps]=lines[++i].split('。')
    row.push('<button class="ai-choice" '+A('ai-route',index+'.'+key)+'>'+
      '<span class="ai-rank">'+h(match[1])+'</span><span class="ai-role">'+
      '<b>'+h(match[3])+'</b><small>#'+h(match[2])+' · '+h(tags)+'</small></span><span class="ai-next">'+h(steps.join('。').replace(/。$/,''))+'</span>'+ico('arrow',15)+'</button>')
  }
  if(!row.length||row.length!==a.actions.filter(p=>p.kind==='job').length)return ''
  return '<p class="ai-compare-intro">'+h(detail[1]||detail[0])+'</p>'+
    '<div class="ai-choices">'+row.join('')+'</div>'+
    '<p class="ai-footnote select">'+h(detail[0])+' '+h(detail.slice(2).join(' '))+'</p>'
}
function turn(item,index){
  const a=item.data, recent=index===thread.length-1
  const table=comparison(item,index)
  let draft=''
  if(a.draft){
    const can=recent && !item.applied && !item.undo && !item.stale && a.id===letter()?.id
    draft='<div class="ai-diff"><div><small>原文</small><p class="select">'+h(a.before)+'</p></div>'+
      '<div><small>建议替换</small><p class="select">'+h(a.draft)+'</p></div></div>'+
      '<p class="ai-footnote">请核实经历与措辞。只替换这一段，标题、收件人、附件和投递状态保持原样。</p>'+
      (can&&!item.editing?'':'<div class="ai-buttons">'+btn('ai-copy','复制新段落','copy','sm','draft.'+index)+
      (item.undo?'<span class="ai-status">已撤销</span>':item.applied?'<span class="ai-status ok">已应用到暂存稿</span>':can?btn('ai-apply','应用到本岗草稿','check','sm main',index):'')+'</div>')
  }
  return '<article class="ai-exchange">'+(!table && item.q && item.q!==a.title ?'<div class="ai-question select">'+h(item.q)+'</div>':'')+
    '<div class="ai-answer"><div class="split"><span class="ai-author">'+mark+' '+h(linkName(item.mode))+'</span>'+
    arrow('ai-copy','复制答复','answer.'+index,'copy')+'</div>'+
    '<h3>'+h(a.title)+'</h3>'+(table||'<p class="select">'+h(a.text)+'</p>')+
    (a.points?.length?'<ul class="select">'+a.points.map(s=>'<li>'+h(s)+'</li>').join('')+'</ul>':'')+
    (a.blocked?'<p class="ai-guard">'+ico('lock',15)+h(a.blocked)+'</p>':'')+draft+
    '<div class="ai-buttons">'+(table?viewActions({actions:a.actions.slice(0,1)},index):viewActions(a,index))+
      (recent && item.mode==='local'?btn('ai-more','请外部助手分析','spark','sm fine'):'')+
      (recent && a.task==='write' && (!a.draft || item.stale || item.editing) && !item.applied && a.id===letter()?.id ?btn('ai-redraft','换个写法','refresh','sm fine'):'')+
    '</div></div></article>'
}
function turnList(){
  return thread.length?thread.map(turn).join(''):intro()
}
function updateMode(x){
  const picker=$('#ai-mode')
  if(!picker)return
  picker.value=mode
  picker.disabled=!!running || !!x.preparing
  if($('#ai-hint'))$('#ai-hint').textContent= mode==='local'?'只查本机，不联网':mode==='handoff'?'复制任务，粘贴答复':'先预览，再交给 '+linkName(mode)
  if($('#ai-ask'))$('#ai-ask').placeholder=mode==='local'?'例如，帮我找北京的买方投研实习':'说说希望助手重点看什么…'
  const b=$('#ai-submit')
  if(b)b.title=mode==='local'?'查询本机 · Enter':'预览任务 · Enter'
}
function compose(x){
  const t=x.ticket
  const combo=select('ai-mode',t?providers.slice(1):providers,mode,'选择助手')
  if(running||x.preparing)return '<div class="split ai-stopping"><span>可以随时停止，原稿不会改变。</span>'+btn('ai-stop','停止等待','close','sm')+'</div>'
  if(t){
    const profile=x.status.vault.profiles[mode]
    const can=viaAPI(mode)?profile?.source:mode==='codex'?x.status.codex:true
    const bill=profile?.source?'<span class="ai-cost ellipsis" title="'+h(profile.model)+'">'+h(profile.model)+' · 可能计费</span>':''
    return '<div class="ai-sendbar">'+arrow('ai-back','返回',null,'left')+combo+bill+'<i class="fill"></i>'+ 
      (mode==='handoff'?btn('ai-import','预览答复','arrow','main'):can?btn('ai-send','发给 '+(mode==='codex'?'Codex':mode==='api'?'OpenAI':linkName(mode)),'arrow','main'):
      btn('ai-vault','去连接','gear','main'))+'</div>'
  }
  const item=thread.at(-1),recent=item?.data
  if(recent?.draft && recent.id===letter()?.id && !item.stale && !item.applied && !item.editing && !item.undo){
    const i=thread.length-1
    return '<div class="ai-commit">'+arrow('ai-followup','继续提问',null,'edit')+
      arrow('ai-copy','复制新段落','draft.'+i,'copy')+'<i class="fill"></i>'+
      btn('ai-redraft','换个写法','refresh','sm fine')+btn('ai-apply','应用到本岗草稿','check','main',i)+'</div>'
  }
  return '<div class="ai-composer"><textarea id="ai-ask" autocomplete="off" spellcheck="false" maxlength="1200" rows="2" aria-label="输入问题">'+h(input)+'</textarea>'+
    '<div class="row">'+combo+'<span id="ai-hint" class="dim fill"></span>'+
      (recent?.token&&mode!=='local'?'<label class="ai-follow"><input type="checkbox" id="ai-include" checked />带上上一轮</label>':'')+
      '<button class="ai-send" id="ai-submit" data-go="ai-question" aria-label="提交问题">'+ico('arrow',19)+'</button></div></div>'
}
function draw(x, focus='', keep=false){
  if(!alive(x))return
  const page=pane(), previous=x.scroll??page.scrollTop
  const busy=running||x.preparing
  const content=busy?'<div class="agent-wait"><desk-loading kind="agent" label="'+h(x.preparing?'整理本机材料':linkName(mode)+' 正在处理')+'"></desk-loading><small id="agent-elapsed"></small></div>':
    x.ticket?preview(x):turnList()+notice(x)
  page.innerHTML=context(x)+content
  $('#assistant-bottom').innerHTML=compose(x)
  updateMode(x)
  const scrollToEnd=!!thread.length&&!x.ticket&&!busy
  if(focus)($(focus)||$('#assistant-bottom [data-go=ai-apply]'))?.focus({preventScroll:true})
  page.scrollTop=keep?previous:scrollToEnd?(x.error?page.scrollHeight:Math.max(0,$$('.ai-exchange',page).at(-1)?.offsetTop-page.offsetTop-8)||0):0
  if(!keep&&scrollToEnd&&thread.at(-1)?.params?.ids&&!x.error){
    const latest=$$('.ai-exchange',page).at(-1)
    if(latest)page.scrollTop=Math.max(0,latest.offsetTop-8)
  }
  if(x.error)$('.ai-problem',page)?.scrollIntoView({block:'nearest'})
  x.scroll=null
  const ask=$('#ai-ask')
  if(ask){
    ask.addEventListener('input',()=>{input=ask.value})
    ask.addEventListener('keydown',e=>{
      if(e.key==='Enter'&&!e.isComposing&&e.keyCode!==229&&!e.shiftKey){
        e.stopPropagation();e.preventDefault();if(!e.repeat)$('#ai-submit').click()
      }
    })
  }
  const pick=$('#ai-mode')
  if(pick)pick.onchange=()=>switchMode(pick.value)
  const pc=$('#ai-paragraph')
  if(pc)pc.onchange=()=>prepare(x,{...x.params,selection:Number(pc.value)})
  const paste=$('#ai-paste')
  if(paste)paste.oninput=()=>{x.pasted=paste.value}
}
function switchMode(value){
  const x=desk
  if(!x||running||x.preparing||!providers.some(([k])=>k===value))return
  mode=value
  x.error=''
  draw(x,x.ticket?'#ai-mode':'#ai-ask',true)
}
function finish(x,answer,via,q){
  if(!alive(x))return
  thread.push({q,data:answer,mode:via,params:x.params})
  if(thread.length>6)thread.shift()
  x.error='';x.pasted='';input='';x.ticket=null;x.params=null
  draw(x,'#ai-ask')
}
async function prepare(x,p){
  if(!x?.status||!alive(x)||running||x.preparing)return
  if(mode==='local')mode=x.status.preferred==='local'?'handoff':x.status.preferred
  const key=++counter
  x.error='';x.preparing=true;x.pasted=''
  const page=pane()
  const wait=setTimeout(()=>{if(key===counter&&alive(x)&&x.preparing)draw(x)},220)
  try{
    if(state.page==='review')await flush()
    if(key!==counter||!alive(x))return
    const t=await rpc('ai-prepare',p)
    if(key!==counter||!alive(x))return
    if(thread.at(-1)?.data.draft)thread.at(-1).stale=true
    x.ticket=t;x.params=p
  }catch(e){
    if(key===counter)x.error=e.message
  }finally{
    clearTimeout(wait)
    if(key===counter&&alive(x)){
      x.preparing=false
      draw(x)
      if(x.ticket && mode==='handoff')page.querySelector('[data-go=ai-relay]')?.focus({preventScroll:true})
    }
  }
}
async function ask(text,local=false){
  const x=desk
  if(!x||x.preparing||running||x.ticket)return
  const q=(text||'').trim()
  if(!q)return $('#ai-ask')?.focus()
  const id=letter()?.id||0
  if(local||mode==='local'){
    x.error=''
    x.params=null
    x.preparing=true
    try{
      if(id)await flush()
      const result=await rpc('ai-local',{text:q,id})
      x.preparing=false
      finish(x,result,'local',q)
    }catch(e){
      x.preparing=false;x.error=e.message;draw(x)
    }
  }else{
    const prior=$('#ai-include')?.checked?thread.at(-1)?.data.token:''
    await prepare(x,{task:'ask',text:q,id,prior:prior||''})
  }
}
async function open(task,options={}){
  if(top())return
  if(!options.revisit && parked){
    parked=null; pendingTask()
    $('.vault-return')?.remove()
  }
  if(!Object.hasOwn(templates,task))task=''
  const box=sheet({
    title:'AI 助手',size:'assistant-dialog',stay:true,
    content:'<div id="assistant-panel"><desk-loading kind="inline" label="读取助手状态"></desk-loading></div>',
    footer:'<div id="assistant-bottom"></div>',
  })
  const x=desk={box,ids:assistantLibraryIds(),status:null,error:'',ticket:null,preparing:false,pasted:''}
  const head=$('.sheetheading .fill',box.shade)
  head.className='fill ai-head'
  head.innerHTML='<div class="row ai-brand">'+mark+'<h2>AI 助手</h2></div><i class="fill"></i>'+
    iconbtn('ai-clear','清空此窗口的助手记录','refresh')+iconbtn('ai-vault','AI 与保险箱','gear')
  head.title=privacy
  box.ok.then(()=>{
    if(desk===x){
      stopRequest(running)
      desk=null;running=null;counter++
    }
  })
  try{
    if(state.page==='review')await flush()
    x.status=await rpc('ai-status')
    if(!alive(x))return
    if(options.revisit){
      const {provider,params}=options.revisit
      const usable=provider==='codex'?x.status.codex:!!x.status.vault.profiles[provider]?.source
      mode=usable?provider:x.status.preferred
      await prepare(x,params)
    }else if(task){
      mode=x.status.preferred==='local'?'handoff':x.status.preferred
      const p={task,text:''}
      if(task==='reply'){p.uid=options.uid;p.version=options.version}
      if(task==='check'||task==='write')p.id=letter()?.id
      await prepare(x,p)
    }else{
      mode='local'
      draw(x,'#ai-ask')
    }
  }catch(e){
    if(!alive(x))return
    pane().innerHTML='<div class="ai-problem">'+h(e.message)+'</div>'+btn('ai-setup-copy','复制接入提示词','copy','sm')
  }
}
async function submit(manual){
  const x=desk
  if(!x?.ticket||x.preparing||running)return
  const t=x.ticket
  const q=t.user||templates[t.task]
  x.error=''
  if(manual){
    if(!x.pasted.trim())return $('#ai-paste')?.focus()
    try{finish(x,await rpc('ai-import',{token:t.token,text:x.pasted}),'handoff',q)}
    catch(e){x.error=e.message;draw(x,'#ai-paste')}
    return
  }
  if(mode!=='codex'&&!viaAPI(mode))return
  const started=performance.now()
  const run=running={provider:mode}
  draw(x)
  const timer=setInterval(()=>{
    if(!alive(x)||run!==running)return clearInterval(timer)
    const sec=Math.floor((performance.now()-started)/1000)
    if($('#agent-elapsed')&&sec>0)$('#agent-elapsed').textContent='已等待 '+sec+' 秒'
  },1000)
  try{
    const data=await requestAI('ai-start',{provider:mode,model:x.status.vault.profiles[mode]?.model,token:t.token,preview:t.preview,confirmed:true},run)
    if(!data||!alive(x)||running!==run)return
    running=null
    x.status=data.status
    finish(x,data.result,run.provider,q)
  }catch(e){
    if(alive(x)&&running===run){
      running=null;x.error=e.message
      draw(x)
    }
  }finally{clearInterval(timer)}
}
async function route(item){
  if(!item || !desk)return
  const k=item.kind, id=item.id
  const page=Object.hasOwn(routePage,k)?routePage[k]:null
  const scope=Object.hasOwn(routeBox,k)?routeBox[k]:null
  const filter=Object.hasOwn(routeMail,k)?routeMail[k]:null
  const ids=k==='group'&&Array.isArray(item.ids)?item.ids.filter(safeId).slice(0,100):[]
  if(['job','proof','write'].includes(k)&&!safeId(id)||k==='group'&&!ids.length)return toast('岗位范围已变，请刷新后重查。')
  desk.box.done()
  await Promise.resolve()
  if(page)return jump(page)
  if(scope)return jump('review',{scope})
  if(filter)return jump('reply',{filter})
  if(k==='group')return jump('review',{scope:'group',ids,caption:'助手筛选',order:'keep',id:ids[0]})
  if(['job','proof','write'].includes(k)){
    if(k!=='write'||letter()?.id!==id)await jump('review',{scope:'全部',id,proof:k==='proof'})
    if(k==='write'&&letter()?.id===id)return open('write')
    return
  }
  if(k==='agenda')return jump('reply',{agenda:'进行中'})
  if(k==='issues')return jump('source',{tab:'issues'})
  if(k==='handoff'||k==='gaps'){
    await act.digest()
    if(k==='gaps')$('[data-go=digest-tab][data-v=gaps]')?.click()
    return
  }
  if(k==='add')return act.add()
}
actions({
  assistant: open,
  'ai-job':()=>open(letter()?.canWrite?'write':'check'),
  'ai-vault':async()=>{
    if(desk){
      if(desk.ticket && desk.params){
        parked={params:{...desk.params},provider:mode,from:state.page}
        pendingTask(desk.ticket.title,mode)
      }
      desk.box.done()
    }
    await Promise.resolve()
    return jump('settings',{tab:'ai',keepStep:!!parked})
  },
  'ai-resume':async()=>{
    const task=parked
    if(!task)return toast('任务已结束，请重新选择。')
    if(task.from!==state.page)await hooks.back()
    if(task.from!==state.page){
      if(state.page==='settings')return
      if(task.params.id)await jump('review',{scope:'全部',id:task.params.id})
    }
    if(task.params.id && task.params.id!==letter()?.id){
      await jump('review',{scope:'全部',id:task.params.id})
      if(task.params.id!==letter()?.id)return toast('岗位已变化，请重新核对。',true)
    }
    if(parked!==task)return
    parked=null;pendingTask()
    $('.vault-return')?.remove()
    return open('',{revisit:task})
  },
  'ai-clear': async()=>{
    if(!desk?.status||running||desk.preparing)return
    const x=desk
    await rpc('ai-clear')
    thread=[];input='';x.pasted='';x.ticket=null;x.error=''
    mode='local';draw(x,'#ai-ask')
  },
  'ai-question':()=>ask($('#ai-ask')?.value),
  'ai-suggest':raw=>{
    const [task,text]=raw.split(':')
    if(task==='query')return ask(text,true)
    return prepare(desk,{task,text:input,id:letter()?.id||0})
  },
  'ai-compare':async()=>{
    const x=desk
    if(!x?.ids.length||running||x.preparing)return
    const text='比较这批岗位，哪些应该先处理，为什么？'
    if(mode!=='local')return prepare(x,{task:'ask',text,ids:x.ids})
    x.preparing=true;x.error=''
    const wait=setTimeout(()=>{if(alive(x)&&x.preparing)draw(x)},210)
    const key=++counter
    try{
      const answer=await rpc('ai-compare',{ids:x.ids})
      if(!alive(x)||key!==counter)return
      x.params={task:'ask',text,ids:x.ids};x.preparing=false
      finish(x,answer,'local',text)
    }catch(e){
      if(key===counter){x.preparing=false;x.error=e.message;draw(x)}
    }finally{clearTimeout(wait)}
  },
  'ai-more':()=>prepare(desk,thread.at(-1)?.params||{task:'ask',text:thread.at(-1)?.q||'',id:letter()?.id||0}),
  'ai-followup':()=>{
    if(!desk||!thread.length)return
    thread.at(-1).editing=true
    draw(desk,'#ai-ask')
  },
  'ai-redraft':()=>prepare(desk,{...thread.at(-1).params,text:input||'换一种自然、简洁的写法，保留已给出的事实。'}),
  'ai-switch':switchMode,
  'ai-back':()=>{
    if(!desk||running||desk.preparing)return
    desk.ticket=null;desk.error='';desk.pasted=''
    draw(desk,'#ai-ask')
  },
  'ai-stop':()=>{
    if(!desk)return
    stopRequest(running);running=null;desk.preparing=false;desk.error='';counter++
    draw(desk);toast('已停止等待。发出的请求可能仍会计入用量。')
  },
  'ai-relay':async()=>{
    const t=desk?.ticket
    if(!t)return
    const text=await rpc('ai-relay',{token:t.token,preview:t.preview})
    if(desk?.ticket===t)await copy(text,'已复制这次任务。把外部助手答复粘贴回来即可预览。')
  },
  'ai-send':()=>submit(false),
  'ai-import':()=>submit(true),
  'ai-copy':v=>{
    const [kind,num]=v.split('.'), a=thread[Number(num)]?.data
    if(!a)return
    return copy(kind==='draft'?a.draft:[a.text,...(a.points||[])].join('\n'))
  },
  'ai-apply':async index=>{
    const item=thread[Number(index)]
    if(!item?.data.draft||item.applied||item.stale||item.undo||item!==thread.at(-1))return
    await putAssistantDraft(item.data.token)
    item.applied=true
    desk?.box.done()
    toast('已应用到暂存正文，请核对后再入队。',false,btn('ai-undo','撤销','undo','sm'))
  },
  'ai-undo':async()=>{
    $('#notices .toast[data-type=ai-undo]')?.remove()
    const recent=thread.findLast(x=>x.applied&&!x.undo&&x.data.id===letter()?.id)
    if(canUndoAssistant()){
      await undoAssistant()
      if(recent)recent.undo=true
    }else toast('正文已变化，不能直接撤销这次替换。',true)
    if(desk)draw(desk)
  },
  'ai-route':v=>{
    const [index,n]=v.split('.').map(Number)
    return route(thread[index]?.data?.actions?.[n])
  }
})
onKey.unshift(e=>{
  if(!top()&&e.ctrlKey&&e.shiftKey&&e.key.toLowerCase()==='a'){
    e.preventDefault()
    if(!e.repeat)open().catch(fail)
    return true
  }
  return false
})
