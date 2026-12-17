'use strict';
(()=>{
let catalog,selection=null,test=false,chosen=[],all=[];
const sessionKey='development';
function go(k){
 for(let n of ['work','editor','assets','comic'])$(n).hidden=n!==k;
 for(let b of document.querySelectorAll('[data-page]'))b.classList.toggle('selected',b.dataset.page===k)
}
window.workPage=()=>go('work');
const active=()=>current?.result?{id:current.id+'-'+frame,hash:current.result.hashes[frame],url:imageUrl(),title:'候选 · '+current.plan.settings.seed}:mode==='img'&&source?{id:window.parentAsset,hash:source,url:'/source/'+source}:null;
async function edit(a){go('editor');await window.openEditor(a)}
for(const b of document.querySelectorAll('[data-page]'))b.onclick=wrap(async()=>{
 const k=b.dataset.page;
 if(k==='editor')return edit(active());
 go(k);if(k==='assets')await assets();if(k==='comic')await window.openComic()
});
bind('paint',()=>edit(active()));
window.inputAsset=a=>{
 window.parentAsset=a.id||'';selection=null;$('clearMask').hidden=true;$('finish').value='';$('pad').checked=false;
 if(a.size.every(v=>v>=256&&v<=1536&&v%8===0)){[$('width').value,$('height').value]=a.size;sync()}
};
window.toGeneration=async(a,e,pos,neg,denoise)=>{
 if(!pos.trim())throw Error('请填写局部正向提示词');
 go('work');source=a.hash;switchTo('img');window.inputAsset(a);selection=e;
 $('clearMask').hidden=false;$('positive').value=pos;$('negative').value=neg;$('denoise').value=denoise;$('batch').value=1;
 $('width').value=a.size[0];$('height').value=a.size[1];sync();
 say('已启用严格局部模式。原尺寸、选区外 RGB 保护。核对模型及参考后预检。')
};
bind('clearMask',()=>{selection=null;$('clearMask').hidden=true;$('finish').value='';say('已切换整图重绘')});
$('crop').onchange=()=>{if($('crop').checked)$('pad').checked=false};
$('pad').onchange=()=>{if($('pad').checked)$('crop').checked=false};
function useRef(k,h){
 $(k+'Hash').value=h;$(k+'Preview').hidden=!h;
 if(h)$(k+'Preview').src='/media/'+h;
 $(k+'On').checked=!!h;$(k+'State').textContent=h?' · 已开启':'';
 $(k+'Box').open=!!h;
}
function control(k,title,role,base){
 const root=el('details');root.id=k+'Box';
 const summary=el('summary',title),state=el('span');state.id=k+'State';summary.append(state);
 const label=el('label',undefined,'check'),on=el('input');on.id=k+'On';on.type='checkbox';
 label.append(on,document.createTextNode('启用此条件'));on.onchange=()=>state.textContent=on.checked?' · 已开启':'';
 const list=el('select'),pic=el('img'),h=el('input'),file=el('input');
 h.type='hidden';h.id=k+'Hash';file.id=k+'File';file.type='file';file.accept='image/png';pic.id=k+'Preview';pic.hidden=true;
 list.id=k+'List';option(list,k==='ip'?'选择参考或上传 PNG':'选择骨架或上传 OpenPose','');
 if(k==='ip'){for(let [key,v] of Object.entries(catalog.refs))option(list,'夜间对照专用 · '+v,key,!test)}
 else catalog.poses.forEach((v,i)=>option(list,['V1.1 · 检测骨架','V1.1 · 侧身骨架'][i],v));
 list.onchange=()=>useRef(k,list.value);
 file.onchange=wrap(async()=>{if(file.files[0]){const a=await api('upload',file.files[0]);list.value='';useRef(k,a.hash);file.value=''}});
 root.append(summary,label,list,file,h,pic);
 for(const t of (k==='ip'?[role,'clip_vision']:[role])){
  let s=el('select');s.id=k+(t===role?'Model':'Vision');s.setAttribute('aria-label',t);
  for(const m of items.filter(m=>m.role===t&&!m.issue))option(s,m.name,m.name);
  if(!s.length)option(s,'缺少兼容模型','',true);root.append(s)
 }
 const grid=el('div',undefined,'row');
 for(let [id,name,value] of [['Weight','强度',base],['Start','开始',0],['End','结束',k==='ip'?.75:.8]]){
  let l=el('label',name),n=el('input');Object.assign(n,{id:k+id,type:'number',step:.05,min:0,max:id==='Weight'?1.5:1,value});l.append(n);grid.append(l)
 }
 root.append(grid);$('controls').append(root)
}
supplement=q=>{
 let extra=test?{test:true}:{};
 if(q.mode==='img'){
  if(window.parentAsset)extra.parent=window.parentAsset;
  if(selection)extra.edit=selection;
  if($('pad').checked)extra.pad=true;
  if($('finish').value)extra.finish=$('finish').value
 }
 for(const k of ['ip','pose'])if($(k+'On').checked){
  extra[k]={hash:$(k+'Hash').value,model:$(k+'Model').value,weight:+$(k+'Weight').value,start:+$(k+'Start').value,end:+$(k+'End').value};
  if(k==='ip')extra[k].vision=$('ipVision').value
 }
 return extra
};
reloadControls=q=>{
 selection=q.edit||null;window.parentAsset=q.parent||'';$('clearMask').hidden=!selection;$('pad').checked=!!q.pad;$('finish').value=q.finish||'';
 for(const k of ['ip','pose']){
  const a=q[k];useRef(k,a?.hash||'');$(k+'List').value=a?.hash||'';
  if(a)for(let p of ['Weight','Start','End','Model','Vision'])if($(k+p))$(k+p).value=a[p.toLowerCase()]
 }
};
const tags=()=>catalog.profile.tags;
$('preset').onchange=wrap(()=>{
 const i=+$('preset').value,roles=catalog.profile.presets[i][1];
 if(roles){
  $('checkpoint').value=items.find(m=>m.role==='illustrious'&&!m.issue)?.name||'';
  layers=roles.map(([role,model])=>({name:items.find(m=>m.role===role&&!m.issue)?.name||'',model,clip:0}));refreshLayers();
  const keys=i===0?['画风']:['身份',...(i===2?['黑套']:i===3?['白套']:[]),'姿态','场景','光照','构图','画风'];
  $('positive').value=keys.map(k=>tags()[k]).join(', ');$('negative').value=config.defaults.negative;
  if(i===4)$('positive').focus()
 }else $('add').focus()
});
bind('groups',()=>{
 const inputs=[];
 for(const [k,v] of Object.entries(tags())){
  let l=el('label',undefined,'check'),t=el('input');t.type='checkbox';t.checked=$('positive').value.includes(v);
  t.onchange=()=>{let p=$('positive').value;if(t.checked&&!p.includes(v))p+=', '+v;
   if(!t.checked)p=p.replace(v,'');$('positive').value=p.replace(/,\s*,/g,',').replace(/^[, ]+|[, ]+$/g,'')};
  l.append(t,document.createTextNode(k+' · '+v));inputs.push(l)
 }
 show('提示词分组',el('p','选中会追加完整标签，取消会移除对应原文。提交以左侧文本为准。'),...inputs,btn('完成',closePanel))
});
function params(){
 let s=$('params');s.replaceChildren();option(s,'参数方案','');
 memo('parameters').forEach((x,i)=>option(s,x.name,i));
 s.onchange=()=>{if(s.value!==''){restore(memo('parameters')[+s.value].settings);s.value=''}}
}
bind('saveParams',async()=>{let name=prompt('参数方案名称');if(name){let value=[{name,settings:settings()},...memo('parameters')];localPrefs=await api('prefs',{name:'parameters',value});params();say('已保存到项目本机')}});
bind('profile',()=>{
 const p=catalog.profile;
 let grid=el('div',undefined,'grid');
 for(const [n,h] of Object.entries(catalog.masters)){
  let a=el('a'),im=el('img');a.href=im.src='/media/'+h;a.target='_blank';a.rel='noopener';a.append(im,el('p',n.split('/').pop()));grid.append(a)
 }
 show(p.name+' · '+p.version,...['identity','face','eyes','hair','proportions','accessories','black','white','recommended'].map(k=>el('p',p[k])),
 el('h3','V0.2 八张冻结母版 · 只读索引'),grid,el('p','母版不开放任意编辑。夜间对照仅引用已核验的 V0.2 面部同字节副本。','muted'))
});
async function sessionView(){
 const s=await api('session');test=s.active&&!!sessionStorage.getItem(sessionKey);
 if($('ipList'))for(const op of $('ipList').options)if(op.value)op.disabled=!test;
 $('system').textContent=test?'测试 · '+s.remaining:'设置';$('system').classList.toggle('live',test);
 return s
}
async function system(){
 let s=await sessionView(), policy=await api('daily');
 const title=el('h3','日常生成 · '+dailyLabel(policy));title.id='dailyState';
 function change(text,mode,id){
  const b=btn(text,async e=>{
   if(!e.isTrusted)return;
   b.disabled=true;
   const next=await api('daily-disable',{mode});
   say(dailyLabel(next));await renewIntent();await system()
  });b.id=id;return b
 }
 const actions=box();
 if(policy.mode==='active')actions.append(change('撤销持续授权','ask','dailyRevoke'));
 if(policy.mode==='each')actions.append(change('下次询问持续授权','ask','dailyAsk'));
 else actions.append(change('恢复逐次确认','each','dailyEach'));
 let b=btn(s.active?'撤销本轮研发授权':'申请本轮研发会话',async()=>{
  b.disabled=true;
  if(s.active){await api('revoke');sessionStorage.removeItem(sessionKey)}
  else{let r=await api('begin',{confirm:true});sessionStorage.setItem(sessionKey,r.key)}
  await system()
 });b.id=s.active?'revoke':'begin';
 show('本机设置 · '+config.version+' · '+config.build,
 title,el('p',policy.since?'首次授权时间 '+new Date(policy.since).toLocaleString():'尚无有效的持续授权'),
 el('p','仅当前 Windows 用户在本机 Chrome 点击「生成」时生效。'+policy.features+'。CPU 锐化和插值放大仍用编辑页。'),
 el('p',policy.excludes,'muted'),actions,el('p','撤销会阻止尚未发送的日常任务，已提交任务仍会完成。','muted'),
 el('h3','本机环境与独立研发会话'),el('p',$('device').textContent),el('p','Studio 18745 · 绘世 8188 · 仅本机。生成前会检查其他工作室状态。请勿跨窗口同时提交。'),
 el('p','夜间补测需本机窗口确认，45 分钟内仅 C、Mix 各一次，固定 V0.2 面部原图。已预留条件不可重投，测试图禁止正式入库。'),
 el('p',s.active?'剩余 '+s.remaining+' 次 · '+s.seconds+' 秒':'未开启研发会话'),b,
 el('p','区域增强可使用手工蒙版。自动人脸检测、骨架提取、模型超分暂无已验证资源。原生断线可能缺帧，请按任务编号核对，切勿重投。','muted'))
}
bind('system',system);window.refreshGrant=sessionView;
const nameOf={pending:'待审核',rejected:'已驳回',approved:'已批准'};
function zoom(a){let im=el('img'),link=el('a','原尺寸 PNG ↗');im.src=link.href=a.url;link.target='_blank';link.rel='noopener';$('dialog').classList.add('wide');show(a.title,im,link,el('pre',JSON.stringify(a,null,2)))}
async function annotation(a){
 const title=el('input'),tags=el('input'),cat=el('select');title.value=a.title;tags.value=a.tags;tags.placeholder='标签，以空格分隔';
 fill(cat,all.categories);cat.value=a.category;
 const update=async q=>{await api('annotate',{id:a.id,hash:a.hash,...q});closePanel();await assets()};
 const buttons=[btn('保存标注',()=>update({tags:tags.value,title:title.value,category:cat.value,favorite:a.favorite}))];
 if(!a.session&&a.review==='pending')buttons.push(btn('批准并正式入库…',()=>update({review:'approved'})),btn('驳回…',()=>update({review:'rejected'})));
 show('素材标注与人工终审',el('p',a.session?'研发测试图 · 不开放正式审核':nameOf[a.review]),title,cat,tags,box(...buttons),el('pre',JSON.stringify(a,null,2)))
}
function draw(){
 const gallery=$('gallery'),term=$('searchAsset').value.toLowerCase(),kind=$('category').value;gallery.replaceChildren();
 for(const a of all.items){
  if(!(JSON.stringify(a).toLowerCase().includes(term)&&(!kind||kind===a.category||kind===a.review||kind==='star'&&a.favorite)))continue;
  const n=el('div',undefined,'card'),p=el('img'),t=el('input'),lab=el('label',undefined,'check');
  p.loading='lazy';p.src=a.url;p.alt=a.title;p.onclick=()=>zoom(a);t.type='checkbox';t.checked=chosen.includes(a.id);
  t.onchange=()=>{chosen=t.checked?[...chosen,a.id]:chosen.filter(k=>k!==a.id)};lab.append(t,document.createTextNode('对照'));
  n.dataset.asset=a.id;
  let fav=btn(a.favorite?'★':'☆',async()=>{await api('annotate',{id:a.id,hash:a.hash,category:a.category,title:a.title,tags:a.tags,favorite:!a.favorite});await assets()});
  n.append(p,box(el('h3',a.title),fav),el('p',a.size.join(' × ')+' · '+(a.session?'测试 · ':'')+nameOf[a.review]+' · '+a.category+' '+a.tags),
     box(lab,btn('参数 / 标注',()=>annotation(a))),box(btn('图生图',async()=>{go('work');await upload(await (await fetch(a.url)).blob());window.parentAsset=a.id}),
     btn('编辑',()=>edit(a)),btn('参考',async()=>{let r=await api('upload',await (await fetch(a.url)).blob());go('work');useRef('ip',r.hash)})));
  if(a.parent)n.append(btn('父图 · '+a.parent.slice(0,12),()=>zoom(all.items.find(r=>r.id===a.parent))));
  gallery.append(n)
 }
 if(!gallery.children.length)gallery.append(el('p','没有符合条件的素材'))
}
async function assets(){
 all=await api('assets');$('warnings').textContent=all.warnings.join(' / ');
 const s=$('category'),v=s.value;s.replaceChildren();option(s,'全部素材','');option(s,'收藏','star');
 for(const [id,label] of Object.entries(nameOf))option(s,label,id);
 for(const k of all.categories)option(s,k,k);s.value=v;s.onchange=$('searchAsset').oninput=draw;draw()
}
bind('diff',()=>{
 if(chosen.length!==2)throw Error('请勾选两张素材进行对照');
 let grid=el('div',undefined,'grid');for(let k of chosen){let a=all.items.find(r=>r.id===k),im=el('img');im.src=a.url;im.alt=a.title;grid.append(im)}
 $('dialog').classList.add('wide');show('并排对照',grid,el('p',chosen.join('   /   ')))
});
bootStudio=async()=>{
 const data=await api('profile');
 if(config.version!=='2.0.0-rc2'||config.build!=='studio-rc2-daily-v1'||Object.keys(data.masters).length!==8||
    !Object.keys(data.masters).every(path=>path.startsWith('reference/母版/v0.2/'))||
    Object.keys(data.refs).join()!=='893ed045b79450988b3af20f40477171a38f784168ffc9691104fb48fcd0ae12'){
  $('prepare').disabled=true;$('profile').disabled=true;$('system').disabled=true;
  $('emptyTitle').textContent='视觉源版本不匹配';
  $('emptyText').textContent='当前服务 '+config.version+'，需载入 V0.2 八图映射。已停用生成与旧参考。';
  throw Error('服务与视觉源不匹配，请经授权重载 18745 后刷新。资产库和漫画仍可查看。')
 }
 catalog=data;await sessionView();$('preset').replaceChildren();
 catalog.profile.presets.forEach(([label],i)=>option($('preset'),label,i));$('preset').value='1';
 $('controls').replaceChildren();control('ip','角色参考 · IPAdapter','ipadapter',.55);control('pose','姿态控制 · OpenPose','controlnet',.7);params()
};
})();
