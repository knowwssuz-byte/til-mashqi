import {balanceApi, el, money, note, requestId, shortDate, whileBusy} from './account-client.js?v=access5';

const form = el('transfer-form');
const image = el('transfer-image');
const status = el('transfer-status');
const preview = el('receipt-preview');
let owner, bank, draft, selection, generation = 0;
let refresh;

function clearImage() {
  if (preview.src) URL.revokeObjectURL(preview.src);
  preview.removeAttribute('src');
  preview.hidden = true;
  selection = undefined;
}

export function clearTransfer() {
  generation++;
  owner = bank = draft = refresh = undefined;
  form.reset();
  clearImage();
  el('transfer').hidden = el('transfer-tracker').hidden = true;
  el('bank-number').textContent = el('bank-recipient').textContent = '';
  note(status, '');
}

async function encodeReceipt(file) {
  if (!file || !['image/png','image/jpeg','image/webp'].includes(file.type) || file.size > 12 * 1024 * 1024)
    throw new Error('12 MB gacha JPG, PNG yoki WebP rasm tanlang.');
  const source = new Image();
  source.src = URL.createObjectURL(file);
  try {
    await source.decode();
    if (Math.min(source.width, source.height) < 20) throw new Error();
    const scale = Math.min(1, 1800 / source.width, 2200 / source.height);
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(source.width * scale);
    canvas.height = Math.round(source.height * scale);
    const context = canvas.getContext('2d');
    context.fillStyle = '#fff';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    for (const quality of [.91, .8, .65, .5]) {
      const encoded = canvas.toDataURL('image/jpeg', quality).split(',')[1];
      if (encoded && encoded.length <= 2000000) return encoded;
    }
  } catch {
    throw new Error('Chek ochilmadi. Boshqa rasm tanlang.');
  } finally { URL.revokeObjectURL(source.src); }
  throw new Error('Chek juda katta. Kichikroq rasm tanlang.');
}

image.addEventListener('change', async () => {
  clearImage();
  const file = image.files[0];
  if (!file) return;
  note(status, 'Chek tayyorlanmoqda…');
  try {
    const encoded = await encodeReceipt(file);
    if (file !== image.files[0]) return;
    selection = {file, encoded};
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    note(status, '');
  } catch (error) {
    if (file !== image.files[0]) return;
    image.value = '';
    note(status, error.message, true);
  }
});

for (const button of form.querySelectorAll('[data-sum]')) {
  button.onclick = () => { el('transfer-amount').value = button.dataset.sum; };
}
el('copy-bank').onclick = async () => {
  try {
    await navigator.clipboard.writeText(bank);
    note(status, 'Karta raqami nusxalandi.');
  } catch {
    const range = document.createRange();
    range.selectNodeContents(el('bank-number'));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    note(status, 'Belgilangan karta raqamini nusxalang.');
  }
};

export async function openTransfer(account, load, expired) {
  if (owner !== account?.login) clearTransfer();
  const key = ++generation;
  const message = el('method-message');
  const action = el('method-action');
  el('transfer').hidden = el('transfer-tracker').hidden = true;
  if (!account || account.telegram) {
    message.textContent = account ? 'Telegram hisobini Stars orqali to‘ldiring.' :
      'To‘lov qaysi hisobga tushishini aniqlash uchun avval saytga kiring.';
    action.href = account ? '#topup-stars' : '#card-login';
    action.textContent = account ? 'Telegram Stars' : 'Hisobga kirish';
    action.hidden = false;
    return;
  }
  owner = account.login;
  const active = () => key === generation && location.hash === '#topup-card';
  refresh = async (initial = false) => {
    try {
      const data = await load();
      if (!active() || !data) return;
      action.hidden = true;
      const last = data.lastTopup;
      el('transfer-tracker').hidden = !last;
      if (last) {
        el('transfer-state').textContent = {pending:'Chek tekshiruvda', approved:'Balans to‘ldirildi', rejected:'So‘rov rad etildi'}[last.status];
        el('transfer-last').textContent = [money(last.amount), last.reference, shortDate(last.at)].join(' · ');
      }
      const changed = bank && bank !== data.card;
      bank = data.card;
      el('transfer').hidden = !bank;
      if (!bank) {
        if (changed) { form.reset(); clearImage(); }
        message.textContent = 'Karta hozir faol emas. Pul o‘tkazmang. Rekvizitlar uchun adminga murojaat qiling.';
        action.href = account.role === 'admin' ? '/admin#settings-form' : '#topup-admin';
        action.textContent = account.role === 'admin' ? 'Kartani sozlash' : 'Admin bilan bog‘lanish';
        action.hidden = false;
        return;
      }
      el('bank-number').textContent = bank.match(/.{4}/g).join(' ');
      el('bank-recipient').textContent = data.recipient;
      message.textContent = 'Bank ilovasida ushbu kartaga pul o‘tkazing. Chekni yuboring. Admin tasdiqlagach, summa ' + owner + ' hisobiga tushadi.';
      if (changed) {
        form.reset();
        clearImage();
        note(status, 'Karta almashdi. Avvalgi kartaga pul yuborgan bo‘lsangiz, adminga yozing.', true);
      } else if (initial) note(status, '');
    } catch (error) {
      if (!active()) return;
      if (error.status === 401) return expired();
      note(status, error.message, true);
      if (initial) {
        message.textContent = 'Karta ma’lumotlarini yuklab bo‘lmadi.';
        el('transfer-tracker').hidden = false;
        el('transfer-state').textContent = el('transfer-last').textContent = '';
      }
    }
  };
  await refresh(true);
}

el('transfer-refresh').onclick = event => whileBusy(event.currentTarget, () => refresh?.(true));
form.onsubmit = event => {
  event.preventDefault();
  if (!bank || !owner || !selection || selection.file !== image.files[0]) {
    note(status, 'Chek rasmini tanlang va u ochilishini kuting.', true);
    return;
  }
  const fields = {login: owner, amount: el('transfer-amount').valueAsNumber, reference: el('transfer-ref').value.trim(), card: bank};
  const signature = JSON.stringify([owner, fields]);
  if (draft?.signature !== signature || draft.file !== selection.file)
    draft = {signature, file: selection.file, id: requestId()};
  const login = owner;
  whileBusy(el('send-transfer'), async () => {
    note(status, 'Chek yuborilmoqda…');
    const inputs = form.querySelectorAll('input, [data-sum]');
    inputs.forEach(input => input.disabled = true);
    try {
      const result = await balanceApi('topup', {...fields, id: draft.id, receipt: selection.encoded});
      if (owner !== login) return;
      form.reset();
      clearImage();
      draft = undefined;
      note(status, result.status === 'pending' ? 'Chek qabul qilindi. Admin tasdig‘ini kuting.' : 'So‘rov ko‘rib chiqilgan.');
      await refresh?.();
    } catch (error) {
      if (owner !== login) return;
      if (error.status === 401 || error.code === 'card-changed') await refresh?.();
      note(status, error.message, true);
    } finally { inputs.forEach(input => input.disabled = false); }
  });
};
