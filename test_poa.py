from pathlib import Path
from types import SimpleNamespace
import sys,unittest
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
from filing_poa import read_poa
import design_filing_core as design

class POATests(unittest.TestCase):
 def test_patent_template_has_poa_reference_and_translation_count(self):
  with ZipFile(Path(__file__).resolve().parent/'app/templates/EN_Application_Filing_Template.docx') as z:
   xml=z.read('word/document.xml')
   self.assertTrue(b'{{POA_ORIGINAL_APPLICATION_NO}}' in xml)
   self.assertTrue(b'{{POA_TRANSLATION_PAGES}}' in xml)
 def read(self,text,right='X\nX\nX'):
  return read_poa([SimpleNamespace(text=text+'\n'+right,tables=[[[text,right]]],words=[],width=595)])
 def test_copy_previous_does_not_imply_follows(self):
  p=self.read('CÁC TÀI LIỆU CÓ TRONG ĐƠN\nX Văn bản uỷ quyền bằng Tiếng Việt\nbản dịch tiếng Việt, gồm ... trang\nbản gốc\nX bản sao( bản gốc sẽ nộp sau\nX bản gốc đã nộp theo đơn số: 1-2026-03056)\nTài liệu chứng minh quyền ưu tiên')
  self.assertTrue(p['has_power_of_attorney']);self.assertTrue(p['has_poa_copy'])
  self.assertTrue(p['poa_original_filed_before']);self.assertFalse(p['poa_original_will_follow'])
  self.assertFalse(p['has_poa_original']);self.assertEqual(p['poa_original_application_no'],'1-2026-03056')
 def test_follow_checked_on_same_line_as_copy(self):
  p=self.read('X Văn bản uỷ quyền\nbản gốc\nX bản sao( X bản gốc sẽ nộp sau\nbản gốc đã nộp theo đơn số: ...)')
  self.assertTrue(p['has_poa_copy']);self.assertTrue(p['poa_original_will_follow']);self.assertFalse(p['poa_original_filed_before'])
 def test_no_left_ticks_not_inferred_from_right_column(self):
  p=self.read('Văn bản uỷ quyền\nbản dịch tiếng Việt, gồm ... trang\nbản gốc\nbản sao( bản gốc sẽ nộp sau\nbản gốc đã nộp theo đơn số: ...)')
  self.assertFalse(any(p[k] for k in ['has_power_of_attorney','has_poa_translation','has_poa_original','has_poa_copy','poa_original_will_follow','poa_original_filed_before']))
 def test_original_and_translation_pages(self):
  p=self.read('☒ Văn bản uỷ quyền\n☒ bản dịch tiếng Việt, gồm 03 trang\n☒ bản gốc\n☐ bản sao( ☐ bản gốc sẽ nộp sau\n☐ bản gốc đã nộp theo đơn số: ...)')
  self.assertTrue(p['has_poa_original']);self.assertTrue(p['has_poa_translation']);self.assertEqual(p['poa_translation_pages'],'03')
  self.assertFalse(p['has_poa_copy'])
 def test_no_tick_crosses_a_newline(self):
  p=self.read('Văn bản uỷ quyền\nX\nbản gốc\nbản sao(\nX\nbản gốc sẽ nộp sau')
  self.assertFalse(p['has_poa_original']);self.assertFalse(p['poa_original_will_follow'])
 def test_suboptions_are_not_gated_or_normalized(self):
  p=self.read('Văn bản uỷ quyền\nX bản sao( X bản gốc sẽ nộp sau\nX bản gốc đã nộp theo đơn số: 1-2026-03056)')
  self.assertFalse(p['has_power_of_attorney'])
  self.assertTrue(p['has_poa_copy']);self.assertTrue(p['poa_original_will_follow']);self.assertTrue(p['poa_original_filed_before'])
 def test_design_generation_does_not_override_source_poa(self):
  data={'filing_date':'01/01/2026','report_date':'01/01/2026','authors':[],'applicants':[],'poa_copy':True,'poa_follows':False,'poa_previous':True,'poa_previous_application':'3-2026-02820'}
  values=design._values(data,'current')
  self.assertFalse(values['poa_follows']);self.assertTrue(values['poa_previous']);self.assertEqual(values['poa_previous_application'],'3-2026-02820')

if __name__=='__main__':unittest.main(verbosity=2)
