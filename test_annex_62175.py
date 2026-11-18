from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
from pathlib import Path
import argparse,hashlib,json,re,sys,uuid,zipfile
ROOT=Path(__file__).resolve().parent
FIXTURES=FIXTURE_ROOT/'softip_v2_1_9_reference_layout_20261029'
sys.path.insert(0,str(ROOT/'app'))
import test_full_app as full
from lxml import etree as E
NS=full.NS
def upload(base,upload_id,role,path,expected=200,raw=None,name=None):
    boundary=uuid.uuid4().hex;body=b''
    for key,value in [('upload_id',upload_id),('role',role)]:
        body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n').encode()
    body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name or path.name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()+(raw if raw is not None else path.read_bytes())+b'\r\n'
    body+=f'--{boundary}--\r\n'.encode()
    return full.req(base+'/api/attachment',raw=body,kind='multipart/form-data; boundary='+boundary,expected=expected)

def run(port,label):
    out=ROOT/'qa'/label;out.mkdir(exist_ok=True)
    html=full.req(f'http://127.0.0.1:{port}/').decode()
    base=re.search(r"granting:\{title:'[^']*',url:'(http://127\.0\.0\.1:\d+)/'",html)[1]
    parsed=full.parse(base,FIXTURES/'source/Patent No. 62175.pdf',True)
    data=parsed['data'];data.update(title_en=(FIXTURES/'qa/user-title.txt').read_text('utf8'),recipient_name='QA INTERNAL')
    fixtures=FIXTURES/'source/annex-tests';before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in fixtures.iterdir() if p.is_file()}
    cases=[('text-figure-word',{'figure':'figure.png','specification':'specification.docx'},True,5),
           ('word-abstract-word-spec',{'abstract':'abstract.docx','figure':'figure.png','specification':'specification.docx'},False,5),
           ('text-pdf-figure-pdf-spec',{'figure':'figure.pdf','specification':'specification.pdf'},True,5),
           ('pdf-summary-only',{'abstract':'abstract.pdf'},False,3),
           ('text-figure-legacy-doc',{'figure':'figure.png','specification':'specification.doc'},True,5),
           ('spec-only',{'specification':'specification.docx'},False,5)]
    results=[];manifest=[]
    for name,files,typed,pages in cases:
        ids={role:upload(base,parsed['upload_id'],role,fixtures/file)['id'] for role,file in files.items()}
        value={**data,'abstract_text':'A mounting structure (100) supports a motor (200) inside an air cleaner. The housing includes curved retaining portions.' if typed else '',
               'figure_caption':'FIG. 2','figure_max_cm':'8.5','attachment_ids':ids,'upload_id':parsed['upload_id'],'output_dir':str(out/'generated'/name)}
        generated=full.req(base+'/api/generate',value)
        english=None
        for item in generated['files']:
            path=Path(generated['output_dir'])/item['name'];raw=full.req(base+'/download?id='+item['id']);assert raw==path.read_bytes()
            text=full.doc_text(raw)
            if '[EN]' in path.name:
                english=path
                if files.get('specification') in ('specification.docx','specification.doc'):assert 'Editable specification text' in text
                if files.get('abstract')=='abstract.docx':assert 'ABSTRACT FILE FOR ANNEX TEST' in text
                if typed:assert 'A mounting structure (100)' in text
                with zipfile.ZipFile(path) as z:
                    doc=E.fromstring(z.read('word/document.xml'))
                    assert not any('SOFTIP_' in str(v) for n in doc.iter() for v in n.attrib.values())
                    assert doc.xpath('//w:sectPr',namespaces=NS)[0].find('w:pgBorders',NS) is not None
            manifest.append({'case':name,'file':str(path),'expected_pages':pages if '[EN]' in path.name else 1,'typed':typed,'files':files})
        assert english
        results.append({'name':name,'status':'PASS','english':str(english),'expected_pages':pages,'word_files':2})
        print(name,'PASS',flush=True)
    upload(base,parsed['upload_id'],'abstract',fixtures/'invalid-summary.pdf',expected=400)
    upload(base,parsed['upload_id'],'figure',fixtures/'invalid-summary.pdf',expected=400)
    upload(base,'missing-pdf','figure',fixtures/'figure.png',expected=400)
    upload(base,parsed['upload_id'],'figure',fixtures/'figure.png',expected=400,name='bad.exe')
    upload(base,parsed['upload_id'],'abstract',fixtures/'abstract.pdf',expected=400,raw=b'%PDF-broken')
    abstract=upload(base,parsed['upload_id'],'abstract',fixtures/'abstract.docx')['id']
    common={**data,'upload_id':parsed['upload_id'],'output_dir':str(out/'invalid-output')}
    full.req(base+'/api/generate',{**common,'attachment_ids':{'abstract':abstract},'abstract_text':'duplicate'},expected=400)
    full.req(base+'/api/generate',{**common,'attachment_ids':{'specification':abstract}},expected=400)
    other=full.parse(base,FIXTURES/'source/Patent No. 62175.pdf',True)
    full.req(base+'/api/generate',{**common,'upload_id':other['upload_id'],'attachment_ids':{'abstract':abstract}},expected=400)
    overflow=full.req(base+'/api/generate',{**common,'abstract_text':('A very long abstract paragraph containing editable text. '*500)},expected=400)
    assert 'vượt quá trang 3' in overflow['error'],overflow
    assert not list((out/'invalid-output').glob('*/'))
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in before.items())
    summary={'valid_cases':len(results),'passed':len(results),'invalid_cases_passed':9,'source_attachments_unchanged':True,'word_files':len(manifest)}
    (out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')
    (out/'documents.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf8')
    (out/'summary.json').write_text(json.dumps(summary,indent=2),'utf8');print(summary)
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,required=True);parser.add_argument('--label',required=True);a=parser.parse_args();run(a.port,a.label)
