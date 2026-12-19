import {balanceApi, el, money, note, requestId, shortDate, whileBusy} from './account-client.js?v=live7';

export function referralPage(current, updateBalance, expired, showBonusRate) {
  const form = el('payout-form');
  const amount = el('payout-amount');
  const card = el('payout-card');
  const payout = el('ref-payout');
  const qr = el('ref-qr');
  const status = el('payout-status');
  const shareNote = el('referral-copy-status');
  const example = el('ref-example');
  const log = el('ref-log');
  let data, draft;
  let limit = 6, sequence = 0;
  const stars = units => Number((units / 100).toFixed(2)) + ' Stars';
  const display = units => data.telegram ? stars(units) : money(units);
  const units = () => Math.round(amount.valueAsNumber * (data.telegram ? 100 : 1));
  const maximum = () => Math.min(data.available, 100000000);
  const formattedCard = raw => raw.replace(/\D/g, '').slice(0, 16).match(/.{1,4}/g)?.join(' ') || '';

  function renderEstimate() {
    if (!data) return;
    const number = example.valueAsNumber;
    el('ref-estimate').textContent = example.validity.valid && Number.isInteger(number) ?
      display(data.telegram ? number * data.referralPercent : Math.floor(number * data.referralPercent / 100)) : '—';
  }

  function showNet() {
    if (!data) return;
    const value = units();
    const valid = amount.validity.valid && value > 0 && value <= maximum();
    const sum = data.telegram ? Math.floor(value * data.rate / 100) : value;
    el('ref-net').textContent = valid ? 'Kartaga tushadi · ' + money(sum) : '';
  }

  function renderLog() {
    if (!data) return;
    const filter = el('ref-filter').value;
    const rows = data.history.filter(row => filter === 'all' || row.kind === filter || row.status === filter);
    const states = {earned: 'Bonus olindi', cancelled: 'Bonus bekor qilindi', pending: 'Tekshiruvda', paid: 'To‘landi', rejected: 'Rad etildi'};
    log.replaceChildren(...rows.slice(0, limit).map(row => {
      const reward = row.kind === 'reward';
      const li = document.createElement('li');
      const icon = document.createElement('span');
      const detail = document.createElement('div');
      const title = document.createElement('strong');
      const when = document.createElement('small');
      const sum = document.createElement('b');
      li.dataset.state = row.status;
      icon.className = 'fg-icon ' + (reward ? 'fg-people' : 'fg-card');
      title.textContent = states[row.status] + (reward ? ' · ' + row.percent + '%' : '');
      when.textContent = shortDate(row.at) + (reward ? '' : ' · •••• ' + row.tail);
      sum.textContent = reward ? (row.status === 'earned' ? '+' : '') + display(row.amount) : money(row.payout);
      detail.append(title, when);
      li.append(icon, detail, sum);
      return li;
    }));
    el('ref-more').hidden = rows.length <= limit;
    el('ref-empty').textContent = rows.length ? '' : (data.history.length ?
      'Bu turdagi amallar topilmadi.' : 'Birinchi bonusingiz tushgach, u shu yerda ko‘rinadi.');
  }

  function render(next) {
    const initial = !data;
    data = next;
    const tg = data.telegram;
    updateBalance(data.balance);
    el('ref-body').hidden = false;
    const percent = data.referralPercent;
    showBonusRate(percent);
    el('ref-rate-tag').textContent = percent + '%';
    el('ref-rate-label').textContent = 'Sizga ' + percent + '% bonus';
    el('ref-description').textContent = percent ?
      'Do‘stingiz ' + (tg ? 'Stars bilan' : 'karta orqali') + ' hisobini to‘ldirsa, sizga ' + percent + '% bonus tushadi.' :
      'Yangi bonuslar vaqtincha to‘xtatilgan. Avvalgi bonuslaringiz saqlanadi.';
    el('ref-instruction').textContent = tg ? 'Do‘stingiz shu havola orqali botni birinchi marta ochishi kerak.' :
      'Do‘stingiz shu havola orqali yangi hisob yaratishi kerak.';
    el('ref-terms').textContent = tg ?
      'Har bir Stars to‘lovining ' + percent + ' foizi bonus bo‘ladi. Qaytarilgan to‘lovning bonusi bekor qilinadi.' :
      'Do‘stingiz yuborgan chekni admin tasdiqlaganda sizga summaning ' + percent + ' foizi tushadi. Kasr qismi butun so‘mgacha pastga yaxlitlanadi. Qo‘lda qo‘shilgan balans uchun bonus berilmaydi.';
    el('referral-total').textContent = display(data.available);
    el('ref-payers').textContent = data.payers;
    el('ref-count').textContent = data.count;
    el('ref-earned').textContent = display(data.earned);
    el('ref-paid').textContent = money(data.paid);
    el('ref-pending').hidden = !data.pending;
    el('ref-pending').textContent = 'Yechish uchun tekshiruvda · ' + money(data.pending);
    el('referral-url').value = data.referralLink;
    for (const id of ['copy-referral','ref-show-qr','ref-share']) el(id).disabled = !data.referralLink;
    if (!data.referralLink) note(shareNote, 'Havola hali sozlanmagan.', true);
    el('ref-example-label').textContent = 'Do‘stingiz to‘laydigan summa, ' + (tg ? 'Stars' : 'so‘m');
    example.max = tg ? 1000 : 1000000000;
    if (initial) example.value = tg ? 50 : 50000;
    renderEstimate();
    el('ref-balance').textContent = 'Mavjud bonus · ' + display(data.available);
    const unavailable = !data.rate ? 'Bonus yechish kursi hali sozlanmagan.' :
      data.available < (tg ? 100 : 1) ? 'Yechish uchun kamida ' + (tg ? '1 Stars' : money(1)) + ' bonus kerak.' : '';
    form.hidden = Boolean(unavailable);
    el('payout-unavailable').textContent = unavailable;
    el('payout-rate').textContent = tg && data.rate ? '1 Stars = ' + money(data.rate) : '';
    el('payout-amount-label').textContent = 'Summa, ' + (tg ? 'Stars' : 'so‘m');
    amount.max = maximum() / (tg ? 100 : 1);
    amount.step = tg ? '0.01' : '1';
    showNet();
    renderLog();
  }

  async function load() {
    const login = current()?.login;
    if (!login || current().role === 'admin') return;
    const id = ++sequence;
    const message = el('referral-load');
    el('ref-refresh').disabled = true;
    note(message, data ? '' : 'Bonuslar yuklanmoqda…');
    try {
      const result = await balanceApi('referral');
      if (id !== sequence || login !== current()?.login) return;
      if (result.login !== login) return location.reload();
      const focusTitle = !data && document.activeElement === document.body;
      render(result);
      if (focusTitle) el('referral-title').focus({preventScroll:true});
      note(message, '');
    } catch (error) {
      if (id !== sequence) return;
      if (error.status === 401) return expired();
      note(message, error.message, true);
    } finally {
      if (id === sequence) el('ref-refresh').disabled = false;
    }
  }

  function leave() {
    sequence++;
    for (const modal of [payout, qr]) if (modal.open) modal.close();
    note(shareNote, '');
  }
  function reset() {
    leave();
    data = draft = undefined;
    form.reset();
    log.replaceChildren();
    el('ref-filter').value = 'all';
    limit = 6;
    el('ref-body').hidden = true;
    el('referral-url').value = '';
    el('ref-qr-image').removeAttribute('src');
  }
  el('ref-refresh').onclick = load;
  el('ref-filter').onchange = () => { limit = 6; renderLog(); };
  el('ref-more').onclick = () => { limit += 10; renderLog(); };
  example.oninput = renderEstimate;
  el('referral-url').onclick = event => event.target.select();
  el('copy-referral').onclick = async () => {
    try {
      await navigator.clipboard.writeText(data.referralLink);
      note(shareNote, 'Havola nusxalandi.');
    } catch {
      el('referral-url').select();
      note(shareNote, 'Belgilangan havolani nusxalang.');
    }
  };
  el('ref-share').onclick = async () => {
    const url = data.referralLink;
    const text = 'Freeget’da CEFR yoki IELTS natijangizni hisoblab ko‘ring.';
    const telegram = 'https://t.me/share/url?' + new URLSearchParams({url, text});
    try {
      if (data.telegram && window.Telegram?.WebApp?.openTelegramLink) window.Telegram.WebApp.openTelegramLink(telegram);
      else if (navigator.share) await navigator.share({title:'Freeget', text, url});
      else window.open(telegram, '_blank', 'noopener,noreferrer');
    } catch (error) {
      if (error.name !== 'AbortError') note(shareNote, 'Havolani nusxalab ulashing.', true);
    }
  };
  for (const modal of [qr,payout]) {
    modal.querySelector('[data-dismiss]').onclick = () => modal.close();
  }
  el('ref-show-qr').onclick = () => {
    const image = el('ref-qr-image');
    image.hidden = el('ref-download').hidden = true;
    const message = el('ref-qr-note');
    note(message, 'QR-kod tayyorlanmoqda…');
    image.onload = () => {
      image.hidden = el('ref-download').hidden = false;
      note(message, 'Do‘stingiz telefon kamerasi bilan skanerlasin.');
    };
    image.onerror = () => note(message, 'QR-kod ochilmadi. Havolani nusxalab yuboring.', true);
    image.src = '/api/account?op=referral-qr';
    qr.showModal();
  };
  el('ref-withdraw').onclick = () => {
    note(status, '');
    payout.showModal();
  };
  payout.onclose = () => { form.reset(); el('ref-net').textContent = ''; };
  el('ref-max').onclick = () => { amount.value = amount.max; showNet(); };
  amount.oninput = showNet;
  card.oninput = () => {
    if (card.selectionStart === card.value.length) card.value = formattedCard(card.value);
  };
  form.onsubmit = event => {
    event.preventDefault();
    const digits = card.value.replace(/\s/g,'');
    if (!/^[0-9]{16}$/.test(digits)) return note(status, 'Kartangizning 16 ta raqamini kiriting.', true);
    const login = data.login;
    const fields = {login, rate:data.rate, units:units(), card:digits};
    const signature = JSON.stringify(fields);
    if (draft?.signature !== signature) draft = {signature, id:requestId()};
    whileBusy(el('payout-send'), async () => {
      note(status, 'So‘rov yuborilmoqda…');
      try {
        const response = await balanceApi('payout', {...fields, id:draft.id});
        if (current()?.login !== login) return;
        draft = undefined;
        form.reset();
        note(status, response.status === 'pending' ? 'So‘rov yuborildi. Holatini amallar tarixida kuzating.' : 'So‘rov ko‘rib chiqilgan.');
        if (location.hash === '#referral') await load();
      } catch (error) {
        if (current()?.login !== login) return;
        if (error.status === 401) return expired();
        note(status, error.message, true);
        if (error.status === 409 || error.status === 402) await load();
      }
    });
  };
  return {load, leave, reset};
}
