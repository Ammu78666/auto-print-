const $=id=>document.getElementById(id);let photos=[],cropIndex=-1,cropState={scale:1,x:0,y:0},drag=null,pointers=new Map(),pinchStart=null,activeItem=null;
const MAX_PER_PAGE=4;
function groups(){let a=[];for(let i=0;i<photos.length;i+=MAX_PER_PAGE)a.push(photos.slice(i,i+MAX_PER_PAGE));return a}
function defaultRects(n){const slots=[{x:0.05,y:0.04,w:0.43,h:0.44},{x:0.52,y:0.04,w:0.43,h:0.44},{x:0.05,y:0.52,w:0.43,h:0.44},{x:0.52,y:0.52,w:0.43,h:0.44}];return slots.slice(0,n).map(r=>({...r}))}
function ensureRects(){groups().forEach((g,pi)=>g.forEach((p,i)=>{if(!p.rect)p.rect=defaultRects(g.length)[i]}))}
function renderPhotos(){ $('photos').innerHTML='';$('empty').hidden=photos.length>0;photos.forEach((p,i)=>{let card=document.createElement('div');card.className='photo';let im=document.createElement('img');im.src=p.url;let row=document.createElement('div');row.className='row';let name=document.createElement('span');name.textContent=`Photo ${i+1}`;let crop=document.createElement('button');crop.className='btn secondary small';crop.textContent='Crop';crop.onclick=()=>openCrop(i);let del=document.createElement('button');del.className='btn danger small';del.textContent='Remove';del.onclick=()=>{URL.revokeObjectURL(p.url);if(p.orig)URL.revokeObjectURL(p.orig.url);photos.splice(i,1);render()};row.append(name,crop,del);card.append(im,row);$('photos').append(card)});let pr=$('preview');pr.innerHTML=photos.length?`<img src="${photos[0].url}" alt="First photo preview">`:'A4 preview';$('layoutHint').textContent=$('layout').value==='separate'?'Each selected photo will be printed on its own A4 page.':'Arrange up to four photos on each A4 page. Drag to move and use the corner handle to resize.';$('arrangeWrap').hidden=$('layout').value!=='collage'||!photos.length;if(!$('arrangeWrap').hidden)renderArrange()}
let pdfFile=null,CFG=window.__CFG||{printers:[],price_bw:2,price_color:2};
const inr=n=>'₹'+Number(n).toFixed(2).replace(/\.00$/,'');
const curPrinter=()=>(CFG.printers||[]).find(p=>p.id===($('printer')||{}).value)||(CFG.printers||[])[0]||{color:true,duplex:true,price_bw:CFG.price_bw,price_color:CFG.price_color};
const unit=()=>{const p=curPrinter();return document.querySelector('input[name=color]:checked')?.value==='bw'?p.price_bw:p.price_color};
function setupPrinters(){const ps=CFG.printers||[],sel=$('printer');if(!sel)return;
 sel.innerHTML=ps.map(p=>`<option value="${p.id}">${p.label.replace(/</g,'&lt;')}</option>`).join('');$('printerField').hidden=ps.length<2;sel.onchange=applyPrinter;applyPrinter()}
function applyPrinter(){const p=curPrinter();
 document.querySelectorAll('input[name=color]').forEach(r=>{if(r.value==='color'){r.disabled=!p.color;if(!p.color&&r.checked)document.querySelector('input[name=color][value=bw]').checked=true}});
 document.querySelectorAll('input[name=sides]').forEach(r=>{if(r.value==='two'){r.disabled=!p.duplex;if(!p.duplex&&r.checked)document.querySelector('input[name=sides][value=one]').checked=true}});
 document.querySelectorAll('.seg label').forEach(l=>{l.style.opacity=l.querySelector('input').disabled?.4:''});updateEstimate()}
document.querySelectorAll('input[name=color]').forEach(r=>r.addEventListener('change',updateEstimate));
function updateEstimate(){const el=$('estimate');if(!el)return;const copies=Math.max(1,Math.min(10,parseInt($('copies').value)||1)),PRICE=unit();
 if(pdfFile){el.innerHTML=`${inr(PRICE)} per page × ${copies} cop${copies>1?'ies':'y'} · total shown on the next step`;return}
 if(!photos.length){el.textContent='Add a document or photos to see your price.';return}
 const pages=$('layout').value==='collage'?Math.ceil(photos.length/MAX_PER_PAGE):photos.length;
 el.innerHTML=`${pages} page${pages>1?'s':''} × ${copies} cop${copies>1?'ies':'y'} × ${inr(PRICE)} = <b>${inr(pages*copies*PRICE)}</b>`}
const val=n=>document.querySelector(`input[name=${n}]:checked`).value;
document.querySelectorAll('input[name=sides]').forEach(r=>r.onchange=()=>{$('sidesHint').textContent=val('sides')==='two'?'Prints on both sides of the paper — uses half the sheets.':'Prints on the front of each sheet only.'});
$('copies').oninput=updateEstimate;setupPrinters();
const setCopies=d=>{$('copies').value=Math.max(1,Math.min(10,(parseInt($('copies').value)||1)+d));updateEstimate()};$('cMinus').onclick=()=>setCopies(-1);$('cPlus').onclick=()=>setCopies(1);
function render(){renderPhotos();renderPdf();updateEstimate()}
function fmtSize(b){return b>1048576?(b/1048576).toFixed(1)+' MB':Math.max(1,Math.round(b/1024))+' KB'}
function renderPdf(){const box=$('pdfBox');box.innerHTML='';$('layoutPanel').hidden=!!pdfFile;if(!pdfFile){return}
 $('empty').hidden=true;const c=document.createElement('div');c.className='photo pdfcard';
 c.innerHTML='<div class="pdficon">PDF</div><div class="pdfmeta"><b></b><span class="hint"></span></div>';
 c.querySelector('b').textContent=pdfFile.name;c.querySelector('.hint').textContent=fmtSize(pdfFile.size)+' · each page is fitted to A4';
 const rm=document.createElement('button');rm.className='btn danger small';rm.textContent='Remove';rm.onclick=()=>{pdfFile=null;render()};c.append(rm);box.append(c)}
const isImg=f=>/\.(jpe?g|png)$/i.test(f.name)||/^image\/(jpeg|png)$/.test(f.type);
const isPdf=f=>/\.pdf$/i.test(f.name)||f.type==='application/pdf';
async function addFiles(list){const all=Array.from(list),st=$('status');st.textContent='';
 const pdfs=all.filter(isPdf);
 if(pdfs.length){ // a PDF is a whole document: it replaces any photos
   if(pdfs[0].size>25*1024*1024){st.textContent='That PDF is larger than 25 MB.';return}
   photos.forEach(p=>{URL.revokeObjectURL(p.url);if(p.orig)URL.revokeObjectURL(p.orig.url)});photos=[];pdfFile=pdfs[0];
   if(pdfs.length>1||all.length>pdfs.length)st.textContent='One PDF per order: using '+pdfs[0].name+'. Other files were skipped.';
   render();return}
 const bad=all.filter(f=>!isImg(f));if(bad.length)st.textContent='Skipped unsupported file(s): '+bad.map(f=>f.name).join(', ')+'. Use PDF, PNG, JPG or JPEG.';
 if(pdfFile){pdfFile=null}
 await addImages(all.filter(isImg))}
async function addImages(list){for(const f of Array.from(list)){if(f.size>15*1024*1024){$('status').textContent='Skipped '+f.name+' (over 15 MB).';continue}let url=URL.createObjectURL(f);photos.push({file:f,url,rect:null})}ensureRects();render()}
$('gallery').onclick=()=>$('files').click();$('camera').onclick=()=>$('cameraInput').click();$('files').onchange=async e=>{await addFiles(e.target.files);e.target.value=''};$('cameraInput').onchange=async e=>{await addFiles(e.target.files);e.target.value=''};$('layout').onchange=()=>{ensureRects();render()};$('orientation').onchange=()=>{if(!$('arrangeWrap').hidden)renderArrange()};
function renderArrange(){let root=$('arrangePages');root.innerHTML='';let gs=groups();gs.forEach((g,pi)=>{let label=document.createElement('div');label.className='page-label';label.textContent=`A4 page ${pi+1} · ${g.length} photo(s)`;let page=document.createElement('div');page.className='arrange-page';let ori=$('orientation').value;page.style.aspectRatio=ori==='landscape'?'297/210':(ori==='portrait'?'210/297':((g[0]&&g[0].file&&g[0].file.type&&g[0].file.type.startsWith('image/'))?'210/297':'210/297'));g.forEach((p,li)=>{let idx=pi*MAX_PER_PAGE+li,el=document.createElement('div');el.className='arrange-item';el.dataset.index=idx;el.style.left=(p.rect.x*100)+'%';el.style.top=(p.rect.y*100)+'%';el.style.width=(p.rect.w*100)+'%';el.style.height=(p.rect.h*100)+'%';let im=document.createElement('img');im.src=p.url;let h=document.createElement('div');h.className='resize-handle';el.append(im,h);el.addEventListener('pointerdown',e=>beginArrange(e,idx,page,el,e.target===h));page.append(el)});root.append(label,page)})}
function beginArrange(e,index,page,el,resizing){e.preventDefault();e.stopPropagation();activeItem=index;document.querySelectorAll('.arrange-item').forEach(x=>x.classList.toggle('active',x===el));el.setPointerCapture(e.pointerId);let r=page.getBoundingClientRect(),p=photos[index].rect;drag={index,resizing,startX:e.clientX,startY:e.clientY,rect:{...p},pageW:r.width,pageH:r.height,el};el.onpointermove=ev=>{if(!drag||drag.index!==index)return;let dx=(ev.clientX-drag.startX)/drag.pageW,dy=(ev.clientY-drag.startY)/drag.pageH,n={...drag.rect};if(drag.resizing){n.w=Math.max(.12,Math.min(1-n.x,n.w+dx));n.h=Math.max(.10,Math.min(1-n.y,n.h+dy))}else{n.x=Math.max(0,Math.min(1-n.w,n.x+dx));n.y=Math.max(0,Math.min(1-n.h,n.y+dy))}photos[index].rect=n;drag.startX=ev.clientX;drag.startY=ev.clientY;drag.rect={...n};el.style.left=n.x*100+'%';el.style.top=n.y*100+'%';el.style.width=n.w*100+'%';el.style.height=n.h*100+'%'};el.onpointerup=el.onpointercancel=()=>{drag=null;el.onpointermove=null}}
/* ---------- crop tool: fixed frame, pan / zoom / rotate the photo beneath it ---------- */
const RATIOS=[['Free',0],['Original',-1],['Square',1],['4:3',4/3],['3:4',3/4],['A4',210/297]];
let cs=null;
const MINF=44;
function buildRatios(){const box=$('cropRatios');box.innerHTML='';RATIOS.forEach(([n,r])=>{const b=document.createElement('button');b.type='button';b.textContent=n;b.className=(cs.ratioKey===r?'on':'');b.onclick=()=>{cs.ratioKey=r;cs.ratio=r===-1?cs.rw/cs.rh:r;buildRatios();fitFrame();drawFrame()};box.append(b)});
 $('cropBox').classList.toggle('locked',cs.ratioKey!==0)}
function rotDims(){const o=cs.rot%2;cs.rw=o?cs.ih:cs.iw;cs.rh=o?cs.iw:cs.ih}
function drawCanvas(){ // image (rotated) fitted inside the stage, edited at screen size
 rotDims();const st=$('cropStage').getBoundingClientRect(),k=Math.min((st.width-24)/cs.rw,(st.height-24)/cs.rh);
 cs.W=Math.max(60,Math.round(cs.rw*k));cs.H=Math.max(60,Math.round(cs.rh*k));
 const c=$('cropCanvas'),dpr=Math.min(2,window.devicePixelRatio||1);c.width=cs.W*dpr;c.height=cs.H*dpr;c.style.width=cs.W+'px';c.style.height=cs.H+'px';
 const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.save();x.translate(c.width/2,c.height/2);x.rotate(cs.rot*Math.PI/2);
 const sc=(cs.rot%2?cs.H:cs.W)*dpr/cs.iw;x.scale(sc,sc);x.drawImage(cs.im,-cs.iw/2,-cs.ih/2);x.restore();
 const b=$('cropBox');b.style.width=cs.W+'px';b.style.height=cs.H+'px'}
function fitFrame(){ // largest centred frame of the chosen shape (90% of the photo)
 const r=cs.ratio;let w=cs.W*.9,h=cs.H*.9;if(r){if(w/h>r)w=h*r;else h=w/r}else{w=cs.W;h=cs.H}
 cs.f={x:(cs.W-w)/2,y:(cs.H-h)/2,w,h}}
function drawFrame(){const f=$('cropFrame'),q=cs.f;f.style.left=q.x+'px';f.style.top=q.y+'px';f.style.width=q.w+'px';f.style.height=q.h+'px'}
async function openCrop(i){cropIndex=i;const p=photos[i],im=new Image();im.src=(p.orig||p).url;try{await im.decode()}catch(e){}
 $('cropModal').classList.add('open');cs={im,iw:im.naturalWidth,ih:im.naturalHeight,rot:0,ratioKey:0,ratio:0};
 rotDims();drawCanvas();buildRatios();fitFrame();drawFrame()}
function cropRotate(d){cs.rot=(cs.rot+d+4)%4;drawCanvas();if(cs.ratioKey===-1)cs.ratio=cs.rw/cs.rh;buildRatios();fitFrame();drawFrame()}
$('cropRotL').onclick=()=>cropRotate(-1);$('cropRotR').onclick=()=>cropRotate(1);
$('cropReset').onclick=()=>{cs.rot=0;cs.ratioKey=0;cs.ratio=0;drawCanvas();buildRatios();fitFrame();drawFrame()};
let cdrag=null;
$('cropFrame').addEventListener('pointerdown',e=>{if(!cs)return;e.preventDefault();const h=e.target.dataset&&e.target.dataset.h;
 cdrag={h:h||'move',px:e.clientX,py:e.clientY,f:{...cs.f}};$('cropFrame').setPointerCapture(e.pointerId)});
$('cropFrame').addEventListener('pointermove',e=>{if(!cdrag)return;const d=cdrag,dx=e.clientX-d.px,dy=e.clientY-d.py,o=d.f,W=cs.W,H=cs.H,cl=(v,a,b)=>Math.max(a,Math.min(b,v));let f;
 if(d.h==='move'){f={x:cl(o.x+dx,0,W-o.w),y:cl(o.y+dy,0,H-o.h),w:o.w,h:o.h}}
 else if(cs.ratio){ // locked shape: corner drags keep the ratio, anchored at the opposite corner
  const hx=d.h.includes('e')?1:d.h.includes('w')?-1:0,hy=d.h.includes('s')?1:d.h.includes('n')?-1:0,sx=hx||1,sy=hy||1;
  const ax=sx>0?o.x:o.x+o.w,ay=sy>0?o.y:o.y+o.h,availW=sx>0?W-ax:ax,availH=sy>0?H-ay:ay;
  const nw=hx?Math.abs(o.x+(sx>0?o.w:0)+dx-ax):Math.abs(o.y+(sy>0?o.h:0)+dy-ay)*cs.ratio;
  const w=cl(nw,MINF*Math.max(1,cs.ratio),Math.min(availW,availH*cs.ratio)),h=w/cs.ratio;f={x:sx>0?ax:ax-w,y:sy>0?ay:ay-h,w,h}}
 else{let x1=o.x,y1=o.y,x2=o.x+o.w,y2=o.y+o.h;
  if(d.h.includes('w'))x1=cl(o.x+dx,0,x2-MINF);if(d.h.includes('e'))x2=cl(o.x+o.w+dx,x1+MINF,W);
  if(d.h.includes('n'))y1=cl(o.y+dy,0,y2-MINF);if(d.h.includes('s'))y2=cl(o.y+o.h+dy,y1+MINF,H);f={x:x1,y:y1,w:x2-x1,h:y2-y1}}
 cs.f=f;drawFrame()});
const endDrag=()=>{cdrag=null};$('cropFrame').addEventListener('pointerup',endDrag);$('cropFrame').addEventListener('pointercancel',endDrag);
window.addEventListener('resize',()=>{if(cs&&$('cropModal').classList.contains('open')){drawCanvas();fitFrame();drawFrame()}});
$('cropCancel').onclick=()=>$('cropModal').classList.remove('open');
$('cropSave').onclick=async()=>{const p=photos[cropIndex],f=cs.f,fx=f.x/cs.W,fy=f.y/cs.H,fw=f.w/cs.W,fh=f.h/cs.H;
 const cx=fx*cs.rw,cy=fy*cs.rh,ow=Math.max(1,fw*cs.rw),oh=Math.max(1,fh*cs.rh),k=Math.min(1,4200/Math.max(ow,oh));
 const c=document.createElement('canvas');c.width=Math.max(1,Math.round(ow*k));c.height=Math.max(1,Math.round(oh*k));
 const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);   // white background
 x.scale(k,k);x.translate(-cx,-cy);x.translate(cs.rw/2,cs.rh/2);x.rotate(cs.rot*Math.PI/2);x.drawImage(cs.im,-cs.iw/2,-cs.ih/2);
 const blob=await new Promise(r=>c.toBlob(r,'image/jpeg',.94));
 if(!p.orig)p.orig={file:p.file,url:p.url};else URL.revokeObjectURL(p.url);   // keep the original so it can be re-cropped
 p.file=new File([blob],`cropped-${cropIndex+1}.jpg`,{type:'image/jpeg'});p.url=URL.createObjectURL(blob);p.rect=null;ensureRects();
 $('cropModal').classList.remove('open');render()};
async function collageBlob(group,orientation){let first=new Image();first.src=group[0].url;await first.decode();let landscape=orientation==='landscape'||(orientation==='auto'&&first.naturalWidth>first.naturalHeight);let W=landscape?3508:2480,H=landscape?2480:3508,c=document.createElement('canvas');c.width=W;c.height=H;let x=c.getContext('2d');x.fillStyle='white';x.fillRect(0,0,W,H);for(let i=0;i<group.length;i++){let p=group[i],im=new Image();im.src=p.url;await im.decode();let r=p.rect||defaultRects(group.length)[i],dx=r.x*W,dy=r.y*H,dw=r.w*W,dh=r.h*H,s=Math.min(dw/im.naturalWidth,dh/im.naturalHeight),w=im.naturalWidth*s,h=im.naturalHeight*s;x.drawImage(im,dx+(dw-w)/2,dy+(dh-h)/2,w,h)}return await new Promise(r=>c.toBlob(r,'image/jpeg',.95))}
/* ---------- faster uploads: shrink big phone photos to A4@300dpi before sending ---------- */
async function shrink(file){
  if(!isImg(file))return file;
  try{
    const bm=await createImageBitmap(file,{imageOrientation:'from-image'});
    const k=Math.min(1,3508/Math.max(bm.width,bm.height));
    if(k===1&&file.size<1.5*1024*1024){bm.close&&bm.close();return file}
    const c=document.createElement('canvas');c.width=Math.round(bm.width*k);c.height=Math.round(bm.height*k);
    const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.drawImage(bm,0,0,c.width,c.height);bm.close&&bm.close();
    const blob=await new Promise(r=>c.toBlob(r,'image/jpeg',.9));
    return blob&&blob.size<file.size?blob:file;
  }catch(e){return file}
}
function upload(url,fd,csrf,onProgress){return new Promise((resolve,reject)=>{
  const x=new XMLHttpRequest();x.open('POST',url);x.setRequestHeader('X-CSRF-Token',csrf);x.responseType='json';
  x.upload.onprogress=e=>{if(e.lengthComputable)onProgress(Math.round(e.loaded/e.total*100))};
  x.onload=()=>resolve({ok:x.status>=200&&x.status<300,json:x.response||{}});x.onerror=()=>reject(Error('Network error. Check your connection and try again.'));x.send(fd)})}

$('submit').onclick=async()=>{const status=$('status'),btn=$('submit');
 try{
  btn.disabled=true;status.textContent='Preparing your pages…';
  const csrfP=fetch('/api/csrf').then(r=>r.json());          // fetched while the pages are being prepared
  const fd=new FormData();
  if(pdfFile){fd.append('file',pdfFile)}
  else{
   if(!photos.length)throw Error('Please upload a document or take a photo first.');
   if($('layout').value==='collage'){const gs=groups();for(let i=0;i<gs.length;i++){status.textContent=`Arranging page ${i+1} of ${gs.length}…`;fd.append('files',await collageBlob(gs[i],$('orientation').value),`arranged-page-${i+1}.jpg`)}}
   else{for(let i=0;i<photos.length;i++){status.textContent=photos.length>1?`Optimising photo ${i+1} of ${photos.length}…`:'Optimising photo…';
     const f=await shrink(photos[i].file);fd.append('files',f,`photo-${i+1}.${f.type==='image/png'?'png':'jpg'}`)}}}
  fd.append('copies',$('copies').value);fd.append('orientation',$('orientation').value);fd.append('sides',val('sides'));fd.append('color',val('color'));if($('printer')&&$('printer').value)fd.append('printer',$('printer').value);
  const csrf=(await csrfP).csrf;
  const {ok,json:j}=await upload('/api/orders',fd,csrf,p=>{status.textContent=p<100?`Uploading… ${p}%`:'Checking your document…'});
  if(!ok)throw Error(j.error||'Could not create order.');
  showOrder(j);status.textContent='';
 }catch(e){status.textContent=e.message}finally{btn.disabled=false}};

/* ---------- payment: open PhonePe / any UPI app with the amount pre-filled ---------- */
const IS_MOBILE=/Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
let orderId=null,payTapped=false;
const INAPP=/FBAN|FBAV|Instagram|WhatsApp|Line\/|Snapchat|MiuiBrowser.*\bWebView|; wv\)/i.test(navigator.userAgent);
const IS_IOS=/iPhone|iPad|iPod/i.test(navigator.userAgent);
function showOrder(j){orderId=j.order_id;payTapped=false;
 const opt=`${j.pages} page(s) × ${j.copies} cop${j.copies>1?'ies':'y'} · ${j.sides==='two'?'both sides':'one side'} · ${j.color==='bw'?'black &amp; white':'colour'}`;
 const gp=IS_IOS?j.pay.gpay_ios:j.pay.gpay_android,amt='₹'+j.amount.toFixed(2);
 $('result').innerHTML=`<div class="ordercard"><div class="orderhead"><div><div class="hint">ORDER</div><div class="oid">#${j.order_id}</div></div><div class="ototal"><div class="hint">TOTAL</div><div class="total">${amt}</div></div></div>
  <p class="muted">${opt}${j.printer?' · '+j.printer:''}</p>
  <div id="paybox"><div class="seg paytabs" role="tablist"><label><input type="radio" name="paym" value="upi" checked><span>💳 Pay with UPI</span></label><label><input type="radio" name="paym" value="cash"><span>💵 Pay cash</span></label></div>
   <div id="upiPane">
    ${IS_MOBILE?`<a class="btn full paybtn gpay" id="payGpay" href="${gp}">Pay ${amt} with GPay</a>
     <a class="btn secondary full paybtn" id="payOther" href="${j.pay.upi}">Other UPI apps</a>
     <p class="hint">Amount is filled in — just enter your UPI PIN.</p><p class="hint warnhint" id="payHelp" hidden>Google Pay did not open? Tap “Other UPI apps” (it lets you pick any installed app), or scan the QR code below.</p>${INAPP?`<p class="hint warnhint">You opened this page inside another app (WhatsApp, Instagram, Facebook…). Payment apps often cannot open from here. Tap ⋮ and choose “Open in Chrome” for best results.</p>`:''}`
     :`<p class="hint">Scan this QR with Google Pay, PhonePe, Paytm or any UPI app. The amount is filled in — just enter your UPI PIN.</p>`}
    <details class="qrwrap" ${IS_MOBILE?'':'open'}><summary>${IS_MOBILE?'Show QR code':'UPI QR code'}</summary><img class="qr" id="qrimg" src="/api/orders/${j.order_id}/qr" alt="UPI payment QR"><p>UPI ID: <b>${j.upi_id}</b></p></details>
    <p class="hint">Payment failed or “bank limit” error? Try another UPI app or bank account, or tap <b>Pay cash</b> above and pay at the counter.</p><button class="btn secondary full" id="paidBtn">I’ve paid</button></div>
   <div id="cashPane" hidden><div class="cashbox"><div class="cashicon">💵</div><b>Pay ${amt} in cash at the counter</b><p class="muted">Show order number <b>#${j.order_id}</b> to the shop. Your print starts as soon as the shop receives your cash.</p></div>
    <button class="btn full" id="cashBtn">I’ll pay cash at the counter</button></div>
  </div></div>
  <ol class="steps" id="steps"><li>Pay</li><li>Verified</li><li>Printing</li><li>Ready</li></ol>
  <p class="orderstate" id="orderState">Waiting for payment…</p><p class="muted">Your print starts automatically once the shop confirms.</p><button class="newbtn" id="newOrder">Start a new order</button>`;
 const tap=()=>{payTapped=true;setTimeout(()=>{if(document.visibilityState==='visible'&&$('payHelp')){$('payHelp').hidden=false;$('payOther')&&$('payOther').classList.remove('secondary');const q=document.querySelector('.qrwrap');if(q)q.open=true}},2200)};
 ['payGpay','payOther'].forEach(id=>$(id)&&($(id).onclick=tap));
 document.querySelectorAll('input[name=paym]').forEach(r=>r.onchange=()=>{const cash=r.value==='cash'&&r.checked;if(!r.checked)return;$('upiPane').hidden=cash;$('cashPane').hidden=!cash});
 const send=async(path,b,done)=>{b.disabled=true;
  try{const t=(await (await fetch('/api/csrf')).json()).csrf;const r=await fetch(`/api/orders/${orderId}/${path}`,{method:'POST',headers:{'X-CSRF-Token':t}});
   if(!r.ok)throw Error();b.textContent=done}catch(e){b.disabled=false;b.textContent='Could not send — tap to retry'}};
 $('paidBtn').onclick=()=>send('paid',$('paidBtn'),'Sent ✓ — waiting for the shop to confirm');
 $('cashBtn').onclick=()=>send('cash',$('cashBtn'),'Noted ✓ — please pay at the counter');
 $('newOrder').onclick=()=>location.reload();trackOrder(j.order_id);$('result').scrollIntoView({behavior:'smooth',block:'start'})}
document.addEventListener('visibilitychange',()=>{ // back from the UPI app: nudge the customer
 if(document.visibilityState==='visible'&&payTapped&&$('paidBtn')&&!$('paidBtn').disabled){$('paidBtn').textContent='Done paying? Tap “I’ve paid”';$('paidBtn').classList.remove('secondary')}});

let trackTimer=null;
function trackOrder(id){clearInterval(trackTimer);const MAP={WAITING_PAYMENT:[0,'Waiting for payment…'],QUEUED:[1,'Payment verified. Your print is in the queue.'],PRINTING:[2,'Printing now…'],PRINTED:[4,'Your print is ready — please collect it at the counter.'],REJECTED:[0,'The shop could not verify this payment. Please contact the shop.'],EXPIRED:[0,'This order has expired. Please place a new order.']};
 const tick=async()=>{try{const s=(await (await fetch(`/api/orders/${id}/status`)).json()).status,[n,t]=MAP[s]||MAP.EXPIRED,st=$('steps'),os=$('orderState');if(!st||!os){clearInterval(trackTimer);return}
  [...st.children].forEach((li,i)=>li.className=i<n?'done':(i===n?'now':''));os.textContent=t;os.className='orderstate'+(s==='PRINTED'?' ok':'');
  if(s!=='WAITING_PAYMENT'&&$('paybox'))$('paybox').style.display='none';
  if(['PRINTED','REJECTED','EXPIRED'].includes(s))clearInterval(trackTimer)}catch(e){}};
 tick();trackTimer=setInterval(tick,3000)}
