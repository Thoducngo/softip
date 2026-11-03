from pathlib import Path
import sys, unittest, threading, json, base64, urllib.request, urllib.error
from unittest.mock import patch, Mock
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
import design_filing_app as app

class FieldAPITests(unittest.TestCase):
 def setUp(self):
  self.server=app.create_server();self.server.title_suggester=Mock()
  self.server.title_suggester.suggest_field.return_value={'field_en':'Used to hold small parts','suggested':True}
  self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
  self.url='http://127.0.0.1:'+str(self.server.server_port)
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.server.state.cleanup();self.thread.join(2)
 def post(self,path,body,origin=None):
  headers={'Content-Type':'application/json'}
  if origin:headers['Origin']=origin
  request=urllib.request.Request(self.url+path,data=json.dumps(body).encode(),headers=headers)
  try:
   with urllib.request.urlopen(request) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as r:return r.code,json.load(r)
 def test_parse_automatically_suggests_missing_field(self):
  parsed={'field_vn':'Dùng để chứa chi tiết nhỏ','field_en':'','warnings':[]}
  with patch.object(app,'parse_pdf',return_value=parsed):
   status,body=self.post('/api/parse',{'filename':'test.pdf','data_url':'data:application/pdf;base64,'+base64.b64encode(b'%PDF-TEST').decode()})
  self.assertEqual(status,200);self.assertEqual(body['data']['field_en'],'Used to hold small parts')
  self.assertTrue(body['data']['field_en_suggested'])
 def test_existing_field_preserved(self):
  parsed={'field_vn':'Đồ dùng văn phòng','field_en':'APPROVED ENGLISH','warnings':[]}
  with patch.object(app,'parse_pdf',return_value=parsed):
   status,body=self.post('/api/parse',{'filename':'test.pdf','data_url':'data:application/pdf;base64,'+base64.b64encode(b'%PDF-TEST').decode()})
  self.assertEqual(body['data']['field_en'],'APPROVED ENGLISH');self.server.title_suggester.suggest_field.assert_not_called()
 def test_regenerate_uses_current_vietnamese_and_refresh(self):
  status,body=self.post('/api/field-suggestion',{'field_vn':'Lĩnh vực mới','refresh':True})
  self.assertEqual(status,200);self.server.title_suggester.suggest_field.assert_called_once_with('Lĩnh vực mới',refresh=True)
 def test_failure_does_not_fail_pdf_parse(self):
  self.server.title_suggester.suggest_field.side_effect=RuntimeError('MODEL INTERNAL PATH')
  with patch.object(app,'parse_pdf',return_value={'field_vn':'text','field_en':'','warnings':[]}):
   status,body=self.post('/api/parse',{'filename':'test.pdf','data_url':'data:application/pdf;base64,'+base64.b64encode(b'%PDF-TEST').decode()})
  self.assertEqual(status,200);self.assertTrue(body['upload_id']);self.assertTrue(body['data']['warnings'])
  status,body=self.post('/api/field-suggestion',{'field_vn':'text'})
  self.assertEqual(status,503);self.assertNotIn('INTERNAL',body['error'])
 def test_foreign_origin_rejected(self):
  status,_=self.post('/api/field-suggestion',{'field_vn':'text'},origin='https://example.invalid')
  self.assertEqual(status,400);self.server.title_suggester.suggest_field.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
