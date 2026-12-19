"""Offline Telegram WebApp fixture. Never creates an invoice."""
import os
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'),args=['--no-sandbox'])
 p=b.new_page(viewport={'width':360,'height':800},reduced_motion='reduce')
 p.set_default_timeout(5000)
 p.add_init_script("""window.Telegram={WebApp:{initData:'synthetic',initDataUnsafe:{user:{id:123}},ready(){},expand(){}}}""")
 ops=[]
 def serve(r):
  if not r.request.url.startswith('http://localhost/'):return r.abort()
  f=r.request.url[17:].split('?')[0] or 'index.html'
  if not f.startswith('api/'):return r.fulfill(path='public/'+f)
  op=r.request.url.split('op=')[-1]
  ops.append(op)
  account=dict(login='tg:123',role='user',telegram=True,price=200,ieltsPrice=300,balance=900,referralPercent=5,starDisplayRate=100)
  if op=='wallet':return r.fulfill(json={**account,'activity':[],'starPaymentStatus':'token'})
  return r.fulfill(json={'account':None if op=='me' and 'telegram' not in ops else account})
 p.on('pageerror',lambda e:print('Error',e))
 p.route('**/*',serve)
 p.goto('http://localhost/')
 p.click('.cefr-card')
 assert p.inner_text('#calculate-price')=='2 Stars'
 p.goto('http://localhost/#topup')
 assert p.is_hidden('#card-link')
 p.click('#method-list .theme-stars')

 p.wait_for_selector('#stars-unavailable')
 assert p.is_disabled('#star-submit')
 assert set(ops)<=set(['me','telegram','wallet','presence'])
 print('PASS Telegram',ops)
