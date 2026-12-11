import {balanceApi, el, levelFor, money, note, priceLabel, requestId, responseError, shortDate, whileBusy} from './account-client.js?v=1';

const views = {home: el('catalog'), cefr: el('cefr-view'), profile: el('profile-view'), referral: el('referral-view'), topup: el('topup-view')};
const titles = {home: 'catalog-title', cefr: 'cefr-title', profile: 'profile-title', referral: 'referral-title', topup: 'topup-title'};
const telegramApp = window.Telegram?.WebApp;
const inTelegram = Boolean(telegramApp?.initData);
const params = new URLSearchParams(location.search);
const invite = params.get('invite');
const webReferral = params.get('ref');
const dialog = el('wallet-dialog');
const authForm = el('auth-form');
const password = el('login-password');
const topupForm = el('topup-form');
const statusFor = {pending: 'Tekshiruvda', approved: 'Tasdiqlangan', rejected: 'Rad etilgan'};
let account;
let initialized = false;
let registering = false;
let wallet;
let topupDraft;
let pendingTopupAmount;
let lastEntryMode;

function route(focus = false) {
  const hash = location.hash.slice(1);
  const requested = params.get('view') === 'topup' && (!hash || hash.startsWith('tgWebApp'))
    ? 'topup' : hash;
  el('legacy-auth').hidden = inTelegram;
  el('telegram-launch').hidden = inTelegram;
  const target = requested === 'ielts' ? 'cefr' : requested === 'referral' && (!account || account.role === 'admin') ? 'home' : requested;
  const segment = Object.hasOwn(views, target) ? target : 'home';
  el('app-boot').hidden = initialized;
  el('auth-view').hidden = !initialized || Boolean(account) || segment === 'topup';
  el('site-nav').hidden = el('mobile-nav').hidden = !account;
  for (const link of el('mobile-nav').querySelectorAll('a')) {
    if (link.hash === '#' + segment) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  renderPrice();
  if (segment === 'referral') loadReferral();
  for (const [key, view] of Object.entries(views)) {
    view.hidden = !initialized || segment !== key || (!account && key !== 'topup');
  }
  if (segment === 'topup') prepareTopupEntry();
  else {
    el('payment-panel').hidden = true;
    el('topup-entry').hidden = false;
  }
  if (focus && initialized) {
    el(account || segment === 'topup' ? titles[segment] : 'auth-title').focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
}

function renderPrice() {
  if (!account) return;
  el('calculate-price').textContent = showPrice(examPrice(location.hash === '#ielts' ? 'ielts' : 'cefr'));
  el('wallet-price').textContent = showPrice(examPrice('cefr'));
  el('wallet-ielts-price').textContent = showPrice(examPrice('ielts'));
}

function setAccount(next) {
  account = next;
  if (!account) return;
  const initial = account.login[0].toUpperCase();
  el('mobile-avatar').textContent = el('nav-avatar').textContent = el('profile-avatar').textContent = initial;
  const label = account.telegram ? 'Telegram · ' + account.login.slice(3) : account.login;
  el('profile-login').textContent = label;
  el('profile-username').textContent = label;
  el('referral-profile').hidden = el('nav-referral').hidden = el('mobile-referral').hidden = account.role === 'admin';
  el('sign-out').hidden = Boolean(account.telegram);
  el('admin-link').hidden = account.role !== 'admin';
  el('password-form').hidden = account.role === 'admin' || account.telegram;
  updateBalance(account.balance);
  renderPrice();
}

function examPrice(exam) {
  return exam === 'ielts' && account.ieltsPrice !== undefined ? account.ieltsPrice : account.price;
}

const starFormatter = new Intl.NumberFormat('en', {maximumFractionDigits: 2});
function starsAmount(units) {
  return starFormatter.format(units / 100) + ' ⭐';
}
function walletAmount(units) {
  if (!account?.telegram || units === 0) return money(units);
  if (!account.starDisplayRate) return starsAmount(units);
  const equivalent = BigInt(units) * BigInt(account.starDisplayRate) / 100n;
  return '≈ ' + money(equivalent);
}
function showPrice(units) {
  if (units === null) return 'Sozlanmoqda';
  return account.telegram && units !== 0 ? walletAmount(units) : priceLabel(units);
}

export function checkout(exam) {
  return account && {login: account.login, expectedPrice: examPrice(exam)};
}

export function updateBalance(balance) {
  if (!account || !Number.isSafeInteger(balance)) return;
  account.balance = balance;
  const formatted = walletAmount(balance);
  el('balance-value').textContent = formatted;
  el('balance-open').title = account.telegram ? starsAmount(balance) : formatted;
  const detail = el('wallet-equivalent');
  detail.hidden = !account.telegram;
  detail.textContent = account.telegram ? starsAmount(balance) : '';
  document.querySelectorAll('[data-balance]').forEach(target => { target.textContent = formatted; });
}

export function sessionEnded() {
  if (dialog.open) dialog.close();
  el('payment-panel').hidden = true;
  el('telegram-wallet').hidden = el('transfer-section').hidden = true;
  setAccount(null);
  el('admin-link').hidden = true;
  el('password-form').reset();
  syncPasswordVisibility();
  topupForm.reset();
  wallet = null;
  topupDraft = undefined;
  window.dispatchEvent(new Event('freeget:session-ended'));
  route(true);
  note(el('auth-status'), 'Davom etish uchun hisobingizga kiring.');
}

export async function syncAccount() {
  const payload = await balanceApi('me');
  setAccount(payload.account);
  if (!account && initialized) sessionEnded();
  return account;
}

async function initialize() {
  el('boot-progress').hidden = false;
  el('boot-retry').hidden = true;
  el('boot-text').textContent = 'Yuklanmoqda…';
  try {
    if (inTelegram) {
      telegramApp.ready();
      telegramApp.expand();
      const existing = (await balanceApi('me')).account;
      const signedUser = telegramApp.initDataUnsafe?.user?.id;
      if (existing?.telegram && existing.login === 'tg:' + signedUser) setAccount(existing);
      else setAccount((await balanceApi('telegram', {initData: telegramApp.initData, invite})).account);
    } else {
      await syncAccount();
      if (webReferral && !account) {
        el('legacy-auth').open = true;
        authMode(true);
      }
    }
    initialized = true;
    route();
  } catch (error) {
    el('boot-progress').hidden = true;
    el('boot-text').textContent = error.message;
    el('boot-retry').hidden = false;
  }
}

function reveal(show) {
  password.type = show ? 'text' : 'password';
  el('reveal-password').setAttribute('aria-pressed', String(show));
  el('reveal-password').setAttribute('aria-label', show ? 'Parolni yashirish' : 'Parolni ko‘rsatish');
}

el('reveal-password').addEventListener('click', () => reveal(password.type === 'password'));
function authMode(register) {
  registering = register;
  el('auth-title').textContent = registering ? 'Hisob yaratish' : 'Hisobga kirish';
  el('auth-action').textContent = registering ? 'Hisob yaratish' : 'Kirish';
  el('auth-question').textContent = registering ? 'Hisobingiz bormi?' : 'Hisobingiz yo‘qmi?';
  el('auth-toggle').textContent = registering ? 'Kirish' : 'Hisob yaratish';
  el('password-hint').hidden = !registering;
  password.minLength = registering ? 15 : 1;
  password.maxLength = registering ? 128 : 160;
  password.autocomplete = registering ? 'new-password' : 'current-password';
  note(el('auth-status'), '');
}

el('auth-toggle').addEventListener('click', () => {
  authMode(!registering);
  el('login-name').focus();
});

authForm.addEventListener('submit', event => {
  event.preventDefault();
  whileBusy(event.submitter, async () => {
    note(el('auth-status'), registering ? 'Hisob yaratilmoqda…' : 'Kirish tekshirilmoqda…');
    const fields = Object.fromEntries(new FormData(authForm));
    if (registering && webReferral) fields.referral = webReferral;
    el('auth-toggle').disabled = true;
    try {
      const result = await balanceApi(registering ? 'register' : 'login', fields);
      authForm.reset();
      reveal(false);
      authMode(false);
      setAccount(result.account);
      if (location.hash === '#topup-login') {
        location.replace('#topup');
      } else {
        route(true);
      }
    } catch (error) {
      note(el('auth-status'), error.message, true);
    } finally {
      el('auth-toggle').disabled = false;
    }
  });
});

el('sign-out').addEventListener('click', event => whileBusy(event.currentTarget, async () => {
  try {
    await balanceApi('logout', {});
    location.replace('/');
  } catch (error) { note(el('profile-status'), error.message, true); }
}));

const passwordFields = ['current-password', 'new-password', 'confirm-password'];
const showPasswords = el('show-profile-passwords');
function syncPasswordVisibility() {
  for (const id of passwordFields) el(id).type = showPasswords.checked ? 'text' : 'password';
}
showPasswords.addEventListener('change', syncPasswordVisibility);

el('password-form').addEventListener('submit', event => {
  event.preventDefault();
  const form = event.currentTarget;
  whileBusy(event.submitter, async () => {
    if (el('new-password').value !== el('confirm-password').value) {
      note(el('password-status'), 'Yangi parollar mos kelmadi.', true);
      el('confirm-password').focus();
      return;
    }
    note(el('password-status'), 'Saqlanmoqda…');
    try {
      const result = await balanceApi('password', Object.fromEntries(new FormData(form)));
      setAccount(result.account);
      form.reset();
      syncPasswordVisibility();
      note(el('password-status'), 'Parol yangilandi.');
    } catch (error) {
      if (error.status === 401) return sessionEnded();
      note(el('password-status'), error.message, true);
    }
  });
});

function showActivity(entries) {
  el('wallet-activity').hidden = false;
  el('activity-empty').hidden = entries.length > 0;
  el('activity-list').replaceChildren(...entries.map(entry => {
    const item = document.createElement('li');
    const detail = document.createElement('div');
    const type = document.createElement('b');
    const date = document.createElement('span');
    const amount = document.createElement('strong');
    type.textContent = {pdf: 'Namuna PDF', credit: 'Balans to‘ldirildi', topup: 'Karta o‘tkazmasi', 'star-topup': 'Stars to‘lovi', referral: 'Referral bonusi'}[entry.kind];
    date.textContent = shortDate(entry.at) + (entry.status ? ' · ' + statusFor[entry.status] : '');
    amount.textContent = entry.kind === 'pdf' && entry.amount === 0 ? 'Bepul' : walletAmount(entry.amount);
    detail.append(type, date);
    item.append(detail, amount);
    return item;
  }));
}

function showWallet(data) {
  if (!account) return;
  wallet = data;
  account.starDisplayRate = data.starDisplayRate;
  updateBalance(data.balance);
  account.price = data.price;
  account.ieltsPrice = data.ieltsPrice;
  renderPrice();
  el('transfer-section').hidden = !data.card;
  el('transfer-unavailable').hidden = data.telegram || Boolean(data.card);
  el('telegram-wallet').hidden = !data.telegram;
  if (data.telegram) showTelegramWallet(data);
  el('card-recipient').textContent = data.recipient;
  el('card-number').textContent = data.card.match(/.{4}/g)?.join(' ') || '';
  showActivity(data.activity);
}

async function loadWallet() {
  const login = account?.login;
  const data = await balanceApi('wallet');
  if (account?.login !== login) return;
  showWallet(data);
  note(el('wallet-load'), '');
}

export async function openWallet() {
  if (!account || dialog.open) return;
  dialog.showModal();
  note(el('balance-status'), 'Balans yangilanmoqda…');
  try {
    await loadWallet();
    note(el('balance-status'), '');
  } catch (error) {
    if (error.status === 401) return sessionEnded();
    note(el('balance-status'), error.message, true);
  }
}

async function openPayment(amount) {
  const panel = el('payment-panel');
  panel.hidden = false;
  el('topup-entry').hidden = true;
  panel.focus({preventScroll: true});
  el('payment-retry').hidden = true;
  note(el('wallet-load'), 'To‘lov ma’lumotlari yuklanmoqda…');
  try {
    await loadWallet();
    if (!account || views.topup.hidden) return;
    const input = el(account.telegram ? 'star-amount' : 'topup-amount');
    if (!account.telegram) input.value = String(amount);
    input.dispatchEvent(new Event('input', {bubbles: true}));
    el('edit-payment').hidden = Boolean(account.telegram);
  } catch (error) {
    if (error.status === 401) return sessionEnded();
    note(el('wallet-load'), error.message, true);
    el('payment-retry').hidden = false;
  }
}
el('payment-retry').addEventListener('click', () => openPayment(account?.telegram ? el('star-amount').valueAsNumber : entryAmount.valueAsNumber));
el('wallet-to-topup').addEventListener('click', () => dialog.close());

for (const id of ['balance-open', 'add-balance']) el(id).addEventListener('click', openWallet);
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
const entryAmount = el('entry-amount');
const entryOptions = [...document.querySelectorAll('[data-entry-amount]')];

function prepareTopupEntry() {
  const stars = inTelegram || Boolean(account?.telegram);
  const mode = stars ? 'stars' : 'card';
  el('topup-intro').textContent = stars ? 'Telegram Stars orqali balansingizni to‘ldiring.'
    : 'Summani tanlang va karta o‘tkazmasi uchun chekni yuboring.';
  el('entry-amount-label').textContent = stars ? 'Summa, ⭐' : 'Summa, so‘m';
  el('topup-balance-card').hidden = !account;
  el('topup-entry-help').textContent = account ? '' : stars
    ? 'Davom etish uchun ilovani Telegram botdan qayta oching.'
    : 'Balansga to‘g‘ri yozilishi uchun chek yuborishda hisobga kiriladi.';
  el('topup-entry-action').disabled = !account && stars;
  el('topup-entry-action').textContent = account ? 'To‘ldirishni davom ettirish →' : 'Hisobga kirib davom etish →';
  if (lastEntryMode !== mode) {
    lastEntryMode = mode;
    entryAmount.max = stars ? '1000' : '1000000000';
    const linked = Number(params.get('amount'));
    entryAmount.value = !stars && Number.isSafeInteger(linked) && linked >= 1 && linked <= 1000000000
      ? String(linked) : stars ? '50' : '10000';
    const presets = stars ? [25, 50, 100] : [10000, 25000, 50000];
    for (const [index, button] of entryOptions.entries()) {
      button.dataset.entryAmount = String(presets[index]);
      button.textContent = stars ? presets[index] + ' ⭐' : money(presets[index]);
    }
  }
  if (pendingTopupAmount !== undefined) {
    entryAmount.value = String(pendingTopupAmount);
    if (account) {
      const amount = pendingTopupAmount;
      pendingTopupAmount = undefined;
      openPayment(amount);
    }
  }
  if (account?.telegram && el('payment-panel').hidden) {
    el('star-amount').value = entryAmount.value;
    el('telegram-wallet').hidden = false;
    el('star-form').hidden = false;
    el('star-submit').disabled = true;
    updateStarEstimate();
    openPayment(Number(entryAmount.value));
  }
  selectEntryAmount();
}
function selectEntryAmount() {
  for (const option of entryOptions) {
    option.setAttribute('aria-pressed', String(option.dataset.entryAmount === entryAmount.value));
  }
}
for (const option of entryOptions) option.addEventListener('click', () => {
  entryAmount.value = option.dataset.entryAmount;
  selectEntryAmount();
});
entryAmount.addEventListener('input', selectEntryAmount);
el('topup-entry').addEventListener('submit', event => {
  event.preventDefault();
  const amount = entryAmount.valueAsNumber;
  if (account) return openPayment(amount);
  pendingTopupAmount = amount;
  el('legacy-auth').open = true;
  location.hash = 'topup-login';
});

el('wallet-referral').addEventListener('click', () => dialog.close());
el('copy-card').addEventListener('click', async () => {
  if (!wallet?.card) return;
  try {
    await navigator.clipboard.writeText(wallet.card);
    note(el('topup-status'), 'Karta raqami nusxalandi.');
  } catch {
    note(el('topup-status'), 'Karta raqamini belgilab nusxalang.');
  }
});

const amounts = [...document.querySelectorAll('[data-amount]')];
function syncAmount() {
  for (const option of amounts) {
    option.setAttribute('aria-pressed', String(option.dataset.amount === el('topup-amount').value));
  }
}
el('topup-amount').addEventListener('input', syncAmount);
topupForm.addEventListener('reset', () => queueMicrotask(syncAmount));
for (const option of amounts) {
  option.addEventListener('click', () => {
    el('topup-amount').value = option.dataset.amount;
    syncAmount();
    el('topup-reference').focus();
  });
}

function readReceipt(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(new Error('Chek fayli ochilmadi.'));
    reader.readAsDataURL(file);
  });
}

topupForm.addEventListener('submit', event => {
  event.preventDefault();
  if (!wallet?.card) return;
  const card = wallet.card;
  const amount = el('topup-amount').valueAsNumber;
  const reference = el('topup-reference').value.trim();
  const file = el('topup-receipt').files[0];
  if (!file || file.size > 1_500_000) {
    note(el('topup-status'), '1,5 MB gacha chek rasmini tanlang.', true);
    return;
  }
  const key = JSON.stringify([card, amount, reference]);
  if (topupDraft?.key !== key || topupDraft.file !== file) topupDraft = {key, file, id: requestId()};
  const draft = topupDraft;
  whileBusy(event.submitter, async () => {
    note(el('topup-status'), 'Yuborilmoqda…');
    try {
      const receipt = await readReceipt(file);
      if (topupDraft !== draft) return;
      await balanceApi('topup', {id: draft.id, card, amount, reference, receipt});
      topupForm.reset();
      topupDraft = undefined;
      note(el('topup-status'), 'So‘rov yuborildi. Tasdiqlangach, summa balansda ko‘rinadi.');
      try { await loadWallet(); } catch (error) { note(el('wallet-load'), error.message, true); }
    } catch (error) {
      if (error.status === 401) return sessionEnded();
      note(el('topup-status'), error.message, true);
    }
  });
});

function showTelegramWallet(data) {
  const enabled = data.starPaymentStatus === 'ready';
  const labels = {
    token: 'Stars vaqtincha yopiq. Administrator bot tokenini yangilashi kerak.',
    support: 'Administrator to‘lov bo‘yicha yordam kontaktini kiritgach, Stars ochiladi.',
    price: 'Stars to‘lovi uchun narx hali belgilanmagan.',
  };
  el('stars-unavailable').textContent = labels[data.starPaymentStatus] || '';
  el('stars-unavailable').hidden = enabled;
  el('star-form').hidden = false;
  el('star-submit').disabled = !enabled;
  updateStarEstimate();
  el('star-check-status').hidden = !readPendingInvoice();
}

function updateStarEstimate() {
  const estimate = el('star-estimate');
  const stars = el('star-amount').valueAsNumber;
  const rate = account?.starDisplayRate;
  estimate.hidden = false;
  estimate.textContent = rate ? '1 ⭐ = ' + money(rate) : 'So‘mdagi kurs hali belgilanmagan.';
  if (rate && Number.isSafeInteger(stars) && stars >= 1 && stars <= 1000) {
    estimate.textContent += ' · Jami ≈ ' + money(stars * rate);
  }
}
el('edit-payment').addEventListener('click', () => {
  el('payment-panel').hidden = true;
  el('topup-entry').hidden = false;
  entryAmount.focus();
});
for (const button of document.querySelectorAll('[data-stars]')) {
  button.addEventListener('click', () => {
    el('star-amount').value = button.dataset.stars;
    updateStarEstimate();
  });
}
el('star-amount').addEventListener('input', updateStarEstimate);

function showReferral(data) {
  el('referral-url').value = data.referralLink;
  el('copy-referral').disabled = !data.referralLink;
  el('referral-total').textContent = walletAmount(data.bonus);
  el('payout-form').hidden = !data.payoutRate;
  el('payout-unavailable').hidden = Boolean(data.payoutRate);
  el('payout-unavailable').textContent = 'Bonus yechish kursi hali sozlanmagan.';
  el('payout-rate').hidden = !data.telegram;
  el('payout-rate').textContent = 'Yechish kursi · 1 ⭐ = ' + money(data.payoutRate);
  el('payout-amount-label').textContent = data.telegram ? 'Bonus summasi, ⭐' : 'Bonus summasi, so‘m';
  el('payout-amount').step = data.telegram ? '.01' : '1';
  el('payout-history').replaceChildren(...data.withdrawals.map(request => {
    const row = document.createElement('li');
    const state = {pending: 'Tekshiruvda', paid: 'To‘landi', rejected: 'Rad etildi'}[request.status];
    row.textContent = shortDate(request.at) + ' · ' + (data.telegram ? starsAmount(request.amount) : money(request.amount)) + ' · ' + state;
    return row;
  }));
}

async function loadReferral() {
  const status = el('referral-load');
  const login = account.login;
  note(status, 'Bonus va havola yuklanmoqda…');
  try {
    await loadWallet();
    if (account?.login !== login) return;
    showReferral(wallet);
    note(status, '');
  } catch (error) {
    if (account?.login === login) note(status, error.message, true);
  }
}

el('copy-referral').addEventListener('click', async () => {
  const input = el('referral-url');
  try {
    await navigator.clipboard.writeText(input.value);
    note(el('referral-copy-status'), 'Taklif havolasi nusxalandi.');
  } catch {
    input.select();
    note(el('referral-copy-status'), 'Tanlangan havolani nusxalang.');
  }
});

function readPendingInvoice() {
  try { return JSON.parse(sessionStorage.getItem('freeget-stars-' + account.login)); }
  catch { return null; }
}
function rememberInvoice(login, reference) {
  try {
    if (reference) sessionStorage.setItem('freeget-stars-' + login, JSON.stringify({reference, at:Date.now()}));
    else sessionStorage.removeItem('freeget-stars-' + login);
  } catch { /* In-app storage may be unavailable. */ }
}

async function checkStarPayment(login, reference) {
  const status = el('telegram-wallet-status');
  note(status, 'Telegram to‘lovini tasdiqlayapti…');
  for (const delay of [0, 900, 1500, 2300, 3500, 5000]) {
    if (delay) await new Promise(resolve => setTimeout(resolve, delay));
    if (account?.login !== login || views.topup.hidden) return;
    const params = new URLSearchParams({op: 'star-status', ref: reference});
    const response = await fetch('/api/account?' + params, {cache: 'no-store', signal: AbortSignal.timeout(8000)});
    if (!response.ok) throw await responseError(response);
    const receipt = await response.json();
    if (receipt.status === 'paid' || receipt.status === 'refunded') {
      const refunded = receipt.status === 'refunded';
      await loadWallet();
      rememberInvoice(login, null);
      el('star-check-status').hidden = true;
      note(status, refunded ? 'To‘lov qaytarilgan.' : 'To‘lov tasdiqlandi. Balans yangilandi.', refunded);
      return;
    }
  }
  note(status, 'Tasdiq kutilmoqda. Balansni shu yerda qayta tekshirishingiz mumkin.');
}

el('star-check-status').addEventListener('click', event => {
  const pending = readPendingInvoice();
  if (!pending) return;
  whileBusy(event.currentTarget, async () => {
    try { await checkStarPayment(account.login, pending.reference); }
    catch (error) { note(el('telegram-wallet-status'), error.message, true); }
  });
});

el('star-form').addEventListener('submit', event => {
  event.preventDefault();
  const status = el('telegram-wallet-status');
  const login = account.login;
  whileBusy(event.submitter, async () => {
    try {
      const pending = readPendingInvoice();
      if (pending && Date.now() - pending.at < 120000) return await checkStarPayment(login, pending.reference);
      const {invoice, reference} = await balanceApi('star-invoice', {stars: el('star-amount').valueAsNumber});
      if (!inTelegram || !telegramApp.isVersionAtLeast?.('6.1')) {
        window.location.assign(invoice);
        rememberInvoice(login, reference);
        return;
      }
      const result = await new Promise(resolve => telegramApp.openInvoice(invoice, resolve));
      if (result === 'paid' || result === 'pending') {
        rememberInvoice(login, reference);
        el('star-check-status').hidden = false;
        await checkStarPayment(login, reference);
      } else if (result === 'failed') {
        note(status, 'To‘lov amalga oshmadi.', true);
      }
    } catch (error) { note(status, error.message, true); }
  });
});

let payoutDraft;
el('payout-form').addEventListener('submit', event => {
  event.preventDefault();
  const status = el('payout-status');
  const units = Math.round(el('payout-amount').valueAsNumber * (account.telegram ? 100 : 1));
  const card = el('payout-card').value;
  const signature = JSON.stringify([units, card]);
  if (payoutDraft?.signature !== signature) payoutDraft = {signature, id: requestId()};
  whileBusy(event.submitter, async () => {
    try {
      await balanceApi('payout', {id: payoutDraft.id, units, card});
      payoutDraft = undefined;
      el('payout-form').reset();
      note(status, 'Yechish so‘rovi yuborildi.');
      await loadReferral();
    } catch (error) { note(status, error.message, true); }
  });
});

const slider = el('demo-score');
slider.addEventListener('input', () => {
  const level = levelFor(Number(slider.value));
  el('demo-result').value = slider.value + ' ball · ' + level;
  el('demo-result').dataset.level = level.length === 2 ? level : 'low';
});

let refreshingPrices = false;
async function refreshPrices() {
  if (!account?.telegram || document.hidden || refreshingPrices) return;
  const onExam = location.hash === '#cefr' || location.hash === '#ielts' || location.hash === '#topup';
  if (!dialog.open && !onExam) return;
  refreshingPrices = true;
  try {
    if (dialog.open || (!views.topup.hidden && !el('payment-panel').hidden)) await loadWallet();
    else await syncAccount();
  } catch (error) {
    if (error.status === 401 && account) sessionEnded();
  } finally {
    refreshingPrices = false;
  }
}
window.addEventListener('hashchange', () => {
  route(true);
  refreshPrices();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden || !account) return;
  if (account.telegram) {
    refreshPrices();
  } else {
    const refresh = dialog.open ? loadWallet() : syncAccount();
    refresh.catch(error => { if (error.status === 401) sessionEnded(); });
  }
});
if (inTelegram) window.setInterval(refreshPrices, 15000);
el('boot-retry').addEventListener('click', initialize);
initialize();

const month = new Intl.DateTimeFormat('en', {month: 'numeric', timeZone: 'Asia/Tashkent'}).format(new Date());
const snowToggle = el('snow-toggle');
const snowfall = el('snowfall');
if (month === '12' || month === '1') {
  const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
  let enabled = true;
  try { enabled = localStorage.getItem('freeget-snow') !== 'off'; } catch { /* Optional preference. */ }
  function showSnow() {
    snowToggle.hidden = preference.matches;
    snowfall.hidden = !enabled || preference.matches;
    snowToggle.setAttribute('aria-pressed', String(!snowfall.hidden));
    if (!snowfall.hidden && !snowfall.childElementCount) {
      for (let index = 0; index < 18; index += 1) {
        const flake = document.createElement('i');
        flake.style.setProperty('--left', (index * 47 % 100) + '%');
        flake.style.setProperty('--size', (3 + index % 5) + 'px');
        flake.style.setProperty('--duration', (9 + index % 7) + 's');
        flake.style.setProperty('--delay', (-index * 1.7) + 's');
        snowfall.append(flake);
      }
    }
  }
  document.body.classList.add('winter');
  preference.addEventListener('change', showSnow);
  snowToggle.addEventListener('click', () => {
    enabled = !enabled;
    try { localStorage.setItem('freeget-snow', enabled ? 'on' : 'off'); } catch { /* Optional preference. */ }
    showSnow();
  });
  showSnow();
}
