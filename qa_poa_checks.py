import re
from lxml import etree as E
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
W=NS['w']

def document_poa(doc):
 result={};active=False
 for p in doc.iter('{'+W+'}p'):
  text=''.join(p.xpath('.//w:t/text()',namespaces=NS));lower=text.lower()
  ticks=[c=='☒' for c in text if c in '☐☒']
  ticks += [s.get('{'+W+'}char')=='F0FD' for s in p.findall('.//w:sym',NS) if s.get('{'+W+'}char') in ['F097','F0FD']]
  if 'power of attorney' in lower:active=True;assert len(ticks)==1;result['parent']=ticks[0]
  elif active and ('priority documents' in lower or 'documents certifying' in lower):break
  elif active and 'vietnamese translation' in lower:assert len(ticks)==1;result['translation']=ticks[0]
  elif active and ('original to follow' in lower or 'original will follow' in lower):
   assert len(ticks)==2;result['copy'],result['follows']=ticks
  elif active and 'original filed with application' in lower:
   assert len(ticks)==1;result['previous']=ticks[0]
   n=re.search(r'\b[123]-\d{4}-\d{5,6}\b',text);result['reference']=n[0] if n else ''
  elif active and lower.strip('☐☒ ').startswith('original'):
   assert len(ticks)==1;result['original']=ticks[0]
 assert set(result)=={'parent','translation','original','copy','follows','previous','reference'},result
 return result

def expected(case):
 none={'parent':False,'translation':False,'original':False,'copy':False,'follows':False,'previous':False,'reference':''}
 references={'3-2026-00428':'3-2021-00341','3-2026-02879':'3-2026-02820','3-2026-02882':'3-2026-02820','2-2026-01102':'1-2026-03056'}
 if case in references:return dict(none,parent=True,copy=True,previous=True,reference=references[case])
 if case in ['1-2026-03960','1-2026-04999']:return dict(none,parent=True,copy=True,follows=True)
 return none
