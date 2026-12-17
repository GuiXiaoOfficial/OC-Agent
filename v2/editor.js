/* Studio V2 editor, derived from production_pilot/app.js. All user values are
   assigned as text or form values. No task is submitted from this component. */
(() => {
  'use strict';
  const root = document.getElementById('editor');
  const $ = key => document.getElementById('ed' + key);
  root.innerHTML = `
    <aside>
      <div class="row"><h3>选区工具</h3><label class="upload">打开 PNG<input type="file" id="edFile" accept="image/png"></label></div>
      <div class="switch"><button class="selected" id="edDraw">画笔 · 补回</button><button id="edErase">橡皮</button></div>
      <label>直径 <output id="edDiameter"></output><input type="range" min="2" max="320" value="48" id="edBrush"></label>
      <div class="grid"><button id="edUndo">撤销</button><button id="edRedo">重做</button></div>
      <div class="edTools"><button id="edInvert">反选</button><button id="edClear">清空</button><button id="edReset" title="恢复最近导入的蒙版，未导入则恢复为空">复位</button></div>
      <div class="grid"><label class="upload">导入蒙版<input type="file" id="edImport" accept="image/png"></label><button id="edExport">导出蒙版</button></div>
      <p class="muted">白色为选区。导入同尺寸 PNG，按透明度与亮度二值化。复位恢复导入时的选区。</p>
      <label>向内羽化 <output id="edSoft"></output><input type="range" id="edFeather" min="0" max="64" value="5"></label>
      <div class="edHr"></div>
      <h3>局部换色 <small>CPU</small></h3>
      <div class="grid"><label>上方<input type="color" id="edTop" value="#8ba4bf"></label><label>下方<input type="color" id="edLow" value="#71959c"></label></div>
      <label>换色强度 <output id="edPower"></output><input type="range" id="edStrength" min="1" max="100" value="68"></label>
      <label>渐变比例 <output id="edBlend"></output><input type="range" id="edGradient" min="0" max="100" value="100"></label>
      <button id="edTint">换色并另存候选</button>
    </aside>
    <div class="edCenter">
      <div class="bar">
        <h3 id="edTitle">图像编辑</h3>
        <button id="edOverlay">隐藏选区</button>
        <select id="edZoom" aria-label="画布缩放"><option value="0">适合窗口</option><option value="0.5">50%</option><option value="1">100%</option><option value="2">200%</option><option value="4">400%</option></select>
      </div>
      <div id="edStatus" role="status">打开本机 PNG，或从素材库选择候选进入编辑。</div>
      <div class="edStage" id="edStage">
        <div id="edEmpty"><h2>打开一张图片</h2><p>涂抹要修改的位置，青色显示选区。</p><button id="edChoose">选择 PNG</button></div>
        <div id="edViewport" hidden><div id="edBoard"><img id="edSrc" alt="原图"><canvas id="edMask" aria-label="自由绘制选区"></canvas><span id="edCursor" hidden></span></div></div>
        <div id="edPair" hidden><figure><img id="edBefore" alt="原图"><figcaption>原图</figcaption></figure><figure><img id="edAfter" alt="新候选"><figcaption id="edResult"></figcaption></figure></div>
      </div>
      <div class="row"><span id="edCount" class="muted"></span><span id="edInfo" class="muted"></span></div>
      <div class="row" id="edChoices" hidden>
        <button id="edBack">返回原图</button><button id="edView">原尺寸查看</button><button id="edContinue" class="primary">继续编辑候选</button>
      </div>
      <button id="edShow" hidden>查看上次 CPU 效果</button>
    </div>
    <aside>
      <h3>局部重绘 <small>GPU</small></h3>
      <p class="muted">手绘面部、手部、服装或背景选区。加噪可向外延伸，严格合成只改选区内的 RGB。</p>
      <label>局部正向提示词<textarea id="edPositive" rows="3" maxlength="6000" placeholder="填写将提交的完整提示词"></textarea></label>
      <label>反向提示词<textarea id="edNegative" rows="3" maxlength="6000" placeholder="不希望出现的特征"></textarea></label>
      <div class="grid">
        <label>降噪强度<input id="edDenoise" type="number" min=".01" max="1" step=".01" value=".38"></label>
        <label>加噪扩张 px<input id="edGrow" type="number" min="0" max="128" value="8"></label>
      </div>
      <button id="edGPU" class="primary">带选区前往生成 →</button>
      <p id="edWhy" class="muted"></p>
      <div class="edHr"></div>
      <h3>全图增强 <small>CPU</small></h3>
      <label>Lanczos 插值<select id="edScale"><option value="1">原尺寸</option><option value="1.5">1.5 ×</option><option value="2" selected>2 ×</option><option value="3">3 ×</option><option value="4">4 ×</option></select></label>
      <label>锐化 <output id="edSharpness"></output><input type="range" id="edAmount" min="0" max="250" value="65"></label>
      <p class="muted">锐化为 0 时只放大。成图单边 ≤ 4096 px，文件 ≤ 24 MiB。不使用生成模型。</p>
      <p class="muted" id="edTarget"></p>
      <button id="edSharp">增强并另存候选</button>
    </aside>`;

  const layer = $('Mask'), ctx = layer.getContext('2d', {willReadFrequently:true});
  const api = (...args) => window.studioAPI(...args);
  let asset, result, original, previous, next, cursor, busy=false, draw=true, pixels=0, pair=false;
  const count = () => layer.width * layer.height;
  const say = (s, bad=false) => {
    $('Status').textContent = s;
    $('Status').classList.toggle('error', bad);
  };
  const guard = fn => async (...args) => {
    if (busy) return;
    busy = true;
    root.inert = true;
    try { await fn(...args); }
    catch (err) { say(err.message || String(err), true); }
    finally { root.inert = false; busy = false; }
  };
  const bind = (key, fn) => { $(key).onclick = guard(fn); };
  function choose(key, fn) {
    $(key).onchange = guard(async () => {
      const file = $(key).files[0];
      $(key).value = '';
      if (!file) return;
      if (file.type !== 'image/png' || file.size > 24*1024*1024) throw Error('请选择 24 MiB 以内的 PNG');
      await fn(file);
    });
  }
  for (const [key, out, unit] of [['Brush','Diameter',' px'], ['Feather','Soft',' px'], ['Strength','Power','%'], ['Gradient','Blend','%'], ['Amount','Sharpness','%']]) {
    $(key).oninput = () => { $(out).value = $(key).value + unit; };
    $(key).oninput();
  }
  function sync() {
    const blocked = !asset || pair;
    const missing = pixels < 11 || pixels === count();
    $('Count').textContent = asset ? '已选 ' + pixels.toLocaleString() + ' px · ' + (100*pixels/count()).toFixed(2) + '%' : '';
    const cannotPaint = asset && asset.size.some(v=> v<256 || v>1536 || v%8);
    $('Why').textContent = !asset ? '请先打开原图。' : pair ? '请先选择要继续编辑的版本。' :
      cannotPaint ? 'GPU 原尺寸重绘要求宽高为 256–1536 px 且均为 8 的倍数。换色仍可使用。' :
      missing ? '重绘和换色需要至少选中 11 px，并保留未选区。' : '将在工作台核对完整提示词、模型和尺寸，仍需预检及确认。';
    for (const key of ['Invert','Reset','Clear','Overlay','Erase','Draw','Zoom','Sharp','Export','Import']) $(key).disabled = blocked;
    $('Undo').disabled = blocked || !previous.length;
    $('Redo').disabled = blocked || !next.length;
    $('Tint').disabled = blocked || missing;
    $('GPU').disabled = blocked || missing || cannotPaint;
    const tooLarge = asset && Math.max(...asset.size)*+$('Scale').value > 4096;
    const noChange = +$('Scale').value===1 && +$('Amount').value===0;
    $('Sharp').disabled = blocked || tooLarge || noChange;
    $('Target').textContent = blocked ? '' : tooLarge ? '超出尺寸上限，请降低倍率。' :
      noChange ? '请选择放大倍率或调高锐化。' :
      '预计成图 ' + asset.size.map(v=> Math.round(v*+$('Scale').value)).join(' × ') + ' px';
    $('Pair').hidden = $('Choices').hidden = !pair;
    $('Show').hidden = pair || !result;
    $('Viewport').hidden = !asset || pair;
    $('Empty').hidden = !!asset;
  }
  $('Scale').onchange=sync;
  $('Amount').addEventListener('input',sync);
  function snapshot() {
    const data = ctx.getImageData(0, 0, layer.width, layer.height).data;
    const selection = new Uint8Array(count());
    pixels = 0;
    for(let i=0; i<selection.length; i++) {
      if(data[i*4+3] > 127) { selection[i] = 255; pixels++; }
    }
    return selection;
  }
  function restore(selection) {
    const image = ctx.createImageData(layer.width, layer.height), data = image.data;
    pixels = 0;
    for(let i=0; i<selection.length; i++) {
      if (!selection[i]) continue;
      const p=i*4;
      data[p]=13; data[p+1]=221; data[p+2]=178; data[p+3]=255;
      pixels++;
    }
    ctx.putImageData(image,0,0);
    overlay(true);
    sync();
  }
  function remember() {
    previous.push(snapshot());
    if(previous.length > Math.min(40, Math.floor(64*1024*1024/count()))) previous.shift();
    next = [];
  }
  bind('Undo', () => { next.push(snapshot()); restore(previous.pop()); });
  bind('Redo', () => { previous.push(snapshot()); restore(next.pop()); });
  bind('Invert', () => { remember(); restore(previous.at(-1).map(x=>255-x)); });
  bind('Clear', () => { remember(); restore(new Uint8Array(count())); });
  bind('Reset', () => { remember(); restore(original); });
  function overlay(on) {
    layer.classList.toggle('edHidden', !on);
    $('Overlay').textContent = on ? '隐藏选区' : '显示选区';
  }
  bind('Overlay', () => overlay(layer.classList.contains('edHidden')));
  function zoom() {
    if (!asset || pair) return;
    const view = $('Viewport');
    const scale = +$('Zoom').value || Math.min(view.clientWidth/layer.width, view.clientHeight/layer.height);
    $('Board').style.width = layer.width*scale+'px';
    $('Board').style.height = layer.height*scale+'px';
  }
  $('Zoom').onchange = zoom;
  new ResizeObserver(zoom).observe($('Viewport'));
  async function load(item, blob) {
    if (!blob) {
      if(new URL(item.url, location.href).origin !== location.origin) throw Error('只支持工作台本机图片');
      const r = await fetch(item.url, {redirect:'error'});
      if (!r.ok) throw Error('读取候选失败，原图保持不变');
      blob = await r.blob();
    }
    const up = await api('upload', blob);
    if (item.hash && up.hash !== item.hash) throw Error('候选摘要发生变化');
    const src = '/source/'+up.hash;
    const image = new Image();
    image.src = src;
    await image.decode();
    if (image.naturalWidth !== up.size[0] || image.naturalHeight !== up.size[1]) throw Error('浏览器与服务器识别的图片尺寸不一致');
    asset = {...item, url:src, size:up.size, hash:up.hash};
    $('Src').src = src;
    $('Title').textContent = asset.title || '本机原图';
    $('Info').textContent = up.size.join(' × ')+' px · '+up.hash.slice(0,10);
    [layer.width,layer.height] = up.size;
    $('Positive').value = document.getElementById('positive')?.value || '';
    $('Negative').value = document.getElementById('negative')?.value || '';
    previous = []; next = []; pair=false; result=null; cursor=null;
    original = new Uint8Array(count());
    $('Zoom').value = '0';
    restore(original); zoom();
    say('涂抹要修改的位置，青色标出严格选区。全图增强无需选区。');
  }
  window.openEditor = guard(async item => {
    if (item?.url && (!item.id || item.id !== asset?.id)) await load(item);
    sync(); zoom();
  });
  choose('File', f => load({id:'', title:f.name}, f));
  $('Choose').onclick = () => $('File').click();
  choose('Import', async file => {
    const header = new DataView(await file.slice(0,24).arrayBuffer());
    if (header.byteLength !== 24 || header.getUint32(0)!==0x89504e47 ||
        header.getUint32(16)!==layer.width || header.getUint32(20)!==layer.height)
      throw Error('蒙版须为与原图同尺寸的 PNG');
    const im = await createImageBitmap(file);
    try {
      if(im.width !== layer.width || im.height !== layer.height) throw Error('蒙版须与原图同尺寸');
      const c = document.createElement('canvas');
      c.width=im.width; c.height=im.height;
      const g=c.getContext('2d');
      g.drawImage(im,0,0);
      const data=g.getImageData(0,0,c.width,c.height).data;
      remember();
      original=new Uint8Array(count());
      for(let i=0,p=0;i<original.length;i++,p+=4) {
        const luma = .2126*data[p] + .7152*data[p+1] + .0722*data[p+2];
        if(luma * data[p+3] >= 127.5*255) original[i]=255;
      }
      restore(original);
      say('已导入，提交前请检查青色选区。');
    } finally { im.close(); }
  });
  function maskBlob() {
    const c=document.createElement('canvas');
    c.width=layer.width; c.height=layer.height;
    const g=c.getContext('2d'), data=g.createImageData(c.width,c.height), selection=snapshot();
    for(let i=0,p=0;i<selection.length;i++,p+=4) {
      data.data[p]=data.data[p+1]=data.data[p+2]=selection[i]; data.data[p+3]=255;
    }
    g.putImageData(data,0,0);
    return new Promise((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(Error('蒙版编码失败')),'image/png'));
  }
  bind('Export', async () => {
    const a=document.createElement('a'); a.href=URL.createObjectURL(await maskBlob());
    a.download='mask-'+asset.hash.slice(0,10)+'.png'; a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),30000);
  });
  for (const k of ['Draw','Erase']) bind(k, () => {
    draw=k==='Draw';
    $('Draw').classList.toggle('selected',draw);
    $('Erase').classList.toggle('selected',!draw);
    overlay(true);
  });
  function mark(e) {
    const rect=layer.getBoundingClientRect();
    const x=(e.clientX-rect.left)*layer.width/rect.width, y=(e.clientY-rect.top)*layer.height/rect.height;
    const ring=$('Cursor');
    ring.hidden=false;
    ring.style.left=e.clientX-rect.left+'px'; ring.style.top=e.clientY-rect.top+'px';
    ring.style.width=ring.style.height=(+$('Brush').value*rect.width/layer.width)+'px';
    if(!cursor || cursor.id !== e.pointerId) return;
    ctx.save();
    ctx.globalCompositeOperation = draw?'source-over':'destination-out';
    ctx.strokeStyle='#0dddb2'; ctx.lineCap='round'; ctx.lineWidth=+$('Brush').value;
    ctx.beginPath(); ctx.moveTo(cursor.x ?? x,cursor.y ?? y); ctx.lineTo(x+.01,y);
    ctx.stroke(); ctx.restore();
    cursor.x=x; cursor.y=y;
  }
  layer.onpointerdown = e => {
    if (cursor || !asset || busy || e.button!==0) return;
    layer.setPointerCapture(e.pointerId); remember(); overlay(true);
    cursor={id:e.pointerId}; mark(e);
  };
  layer.onpointermove=mark;
  layer.onpointerleave=()=>{ $('Cursor').hidden=true; };
  layer.onpointerup=layer.onpointercancel=layer.onlostpointercapture=e=>{
    if(cursor?.id!==e.pointerId) return;
    cursor=null; restore(snapshot());
  };
  async function selection(grow) {
    const upload=await api('upload',await maskBlob());
    return {mask:upload.hash,feather:+$('Feather').value,grow};
  }
  bind('GPU',async()=>{
    for(const key of ['Denoise','Grow']) if(!$(key).value || !$(key).validity.valid) throw Error('请检查降噪强度和加噪扩张范围');
    const edit=await selection(+$('Grow').value);
    await window.toGeneration(asset,edit,$('Positive').value,$('Negative').value,+$('Denoise').value);
  });
  async function cpu(edit) {
    say('正在本机处理并校验候选…');
    result = await api('edit',{parent:asset.id||'',source:asset.hash,edit});
    $('Before').src=asset.url; $('After').src=result.url;
    $('Result').textContent='待审候选 · '+result.size.join(' × ')+' px';
    pair=true; sync();
    say('CPU 候选已另存。原图未修改，可返回继续调参或以新候选开始下一次编辑。');
  }
  bind('Tint', async()=>cpu({op:'tint',...await selection(0),top:$('Top').value,low:$('Low').value,
    strength:+$('Strength').value,gradient:+$('Gradient').value}));
  bind('Sharp', ()=>cpu({op:'enhance',scale:+$('Scale').value,amount:+$('Amount').value}));
  bind('Back', ()=>{pair=false;sync();zoom();say('已返回原图，上次候选仍保留在素材库。');});
  bind('Show', ()=>{pair=true;sync();say('正在查看上次另存的候选。');});
  bind('View', ()=>window.open(result.url,'_blank','noopener'));
  bind('Continue', ()=>load(result));
  sync();
})();
