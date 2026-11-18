from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
from pathlib import Path
import json,re,sys,zipfile
from lxml import etree as E
import test_full_app as api

def run(port,label):
 root=Path(__file__).resolve().parent;out=root/'qa'/label;out.mkdir(parents=True,exist_ok=True)
 html=api.req(f'http://127.0.0.1:{port}/').decode()
 base=re.search(r"\bdesign_filing:\{title:'[^']*',url:'(http://127\.0\.0\.1:\d+)/'",html)[1]
 api.req(base+'/api/field-suggestion',{'field_vn':''},expected=400)
 first=api.req(base+'/api/field-suggestion',{'field_vn':'Dùng để chứa các chi tiết nhỏ','refresh':True})
 assert first['field_en']=='Used to hold small parts' and first['source']=='glossary'
 second=api.req(base+'/api/field-suggestion',{'field_vn':'Dùng để bảo vệ vùng đầu người sử dụng','refresh':True})
 assert second['field_en']=='Used to protect the user’s head'
 vn='Dùng để bảo quản và vận chuyển dụng cụ y tế'
 model=api.req(base+'/api/field-suggestion',{'field_vn':vn,'refresh':True})
 assert model['field_en'] and model['source']=='offline-model' and not model['field_en'].isupper()
 assert api.req(base+'/api/title-suggestion',{'title_vn':'quạt trần'})['title_en']=='CEILING FAN'
 source=next((FIXTURE_ROOT/'softip_design_filing_20261024/source').glob('3-2026-02879*.pdf'))
 parsed=api.parse(base,source);data=parsed['data'];assert data['field_en'] and data['field_en_suggested']
 profiles=api.req(base+'/api/defaults')['recipients'];data.update(profiles[data['recipient_profile']])
 data.update(field_vn=vn,field_en=model['field_en'])
 result=api.req(base+'/api/generate',{'data':data,'upload_id':parsed['upload_id'],'output_dir':str(out/'generated')})
 application=next(Path(result['output_dir'])/f['name'] for f in result['files'] if '[EN]' in f['name'])
 with zipfile.ZipFile(application) as z:
  d=E.fromstring(z.read('word/document.xml'));text=''.join(d.xpath('//w:t/text()',namespaces=api.NS))
  assert model['field_en'] in text and 'OTHER AUTHOR' in text
 summary={'passed':True,'endpoint':base,'model_field_en':model['field_en'],'word_application':str(application),'cases':['empty-input','regenerate-after-Vietnamese-edit','glossary','offline-model','auto-fill-after-parse','Word-export']}
 (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),'utf8')
 print(json.dumps(summary,ensure_ascii=False,indent=2))

if __name__=='__main__':run(int(sys.argv[1]),sys.argv[2])
