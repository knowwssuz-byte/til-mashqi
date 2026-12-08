'use strict';
const el = id => document.getElementById(id);
let sample;
let candidate;
let busy = false;

function note(id, message, error = false) {
  el(id).textContent = message;
  el(id).classList.toggle('bad', error);
}

function resetCandidate() {
  if (candidate) URL.revokeObjectURL(candidate.url);
  candidate = undefined;
  el('publish').disabled = true;
  el('candidate').hidden = true;
  el('candidate').removeAttribute('src');
}

function showLogin() {
  resetCandidate();
  el('sample-form').reset();
  el('boot').hidden = el('dashboard').hidden = el('logout').hidden = true;
  el('login').hidden = false;
}

async function api(op, options = {}, params = {}) {
  const response = await fetch('/api/manage?' + new URLSearchParams({op, ...params}), {
    ...options, cache: 'no-store', signal: AbortSignal.timeout(25000),
    headers: {...options.headers, ...(options.method === 'POST' && {'X-Admin-Request': '1'})}
  });
  if (!response.ok) {
    if (response.status === 401 && op !== 'login') showLogin();
    let error;
    try { error = (await response.json()).error; } catch { /* Generic transport error. */ }
    throw new Error(error || 'Aloqa uzildi. Qayta urinib ko‘ring.');
  }
  return response;
}

function showSample(info) {
  sample = info;
  el('sample-name').textContent = info.name;
  el('cover').src = '/namuna.webp?r=' + encodeURIComponent(info.revision);
}

async function openPanel() {
  const info = await (await api('info')).json();
  el('boot').hidden = el('login').hidden = true;
  el('dashboard').hidden = el('logout').hidden = false;
  showSample(info);
}

el('login-form').onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    await api('login', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({password:el('password').value})});
    el('password').value = '';
    note('login-status', '');
    await openPanel();
  } catch (error) { note('login-status', error.message, true); }
  finally { button.disabled = false; }
};

el('logout').onclick = async () => {
  try { await api('logout', {method:'POST'}); showLogin(); }
  catch (error) { note('sample-status', error.message, true); }
};
el('sample').onchange = el('sample-mode').onchange = resetCandidate;

async function upload(op) {
  if (busy) return;
  const file = el('sample').files[0];
  const mode = el('sample-mode').value;
  if (!file || file.size > 4000000) return note('sample-status', '4 MB gacha PDF tanlang.', true);
  if (op === 'publish' && (candidate?.file !== file || candidate.mode !== mode)) return;
  busy = true;
  el('sample').disabled = el('sample-mode').disabled = el('preview').disabled = el('publish').disabled = true;
  note('sample-status', op === 'preview' ? 'PDF ochilmoqda…' : 'Namuna saqlanmoqda…');
  try {
    const response = await api(op, {method:'POST', body:file, headers:{
      'Content-Type':'application/pdf', 'X-Revision':sample.revision, 'X-File-Name':encodeURIComponent(file.name)
    }}, {mode});
    if (op === 'preview') {
      resetCandidate();
      candidate = {file,mode,url:URL.createObjectURL(await response.blob())};
      el('candidate').src = candidate.url;
      el('candidate').hidden = false;
      note('sample-status', 'Namuna tayyor. Tekshirib, e’lon qiling.');
    } else {
      showSample(await response.json());
      el('sample-form').reset();
      resetCandidate();
      note('sample-status', 'Yangi namuna e’lon qilindi.');
    }
  } catch (error) { note('sample-status', error.message, true); }
  finally {
    busy = false;
    el('sample').disabled = el('sample-mode').disabled = el('preview').disabled = false;
    el('publish').disabled = !candidate;
  }
}
el('sample-form').onsubmit = event => { event.preventDefault(); upload('preview'); };
el('publish').onclick = () => upload('publish');
openPanel().catch(error => {
  if (el('login').hidden) {
    showLogin();
    note('login-status', error.message, true);
  }
});
