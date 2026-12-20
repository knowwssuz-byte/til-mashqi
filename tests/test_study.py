import io
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from pypdf import PdfReader
from api.practice import normalize, build_report, prepare_order, preview_response, document_image

class StudyTest(unittest.TestCase):
    def test_limits(self):
        for exam, bad in [('cefr', [76, 0.5, -1, True]), ('ielts', [9.5, 0.2, -1, False])]:
            for value in bad:
                with self.assertRaises(ValueError):
                    normalize(dict(exam=exam, scores=[value]*4, issued='2026-01-01'))

    def test_public_sample(self):
        catalog = SimpleNamespace(origin='https://example.invalid')
        for exam, scores, expected in [('cefr',[0,75,75,0],'38'),('ielts',[0,9,7.5,8.5],'6.5')]:
            form = normalize(dict(exam=exam, scores=scores, issued='2026-01-01', firstName='PrivateTest',passport='PrivateTest',portrait='PrivateTest'))
            self.assertEqual(set(form), {'exam','issued','scores'})
            store = Mock()
            store.publish_pdf.side_effect = lambda key, data:data
            order = prepare_order(form,catalog,12345,'stub')
            data, url = build_report(form, store,catalog,order,publish=True)
            self.assertEqual(url,catalog.origin+'/c/'+order['key'])
            page = PdfReader(io.BytesIO(data)).pages[0]
            text = page.extract_text()
            self.assertIn(expected,text)
            self.assertEqual(text.count('NAMUNA / RASMIY HUJJAT EMAS'),1)
            self.assertEqual(text.count('NAMUNA'),1)
            self.assertIn('MASHQ NATIJASI',text)
            original = PdfReader('assets/'+exam+'-sample.pdf').pages[0]
            self.assertEqual(page.mediabox,original.mediabox)
            self.assertNotIn('PrivateTest',text)
            self.assertGreaterEqual(len(page.images),2)
            self.assertIn('multipart',preview_response(data)[0])
            self.assertTrue(document_image(data,'image/png').startswith(b'\x89PNG'))
            store.read_pdf.return_value=data
            self.assertEqual(build_report(form,store,catalog,order,publish=False),(data,url))

    def test_public_session_without_storage(self):
        from api.account import handler
        from accounts import COOKIE
        from cloud_store import StorageError
        req = Mock(path='/api/account?op=me', command='GET', headers={})
        req.get_archive.side_effect = StorageError('offline fixture')
        handler.serve(req)
        req.respond.assert_called_once_with(200, {'account': None})
        req.get_archive.assert_not_called()
        for method, op, cookie in [('GET','wallet',''), ('POST','login',''), ('GET','me', COOKIE+'='+'a'*43)]:
            req.reset_mock()
            req.command = method
            req.path = '/api/account?op='+op
            req.headers = {'Cookie':cookie}
            handler.serve(req)
            req.get_archive.assert_called_once()
            self.assertEqual(req.respond.call_args.args[0],503)
