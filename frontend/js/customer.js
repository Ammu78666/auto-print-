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
 if(pdfFile){el.innerHTML=`${inr(PRICE)} per page × ${copies} cop${copies>1?'ies':'y'} — the exact total is shown when you continue.`;return}
 if(!photos.length){el.textContent='Add a document or photos to see your price.';return}
 const pages=$('layout').value==='collage'?Math.ceil(photos.length/MAX_PER_PAGE):photos.length;
 el.innerHTML=`${pages} page${pages>1?'s':''} × ${copies} cop${copies>1?'ies':'y'} × ${inr(PRICE)} = <b>${inr(pages*copies*PRICE)}</b>`}
const val=n=>document.querySelector(`input[name=${n}]:checked`).value;
document.querySelectorAll('input[name=sides]').forEach(r=>r.onchange=()=>{$('sidesHint').textContent=val('sides')==='two'?'Prints on both sides of the paper — uses half the sheets.':'Prints on the front of each sheet only.'});
$('copies').oninput=updateEstimate;setupPrinters();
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
const RATIOS=[['Original',0],['A4',210/297],['A4 wide',297/210],['Square',1],['4:3',4/3],['3:4',3/4]];
let cs=null,cptr=new Map(),cpinch=null,cdrag=null;
function buildRatios(){const box=$('cropRatios');box.innerHTML='';RATIOS.forEach(([n,r])=>{const b=document.createElement('button');b.type='button';b.textContent=n;b.className=(cs.ratio===r?'on':'');b.onclick=()=>{cs.ratio=r;cs.z=1;cs.ox=cs.oy=0;buildRatios();cropLayout()};box.append(b)})}
function cropLayout(){const st=$('cropStage').getBoundingClientRect();cs.W=st.width;cs.H=st.height;
 const rw=cs.rot%2?cs.ih:cs.iw,rh=cs.rot%2?cs.iw:cs.ih,ar=cs.ratio||rw/rh;
 let fw=Math.min(cs.W*.92,cs.H*.92*ar),fh=fw/ar;if(fh>cs.H*.92){fh=cs.H*.92;fw=fh*ar}
 Object.assign(cs,{fw,fh,rw,rh,cover:Math.max(fw/rw,fh/rh)});
 const f=$('cropFrame');f.style.width=fw+'px';f.style.height=fh+'px';cropApply()}
function cropApply(){const s=cs.cover*cs.z,mx=Math.max(0,(cs.rw*s-cs.fw)/2),my=Math.max(0,(cs.rh*s-cs.fh)/2);
 cs.ox=Math.max(-mx,Math.min(mx,cs.ox));cs.oy=Math.max(-my,Math.min(my,cs.oy));
 $('cropImage').style.transform=`translate(${cs.W/2+cs.ox-cs.iw/2}px,${cs.H/2+cs.oy-cs.ih/2}px) rotate(${cs.rot*90}deg) scale(${s})`;$('cropZoom').value=cs.z}
async function openCrop(i){cropIndex=i;const p=photos[i],im=$('cropImage');im.src=(p.orig||p).url;try{await im.decode()}catch(e){}
 $('cropModal').classList.add('open');cs={iw:im.naturalWidth,ih:im.naturalHeight,rot:0,z:1,ox:0,oy:0,ratio:0};
 im.style.width=cs.iw+'px';im.style.height=cs.ih+'px';buildRatios();cropLayout()}
function cropRotate(d){cs.rot=(cs.rot+d+4)%4;cs.z=1;cs.ox=cs.oy=0;cropLayout()}
$('cropRotL').onclick=()=>cropRotate(-1);$('cropRotR').onclick=()=>cropRotate(1);
$('cropReset').onclick=()=>{Object.assign(cs,{rot:0,z:1,ox:0,oy:0,ratio:0});buildRatios();cropLayout()};
$('cropZoom').oninput=e=>{cs.z=Number(e.target.value);cropApply()};
$('cropStage').addEventListener('wheel',e=>{if(!cs)return;e.preventDefault();cs.z=Math.max(1,Math.min(4,cs.z*Math.exp(-e.deltaY*.0015)));cropApply()},{passive:false});
$('cropStage').onpointerdown=e=>{if(!cs)return;cptr.set(e.pointerId,{x:e.clientX,y:e.clientY});$('cropStage').setPointerCapture(e.pointerId);
 if(cptr.size===1)cdrag={x:e.clientX,y:e.clientY,ox:cs.ox,oy:cs.oy};
 if(cptr.size===2){const a=[...cptr.values()];cpinch={d:Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y),z:cs.z}}};
$('cropStage').onpointermove=e=>{if(!cptr.has(e.pointerId))return;cptr.set(e.pointerId,{x:e.clientX,y:e.clientY});
 if(cptr.size>=2&&cpinch){const a=[...cptr.values()],d=Math.hypot(a[0].x-a[1].x,a[0].y-a[1].y);cs.z=Math.max(1,Math.min(4,cpinch.z*d/Math.max(1,cpinch.d)));cropApply()}
 else if(cdrag){cs.ox=cdrag.ox+e.clientX-cdrag.x;cs.oy=cdrag.oy+e.clientY-cdrag.y;cropApply()}};
function endCrop(e){cptr.delete(e.pointerId);if(cptr.size<2)cpinch=null;if(cptr.size===1){const r=[...cptr.values()][0];cdrag={x:r.x,y:r.y,ox:cs.ox,oy:cs.oy}}if(!cptr.size)cdrag=null}
$('cropStage').onpointerup=endCrop;$('cropStage').onpointercancel=endCrop;
window.addEventListener('resize',()=>{if(cs&&$('cropModal').classList.contains('open'))cropLayout()});
$('cropCancel').onclick=()=>$('cropModal').classList.remove('open');
$('cropSave').onclick=async()=>{const p=photos[cropIndex],im=$('cropImage'),s=cs.cover*cs.z;
 const ow=Math.max(1,Math.round(cs.fw/s)),oh=Math.max(1,Math.round(cs.fh/s)),k=Math.min(1,4200/Math.max(ow,oh));
 const c=document.createElement('canvas');c.width=Math.max(1,Math.round(ow*k));c.height=Math.max(1,Math.round(oh*k));
 const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);
 x.translate(c.width/2,c.height/2);x.scale(k,k);x.translate(cs.ox/s,cs.oy/s);x.rotate(cs.rot*Math.PI/2);x.drawImage(im,-cs.iw/2,-cs.ih/2);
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
  showOrder(j);status.textContent='Order created. Pay now — your print starts as soon as the shop confirms.';
 }catch(e){status.textContent=e.message}finally{btn.disabled=false}};

/* ---------- payment: open PhonePe / any UPI app with the amount pre-filled ---------- */
const IS_MOBILE=/Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
let orderId=null,payTapped=false;
function showOrder(j){orderId=j.order_id;payTapped=false;
 const opt=`${j.pages} page(s) × ${j.copies} cop${j.copies>1?'ies':'y'} · ${j.sides==='two'?'both sides':'one side'} · ${j.color==='bw'?'black &amp; white':'colour'}`;
 $('result').innerHTML=`<h2>Order ${j.order_id}</h2><p>${opt}</p><div class="total">₹${j.amount.toFixed(2)}</div>
  <div id="paybox">
   ${IS_MOBILE?`<a class="btn full" id="payPhonePe" href="${j.pay.phonepe}">Pay ₹${j.amount.toFixed(2)} with PhonePe</a>
   <a class="btn secondary full" id="payOther" href="${j.pay.upi}">Other UPI apps (GPay, Paytm, BHIM…)</a>
   <p class="hint">The amount is filled in for you — just enter your UPI PIN.</p><p class="hint warnhint" id="payHelp" hidden>PhonePe did not open? Tap “Other UPI apps”, or scan the QR below from another phone.</p>`
   :`<p class="hint">Scan this QR with PhonePe, GPay, Paytm or any UPI app. The amount is filled in — just enter your UPI PIN.</p>`}
   <details class="qrwrap" ${IS_MOBILE?'':'open'}><summary>${IS_MOBILE?'Show QR code':'UPI QR code'}</summary><img class="qr" id="qrimg" src="/api/orders/${j.order_id}/qr" alt="UPI payment QR"><p>UPI ID: <b>${j.upi_id}</b></p></details>
   <button class="btn secondary full" id="paidBtn">I’ve paid</button>
  </div>
  <ol class="steps" id="steps"><li>Pay</li><li>Verified</li><li>Printing</li><li>Ready</li></ol>
  <p class="orderstate" id="orderState">Waiting for payment…</p><p class="muted">The shop owner verifies your payment, then your print starts automatically.</p>`;
 const tap=()=>{payTapped=true;setTimeout(()=>{if(document.visibilityState==='visible'&&$('payHelp'))$('payHelp').hidden=false},2500)};
 ['payPhonePe','payOther'].forEach(id=>$(id)&&($(id).onclick=tap));
 $('paidBtn').onclick=async()=>{const b=$('paidBtn');b.disabled=true;
  try{const t=(await (await fetch('/api/csrf')).json()).csrf;const r=await fetch(`/api/orders/${orderId}/paid`,{method:'POST',headers:{'X-CSRF-Token':t}});
   if(!r.ok)throw Error();b.textContent='Sent ✓ — waiting for the shop to confirm'}catch(e){b.disabled=false;b.textContent='Could not send — tap to retry'}};
 trackOrder(j.order_id);$('result').scrollIntoView({behavior:'smooth',block:'start'})}
document.addEventListener('visibilitychange',()=>{ // back from the UPI app: nudge the customer
 if(document.visibilityState==='visible'&&payTapped&&$('paidBtn')&&!$('paidBtn').disabled){$('paidBtn').textContent='Done paying? Tap “I’ve paid”';$('paidBtn').classList.remove('secondary')}});

let trackTimer=null;
function trackOrder(id){clearInterval(trackTimer);const MAP={WAITING_PAYMENT:[0,'Waiting for payment…'],QUEUED:[1,'Payment verified. Your print is in the queue.'],PRINTING:[2,'Printing now…'],PRINTED:[4,'Your print is ready — please collect it at the counter.'],REJECTED:[0,'The shop could not verify this payment. Please contact the shop.'],EXPIRED:[0,'This order has expired. Please place a new order.']};
 const tick=async()=>{try{const s=(await (await fetch(`/api/orders/${id}/status`)).json()).status,[n,t]=MAP[s]||MAP.EXPIRED,st=$('steps'),os=$('orderState');if(!st||!os){clearInterval(trackTimer);return}
  [...st.children].forEach((li,i)=>li.className=i<n?'done':(i===n?'now':''));os.textContent=t;os.className='orderstate'+(s==='PRINTED'?' ok':'');
  if(s!=='WAITING_PAYMENT'&&$('paybox'))$('paybox').style.display='none';
  if(['PRINTED','REJECTED','EXPIRED'].includes(s))clearInterval(trackTimer)}catch(e){}};
 tick();trackTimer=setInterval(tick,3000)}
