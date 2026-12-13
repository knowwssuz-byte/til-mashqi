export const el = id => document.getElementById(id);
export const requestId = () => crypto.randomUUID();

const amounts = new Intl.NumberFormat('en-US', {maximumFractionDigits: 0});
const dates = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit',
  hourCycle: 'h23', timeZone: 'Asia/Tashkent',
});
export const money = value => amounts.format(value).replaceAll(',', '\u202f') + ' so‘m';
export const priceLabel = value => value === 0 ? 'Bepul' : money(value);
export const shortDate = value => dates.format(new Date(value)).replace('/', '.').replace(',', ' ·');
export const levelFor = value => value >= 65 ? 'C1' : value >= 51 ? 'B2' : value >= 38 ? 'B1' : 'B1 dan quyi';

export function note(target, message, error = false) {
  target.textContent = message;
  target.classList.toggle('bad', error);
}

export async function responseError(response) {
  let issue;
  try { issue = await response.json(); } catch { /* Use a general message. */ }
  const error = new Error(issue?.error || 'Aloqa uzildi. Qayta urinib ko‘ring.');
  error.status = response.status;
  error.code = issue?.code;
  return error;
}

export async function balanceApi(op, payload) {
  const options = {cache: 'no-store', signal: AbortSignal.timeout(30000)};
  if (payload !== undefined) {
    options.method = 'POST';
    options.headers = {'Content-Type': 'application/json', 'X-Freeget-Request': '1'};
    options.body = JSON.stringify(payload);
  }
  let response;
  try { response = await fetch('/api/account?op=' + encodeURIComponent(op), options); }
  catch { throw new Error('Aloqa uzildi. Internetni tekshirib, qayta urinib ko‘ring.'); }
  if (!response.ok) throw await responseError(response);
  return response.json();
}

export async function whileBusy(button, run) {
  if (button.disabled) return;
  button.disabled = true;
  try { await run(); } finally { button.disabled = false; }
}
