import { checkout, sessionEnded, syncAccount, updateBalance } from './account.js?v=prism1';
import { levelFor, requestId, responseError } from './account-client.js?v=live7';

const form = document.getElementById('practice');
const calculate = document.getElementById('calculate');
const results = document.getElementById('results');
const statusText = document.getElementById('status');
const portraitInput = document.getElementById('portrait');
const portraitPreview = document.getElementById('portrait-preview');
const portraitEditor = document.getElementById('portrait-editor');
const portraitStatus = document.getElementById('portrait-status');
const portraitRemove = document.getElementById('portrait-remove');
const portraitZoom = document.getElementById('portrait-zoom');
const portraitX = document.getElementById('portrait-x');
const portraitY = document.getElementById('portrait-y');
const passportInput = document.getElementById('passport');
const validity = document.getElementById('validity');
const summary = document.getElementById('summary');
const skillSummary = document.getElementById('skill-summary');
const person = document.getElementById('person');
const download = document.getElementById('download');
const downloadImage = document.getElementById('download-image');
const pdfLink = document.getElementById('pdf-link');
const previewOpen = document.getElementById('preview-open');
const certificateImage = document.getElementById('certificate-preview');
const previewPlaceholder = document.getElementById('preview-placeholder');
const previewFallback = document.getElementById('preview-fallback');
const previewDialog = document.getElementById('preview-dialog');
const zoomImage = document.getElementById('zoom-image');
const addBalance = document.getElementById('add-balance');
const skills = ['listening', 'reading', 'writing', 'speaking'];
let portraitImage;
let activeRequest;
let documentUrls;
let lastOrder;

function setPortraitStatus(message = '', error = false) {
  portraitInput.setCustomValidity(message);
  portraitStatus.textContent = message;
  portraitStatus.classList.toggle('bad', error);
  portraitStatus.hidden = !message;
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

function validityText(issued) {
  const [year, month, day] = issued.split('-').map(Number);
  const format = (y, m, d) => [d, m, y].map(n => String(n).padStart(2, '0')).join('.');
  const endDay = month === 2 && day === 29 ? 28 : day;
  return format(year, month, day) + ' — ' + format(year + 2, month, endDay);
}

function resetDocument() {
  if (activeRequest) activeRequest.abort();
  activeRequest = undefined;
  if (previewDialog.open) previewDialog.close();
  if (documentUrls) {
    URL.revokeObjectURL(documentUrls.pdf);
    if (documentUrls.preview) URL.revokeObjectURL(documentUrls.preview);
    if (documentUrls.image) URL.revokeObjectURL(documentUrls.image);
  }
  documentUrls = undefined;
  certificateImage.removeAttribute('src');
  zoomImage.removeAttribute('src');
  pdfLink.removeAttribute('href');
  previewFallback.removeAttribute('href');
  document.getElementById('result-actions').hidden = true;
  addBalance.hidden = true;
  previewOpen.hidden = previewFallback.hidden = pdfLink.hidden = true;
  previewPlaceholder.hidden = false;
  previewPlaceholder.classList.remove('loading');
  calculate.disabled = false;
  results.removeAttribute('aria-busy');
}

form.addEventListener('input', () => {
  if (!activeRequest && !documentUrls && summary.hidden) return;
  resetDocument();
  person.hidden = summary.hidden = validity.hidden = skillSummary.hidden = true;
  statusText.textContent = 'O‘zgargan ma’lumotlar bilan natijani qayta hisoblang.';
});

let isIelts;
const drafts = [[],[]];
function selectExam() {
  if (!['#ielts', '#cefr'].includes(location.hash)) return;
  const next = location.hash === '#ielts';
  if (isIelts !== undefined) drafts[Number(isIelts)] = skills.map(key => form.elements[key].value);
  if (next === isIelts) return;
  isIelts = next;
  resetDocument();
  person.hidden = summary.hidden = validity.hidden = skillSummary.hidden = true;
  statusText.textContent = 'To‘rtta ko‘nikma ballarini kiriting.';
  const title = document.getElementById('cefr-title');
  title.textContent = isIelts ? 'IELTS Academic · mashq natijasi' : 'CEFR sertifikat namunasi';
  const intro = title.closest('.intro');
  intro.querySelector('img').src = isIelts ? '/crystal/ielts.png' : '/crystal/cefr.png';
  intro.querySelector('p').textContent = isIelts
    ? 'Overall band va taxminiy CEFR darajasi. PDFda NAMUNA belgisi bo‘ladi.'
    : 'Ma’lumotlarni kiriting. Tayyor sertifikatni shu sahifada ko‘rasiz.';
  const details = document.getElementById('ielts-details');
  form.elements.patronymic.parentElement.hidden = isIelts;
  passportInput.parentElement.firstChild.textContent = isIelts ? 'Candidate ID ' : 'Pasport seriyasi va raqami ';
  details.hidden = details.disabled = !isIelts;
  document.querySelector('.share-note').hidden = isIelts;
  document.getElementById('passport-help').textContent = isIelts
    ? 'Yuklanadigan PDFda raqam to‘liq chiqadi.'
    : 'Yuklanadigan PDFda raqam to‘liq chiqadi. QR havolasida seriya va oxirgi ikki raqam ko‘rinadi.';
  document.getElementById('download-kind').textContent = isIelts ? 'IELTS mashq namunasi' : 'QR kodli namuna';
  form.querySelector('legend span').textContent = isIelts ? '0–9 · 0.5 qadam' : '0–75 ball';
  form.elements.issued.parentElement.firstChild.textContent = isIelts ? 'Test sanasi' : 'Boshlanish sanasi';
  document.getElementById('average').previousElementSibling.textContent = isIelts ? 'Overall band' : 'O‘rtacha ball';
  for (const skill of skills) {
    const input = form.elements[skill];
    input.value = drafts[Number(isIelts)][skills.indexOf(skill)] || '';
    input.inputMode = isIelts ? 'decimal' : 'numeric';
    input.max = isIelts ? '9' : '75';
    input.step = isIelts ? '0.5' : '1';
    input.placeholder = isIelts ? 'Masalan, 7.5' : '0–75';
  }
}
window.addEventListener('hashchange', selectExam);
selectExam();

function estimatedLevel(score) {
  if (score >= 8.5) return 'C2';
  if (score >= 7) return 'C1';
  if (score >= 5.5) return 'B2';
  return score >= 4 ? 'B1' : 'B1 dan quyi';
}

function readForm() {
  const data = new FormData(form);
  const names = {};
  for (const field of ['firstName', 'lastName', 'patronymic']) {
    const input = form.elements.namedItem(field);
    const value = isIelts && field === "patronymic" ? "" : String(data.get(field)).normalize('NFC').trim().replace(/\s+/gu, ' ');
    if ((value || field !== 'patronymic') && !/^(?=.*\p{L})[\p{L}\p{M} .'’‘ʻʼ-]{1,55}$/u.test(value)) {
      statusText.textContent = 'Ism maydonlarini tekshiring.';
      input.focus();
      return null;
    }
    names[field] = value;
  }
  return {
    ...names,
    details: {birth: data.get('birth'), sex: data.get('sex')},
    exam: isIelts ? "ielts" : "cefr",
    scores: skills.map(skill => Number(data.get(skill))),
    issued: String(data.get('issued')),
    passport: passportInput.value.trim().toUpperCase()
  };
}

function showScores(payload) {
  const mean = payload.scores.reduce((sum, score) => sum + score, 0) / skills.length;
  const average = isIelts ? Math.round(mean * 2) / 2 : Math.round(mean);
  person.textContent = [payload.firstName, payload.lastName, payload.patronymic].filter(Boolean).join(' ');
  document.getElementById('average').textContent = isIelts ? average.toFixed(1) : average + ' / 75';
  document.getElementById('level').textContent = isIelts ? estimatedLevel(average) : levelFor(average);
  skillSummary.replaceChildren(...skills.map((skill, index) => {
    const item = document.createElement('div');
    const label = document.createElement('dt');
    const value = document.createElement('dd');
    label.textContent = skill;
    value.textContent = payload.scores[index];
    item.append(label, value);
    return item;
  }));
  validity.textContent = isIelts ? 'Test sanasi · ' + payload.issued : 'Sana · ' + validityText(payload.issued);
  person.hidden = summary.hidden = validity.hidden = skillSummary.hidden = false;
}

async function readDocument(response) {
  if (!response.ok) throw await responseError(response);
  const type = response.headers.get('Content-Type') || '';
  if (type.startsWith('multipart/form-data')) {
    const files = await response.formData();
    const pdf = files.get('pdf');
    const preview = files.get('preview');
    if (pdf instanceof Blob && pdf.type === 'application/pdf' &&
        preview instanceof Blob && preview.type === 'image/webp') {
      return {pdf, preview};
    }
  }
  if (type.startsWith('application/pdf')) return {pdf:await response.blob()};
  throw new Error('Sertifikat fayli ochilmadi. Qayta urinib ko‘ring.');
}

function showDocument(files, shareUrl, requestBody) {
  documentUrls = {pdf:URL.createObjectURL(files.pdf), requestBody};
  downloadImage.disabled = false;
  if (files.preview) {
    documentUrls.preview = URL.createObjectURL(files.preview);
    certificateImage.src = documentUrls.preview;
    previewOpen.hidden = false;
  } else {
    previewFallback.href = documentUrls.pdf;
    previewFallback.hidden = false;
  }
  if (shareUrl && !isIelts) {
    pdfLink.href = shareUrl;
    pdfLink.hidden = false;
  }
  previewPlaceholder.hidden = true;
  document.getElementById('result-actions').hidden = false;
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const pricing = checkout(isIelts ? 'ielts' : 'cefr');
  if (activeRequest) return;
  if (!pricing) return sessionEnded();
  if (pricing.expectedPrice === null) {
    statusText.textContent = 'Telegram uchun narx hali sozlanmagan.';
    return;
  }
  const payload = readForm();
  if (!payload) return;
  resetDocument();
  const request = new AbortController();
  activeRequest = request;
  calculate.disabled = true;
  results.setAttribute('aria-busy', 'true');
  previewPlaceholder.classList.add('loading');
  showScores(payload);
  statusText.textContent = 'Sertifikat ko‘rinishi tayyorlanmoqda…';

  const heading = document.getElementById('results-title');
  heading.focus({preventScroll:true});
  if (window.matchMedia('(max-width: 780px)').matches) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    results.scrollIntoView({behavior:reduced ? 'instant' : 'smooth', block:'start'});
  }

  let timedOut = false;
  const timeout = setTimeout(() => { timedOut = true; request.abort(); }, 47000);
  try {
    if (portraitInput.files[0]) {
      const encoded = portraitImage && portraitPreview.toDataURL('image/jpeg', 0.9);
      if (!encoded?.startsWith('data:image/jpeg;base64,')) {
        throw new Error('Suratni PDFga tayyorlab bo‘lmadi. Boshqa surat tanlang.');
      }
      payload.portrait = encoded.split(',')[1];
    }
    const fingerprint = JSON.stringify([pricing.login, payload]);
    if (lastOrder?.fingerprint !== fingerprint) lastOrder = {fingerprint, id: requestId()};
    const requestBody = JSON.stringify({...payload, expectedPrice: pricing.expectedPrice, orderId: lastOrder.id});
    const response = await fetch('/api/practice', {
      method: 'POST',
      headers: {
        'Content-Type':'application/json', 'Accept':'multipart/form-data, application/pdf',
        'X-Freeget-Request': '1',
      },
      body: requestBody,
      signal: request.signal
    });
    const files = await readDocument(response);
    if (activeRequest !== request) return;
    const balance = response.headers.get('X-Freeget-Balance');
    if (balance !== null) updateBalance(Number(balance));
    showDocument(files, response.headers.get('X-Practice-Url'), requestBody);
    statusText.textContent = files.preview ? 'Ko‘rinish tayyor.' : 'PDF tayyor. Ko‘rinishni havola orqali oching.';
  } catch (error) {
    if (activeRequest === request) {
      if (error.status === 401) return sessionEnded();
      if (error.code === 'price-changed' || error.code === 'insufficient-balance') {
        try { await syncAccount(); } catch { /* Keep the original status text. */ }
        if (activeRequest !== request) return;
        addBalance.hidden = error.code !== 'insufficient-balance';
      }
      statusText.textContent = timedOut
        ? 'Javob vaqti tugadi. Qayta urinib ko‘ring.'
        : error.message || 'Sertifikat tayyorlanmadi. Qayta urinib ko‘ring.';
    }
  } finally {
    clearTimeout(timeout);
    if (activeRequest === request) {
      activeRequest = undefined;
      calculate.disabled = false;
      results.removeAttribute('aria-busy');
      previewPlaceholder.classList.remove('loading');
    }
  }
});

function saveDownload(url, filename) {
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
}

download.addEventListener('click', () => {
  if (!documentUrls) return;
  saveDownload(documentUrls.pdf, isIelts ? 'IELTS-NAMUNA.pdf' : 'CEFR-namuna.pdf');
  statusText.textContent = 'PDF yuklab olish boshlandi.';
});

downloadImage.addEventListener('click', async () => {
  const report = documentUrls;
  if (!report) return;
  const filename = isIelts ? 'IELTS-NAMUNA.png' : 'CEFR-namuna.png';
  try {
    if (!report.image) {
      downloadImage.disabled = true;
      statusText.textContent = 'Rasm tayyorlanmoqda…';
      const response = await fetch('/api/practice', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json', 'Accept': 'image/png',
          'X-Freeget-Request': '1',
        },
        body: report.requestBody,
      });
      if (!response.ok) throw await responseError(response);
      const image = await response.blob();
      if (image.type !== 'image/png') throw new Error('Rasm fayli ochilmadi.');
      if (documentUrls !== report) return;
      report.image = URL.createObjectURL(image);
    }
    saveDownload(report.image, filename);
    statusText.textContent = 'Rasm yuklab olish boshlandi.';
  } catch (error) {
    if (documentUrls === report) statusText.textContent = error.message || 'Rasm yuklanmadi.';
  } finally {
    if (documentUrls === report) downloadImage.disabled = false;
  }
});

previewOpen.addEventListener('click', () => {
  if (!documentUrls?.preview) return;
  zoomImage.src = documentUrls.preview;
  previewDialog.showModal();
});

const dialog = document.getElementById('site-dialog');
document.querySelectorAll('[data-coming]').forEach(button => {
  button.addEventListener('click', () => {
    document.getElementById('coming-art').src = button.querySelector('img').src;
    document.getElementById('dialog-title').textContent = button.dataset.coming;
    document.getElementById('dialog-text').textContent = 'Tez orada ochiladi.';
    dialog.showModal();
  });
});

for (const sheet of [dialog, previewDialog]) {
  sheet.addEventListener('click', event => {
    if (event.target === sheet) sheet.close();
  });
}

window.addEventListener('freeget:session-ended', () => {
  lastOrder = undefined;
  if (dialog.open) dialog.close();
  resetDocument();
  form.reset();
  drafts[0] = drafts[1] = [];
  loadPortrait();
  person.textContent = '';
  statusText.textContent = '';
  person.hidden = summary.hidden = validity.hidden = skillSummary.hidden = true;
});

if (window.matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)').matches) {
  document.querySelectorAll('.course-card').forEach(card => {
    card.addEventListener('pointermove', event => {
      const area = card.getBoundingClientRect();
      const x = (event.clientX - area.left) / area.width;
      const y = (event.clientY - area.top) / area.height;
      card.style.setProperty('--ry', (x - 0.5) * 9 + 'deg');
      card.style.setProperty('--rx', (0.5 - y) * 9 + 'deg');
    });
    card.addEventListener('pointerleave', () => {
      card.style.removeProperty('--rx');
      card.style.removeProperty('--ry');
    });
  });
}

// The calculator and the PDF form use the same thresholds and rounding.
const sheet = document.getElementById('quick-sheet');
const controls = [...sheet.querySelectorAll('input')];
const choices = [...sheet.querySelectorAll('.exam-tabs button')];
let bandMode = false;
const temporary = [[], []];

function scoreText(inputs, band, partial) {
  const count = inputs.filter(input => input.value !== '').length;
  const invalid = inputs.some(input => input.validity.badInput || (input.value !== '' && !input.validity.valid));
  if (invalid) return band ? '0–9 oralig‘ida 0.5 qadam bilan kiriting.' : '0–75 oralig‘ida butun son kiriting.';
  if (!count && !partial) return '';
  if (count < 4) return count + ' / 4 ko‘nikma kiritildi';
  const total = inputs.reduce((sum, field) => sum + field.valueAsNumber, 0);
  const value = band ? Math.round(total / 2) / 2 : Math.round(total / 4);
  return band ? 'Overall ' + value.toFixed(1) + ' · taxminan ' + estimatedLevel(value)
    : value + ' ball · taxminan ' + levelFor(value);
}
function quickUpdate() {
  document.getElementById('quick-score').value = scoreText(controls,bandMode,true);
}
function selectMode(index) {
  temporary[Number(bandMode)] = controls.map(input => input.value);
  bandMode = index === 1;
  choices.forEach((button,i) => button.setAttribute('aria-pressed',String(i===index)));
  controls.forEach((input,i) => {
    input.max = bandMode ? '9' : '75';
    input.step = bandMode ? '0.5' : '1';
    input.inputMode = bandMode ? 'decimal' : 'numeric';
    input.placeholder = bandMode ? '0–9' : '0–75';
    input.value = temporary[index][i] || '';
  });
  quickUpdate();
}
choices.forEach((button,i)=>button.addEventListener('click',()=>selectMode(i)));
sheet.addEventListener('input',quickUpdate);
document.querySelector('[data-quick]').addEventListener('click',()=>{
  if (['#cefr','#ielts'].includes(location.hash)) selectMode(Number(isIelts));
  quickUpdate();
  sheet.showModal();
});
sheet.querySelector('.dialog-close').onclick=()=>sheet.close();
sheet.addEventListener('click',e=>{
  const rect=sheet.getBoundingClientRect();
  if(e.target===sheet && (e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom)) sheet.close();
});
document.getElementById('quick-reset').onclick=()=>{
  controls.forEach(input=>input.value='');
  quickUpdate();
  controls[0].focus();
};
function updateLive() {
  const live = document.getElementById('live-score');
  live.value = scoreText(skills.map(key=>form.elements[key]),isIelts,false);
  live.hidden = !live.value;
  for(const link of document.querySelectorAll('.exam-tabs a')){
    if (link.hash===location.hash) link.setAttribute('aria-current','page');
    else link.removeAttribute('aria-current');
  }
}
form.addEventListener('input',updateLive);
window.addEventListener('hashchange',()=>{updateLive();window.scrollTo(0,0)});
window.addEventListener('freeget:session-ended',()=>{
  controls.forEach(input=>input.value='');
  temporary[0]=temporary[1]=[];
  sheet.close();
  updateLive();
});
updateLive();

// Project a pair of tilted particle orbits. Stop the frame loop off screen.
const motion = matchMedia('(prefers-reduced-motion: reduce)');
function createOrbit(host) {
  const canvas = document.createElement('canvas');
  canvas.setAttribute('aria-hidden','true');
  const context = canvas.getContext('2d');
  if (!context) return;
  host.prepend(canvas);
  let width, height, frame, visible = false, last = 0;
  const draw = now => {
    if (!visible || motion.matches || document.hidden) return;
    frame = requestAnimationFrame(draw);
    if (now - last < 33 || !width) return;
    last = now;
    const t = now / 1000;
    context.clearRect(0,0,width,height);
    for (let j = 0; j < 2; j++) {
      const r = width * (.40 + j*.047);
      const tilt = -.38 + j*.09;
      context.save();
      context.translate(width/2,height/2);
      context.rotate(tilt);
      context.beginPath();
      context.ellipse(0,0,r,height*(.264+j*.065),0,0,2*Math.PI);
      context.strokeStyle = j ? '#8b89ff42' : '#73d7ff52';
      context.lineWidth = .8;
      context.stroke();
      for (let i=0;i<9;i++) {
        const a = i * 2*Math.PI/9 + (j ? -.108 : .16)*t;
        const depth = Math.sin(a);
        const size = (.65+.25*depth+.16*Math.sin(t*2+i))*(i%3 ? 2.2 : 5.2);
        const x = r*Math.cos(a), y = height*(.264+j*.065)*depth;
        context.fillStyle = j ? '#b9b1ff' : '#8dfffb';
        context.beginPath();
        for (let n=0; n<8; n++) {
          const radius = n%2 ? size*.3 : size;
          context.lineTo(x+radius*Math.cos(n*Math.PI/4),y+radius*Math.sin(n*Math.PI/4));
        }
        context.fill();
      }
      context.restore();
    }
  };
  function run() {
    cancelAnimationFrame(frame);
    if (motion.matches) context.clearRect(0,0,width,height);
    else if (visible && !document.hidden) frame=requestAnimationFrame(draw);
  }
  new ResizeObserver(()=>{
    width=canvas.clientWidth; height=canvas.clientHeight;
    const scale=Math.min(devicePixelRatio,2);
    canvas.width=width*scale;canvas.height=height*scale;
    context.setTransform(scale,0,0,scale,0,0);
  }).observe(host);
  new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;run()}).observe(host);
  document.addEventListener('visibilitychange',run);
  motion.addEventListener('change',run);
  host.parentElement.addEventListener('pointermove',event=>{
    if(motion.matches||event.pointerType==='touch')return;
    const box=host.parentElement.getBoundingClientRect();
    const x=(event.clientX-box.left)/box.width-.5;
    const y=(event.clientY-box.top)/box.height-.5;
    host.style.setProperty('--yaw',x*16+'deg');
    host.style.setProperty('--pitch',-y*13+'deg');
    host.style.setProperty('--offset',x*16+'px');
  });
  host.parentElement.addEventListener('pointerleave',()=>{
    for(const key of ['--yaw','--pitch','--offset']) host.style.removeProperty(key);
  });
}
if('ResizeObserver' in window && 'IntersectionObserver' in window)
  document.querySelectorAll('.hero-art,.orbit').forEach(createOrbit);
