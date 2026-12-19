"""Offline UI checks. Browser traffic is restricted to local files and fixtures."""
import sys,json
from pathlib import Path
from playwright.sync_api import sync_playwright
out=Path('../'+sys.argv[1]);out.mkdir(exist_ok=True)
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=__import__('os').getenv('CHROME_BIN'),args=['--no-sandbox'])
 for w in [390,1440,320,360,430,768,1024]:
  p=b.new_page(viewport={'width':w,'height':870})
  p.set_default_timeout(6000)

  account=None
  orders=[]
  errors=[]
  p.on('pageerror', lambda e:errors.append(str(e)))
  from api.practice import normalize,build_report,prepare_order,preview_response
  from unittest.mock import Mock
  from types import SimpleNamespace
  def serve(r):
   u=r.request.url.split('?')[0]
   if not u.startswith('http://localhost/'):return r.abort()
   f=u[17:] or 'index.html'
   if f=='api/practice':
    body=r.request.post_data_json
    assert set(body)=={'exam','issued','scores','expectedPrice','orderId'}
    assert body['expectedPrice']==12345
    orders.append(body)
    store=Mock()
    store.publish_pdf.side_effect=lambda k,d:d
    catalog=SimpleNamespace(origin='https://example.invalid')
    form=normalize(body)
    order=prepare_order(form,catalog,12345,'stub')
    raw,url=build_report(form,store,catalog,order,publish=True)
    mime,data=preview_response(raw)
    return r.fulfill(body=data,content_type=mime,headers={'X-Practice-Url':url})
   if 'op=wallet' in r.request.url:
    return r.fulfill(json={**account,'activity':[dict(kind='topup',status=status,amount=1200,at=1700000000000) for status in ['pending','approved','rejected']]})
   if 'op=referral' in r.request.url:
    return r.fulfill(json={**account,'referralLink':'https://example.invalid/test','history':[],'available':0,'count':0,'earned':0,'paid':0,'payers':0})
   if f.startswith('api/'):return r.fulfill(json={'account':account})
   return r.fulfill(path='public/'+f)
  p.route('**/*',serve)
  p.add_init_script("""window.metrics={cls:0};new PerformanceObserver(l=>l.getEntries().forEach(e=>metrics.lcp=e.startTime)).observe({type:'largest-contentful-paint',buffered:true});new PerformanceObserver(l=>l.getEntries().forEach(e=>metrics.cls+=e.hadRecentInput?0:e.value)).observe({type:'layout-shift',buffered:true})""")
  def snap(n):
   p.wait_for_timeout(350)
   dx=p.evaluate('document.documentElement.scrollWidth-innerWidth')
   assert not dx,(w,n,dx)
   if w in [390,1440,320]:p.screenshot(path=out/f'{w}-{n}.png',full_page=True)
  p.goto('http://localhost/')
  p.wait_for_selector('#auth-view')
  snap('auth');print(w,p.evaluate('metrics'),flush=True)
  p.locator('#start').click()
  snap('quick')
  q=p.locator('#quick-sheet input')
  q.first.fill('76')
  assert 'butun' in p.inner_text('#quick-score')
  q.first.fill('75')
  assert p.locator('#quick-sheet .step button').nth(1).is_disabled()
  q.first.press('ArrowDown')
  assert q.first.input_value()=='74'
  for i,v in enumerate([0,75,75,0]):q.nth(i).fill(str(v))
  assert '38 ball' in p.inner_text('#quick-score')
  p.locator('#quick-sheet .exam-tabs button').last.click()
  q.first.fill('6.3')
  assert 'qadam' in p.inner_text('#quick-score')
  for i,v in enumerate([0,9,7.5,8.5]):q.nth(i).fill(str(v))
  p.click('#quick-free')
  assert '6.5' in p.inner_text('#quick-score')
  p.keyboard.press('Escape')
  assert p.evaluate('document.activeElement.id')=='start'
  p.click('#auth-toggle')
  p.fill('#login-name','testdemo')
  p.fill('#login-password','dummy-local')
  p.click('#reveal-password')
  assert p.get_attribute('#login-password','type')=='text'
  account=dict(login='testdemo',balance=0,price=12345,ieltsPrice=13579,role='user',referralPercent=5)
  p.click('#auth-submit');p.wait_for_selector('#catalog');snap('catalog')
  p.click('#balance-open')
  p.wait_for_selector('#activity-list li')
  snap('wallet')
  p.keyboard.press('Escape')
  assert p.evaluate('document.activeElement.id')=='balance-open'
  for exam in ['cefr','ielts']:
   p.locator('.'+exam+'-card').click()
   snap(exam)
   p.wait_for_selector('#fund')
   p.go_back()
  p.goto('http://localhost/#profile');snap('profile')
  p.click('#profile-wallet')
  p.wait_for_url('**/#topup')
  snap('topup')
  p.context.grant_permissions(['clipboard-write','clipboard-read'])
  p.goto('http://localhost/#referral')
  p.wait_for_selector('#ref-body')
  assert p.input_value('#referral-url')=='https://example.invalid/test'
  p.click('#copy-referral')
  p.wait_for_function("document.querySelector('#referral-copy-status').textContent.length>0")
  assert p.evaluate('navigator.clipboard.readText()')=='https://example.invalid/test'
  snap('referral')
  p.goto('http://localhost/#profile')
  account=None
  p.click('#sign-out')
  p.wait_for_selector('#auth-view')
  account=dict(login='testdemo',balance=50000,price=12345,ieltsPrice=13579,role='user',referralPercent=5)
  p.fill('#login-name','testdemo')
  p.fill('#login-password','dummy-local')
  p.click('#auth-submit')
  p.click('.cefr-card')
  p.wait_for_selector('#practice')
  for i,v in enumerate([50,51,52,53]):p.locator('#practice input').nth(i).fill(str(v))
  p.click('#free')
  assert not orders
  p.once('dialog',lambda d:d.dismiss())
  p.click('#calculate')
  assert not orders
  p.once('dialog',lambda d:d.accept())
  p.click('#calculate')
  p.wait_for_selector('#preview-open')
  assert len(orders)==1 and '/c/' in p.get_attribute('#pdf-link','href')
  p.wait_for_function("document.querySelector('#certificate-preview').naturalWidth>0")
  p.evaluate("scrollTo({top:0,behavior:'instant'})")
  snap('sample')
  assert not errors, errors
  print('PASS',w,flush=True)
  p.close()
