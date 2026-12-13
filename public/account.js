import {clearTransfer, openTransfer} from './transfers.js?v=access5';
import {balanceApi, el, levelFor, money, note, priceLabel, requestId, responseError, shortDate, whileBusy} from './account-client.js?v=access5';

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

const statusFor = {pending: 'Tekshiruvda', approved: 'Tasdiqlangan', rejected: 'Rad etilgan'};
let account;
let initialized = false;
let registering = false;
let wallet;




function route(focus = false) {
  const hash = location.hash.slice(1);
  const requested = params.get('view') === 'topup' && (!hash || hash.startsWith('tgWebApp'))
    ? 'topup' : hash;
  el('legacy-auth').hidden = inTelegram;
  el('card-link').hidden = Boolean(inTelegram || account?.telegram);
  if (inTelegram && initialized && !account) {
    el('boot-text').textContent = 'Seans tugadi. Telegram orqali qayta kiring.';
    el('boot-retry').hidden = false;

  }
  el('telegram-launch').hidden = inTelegram;
  const method = requested.startsWith('topup-') && Object.hasOwn(methods, requested.slice(6)) ? requested.slice(6) : '';
  const target = method ? 'topup' : requested === 'ielts' ? 'cefr' : requested === 'referral' && (!account || account.role === 'admin') ? 'home' : requested;
  const segment = Object.hasOwn(views, target) ? target : 'home';
  el('app-boot').hidden = initialized && !(inTelegram && !account);
  el('auth-view').hidden = inTelegram || !initialized || Boolean(account) || segment === 'topup';
  el('site-nav').hidden = !account;
  el('mobile-nav').hidden = !initialized || (!account && segment !== 'topup');
  el('mobile-referral').hidden = account?.role === 'admin';
  for (const link of el('mobile-nav').querySelectorAll('a')) {
    if (link.hash === '#' + segment) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  renderPrice();
  if (segment === 'referral') loadReferral();
  for (const [key, view] of Object.entries(views)) {
    view.hidden = !initialized || segment !== key || (!account && key !== 'topup');
  }
  if (segment === 'topup') renderMethods(method);
  else {
    el('payment-panel').hidden = true;

  }
  if (segment !== 'topup' && !account && !registering) {
    el('entry-hint').textContent = hash === 'card-login' ? 'Karta orqali to‘ldirish uchun hisobga kiring.' : 'Login va parolingizni kiriting.';
  }
  if (focus && initialized) {
    el(method ? 'method-title' : account || segment === 'topup' ? titles[segment] : 'auth-title').focus({preventScroll: true});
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
  if (account?.login !== next?.login) {
    clearTransfer();
    wallet = null;
    el('activity-list').replaceChildren();
    el('wallet-activity').hidden = true;
  }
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
  el('telegram-wallet').hidden = true;
  setAccount(null);
  el('admin-link').hidden = true;
  el('password-form').reset();
  syncPasswordVisibility();

  wallet = null;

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
  reveal(false);
  password.value = '';
  el('entry-hint').textContent = register ? 'Login tanlang va yangi parol yarating.' :
    (location.hash === '#card-login' ? 'Karta orqali to‘ldirish uchun hisobga kiring.' : 'Login va parolingizni kiriting.');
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
  const login = el('login-name');
  login.value = login.value.trim();
  if (!login.validity.valid || !password.value || (registering && password.value.length < 15)) {
    const wrongLogin = !login.validity.valid;
    note(el('auth-status'), wrongLogin ? 'Login uchun 3–32 ta lotin harfi, raqam yoki pastki chiziq kiriting.' :
      (registering ? 'Kamida 15 belgili parol tanlang.' : 'Parolni kiriting.'), true);
    (wrongLogin ? login : password).focus();
    return;
  }
  whileBusy(el('auth-submit'), async () => {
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
      if (location.hash === '#card-login') {
        location.replace('#topup-card');
      } else if (location.hash === '#topup-login') {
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
  if (data.telegram) showTelegramWallet(data);
  showActivity(data.activity);
}

async function loadWallet() {
  const login = account?.login;
  const data = await balanceApi('wallet');
  if (account?.login !== login) return;
  if (data.login && data.login !== login) {
    sessionEnded();
    location.reload();
    return;
  }
  showWallet(data);
  note(el('wallet-load'), '');
  return data;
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


const methods = {
  stars: ['Telegram Stars', 'Telegram’da summani tanlang va Stars bilan to‘lang.'],
  card: ['Bank kartasi', 'Rekvizitlar yuklanmoqda…'],
  admin: ['Admin bilan', 'Balans yoki to‘lov bo‘yicha savolingizni adminga yozing.'],
  ton: ['TON', 'TON orqali to‘lov hali ochilmagan. Hozircha hamyonga pul yubormang.'],
};

async function renderMethods(method) {
  const detail = el('method-detail');
  const back = el('method-back');
  el('method-list').hidden = Boolean(method);
  detail.hidden = !method;
  back.href = method ? '#topup' : '#home';
  back.textContent = method ? '← To‘ldirish usullari' : '← Bosh sahifa';
  el('topup-balance-card').hidden = !account;
  el('topup-intro').hidden = Boolean(method);
  el('payment-panel').hidden = true;
  const action = el('method-action');
  action.hidden = true;
  for (const id of ['transfer','transfer-status','transfer-tracker']) el(id).hidden = true;
  if (!method) {
    if (!inTelegram && !account?.telegram) {
      const hint = el('card-link').querySelector('small');
      try {
        const {cardReady} = await balanceApi('payment-support');
        hint.textContent = cardReady ? 'O‘tkazma va chek' : 'Hozircha yopiq';
      } catch { hint.textContent = 'O‘tkazma va chek'; }
    }
    return;
  }
  el('method-title').textContent = methods[method][0];
  el('method-icon').className = 'fg-icon fg-' + method;
  detail.className = 'glass theme-' + method;
  const message = el('method-message');
  message.textContent = methods[method][1];
  if (method === 'card') {
    el('transfer-status').hidden = false;
    return openTransfer(account, loadWallet, sessionEnded);
  }
  if (method === 'admin') {
    try {
      const {contact} = await balanceApi('payment-support');
      if (location.hash !== '#topup-admin') return;
      if (/^@[a-z][a-z0-9_]{4,31}$/i.test(contact) && contact.toLowerCase() !== '@admin') {
        action.href = 'https://t.me/' + contact.slice(1);
        action.textContent = contact + ' ga yozish';
        action.hidden = false;
      } else message.textContent = 'Adminning to‘lov bo‘yicha aloqa manzili hali kiritilmagan.';
    } catch (error) {
      if (location.hash === '#topup-admin') message.textContent = error.message;
    }
  }
  if (method !== 'stars') return;
  if (!account?.telegram) {
    action.href = 'https://t.me/srtificatchi_bot?start=stars';
    action.textContent = 'Telegram’da Stars bilan to‘lash';
    action.hidden = false;
    return;
  }
  message.textContent = '';
  el('payment-panel').hidden = el('telegram-wallet').hidden = el('star-form').hidden = false;
  el('star-submit').disabled = true;
  el('payment-retry').hidden = true;
  updateStarEstimate();
  try { await loadWallet(); }
  catch (error) {
    if (error.status === 401) return sessionEnded();
    note(el('wallet-load'), error.message, true);
    el('payment-retry').hidden = false;
  }
}
el('payment-retry').addEventListener('click', () => renderMethods('stars'));
el('wallet-to-topup').addEventListener('click', () => dialog.close());
for (const id of ['balance-open', 'add-balance']) el(id).addEventListener('click', openWallet);
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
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
  const onExam = location.hash === '#cefr' || location.hash === '#ielts' || location.hash.startsWith('#topup');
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
    const refresh = location.hash === '#topup-card' ? renderMethods('card') :
      dialog.open ? loadWallet() : syncAccount();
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

