import {balanceApi, el, note} from './account-client.js?v=access5';

const clock = new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Tashkent', hourCycle:'h23',
  hour:'2-digit', minute:'2-digit', second:'2-digit'});
const date = new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Tashkent', day:'2-digit', month:'2-digit', year:'numeric'});

function element(tag, css, text) {
  const node = document.createElement(tag);
  node.className = css;
  node.textContent = text;
  return node;
}

function row({login, seen, online}) {
  const telegram = login.startsWith('tg:');
  const item = document.createElement('li');
  item.dataset.online = online;
  const profile = document.createElement('div');
  const time = seen ? seen * 1000 : null;
  const last = time ? date.format(time).replaceAll('/', '.') + ' · ' + clock.format(time) : 'Faollik qayd etilmagan';
  profile.append(element('strong', '', telegram ? 'ID ' + login.slice(3) : login),
    element('small', '', (telegram ? 'Telegram' : 'Sayt') + ' · ' + (online ? 'Hozir faol' : last)));
  item.append(element('span', 'user-avatar', telegram ? 'TG' : login.slice(0,2).toUpperCase()), profile,
    element('span', 'user-state', online ? 'Onlayn' : 'Oflayn'));
  return item;
}

export function initUsers() {
  const sync = el('live-sync'), refresh = el('users-refresh');
  const search = el('users-search'), state = el('users-state'), platform = el('users-platform');
  const active = () => location.hash === '#users' && !document.hidden;
  let directory = new Map(), limit = 30, timer, lastFull = 0, busy = false, lastSync = '';
  function draw() {
    const all = Array.from(directory.values());
    const count = all.filter(user => user.online).length;
    el('users-count').textContent = all.length;
    el('online-count').textContent = count;
    el('offline-count').textContent = all.length - count;
    const query = search.value.toLowerCase().trim();
    const matches = all.filter(user =>
      user.login.includes(query) &&
      (!state.value || user.online === (state.value === 'online')) &&
      (!platform.value || user.login.startsWith('tg:') === (platform.value === 'tg'))
    ).sort((a,b) => b.online - a.online || b.seen - a.seen || a.login.localeCompare(b.login));
    el('users-results').textContent = matches.length ?
      'Ko‘rsatilmoqda ' + Math.min(limit, matches.length) + ' / ' + matches.length + ' · Oxirgi faollik' :
      all.length ? 'Mos hisob topilmadi.' : 'Hali foydalanuvchilar yo‘q.';
    el('users-list').replaceChildren(...matches.slice(0, limit).map(row));
    el('users-more').hidden = limit >= matches.length;
  }
  async function poll() {
    clearTimeout(timer);
    if (!active() || busy) return;
    refresh.disabled = busy = true;
    const full = Date.now() - lastFull >= 60000;
    try {
      const data = await balanceApi(full ? 'users' : 'online');
      if (full) {
        directory = new Map(data.users.map(login => [login, {login, seen:0, online:false}]));
        lastFull = Date.now();
      }
      for (const user of directory.values()) user.online = false;
      for (const user of data.activity) directory.set(user.login, user);
      draw();
      lastSync = clock.format(data.time * 1000);
      note(sync, 'Yangilandi · ' + lastSync);
    } catch (error) {
      if ([401,403].includes(error.status)) return location.replace('/');
      lastFull = 0;
      note(sync, lastSync ? 'Aloqa uzildi. Oxirgi ma’lumot · ' + lastSync : error.message, true);
    } finally {
      refresh.disabled = busy = false;
      if (active()) timer = setTimeout(poll, 5000);
    }
  }
  function reload() { lastFull = 0; poll(); }
  for (const input of [search, state, platform]) input.oninput = () => { limit = 30; draw(); };
  el('users-more').onclick = () => { limit += 30; draw(); };
  refresh.onclick = reload;
  window.addEventListener('hashchange', reload);
  window.addEventListener('pageshow', reload);
  document.addEventListener('visibilitychange', reload);
  reload();
}
