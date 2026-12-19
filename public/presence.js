// One id per page. Only visible Freeget windows keep their account online.
let login = '', pageId, sequence = 0, timer, visible = false;

function signal(show) {
  if (!login || (!show && !visible)) return;
  visible = show;
  const body = JSON.stringify({login, tab:pageId, sequence:++sequence, visible});
  return fetch('/api/account?op=presence', {
    method:'POST', cache:'no-store', keepalive:!show, body,
    headers:{'Content-Type':'application/json', 'X-Freeget-Request':'1'},
    signal:AbortSignal.timeout(show ? 10000 : 3500)
  }).catch(() => {}); // A failed ping expires server-side and never blocks the app.
}

function watch() {
  clearInterval(timer);
  if (!login || document.hidden) return signal(false);
  signal(true);
  timer = setInterval(() => {
    if (!document.hidden && navigator.onLine) signal(true);
  }, 120000);
}

export function trackAccount(account) {
  const next = account && account.role !== 'admin' ? account.login : '';
  if (next === login) return;
  clearInterval(timer);
  const closing = signal(false);
  login = next;
  if (login) {
    pageId = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2,'0')).join('');
    sequence = 0;
    watch();
  }
  return closing;
}
document.addEventListener('visibilitychange', watch);
window.addEventListener('pageshow', watch);
window.addEventListener('online', watch);
window.addEventListener('pagehide', () => { clearInterval(timer); signal(false); });
