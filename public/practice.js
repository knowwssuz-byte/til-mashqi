'use strict';
const form = document.getElementById('practice');
const download = document.getElementById('download');
const statusText = document.getElementById('status');
const pdfLink = document.getElementById('pdf-link');
const breakdown = document.getElementById('breakdown');
const skills = ['Listening', 'Reading', 'Writing', 'Speaking'];
let result;
let downloading = false;

form.addEventListener('input', () => {
  if (!result) return;
  result = undefined;
  download.disabled = true;
  pdfLink.hidden = true;
  statusText.textContent = 'Yangilangan ballarni qayta hisoblang.';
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
  result = {...names, scores};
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
    const response = await fetch('/api/practice', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(requested),
      signal: AbortSignal.timeout(20000)
    });
    if (!response.ok || !response.headers.get('Content-Type')?.startsWith('application/pdf')) {
      throw new Error('PDF tayyorlashda xato. Qayta urinib ko‘ring.');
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
      : 'PDF yuklanmadi. Qayta urinib ko‘ring.';
  } finally {
    downloading = false;
    download.disabled = !result;
  }
});
