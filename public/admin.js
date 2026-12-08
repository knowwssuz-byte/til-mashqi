'use strict';
const el = id => document.getElementById(id);
const count = new Intl.NumberFormat('uz-UZ');
const months = ['yanvar','fevral','mart','aprel','may','iyun','iyul','avgust','sentabr','oktabr','noyabr','dekabr'];
function formatDay(date) {
  const [, month, day] = date.slice(0,10).split('-');
  return `${Number(day)}-${months[Number(month)-1]}`;
}
function formatTime(timestamp) {
  const parts = new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Tashkent', year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false}).formatToParts(new Date(timestamp));
  const {day,month,year,hour,minute} = Object.fromEntries(parts.map(p=>[p.type,p.value]));
  return `${Number(day)}-${months[Number(month)-1]} ${year}, ${hour}:${minute}`;
}
let current = null;
let period = 7;
let statsRequest = 0;
let settingsRequest = 0;
let settings = null;
let selectedPreview = null;
let fileRequest = 0;
let uploading = false;
function note(id, message = '', error = false) {
  el(id).textContent = message;
  el(id).classList.toggle('bad', error);
}
function showLogin(message) {
  ++statsRequest;
  ++payRequest;
  ++settingsRequest;
  settings = null;
  for (const id of ['admin-id-form','rate-form','test-card-form']) el(id).reset();
  el('admin-current').textContent = '';
  el('test-card-form').hidden = el('revoke-admin').hidden = true;
  receiptsCache = [];
  el('receipts').replaceChildren();
  el('tickets').replaceChildren();
  clearWalletView();
  el('wallet-form').reset();
  note('wallet-status');
  current = null;
  resetFile(true);
  el('boot').hidden = el('dashboard').hidden = el('logout').hidden = true;
  el('login').hidden = false;
  note('login-msg', message || '', Boolean(message));
}
async function api(op, options = {}, params = {}) {
  const query = new URLSearchParams({op, ...params});
  const response = await fetch(`/api/manage?${query}`, {credentials:'same-origin', cache:'no-store', signal:globalThis.AbortSignal?.timeout?.(85000), ...options,
    headers:{...(options.method === 'POST' ? {'X-Admin-Request':'1'} : {}), ...options.headers}});
  if (!response.ok) {
    let message = 'Aloqa uzildi. Qayta urinib ko‘ring.';
    try { message = (await response.json()).error || message; } catch { /* Generic transport error. */ }
    if (response.status === 401 && op !== 'login') showLogin(op === 'session' && el('dashboard').hidden ? '' : 'Sessiya tugadi. Qayta kiring.');
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  return response;
}
function updateInfo(entry) {
  current = entry;
  el('current-name').textContent = entry.name;
  el('current-date').textContent = entry.updated ? `Yangilangan ${formatTime(entry.updated)}` : 'Boshlang‘ich namuna';
  if (!el('sample-panel').hidden) el('current-cover').src = `/namuna.webp?r=${encodeURIComponent(entry.revision)}`;
}
async function openPanel(checkSession = true) {
  if (checkSession) await api('session');
  el('boot').hidden = el('login').hidden = true;
  el('dashboard').hidden = el('logout').hidden = false;
  showTab(({'#namuna':'sample','#tolovlar':'payments','#sozlamalar':'settings'})[location.hash] || 'stats');
}
function showTab(tab) {
  for (const name of ['stats','payments','sample','settings']) {
    const active = name === tab;
    el(`${name}-panel`).hidden = !active;
    el(`tab-${name}`).setAttribute('aria-pressed', String(active));
  }
  history.replaceState(null,'',({stats:'#statistika',sample:'#namuna',payments:'#tolovlar',settings:'#sozlamalar'})[tab]);
  if (tab === 'stats') loadStats();
  else if (tab === 'payments') loadPayments();
  else if (tab === 'settings') loadSettings();
  else if (current) updateInfo(current);
  else loadSampleInfo();
}
async function loadSampleInfo() {
  note('sample-msg', 'Namuna yuklanmoqda…');
  try {
    const entry = await (await api('info')).json();
    if (!el('dashboard').hidden) updateInfo(entry);
    note('sample-msg');
  } catch (error) {
    note('sample-msg', error.message, true);
  }
}
el('tab-settings').onclick = () => showTab('settings');
el('tab-stats').onclick = () => showTab('stats');
el('tab-payments').onclick = () => showTab('payments');
el('tab-sample').onclick = () => showTab('sample');
el('login-form').onsubmit = async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button');
  button.disabled = true;
  note('login-msg','Kirilmoqda…');
  try {
    await api('login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:el('password').value})});
    el('password').value = '';
    await openPanel(false);
  } catch (err) { note('login-msg',err.message,true); }
  finally { button.disabled = false; }
};
el('logout').onclick = async () => {
  try { await api('logout',{method:'POST'}); showLogin(); }
  catch (err) { note(el('sample-panel').hidden ? 'stats-msg' : 'sample-msg',err.message,true); }
};
async function loadStats() {
  const ticket = ++statsRequest;
  const buttons = document.querySelectorAll('[data-period]');
  buttons.forEach(b => b.setAttribute('aria-pressed',String(Number(b.dataset.period) === period)));
  note('stats-msg','Statistika yuklanmoqda…');
  el('stats-panel').setAttribute('aria-busy','true');
  try {
    const data = await (await api('stats',{}, {days:String(period)})).json();
    if (ticket !== statsRequest) return;
    for (const key of ['users','active','pdfs','period_pdfs']) el(`m-${key}`).textContent = count.format(data[key]);
    const max = Math.max(1,...data.daily.map(d=>d.count));
    const chart = document.createDocumentFragment(), rows = document.createDocumentFragment();
    for (const day of data.daily) {
      const bar = document.createElement('i');
      bar.style.height = day.count ? `${day.count/max*100}%` : '0';
      bar.title = `${formatDay(day.date)} · ${count.format(day.count)} PDF`;
      chart.append(bar);
      const row = document.createElement('tr');
      row.insertCell().textContent = formatDay(day.date);
      row.insertCell().textContent = count.format(day.count);
      rows.append(row);
    }
    el('empty-chart').hidden = data.period_pdfs !== 0;
    el('chart').hidden = data.period_pdfs === 0;
    el('chart').replaceChildren(chart); el('days').replaceChildren(rows);
    el('chart-start').textContent = formatDay(data.daily[0].date);
    el('chart-end').textContent = formatDay(data.daily[data.daily.length-1].date);
    el('range').textContent = `Oxirgi ${period} kun`;
    note('stats-msg',`Yangilangan ${formatTime(data.at)}`);
  } catch (err) {
    if (ticket === statsRequest) {
      for (const key of ['users','active','pdfs','period_pdfs']) el(`m-${key}`).textContent = '—';
      el('empty-chart').hidden = true;
      for (const id of ['chart','days','range','chart-start','chart-end']) el(id).replaceChildren();
      note('stats-msg',err.message,true);
    }
  } finally { if (ticket === statsRequest) el('stats-panel').removeAttribute('aria-busy'); }
}
document.querySelectorAll('[data-period]').forEach(b=>b.onclick = () => {period=Number(b.dataset.period); loadStats();});
el('refresh').onclick = loadStats;
function mode() { return el('sample-form').elements.mode.value; }
function resetFile(clear) {
  ++fileRequest;
  if (selectedPreview) URL.revokeObjectURL(selectedPreview.url);
  selectedPreview = null;
  if (clear) el('upload').value = '';
  el('candidate').hidden = true; el('candidate-img').removeAttribute('src');
  el('publish').disabled = true;
  const file = el('upload').files[0];
  el('file-name').textContent = file ? file.name : 'Fayl tanlanmagan';
  const tooLarge = file && file.size > 4000000;
  el('preview').disabled = !file || tooLarge;
  note('sample-msg',tooLarge ? '4 MB gacha bo‘lgan faylni tanlang.' : '',Boolean(tooLarge));
}
el('upload').onchange = () => resetFile(false);
document.querySelectorAll('[name=mode]').forEach(r=>r.onchange = () => resetFile(false));
el('preview').onclick = async () => {
  const file = el('upload').files[0];
  if (!file || !current) return;
  resetFile(false);
  const ticket = fileRequest, requestedMode = mode(), revision = current.revision;
  el('preview').disabled = true;
  note('sample-msg','PDF ko‘rinishi tayyorlanmoqda…');
  try {
    const response = await api('preview',{method:'POST',headers:{'Content-Type':'application/pdf'},body:file},{mode:requestedMode});
    const blob = await response.blob();
    if (ticket !== fileRequest) return;
    selectedPreview = {url:URL.createObjectURL(blob),file,mode:requestedMode,revision};
    el('candidate-img').src = selectedPreview.url;
    el('candidate').hidden = false; el('publish').disabled = false;
    note('sample-msg','Ko‘rinish tayyor. Tasdiqlash uchun «Namunani saqlash»ni bosing.');
  } catch (err) { if (ticket === fileRequest) note('sample-msg',err.message,true); }
  finally { if (ticket === fileRequest) el('preview').disabled = false; }
};
el('sample-form').onsubmit = async event => {
  event.preventDefault();
  const chosen = selectedPreview;
  if (!chosen || uploading) return;
  uploading = true;
  const controls = [...el('sample-form').querySelectorAll('button,input')];
  controls.forEach(c=>c.disabled=true);
  note('sample-msg','Namuna saqlanmoqda…');
  let success = false;
  try {
    const response = await api('publish',{method:'POST',headers:{'Content-Type':'application/pdf','X-Revision':chosen.revision,
      'X-File-Name':encodeURIComponent(chosen.file.name)},body:chosen.file},{mode:chosen.mode});
    updateInfo(await response.json());
    success = true;
    resetFile(true);
    note('sample-msg',chosen.mode === 'blank' ? 'Saqlandi. Bot yangi sertifikatlarni shu shablonda to‘ldiradi.' : 'Saqlandi. Yangi namuna sayt va Telegram botda ko‘rinadi.');
  } catch (err) {
    if (err.status === 409) {
      try { updateInfo(await (await api('info')).json()); } catch { /* Leave the original conflict visible. */ }
      resetFile(false);
    }
    note('sample-msg',err.message,true);
  } finally {
    uploading = false;
    controls.forEach(c=>c.disabled=false);
    el('preview').disabled = !el('upload').files.length;
    el('publish').disabled = success || !selectedPreview;
  }
};
let payRequest = 0, receiptsCache = [], showPending = true;
const labels = {pending:'Tekshiruvda', unmatched:'Chek mos kelmadi', approving:'Balansga yozilmoqda',
  approved:'Tasdiqlandi', rejected:'Rad etildi', refunding:'Stars qaytarilmoqda', refunded:'Qaytarildi'};
const finished = new Set(['approved','refunded','rejected']);
function node(tag, text, style) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (style) item.className = style;
  return item;
}
async function postPayment(op, object) {
  return (await api(op,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(object)})).json();
}
function renderReceipts() {
  el('show-pending').setAttribute('aria-pressed',String(showPending));
  el('show-history').setAttribute('aria-pressed',String(!showPending));
  const rows = receiptsCache.filter(r=>finished.has(r.state)!==showPending);
  const root = el('receipts');
  root.replaceChildren();
  if (!rows.length) root.append(node('p',showPending?'Tekshiriladigan chek yo‘q.':'Hali yakunlangan chek yo‘q.','hint'));
  for (const r of rows) {
    const card = node('article',undefined,'plan-receipt');
    const title = node('div',undefined,'receipt-head');
    title.append(node('strong',(r.method==='card_test'?'Sinov kartasi':r.stars+' ⭐')+' · '+count.format(r.credit ?? 30000)+' so‘m'),node('span',labels[r.state] || r.state,'pay-state'));
    card.append(title,node('p','Telegram ID '+r.uid+' · '+formatTime(r.at),'hint'));
    const detail = node('details'), summary = node('summary','Telegram chek raqami');
    detail.append(summary,node('code',r.charge)); card.append(detail);
    if (r.method === 'card_test') {
      card.append(node('p','Chek rasmini botdagi Admin bo‘limidan oching.','hint'));
      root.append(card);
      continue;
    }
    const actions = node('div',undefined,'actions');
    for (const [action,label,valid] of [
      ['approve',r.state==='approving'?'Tasdiqni davom ettirish':'Tasdiqlash',['pending','approving']],
      ['refund',r.state==='refunding'?'Qaytarishni davom ettirish':'Starsni qaytarish',['pending','unmatched','refunding']]
    ]) {
      if (!valid.includes(r.state)) continue;
      const button=node('button',label,action==='approve'?'btn primary':'btn secondary');
      button.type='button'; actions.append(button);
      button.onclick=async()=>{
        const question=action==='approve' ? count.format(r.credit ?? 30000)+' so‘m balansga yozilsinmi?' : r.stars+' ⭐ Telegram hisobiga qaytarilsinmi?';
        if (!window.confirm('Telegram ID '+r.uid+' · '+question)) return;
        actions.querySelectorAll('button').forEach(b=>b.disabled=true);
        try { await postPayment('decision',{id:r.id,decision:action}); await loadPayments(); }
        catch(err){ note('pay-status',err.message,true); actions.querySelectorAll('button').forEach(b=>b.disabled=false); }
      };
    }
    card.append(actions); root.append(card);
  }
}
function renderTickets(tickets) {
  const root=el('tickets'); root.replaceChildren();
  if (!tickets.length) root.append(node('p','Hozircha murojaatlar yo‘q.','hint'));
  for (const t of tickets) {
    const card=node('article',undefined,'plan-receipt');
    card.append(node('strong','Telegram ID '+t.uid),node('p',formatTime(t.at),'hint'),node('p',t.question));
    if (t.status==='answered') card.append(node('p','Javob: '+t.answer,'hint'));
    else {
      const form=node('form'), input=node('textarea'), button=node('button','Javobni yuborish','btn secondary');
      input.required=true; input.maxLength=1000; input.setAttribute('aria-label','Admindan javob'); button.type='submit';
      form.append(input,button); card.append(form);
      form.onsubmit=async event=>{
        event.preventDefault(); button.disabled=true;
        try { await postPayment('reply',{uid:t.uid,at:t.at,message:input.value}); await loadPayments(); }
        catch(err){note('ticket-status',err.message,true);button.disabled=false;}
      };
    }
    root.append(card);
  }
}
async function loadPayments() {
  const ticket=++payRequest;
  note('pay-status','Cheklar yuklanmoqda…'); note('ticket-status');
  try {
    const [data,support]=await Promise.all([api('payments').then(r=>r.json()),api('tickets').then(r=>r.json())]);
    if(ticket!==payRequest) return;
    receiptsCache=data.receipts; renderReceipts(); renderTickets(support.tickets);
    note('pay-status');
  } catch(err){ if(ticket===payRequest) note('pay-status',err.message,true); }
}
el('show-pending').onclick=()=>{showPending=true;renderReceipts();};
el('show-history').onclick=()=>{showPending=false;renderReceipts();};
el('payments-refresh').onclick=loadPayments;
setInterval(()=>{
  if(document.visibilityState==='visible' && !el('payments-panel').hidden && !el('dashboard').hidden &&
     !el('payments-panel').contains(document.activeElement) &&
     ![...el('tickets').querySelectorAll('textarea')].some(input=>input.value))
    loadPayments();
},30000);
let walletUser = null;
let pendingCredit = null;
let walletBusy = false;
function clearWalletView() {
  walletUser = null;
  el('wallet-credit-fields').hidden = true;
  el('wallet-history').hidden = true;
  el('wallet-history').replaceChildren();
  el('wallet-balance').textContent = '';
}
el('wallet-id').addEventListener('input', clearWalletView);
el('wallet-form').onsubmit = async event => {
  event.preventDefault();
  if (walletBusy) return;
  const uid = el('wallet-id').value.trim();
  const credit = event.submitter?.id === 'wallet-credit';
  const fields = el('wallet-credit-fields');
  const amount = el('wallet-amount');
  const reason = el('wallet-reason');
  if (credit && (walletUser !== uid || !amount.reportValidity() || !reason.reportValidity() ||
      !amount.value || reason.value.trim().length < 3)) {
    note('wallet-status', 'Summani va sababni kiriting.', true);
    return;
  }
  let body = {uid};
  if (credit) {
    body = {uid, amount: amount.valueAsNumber, reason: reason.value.trim()};
    const signature = JSON.stringify(body);
    if (pendingCredit?.signature !== signature) {
      if (!window.confirm(uid + ' hisobiga ' + count.format(body.amount) + ' so‘m qo‘shilsinmi?')) return;
      pendingCredit = {signature, id: crypto.randomUUID()};
    }
    body.request_id = pendingCredit.id;
  } else {
    clearWalletView();
  }
  walletBusy = true;
  el('wallet-id').disabled = el('wallet-lookup').disabled = fields.disabled = true;
  note('wallet-status', credit ? 'Balans yangilanmoqda…' : 'Hisob tekshirilmoqda…');
  try {
    const response = await api(credit ? 'wallet-credit' : 'wallet-lookup', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
    });
    const data = await response.json();
    walletUser = data.uid;
    fields.hidden = false;
    el('wallet-balance').textContent = 'Balans · ' + count.format(data.balance) + ' so‘m';
    const history = el('wallet-history');
    history.replaceChildren(...data.credits.map(row =>
      node('li', '+' + count.format(row.amount) + ' so‘m · ' + row.reason + ' · ' + formatTime(row.at))));
    history.hidden = !data.credits.length;
    if (credit) {
      pendingCredit = null;
      amount.value = reason.value = '';
    }
    note('wallet-status', credit ? 'Balans yangilandi.' : '');
  } catch (error) {
    note('wallet-status', error.message, true);
  } finally {
    walletBusy = false;
    el('wallet-id').disabled = el('wallet-lookup').disabled = fields.disabled = false;
  }
};
const settingsFields = ['admin-controls','rate-controls','test-card-controls'];

function showAdminId(uid) {
  el('admin-id').value = uid || '';
  el('admin-current').textContent = uid ? 'Amaldagi ID · ' + uid : 'Hozircha admin tayinlanmagan.';
  el('revoke-admin').hidden = !uid;
}

async function loadSettings() {
  const request = ++settingsRequest;
  settings = null;
  settingsFields.forEach(id => { el(id).disabled = true; });
  el('settings-panel').setAttribute('aria-busy','true');
  note('settings-status','Sozlamalar yuklanmoqda…');
  for (const id of ['admin-id-status','rate-status','test-card-status']) note(id);
  try {
    const data = await (await api('settings')).json();
    if (request !== settingsRequest) return;
    settings = data;
    showAdminId(data.admin_id);
    el('stars-rate').value = data.stars || '';
    el('test-card-form').hidden = !data.test_server;
    el('test-card-number').value = data.test_card || '';
    settingsFields.forEach(id => { el(id).disabled = false; });
    note('settings-status');
  } catch (err) {
    if (request === settingsRequest) note('settings-status',err.message,true);
  } finally {
    if (request === settingsRequest) el('settings-panel').removeAttribute('aria-busy');
  }
}

async function saveSetting(fieldsetId, statusId, operation, body, saved) {
  const view = settings, fieldset = el(fieldsetId);
  if (!view || fieldset.disabled) return;
  fieldset.disabled = true;
  note(statusId,'Saqlanmoqda…');
  try {
    const result = await postPayment(operation,body);
    if (settings !== view) {
      if (!el('dashboard').hidden && !el('settings-panel').hidden) await loadSettings();
      return;
    }
    Object.assign(settings,result);
    note(statusId,saved(result));
  } catch (err) {
    if (settings !== view) return;
    if (err.status === 409) await loadSettings();
    note(statusId,err.message,true);
  } finally {
    if (settings === view) fieldset.disabled = false;
  }
}

function saveAdminId(uid) {
  if (!settings) return;
  return saveSetting('admin-controls','admin-id-status','telegram-admin',
    {admin_id:uid,previous_admin_id:settings.admin_id}, result => {
      showAdminId(result.admin_id);
      return result.admin_id ? 'Admin saqlandi.' : 'Admin vakolati olib tashlandi.';
    });
}
el('admin-id-form').onsubmit = event => {
  event.preventDefault();
  saveAdminId(el('admin-id').value.trim());
};
el('revoke-admin').onclick = () => {
  if (settings?.admin_id && window.confirm(settings.admin_id + ' raqamli hisobdan admin vakolati olinsinmi?')) saveAdminId(null);
};
el('rate-form').onsubmit = event => {
  event.preventDefault();
  if (settings) saveSetting('rate-controls','rate-status','rate',
    {stars:Number(el('stars-rate').value),previous_stars:settings.stars}, r => 'Saqlandi · ' + r.stars + ' ⭐.');
};
el('test-card-form').onsubmit = event => {
  event.preventDefault();
  if (settings?.test_server) saveSetting('test-card-controls','test-card-status','test-card',
    {number:el('test-card-number').value,previous_card:settings.test_card}, r => {
      el('test-card-number').value = r.test_card;
      return 'Sinov kartasi saqlandi.';
    });
};
el('settings-refresh').onclick = loadSettings;
openPanel().catch(err=>{if (err.status !== 401) showLogin(err.message);});
