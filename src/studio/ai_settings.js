// Secrets travel once to the Windows host. No API key is read back, copied or logged.
import { $, $$, actions, A, h, ico, btn, arrow, select, toast, rpc, fail, state } from './ui.js'
import { check, copy, input, sheet, top } from './layers.js'

export const providers = [['local','本机查询'],['codex','本机 Codex'],['api','OpenAI API'],['deepseek','DeepSeek'],['qwen','通义千问'],['kimi','Kimi'],['handoff','手动接力']]
export const apiTypes = providers.slice(2,-1)
export const viaAPI = k => apiTypes.some(([id])=>id===k)
export const linkName = k => providers.find(x=>x[0]===k)?.[1] || '本机查询'
export async function copyInstructions(){
  return copy(await rpc('ai-help'), '已复制接入提示词，可以交给 Codex 或 WorkBuddy')
}
export async function requestAI(op, params, running){
  const info=await rpc(op,params)
  running.handle=info.handle
  for(;;){
    if(running.cancelled){
      if(!running.released)await rpc('ai-cancel', {handle:info.handle}).catch(()=>{})
      return null
    }
    const data=await rpc('ai-poll', {handle:info.handle})
    if(data.done)return data
    await new Promise(resolve=>setTimeout(resolve,380))
  }
}
export function stopRequest(running){
  if(!running || running.cancelled)return
  running.cancelled=true
  if(running.handle){
    running.released=true
    rpc('ai-cancel',{handle:running.handle}).catch(()=>{})
  }
}
let service='',resume='',decided='',wanted=''
export function pendingTask(label='',pick=''){
  resume=label
  wanted=viaAPI(pick)?pick:''
  if(wanted)service=wanted
}
let status, epoch=0, sending=null, saving=false, passBox=null
const mounted=()=>$('#ai-vault')
const tag=(label,on)=>'<span class="ai-status '+(on?'ok':'')+'"><i></i>'+h(label)+'</span>'
const field=(id,placeholder,max=80)=>'<input id="'+id+'" type="password" maxlength="'+max+'" autocomplete="new-password" autocapitalize="off" spellcheck="false" placeholder="'+h(placeholder)+'" aria-label="'+h(placeholder)+'">'
const label=(name,details,icon)=>'<div class="ai-card-title"><div class="ai-badge">'+ico(icon,19)+'</div><div class="fill"><h3>'+h(name)+'</h3><p>'+h(details)+'</p></div></div>'
const control=(op,text,icon,css,kind)=>btn(op,text,icon,css,kind,sending||saving?'disabled':'')
const prefer=()=>$('#ai-provider')?.value
function fieldsDirty(){
  const v=status?.vault?.profiles?.[service]
  return !!($('#vault-key')?.value || (v?.model && $('#vault-model') &&
    ($('#vault-model').value.trim()!==v.model || Number($('#vault-cap').value)!==v.limit)))
}
export function vaultDirty(){
  const form=mounted()
  if(!form)return false
  if(saving||sending||$('#vault-pin')?.value||$('#vault-key')?.value)return true
  const v=status?.vault
  return !!(v?.unlocked && $('#vault-model') &&
    (prefer()!==v.provider || fieldsDirty()))
}
function pinLabel(v){
  if(v.setup)return '输入本机保险箱密码'
  return '输入申请人提供的初始密码'
}
function keySummary(v){
  return v.hasKey?'已在本机加密保存，留空保持不变':v.environment?'已识别 OPENAI_API_KEY，留空沿用':'粘贴本人的项目密钥，sk- 开头'
}
function probeLabel(provider){
  if(sending?.provider!==provider)return ''
  return '<section class="ai-probe-live" role="status"><desk-loading kind="handoff" label="正在测试连接"></desk-loading><span class="fill"></span>'+arrow('ai-stop-probe','停止',null,'close')+'</section>'
}
function unlocked(s){
  const v=s.vault, profile=v.profiles[service]
  const ready=!!profile.source
  const result=s.verified[service]
  const options=apiTypes.map(([k,label])=>[k,label+(s.verified[k]?'  ·  已验证':v.profiles[k]?.source?'  ·  已配置':'')])
  return '<div class="vault-content">'+
    '<label class="vault-row"><b>首选外部助手</b>'+select('ai-provider',providers.slice(1),decided||v.provider,'首选外部助手')+'</label>'+
    '<label class="vault-row"><b>API 服务商</b>'+select('vault-service',options,service,'API 服务商')+'</label>'+
    '<div class="vault-subhead"><b>'+h(profile.name)+'</b><span id="vault-use"'+((decided||v.provider)===service?' hidden':'')+'>'+control('ai-prefer','设为首选','','fine sm',service)+'</span>'+tag(result?'已验证 · '+result:ready?'待测试':'未配置',!!result)+'</div>'+
    '<p class="ai-footnote">'+h(profile.hint)+' '+arrow('ai-doc','官方接入说明',service,'link')+'</p>'+
    '<div class="vault-base"><span>接口</span><code>'+h(profile.endpoint)+'</code></div>'+
    '<label class="ai-field"><span>API Key'+(profile.hasKey?'<small>仅可替换或移除</small>':'')+'</span>'+field('vault-key',keySummary(profile),390)+'</label>'+
    '<div class="ai-col"><label class="ai-field"><span>模型 ID</span><input id="vault-model" maxlength="70" list="ai-model-list" autocomplete="off" spellcheck="false" value="'+h(profile.model)+'">'+
    '<datalist id="ai-model-list">'+profile.models.map(m=>'<option value="'+h(m)+'"></option>').join('')+'</datalist></label>'+
    '<label class="ai-field"><span>每日 API 上限<small>今日 '+(s.used[service]??'—')+' 次</small></span><input id="vault-cap" type="number" required min="1" max="100" step="1" value="'+Number(profile.limit)+'"></label></div>'+
    '<p class="ai-footnote">各家独立计数，按北京时间重置。测试、失败和取消均计次。请另设平台账单限额。'+
    (profile.environment&&profile.hasKey?' 优先使用保险箱中的密钥。':profile.environment?' 当前使用本机环境变量。':'')+'</p>'+
    '<div class="ai-row-actions"><span id="vault-dirty" class="dim fill" aria-live="polite"></span>'+
      control('ai-probe','测试连接','link','sm',service)+control('ai-save','保存设置','check','main sm')+'</div>'+
    probeLabel(service)+
    '<div class="vault-links">'+arrow('ai-password','更改密码',null,'lock')+
    (profile.hasKey?arrow('ai-key-remove','移除密钥',null,'close'):'')+'<i class="fill"></i>'+arrow('ai-lock','立即锁定',null,'lock')+'</div></div>'
}
function markup(s){
  const v=s.vault
  const linked=s.verified.codex
  return (resume?'<div class="vault-return">'+ico('spark',17)+'<span class="ellipsis fill">刚才的任务 · '+h(resume)+'</span>'+control('ai-resume','返回任务预览','arrow','sm main')+'</div>':'')+'<div class="vault-layout"><main class="vault-main"><section class="card ai-card">'+
    '<div class="split">'+label('本机 Codex','沿用这台电脑上的 Codex 登录。','spark')+
    tag(linked?'已验证 · '+linked:s.codex?'已检测':'未检测',!!linked)+'</div>'+
    '<div class="vault-tools"><p>'+(s.codex?'登录后即可测试，无需另填 API Key。':'只有 API 密钥也能用。在下方保险箱选择 DeepSeek 或 OpenAI，无需安装 Codex。')+'</p>'+
    control('ai-scan','重新检测','refresh','fine sm')+
    (s.codex?control('ai-probe','测试连接','link',linked?'sm':'main sm','codex'):'')+'</div>'+
    probeLabel('codex')+'<div id="probe-codex" role="status"></div></section>'+
    '<section class="card ai-card"><div class="split">'+label('本机保险箱',v.unlocked?'10 分钟未使用、进入托盘或锁屏后自动锁定。':'管理 OpenAI、DeepSeek、通义千问和 Kimi。','lock')+
      tag(v.unlocked?'已解锁':v.setup?'已锁定':'首次使用',v.unlocked)+'</div>'+
    (v.unlocked?unlocked(s):'<div class="vault-content"><form id="vault-form" autocomplete="off"><div class="vault-unlock">'+
      field('vault-pin',pinLabel(v))+control('ai-unlock',v.setup?'解锁':'启用保险箱','lock','main')+'</div></form>'+
      '<div class="split"><p class="ai-footnote">'+(v.wait?'请稍后重试。':v.setup?'仅在当前 Windows 账户下解锁。':'首次启用后，可立即更改密码。')+
      '</p>'+(v.setup?arrow('ai-reset','忘记密码',null,'right'):'')+'</div></div>')+
      '<div id="probe-api" role="status"></div></section></main>'+
    '<aside class="vault-aside"><section class="card ai-card ai-passport"><desk-loading kind="mark"></desk-loading><h3>离线也能用</h3>'+
      '<p>微信检查和岗位筛选在本机完成，无需 Computer Use 或模型密钥。让外部模型分析前，先核对预览。</p>'+
      btn('assistant','打开 AI 助手','arrow','sm')+'</section>'+
    '<section class="card ai-card"><h3>接不上服务？</h3><p>复制接入提示词给 Codex 或 WorkBuddy。里面没有密码、个人材料或密钥。</p>'+
      btn('ai-setup-copy','复制接入提示词','copy','sm')+'<p class="ai-footnote">也可以在助手中选「手动接力」，复制单次任务后粘贴答复。</p></section>'+
    '<section class="ai-reassure">'+ico('lock',15)+'<p>密钥只在当前 Windows 账户下保存，不随进度备份转移。不同服务商不会自动互换或重试。</p></section></aside></div>'
}
export function vaultPanel(){
  return '<section id="ai-vault"><desk-loading kind="inline" label="检查本机助手"></desk-loading></section>'
}
function watch(){
  if(!mounted())return
  if($('#vault-use'))$('#vault-use').hidden=prefer()===service
  const dirty=vaultDirty()
  $('#setting-editor').dataset.unsaved=dirty?'yes':'no'
  if($('#vault-dirty'))$('#vault-dirty').textContent=dirty&&!saving&&!sending?'尚未保存':''
}
function render(s){
  status=s
  const root=mounted()
  if(!root)return
  if(!s.vault.unlocked){decided='';service=''}
  else if(!viaAPI(service))service=wanted||s.vault.selected||'api'
  root.innerHTML=markup(s)
  root.oninput=watch
  root.onchange=e=>{
    if(e.target.id==='vault-service'||e.target.id==='ai-provider'){
      const next=e.target.value,choose=e.target.id==='ai-provider'
      if(viaAPI(next)&&next!==service && fieldsDirty()){
        e.target.value=choose?(decided||s.vault.provider):service
        toast('请先保存当前服务商的修改，或复原未保存的输入。',true)
        return watch()
      }
      if(choose)decided=next
      if(viaAPI(next)&&next!==service){
        service=next
        render(s)
        $('#vault-service')?.focus({preventScroll:true})
        return
      }
    }
    watch()
  }
  const form=$('#vault-form')
  if(form)form.onsubmit=e=>{e.preventDefault();$('[data-go=ai-unlock]')?.click()}
  if(sending||saving)for(const el of $$('input,select',root))el.disabled=true
  watch()
}
export async function mountVault(){
  const root=mounted(), version=++epoch
  if(!root)return
  try{
    const found=await rpc('ai-status')
    if(root===mounted()&&version===epoch)render(found)
  }catch(e){
    if(root===mounted())root.innerHTML='<div class="card ai-card">无法读取助手状态。'+btn('ai-scan','重新检测','refresh','sm')+btn('ai-setup-copy','复制提示词','copy','sm')+'</div>'
  }
}
export function wipeVault(){
  epoch++
  stopRequest(sending)
  sending=null
  saving=false
  status=null;service='';decided='';wanted='';resume=''
  if(passBox && top()===passBox)passBox.done()
  for(const field of $$('#ai-vault input[type=password],.ai-password-dialog input'))field.value=''
  if(!mounted())return
  mounted().innerHTML='<div class="vault-tools">'+ico('lock',16)+' 正在刷新保险箱状态</div>'
  mountVault()
}
function feedback(area,text,bad=false){
  const here=$('#probe-'+(area==='codex'?'codex':'api'))
  if(!here)return
  here.className='ai-feedback'+(bad?' fail':'')
  here.textContent=text
  here.scrollIntoView({block:'nearest'})
}
async function save(params){
  if(saving||sending)return
  const op=params.op
  delete params.op
  saving=true
  let result
  try{
    result=await rpc(op,params)
  }catch(e){
    if(op==='ai-unlock'&&$('#vault-pin'))$('#vault-pin').focus()
    feedback('api',e.message,true)
    if(op==='ai-password'||op==='ai-reset')throw e
    return
  }finally{
    saving=false
    for(const key of ['pin','key','current','updated'])delete params[key]
    watch()
  }
  epoch++
  decided=''
  render(result)
  return true
}
async function test(provider){
  if(sending||saving)return
  if(vaultDirty())return toast('请先保存设置或清空未提交的输入。',true)
  const api=viaAPI(provider),profile=status.vault.profiles[provider]
  if(api&&(!profile?.source||provider!==service))return feedback('api','请先输入对应服务商的项目密钥，再保存设置。',true)
  if(!(await check('测试 '+linkName(provider),'只发送一条简短的连接检查，不带简历、岗位和邮箱资料。'+(api?'会占用一次本机调用次数，并可能产生 API 费用。':'会使用本机 Codex 的用量。'),'开始测试')))return
  const run=sending={provider}
  render(status)
  try{
    const data=await requestAI('ai-probe',{provider,model:profile?.model,confirmed:true},run)
    if(!data||run!==sending)return
    sending=null
    render(data.status)
    feedback(provider,'连接成功，已收到预期的结构化回复。')
  }catch(e){
    if(run!==sending)return
    const updated=await rpc('ai-status').catch(()=>status)
    if(sending!==run)return
    sending=null
    render(updated)
    feedback(provider,e.message,true)
  }
}
function changePassword(){
  if(sending||saving||vaultDirty())return toast('请先保存或放弃当前修改。')
  passBox=sheet({
    title:'更改保险箱密码',object:'settings',size:'narrow ai-password-dialog',stay:true,
    hint:'请单独保管新密码。忘记后只能清空本机保险箱再配置。',
    content:'<div class="vault-password">'+field('vault-old','当前密码')+field('vault-next','新密码，6 至 80 个字符')+field('vault-again','再次输入新密码')+'</div>',
    footer:btn('sheet-close','取消')+btn('ai-new-pin','更改密码','check','main'),
  })
  passBox.ok.then(()=>{passBox=null})
}
actions({
  'ai-setup-copy':copyInstructions,
  'ai-doc':v=>{if(viaAPI(v))return rpc('provider-guide',{provider:v})},
  'ai-prefer':(key)=>{
    const input=$('#ai-provider')
    if(!input || !status?.vault?.unlocked || sending || saving || key!==service || !viaAPI(key))return
    input.value=key
    decided=key
    watch()
    toast('已选择 '+linkName(key)+'，保存设置后生效')
  },
  'ai-scan':async()=>{
    if(vaultDirty())return toast('请先保存设置或清空未提交的输入。')
    render(await rpc('ai-status',{rescan:true}))
  },
  'ai-unlock':async()=>{
    const el=$('#vault-pin'), pin=el.value
    if(!pin)return el.focus()
    el.value=''
    if(await save({op:'ai-unlock',pin}))toast('保险箱已解锁')
  },
  'ai-lock':async()=>{
    if(sending||saving)return
    if(vaultDirty()&&!await check('锁定保险箱','未保存的密钥和设置将被清除。','锁定'))return
    await rpc('ai-lock')
    window.dispatchEvent(new Event('desk-ai-lock'))
    toast('本机保险箱已锁定')
  },
  'ai-save':async()=>{
    if(!$('#vault-model')?.value.trim())return toast('请填写模型 ID。',true)
    if(!$('#vault-cap').reportValidity())return
    const el=$('#vault-key'), key=el.value.trim()
    el.value=''
    if(await save({op:'ai-save',service,provider:prefer(),key,model:$('#vault-model').value.trim(),limit:Number($('#vault-cap').value)}))
      feedback('api',linkName(service)+' 设置已加密保存。'+(status.vault.profiles[service].source?'可以单独测试连接。':'还没有可用密钥。'))
  },
  'ai-key-remove':async()=>{
    if(vaultDirty())return toast('请先保存当前设置或清空输入。')
    if(!await check('移除 '+linkName(service)+' 密钥','将删除保险箱中的项目密钥。项目本身及本机环境变量不变。','移除',{danger:true}))return
    const {model,limit}=status.vault.profiles[service]
    if(await save({op:'ai-save',service,provider:status.vault.provider,model,limit,remove:true}))toast('已移除保险箱中的密钥')
  },
  'ai-password':changePassword,
  'ai-new-pin':async()=>{
    const current=$('#vault-old').value,updated=$('#vault-next').value
    if(updated!==$('#vault-again').value)return toast('两次输入的新密码不一致。',true)
    for(const field of $$('.ai-password-dialog input'))field.value=''
    if(await save({op:'ai-password',current,updated})){
      passBox?.done(true);toast('本机保险箱密码已更改')
    }
  },
  'ai-reset':async()=>{
    const confirm=await input('重置本机保险箱','这会删除已存的项目密钥和 AI 偏好。不会更改邮箱授权、简历和台账。请输入“清空保险箱”继续。','','重置',8)
    if(!confirm)return
    if(await save({op:'ai-reset',confirm})){
      window.dispatchEvent(new Event('desk-ai-lock'))
      toast('保险箱已清空，可用初始密码重新启用')
    }
  },
  'ai-probe':test,
  'ai-stop-probe':async()=>{
    const previous=sending
    if(!previous)return
    stopRequest(previous)
    sending=null
    await mountVault()
    feedback(previous.provider,'已停止等待。发出的请求可能仍会计入用量。')
  },
})
