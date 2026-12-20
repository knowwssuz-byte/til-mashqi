import { configure, examDate, valid, attachCopy, forgetCopy, erase } from './personal.js?v=siteconfirm1';
import { confirmOnSite } from './site-confirm.js?v=1';
import { checkout, sessionEnded, syncAccount, updateBalance } from './account.js?v=tg-credit1';
import { levelFor, requestId, responseError } from './account-client.js?v=live7';

const form = document.getElementById('practice');
const calculate = document.getElementById('calculate');
const results = document.getElementById('results');
const statusText = document.getElementById('status');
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
let activeRequest;
let documentUrls;
let lastOrder;

function resetDocument() {
  forgetCopy();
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
  configure(next);
  resetDocument();
  person.hidden = summary.hidden = validity.hidden = skillSummary.hidden = true;
  statusText.textContent = 'To‘rtta ko‘nikma ballarini kiriting.';
  const title = document.getElementById('cefr-title');
  title.textContent = isIelts ? 'IELTS Academic · mashq natijasi' : 'CEFR · mashq natijasi';
  const intro = title.closest('.intro');
  intro.querySelector('img').src = isIelts ? '/clay/ielts.webp' : '/clay/cefr.webp';
  intro.querySelector('p').textContent = isIelts
    ? 'Overall band va taxminiy CEFR darajasi. PDFda NAMUNA belgisi bo‘ladi.'
    : 'To‘rt ko‘nikma bo‘yicha taxminiy darajangizni biling.';
  document.getElementById('download-kind').textContent = 'QR kodli namuna';
  form.querySelector('legend span').textContent = isIelts ? '0–9 · 0.5 qadam' : '0–75 ball';
  document.getElementById('average').previousElementSibling.textContent = isIelts ? 'Overall band' : 'O‘rtacha ball';
  for (const skill of skills) {
    const input = form.elements[skill];
    input.value = drafts[Number(isIelts)][skills.indexOf(skill)] || '';
    input.inputMode = isIelts ? 'decimal' : 'numeric';
    input.max = isIelts ? '9' : '75';
    input.step = isIelts ? '0.5' : '1';
    input.placeholder = isIelts ? '0–9' : '0–75';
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

function showScores(payload) {
  const mean = payload.scores.reduce((sum, score) => sum + score, 0) / skills.length;
  const average = isIelts ? Math.round(mean * 2) / 2 : Math.round(mean);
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
  validity.textContent = 'Mashq sanasi · ' + payload.issued.split('-').reverse().join('.');
  summary.hidden = validity.hidden = skillSummary.hidden = false;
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
  throw new Error('PDF fayli ochilmadi. Qayta urinib ko‘ring.');
}

function showDocument(files, shareUrl, requestBody) {
  tone(780);
  documentUrls = {pdf:URL.createObjectURL(files.pdf), pdfBlob:files.pdf, requestBody};
  downloadImage.disabled = false;
  if (files.preview) {
    documentUrls.preview = URL.createObjectURL(files.preview);
    certificateImage.src = documentUrls.preview;
    previewOpen.hidden = false;
  } else {
    previewFallback.href = documentUrls.pdf;
    previewFallback.hidden = false;
  }
  if (shareUrl) {
    pdfLink.href = shareUrl;
    pdfLink.hidden = false;
  }
  previewPlaceholder.hidden = true;
  document.getElementById('result-actions').hidden = false;
}

form.addEventListener('submit', event => {
  event.preventDefault();
  updateLive();
  announce(document.getElementById('live-score'));
});
calculate.addEventListener('click', async event => {
  if (!valid() || !form.reportValidity()) return;
  event.preventDefault();
  const pricing = checkout(isIelts ? 'ielts' : 'cefr');
  if (activeRequest) return;
  if (!pricing) return sessionEnded();
  if (pricing.expectedPrice === null) {
    statusText.textContent = 'Telegram uchun narx hali sozlanmagan.';
    return;
  }
  if (!document.getElementById('fund').hidden) return;
  const payload = {
    scores: skills.map(key=>form.elements[key].valueAsNumber),
    exam: isIelts ? 'ielts' : 'cefr',
    issued: examDate()
  };
  const cost = document.getElementById('calculate-price').textContent;
  const route = location.hash;
  if (!await confirmOnSite({
    title: 'PDF namunasini olish',
    paragraphs: ['NAMUNA / RASMIY HUJJAT EMAS.',
      pricing.expectedPrice ? 'Balansingizdan ' + cost + ' yechiladi.' : 'Bu PDF namunasi bepul.'],
    action: 'PDF olish',
  })) return;
  const currentPricing = checkout(payload.exam);
  if (activeRequest || location.hash !== route) return;
  if (!currentPricing) return sessionEnded();
  if (currentPricing.login !== pricing.login || currentPricing.expectedPrice !== pricing.expectedPrice) {
    statusText.textContent = 'Hisob yoki narx o‘zgardi. PDF olish uchun qayta tasdiqlang.';
    return;
  }
  if (!document.getElementById('fund').hidden) return;
  resetDocument();
  const request = new AbortController();
  activeRequest = request;
  calculate.disabled = true;
  results.setAttribute('aria-busy', 'true');
  previewPlaceholder.classList.add('loading');
  showScores(payload);
  statusText.textContent = 'Mashq varag‘i tayyorlanmoqda…';

  const heading = document.getElementById('results-title');
  heading.focus({preventScroll:true});
  if (window.matchMedia('(max-width: 780px)').matches) {
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    results.scrollIntoView({behavior:reduced ? 'instant' : 'smooth', block:'start'});
  }

  let timedOut = false;
  const timeout = setTimeout(() => { timedOut = true; request.abort(); }, 47000);
  try {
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
    // The server can fall back to a PDF-only response. Reuse the paid order
    // for the PNG endpoint, which refuses to create or charge a new order.
    if (!files.preview) {
      try {
        const picture = await fetch('/api/practice', {
          method:'POST', body:requestBody, signal:request.signal,
          headers:{'Content-Type':'application/json', Accept:'image/png', 'X-Freeget-Request':'1'}
        });
        if (picture.ok && picture.headers.get('Content-Type')?.startsWith('image/png')) {
          files.preview = await picture.blob();
        }
      } catch { /* Retain the anonymous PDF even if its raster preview fails. */ }
      if (activeRequest !== request) return;
    }
    showDocument(files, response.headers.get('X-Practice-Url'), requestBody);
    if (files.preview) attachCopy(documentUrls,readDocument);
    else statusText.textContent = 'Faqat ismsiz PDF tayyor. Shaxsiy ko‘rinish ochilmadi.';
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
        : error.message || 'PDF tayyorlanmadi. Qayta urinib ko‘ring.';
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
  const originalPreview = report?.preview;
  if (!report) return;
  const filename = isIelts ? 'IELTS-NAMUNA.png' : 'CEFR-namuna.png';
  try {
    if (!report.image) {
      downloadImage.disabled = true;
      statusText.textContent = 'Rasm tayyorlanmoqda…';
      const response = report.publicPath
        ? await fetch(report.publicPath,{headers:{Accept:'image/png','X-Practice-Image':'1'}})
        : await fetch('/api/practice', {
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
      if (documentUrls !== report || originalPreview !== report.preview) return;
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
  erase();
  drafts[0] = drafts[1] = [];
  person.textContent = '';
  statusText.textContent = '';
  person.hidden = summary.hidden = validity.hidden = skillSummary.hidden = true;
});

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


const reduced = matchMedia('(prefers-reduced-motion: reduce)');
const sounds = document.querySelector('#sounds');
let audio;
try { sounds.checked = localStorage.studySounds === 'on'; } catch {}
function tone(hz) {
  if (!sounds.checked || !audio || audio.state !== 'running') return;
  const wave = audio.createOscillator(), volume = audio.createGain();
  wave.frequency.value = hz;
  volume.gain.setValueAtTime(.05,audio.currentTime);
  volume.gain.exponentialRampToValueAtTime(.0001,audio.currentTime+.11);
  wave.connect(volume).connect(audio.destination);
  wave.start();
  wave.stop(audio.currentTime+.12);
}
sounds.onchange = () => {
  try { localStorage.studySounds = sounds.checked ? 'on' : 'off'; } catch {}
};
document.addEventListener('click', e => {
  if (!sounds.checked || !window.AudioContext || !e.target.closest('button,a,#sounds')) return;
  audio ||= new AudioContext();
  if (audio.state === 'suspended') audio.resume();
  if (!e.target.closest('#free,#quick-free')) tone(330);
},true);

function announce(out) {
  out.tabIndex = -1;
  out.focus();
  tone(620);
}
const start = document.querySelector('#start');
start.onclick = () => { quickUpdate(); sheet.showModal(); };
document.querySelector('#quick-free').onclick = () => {
  const invalid = controls.find(input=>!input.value || !input.validity.valid);
  if (invalid) { invalid.focus(); tone(190); return; }
  quickUpdate();
  announce(document.querySelector('#quick-score'));
};

const steppers = [...document.querySelectorAll('.score-fields input[type=number]')].map((input,i)=>{
  const label = input.closest('label');
  input.id ||= 'score-'+i;
  label.htmlFor = input.id;
  const wrap = document.createElement('div');
  label.replaceWith(wrap);
  const row = document.createElement('div');
  row.className = 'step';
  wrap.append(label,row);
  row.append(input);
  input.required = true;
  function step(dir) {
    const b = document.createElement('button');
    b.type='button';
    b.textContent=dir>0?'+':'−';
    b.setAttribute('aria-label',label.textContent.trim()+(dir>0?' ballini oshirish':' ballini kamaytirish'));
    b.onclick=()=>{
      if (input.validity.badInput) return input.focus();
      if (dir>0) input.stepUp(); else input.stepDown();
      input.dispatchEvent(new Event('input',{bubbles:true}));
    };
    return b;
  }
  const less=step(-1), more=step(1);
  row.prepend(less);
  row.append(more);
  return ()=>{
    const n=input.valueAsNumber;
    less.disabled=Number.isNaN(n)||n<=0;
    more.disabled=n>=Number(input.max);
    input.setAttribute('aria-invalid',String(input.validity.badInput||!!input.value&&!input.validity.valid));
  };
});
function syncSteps(){
  steppers.forEach(sync=>sync());
  for(const out of document.querySelectorAll('.live')){
    const list=out.closest('dialog')?controls:skills.map(k=>form.elements[k]);
    const done=list.filter(f=>f.value && f.validity.valid).length;
    out.style.setProperty('--done',done*25+'%');
    out.classList.toggle('complete',done===4);
  }
}
syncSteps();
document.addEventListener('input',syncSteps);
document.addEventListener('click',syncSteps);
window.addEventListener('hashchange',syncSteps);
window.addEventListener('freeget:session-ended',syncSteps);
for(const link of document.querySelectorAll('a.course-card')){
  link.onclick=e=>{
    if(!document.startViewTransition || reduced.matches || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    link.querySelector('img').style.viewTransitionName='exam';
    document.startViewTransition(()=>new Promise(resolve=>{
      window.addEventListener('hashchange',()=>{
        link.querySelector('img').style.viewTransitionName='';
        document.querySelector('.intro img').style.viewTransitionName='exam';
        resolve();
      },{once:true});
      location.hash=link.hash;
    }));
  };
}
