import {balanceApi, el, money, note, requestId, responseError, shortDate, whileBusy} from './account-client.js?v=1';

const statusLabels = {pending: 'Tekshiruvda', approved: 'Tasdiqlangan', rejected: 'Rad etilgan'};
let sample;
let candidate;
let uploadBusy = false;
let creditDraft;
let requests = [];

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
  const price = value => value == null ? '—' : value + ' ⭐';
  const status = {
    ready: 'Stars to‘lovi faol.',
    price: 'Narx yoki kursni belgilang.',
    token: 'To‘lov uchun bot tokenini yangilang.',
    support: 'To‘lov bo‘yicha yordam kontaktini kiriting.',
  }[settings.starPaymentStatus] || '';
  el('effective-stars-prices').textContent =
    'Botda CEFR ' + price(settings.effectiveCefrStars) + ' · IELTS ' + price(settings.effectiveIeltsStars) + '. ' + status;
}

async function loadSettings() {
  try {
    const settings = await balanceApi('settings');
    showStarSettings(settings);
    el('setting-price').value = settings.price;
    el('setting-ielts-price').value = settings.ieltsPrice ?? settings.price;
    el('setting-star-display').value = settings.starDisplayRate ?? 0;
    el('setting-stars-cefr').value = settings.telegramCefrStars ?? '';
    el('setting-stars-ielts').value = settings.telegramIeltsStars ?? '';
    el('setting-stars-support').value = settings.telegramPaymentSupport ?? '';
    el('setting-card').value = settings.card;
    el('setting-recipient').value = settings.recipient;
    el('settings-form').querySelector('button').disabled = false;
  } catch (error) { handleError(el('settings-status'), error); }
}

el('settings-form').addEventListener('submit', event => {
  event.preventDefault();
  whileBusy(event.submitter, async () => {
    note(el('settings-status'), 'Saqlanmoqda…');
    try {
      await balanceApi('settings', {
        price: el('setting-price').valueAsNumber,
        ieltsPrice: el('setting-ielts-price').valueAsNumber,
        starDisplayRate: el('setting-star-display').valueAsNumber,
        telegramCefrStars: el('setting-stars-cefr').value === '' ? null : el('setting-stars-cefr').valueAsNumber,
        telegramIeltsStars: el('setting-stars-ielts').value === '' ? null : el('setting-stars-ielts').valueAsNumber,
        telegramPaymentSupport: el('setting-stars-support').value.trim(),
        card: el('setting-card').value,
        recipient: el('setting-recipient').value,
      });
      await loadSettings();
      note(el('settings-status'), 'Narx va to‘lov sozlamalari saqlandi.');
    } catch (error) { handleError(el('settings-status'), error); }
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
  whileBusy(event.submitter, async () => {
    note(el('credit-status'), 'Balans yangilanmoqda…');
    try {
      const result = await balanceApi('credit', {...fields, id: creditDraft.id});
      creditDraft = undefined;
      form.reset();
      note(el('credit-status'), '@' + result.login + ' balansi ' + money(result.balance) + '.');
    } catch (error) { handleError(el('credit-status'), error); }
  });
});

function decisionButton(request, decision, label, style) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = style;
  button.textContent = label;
  button.setAttribute('aria-label', label + ' · ' + request.login + ' · ' + money(request.amount));
  button.addEventListener('click', () => whileBusy(button, async () => {
    const actions = button.parentElement;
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
  reference.textContent = 'Tranzaksiya ' + request.reference + ' · karta •••• ' + request.cardTail;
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
    actions.append(decisionButton(request, 'approved', 'Tasdiqlash', 'primary'),
      decisionButton(request, 'rejected', 'Rad etish', 'secondary'));
  }
  row.append(detail, actions);
  return row;
}

function renderTopups() {
  const query = el('topup-search').value.trim().toLowerCase();
  const status = el('topup-filter').value;
  const visible = requests.filter(request => (!status || request.status === status)
    && (!query || [request.login, request.reference].some(value => value.toLowerCase().includes(query))));
  el('topup-requests').replaceChildren(...visible.map(makeRow));
  el('topup-no-match').hidden = visible.length > 0 || requests.length === 0;
}
el('topup-search').addEventListener('input', renderTopups);
el('topup-filter').addEventListener('change', renderTopups);

async function loadTopups(message) {
  try {
    const result = await balanceApi('topups');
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
    ...options, cache: 'no-store', signal: AbortSignal.timeout(30000),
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
  if (!file || file.size > 4000000) return note(el('sample-status'), '4 MB gacha PDF tanlang.', true);
  if (op === 'publish' && (candidate?.file !== file || candidate.mode !== mode)) return;
  uploadBusy = true;
  el('sample').disabled = el('sample-mode').disabled = el('preview').disabled = el('publish').disabled = true;
  note(el('sample-status'), op === 'preview' ? 'PDF ochilmoqda…' : 'Namuna saqlanmoqda…');
  try {
    const response = await sampleApi(op, {method: 'POST', body: file, headers: {
      'Content-Type': 'application/pdf', 'X-Revision': sample.revision, 'X-File-Name': encodeURIComponent(file.name),
    }}, {mode});
    if (op === 'preview') {
      resetCandidate();
      candidate = {file, mode, url: URL.createObjectURL(await response.blob())};
      el('candidate').src = candidate.url;
      el('candidate').hidden = false;
      note(el('sample-status'), 'Namuna tayyor. Tekshirib, e’lon qiling.');
    } else {
      showSample(await response.json());
      el('sample-form').reset();
      resetCandidate();
      note(el('sample-status'), 'Yangi namuna e’lon qilindi.');
    }
  } catch (error) { handleError(el('sample-status'), error); }
  finally {
    uploadBusy = false;
    el('sample').disabled = el('sample-mode').disabled = el('preview').disabled = false;
    el('publish').disabled = !candidate;
  }
}

el('sample').onchange = el('sample-mode').onchange = resetCandidate;
el('sample-form').onsubmit = event => { event.preventDefault(); upload('preview'); };
el('publish').onclick = () => upload('publish');
Promise.allSettled([loadSettings(), loadTopups(), loadSample()]);

async function loadPayouts() {
  const status = el('payouts-status');
  try {
    const {requests} = await balanceApi('payouts');
    el('payout-requests').replaceChildren(...requests.map(request => {
      const row = document.createElement('li');
      row.className = 'topup-row';
      const detail = document.createElement('div');
      const heading = document.createElement('strong');
      const card = document.createElement('small');
      const source = request.login.startsWith('tg:') ? ' · ' + request.amount / 100 + ' ⭐' : '';
      heading.textContent = request.login + source + ' · ' + money(request.payout);
      card.textContent = request.card.match(/.{4}/g).join(' ');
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
          if (decision === 'paid' && !window.confirm('Kartaga pul o‘tkazilganini tasdiqlaysizmi?')) return;
          try {
            await balanceApi('payout-decision', {id: request.id, decision});
            await loadPayouts();
          } catch (error) { handleError(status, error); }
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
