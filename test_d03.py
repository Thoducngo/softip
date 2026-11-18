from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
from pathlib import Path
import sys, unittest, json, tempfile, zipfile, copy
from lxml import etree as E
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'app'))
import design_filing_core as core
NS=core.NS;W=core.W

class D03Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.source=next((FIXTURE_ROOT/'softip_design_filing_20261024/source').glob('3-2026-00428*.pdf'))
  cls.data=core.parse_pdf(cls.source)
  profiles=json.loads((core.TEMPLATES/'recipient_profiles.json').read_text('utf8'))
  cls.data.update(profiles[cls.data['recipient_profile']])
 def export(self,data):
  with tempfile.TemporaryDirectory() as folder:
   files=core.generate_documents(data,self.source,folder)
   self.assertEqual(len(files),2)
   with zipfile.ZipFile(files[0]) as z:
    self.assertIsNone(z.testzip())
    relationships=z.read('word/_rels/document.xml.rels')
    self.assertIn(b'Target="media/design-filing-barcode.png"',relationships)
    self.assertNotIn(b'Target="media/d03-barcode.png"',relationships)
    return E.fromstring(z.read('word/document.xml')),z.read('word/media/design-filing-barcode.png')
 def test_new_form_and_approved_layout(self):
  doc,png=self.export(copy.deepcopy(self.data))
  text='\n'.join(core.p_text(p) for p in doc.iter('{'+W+'}p'))
  self.assertIn('FOR INDUSTRIAL DESIGN REGISTRATION',text)
  self.assertNotIn('FOR GRANTING PATENT OF EXCLUSIVE',text)
  self.assertIn('☐ original to follow',text)
  self.assertIn('☒ original filed with Application No.: 3-2021-00341)',text)
  self.assertNotIn('{{',text)
  number=next(p for p in doc.iter('{'+W+'}p') if core.p_text(p).strip()==self.data['application_no'])
  self.assertEqual(number.find('w:pPr/w:jc',NS).get('{'+W+'}val'),'center')
  self.assertTrue(png.startswith(b'\x89PNG'))
  red=[r for r in doc.findall('.//w:r',NS) if r.find('w:rPr/w:color',NS) is not None and r.find('w:rPr/w:color',NS).get('{'+W+'}val','').upper()=='FF0000']
  self.assertTrue(red)
  # The English stamp line must retain its original small size (not force 11).
  self.assertTrue(any(r.find('w:rPr/w:sz',NS) is not None and r.find('w:rPr/w:sz',NS).get('{'+W+'}val')!='22' for r in red))
 def test_repeat_records_and_long_priorities(self):
  data=copy.deepcopy(self.data)
  data['authors']=[dict(data['authors'][0],name='AUTHOR TEST '+str(i)) for i in range(6)]
  data['applicants']=[dict(data['applicants'][0],name='APPLICANT TEST '+str(i)) for i in range(3)]
  data['priorities']=[{'number':'2026304154801','date':'10/08/2025','country':'China'},{'number':'2026304154802','date':'11/08/2025','country':'China'}]
  doc,_=self.export(data)
  text='\n'.join(core.p_text(p) for p in doc.iter('{'+W+'}p'))
  for record in data['authors']+data['applicants']:self.assertIn(record['name'],text)
  for priority in data['priorities']:self.assertIn(priority['number'],text)
  self.assertNotIn('{{',text)
 def test_keep_third_page_for_single_person(self):
  data=copy.deepcopy(self.data);data['authors']=data['authors'][:1];data['has_extra_documents']=False
  doc,_=self.export(data)
  text=''.join(doc.xpath('//w:t/text()',namespaces=NS))
  self.assertIn('OTHER AUTHOR',text)
  self.assertIn('OTHER APPLICANT',text)
  self.assertIn('OTHER DOCUMENTS',text)
  self.assertNotIn('{{',text)
 def test_receiving_column_matches_source_independently(self):
  expected=[True]*6+[False,False]+[True]*3+[False]*4
  data=copy.deepcopy(self.data)
  self.assertEqual(data.get('receiving_checks'),expected)
  doc,_=self.export(data)
  marks=[core.p_text(p).strip()=='☒' for p in doc.iter('{'+W+'}p') if core.p_text(p).strip() in ('☐','☒')]
  self.assertEqual(marks,expected)
 def test_single_author_source_receiving_column(self):
  source=next((FIXTURE_ROOT/'softip_design_filing_20261024/source').glob('3-2026-02879*.pdf'))
  data=core.parse_pdf(source)
  self.assertEqual(data.get('receiving_checks'),[True]*6+[False,False,True]+[False]*6)

if __name__=='__main__':unittest.main(verbosity=2)
