const dialog = document.getElementById('site-confirm');
let pending = false;

export function confirmOnSite({title, paragraphs, action}) {
  if (!dialog || pending || dialog.open || typeof dialog.showModal !== 'function') {
    return Promise.resolve(false);
  }
  document.getElementById('site-confirm-title').textContent = title;
  document.getElementById('site-confirm-accept').textContent = action;
  document.getElementById('site-confirm-text').replaceChildren(...paragraphs.map(value => {
    const p = document.createElement('p');
    p.textContent = value;
    return p;
  }));
  dialog.returnValue = 'cancel';
  return new Promise(resolve => {
    pending = true;
    const cancelOnNavigation = () => { if (dialog.open) dialog.close('cancel'); };
    const closed = () => {
      pending = false;
      window.removeEventListener('hashchange', cancelOnNavigation);
      resolve(dialog.returnValue === 'confirm');
    };
    dialog.addEventListener('close', closed, {once: true});
    window.addEventListener('hashchange', cancelOnNavigation);
    try { dialog.showModal(); }
    catch {
      dialog.removeEventListener('close', closed);
      dialog.returnValue = 'cancel';
      closed();
    }
  });
}
