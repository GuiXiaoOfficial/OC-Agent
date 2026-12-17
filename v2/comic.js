/* Page editor adapted from workflow/v1.1/studio_f1/app.js. No localStorage. */
(() => {
'use strict';
const root=document.getElementById('comic');
const $=id=>document.getElementById('cm-'+id);
const api=(route,q={})=>window.studioAPI('comic-'+route,q);
const names=['背景','人物','服装','对白'];
const labels=['左距','顶距','宽度','高度'];
const axes=['x','y','w','h'];
const options=['单格','左右两格','三格 · 上一下面两格','四格','五格','六格','七格','八格'];
let book,slot=0,layer=0,base='',version='',legacy=false,dirty=false,locked=false;
let undos=[],redos=[],assets=[],timer=0,seq=0,url='',init=false,previewing=false,pending=false;
const content=()=>book.content[slot], layout=()=>book.layout[slot];
const snapshot=()=>structuredClone({book,slot,layer});
const note=(txt,error=false)=>{$('note').textContent=txt;$('note').classList.toggle('cm-error',error)};
const guard=fn=>async(...args)=>{
  try { await fn(...args) }
  catch(err){note(err.message||String(err),true)}
};
function button(txt,title,fn) {
  const b=document.createElement('button'); b.type='button'; b.textContent=txt; b.title=title; b.onclick=guard(fn);return b
}
function panel(x,y,w,h){
  return {x,y,w,h,layers:names.map(()=>[true,0,0]),order:[0,1,2,3],zoom:[100,100,100]};
}
function grid(n){
  if(n===1)return [panel(0,0,1204,1657)];
  const rows=Math.ceil(n/2),h=Math.floor((1657-29*(rows-1))/rows),odd=n%2;
  return Array.from({length:n},(_,i)=>{
    const j=i+odd;
    return panel(odd&&!i?0:j%2*616,Math.floor(j/2)*(h+29),odd&&!i?1204:588,h);
  })
}
const blank=()=>({art:['','',''],line:''});
function scaffold(){
  root.innerHTML='<div class="cm-side">'+
   '<div class="cm-row"><h2>漫画项目</h2><span id="cm-state"></span></div>'+
   '<label>已存版本<select id="cm-projects"></select></label>'+
   '<div class="cm-row"><select id="cm-layout" aria-label="新建布局">'+options.map((s,i)=>'<option value="'+(i+1)+'">'+s+'</option>').join('')+'</select><button id="cm-new">新建</button><button id="cm-open">打开版本</button></div>'+
   '<label>作品标题<input id="cm-title" maxlength="18"></label>'+
   '<div class="cm-row"><h3>分镜</h3><button id="cm-add">＋ 添加画格</button><button id="cm-remove">移除本格</button></div>'+
   '<div id="cm-slots" class="cm-row"></div>'+
   '<label>本格对白<input id="cm-line" maxlength="64" placeholder="输入对白，留空隐藏文字栏"></label>'+
   '<div id="cm-geometry" class="cm-grid">'+axes.map((k,i)=>'<label>'+labels[i]+' · px<input id="cm-'+k+'" type="number" step="1"></label>').join('')+'</div>'+
   '<button id="cm-align">重排为等距画格</button>'+
   '<p id="cm-tips">画格区 1204 × 1657 px。增减画格会自动重排，后面的画格可遮住前一格。点选预览切换画格。</p>'+
   '</div><div class="cm-center">'+
   '<div class="cm-row"><button id="cm-undo">撤销</button><button id="cm-redo">重做</button><button id="cm-fit">放大</button><span id="cm-proof"></span><button id="cm-save" class="primary">保存版本</button><button id="cm-export">导出三种格式</button></div>'+
   '<div id="cm-board"><img id="cm-page" alt="漫画整页预览"></div>'+
   '<div class="cm-row"><span id="cm-note" role="status"></span><div id="cm-files"></div></div>'+
   '</div><div class="cm-side">'+
   '<h2 id="cm-active">当前画格</h2><div id="cm-layers"></div>'+
   '<div id="cm-controls"><div class="cm-grid">'+
   '<label>水平偏移<input id="cm-dx" type="number" step="1" min="-1204" max="1204"></label>'+
   '<label>垂直偏移<input id="cm-dy" type="number" step="1" min="-1657" max="1657"></label></div>'+
   '<label id="cm-scale">图像缩放 · %<input id="cm-zoom" type="number" step="5" min="25" max="250"></label>'+
   '<div class="cm-row"><button id="cm-up">上移一层</button><button id="cm-down">下移一层</button><button id="cm-reset">复位</button></div>'+
   '<div id="cm-picker"><div class="cm-row"><h3 id="cm-place"></h3><button id="cm-clear">清除本层</button></div>'+
   '<div class="cm-row"><select id="cm-filter" aria-label="素材来源"><option value="all">全部可用素材</option><option value="approved">仅已批准</option><option value="draft">待审草稿</option></select><button id="cm-refresh">刷新</button></div>'+
   '<div id="cm-assets"></div>'+
   '<div class="cm-row"><select id="cm-sample" aria-label="旧版书店素材"><option value="1">书店 · 进门</option><option value="2">书店 · 发现</option><option value="3">书店 · 窗边</option><option value="4">书店 · 翻页</option></select><button id="cm-split">载入三层草稿</button></div></div></div>'+
   '<p>点素材可替换选中层。等比居中裁切，透明 PNG 可叠放。普通图片不会自动抠图，书店三层仅有可见像素，移动人物可能露底。</p></div>';
  $('layout').value='4';
  const bind=(id,fn)=>$(id).onclick=guard(fn);
  bind('new',()=>create(Number($('layout').value)));
  bind('open',()=>task(openSaved));
  bind('save',()=>task(store));
  bind('export',()=>task(publish));
  bind('refresh',refreshAssets);
  bind('undo',()=>jump(undos,redos));
  bind('redo',()=>jump(redos,undos));
  bind('fit',()=>{$('fit').textContent=$('board').classList.toggle('cm-zoomed')?'适合页面':'放大'});
  bind('page',e=>{
    if(legacy||locked)return;
    const rect=$('page').getBoundingClientRect();
    const x=(e.clientX-rect.left)*1320/rect.width-58, y=(e.clientY-rect.top)*1900/rect.height-159;
    for(let i=book.layout.length-1;i>=0;i--){
      const g=book.layout[i];
      if(g.x<=x&&x<g.x+g.w&&g.y<=y&&y<g.y+g.h){slot=i;sync();break}
    }
  });
  bind('add',()=>change(()=>{
    book.content.push(blank());slot=book.content.length-1;book.layout.push(panel(0,0,588,814));align();
  }));
  bind('remove',()=>change(()=>{
    book.content.splice(slot,1);book.layout.splice(slot,1);slot=Math.max(0,slot-1);align();
  }));
  bind('align',()=>change(align));
  bind('up',()=>order(1)); bind('down',()=>order(-1));
  bind('reset',()=>change(()=>{
    layout().layers[layer]=[true,0,0];if(layer<3)layout().zoom[layer]=100;
  }));
  bind('clear',()=>change(()=>{content().art[layer]=''}));
  bind('split',()=>change(()=>{
    content().art=[0,1,2].map(n=>'bookshop-'+$('sample').value+'-'+n);
    layout().layers=names.map(()=>[true,0,0]);layout().zoom=[100,100,100];layout().order=[0,1,2,3];
  }));
  $('filter').onchange=showAssets;
  // When blur and a click coincide, keep the target layer/thumbnail mounted.
  const field=fn=>change(fn,true);
  $('title').onchange=()=>field(()=>{book.title=$('title').value.trim()||'未命名短篇'});
  $('line').onchange=()=>field(()=>{content().line=$('line').value});
  for(const k of axes)$(k).onchange=()=>field(()=>{
    const g=layout();
    const range={x:[0,1204-g.w],y:[0,1657-g.h],w:[200,1204-g.x],h:[220,1657-g.y]}[k];
    g[k]=bounded(k,...range)
  });
  $('dx').onchange=()=>field(()=>layout().layers[layer][1]=bounded('dx',-1204,1204));
  $('dy').onchange=()=>field(()=>layout().layers[layer][2]=bounded('dy',-1657,1657));
  $('zoom').onchange=()=>field(()=>layout().zoom[layer]=bounded('zoom',25,250));
  window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue=''}});
}
function bounded(id,a,b){return Math.min(b,Math.max(a,Math.round(Number($(id).value))))}
function align(){
  grid(book.content.length).forEach(({x,y,w,h},i)=>Object.assign(book.layout[i],{x,y,w,h}))
}
function order(d){
  const arr=layout().order,i=arr.indexOf(layer),j=i+d;
  if(j>=0&&j<4)change(()=>[arr[i],arr[j]]=[arr[j],arr[i]]);
}
function showAssets(){
  const box=$('assets');box.replaceChildren();
  if(legacy||layer===3)return;
  for(const a of assets){
    const approved=a.review==='approved';
    if(a.review==='rejected'||!(/^[a-f0-9]{32}-[0-3]$/).test(a.id))continue;
    if($('filter').value==='approved'&&!approved||$('filter').value==='draft'&&approved)continue;
    const b=button(approved?'已批准':'草稿',(a.title||'素材')+' · '+a.id,()=>change(()=>{
      content().art[layer]=a.id;layout().layers[layer]=[true,0,0];layout().zoom[layer]=100;
    }));
    const im=document.createElement('img');im.alt=a.title||a.id;im.loading='lazy';im.src=a.url;
    b.prepend(im);b.dataset.asset=a.id;
    b.classList.toggle('cm-on',content().art[layer]===a.id);box.append(b);
  }
  if(!box.children.length)box.textContent='没有符合条件的素材';
}
async function refreshAssets(){
  assets=(await window.studioAPI('assets',{})).items;showAssets()
}
function rowButtons(){
  $('slots').replaceChildren(...book.content.map((_,i)=>{
    const b=button('第 '+(i+1)+' 格','切换画格',()=>{slot=i;sync()});
    b.classList.toggle('cm-on',i===slot);return b
  }));
  $('layers').replaceChildren(...[...layout().order].reverse().map(n=>{
    const row=document.createElement('div'),check=document.createElement('input');
    check.type='checkbox';check.checked=layout().layers[n][0];check.disabled=legacy;
    check.setAttribute('aria-label','显示'+names[n]);check.onchange=()=>change(()=>layout().layers[n][0]=check.checked);
    const id=legacy?content().art:content().art[n];
    const detail=n===3?(content().line||'空'):(legacy?'书店 '+id:!id?'空':id.startsWith('bookshop-')?'书店 '+id.split('-')[1]:id.slice(0,9)+' · '+id.slice(-1));
    const b=button(names[n]+'　'+detail,'选择'+names[n]+'层',()=>{layer=n;sync()});
    b.dataset.layer=n;row.classList.toggle('cm-on',layer===n);row.append(check,b);return row
  }));
}
function sync(typing=false){
  $('state').textContent=legacy?'V1.1 · 只读':dirty?'未保存':version?'已存档':'新建';
  $('active').textContent='第 '+(slot+1)+' 格 · 图层';
  $('title').value=book.title;$('line').value=content().line;
  for(const id of ['geometry','align','controls','tips'])$(id).hidden=legacy;
  for(const k of ['title','line','save'])$(k).disabled=legacy;
  $('undo').disabled=!undos.length;$('redo').disabled=!redos.length;
  $('undo').title=undos.length?'撤销上一步':'暂无可撤销的修改';
  $('redo').title=redos.length?'重做修改':'暂无已撤销的修改';
  $('add').disabled=legacy||book.content.length>=8;$('remove').disabled=legacy||book.content.length<=1;
  $('add').title='最多 8 格，添加后自动重排';$('remove').title='至少保留 1 格，移除后自动重排';
  $('export').disabled=legacy||!version;
  $('export').title=legacy?'V1.1 仅供查阅':!version?'请先保存当前版本':'校验并导出 PNG、PDF 和 CBZ';
  if(typing)$('layers').querySelector('[data-layer="3"]').textContent='对白　'+(content().line||'空');
  else rowButtons();
  if(legacy)return;
  const g=layout();
  for(const k of axes)$(k).value=g[k];
  $('dx').value=g.layers[layer][1];$('dy').value=g.layers[layer][2];
  $('scale').hidden=$('picker').hidden=layer===3;
  $('zoom').value=g.zoom[layer]??100;
  $('up').disabled=g.order.indexOf(layer)===3;$('down').disabled=g.order.indexOf(layer)===0;
  $('up').title='移向画面前方，首层不能再上移';$('down').title='移向画面后方，底层不能再下移';
  $('place').textContent='替换'+names[layer]+'层';if(!typing)showAssets()
}
function show(urlNext){
  if(url.startsWith('blob:'))URL.revokeObjectURL(url);
  url=urlNext;$('page').src=url;
}
function preview(){
  seq++;clearTimeout(timer);$('proof').textContent='更新预览…';
  timer=setTimeout(draw,140)
}
async function draw(){
  if(previewing){pending=true;return}
  if(legacy||version)return;
  const tag=seq;previewing=true;
  try {
    const r=await api('preview',{page:book});if(tag!==seq)return;
    const bytes=Uint8Array.from(atob(r.jpeg),ch=>ch.charCodeAt(0));
    show(URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'})));
    $('proof').textContent=r.draft?'草稿 · 待审':'素材已审'
  }catch(e){
    if(tag===seq){note(e.message,true);$('proof').textContent='预览未更新'}
  }finally{
    previewing=false;if(pending){pending=false;draw()}
  }
}
function touch(typing=false){
  version='';dirty=true;$('files').replaceChildren();note('保存后可导出 PNG、PDF 和 CBZ');sync(typing);preview()
}
function change(fn,typing=false){
  if(legacy||locked)return;
  undos.push(snapshot());if(undos.length>40)undos.shift();redos=[];fn();touch(typing)
}
function jump(from,to){
  if(!from.length||locked)return;
  to.push(snapshot());({book,slot,layer}=from.pop());touch()
}
function safe(){return !dirty||confirm('离开后会放弃未保存的修改，继续吗？')}
function create(n){
  if(!safe())return;
  base=version='';slot=layer=0;undos=[];redos=[];dirty=legacy=false;
  book={title:'未命名短篇',content:Array.from({length:n},blank),layout:grid(n)};
  $('files').replaceChildren();note('选择画格和图层，再点右侧素材。');sync();preview();
}
async function refreshProjects(key){
  const r=await api('list');
  const sel=$('projects'),current=key||sel.value;
  sel.replaceChildren(...r.items.map(x=>new Option((x.legacy?'V1.1 · ':'')+x.title+' · '+x.at.slice(5,19).replace('T',' ')+' · '+x.key.slice(-6),x.key)));
  if(r.items.some(x=>x.key===current))sel.value=current;
  $('open').disabled=!r.items.length;
  if(r.issues.length)note('部分记录不可读 · '+r.issues.join(' / '),true)
}
async function task(fn){
  if(locked)return;locked=true;root.inert=true;
  try{await fn()}finally{root.inert=false;locked=false}
}
function saved(r){
  seq++;clearTimeout(timer);legacy=r.legacy;dirty=false;version=base=r.key;book=r.page;
  $('files').replaceChildren();sync();show('/comic-file/'+r.key+'/preview.png');
  $('proof').textContent=legacy?'只读':r.draft?'草稿 · 待审':'素材已审'
}
async function openSaved(){
  if(!safe())return;
  const r=await api('open',{key:$('projects').value});
  slot=layer=0;undos=[];redos=[];saved(r);
  note(legacy?'V1.1 原始预览与版面只读。点击新建可返回编辑。':'已重开 · '+r.key)
}
async function store(){
  note('正在核对素材并保存…');
  const r=await api('save',{page:book,parent:base});
  saved(r);note('已保存 · '+r.key);await refreshProjects(r.key)
}
async function publish(){
  note('正在核验存档、PDF 和 CBZ…');
  const r=await api('export',{key:version});$('files').replaceChildren();
  for(const ext of ['png','pdf','cbz']){
    const a=document.createElement('a');a.href='/comic-file/'+r.key+'/page.'+ext;
    a.download='Studio-'+r.key.slice(-8)+'.'+ext;a.textContent=ext.toUpperCase();$('files').append(a)
  }
  note((r.draft?'草稿':'单页')+'已导出 · '+r.key)
}
window.openComic=guard(async()=>{
  if(!init){scaffold();init=true;create(4)}
  await Promise.all([refreshProjects(),refreshAssets()])
});
})();

