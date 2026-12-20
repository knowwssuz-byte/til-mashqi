// Keep the registered webhook in sync with production credentials after rotation.
import { createHash } from 'node:crypto';

async function configureWebhook() {
  if (process.env.VERCEL_ENV !== 'production') return;
  const token = process.env.TELEGRAM_BOT_TOKEN?.trim();
  const secret = process.env.TELEGRAM_WEBHOOK_SECRET;
  if (!token || !secret) throw new Error('missing bot token or webhook secret');
  const fingerprint = createHash('sha256').update(token).digest('hex');
  if (fingerprint === '9f5f60ed7cba411fa0cf8c1368046ae7de6b061b0ffa1a151640ae13bc52ac42') {
    throw new Error('bot token rotation required');
  }
  async function call(method, data = {}) {
    const response = await fetch('https://api.telegram.org/bot' + token + '/' + method, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(data), signal: AbortSignal.timeout(8000)
    });
    const result = await response.json();
    if (!result.ok) throw new Error(method + ' returned ' + response.status);
    return result.result;
  }
  const bot = await call('getMe');
  if (bot.username?.toLowerCase() !== 'srtificatchi_bot') throw new Error('unexpected bot account');
  const url = 'https://sertifikatchi.vercel.app/api/telegram';
  // A verification-only release must never re-register the existing webhook.
  // Missing Git metadata also defaults to a read-only check.
  const message = process.env.VERCEL_GIT_COMMIT_MESSAGE;
  const verifyOnly = !message || message.includes('[verify-webhook-only]');
  if (!verifyOnly) {
    await call('setWebhook', {url, secret_token: secret, allowed_updates: ['message', 'pre_checkout_query']});
  }
  const info = await call('getWebhookInfo');
  if (info.url !== url) throw new Error('webhook URL mismatch');
  if (verifyOnly && info.allowed_updates?.length &&
      !['message', 'pre_checkout_query'].every(event => info.allowed_updates.includes(event))) {
    throw new Error('webhook update types mismatch');
  }
  console.log(verifyOnly ? 'Telegram webhook verified without changes' : 'Freeget Telegram: webhook verified');
}
try { await configureWebhook(); }
catch (error) {
  // The independent website and bank transfer flow should still deploy.
  console.warn('Freeget Telegram: ' + (error.cause?.code ? error.cause.code + ' ' : '') + error.message.replace(/\d+:[\w-]+/g, '[redacted]'));
}
