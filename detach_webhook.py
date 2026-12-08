"""Disconnect the retired Telegram webhook during the production cutover."""
import json
import os
from urllib.request import Request, urlopen
from urllib.error import URLError

from cert_config import SITE


def call(token, method):
    request = Request('https://api.telegram.org/bot' + token + '/' + method,
                      data=b'{}', headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urlopen(request, timeout=12) as response:
            result = json.load(response)
    except (URLError, TimeoutError, ValueError):
        raise SystemExit('Telegram webhook verification failed.') from None
    if not result.get('ok'):
        raise SystemExit('Telegram did not confirm the webhook operation.')
    return result['result']


def main():
    if os.environ.get('VERCEL_ENV') != 'production':
        print('Preview build. Webhook cutover skipped.')
        return
    token = os.environ.get('BOT_TOKEN', '').strip()
    if not token:
        print('No bot credentials are configured.')
        return
    site_hosts = {SITE.removeprefix('https://'), os.environ.get('BOT_PUBLIC_HOST'),
                  os.environ.get('VERCEL_PROJECT_PRODUCTION_URL')}
    allowed = {'https://' + host + '/api/telegram' for host in site_hosts if host}
    webhook = call(token, 'getWebhookInfo').get('url')
    if webhook and webhook not in allowed:
        raise SystemExit('Webhook points to a different site. Cutover skipped.')
    if webhook:
        call(token, 'deleteWebhook')
        if call(token, 'getWebhookInfo').get('url'):
            raise SystemExit('Telegram webhook is still active.')
    print('Retired Telegram webhook is disconnected.')


if __name__ == '__main__':
    main()
