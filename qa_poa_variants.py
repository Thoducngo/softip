from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
"""Synthetic checkbox/export coverage; these are not customer-ready documents."""
from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile
import sys,json
from lxml import etree as E
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'app'))
import filing_core as patent,design_filing_core as design
from qa_poa_checks import document_poa

out=ROOT/'qa/synthetic-poa';out.mkdir(parents=True,exist_ok=True)
entries=fixture_json(FIXTURE_ROOT/'softip_filing_exe_20261023/inputs.json')
variants={
 'none':dict(parent=False,translation=False,original=False,copy=False,follows=False,previous=False,reference=''),
 'original_translation':dict(parent=True,translation=True,original=True,copy=False,follows=False,previous=False,reference=''),
 'copy_follow':dict(parent=True,translation=False,original=False,copy=True,follows=True,previous=False,reference=''),
 'copy_previous':dict(parent=True,translation=False,original=False,copy=True,follows=False,previous=True,reference='1-2025-01234'),
}
results=[]
for kind,case in [('patent','1-2026-03960'),('utility','2-2026-01102')]:
 source=next(Path(x['local']) for x in entries if x['case']==case)
 for name,flags in variants.items():
  data=patent.FilingData(source_pdf=str(source),application_no=case,filing_date='01 November 2026',title_en='QA SYNTHETIC POA CHECKBOX TEST',applicant_name='QA TEST',inventor_name='QA TEST')
  for attr,key in [('has_power_of_attorney','parent'),('has_poa_translation','translation'),('has_poa_original','original'),('has_poa_copy','copy'),('poa_original_will_follow','follows'),('poa_original_filed_before','previous'),('poa_original_application_no','reference')]:setattr(data,attr,flags[key])
  data.poa_translation_pages='03' if flags['translation'] else ''
  doc=patent.generate_english_application(data,out/kind/name)
  with ZipFile(doc) as z:xml=E.fromstring(z.read('word/document.xml'))
  assert document_poa(xml)==flags,(kind,name,document_poa(xml))
  if flags['translation']:
   paragraphs=[''.join(p.xpath('.//w:t/text()',namespaces=design.NS)) for p in xml.findall('.//w:p',design.NS)]
   at=next(i for i,t in enumerate(paragraphs) if 'Power of Attorney' in t)
   translation=next(t for t in paragraphs[at+1:] if 'Vietnamese translation' in t)
   assert 'including 03 page(s)' in translation,translation
  results.append({'kind':kind,'variant':name,'file':str(doc),'result':'PASS'})
source=next((FIXTURE_ROOT/'softip_design_filing_20261024/source').glob('3-2026-02879*.pdf'))
base=design.parse_pdf(source);profiles=json.loads((design.TEMPLATES/'recipient_profiles.json').read_text('utf8'));base.update(profiles[base['recipient_profile']])
for name,flags in variants.items():
 data=deepcopy(base)
 for attr,key in [('has_poa','parent'),('poa_translation','translation'),('poa_original','original'),('poa_copy','copy'),('poa_follows','follows'),('poa_previous','previous'),('poa_previous_application','reference')]:data[attr]=flags[key]
 data['poa_translation_pages']='03' if flags['translation'] else ''
 doc=design.generate_documents(data,source,out/'design'/name)[0]
 with ZipFile(doc) as z:xml=E.fromstring(z.read('word/document.xml'))
 assert document_poa(xml)==flags,(name,document_poa(xml))
 if flags['translation']:assert 'Vietnamese translation: 03 pages' in ''.join(xml.xpath('//w:t/text()',namespaces=design.NS))
 results.append({'kind':'design','variant':name,'file':str(doc),'result':'PASS'})
(out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')
print('12 synthetic POA export variants passed')
