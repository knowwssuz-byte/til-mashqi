import {initUsers} from './admin-users.js?v=live7';
import {balanceApi, el, money, note, requestId, responseError, shortDate, whileBusy} from './account-client.js?v=access5';

const statusLabels = {pending: 'Tekshiruvda', approved: 'Tasdiqlangan', rejected: 'Rad etilgan'};
let sample;
let candidate;
let uploadBusy = false;
let creditDraft;
let telegramCreditDraft;
let requests = [];
let visibleLimit = 30;
let topupSequence = 0;
let payoutSequence = 0;
let loadedSettings;
const menu = [...el('admin-menu').querySelectorAll('a')];

function showTab() {
  const current = menu.find(link => link.hash === location.hash) || menu[0];
  for (const link of menu) {
    el(link.hash.slice(1)).hidden = link !== current;
    if (link === current) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
}
showTab();
initUsers();
window.addEventListener('hashchange', () => {
  showTab();
  if (location.hash === '#payments') loadTopups();
  if (location.hash === '#payouts') loadPayouts();
});

function confirmAction(title, message, label) {
  const dialog = el('confirm-action');
  if (dialog.open) return Promise.resolve(false);
  el('confirm-title').textContent = title;
  el('confirm-info').textContent = message;
  el('approve-action').textContent = label;
  dialog.returnValue = 'no';
  return new Promise(resolve => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'yes'), {once:true});
    dialog.showModal();
  });
}

function handleError(target, error) {
  if (error.status === 401 || error.status === 403) {
    location.replace('/');
    return;
  }
  note(target, error.message, true);
}

el('logout').addEventListener('click', event => whileBusy(event.currentTarget, async () => {
  try {
    await balanceApi('logout', {});
    location.replace('/');
  } catch (error) { handleError(el('admin-status'), error); }
}));

function showStarSettings(settings) {
  const price = value => value == null ? '—' : value + ' Stars';
  const status = {
    ready: 'Stars to‘lovi faol.',
    price: 'Narx yoki kursni belgilang.',
    token: 'To‘lov uchun bot tokenini yangilang.',
    support: 'To‘lov bo‘yicha yordam kontaktini kiriting.',
  }[settings.starPaymentStatus] || '';
  el('effective-stars-prices').textContent =
    'Botda CEFR ' + price(settings.effectiveCefrStars) + ' · IELTS ' + price(settings.effectiveIeltsStars) + '. ' + status;
}

function updateSwitch() {
  const active = el('setting-card-enabled').checked;
  el('card-enabled-label').textContent = active ? 'To‘lov yoqilgan' : 'To‘lov o‘chiq';
  el('setting-card').required = el('setting-recipient').required = active;
}

const rate = el('rate-value');
const slider = el('rate-range');
const rateStatus = el('rate-status');
let currentRate;
function previewRate() {
  const percent = rate.valueAsNumber;
  if (rate.validity.valid) slider.value = percent;
  el('rate-example').textContent = !rate.validity.valid ? '0 dan 100 gacha butun son kiriting.' :
    percent === 0 ? 'Yangi bonuslar berilmaydi. Avvalgi bonuslar saqlanadi.' :
    '100 000 so‘mdan ' + money(percent * 1000) + ' · 100 Stars’dan ' + percent + ' Stars';
}
function showRate(settings) {
  currentRate = settings.referralPercent;
  el('rate-current').textContent = 'Amalda ' + currentRate + '%';
  el('rate-fields').disabled = false;
  rate.value = currentRate;
  previewRate();
  el('rate-reload').hidden = true;
  note(rateStatus, '');
}
rate.oninput = previewRate;
slider.oninput = () => { rate.value = slider.value; previewRate(); };
el('rate-reload').onclick = () => whileBusy(el('rate-reload'), async () => {
  try { showRate(await balanceApi('settings')); }
  catch (error) { handleError(rateStatus, error); }
});
el('rate-form').onsubmit = event => {
  event.preventDefault();
  if (!rate.validity.valid || el('rate-fields').disabled) return;
  const percent = rate.valueAsNumber, previous = currentRate;
  if (previous === percent) return note(rateStatus, 'Bu foiz allaqachon amal qilmoqda.');
  whileBusy(el('rate-save'), async () => {
    if (!await confirmAction('Referal foizini o‘zgartirish', previous + '% → ' + percent +
        '%. Avval berilgan bonuslar o‘zgarmaydi.' + (percent ? '' : ' Yangi bonuslar to‘xtaydi.'), 'Saqlash')) return;
    el('rate-fields').disabled = true;
    note(rateStatus, 'Saqlanmoqda…');
    try {
      const result = await balanceApi('referral-percent', {percent, previous});
      if (loadedSettings && loadedSettings.revision === result.previousRevision) {
        loadedSettings.revision = result.revision;
        loadedSettings.referralPercent = result.referralPercent;
      }
      showRate(result);
      note(rateStatus, 'Saqlandi. Yangi to‘lovlar uchun bonus ' + result.referralPercent + '%.');
    } catch (error) {
      el('rate-reload').hidden = false;
      handleError(rateStatus, error);
    } finally { el('rate-fields').disabled = false; }
  });
};
function showSettings(settings) {
  showRate(settings);
  loadedSettings = settings;
  showStarSettings(settings);
  const values = {
    'setting-price': settings.price, 'setting-ielts-price': settings.ieltsPrice ?? settings.price,
    'setting-star-display': settings.starDisplayRate ?? 0, 'setting-payout-rate': settings.starPayoutRate ?? 0,
    'setting-stars-cefr': settings.telegramCefrStars, 'setting-stars-ielts': settings.telegramIeltsStars,
    'setting-stars-support': settings.telegramPaymentSupport, 'setting-recipient': settings.recipient,
    'setting-card': settings.card?.match(/.{1,4}/g)?.join(' ')
  };
  for (const [id, value] of Object.entries(values)) el(id).value = value ?? '';
  el('setting-card-enabled').checked = settings.cardEnabled;
  updateSwitch();
  el('settings-fields').disabled = el('settings-save').disabled = false;
  el('bank-health').dataset.active = String(settings.cardEnabled);
  el('bank-health').textContent = settings.cardEnabled ?
    'Karta faol · •••• ' + settings.card.slice(-4) : 'Karta orqali to‘ldirish o‘chiq';
}

async function loadSettings() {
  const retry = el('reload-settings');
  if (retry.disabled) return;
  retry.disabled = el('settings-save').disabled = el('settings-fields').disabled = true;
  note(el('settings-status'), 'Sozlamalar yuklanmoqda…');
  try {
    showSettings(await balanceApi('settings'));
    note(el('settings-status'), '');
  } catch (error) {
    el('rate-reload').hidden = false;
    handleError(rateStatus, error);
    el('bank-health').textContent = 'Karta holatini yuklab bo‘lmadi.';
    handleError(el('settings-status'), error);
  } finally { retry.disabled = false; }
}
el('reload-settings').onclick = loadSettings;
el('setting-card-enabled').onchange = updateSwitch;
el('setting-card').onblur = event => {
  const digits = event.target.value.replace(/[ -]/g, '');
  if (/^[0-9]{16}$/.test(digits)) event.target.value = digits.match(/.{4}/g).join(' ');
};
el('settings-form').addEventListener('submit', event => {
  event.preventDefault();
  if (!loadedSettings || el('settings-fields').disabled) return;
  whileBusy(el('settings-save'), async () => {
    const payload = {
      revision: loadedSettings.revision,
      price: el('setting-price').valueAsNumber,
      ieltsPrice: el('setting-ielts-price').valueAsNumber,
      starDisplayRate: el('setting-star-display').valueAsNumber,
      starPayoutRate: el('setting-payout-rate').valueAsNumber,
      telegramPaymentSupport: el('setting-stars-support').value.trim(),
      cardEnabled: el('setting-card-enabled').checked,
      card: el('setting-card').value.replace(/[ -]/g, ''),
      recipient: el('setting-recipient').value.trim()
    };
    for (const [key, id] of [['telegramCefrStars','setting-stars-cefr'],['telegramIeltsStars','setting-stars-ielts']]) {
      if (el(id).value !== '' || loadedSettings[key] != null) {
        payload[key] = el(id).value === '' ? null : el(id).valueAsNumber;
      }
    }
    if (payload.cardEnabled && (payload.card !== loadedSettings.card ||
        payload.recipient !== loadedSettings.recipient || !loadedSettings.cardEnabled)) {
      if (!/^[0-9]{16}$/.test(payload.card) || payload.recipient.length < 2)
        return note(el('settings-status'), '16 ta raqam va karta egasini kiriting.', true);
      if (!await confirmAction('Karta ma’lumotlarini tekshiring', payload.card.match(/.{4}/g).join(' ') +
        '\n' + payload.recipient + '\nUshbu rekvizitlar saytda ko‘rinadi.', 'Saqlash')) return;
    }
    el('reload-settings').disabled = el('settings-fields').disabled = true;
    note(el('settings-status'), 'Saqlanmoqda…');
    try {
      showSettings(await balanceApi('settings', payload));
      note(el('settings-status'), 'Narx va to‘lov sozlamalari saqlandi.');
    } catch (error) { handleError(el('settings-status'), error); }
    finally { el('reload-settings').disabled = el('settings-fields').disabled = false; }
  });
});

el('credit-form').addEventListener('submit', event => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = {
    login: el('credit-login').value.trim(),
    amount: el('credit-amount').valueAsNumber,
    note: el('credit-note').value,
  };
  const signature = JSON.stringify(fields);
  if (creditDraft?.signature !== signature) creditDraft = {signature, id: requestId()};
  whileBusy(event.submitter || form.querySelector('button'), async () => {
    if (!await confirmAction('Balansga pul qo‘shilsinmi?', '@' + fields.login + ' · ' + money(fields.amount) +
      '\nKarta cheki uchun «Cheklar» bo‘limidan foydalaning.', 'Pul qo‘shish')) return;
    note(el('credit-status'), 'Balans yangilanmoqda…');
    try {
      const result = await balanceApi('credit', {...fields, id: creditDraft.id});
      creditDraft = undefined;
      form.reset();
      note(el('credit-status'), '@' + result.login + ' balansi ' + money(result.balance) + '.');
    } catch (error) { handleError(el('credit-status'), error); }
  });
});

el('telegram-credit-form').addEventListener('submit', event => {
  event.preventDefault();
  const form = event.currentTarget;
  const fields = {
    telegramId: el('telegram-credit-id').value.trim(),
    stars: el('telegram-credit-stars').valueAsNumber,
    note: el('telegram-credit-note').value,
  };
  whileBusy(event.submitter || form.querySelector('button'), async () => {
    const signature = JSON.stringify(fields);
    if (telegramCreditDraft?.signature !== signature) telegramCreditDraft = {signature, id: requestId()};
    if (!await confirmAction('Telegram balansiga bonus qo‘shilsinmi?',
      'ID ' + fields.telegramId + ' · ' + fields.stars + ' Stars', 'Bonus qo‘shish')) return;
    const status = el('telegram-credit-status');
    note(status, 'Balans yangilanmoqda…');
    try {
      const result = await balanceApi('telegram-credit', {...fields, id: telegramCreditDraft.id});
      telegramCreditDraft = undefined;
      form.reset();
      note(status, 'ID ' + fields.telegramId + ' balansi: ' + result.balance / 100 + ' Stars.');
    } catch (error) { handleError(status, error); }
  });
});

function receiptLabel(request) {
  return request.automatic ? 'Chek № ' + request.reference.slice(3, 13) : 'Tranzaksiya ' + request.reference;
}

function decisionButton(request, decision, label, style) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = style;
  button.textContent = label;
  button.setAttribute('aria-label', label + ' · ' + request.login + ' · ' + money(request.amount));
  button.addEventListener('click', () => whileBusy(button, async () => {
    const approve = decision === 'approved';
    if (!await confirmAction(approve ? 'To‘lovni tasdiqlaysizmi?' : 'So‘rov rad etilsinmi?',
      '@' + request.login + ' · ' + money(request.amount) + '\n' + receiptLabel(request) +
      ' · •••• ' + request.cardTail + (approve ? '\nBank ilovasida summa va vaqtni solishtiring. Bu tushum oldin hisobga olinmaganini tekshiring. Tasdiqlangach, balans yangilanadi.' : ''), label)) return;
    const actions = button.parentElement;
    if (!actions) return;
    for (const item of actions.querySelectorAll('button')) item.disabled = true;
    note(el('topups-status'), 'So‘rov yangilanmoqda…');
    try {
      await balanceApi('topup-decision', {id: request.id, decision});
      await loadTopups(decision === 'approved' ? 'To‘lov tasdiqlandi. Balansga qo‘shildi.' : 'So‘rov rad etildi.');
    } catch (error) {
      handleError(el('topups-status'), error);
    } finally {
      for (const item of actions.querySelectorAll('button')) item.disabled = false;
    }
  }));
  return button;
}

function makeRow(request) {
  const row = document.createElement('li');
  const detail = document.createElement('div');
  const heading = document.createElement('strong');
  const reference = document.createElement('small');
  const time = document.createElement('small');
  const actions = document.createElement('div');
  const status = document.createElement('span');
  row.className = 'topup-row';
  detail.className = 'topup-detail';
  actions.className = 'topup-actions';
  status.className = 'transfer-status';
  status.dataset.state = request.status;
  heading.textContent = '@' + request.login + ' · ' + money(request.amount);
  reference.textContent = receiptLabel(request) + ' · karta •••• ' + request.cardTail;
  time.textContent = shortDate(request.at);
  status.textContent = statusLabels[request.status];
  detail.append(heading, reference, time);
  if (request.receipt) {
    const receipt = document.createElement('a');
    receipt.href = '/api/account?' + new URLSearchParams({op:'topup-receipt', id:request.id});
    receipt.target = '_blank';
    receipt.rel = 'noopener';
    receipt.textContent = 'Chek rasmini ochish';
    detail.append(receipt);
  }
  actions.append(status);
  if (request.status === 'pending') {
    if (request.receipt) actions.append(decisionButton(request, 'approved', 'Tasdiqlash', 'primary'));
    actions.append(decisionButton(request, 'rejected', 'Rad etish', 'secondary'));
  }
  row.append(detail, actions);
  return row;
}

function renderTopups() {
  const query = el('topup-search').value.trim().replace(/^@/, '').toLowerCase();
  const status = el('topup-filter').value;
  const visible = requests.filter(request => (!status || request.status === status)
    && (!query || [request.login, request.reference].some(value => String(value ?? "").toLowerCase().includes(query))));
  el('topup-requests').replaceChildren(...visible.slice(0, visibleLimit).map(makeRow));
  el('more-payments').hidden = visible.length <= visibleLimit;
  el('topup-no-match').hidden = visible.length > 0 || requests.length === 0;
}
el('more-payments').onclick = () => { visibleLimit += 30; renderTopups(); };
el('topup-search').addEventListener('input', () => { visibleLimit = 30; renderTopups(); });
el('topup-filter').addEventListener('change', () => { visibleLimit = 30; renderTopups(); });

async function loadTopups(message) {
  try {
    const sequence = ++topupSequence;
    const result = await balanceApi('topups');
    if (sequence !== topupSequence) return;
    if (!Array.isArray(result?.requests) || !Number.isInteger(result.pending)) {
      note(el('topups-status'), 'So‘rovlar yuklanmadi. Yangilashni bosing.', true);
      return;
    }
    el('review-count').hidden = !result.pending;
    el('review-count').textContent = result.pending;
    el('topups-count').textContent = result.pending + ' ta tekshiruvda';
    requests = result.requests;
    renderTopups();
    note(el('topups-status'), message || (result.requests.length ? '' : 'Hozircha to‘ldirish so‘rovi yo‘q.'));
  } catch (error) { handleError(el('topups-status'), error); }
}

el('refresh-topups').addEventListener('click', event => whileBusy(event.currentTarget, async () => {
  note(el('topups-status'), 'Yuklanmoqda…');
  await loadTopups();
}));

async function sampleApi(op, options = {}, params = {}) {
  const response = await fetch('/api/manage?' + new URLSearchParams({op, ...params}), {
    ...options, cache: 'no-store', signal: AbortSignal.timeout(95000),
    headers: {...options.headers, ...(options.method === 'POST' && {'X-Admin-Request': '1'})},
  });
  if (!response.ok) throw await responseError(response);
  return response;
}

function resetCandidate() {
  if (candidate) URL.revokeObjectURL(candidate.url);
  candidate = undefined;
  el('publish').disabled = true;
  el('candidate').hidden = true;
  el('candidate').removeAttribute('src');
}

function showSample(info) {
  sample = info;
  el('sample-name').textContent = info.name;
  el('cover').src = '/namuna.webp?r=' + encodeURIComponent(info.revision);
  el('cover').hidden = false;
  el('preview').disabled = false;
}

async function loadSample() {
  try { showSample(await (await sampleApi('info')).json()); }
  catch (error) { handleError(el('sample-status'), error); }
}

async function upload(op) {
  if (uploadBusy || !sample) return;
  const file = el('sample').files[0];
  const mode = el('sample-mode').value;
  const exercise = mode !== 'sample';
  const position = el('mark-position').value;
  const label=el('mark-text').value.trim();
  if ((!file && !exercise) || file?.size > 4000000) return note(el('sample-status'), '4 MB gacha PDF tanlang.', true);
  if (op === 'publish' && (!candidate || candidate.file !== file || candidate.mode !== mode || candidate.label!==label)) return;
  if (op === 'publish' && !await confirmAction('Namunani almashtirasizmi?', file?.name || mode.toUpperCase()+' · '+label, 'E’lon qilish')) return;
  if (mode!==el('sample-mode').value || position!==el('mark-position').value || file!==el('sample').files[0])return;
  uploadBusy = true;
  el('mark-text').disabled=el('mark-position').disabled=el('restore-exercise').disabled=true;
  el('sample').disabled = el('sample-mode').disabled = el('preview').disabled = el('publish').disabled = true;
  note(el('sample-status'), op === 'preview' ? 'PDF ochilmoqda…' : 'Namuna saqlanmoqda…');
  try {
    let revision=sample.revision;
    if(exercise)revision=op==='preview'?(await (await sampleApi('exercise-info',{}, {exam:mode})).json()).revision:candidate.revision;
    const action=exercise?(op==='preview'?'exercise-preview':'exercise-save'):op;
    const response = await sampleApi(action, {method: 'POST', body: file, headers: {
      'Content-Type': 'application/pdf', 'X-Revision': revision, 'X-File-Name': encodeURIComponent(file?.name || 'sample.pdf'),
    }}, exercise?{exam:mode,position,label,reuse:file?'0':'1'}:{mode,position,label});
    if (op === 'preview') {
      resetCandidate();
      candidate = {file, mode, label, revision, url: URL.createObjectURL(await response.blob())};
      el('candidate').src = candidate.url;
      el('candidate').hidden = false;
      note(el('sample-status'), 'Namuna tayyor. Tekshirib, e’lon qiling.');
    } else {
      if(!exercise)showSample(await response.json());
      el('sample-form').reset();
      el('sample').required=true;
      el('template-help').hidden=el('restore-exercise').hidden=true;
      resetCandidate();
      note(el('sample-status'), 'Yangi namuna e’lon qilindi.');
    }
  } catch (error) {
    if (error.status === 409) { resetCandidate(); await loadSample(); }
    handleError(el('sample-status'), error);
  }
  finally {
    uploadBusy = false;
    el('sample').disabled = el('sample-mode').disabled = el('preview').disabled = false;
    el('mark-text').disabled=el('mark-position').disabled=el('restore-exercise').disabled=false;
    el('publish').disabled = !candidate;
  }
}

el('sample').onchange = el('mark-position').onchange = resetCandidate;
el('mark-text').oninput=resetCandidate;
el('sample-mode').onchange=async()=>{
  const exam=el('sample-mode').value;
  el('sample').required=exam==='sample';
  el('sample').value='';
  el('mark-text').value='NAMUNA';
  el('mark-position').value='middle';
  resetCandidate();
  el('template-help').hidden=el('restore-exercise').hidden=el('sample-mode').value==='sample';
  el('sample-status').textContent='';
  if(exam==='sample')return;
  el('sample-form').inert=true;
  try{
    const state=await (await sampleApi('exercise-info',{}, {exam})).json();
    el('mark-text').value=state.label||'NAMUNA';
    el('mark-position').value=state.position||'middle';
  }catch(error){handleError(el('sample-status'),error);}
  finally{el('sample-form').inert=false;}
};
el('restore-exercise').onclick=async()=>{
  const exam=el('sample-mode').value;
  if(uploadBusy || exam==='sample')return;
  uploadBusy=true;
  el('sample-form').inert=true;
  try{
    const {revision}=await (await sampleApi('exercise-info',{}, {exam})).json();
    if(!await confirmAction('Dastlabki shablon qaytarilsinmi?',exam.toUpperCase(),'Qaytarish'))return;
    await sampleApi('exercise-reset',{method:'POST',headers:{'X-Revision':revision}},{exam});
    resetCandidate();
    el('mark-text').value='NAMUNA';
    el('mark-position').value='middle';
    el('sample').value='';
    note(el('sample-status'),'Dastlabki shablon qaytarildi.');
  }catch(error){handleError(el('sample-status'),error);}
  finally{uploadBusy=false;el('sample-form').inert=false;}
};
el('sample-form').onsubmit = event => { event.preventDefault(); upload('preview'); };
el('publish').onclick = () => upload('publish');
Promise.allSettled([loadSettings(), loadTopups(), loadSample()]);

async function loadPayouts() {
  const status = el('payouts-status');
  try {
    const sequence = ++payoutSequence;
    const {requests} = await balanceApi('payouts');
    if (sequence !== payoutSequence) return;
    el('payout-requests').replaceChildren(...requests.map(request => {
      const row = document.createElement('li');
      row.className = 'topup-row';
      const detail = document.createElement('div');
      const heading = document.createElement('strong');
      const card = document.createElement('small');
      const source = request.login.startsWith('tg:') ? ' · ' + request.amount / 100 + ' Stars' : '';
      heading.textContent = request.login + source + ' · ' + money(request.payout);
      card.textContent = (request.card?.match(/.{1,4}/g)?.join(' ') || 'Karta topilmadi') + ' · ' + shortDate(request.at);
      detail.className = 'topup-detail';
      detail.append(heading, card);
      const actions = document.createElement('div');
      actions.className = 'topup-actions';
      for (const [decision, label] of [['paid', 'To‘landi deb belgilash'], ['rejected', 'Rad etish']]) {
        const button = document.createElement('button');
        button.className = 'secondary';
        button.type = 'button';
        button.textContent = label;
        button.addEventListener('click', () => whileBusy(button, async () => {
          if (!await confirmAction(decision === 'paid' ? 'Kartaga pul o‘tkazildimi?' : 'Bonus foydalanuvchiga qaytarilsinmi?',
            heading.textContent + '\n' + card.textContent, label)) return;
          for (const item of actions.children) item.disabled = true;
          try {
            await balanceApi('payout-decision', {id: request.id, decision});
            await loadPayouts();
          } catch (error) { handleError(status, error); }
          finally { for (const item of actions.children) item.disabled = false; }
        }));
        actions.append(button);
      }
      row.append(detail, actions);
      return row;
    }));
    note(status, requests.length ? '' : 'Yechish so‘rovlari yo‘q.');
  } catch (error) { handleError(status, error); }
}

el('refresh-payouts').addEventListener('click', event => whileBusy(event.currentTarget, loadPayouts));
loadPayouts();
