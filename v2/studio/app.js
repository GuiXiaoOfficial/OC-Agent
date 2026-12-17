'use strict';
const icon=document.createElement('link');
icon.rel='icon';icon.href=URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(document.querySelector('.brand svg'))],{type:'image/svg+xml'}));document.head.append(icon);
const $=id=>document.getElementById(id), token=document.querySelector('meta[name=studio]').content;
const nums=['seed','steps','cfg','width','height','batch','denoise'], strings=['checkpoint','positive','negative','sampler','scheduler'];
const labels={draft:'待确认 · 未提交',waiting:'等待中',running:'运行中',success:'成功 · 待审核',failed:'失败',cancelled:'已取消',unknown:'结果待核对',missing:'缺少回传帧'};
let config,items=[],layers=[],mode='txt',source='',current=null,frame=0,side=true,rows=[],busy=false;
function el(tag,text,cls){let n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
function box(...children){let n=el('div',undefined,'row');n.append(...children);return n}
function btn(text,fn){let b=el('button',text);b.onclick=wrap(fn);return b}
function option(sel,text,v,disabled=false){let o=new Option(text,v);o.disabled=disabled;sel.add(o)}
function fill(sel,values){sel.replaceChildren();for(const s of values)option(sel,s,s)}
let localPrefs={},supplement=()=>({}),reloadControls=()=>{},bootStudio=async()=>{};
function memo(k,def=[]){return structuredClone(localPrefs[k]??def)}
function store(k,v){localPrefs[k]=structuredClone(v);if(k!=='recent')api('prefs',{name:k,value:v}).catch(e=>say(e.message,true))}
function say(s,bad=false){$('notice').textContent=s;$('notice').classList.toggle('error',bad);if($('dialog').open)$('dialogError').textContent=bad?s:''}
function wrap(fn){return async e=>{try{await fn(e)}catch(err){say(err.message,true);if(!$('dialog').open){$('toast').hidden=false;$('toast').textContent=err.message;setTimeout(()=>$('toast').hidden=true,6500)}}}}
function bind(k,fn){$(k).onclick=wrap(fn)}
async function api(route,q={}){
 const image=route==='upload';
 let r;try{r=await fetch('/'+route,{method:'POST',headers:{'X-Studio':token,'Content-Type':image?'image/png':'application/json'},body:image?q:JSON.stringify(q)})}
 catch{throw Error('工作台连接中断。请刷新后核对任务记录，切勿重复授权。')}
 const x=await r.json();if(!r.ok)throw Error(x.error||'服务异常');return x
}
function show(title,...nodes){$('heading').textContent=title;$('content').replaceChildren(...nodes);$('dialogError').textContent='';if(!$('dialog').open)$('dialog').showModal();$('dialog').scrollTop=0}
function closePanel(){$('dialog').close()}
$('dialog').addEventListener('close',()=>{
 $('dialog').classList.remove('wide');
 if(location.hash)window.history.replaceState(null,'',location.pathname)
});
bind('close',closePanel);bind('home',()=>{closePanel();window.scrollTo(0,0)});
const short=s=>s.replace(/\.safetensors$/i,''), models=type=>items.filter(m=>m.kind===type), ck=()=>models('checkpoints').find(m=>m.name===$('checkpoint').value);
function refreshLayers(){
 $('arch').textContent=ck()?.arch||'未选择';$('layers').replaceChildren();
 if(!layers.length)$('layers').append(el('p','未叠加 LoRA','muted'));
 layers.forEach((l,i)=>{
  let n=el('div',undefined,'layer'),sel=el('select');sel.setAttribute('aria-label','LoRA '+(i+1));
  for(const m of models('loras')){let why=m.issue||(m.arch!==ck()?.arch?'架构不匹配':'');option(sel,short(m.name)+(why?' · '+why:''),m.name,!!why)}
  sel.value=l.name;sel.onchange=()=>{l.name=sel.value;l.clip=0;refreshLayers()};
  const m=models('loras').find(r=>r.name===l.name), grid=el('div',undefined,'grid');
  for(const k of ['model','clip']){const disabled=k==='clip'&&!m?.clip;
   let lab=el('label',k==='model'?'模型强度':disabled?'CLIP · 无权重':'CLIP 强度'),inp=el('input');
   Object.assign(inp,{type:'number',min:-2,max:2,step:.01,value:l[k],disabled});inp.oninput=()=>l[k]=inp.valueAsNumber;
   lab.append(inp);grid.append(lab)}
  const move=d=>{if(i+d>=0&&i+d<layers.length){layers.splice(i,1);layers.splice(i+d,0,l);refreshLayers()}};
  n.append(box(sel,btn('↑',()=>move(-1)),btn('↓',()=>move(1)),btn('×',()=>{layers.splice(i,1);refreshLayers()})),grid);
  if(!m||m.issue||m.arch!==ck()?.arch)n.append(el('p','与当前模型不兼容，请更换或移除','error'));
  $('layers').append(n)
 })
}
function addLayer(m){
 if(!m||m.issue||m.arch!==ck()?.arch)throw Error('没有更多兼容的 LoRA');
 if(layers.some(l=>l.name===m.name)||layers.length>=6)throw Error('已添加或达到 6 层上限');
 layers.push({name:m.name,model:.8,clip:0});refreshLayers()
}
bind('add',()=>addLayer(models('loras').find(m=>!m.issue&&m.arch===ck()?.arch&&!layers.some(l=>l.name===m.name))));
$('checkpoint').onchange=refreshLayers;
function loadCombos(){let s=$('combos');s.replaceChildren();option(s,'组合预设','');memo('combos').forEach((p,i)=>option(s,p.name,i));s.onchange=()=>{if(s.value!==''){layers=memo('combos')[+s.value].layers;refreshLayers();s.value=''}}}
bind('saveCombo',()=>{const name=prompt('组合名称');if(name){store('combos',[{name,layers},...memo('combos')]);loadCombos();say('组合已提交本机保存')}});
bind('saveText',()=>{const name=prompt('模板名称');if(name){store('texts',[{name,positive:$('positive').value,negative:$('negative').value},...memo('texts')]);say('模板已保存')}});
bind('templates',()=>{
 const tags=['full body, feet visible','head and shoulders','face close-up','front view, side view, back view','T-pose','walking naturally','multiple scenes','outfit showcase','expression sheet','(soft light:1.2)'];
 let buttons=box(...tags.map(t=>btn(t,()=>{$('positive').value+=', '+t;closePanel()})));
 show('提示词与模板',el('p','点击追加构图或权重标签'),buttons,...memo('texts').map(t=>btn(t.name,()=>{$('positive').value=t.positive;$('negative').value=t.negative;closePanel()})))
});
function library(kind='all'){
 let search=el('input'),filter=el('select'),sort=el('select'),list=el('div'),favorites=memo('fav'),recent=memo('recent');
 search.placeholder='搜索模型名、架构或 SHA-256';filter.setAttribute('aria-label','模型分类');
 option(filter,'全部类型','all');for(let k of config.registry.categories)option(filter,k,k);
 filter.value=kind;fill(sort,['全部','收藏','最近使用','兼容 LoRA']);
 function draw(){
  list.replaceChildren();
  const filtered=items.filter(m=>(filter.value==='all'||m.kind===filter.value)&&
   (m.name+m.arch+m.sha256).toLowerCase().includes(search.value.toLowerCase())&&
   [true,favorites.includes(m.sha256),recent.includes(m.sha256),m.kind==='loras'&&!m.issue&&m.arch===ck()?.arch][sort.selectedIndex]);
  if(sort.selectedIndex===2)filtered.sort((a,b)=>recent.indexOf(a.sha256)-recent.indexOf(b.sha256));
  for(const m of filtered){
   let card=el('div',undefined,'card'),fav=favorites.includes(m.sha256),tools=box(btn(fav?'★ 已收藏':'☆ 收藏',()=>{
    favorites=fav?favorites.filter(h=>h!==m.sha256):[m.sha256,...favorites];store('fav',favorites);draw()}));
   if(['checkpoints','loras'].includes(m.kind)&&!m.issue)tools.append(btn(m.kind==='loras'?'叠加 LoRA':'使用此底模',()=>{
    if(m.kind==='loras')addLayer(m);else{$('checkpoint').value=m.name;refreshLayers()}closePanel()}));
   card.append(el('h3',m.name),el('p',[m.kind,m.arch,(m.bytes/1048576).toFixed(1)+' MiB',m.issue||'已索引',m.kind==='loras'?(m.clip?'含 CLIP':'仅模型'):''].filter(Boolean).join(' · ')),el('p',m.path+'\n'+m.sha256),tools);list.append(card)
  }
  if(!filtered.length)list.append(el('p','未找到符合条件的模型。'))
 }
 const scan=btn('重新扫描',async()=>{scan.disabled=true;scan.textContent='正在计算完整摘要…';try{await init('scan');library(kind)}finally{scan.disabled=false;scan.textContent='重新扫描'}});
 search.oninput=filter.onchange=sort.onchange=draw;draw();
 show('本机模型 · '+items.length,box(filter,sort,scan),search,list)
}
bind('library',()=>library());bind('pick',()=>library('checkpoints'));
function sync(){
 $('seed').disabled=$('random').checked;
 $('ratio').textContent=$('width').value+' × '+$('height').value+' px';
 document.querySelectorAll('[data-size]').forEach(b=>b.classList.toggle('selected',b.dataset.size===[$('width').value,$('height').value].join(',')))
}
for(const k of ['width','height','random'])$(k).oninput=sync;
document.querySelectorAll('[data-size]').forEach(b=>b.onclick=()=>{[$('width').value,$('height').value]=b.dataset.size.split(',');sync()});
bind('swap',()=>{[$('width').value,$('height').value]=[$('height').value,$('width').value];sync()});
function switchTo(v){
 mode=v;for(const k of ['txt','img'])$(k).classList.toggle('selected',k===mode);
 $('cropRow').hidden=$('noise').hidden=$('sourceBar').hidden=v==='txt';
 $('crop').checked=false;
 if(mode==='img'&&$('denoise').value==='1')$('denoise').value=.46;
 current=null;render()
}
bind('txt',()=>switchTo('txt'));bind('img',()=>switchTo('img'));
function settings(){
 let q={mode,loras:structuredClone(layers),source:mode==='img'?source:'',random:$('random').checked};
 for(const k of nums)q[k]=$(k).valueAsNumber;
 for(const k of strings)q[k]=$(k).value;
 if(mode==='txt')q.denoise=1;
 if(mode==='img'&&$('crop').checked)q.center_crop=true;
 return {...q,...supplement(q)}
}
function restore(q){
 for(const k of nums.concat(strings))$(k).value=q[k];
 layers=structuredClone(q.loras);source=q.source;$('random').checked=q.random;switchTo(q.mode);
 $('denoise').value=q.denoise;$('crop').checked=!!q.center_crop;reloadControls(q);refreshLayers();sync()
}
bind('reset',()=>restore(config.defaults));
const imageUrl=()=>'/candidate/'+current.id+'/'+frame;
function render(){
 let has=!!current?.result,original=mode==='img'&&source;
 $('pictures').replaceChildren();
 $('empty').hidden=!!(has||original);$('pictures').hidden=$('zoom').hidden=!$('empty').hidden;
 $('emptyTitle').textContent=mode==='img'?'选择一张原图':'准备好第一张作品';
 $('emptyText').textContent=mode==='img'?'上传 PNG，或使用本地几何测试图。':'调整两侧参数，点击「生成」自动检查资源。';
 function pic(url,name){let f=el('figure'),img=el('img');img.src=url;img.alt=name;img.onerror=()=>say('图片加载或摘要核对失败',true);f.append(img,el('figcaption',name));$('pictures').append(f)}
 if(original&&(!has||side))pic('/source/'+source,'原图 · '+source.slice(0,10));
 if(has)pic(imageUrl(),'待审核候选 · '+(frame+1)+' / '+current.result.hashes.length);
 $('actions').hidden=!has;$('compare').hidden=!original;
 $('next').hidden=$('previous').hidden=!has||current.result.hashes.length<2;
 $('sourceHint').textContent=source?'SHA '+source.slice(0,10):'保留原始字节'
}
bind('zoom',()=>{let img=el('img');img.src=current?.result?imageUrl():'/source/'+source;let link=el('a','在新标签页查看完整 PNG');link.href=img.src;link.target='_blank';link.rel='noopener';show('原始分辨率',img,link)});
for(let [id,d] of [['previous',-1],['next',1]])bind(id,()=>{let n=current.result.hashes.length;frame=(frame+d+n)%n;render()});
bind('compare',()=>{side=!side;render()});
async function upload(blob){let r=await api('upload',blob);source=r.hash;switchTo('img');window.inputAsset(r);say('原图 '+r.size.join(' × ')+' 已保留。默认只接受相同宽高比。')}
$('file').onchange=wrap(async()=>{let f=$('file').files[0];$('file').value='';if(f)await upload(f)});
bind('reuse',async()=>{let id=current.id+'-'+frame,r=await fetch(imageUrl());if(!r.ok)throw Error('候选读取失败');await upload(await r.blob());window.parentAsset=id;$('denoise').value=.46});
bind('sample',async()=>{
 let canvas=el('canvas');canvas.width=832;canvas.height=1216;let ctx=canvas.getContext('2d');
 let grad=ctx.createLinearGradient(0,0,0,1000);grad.addColorStop(0,'#394578');grad.addColorStop(.48,'#df8e90');grad.addColorStop(.75,'#ffc492');grad.addColorStop(1,'#694779');ctx.fillStyle=grad;ctx.fillRect(0,0,832,1216);
 ctx.fillStyle='#fff0ba';ctx.beginPath();ctx.arc(536,511,142,0,7);ctx.fill();
 function shape(color,points){ctx.beginPath();ctx.fillStyle=color;for(let [x,y] of points)ctx.lineTo(x,y);ctx.closePath();ctx.fill()}
 shape('#916480',[[0,718],[155,500],[465,735],[676,566],[832,658],[832,925],[0,925]]);
 shape('#48446c',[[0,665],[305,771],[523,722],[832,764],[832,950],[0,950]]);
 shape('#202946',[[0,745],[316,841],[520,874],[832,806],[832,1216],[0,1216]]);
 shape('#ba8399',[[520,874],[377,969],[519,1040],[233,1216],[565,1216],[602,1028],[425,967]]);
 await upload(await new Promise(resolve=>canvas.toBlob(resolve,'image/png')));
 $('positive').value='anime landscape, sunset over layered violet mountains, winding river, luminous peach sky, soft clouds, no people';
 $('negative').value='people, text, watermark, compression artifacts';
 $('denoise').value=.55;$('seed').value=2026121202;$('random').checked=false;layers=[];refreshLayers();sync();say('本地几何测试图，非推理结果。已切换为风景提示词并移除角色 LoRA。')
});
function summary(data){
 const q=data.plan.settings;
 return [(q.mode==='txt'?'文生图':'图生图')+' · '+q.checkpoint,...q.loras.map(l=>l.name+'  模型 '+l.model+'  /  CLIP '+l.clip),
 'Seed '+q.seed+'  ·  '+q.width+' × '+q.height+'  ·  '+q.batch+' 张',
 q.steps+' 步  ·  CFG '+q.cfg+'  ·  '+q.sampler+' / '+q.scheduler+'  ·  降噪 '+q.denoise,
 data.plan.geometry?('原图 '+data.plan.geometry.source.join(' × ')+' → '+({identity:'原尺寸',center:'等比居中裁切',pad:'等比补边',proportional:'等比缩放'})[data.plan.geometry.method]):'',
 q.test?'研发测试 · 禁止正式入库':'',q.finish||'',...['ip','pose','edit'].filter(k=>q[k]).map(k=>k+' '+JSON.stringify(q[k])),
 '正向  '+q.positive,'反向  '+q.negative,q.source?'原图 SHA-256  '+q.source:'','方案 SHA-256  '+data.signature].filter(Boolean).join('\n')
}
function review(data){
 let s=data.status||{state:'draft'},q=data.plan.settings;
 let title=s.state==='draft'?'生成方案 · 未提交':labels[s.state];
 let advanced=el('details');advanced.append(el('summary','查看工作流、模型摘要和预检记录'),el('pre',JSON.stringify(data,null,2)));
 let nodes=[el('p',data.id+' · '+new Date(data.created).toLocaleString(),'muted'),el('div',summary(data),'summary'),advanced];
 if(s.state==='draft'&&!q.test){
  if(q.source){const img=el('img');img.src='/source/'+q.source;img.alt='本次任务原图';img.height=148;nodes.splice(1,0,img)}
  nodes.push(el('p','仅预览。关闭后点击「生成」将按工作台当前参数重新检查。随机模式会另取种子。'),
   btn('返回工作台',closePanel))
 }else if(s.state==='draft'){
  const agree=el('label',undefined,'check'),tick=el('input');tick.type='checkbox';tick.id='consent';
  if(q.source){
   const preview=el('img');preview.src='/source/'+q.source;preview.alt='本次任务原图';preview.height=148;
   nodes.splice(1,0,preview);
  }
  agree.append(tick,document.createTextNode('确认本次测试输入和方案，使用一次本机研发额度'));
  let go=btn('提交到本机 GPU…',async()=>{
   if(!tick.checked)return;
   go.disabled=true;tick.disabled=true;
   let r=await api('authorize',{id:data.id,signature:data.signature,source:q.source,confirm:true,...(q.test?{session:sessionStorage.getItem('development')}:{} )});
   closePanel();say(r.message);await refresh();await window.refreshGrant()
  });go.id='authorize';go.className='primary';go.disabled=true;tick.onchange=()=>go.disabled=!tick.checked;
  nodes.push(agree,box(btn('返回编辑',closePanel),go))
 }else{
  nodes.push(el('p',[s.message,'Prompt ID '+(s.prompt_id||'—'),'提交 '+(s.submitted||'—'),'耗时 '+(s.seconds??'—')+' 秒'].join('\n'),'summary'));
  if(['waiting','running','unknown'].includes(s.state))nodes.push(btn('按原编号核对',async()=>{await api('check',{id:data.id});await openJob(data.id)}));
  if(data.result)nodes.push(btn('查看候选',closePanel))
 }
 show(title,...nodes)
}
async function openJob(id){
 if(!$('ipList'))throw Error('视觉源尚未通过校验，可从资产库查看原图与参数。');
 window.workPage();
 const d=await api('detail',{id});restore({...d.plan.settings,random:false});frame=0;side=true;current=d;render();review(d)
}
function rowButton(r){
 let b=btn((r.mode==='txt'?'文生图':'图生图')+' · '+r.seed,()=>openJob(r.id));b.dataset.key=r.id;b.append(el('span',labels[r.state]));return b
}
async function refresh(){
 rows=await api('history');$('count').textContent=rows.length;
 $('recent').replaceChildren(...rows.slice(0,3).map(rowButton));if(!rows.length)$('recent').textContent='完成预检后，方案会保存在这里。';
 let pending=rows.find(r=>['running','waiting','unknown'].includes(r.state));
 if(ready&&!busy)await renewIntent();
 if(pending&&!busy){
  watching=pending.id;
  say(pending.message||'请核对上次任务',pending.state==='unknown')
 }else if(watching&&!busy){
  const d=await api('detail',{id:watching});watching=null;
  say(d.status.message||labels[d.status.state],!d.result);
  if(d.result){current=d;frame=0;render()}
 }
 if(current&&current.status?.state!==rows.find(r=>r.id===current.id)?.state&&!busy){
  let d=await api('detail',{id:current.id});current=d;frame=0;render();say(d.status.message||labels[d.status.state],['failed','unknown','missing'].includes(d.status.state))
 }
}
async function historyPanel(){
 await refresh();let selected=[];
 const diff=btn('对照所选版本',async()=>{
  if(selected.length!==2)throw Error('请勾选两份记录');
  let ds=await Promise.all(selected.map(id=>api('detail',{id})));
  let grid=el('div',undefined,'grid');for(const d of ds){let panel=el('div');if(d.result||d.plan.settings.source){let img=el('img');img.src=d.result?'/candidate/'+d.id+'/0':'/source/'+d.plan.settings.source;panel.append(img)}
   panel.append(el('div',summary(d),'summary'));grid.append(panel)}
  show('参数与首图对照',grid,btn('返回历史',historyPanel))
 });
 let cards=rows.map(r=>{
  let n=el('div',undefined,'card'),t=el('input');t.type='checkbox';t.onchange=()=>{selected=t.checked?[...selected,r.id]:selected.filter(id=>id!==r.id)};
  let l=el('label',undefined,'check');l.append(t,document.createTextNode('对照'));
  n.append(box(l,rowButton(r),el('span',new Date(r.created).toLocaleString(),'muted')),el('p',r.checkpoint+' · '+r.id+'\n'+r.positive+'\n'+(r.message||'')+(r.prompt_id?'\nPrompt ID '+r.prompt_id:'')));
  return n
 });show('任务与历史',box(el('span','选择任务恢复参数，或勾选两份记录对照。','muted'),diff),...cards)
}
bind('history',historyPanel);bind('all',historyPanel);
let intent=null,ready=false,watching=null;
function dailyLabel(p){
 return {active:'持续创作已授权',ask:'首次生成需在 Windows 确认持续授权',each:'逐次确认已开启',invalid:'授权失效，下次生成需重新确认'}[p.mode]
}
function buttons(){
 $('generate').disabled=!ready||busy||!intent;
 $('prepare').disabled=!ready||busy||!intent
}
async function renewIntent(){
 intent=(await api('intent')).intent;buttons()
}
function sendClick(q,id){
 return new Promise((resolve,reject)=>{
  const frame=el('iframe'),form=el('form');
  frame.name='create'+id;frame.hidden=form.hidden=true;
  form.method='POST';form.action='/generate';form.target=frame.name;
  for(const [name,value] of Object.entries({page:token,intent:id,settings:JSON.stringify(q)})){
   const n=el('input');n.type='hidden';n.name=name;n.value=value;form.append(n)
  }
  function done(){clearTimeout(timer);frame.remove();form.remove()}
  function lost(){done();reject(Error('未取得提交状态，请刷新并核对历史，切勿重投。'))}
  const timer=setTimeout(lost,180000);
  frame.onload=()=>{
   try{
    if(frame.contentWindow.location.href==='about:blank')return;
    const r=JSON.parse(frame.contentDocument.body.textContent);done();
    if(r.error)reject(Error(r.error));else if(r.id===id)resolve(r);else lost()
   }catch{lost()}
  };
  document.body.append(frame,form);form.submit()
 })
}
bind('generate',async e=>{
 if(!e.isTrusted||!navigator.userActivation.isActive||document.hidden||busy||!intent||!ready)return;
 const q=settings(),id=intent;
 if(q.test)throw Error('研发任务请使用「查看生成方案」单独确认。');
 busy=true;intent=null;watching=null;buttons();
 $('generate').textContent='检查中…';say('正在检查资源、输入和 GPU…');
 try{
  const r=await sendClick(q,id);
  $('generate').textContent='处理中…';
  if(q.random)$('seed').value=r.seed;
  say('检查通过，正在核对本机授权…');
  while(true){
   const d=await api('detail',{id}),s=d.status;
   say(s.message||labels[s.state],['failed','missing','unknown'].includes(s.state));
   if(!['draft','waiting','running'].includes(s.state)){
    if(d.result){current=d;frame=0;side=true;render()}
    break
   }
   await new Promise(resolve=>setTimeout(resolve,850))
  }
 }finally{
  busy=false;$('generate').textContent='生成';await refresh()
 }
});
bind('prepare',async()=>{
 if(busy)return;busy=true;buttons();
 try{
  const q=settings();say('正在核对模型完整摘要、节点和 GPU…');$('prepare').textContent='核验中…';
  const data=await api('prepare',q);let rec=memo('recent');
  for(const m of data.plan.models)rec=[m.sha256,...rec.filter(h=>h!==m.sha256)].slice(0,10);
  store('recent',rec);await refresh();say('已保存方案，未提交 GPU。');
  if(JSON.stringify(q)!==JSON.stringify(settings())){say('表单已改变，原方案留在历史中。请重新预检。',true);return}
  $('seed').value=data.plan.settings.seed;current={...data,status:{state:'draft'}};frame=0;render();review(current)
 }finally{busy=false;$('prepare').textContent='查看生成方案';await renewIntent()}
});
async function health(){
 try{let s=await api('status'),d=s.device;$('health').className='';$('health').textContent='● 绘世在线　运行 '+s.running+' · 等待 '+s.waiting;
 $('device').textContent=d.name.replace(/^cuda:\d+ /,'').split(' :')[0]+' · 可用显存 '+(d.vram_free/1073741824).toFixed(1)+' GiB'}
 catch(e){$('health').textContent=e.message;$('health').className='error';$('device').textContent='GPU 状态未知'}
}
async function init(route='init'){
 ready=false;buttons();
 const prev=config?settings():null;
 config=await api(route);items=config.registry.items;
 $('checkpoint').replaceChildren();for(let m of models('checkpoints'))option($('checkpoint'),short(m.name)+' · '+m.arch,m.name,!!m.issue);
 localPrefs=await api('prefs');await bootStudio();fill($('sampler'),config.samplers);fill($('scheduler'),config.schedulers);loadCombos();restore(prev||config.defaults);
 ready=!config.warning;
 say(dailyLabel(await api('daily')));
 if(config.warning)say('显示上次索引，预检停用 · '+config.warning,true);
 await refresh()
}
async function linkedDraft(){
 const id=location.hash.slice(1);if(/^[a-f0-9]{32}$/.test(id))await openJob(id)
}
window.addEventListener('hashchange',wrap(linkedDraft));
window.studioAPI=api;window.addEventListener('DOMContentLoaded',wrap(async()=>{await init();await linkedDraft()}));health();
setInterval(wrap(async()=>{await health();await refresh()}),5000);

