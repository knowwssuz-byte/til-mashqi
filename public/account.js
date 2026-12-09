import {balanceApi, el, levelFor, money, note, priceLabel, requestId, shortDate, whileBusy} from './account-client.js?v=1';

const views = {home: el('catalog'), cefr: el('cefr-view'), profile: el('profile-view')};
const titles = {home: 'catalog-title', cefr: 'cefr-title', profile: 'profile-title'};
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

function route(focus = false) {
  const requested = location.hash.slice(1);
  const target = requested === 'ielts' ? 'cefr' : requested;
  const segment = Object.hasOwn(views, target) ? target : 'home';
  el('app-boot').hidden = initialized;
  el('auth-view').hidden = !initialized || Boolean(account);
  el('site-nav').hidden = !account;
  for (const [key, view] of Object.entries(views)) view.hidden = !account || segment !== key;
  if (focus && initialized) {
    el(account ? titles[segment] : 'auth-title').focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
}

function renderPrice() {
  if (!account) return;
  const price = priceLabel(account.price);
  el('calculate-price').textContent = price;
  el('wallet-price').textContent = price;
}

function setAccount(next) {
  account = next;
  if (!account) return;
  const initial = account.login[0].toUpperCase();
  el('nav-avatar').textContent = el('profile-avatar').textContent = initial;
  el('profile-login').textContent = '@' + account.login;
  el('profile-username').textContent = account.login;
  el('admin-link').hidden = account.role !== 'admin';
  el('password-form').hidden = account.role === 'admin';
  updateBalance(account.balance);
  renderPrice();
}

export function checkout() {
  return account && {login: account.login, expectedPrice: account.price};
}

export function updateBalance(balance) {
  if (!account || !Number.isSafeInteger(balance) || balance < 0) return;
  account.balance = balance;
  const formatted = money(balance);
  el('balance-value').textContent = formatted;
  el('balance-open').title = formatted;
  document.querySelectorAll('[data-balance]').forEach(target => { target.textContent = formatted; });
}

export function sessionEnded() {
  if (dialog.open) dialog.close();
  setAccount(null);
  el('admin-link').hidden = true;
  el('password-form').reset();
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
  el('boot-retry').hidden = true;
  el('boot-text').textContent = 'Yuklanmoqda…';
  try {
    await syncAccount();
    initialized = true;
    route();
  } catch (error) {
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
    el('auth-toggle').disabled = true;
    try {
      const result = await balanceApi(registering ? 'register' : 'login', fields);
      authForm.reset();
      reveal(false);
      authMode(false);
      setAccount(result.account);
      route(true);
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

el('password-form').addEventListener('submit', event => {
  event.preventDefault();
  const form = event.currentTarget;
  whileBusy(event.submitter, async () => {
    note(el('password-status'), 'Saqlanmoqda…');
    try {
      const result = await balanceApi('password', Object.fromEntries(new FormData(form)));
      setAccount(result.account);
      form.reset();
      note(el('password-status'), 'Parol yangilandi.');
    } catch (error) {
      if (error.status === 401) return sessionEnded();
      note(el('password-status'), error.message, true);
    }
  });
});

function showActivity(entries) {
  el('wallet-activity').hidden = !entries.length;
  el('activity-list').replaceChildren(...entries.map(entry => {
    const item = document.createElement('li');
    const detail = document.createElement('div');
    const type = document.createElement('b');
    const date = document.createElement('span');
    const amount = document.createElement('strong');
    type.textContent = {pdf: 'Namuna PDF', credit: 'Balans to‘ldirildi', topup: 'Karta o‘tkazmasi'}[entry.kind];
    date.textContent = shortDate(entry.at) + (entry.status ? ' · ' + statusFor[entry.status] : '');
    amount.textContent = entry.kind === 'pdf' && entry.amount === 0 ? 'Bepul' : money(entry.amount);
    detail.append(type, date);
    item.append(detail, amount);
    return item;
  }));
}

function showWallet(data) {
  if (!account) return;
  wallet = data;
  updateBalance(data.balance);
  account.price = data.price;
  renderPrice();
  el('transfer-section').hidden = !data.card;
  el('transfer-unavailable').hidden = Boolean(data.card);
  el('card-recipient').textContent = data.recipient;
  el('card-number').textContent = data.card.match(/.{4}/g)?.join(' ') || '';
  showActivity(data.activity);
}

async function loadWallet() {
  showWallet(await balanceApi('wallet'));
  note(el('wallet-load'), '');
}

export async function openWallet() {
  if (!account || dialog.open) return;
  note(el('wallet-load'), 'Balans yangilanmoqda…');
  note(el('topup-status'), '');
  el('transfer-section').hidden = el('transfer-unavailable').hidden = el('wallet-activity').hidden = true;
  dialog.showModal();
  try { await loadWallet(); } catch (error) {
    if (error.status === 401) return sessionEnded();
    note(el('wallet-load'), error.message, true);
  }
}

for (const id of ['balance-open', 'profile-wallet', 'add-balance']) el(id).addEventListener('click', openWallet);
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
el('copy-card').addEventListener('click', async () => {
  if (!wallet?.card) return;
  try {
    await navigator.clipboard.writeText(wallet.card);
    note(el('topup-status'), 'Karta raqami nusxalandi.');
  } catch {
    note(el('topup-status'), 'Karta raqamini belgilab nusxalang.');
  }
});

for (const option of document.querySelectorAll('[data-amount]')) {
  option.addEventListener('click', () => {
    el('topup-amount').value = option.dataset.amount;
    el('topup-reference').focus();
  });
}

topupForm.addEventListener('submit', event => {
  event.preventDefault();
  if (!wallet?.card) return;
  const amount = el('topup-amount').valueAsNumber;
  const reference = el('topup-reference').value.trim();
  const key = JSON.stringify([wallet.card, amount, reference]);
  if (topupDraft?.key !== key) topupDraft = {key, id: requestId()};
  whileBusy(event.submitter, async () => {
    note(el('topup-status'), 'Yuborilmoqda…');
    try {
      await balanceApi('topup', {id: topupDraft.id, card: wallet.card, amount, reference});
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

const slider = el('demo-score');
slider.addEventListener('input', () => {
  const level = levelFor(Number(slider.value));
  el('demo-result').value = slider.value + ' ball · ' + level;
  el('demo-result').dataset.level = level.length === 2 ? level : 'low';
});

window.addEventListener('hashchange', () => route(true));
document.addEventListener('visibilitychange', () => {
  if (document.hidden || !account) return;
  const refresh = dialog.open ? loadWallet() : syncAccount();
  refresh.catch(error => { if (error.status === 401) sessionEnded(); });
});
el('boot-retry').addEventListener('click', initialize);
initialize();
