import {randomUUID} from 'node:crypto';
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
  const state = await call('status');
  if (typeof state.active !== 'boolean') throw Error('Invalid database state');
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
