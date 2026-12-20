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
  const contain = Math.min(fitX, fitY);
  const cover = Math.max(fitX, fitY);
  const zoom = Number(portraitZoom.value) / 100;
  const scale = zoom < 1 ? contain + (cover - contain) * zoom : cover * zoom;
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
  source={report,readDocument,link:link.href,pdf:report.pdf,preview:report.preview};
  edit.hidden=false;
  document.getElementById('calculate').hidden=true;
  scheduleCopy();
}

function scheduleCopy(){
  if(!source) return;
  invalidate();
  const {report}=source;
  if(report.image && report.pdf===source.pdf)source.publicImage=report.image;
  link.hidden=true;
  kind.textContent='Qurilmada · QR’siz';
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
      picture.src=source.preview;
      await picture.decode();
      if(version!==generation)return;
      const canvas=compose(picture,values());

      const [png,jpeg]=await Promise.all(['image/png','image/jpeg'].map(type=>
        new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(),type,.96))));
      if(version!==generation)return;
      const pdf=imagePDF(canvas,jpeg);
      privateURLs=[URL.createObjectURL(pdf),URL.createObjectURL(png)];
      report.pdf=privateURLs[0];
      report.image=report.preview=privateURLs[1];
      preview.src=report.preview;
      actions.forEach(b=>b.disabled=false);
      publish.hidden=false;
      status.textContent='Shaxsiy nusxa tayyor. Bu nusxa QR’siz. Hamma aynan shu natijani ochishi uchun ochiq QR yarating.';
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
  c.scale(canvas.width/595,canvas.height/842);
  const code=id?id.slice(0,2)+' '+id.slice(2):'';
  const rows=band?[names[1],names[0],code,birth.split('-').reverse().join('.'),sex]:[code,names[1],names[0],names[2]];
  const positions=band?[[108,212,315],[108,250,315],[108,287,175],[108,334,110],[313,334,15]]:
    [[324,398,138],[216,416,245],[216,434,245],[216,452,245]];
  c.fillStyle='#162c44';
  c.font='bold 11px Manrope, sans-serif';
  rows.forEach((v,i)=>c.fillText(v,...positions[i]));
  if(portraitImage)c.drawImage(portraitPreview,...(band?[468,175,96,123]:[471,360,75,96]));
  // A local-only draft must never carry a QR pointing to a different PDF.
  c.fillStyle='white';
  c.fillRect(20,642,555,146);
  c.fillStyle='#162c44';
  c.font='bold 16px Manrope, sans-serif';
  c.fillText('Shaxsiy nusxa  /  Faqat mashq uchun',34,697);
  c.font='13px Manrope, sans-serif';
  c.fillText('Ushbu nusxa ochiq havolaga joylanmagan.',34,728);
  return canvas;
}

publish.onclick=async()=>{
  if(!source || publish.disabled || !valid() || !values().personal)return;
  if(!confirm('Ism, ID, surat, tug‘ilgan sana va boshqa kiritilgan ma’lumotlar PDF’da saqlanadi. QR yoki havolasi bor har kim hisobga kirmasdan ko‘ra oladi. Keyin tahrirlash eski havolani o‘chirmaydi. Faqat ulashishga ruxsatingiz bor ma’lumotlardan foydalaning. Ochiq QR yaratilsinmi?'))return;
  const version=generation;
  const {report,readDocument}=source;
  publish.disabled=true;
  section.inert=true;
  document.getElementById('practice').inert=true;
  actions.forEach(b=>b.disabled=true);
  status.textContent='Ochiq QR tayyorlanmoqda…';
  try{
    const data=values();
    const publicCopy={...data,consent:true,photo:portraitImage?portraitPreview.toDataURL('image/jpeg',.90).split(',')[1]:''};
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
    status.textContent='Ochiq QR tayyor. PDF’ni yuklab oling.';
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

// Fixed single-page PDF. User input is only ever drawn as pixels, never interpolated into PDF syntax.
function imagePDF(canvas,jpeg){
  const {width,height}=canvas;
  const h=Math.round(600*height/width);
  const chunks=[], offsets=[0];
  let length=0;
  function add(data){chunks.push(data); length+=typeof data==='string'?data.length:data.size;}
  function object(id,body){offsets[id]=length;add(id+' 0 obj\n'+body+'\nendobj\n');}
  add('%PDF-1.4\n');
  object(1,'<< /Type /Catalog /Pages 2 0 R >>');
  object(2,'<< /Type /Pages /Count 1 /Kids [3 0 R] >>');
  object(3,'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 '+h+'] /Resources << /XObject << /Sheet 5 0 R >> >> /Contents 4 0 R >>');
  const stream='q 600 0 0 '+h+' 0 0 cm /Sheet Do Q\n';
  object(4,'<< /Length '+stream.length+' >>\nstream\n'+stream+'endstream');
  offsets[5]=length;
  add('5 0 obj\n<< /Type /XObject /Subtype /Image /Width '+width+' /Height '+height+' /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length '+jpeg.size+' >>\nstream\n');
  add(jpeg);
  add('\nendstream\nendobj\n');
  const start=length;
  add('xref\n0 6\n0000000000 65535 f \n');
  offsets.slice(1).forEach(n=>add(String(n).padStart(10,'0')+' 00000 n \n'));
  add('trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n'+start+'\n%%EOF\n');
  return new Blob(chunks,{type:'application/pdf'});
}
