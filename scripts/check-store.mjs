import {randomUUID} from 'node:crypto';
let pending = false, saveInventory;
if (process.env.VERCEL_ENV === 'production') {
  const {SERT_DB_URL, SERT_DB_KEY, SERT_DB_SECRET, CRON_SECRET} = process.env;
  if (!SERT_DB_URL || !SERT_DB_KEY || !SERT_DB_SECRET || !CRON_SECRET) throw Error('Missing store configuration');
  const k = 'service/probe-' + randomUUID();
  async function call(op, payload, prior) {
    const result = await fetch(SERT_DB_URL + '/rest/v1/rpc/sert_store', {
      method:'POST', redirect:'error', signal:AbortSignal.timeout(20000),
      headers:{'Content-Type':'application/json',apikey:SERT_DB_KEY,'x-sert-token':SERT_DB_SECRET},
      body:JSON.stringify({op,k,payload,prior})
    });
    if (!result.ok) throw Error('Database probe HTTP ' + result.status);
    return result.json();
  }
  saveInventory = items => call('inventory', JSON.stringify(items));
  const state = await call('status');
  if (typeof state.active !== 'boolean') throw Error('Invalid database state');
  pending = !state.active;
  const {version} = await call('write','YQ==');
  try {
    if (!version || !(await call('write','Yg==')).conflict) throw Error('Create guard failed');
    await call('write','Yg==',version);
    if (!(await call('write','Yw==',version)).conflict || (await call('read')).body !== 'Yg==')
      throw Error('Database verification failed');
  } finally {
    await call('delete');
  }
  console.log('Supabase read/write and concurrency checks passed. Active:',state.active);
}

// Before the scheduled cutover, verify access using the site's normal private
// Blob credentials. Never print object names, content or authentication data.
if (pending && process.env.BLOB_READ_WRITE_TOKEN) {
  const {BLOB_READ_WRITE_TOKEN: token, CRON_SECRET} = process.env;
  const id = token.split('_')[3];
  const headers = {Authorization:'Bearer '+token, 'x-api-version':'13','x-vercel-blob-store-id':id};
  const opts = () => ({headers,redirect:'error',signal:AbortSignal.timeout(15000)});
  async function recover() {
    if (!/^[A-Za-z0-9]+$/.test(id)) throw Error();
    const list = await fetch('https://vercel.com/api/blob/?prefix=&limit=1000',opts());
    console.log('Legacy inventory HTTP',list.status);
    if (list.ok) {
      const {blobs,hasMore} = await list.json();
      const users=blobs.filter(b=>b.pathname.startsWith('freeget/v1/users/'));
      console.log('Legacy inventory counts',blobs.length,'users', users.length,
        'wallet',blobs.some(b=>b.pathname==='freeget/v1/wallet.json'),'more pages',!!hasMore);
      if (!hasMore && users.length) {
        const inventory = blobs.map(({pathname,size,uploadedAt})=>({path:pathname,size,uploadedAt}));
        const saved = await saveInventory(inventory);
        console.log('Legacy metadata retained', saved.saved);
        const path = users[0].pathname.split('/').map(encodeURIComponent).join('/');
        const record = await fetch('https://'+id.toLowerCase()+'.private.blob.vercel-storage.com/'+path+'?cache=0',opts());
        console.log('Legacy account read HTTP', record.status);
        await record.body?.cancel();
      }
    }
    const wallet = await fetch('https://'+id.toLowerCase()+'.private.blob.vercel-storage.com/freeget/v1/wallet.json?cache=0',opts());
    console.log('Legacy wallet read HTTP',wallet.status);
    await wallet.body?.cancel();
    if (!wallet.ok || !list.ok) return;
    const job = await fetch('https://sertifikatchi.vercel.app/api/migrate_store',{
      headers:{Authorization:'Bearer '+CRON_SECRET},redirect:'error',signal:AbortSignal.timeout(285000)
    });
    console.log('Legacy import HTTP',job.status);
  }
  try { await recover(); } catch { console.log('Legacy check deferred to scheduled migration'); }
}
