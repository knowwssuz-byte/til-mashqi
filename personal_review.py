"""Exercise authenticated UI with fully local fixtures and no network access."""
import io, os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from pypdf import PdfReader
from api.practice import normalize, build_report, prepare_order, preview_response, document_image
from api.practice import public_fields
from certificate_http import PdfHandler
import pypdfium2 as pdfium
import zxingcpp
from PIL import Image
out = Path('../cefr6-proof')
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=os.getenv('CHROME_BIN'), args=['--no-sandbox'])
    for width in [390,1440,320]:
        p=b.new_page(viewport={'width':width,'height':860})
        p.set_default_timeout(65000)
        errors, orders = [], []
        p.on('pageerror',lambda e:errors.append(str(e)))
        user=dict(login='synthetic',balance=80000,price=12345,ieltsPrice=13579,role='user',referralPercent=5)
        published={}
        def route(r):
            u=r.request.url
            if not u.startswith('http://localhost/'): return r.abort()
            name=u[17:].split('?')[0] or 'index.html'
            if name.startswith('c/'):
                assert r.request.headers['x-practice-image']=='1'
                request=Mock(path='/'+name,command='GET',headers={'X-Practice-Image':'1','Accept':'image/png'})
                request.get_archive.return_value.read_pdf.side_effect=published.get
                PdfHandler.serve(request)
                code,mime,raw=request.send_content.call_args.args
                assert code==200 and mime=='image/png'
                return r.fulfill(body=raw,content_type=mime)
            if name=='api/practice' and r.request.post_data_json.get('publicCopy'):
                body=r.request.post_data_json
                fields=body.pop('publicCopy')
                assert body==orders[-1]
                form=normalize(body)
                catalog=SimpleNamespace(origin='https://example.invalid')
                store=Mock()
                store.publish_pdf.side_effect=lambda key,data:published.setdefault(key,data)
                order=prepare_order(form,catalog,body['expectedPrice'],'fixture')
                data,url=build_report(form,store,catalog,order,publish=True,personal=public_fields(fields,form))
                mime,parts=preview_response(data) if width!=320 else ("application/pdf",data)
                return r.fulfill(body=parts,content_type=mime,headers={'X-Practice-Url':url})
            assert not any(x in (r.request.post_data or '') for x in ['Sinov','AA 0000000','2000-02-10','testova'])
            if name=='api/practice':
                body=r.request.post_data_json
                assert set(body)=={'exam','issued','scores','expectedPrice','orderId'}
                assert body['issued']=='2026-02-15'
                assert body['expectedPrice']==(13579 if body['exam']=='ielts' else 12345)
                if r.request.headers['accept']=='image/png':
                    assert body==orders[-1]
                    return r.fulfill(body=document_image((out/(body['exam']+'-qr.pdf')).read_bytes(),'image/png'),content_type='image/png')
                orders.append(body)
                catalog=SimpleNamespace(origin='https://example.invalid')
                store=Mock()
                store.publish_pdf.side_effect=lambda key,data:data
                form=normalize(body)
                order=prepare_order(form,catalog,body['expectedPrice'],'fixture')
                data,url=build_report(form,store,catalog,order,publish=True)
                public=PdfReader(io.BytesIO(data)).pages[0]
                assert len(public.images)>=2 and 'Sinov' not in public.extract_text()
                assert public.extract_text().count('NAMUNA / RASMIY HUJJAT EMAS')==1
                (out/(body['exam']+'-qr.pdf')).write_bytes(data)
                mime,parts=preview_response(data)
                if width==320:
                    mime,parts='application/pdf',data
                return r.fulfill(body=parts,content_type=mime,headers={'X-Practice-Url':url})
            if name.startswith('api/'): return r.fulfill(json={'account':user})
            return r.fulfill(path='public/'+name)
        p.route('**/*',route)
        p.goto('http://localhost/')
        for n,exam in enumerate(['cefr','ielts'],1):
            p.click('.'+exam+'-card')
            p.wait_for_selector('#personal')
            p.fill('[name=firstName]','Sinov')
            p.fill('[name=lastName]','testova')
            p.fill('[name=issued]','2026-02-15')
            p.fill('#passport','bad')
            if exam=='ielts':
                assert p.is_hidden('[name=patronymic]')
                p.fill('[name=birth]','2000-02-10')
                p.select_option('[name=sex]','F')
            else:
                assert p.is_hidden('[name=birth]')
                p.fill('[name=patronymic]','To‘qima qizi')
            for i,v in enumerate([70,60,55,64] if n==1 else [7,7.5,8,8]):
                p.locator('#practice input').nth(i).fill(str(v))
            p.click('#calculate')
            assert p.evaluate('document.activeElement.id')=='passport' and len(orders)==n-1
            p.fill('#passport','AA 0000000')
            p.set_input_files('#portrait','public/clay/reading.png')
            p.wait_for_selector('#portrait-editor')
            p.locator('#portrait-zoom').fill('155')
            p.locator('#portrait-x').fill('22')
            p.locator('#portrait-y').fill('65')
            p.once('dialog',lambda d:d.accept())
            p.click('#calculate')
            p.wait_for_function("document.querySelector('#status').textContent.startsWith('Shaxsiy nusxa tayyor')")
            p.click('#preview-open')
            p.wait_for_selector('#preview-dialog[open]')
            p.keyboard.press('Escape')
            paths=[]
            def save(button,suffix):
                with p.expect_download() as event:p.click('#'+button)
                path=out/f'{width}-{exam}-{suffix}'
                event.value.save_as(path)
                return path
            first=out/f'{width}-{exam}-initial.png'
            p.locator('#certificate-preview').screenshot(path=first)
            p.click('#edit-personal')
            assert p.evaluate("document.activeElement.name")=='firstName'
            p.fill('[name=firstName]','sinovbek')
            p.wait_for_function("document.querySelector('#status').textContent.startsWith('Shaxsiy nusxa tayyor')")
            p.once('dialog',lambda d:d.dismiss())
            p.click('#download')
            assert len(published)==n-1
            p.once('dialog',lambda d:d.accept())
            path=save('download','final.pdf')
            assert not p.is_visible("#publish-copy")
            png=save('download-image','final.png')
            page=PdfReader(path).pages[0]
            assert 'SINOVBEK' in page.extract_text() and page.extract_text().count('NAMUNA / RASMIY HUJJAT EMAS')==1
            assert 'TESTOVA' in page.extract_text() and 'AA 0000000' in page.extract_text()
            codes=zxingcpp.read_barcodes(pdfium.PdfDocument(path)[0].render(scale=2).to_pil())
            assert len(codes)==len(zxingcpp.read_barcodes(Image.open(png)))==1
            qr=codes[0]
            assert qr and qr.text==p.get_attribute('#pdf-link','href')==zxingcpp.read_barcode(Image.open(png)).text
            request=Mock(path=qr.text,command='GET')
            request.get_archive.return_value.read_pdf.side_effect=published.get
            PdfHandler.serve(request)
            code, mime, served=request.send_content.call_args.args
            assert code==200 and mime=='application/pdf' and served==path.read_bytes()
            assert len(published)==n
            assert 'Freeget practice copy' not in page.extract_text()
            assert len(orders)==n and not errors,errors
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
            p.evaluate("scrollTo({top:0,behavior:'instant'})")
            p.screenshot(path=out/f'{width}-{exam}.png')
            p.click('#portrait-remove')
            p.click('#clear-personal')
            p.wait_for_function("document.querySelector('#status').textContent.startsWith('Ismsiz')")
            assert not p.input_value('[name=firstName]') and not p.input_value('#passport')
            assert len(orders)==n
            print('PASS',width,exam,flush=True)
            p.goto('http://localhost/#home')
    b.close()
