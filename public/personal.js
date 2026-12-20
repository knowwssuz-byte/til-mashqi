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

// Personal fields are outside the checkout form and never serialized.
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

export function attachCopy(report){
  source={report,pdf:report.pdf,preview:report.preview};
  edit.hidden=false;
  document.getElementById('calculate').hidden=true;
  scheduleCopy();
}

function scheduleCopy(){
  if(!source) return;
  invalidate();
  const {report}=source;
  if(report.image && report.image!==report.preview)source.publicImage=report.image;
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
    status.textContent='Ismsiz namuna tayyor.';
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
      status.textContent='Shaxsiy nusxa tayyor. QR nusxasi ismsiz qoladi.';
    }catch{
      if(version===generation)status.textContent='Nusxa tayyorlanmadi. Tozalash orqali ismsiz varaqni yuklang.';
    }
  },160);
}

// Preserve both sample banners and the original QR pixels, inserting a private strip before the score bars.
function compose(picture,{names,id,birth,sex}){
  const canvas=document.createElement('canvas');
  const w=canvas.width=picture.width;
  const split=Math.round(picture.height*235/840);
  const strip=Math.round(w*.31);
  canvas.height=picture.height+strip;
  const c=canvas.getContext('2d',{alpha:false});
  c.drawImage(picture,0,0,w,split,0,0,w,split);
  c.drawImage(picture,0,split,w,picture.height-split,0,split+strip,w,picture.height-split);
  c.translate(0,split);
  c.scale(w/600,w/600);
  c.fillStyle='#edf5f4';
  c.fillRect(0,0,600,187);
  c.fillStyle='#123f43';
  const end=portraitImage ? 418 : 558;
  function line(text,y,size){
    c.font='bold '+size+'px Manrope, sans-serif';
    c.fillText(text,42,y,end-42);
  }
  line('Shaxsiy nusxa  /  Faqat mashq uchun',25,13);
  names.forEach((name,i)=>line(name,55+i*27,20));
  if(id) line((band?'Candidate ID':'Pasport')+'   '+id.slice(0,2)+' '+id.slice(2),141,15);
  if(band) line('Tug‘ilgan sana   '+birth.split('-').reverse().join('.')+'     Jins   '+sex,166,15);
  if(portraitImage)c.drawImage(portraitPreview,440,17,118,152);
  return canvas;
}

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
