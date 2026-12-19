"""Compare the same guest interaction on two local copies, using web-vitals."""
from playwright.sync_api import sync_playwright
import os,sys
from pathlib import Path
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'),args=['--no-sandbox'])
 for w in (390,1440):
  for app in (Path(sys.argv[1]),Path('.')):
   p=b.new_page(viewport={'width':w,'height':870})
   def serve(r):
    if not r.request.url.startswith('http://localhost/'):return r.abort()
    f=r.request.url[17:].split('?')[0] or 'index.html'
    if f.startswith('api/'):return r.fulfill(json={'account':None})
    return r.fulfill(path=app/'public'/f)
   p.route('**/*',serve)
   p.add_init_script(script=Path(sys.argv[2]).read_text()+';window.webVitals=webVitals;')
   p.goto('http://localhost/')
   p.evaluate("""() => {window.v={};for(const k of ['CLS','LCP','INP'])webVitals['on'+k](m=>v[k]=m.value,{reportAllChanges:true})}""")
   p.wait_for_selector('#auth-view')
   p.wait_for_timeout(900)
   p.click('[data-quick]')
   for i in range(4):
    f=p.locator('#quick-sheet input').nth(i)
    f.click()
    f.press_sequentially('55',delay=55)
   p.keyboard.press('Escape')
   p.wait_for_timeout(800)
   print(w,str(app),p.evaluate('v'),flush=True)
   p.close()
