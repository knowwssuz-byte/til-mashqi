import io
import tempfile
import unittest
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas
from certificate_http import LocalArchive
from exercise_templates import marked, activate, read_template, current
from samples import InvalidSample, SampleCatalog
from cloud_store import Conflict
from api.practice import prepare_order, build_report


class ExerciseTemplates(unittest.TestCase):
    def test_versions_marks_and_ids(self):
        buf=io.BytesIO()
        c=Canvas(buf,pagesize=(595,842))
        c.setTitle('discard-test')
        c.drawString(50,760,'Practice')
        c.save()
        with tempfile.TemporaryDirectory() as directory:
            store=LocalArchive(directory)
            catalog=SampleCatalog(store,'https://example.invalid')
            for exam in ['cefr','ielts']:
                for pos in ('upper','middle','lower'):
                    raw=marked(buf.getvalue(),exam,pos)
                    self.assertNotIn(b'discard-test',raw)
                    self.assertEqual(PdfReader(io.BytesIO(raw)).pages[0].extract_text().count('NAMUNA'),2)
                version=activate(store,exam,'builtin',raw)['revision']
                with self.assertRaises(Conflict):
                    activate(store,exam,'builtin',None)
                form=dict(exam=exam,issued='2026-01-01',scores=[7]*4)
                order=prepare_order(form,catalog,0,'fixture')
                self.assertEqual(order['exerciseTemplate'],version)
                activate(store,exam,version,None)
                self.assertEqual(current(store,exam)[0]['revision'],'builtin')
                self.assertEqual(read_template(store,exam,version),raw)
                texts=[]
                for i in range(2):
                    edition=prepare_order(form,catalog,0,'fixture')
                    edition.update(originalKey=order['key'],exerciseTemplate=version)
                    data,_=build_report(form,store,catalog,edition,publish=True,personal=dict(rows=['Example'],photo=None))
                    text=PdfReader(io.BytesIO(data)).pages[0].extract_text()
                    self.assertIn('EXAMPLE',text)
                    self.assertEqual(text.count('NAMUNA'),3)
                    texts.append(text)
                self.assertEqual(*texts)
                if exam=='cefr':
                    self.assertRegex(text,r'M-[A-Z2-7]{6}')
                    self.assertNotIn('DEMO',text)
                    self.assertIn('NAMUNA / RASMIY HUJJAT EMAS',text)
                if exam=='ielts':
                    self.assertNotIn('DEMO',text)
                    self.assertIn('NAMUNA / RASMIY HUJJAT EMAS',text)
                    self.assertRegex(text,r'MS-[A-F0-9]{6}\b')
                    self.assertRegex(text,r'MR-[A-F0-9]{8}\b')
            with self.assertRaises(InvalidSample):
                marked(buf.getvalue(),'cefr','hidden')
            with self.assertRaises(InvalidSample):
                marked(b'bad','ielts','middle')

    def test_admin_routes(self):
        from api.manage import handler
        from email.message import Message
        from unittest.mock import Mock, patch
        from accounts import Identity
        import json
        with tempfile.TemporaryDirectory() as directory:
            store=LocalArchive(directory)
            req=handler.__new__(handler)
            req.get_archive=lambda:store
            buf=io.BytesIO()
            c=Canvas(buf,pagesize=(595,842))
            c.drawString(30,700,'Test')
            c.save()
            def call(op,role,revision='builtin'):
                req.headers=Message()
                for k,v in {'Host':'example.invalid','Origin':'https://example.invalid',
                            'Content-Type':'application/pdf','X-Forwarded-Proto':'https',
                            'X-Admin-Request':'1','X-Revision':revision,
                            'Content-Length':str(len(buf.getvalue()))}.items():
                    req.headers[k]=v
                req.command='POST'
                req.path='/api/manage?op=exercise-'+op+'&exam=ielts&position=middle'
                req.rfile=io.BytesIO(buf.getvalue())
                req.send_content=Mock()
                with patch('accounts.Accounts.current',return_value=Identity(role,'fixture')):
                    req.guarded_admin()
                return req.send_content.call_args.args
            self.assertEqual(call('save','student')[0],403)
            self.assertEqual(call('preview','admin')[:2],(200,'image/webp'))
            saved=call('save','admin')
            self.assertEqual(saved[0],200)
            self.assertEqual(call('reset','admin')[0],409)
            self.assertEqual(call('reset','admin',json.loads(saved[2])['revision'])[0],200)

    def test_edit_without_upload(self):
        from exercise_templates import relabel, label_text
        from practice_sample import specimen
        for invalid in ('','NAMUNASIZ','X NAMUNA NAMUNA','A'*35+' NAMUNA'):
            with self.assertRaises(InvalidSample):
                label_text(invalid)
        with tempfile.TemporaryDirectory() as directory:
            store=LocalArchive(directory)
            for exam in ('cefr','ielts'):
                revision='builtin'
                for label in ('MASHQ NAMUNA','NAMUNA / SINOV'):
                    data,base=relabel(store,exam,revision,'middle',label)
                    revision=activate(store,exam,revision,data,label,'middle',base)['revision']
                    pdf=specimen(dict(exam=exam,issued='2026-01-01',scores=[7]*4),'https://example.invalid',background=data)
                    text=PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
                    self.assertIn(label,text)
                    self.assertEqual(text.count('NAMUNA'),3)
                    self.assertNotIn('Freeget practice copy',text)
                self.assertNotIn('MASHQ',text)
