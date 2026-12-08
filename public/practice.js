import { checkout, sessionEnded, syncAccount, updateBalance } from './account.js?v=2';
import { levelFor, requestId, responseError } from './account-client.js?v=1';

const form = document.getElementById('practice');
const calculate = document.getElementById('calculate');
const results = document.getElementById('results');
const statusText = document.getElementById('status');
const portraitInput = document.getElementById('portrait');
const portraitPreview = document.getElementById('portrait-preview');
const passportInput = document.getElementById('passport');
const validity = document.getElementById('validity');
const summary = document.getElementById('summary');
const skillSummary = document.getElementById('skill-summary');
const person = document.getElementById('person');
const download = document.getElementById('download');
const pdfLink = document.getElementById('pdf-link');
const previewOpen = document.getElementById('preview-open');
const certificateImage = document.getElementById('certificate-preview');
const previewPlaceholder = document.getElementById('preview-placeholder');
const previewFallback = document.getElementById('preview-fallback');
const previewDialog = document.getElementById('preview-dialog');
const zoomImage = document.getElementById('zoom-image');
const addBalance = document.getElementById('add-balance');
const skills = ['listening', 'reading', 'writing', 'speaking'];
let previewUrl;
let activeRequest;
let documentUrls;
let lastOrder;

portraitInput.addEventListener('change', () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  const file = portraitInput.files[0];
  const message = file && (file.size > 10 * 1024 * 1024
    ? 'Surat 10 MB gacha bo‘lishi kerak.'
    : !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)
      ? 'JPG, PNG yoki WebP surat tanlang.' : '');
  portraitInput.setCustomValidity(message || '');
  portraitPreview.hidden = !file || Boolean(message);
  if (portraitPreview.hidden) {
    previewUrl = undefined;
    portraitPreview.removeAttribute('src');
    if (message) portraitInput.reportValidity();
    return;
  }
  previewUrl = URL.createObjectURL(file);
  portraitPreview.src = previewUrl;
});
portraitPreview.addEventListener('error', () => {
  portraitPreview.hidden = true;
  portraitInput.setCustomValidity('Surat ochilmadi. Boshqa fayl tanlang.');
  portraitInput.reportValidity();
});
function validityText(issued) {
  const [year, month, day] = issued.split('-').map(Number);
  const format = (y, m, d) => [d, m, y].map(n => String(n).padStart(2, '0')).join('.');
  const endDay = month === 2 && day === 29 ? 28 : day;
  return format(year, month, day) + ' — ' + format(year + 2, month, endDay);
}
async function encodePortrait(file) {
  const image = new Image();
  const url = URL.createObjectURL(file);
  try {
    image.src = url;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = 450;
    canvas.height = 579;
    const scale = Math.max(canvas.width / image.naturalWidth, canvas.height / image.naturalHeight);
    const width = image.naturalWidth * scale;
    const height = image.naturalHeight * scale;
    const context = canvas.getContext('2d', {alpha:false});
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, (canvas.width - width) / 2, (canvas.height - height) * 0.4, width, height);
    return canvas.toDataURL('image/jpeg', 0.89).split(',')[1];
  } finally {
    URL.revokeObjectURL(url);
  }
}

function resetDocument() {
  if (activeRequest) activeRequest.abort();
  activeRequest = undefined;
  if (previewDialog.open) previewDialog.close();
  if (documentUrls) {
    URL.revokeObjectURL(documentUrls.pdf);
    if (documentUrls.preview) URL.revokeObjectURL(documentUrls.preview);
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

function readForm() {
  const data = new FormData(form);
  const names = {};
  for (const field of ['firstName', 'lastName', 'patronymic']) {
    const input = form.elements.namedItem(field);
    const value = String(data.get(field)).normalize('NFC').trim().replace(/\s+/gu, ' ');
    if ((value || field !== 'patronymic') && !/^(?=.*\p{L})[\p{L}\p{M} .'’‘ʻʼ-]{1,55}$/u.test(value)) {
      statusText.textContent = 'Ism maydonlarini tekshiring.';
      input.focus();
      return null;
    }
    names[field] = value;
  }
  return {
    ...names,
    scores: skills.map(skill => Number(data.get(skill))),
    issued: String(data.get('issued')),
    passport: passportInput.value.trim().toUpperCase()
  };
}

function showScores(payload) {
  const average = Math.round(payload.scores.reduce((sum, score) => sum + score, 0) / skills.length);
  person.textContent = [payload.firstName, payload.lastName, payload.patronymic].filter(Boolean).join(' ');
  document.getElementById('average').textContent = average + ' / 75';
  document.getElementById('level').textContent = levelFor(average);
  skillSummary.replaceChildren(...skills.map((skill, index) => {
    const item = document.createElement('div');
    const label = document.createElement('dt');
    const value = document.createElement('dd');
    label.textContent = skill;
    value.textContent = payload.scores[index];
    item.append(label, value);
    return item;
  }));
  validity.textContent = 'Sana · ' + validityText(payload.issued);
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

function showDocument(files, shareUrl) {
  documentUrls = {pdf:URL.createObjectURL(files.pdf)};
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

form.addEventListener('submit', async event => {
  event.preventDefault();
  const pricing = checkout();
  if (!pricing) return sessionEnded();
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
    const portrait = portraitInput.files[0];
    if (portrait) payload.portrait = await encodePortrait(portrait);
    if (request.signal.aborted) {
      if (timedOut) throw new Error('Javob vaqti tugadi. Qayta urinib ko‘ring.');
      return;
    }
    const fingerprint = JSON.stringify([pricing.login, payload]);
    if (lastOrder?.fingerprint !== fingerprint) lastOrder = {fingerprint, id: requestId()};
    const response = await fetch('/api/practice', {
      method: 'POST',
      headers: {
        'Content-Type':'application/json', 'Accept':'multipart/form-data, application/pdf',
        'X-Freeget-Request': '1',
      },
      body: JSON.stringify({...payload, expectedPrice: pricing.expectedPrice, orderId: lastOrder.id}),
      signal: request.signal
    });
    const files = await readDocument(response);
    if (activeRequest !== request) return;
    const balance = response.headers.get('X-Freeget-Balance');
    if (balance !== null) updateBalance(Number(balance));
    showDocument(files, response.headers.get('X-Practice-Url'));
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

download.addEventListener('click', () => {
  if (!documentUrls) return;
  const link = document.createElement('a');
  link.href = documentUrls.pdf;
  link.download = 'CEFR-namuna.pdf';
  document.body.append(link);
  link.click();
  link.remove();
  statusText.textContent = 'PDF yuklab olish boshlandi.';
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
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = undefined;
  portraitPreview.removeAttribute('src');
  portraitPreview.hidden = true;
  portraitInput.setCustomValidity('');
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
