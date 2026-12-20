"""Local integration test through the same publication and public reader handlers."""
import io
import json
import tempfile
import unittest
import uuid
from email.message import Message
from unittest.mock import Mock, patch
from api.practice import handler
from accounts import Identity
from certificate_http import LocalArchive, PdfHandler
from pypdf import PdfReader
from wallet import Wallets


class QRTest(unittest.TestCase):
    def test_each_edition_matches_its_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive=LocalArchive(tmp)
            req=handler.__new__(handler)
            req.get_archive=lambda:archive
            req.headers=Message()
            for k,v in {'Host':'example.invalid','Origin':'https://example.invalid',
                        'Content-Type':'application/json','X-Forwarded-Proto':'https',
                        'X-Freeget-Request':'1','Accept':'application/pdf'}.items():
                req.headers[k]=v
            body=dict(orderId=str(uuid.uuid4()),scores=[40,50,60,70],issued='2026-01-02',exam='cefr',expectedPrice=0)
            def post(login='synthetic'):
                req.send_data=Mock()
                req.rfile=io.BytesIO(json.dumps(body).encode())
                req.headers['Content-Length']=str(len(req.rfile.getvalue()))
                with patch('api.practice.Accounts.require',return_value=Identity(login,'fixture')):
                    req.do_POST()
                del req.headers['Content-Length']
                return req.send_data.call_args.args
            body['publicCopy']=dict(names=['Example','Test',''],consent=True)
            self.assertEqual(post()[0],409)
            fields=body.pop('publicCopy')
            original=post()
            self.assertEqual(original[0],200)
            ledger=Wallets(archive).read()
            body['publicCopy']=fields
            self.assertEqual(post('other')[0],409)
            fields['consent']=False
            self.assertEqual(post()[0],400)
            fields['consent']=True
            fields['id']='AA0000000'
            first=post()
            fields['shareFullNumber']=True
            fields['names'][0]='Edited'
            second=post()
            self.assertEqual(len({original[3],first[3],second[3]}),3)
            for response in (original,first,second):
                self.assertEqual(response[0],200)
                reader=Mock(path=response[3],command='GET')
                reader.get_archive.return_value=archive
                PdfHandler.serve(reader)
                code,mime,raw=reader.send_content.call_args.args
                self.assertEqual((code,mime,raw),(200,'application/pdf',response[2]))
                text=PdfReader(io.BytesIO(raw)).pages[0].extract_text()
                self.assertEqual(text.count('NAMUNA / RASMIY HUJJAT EMAS'),1)
                if response is first:
                    self.assertNotIn('AA 0000000',text)
                if response is second:
                    self.assertIn('AA 0000000',text)
                    self.assertIn('EDITED',text)
                    self.assertIn('TEST',text)
            self.assertEqual(ledger,Wallets(archive).read())
