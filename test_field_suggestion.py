from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
from title_suggestion import TitleSuggester

class FieldSuggestionTests(unittest.TestCase):
 def engine(self):
  engine=TitleSuggester()
  engine.tokenizer=SimpleNamespace(encode=lambda text,out_type:text.split(),decode=lambda tokens:' '.join(tokens))
  engine.translator=SimpleNamespace(translate_batch=Mock(return_value=[SimpleNamespace(hypotheses=[['Used','to','hold','small','parts']])]))
  return engine
 def test_field_glossary(self):
  engine=self.engine()
  result=engine.suggest_field('Dùng để bảo vệ vùng đầu người sử dụng')
  self.assertEqual(result['field_en'],'Used to protect the user’s head')
  self.assertTrue(result['suggested'])
  engine.translator.translate_batch.assert_not_called()
 def test_model_keeps_sentence_case_and_refresh_bypasses_cache(self):
  engine=self.engine();vn='Dùng để bảo quản các bộ phận nhỏ'
  self.assertEqual(engine.suggest_field(vn)['field_en'],'Used to hold small parts')
  engine.translator.translate_batch.return_value=[SimpleNamespace(hypotheses=[['Used','to','store','small','parts']])]
  self.assertEqual(engine.suggest_field(vn)['field_en'],'Used to hold small parts')
  self.assertEqual(engine.suggest_field(vn,refresh=True)['field_en'],'Used to store small parts')
 def test_title_behavior_is_preserved_and_cache_is_separate(self):
  engine=self.engine();vn='Dùng để bảo quản các bộ phận nhỏ'
  self.assertEqual(engine.suggest(vn)['title_en'],'USED TO HOLD SMALL PARTS')
  self.assertEqual(engine.suggest_field(vn)['field_en'],'Used to hold small parts')
  self.assertEqual(engine.suggest('quạt trần')['title_en'],'CEILING FAN')
 def test_missing_or_oversized_input_rejected(self):
  for vn in ['',None,' '*3,'a'*2001]:
   with self.subTest(vn=str(vn)[:10]),self.assertRaises(ValueError):self.engine().suggest_field(vn)

if __name__=='__main__':unittest.main(verbosity=2)
