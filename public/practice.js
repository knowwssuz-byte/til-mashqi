'use strict';
const form = document.getElementById('practice');
const download = document.getElementById('download');
const statusText = document.getElementById('status');
const pdfLink = document.getElementById('pdf-link');
const portraitInput = document.getElementById('portrait');
const portraitPreview = document.getElementById('portrait-preview');
const validity = document.getElementById('validity');
let previewUrl;
const breakdown = document.getElementById('breakdown');
const skills = ['Listening', 'Reading', 'Writing', 'Speaking'];
let result;
let downloading = false;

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

form.addEventListener('input', () => {
  if (!result) return;
  result = undefined;
  download.disabled = true;
  pdfLink.hidden = true;
  validity.hidden = true;
  statusText.textContent = 'O‘zgargan ma’lumotlarni qayta hisoblang.';
});

form.addEventListener('submit', event => {
  event.preventDefault();
  const data = new FormData(form);
  const names = {};
  for (const field of ['firstName', 'lastName', 'patronymic']) {
    const value = String(data.get(field)).normalize('NFC').trim().replace(/\s+/gu, ' ');
    if ((value || field !== 'patronymic') && !/^(?=.*\p{L})[\p{L}\p{M} .'’‘ʻʼ-]{1,55}$/u.test(value)) {
      statusText.textContent = 'Ism maydonlarini tekshiring.';
      form.elements.namedItem(field).focus();
      return;
    }
    names[field] = value;
  }
  const scores = skills.map(skill => Number(data.get(skill.toLowerCase())));
  const average = Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length);
  const level = average >= 65 ? 'C1' : average >= 51 ? 'B2' : average >= 38 ? 'B1' : 'B1 dan quyi';
  const issued = String(data.get('issued'));
  const passport = String(data.get('passport')).replace(/ /g, '').toUpperCase();
  const passportMasked = passport ? passport.slice(0, 2) + ' •••••' + passport.slice(-2) : null;
  result = {...names, scores, issued, passportMasked, photo:portraitInput.files[0]};
  validity.textContent = 'Sana · ' + validityText(issued);
  validity.hidden = false;
  pdfLink.hidden = true;
  document.getElementById('person').textContent = Object.values(names).filter(Boolean).join(' ');
  document.getElementById('average').textContent = average + ' / 75';
  document.getElementById('level').textContent = level;
  breakdown.replaceChildren(...skills.map((skill, i) => {
    const item = document.createElement('li');
    const label = document.createElement('span');
    const bar = document.createElement('progress');
    const value = document.createElement('strong');
    label.textContent = skill;
    bar.max = 75;
    bar.value = scores[i];
    bar.setAttribute('aria-label', skill);
    value.textContent = scores[i];
    item.append(label, bar, value);
    return item;
  }));
  download.disabled = downloading;
  statusText.textContent = 'Natija tayyor.';
});

download.addEventListener('click', async () => {
  if (!result || downloading) return;
  const requested = result;
  downloading = true;
  download.disabled = true;
  statusText.textContent = 'PDF tayyorlanmoqda…';
  try {
    const {photo, ...payload} = requested;
    if (photo) payload.portrait = await encodePortrait(photo);
    if (result !== requested) return;
    const response = await fetch('/api/practice', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(20000)
    });
    if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/pdf')) {
      let issue;
      try { issue = (await response.json()).error; } catch { /* Use the generic message below. */ }
      throw new Error(issue || 'PDF tayyorlashda xato. Qayta urinib ko‘ring.');
    }
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'CEFR-namuna.pdf';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    if (result === requested) {
      const shareUrl = response.headers.get('X-Practice-Url');
      if (shareUrl) {
        pdfLink.href = shareUrl;
        pdfLink.hidden = false;
      }
      statusText.textContent = 'QR kodli PDF yuklandi.';
    }
  } catch (error) {
    if (result === requested) statusText.textContent = error.name === 'TimeoutError'
      ? 'Javob vaqti tugadi. Qayta urinib ko‘ring.'
      : (error.name === 'Error' ? error.message : 'PDF yuklanmadi. Qayta urinib ko‘ring.');
  } finally {
    downloading = false;
    download.disabled = !result;
  }
});

const catalog = document.getElementById('catalog');
const cefr = document.getElementById('cefr-view');
function selectSection() {
  const open = location.hash === '#cefr';
  catalog.hidden = open;
  cefr.hidden = !open;
}
window.addEventListener('hashchange', () => {
  selectSection();
  window.scrollTo(0, 0);
});
selectSection();

const dialog = document.getElementById('site-dialog');
function openDialog(title, message) {
  document.getElementById('dialog-title').textContent = title;
  document.getElementById('dialog-text').textContent = message;
  dialog.showModal();
}
document.querySelectorAll('[data-coming]').forEach(button => {
  button.addEventListener('click', () => openDialog(button.dataset.coming + ' · Tez orada',
    'Bu bo‘lim tayyor bo‘lgach, mashqlar va natijalar shu yerda ochiladi.'));
});
document.getElementById('balance-open').addEventListener('click', () =>
  openDialog('Balans', '0 so‘m. CEFR PDF namunasini bepul yuklab olishingiz mumkin. Hisobni to‘ldirish hali yoqilmagan.'));
dialog.addEventListener('click', event => {
  if (event.target === dialog) dialog.close();
});

if (window.matchMedia('(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)').matches) {
  document.querySelectorAll('.course-card').forEach(card => {
    card.addEventListener('pointermove', event => {
      const rect = card.getBoundingClientRect();
      card.style.setProperty('--ry', ((event.clientX - rect.left) / rect.width - 0.5) * 9 + 'deg');
      card.style.setProperty('--rx', (0.5 - (event.clientY - rect.top) / rect.height) * 9 + 'deg');
    });
    card.addEventListener('pointerleave', () => {
      card.style.removeProperty('--rx');
      card.style.removeProperty('--ry');
    });
  });
}
