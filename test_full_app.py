from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
"""Black-box read/preview/export/download checks against the shipped UI's services."""
from pathlib import Path
import argparse,base64,hashlib,io,json,re,runpy,sys,time,traceback,urllib.request,urllib.error,uuid,zipfile
from lxml import etree as E
ROOT=Path(__file__).resolve().parent
WORK=FIXTURE_ROOT
sys.path.insert(0,str(ROOT/'app'))
import filing_core,publication_core,granting_core,invitation_core,design_filing_core,grant_parser
from app_version import APP_VERSION
from test_new_regressions import validate_record
from qa_poa_checks import document_poa,expected as expected_poa
EXPECTED_DESIGN=runpy.run_path(str(WORK/'softip_design_filing_20261024/test_design_filing.py'))['EXPECTED']
EXPECTED_INV=runpy.run_path(str(WORK/'softip_invitation_patent_20261025/test_all.py'))
# Historical fixture scripts insert their own source folders. Keep the tested
# release first for every lazy import made by a running request handler.
sys.path.insert(0,str(ROOT/'app'))
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))
NS={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}

def req(url,value=None,raw=None,kind=None,expected=200):
    if value is not None:raw=json.dumps(value,ensure_ascii=False).encode('utf8');kind='application/json'
    headers={'Content-Type':kind} if kind else {}
    try:
        with OPENER.open(urllib.request.Request(url,data=raw,headers=headers),timeout=240) as r:code=r.status;body=r.read()
    except urllib.error.HTTPError as e:code=e.code;body=e.read()
    assert code==expected,(url,code,body[:600])
    return json.loads(body) if body.startswith(b'{') else body

def multipart(base,path,field='pdf',files=None):
    boundary=uuid.uuid4().hex;body=b''
    for name,raw in files or [(path.name,path.read_bytes())]:
        body+=(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()+raw+b'\r\n'
    body+=f'--{boundary}--\r\n'.encode()
    return req(base,raw=body,kind='multipart/form-data; boundary='+boundary)

def parse(base,path,multipart_form=False):
    if multipart_form:return multipart(base+'/api/parse',path)
    return req(base+'/api/parse',{'filename':path.name,'data_url':'data:application/pdf;base64,'+base64.b64encode(path.read_bytes()).decode()})

def doc_text(raw):
    if raw.startswith(bytes.fromhex('D0CF11E0A1B11AE1')):return ''
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.testzip() is None
        text=[]
        for name in z.namelist():
            if name.startswith('word/') and name.endswith('.xml'):
                x=E.fromstring(z.read(name));text+=[''.join(p.xpath('.//w:t/text()',namespaces=NS)) for p in x.xpath('//w:p',namespaces=NS)]
        value=' '.join(text);assert '{{' not in value
        return value

def run(port,label,only=None):
    out=ROOT/'qa'/label;out.mkdir(parents=True,exist_ok=True)
    html=req(f'http://127.0.0.1:{port}/').decode()
    urls=dict(re.findall(r"\b(filing|publication|granting|design_granting|design_filing|invitation):\{title:'[^']*',url:'(http://127\.0\.0\.1:\d+)/'",html))
    assert len(set(urls.values()))==6 and html.count('data-workspace="')==12
    assert ('SoftIP '+APP_VERSION) in html and 'id="licenseGate"' in html
    assert req(f'http://127.0.0.1:{port}/api/license-status')['valid']
    (out/'endpoints.json').write_text(json.dumps(urls,indent=2),'utf8')
    results=json.loads((out/'results.json').read_text('utf8')) if only and (out/'results.json').exists() else []
    manifest=json.loads((out/'documents.json').read_text('utf8')) if only and (out/'documents.json').exists() else []
    before={}
    def record(name,func):
        if only and not re.search(only,name):return
        results[:]=[r for r in results if r['name']!=name]
        start=time.monotonic()
        try:
            details=func() or {};results.append({'name':name,'status':'PASS','seconds':round(time.monotonic()-start,2),**details});print(name,'PASS',flush=True)
        except Exception as e:
            results.append({'name':name,'status':'FAIL','error':str(e),'traceback':traceback.format_exc()});print(name,'FAIL',str(e)[:300],flush=True)
        (out/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),'utf8')
    def export(base,module,case,data,parsed,source,extra=None):
        if only:manifest[:]=[d for d in manifest if d['module']!=module or d['case']!=case]
        dest=out/'generated'/module/case
        payload={'data':data,'output_dir':str(dest),'overwrite':False}
        if module=='granting':payload={**data,'upload_id':parsed['upload_id'],'output_dir':str(dest)}
        elif module in ['design_filing','invitation']:payload['upload_id']=parsed['upload_id']
        if extra:payload.update(extra)
        generated=req(base+'/api/generate',payload);assert len(generated['files'])==2
        texts=[]
        for item in generated['files']:
            path=Path(generated.get('output_dir') or dest)/item['name']
            download=item.get('download') or item.get('url') or '/download?id='+item['id']
            raw=req(base+download);assert raw==path.read_bytes();text=doc_text(raw);texts.append(text)
            if module in ['filing','design_filing'] and '[EN]' in item['name']:
                with zipfile.ZipFile(io.BytesIO(raw)) as package:
                    doc=E.fromstring(package.read('word/document.xml'))
                    actual=document_poa(doc)
                    assert actual==expected_poa(case),(case,actual,expected_poa(case))
            if text:assert data.get('application_no','') in text
            manifest.append({'module':module,'case':case,'source':str(source),'file':str(path),'download_url':base+download,'sha256':hashlib.sha256(raw).hexdigest()})
        (out/'documents.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf8')
        return generated,texts,payload
    filing_entries=fixture_json(WORK/'softip_filing_exe_20261023/inputs.json')
    pub_entries=fixture_json(WORK/'softip_publication_granting_exe_20261023/inputs.json')
    for entry in filing_entries:
        def check(entry=entry):
            path=Path(entry['local']);before[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
            parsed=parse(urls['filing'],path);data=parsed['data'];assert not validate_record(entry['case'],data)
            data.update(yr_ref='QA SOFTIP 2.0',or_ref='QA-20261025');data['title_en']=data.get('title_en') or 'QA INTERNAL TRANSLATION'
            generated,texts,payload=export(urls['filing'],'filing',entry['case'],data,parsed,path)
            for field in ('representative_phone','representative_email'):
                assert data[field] and data[field] in texts[0], (entry['case'],field,data.get(field))
            req(urls['filing']+'/api/generate',payload,expected=409)
            for inventor in data['inventors']:assert inventor['name'] in texts[0]
            return {'case':entry['case'],'module':'filing','kind':data['application_type'],'files':2}
        record('Filing '+entry['case'],check)
    for entry in [x for x in pub_entries if x['real'] or x['case']=='fixture-utility-publication']:
        def check(entry=entry):
            path=Path(entry['local']);module=entry['module'];base=urls[module];before[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
            parsed=parse(base,path,module=='granting');data=parsed['data'];assert data['application_no'] and data['title_vn'] and (data.get('filing_date') or data.get('filing_date_numeric'))
            data.update(yr_ref='QA SOFTIP 2.0',or_ref='QA-20261025');data['title_en']=data.get('title_en') or 'QA INTERNAL TRANSLATION'
            if module=='publication' and data.get('publication_type')!='industrial_design':data['abstract_en']=data.get('abstract_en') or 'QA INTERNAL ABSTRACT FOR SOFTWARE TEST ONLY.'
            if not entry['real']:
                from PIL import Image,ImageDraw
                image=Image.new('RGB',(320,180),'white');ImageDraw.Draw(image).rectangle((20,20,300,160),outline='black',width=3);buf=io.BytesIO();image.save(buf,format='PNG')
                data['figure_image_data_url']='data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode()
            generated,texts,payload=export(base,module,entry['case'],data,parsed,path)
            if entry['case']=='real-utility-4933':assert any('remaining valid for 10 years' in t for t in texts)
            if entry['case']=='real-patent-58774':assert any('remaining valid for 20 years' in t for t in texts)
            if module=='publication':req(base+'/api/generate',payload,expected=409)
            if module=='granting':
                first_hashes={str(Path(generated['output_dir'])/f['name']):hashlib.sha256((Path(generated['output_dir'])/f['name']).read_bytes()).hexdigest() for f in generated['files']}
                repeated=req(base+'/api/generate',{**payload,'yr_ref':'QA SECOND EXPORT'})
                assert repeated['output_dir']!=generated['output_dir']
                assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in first_hashes.items())
            return {'case':entry['case'],'module':module,'files':2,'real':entry['real']}
        record(entry['module']+' '+entry['case'],check)
    base=urls['design_filing'];profiles=req(base+'/api/defaults')['recipients']
    assert len(profiles)==9 and not any(k.endswith('_template') for k in profiles)
    for source in sorted((WORK/'softip_design_filing_20261024/source').glob('*.pdf')):
        def check(source=source):
            before[str(source)]=hashlib.sha256(source.read_bytes()).hexdigest()
            routed=parse(urls['filing'],source);assert routed['route_kind']=='industrial_design'
            parsed=parse(base,source);data=parsed['data'];case=data['application_no'];expected=EXPECTED_DESIGN[case]
            for key,value in expected.items():
                if key not in ['names','applicant']:assert data[key]==value,(case,key,data[key],value)
            assert [x['name'] for x in data['authors']]==expected['names']
            assert data['template_family']=='current';data['template_family']='classic'
            data.update(profiles[data['recipient_profile']],yr_ref='QA SOFTIP 2.0',or_ref='QA-20261025');data.pop('reviewed',None)
            generated,texts,payload=export(base,'design_filing',case,data,parsed,source)
            assert all(x['name'] in texts[0] for x in data['authors'])
            raw=Path(generated['output_dir'])/generated['files'][0]['name']
            with zipfile.ZipFile(raw) as z:
                xml=E.fromstring(z.read('word/document.xml'));contacts=[p for p in xml.xpath('//w:p',namespaces=NS) if ''.join(p.xpath('.//w:t/text()',namespaces=NS)).startswith(('Tel:','Tel.:')) and 'havip.com.vn' in ''.join(p.xpath('.//w:t/text()',namespaces=NS))]
                assert contacts and contacts[0].xpath('./w:pPr/w:jc/@w:val',namespaces=NS)==['left']
                assert 'FOR INDUSTRIAL DESIGN REGISTRATION' in ''.join(xml.xpath('//w:t/text()',namespaces=NS))
                assert b'Target="media/design-filing-barcode.png"' in z.read('word/_rels/document.xml.rels')
                assert b'Target="media/d03-barcode.png"' not in z.read('word/_rels/document.xml.rels')
                number=next(p for p in xml.xpath('//w:p',namespaces=NS) if ''.join(p.xpath('.//w:t/text()',namespaces=NS)).strip()==case)
                assert number.xpath('./w:pPr/w:jc/@w:val',namespaces=NS)==['center']
                text=''.join(xml.xpath('//w:t/text()',namespaces=NS))
                assert all(label in text for label in ['OTHER APPLICANT','OTHER AUTHOR','OTHER DOCUMENTS'])
                receiving=[''.join(p.xpath('.//w:t/text()',namespaces=NS)).strip() for p in xml.xpath('//w:p',namespaces=NS)]
                receiving=[value=='☒' for value in receiving if value in ('☐','☒')]
                assert receiving==data['receiving_checks'] and any(receiving)
            req(base+'/api/generate',{**payload,'data':{**data,'source_sha256':'bad'}},expected=400)
            return {'case':case,'module':'design_filing','files':2,'route':'PASS','template_and_contact_alignment':'PASS'}
        record('Design Filing '+source.stem,check)
    real_utility=(FIXTURE_ROOT/'softip_invitation_patent_20261025/source/2-2023-00728 [VIE] Notification of paying granting fee.pdf')
    for source in list((WORK/'softip_invitation_patent_20261025/source').glob('*.pdf'))+list((WORK/'softip_invitation_20261025/source').glob('*.pdf'))+[real_utility]:
        def check(source=source):
            base=urls['invitation'];before[str(source)]=hashlib.sha256(source.read_bytes()).hexdigest()
            parsed=parse(base,source);data=parsed['data'];case=data['application_no'];design=data['application_kind']=='industrial_design'
            expected = ({'application_kind':'utility_solution','notification_no':'140133/SHTT-SC.IP',
                         'filing_date':'20/11/2023','notification_date':'22/08/2026',
                         'total_fee':'650000','deadline_date':'22/11/2026',
                         'title_vn':'MÁY PHAY HAI ĐẦU CHỐNG LỆCH'} if case=='2-2023-00728'
                        else EXPECTED_INV['DESIGN_EXPECTED'][case] if design else EXPECTED_INV['EXPECTED'][case])
            for key,value in expected.items():assert data[key]==value,(case,key,data[key],value)
            profiles=req(base+'/api/defaults')['recipients'];profile='beijing_wenyuan' if case.startswith('2-') else 'global_ip' if not design else 'fujimoto' if case.endswith('00768') else 'fukami' if case.endswith('02835') else 'pintas'
            data.update(profiles[profile],recipient_profile=profile,yr_ref='QA SOFTIP 2.0',or_ref='QA-20261025')
            data['title_en']=data.get('title_en') or 'QA INTERNAL TRANSLATION'
            if data.get('examiner_name_en') and not data.get('examiner_division_en'):data['examiner_division_en']='QA REVIEW DIVISION'
            generated,texts,payload=export(base,'invitation',case,data,parsed,source)
            assert data['notification_no'] in texts[0] and data['recipient_name'] in texts[1]
            req(base+'/api/generate',{**payload,'data':{**data,'total_fee':'1'}},expected=400)
            return {'case':case,'module':'invitation','kind':data['application_kind'],'files':2,'fee_validation':'PASS'}
        record('Invitation '+source.stem,check)
    for case in ['42392','45341']:
        def check(case=case):
            base=urls['design_granting'];source=next((WORK/'softip_design_granting_20261024/source').glob(case+'*.pdf'))
            before[str(source)]=hashlib.sha256(source.read_bytes()).hexdigest();parsed=parse(base,source,True);data=parsed['data']
            assert data['layout']==('classic' if case=='42392' else 'detail'),(case,data['layout'])
            reviewed=json.loads((WORK/'softip_design_granting_20261024/qa'/f'{case}-reviewed.json').read_text('utf8'))
            for key in ['patent_no','application_no','decision_no','filing_date','grant_date','title_vn','title_en','owner_name','owner_address','authors','embodiments','photos_count']:assert data[key]==reviewed[key],key
            for key in reviewed:
                if key.startswith('recipient_') or key in ['signatory','locarno_edition','yr_ref','or_ref','report_date']:data[key]=reviewed[key]
            images=req(base+'/api/source-pages',{'upload_id':parsed['upload_id'],'pages':'3-7' if case=='42392' else '4-15'})['drawings'];assert len(images)==(5 if case=='42392' else 12)
            assert req(base+'/api/thumb?id='+images[0]['id']).startswith(b'\xff\xd8')
            assert req(base+'/api/drawing?id='+images[0]['id']).startswith(b'\x89PNG')
            assert req(base+'/api/page?id='+parsed['upload_id']+'&page=1&width=600').startswith(b'\xff\xd8')
            for image in images:image['crop_top']=9 if case=='42392' else 0
            data.update(reviewed=True,drawings_reviewed=True,attach_to_report=True)
            generated,texts,payload=export(base,'design_granting',case,data,parsed,source,{'drawings':images})
            for f in generated['files']:
                with zipfile.ZipFile(Path(generated['output_dir'])/f['name']) as z:
                    assert len([n for n in z.namelist() if n.startswith('word/media/design-') and n not in ('word/media/design-barcode.png','word/media/design-original-barcode.png')])==len(images)
                    if case=='42392' and '[EN]' in f['name']:
                        from design_barcode import source_classic_barcode_png
                        assert z.read('word/media/design-original-barcode.png')==source_classic_barcode_png(source)
            if case=='42392':
                req(base+'/api/generate',{**payload,'data':{**data,'_source_upload_id':'invalid'}},expected=400)
            req(base+'/api/source-pages',{'upload_id':parsed['upload_id'],'pages':'0-3'},expected=400)
            dates=req(base+'/api/dates',{'filing_date':'29/02/2024','expiry_date':''});assert dates
            return {'case':case,'module':'design_granting','files':2,'drawing_pages':len(images),'appendix_and_crop':'PASS'}
        record('Design Granting '+case,check)
    # Page rendering, invalid PDFs and offline title suggestions for all six services.
    for name,base in urls.items():
        def check(name=name,base=base):
            assert '<html' in req(base).decode().lower()
            value=req(base+'/api/title-suggestion',{'title_vn':'QUẠT TRẦN'});assert value['title_en']=='CEILING FAN'
            value=req(base+'/api/title-suggestion',{'title_vn':'Hệ thống làm mát bằng nước'});assert value['title_en']=='WATER COOLING SYSTEM'
            req(base+'/api/title-suggestion',{'title_vn':''},expected=400)
            if name!='design_granting':
                req(base+'/api/parse',{'filename':'bad.pdf','data_url':'data:application/pdf;base64,YmFk'},expected=400)
                source=Path(filing_entries[0]['local']);preview=req(base+'/api/focus-preview',raw=source.read_bytes(),kind='application/pdf')
                assert preview['pages']==4
                image=req(base+'/api/focus-page?token='+preview['token']+'&page=1&width=600');assert image.startswith(b'\x89PNG')
                req(base+'/api/focus-page?token='+preview['token']+'&page=0',expected=400)
            return {'module':name,'preview_translation_invalid_input':'PASS'}
        record('Service '+name,check)
    def rejects_mixed():
        source=Path(next(e['local'] for e in pub_entries if e['case']=='fixture-multiple-cases'))
        req(urls['publication']+'/api/parse',{'filename':source.name,'data_url':'data:application/pdf;base64,'+base64.b64encode(source.read_bytes()).decode()},expected=400)
    record('Reject multiple publication cases',rejects_mixed)
    def same_names():
        for module,entries in [('filing',filing_entries[:2]),('publication',[e for e in pub_entries if e['real'] and e['module']=='publication'])]:
            stored=[]
            for entry in entries:
                path=Path(entry['local']);value=req(urls[module]+'/api/parse',{'filename':'scan.pdf','data_url':'data:application/pdf;base64,'+base64.b64encode(path.read_bytes()).decode()})
                stored.append((value['data']['source_pdf'],hashlib.sha256(path.read_bytes()).hexdigest()))
            assert stored[0][0]!=stored[1][0]
            assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in stored)
        return {'isolated_uploads':'PASS'}
    record('Same PDF filenames remain isolated',same_names)
    def prior_downloads():
        for item in manifest:
            assert hashlib.sha256(req(item['download_url'])).hexdigest()==item['sha256']
        return {'downloads_verified':len(manifest)}
    record('All earlier exports remain downloadable',prior_downloads)
    def multi_images():
        from PIL import Image
        image=Image.new('RGB',(200,200),'white');buffer=io.BytesIO();image.save(buffer,format='PNG')
        drawings=multipart(urls['design_granting']+'/api/drawings',None,'files',[('one.png',buffer.getvalue()),('two.png',buffer.getvalue())])['drawings']
        assert len(drawings)==2 and drawings[0]['id']!=drawings[1]['id']
        return {'multiple_image_attachments':'PASS'}
    record('Multiple drawing attachments',multi_images)
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in before.items())
    summary={'total':len(results),'passed':sum(r['status']=='PASS' for r in results),'failed':sum(r['status']=='FAIL' for r in results),'word_files':len(manifest),'source_pdfs_unchanged':len(before)}
    (out/'summary.json').write_text(json.dumps(summary,indent=2),'utf8');print(json.dumps(summary),flush=True)
    return summary

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--port',type=int,required=True);a.add_argument('--label',required=True);a.add_argument('--only');args=a.parse_args()
    result=run(args.port,args.label,args.only);sys.exit(bool(result['failed']))
