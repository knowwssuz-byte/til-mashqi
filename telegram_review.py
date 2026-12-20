"""Offline Telegram WebApp fixture. Never creates an invoice."""
import os
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'),args=['--no-sandbox'])
 p=b.new_page(viewport={'width':360,'height':800},reduced_motion='reduce')
 p.set_default_timeout(5000)
 p.add_init_script("""window.Telegram={WebApp:{initData:'synthetic',initDataUnsafe:{user:{id:123}},ready(){},expand(){},isVersionAtLeast(){return true},openInvoice(url,cb){window.finish=cb}}}""")
 ops=[]
 availability='token'
 def serve(r):
  if not r.request.url.startswith('http://localhost/'):return r.abort()
  f=r.request.url[17:].split('?')[0] or 'index.html'
  if not f.startswith('api/'):return r.fulfill(path='public/'+f)
  op=r.request.url.split('op=')[-1]
  op=op.split('&')[0]
  ops.append(op)
  if op=='star-invoice':
   assert r.request.post_data_json['stars']==50
   return r.fulfill(json=dict(invoice='https://t.me/$synthetic',reference='a'*24))
  if op=='star-status':return r.fulfill(json={'status':'paid'})
  account=dict(login='tg:123',role='user',telegram=True,price=200,ieltsPrice=300,balance=900,referralPercent=5,starDisplayRate=100)
  if op=='wallet':return r.fulfill(json={**account,'activity':[],'starPaymentStatus':availability})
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

 availability='ready'
 for route in ['?view=topup-stars#tgWebAppData=test','#topup-stars?tgWebAppData=test']:
  p.goto('http://localhost/'+route)
  p.wait_for_selector('#star-submit:enabled')
  count=ops.count('star-invoice')
  for outcome in ['cancelled','paid']:
   p.click('#star-submit')
   p.wait_for_function('!!window.finish')
   p.eval_on_selector('#star-form','f=>f.requestSubmit()')
   p.evaluate('(value)=>{window.finish(value);window.finish=null}',outcome)
   p.wait_for_selector('#star-submit:enabled')
   assert ('bekor' if outcome=='cancelled' else 'tasdiqlandi') in p.inner_text('#telegram-wallet-status')
  assert ops.count('star-invoice')==count+2
  print('PASS',route)
