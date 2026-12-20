import { confirmOnSite } from './site-confirm.js?v=1';

const portraitInput = document.getElementById('portrait');
const portraitPreview = document.getElementById('portrait-preview');
const portraitEditor = document.getElementById('portrait-editor');
const portraitStatus = document.getElementById('portrait-status');
const portraitRemove = document.getElementById('portrait-remove');
const portraitZoom = document.getElementById('portrait-zoom');
const portraitX = document.getElementById('portrait-x');
const portraitY = document.getElementById('portrait-y');
const passportInput = document.getElementById('passport');
let portraitImage;
function setPortraitStatus(message = '', error = false) {
  portraitInput.setCustomValidity(message);
  portraitStatus.textContent = message;
  portraitStatus.classList.toggle('bad', error);
  portraitStatus.hidden = !message;
  scheduleCopy();
}

function drawPortrait() {
  const {width, height} = portraitPreview;
  const fitX = width / portraitImage.naturalWidth;
  const fitY = height / portraitImage.naturalHeight;

  const cover = Math.max(fitX, fitY);
  const zoom = Number(portraitZoom.value) / 100;
  const scale = cover * Math.max(1,zoom);
  const scaledWidth = portraitImage.naturalWidth * scale;
  const scaledHeight = portraitImage.naturalHeight * scale;
  portraitX.disabled = scaledWidth - width < 0.5;
  portraitY.disabled = scaledHeight - height < 0.5;
  const left = (width - scaledWidth) * (portraitX.disabled ? 0.5 : Number(portraitX.value) / 100);
  const top = (height - scaledHeight) * (portraitY.disabled ? 0.5 : Number(portraitY.value) / 100);
  const context = portraitPreview.getContext('2d', {alpha:false});
  context.fillStyle = '#fff';
  context.fillRect(0, 0, width, height);
  context.imageSmoothingQuality = 'high';
  context.imageSmoothingQuality = "high";
  context.drawImage(portraitImage, left, top, scaledWidth, scaledHeight);
}

async function loadPortrait() {
  const file = portraitInput.files[0];
  if (portraitImage) {
    portraitPreview.getContext('2d').clearRect(0, 0, portraitPreview.width, portraitPreview.height);
  }
  portraitImage = undefined;
  portraitEditor.hidden = true;
  portraitRemove.hidden = !file;
  setPortraitStatus();
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) {
    setPortraitStatus('Surat 10 MB gacha bo‘lishi kerak.', true);
    return;
  }

  setPortraitStatus('Surat ochilmoqda…');
  const url = URL.createObjectURL(file);
  const image = new Image();
  try {
    await new Promise((resolve, reject) => {
      image.onload = resolve;
      image.onerror = reject;
      image.src = url;
    });
    if (portraitInput.files[0] !== file) return;
    portraitZoom.value = portraitZoom.defaultValue;
    portraitX.value = portraitX.defaultValue;
    portraitY.value = portraitY.defaultValue;
    portraitImage = image;
    drawPortrait();
    portraitEditor.hidden = false;
    setPortraitStatus();
  } catch {
    if (portraitInput.files[0] === file) {
      portraitImage = undefined;
      setPortraitStatus('Surat ochilmadi. JPG, PNG yoki WebP nusxasini tanlang.', true);
    }
  } finally {
    URL.revokeObjectURL(url);
  }
}

portraitInput.addEventListener('change', loadPortrait);
for (const control of [portraitZoom, portraitX, portraitY]) control.addEventListener('input', drawPortrait);
portraitRemove.addEventListener('click', () => {
  portraitInput.value = '';
  loadPortrait();
  portraitInput.dispatchEvent(new Event('input', {bubbles:true}));
  portraitInput.focus();
});

// Private drafts stay on the device. Only a separate confirmed action can publish them.
const section = document.querySelector('#personal');
const field = name => section.querySelector('[name="'+name+'"]');
const issued = field('issued');
const details = document.getElementById('ielts-details');
const status = document.getElementById('status');
const edit = document.getElementById('edit-personal');
const clear = document.getElementById('clear-personal');
const preview = document.getElementById('certificate-preview');
const actions = ['download','download-image','preview-open'].map(id=>document.getElementById(id));
const today = () => new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Tashkent'}).format(new Date());
issued.value = today();
let band=false, source, timer, generation=0, privateURLs=[];
export function configure(ielts) {
  band = ielts;
  details.hidden = details.disabled = !band;
  field('patronymic').parentElement.hidden = band;
  field('patronymic').disabled = band;
  document.getElementById('id-caption').textContent = band ? 'Candidate ID' : 'Pasport seriyasi va raqami';
  document.getElementById('date-caption').textContent = band ? 'Test sanasi' : 'Boshlanish sanasi';
}
export function examDate(){ return issued.value; }
function values(){
  const names = ['firstName','lastName',...(band ? [] : ['patronymic'])].map(k=>field(k).value.trim().replace(/\s+/g,' '));
  const birth = band ? field('birth').value : '';
  const sex = band ? field('sex').value : '';
  const id = passportInput.value.toUpperCase().replace(/ /g,'');
  return {names,birth,sex,id,personal:!!(names.some(Boolean)||birth||sex||id||portraitInput.files.length)};
}
export function valid(show=true){
  const data=values();
  field('birth').max=issued.value && issued.value<today() ? issued.value : today();
  for(const key of ['firstName','lastName','patronymic']){
    const input=field(key);
    const name=input.value.trim();
    input.setCustomValidity((name||input.value) && !/^(?=.*\p{L})[\p{L}\p{M} .'’‘ʻʼ-]+$/u.test(name) ? 'Faqat ism harflarini kiriting.' : '');
  }
  for(const input of section.querySelectorAll('input,select')){
    if(input!==issued && !data.personal) continue;
    if(!input.checkValidity()){
      if(show){ input.focus(); input.reportValidity(); }
      return false;
    }
  }
  return true;
}
for(const date of [issued,field('birth')]){
  const local=document.createElement('small');
  date.after(local);
  const refresh=()=>{local.textContent=date.value.split('-').reverse().join('.');};
  date.addEventListener('input',refresh);
  clear.addEventListener('click',()=>queueMicrotask(refresh));
  window.addEventListener('freeget:session-ended',()=>queueMicrotask(refresh));
  refresh();
}

function invalidate(){
  generation++;
  publish.hidden=true;
  clearTimeout(timer);
  privateURLs.forEach(url=>URL.revokeObjectURL(url));
  privateURLs=[];
}
export function forgetCopy(){
  invalidate();
  if(source){
    URL.revokeObjectURL(source.pdf);
    URL.revokeObjectURL(source.preview);
    if(source.publicImage)URL.revokeObjectURL(source.publicImage);
  }
  source=undefined;
  edit.hidden=true;
  document.getElementById('calculate').hidden=false;
  actions.forEach(b=>b.disabled=false);
}
export function erase(){
  for(const key of ['firstName','lastName','patronymic','birth','sex']) field(key).value='';
  passportInput.value=portraitInput.value='';
  loadPortrait();
  scheduleCopy();
}
clear.onclick=erase;
edit.onclick=()=>field('firstName').focus();
section.addEventListener('input',event=>{
  if(event.target===issued){
    document.getElementById('practice').dispatchEvent(new Event('input',{bubbles:true}));
  } else scheduleCopy();
});

const publish = document.getElementById('publish-copy');
const link = document.getElementById('pdf-link');
const kind = document.getElementById('download-kind');
export function attachCopy(report, readDocument){
  source={report,footer:report.pdfBlob.slice(0,4096).text().then(header=>header.includes('/PracticeFooter')),readDocument,link:link.href,pdf:report.pdf,preview:report.preview};
  edit.hidden=false;
  document.getElementById('calculate').hidden=true;
  scheduleCopy();
}

function scheduleCopy(){
  if(!source) return;
  invalidate();
  const {report}=source;
  report.publicPath=undefined;
  if(report.image && report.pdf===source.pdf)source.publicImage=report.image;
  link.hidden=true;
  kind.textContent='Ochiq QR bilan';
  const version=generation;
  actions.forEach(b=>b.disabled=true);
  document.getElementById('zoom-image').removeAttribute('src');
  preview.removeAttribute('src');
  if(!valid(false)){
    status.textContent='Shaxsiy maydonlarni tekshiring yoki ismsiz nusxa uchun tozalang.';
    return;
  }
  if(!values().personal){
    report.pdf=source.pdf;
    report.preview=source.preview;
    report.image=source.publicImage;
    preview.src=report.preview;
    actions.forEach(b=>b.disabled=false);
    link.href=source.link;
    link.hidden=false;
    kind.textContent='Ochiq QR';
    status.textContent='Ismsiz namuna tayyor. QR aynan shu PDF’ni ochadi.';
    return;
  }
  status.textContent='Shaxsiy nusxa qurilmangizda yangilanmoqda…';
  timer=setTimeout(async()=>{
    try{
      const picture=new Image();
      const current=source;
      picture.dataset.footer=(await current.footer)?'yes':'no';
      if(version!==generation)return;
      picture.src=current.preview;
      await picture.decode();
      if(version!==generation)return;
      const canvas=compose(picture,values());

      const png=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
      if(version!==generation || !png)return;
      privateURLs=[URL.createObjectURL(png)];
      report.pdf=null;
      report.image=report.preview=privateURLs[0];
      preview.src=report.preview;
      actions.forEach(b=>b.disabled=false);
      publish.hidden=false;
      status.textContent='Shaxsiy nusxa tayyor. PDF va PNG’dagi QR orqali faylni hamma ko‘ra oladi.';
    }catch{
      if(version===generation)status.textContent='Nusxa tayyorlanmadi. Tozalash orqali ismsiz varaqni yuklang.';
    }
  },160);
}

// Match the printed rows of the two original exercise templates.
function compose(picture,{names,id,birth,sex}){
  const canvas=document.createElement('canvas');
  canvas.width=picture.naturalWidth;
  canvas.height=picture.naturalHeight;
  const c=canvas.getContext('2d',{alpha:false});
  c.drawImage(picture,0,0);
  // Older orders retain the original full-size page layout.
  if(picture.dataset.footer==='yes'){
    c.translate(canvas.width*.03,0);
    c.scale(.94,.94);
  }
  c.scale(canvas.width/595,canvas.height/842);
  const code=id?id.slice(0,2)+' '+id.slice(2):'';
  const rows=band?[names[1],names[0],code,birth.split('-').reverse().join('.'),sex]:[code,names[1],names[0],names[2]];
  const positions=band?[[108,212,315],[108,250,315],[108,287,175],[108,334,110],[313,334,15]]:
    [[330,397.75,132],[225,415.8,237],[225,433.86,237],[225,452.66,237]];
  c.fillStyle=band?'#162c44':'#000000';
  c.font=band?'11px Arial':'bold 9px serif';
  rows.forEach((v,i)=>c.fillText(v.toUpperCase(),...positions[i]));
  if(portraitImage)c.drawImage(portraitPreview,...(band?[468,175,96,123]:[471,360.277,75,96.465]));
  // A local-only draft must never carry a QR pointing to a different PDF.
  c.fillStyle='white';
  c.fillRect(...(band?[238,566,86,86]:[225,674,100,100]));
  return canvas;
}

publish.onclick=async()=>{
  if(!source || publish.disabled || !valid() || !values().personal)return;
  const data = values();
  const shareFullNumber = !band && Boolean(data.id);
  const version = generation;
  const selectedSource = source;
  const route = location.hash;
  if (!await confirmOnSite({
    title: 'Ochiq QR yaratilsinmi?',
    paragraphs: [
      ...(shareFullNumber ? ['Pasport raqami PDF va PNG’da to‘liq ko‘rinadi. QR yoki havolani olgan har kim raqamni ko‘ra oladi.'] : []),
      'Ism, ID, surat, tug‘ilgan sana va boshqa kiritilgan ma’lumotlar PDF’da saqlanadi. QR yoki havolasi bor har kim hisobga kirmasdan ko‘ra oladi.',
      'Keyin tahrirlash eski havolani o‘chirmaydi. Faqat ulashishga ruxsatingiz bor ma’lumotlardan foydalaning.',
    ],
    action: 'Ochiq QR yaratish',
  })) return;
  if (location.hash !== route || version !== generation || selectedSource !== source || publish.disabled) return;
  const {report,readDocument}=selectedSource;
  publish.disabled=true;
  section.inert=true;
  document.getElementById('practice').inert=true;
  actions.forEach(b=>b.disabled=true);
  status.textContent='Ochiq QR tayyorlanmoqda…';
  try{
    const publicCopy={...data,consent:true,shareFullNumber,photo:portraitImage?portraitPreview.toDataURL('image/jpeg',.90).split(',')[1]:''};
    const response=await fetch('/api/practice',{
      method:'POST',headers:{'Content-Type':'application/json','Accept':'multipart/form-data','X-Freeget-Request':'1'},
      body:JSON.stringify({...JSON.parse(report.requestBody),publicCopy}),signal:AbortSignal.timeout(45000)
    });
    const files=await readDocument(response);
    if(version!==generation)return;
    const url=response.headers.get('X-Practice-Url');
    if(!url)throw Error('Havola olinmadi.');
    link.href=url;
    link.hidden=false;
    publish.hidden=true;
    report.pdf=URL.createObjectURL(files.pdf);
    privateURLs.push(report.pdf);
    kind.textContent='Ochiq QR';
    actions[0].disabled=false;
    actions[1].disabled=actions[2].disabled=true;
    preview.removeAttribute('src');
    status.textContent='Ochiq QR tayyor. PDF va PNG bir xil havolani ochadi.';
    report.image=undefined;
    report.publicPath=new URL(url,location.href).pathname;
    if(!files.preview){
      const result=await fetch(report.publicPath,{headers:{Accept:'image/png','X-Practice-Image':'1'}});
      if(!result.ok || result.headers.get('Content-Type')!=='image/png')throw Error('PNG tayyorlanmadi.');
      files.preview=await result.blob();
      if(version!==generation)return;
    }
    if(files.preview){
      report.preview=URL.createObjectURL(files.preview);
      privateURLs.push(report.preview);
      preview.src=report.preview;
      actions[2].disabled=false;
      const image=new Image();
      image.src=report.preview;
      await image.decode();
      if(version!==generation)return;
      const canvas=document.createElement('canvas');
      canvas.width=image.naturalWidth;
      canvas.height=image.naturalHeight;
      canvas.getContext('2d').drawImage(image,0,0);
      const png=await new Promise(resolve=>canvas.toBlob(resolve,'image/png'));
      if(version!==generation || !png)return;
      report.image=URL.createObjectURL(png);
      privateURLs.push(report.image);
      actions[1].disabled=false;
    }
  }catch(error){
    if(version===generation && publish.hidden && report.publicPath){
      actions[1].disabled=false;
      status.textContent='PDF tayyor. PNG uchun rasmni yuklash tugmasini qayta bosing.';
    }
    if(version===generation && !publish.hidden){
      status.textContent=error.message || 'QR yaratilmadi. Qayta urinib ko‘ring.';
      actions.forEach(b=>b.disabled=false);
    }
  }finally{
    publish.disabled=false;
    section.inert=false;
    document.getElementById('practice').inert=false;
  }
};

// Standard downloads must never save the QR-free editor draft.
for (const button of actions.slice(0,2)) {
  button.addEventListener('click',async event=>{
    if(publish.hidden)return;
    event.stopImmediatePropagation();
    event.preventDefault();
    const version=generation;
    await publish.onclick();
    if(version===generation && publish.hidden && !button.disabled && source?.report.pdf)button.click();
  },true);
}
portraitPreview.style.touchAction='none';
portraitPreview.style.cursor='move';
let drag;
portraitPreview.onpointerdown=e=>{
  if(!portraitImage)return;
  portraitPreview.setPointerCapture(e.pointerId);
  drag=[e.clientX,e.clientY,+portraitX.value,+portraitY.value];
};
portraitPreview.onlostpointercapture=()=>{drag=null;};
portraitPreview.onpointermove=e=>{
  if(!drag || !portraitImage)return;
  const {width:w,height:h}=portraitPreview.getBoundingClientRect();
  const iw=portraitImage.naturalWidth, ih=portraitImage.naturalHeight;
  const scale=Math.max(w/iw,h/ih)*Number(portraitZoom.value)/100;
  if(!portraitX.disabled)portraitX.value=drag[2]-100*(e.clientX-drag[0])/(iw*scale-w);
  if(!portraitY.disabled)portraitY.value=drag[3]-100*(e.clientY-drag[1])/(ih*scale-h);
  portraitX.dispatchEvent(new Event('input',{bubbles:true}));
};
