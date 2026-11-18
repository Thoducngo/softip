"""Export identical form data through both real frozen releases, then compare OOXML."""
from pathlib import Path
import base64,copy,hashlib,io,json,shutil,subprocess,tempfile,time,uuid,zipfile
from lxml import etree as E
import harness as h

FIX=h.REPO/'tests/fixtures'
CASES={
 'filing':next((FIX/'softip_filing_exe_20261023/inputs/2-2026-00536').glob('*.pdf')),
 'design_filing':next((FIX/'softip_design_filing_20261024/source').glob('3-2026-00428*.pdf')),
 'publication':next((FIX/'softip_publication_granting_exe_20261023/source').glob('1-2026-03055*.pdf')),
 'invitation':next((FIX/'softip_invitation_patent_20261025/source').glob('1-2023-09060*.pdf')),
 'granting':next((FIX/'softip_publication_granting_exe_20261023/source').glob('58774*.pdf')),
}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()

def parse(base,source,multipart=False):
    if not multipart:
        return h.req(base+'/api/parse',{'filename':source.name,'data_url':'data:application/pdf;base64,'+base64.b64encode(source.read_bytes()).decode()})
    boundary=uuid.uuid4().hex
    raw=(f'--{boundary}\r\nContent-Disposition: form-data; name="pdf"; filename="{source.name}"\r\nContent-Type: application/pdf\r\n\r\n').encode()+source.read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
    return h.req(base+'/api/parse',raw=raw,content_type='multipart/form-data; boundary='+boundary)

def generate(exe,version,root,golden=None):
    profile=root/('profile-'+version);env=h.bench.profile(profile)
    process=subprocess.Popen([str(exe),'--no-browser','--quiet'],cwd=exe.parent,env=env)
    outputs={};inputs={}
    try:
        identity,ready=h.wait_app(exe,version);assert ready['license_valid']
        for module,source in CASES.items():
            base=ready['urls'][module];parsed=parse(base,source,module=='granting')
            if golden is None:
                data=copy.deepcopy(parsed['data'])
                if module in ('design_filing','invitation'):
                    profiles=h.req(base+'/api/defaults')['recipients']
                    profile_id='fujimoto' if module=='design_filing' else 'global_ip'
                    data.update(profiles[profile_id],recipient_profile=profile_id)
                data.update(yr_ref='REGRESSION-2131',or_ref='REG-20261118',report_date='18/11/2026')
                if not data.get('title_en'):data['title_en']='QA INTERNAL TRANSLATION'
                if module=='publication' and not data.get('abstract_en'):data['abstract_en']='QA INTERNAL ABSTRACT FOR SOURCE COMPARISON'
                if module=='granting':
                    data.update(recipient_name='QA INTERNAL REGRESSION',recipient_address_1='SAME INPUT FOR BOTH RELEASES')
                if data.get('examiner_name_en') and not data.get('examiner_division_en'):data['examiner_division_en']='QA REVIEW DIVISION'
                # Both generations read the very same original file, not a
                # baseline temp path that would be removed after app shutdown.
                if 'source_pdf' in data:data['source_pdf']=str(source)
                inputs[module]=copy.deepcopy(data)
            else:data=copy.deepcopy(golden[module]);inputs[module]=copy.deepcopy(data)
            folder=root/('v'+version)/module
            body={'data':data,'output_dir':str(folder),'overwrite':False}
            if module in ('design_filing','invitation'):body['upload_id']=parsed['upload_id']
            if module=='granting':body={**data,'output_dir':str(folder),'upload_id':parsed['upload_id']}
            result=h.req(base+'/api/generate',body)
            files=[]
            for item in result['files']:
                path=Path(item.get('path') or Path(result.get('output_dir',folder))/item['name'])
                download=item.get('download') or item.get('url') or ('/download?id='+item['id'] if 'id' in item else None)
                if download:assert h.req(base+download)==path.read_bytes()
                assert path.is_file();files.append(str(path))
            assert len(files)==2;outputs[module]=files
            print(version,module,'exported',len(files),flush=True)
    finally:h.stop(exe)
    return outputs,inputs

def canonical_xml(raw):
    root=E.fromstring(raw)
    # Namespace-aware canonicalization changes serialization only. No rsid,
    # relationship, layout attribute or document text is discarded.
    return E.tostring(root,method='c14n')

def compare(a,b):
    with zipfile.ZipFile(a) as za,zipfile.ZipFile(b) as zb:
        assert za.testzip() is None and zb.testzip() is None
        main_a=canonical_xml(za.read('word/document.xml'));main_b=canonical_xml(zb.read('word/document.xml'))
        relations=lambda z:{n:canonical_xml(z.read(n)) for n in z.namelist() if n.endswith('.rels')}
        images=lambda z:{n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if n.startswith('word/media/')}
        ra,rb=relations(za),relations(zb);ia,ib=images(za),images(zb)
        root_a,root_b=E.fromstring(main_a),E.fromstring(main_b)
        ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
        text=lambda root:root.xpath('//w:t/text()',namespaces=ns)
        attribute_diffs=[];text_diffs=[]
        aa,bb=list(root_a.iter()),list(root_b.iter())
        for index,(left,right) in enumerate(zip(aa,bb)):
            if left.tag!=right.tag:
                attribute_diffs.append({'index':index,'structural_tag_change':True});continue
            if left.attrib!=right.attrib:
                attribute_diffs.append({'index':index,'tag':left.tag,'left':dict(left.attrib),'right':dict(right.attrib)})
            if left.text!=right.text:text_diffs.append({'index':index,'left':left.text,'right':right.text})
        return {'main_xml_equal':main_a==main_b,'relationships_equal':ra==rb,'image_hashes_equal':ia==ib,
            'strict_requested_parts_equal':main_a==main_b and ra==rb and ia==ib,
            'visible_text_equal':text(root_a)==text(root_b),'main_nodes':[len(aa),len(bb)],
            'relationship_differences':[n for n in sorted(set(ra)|set(rb)) if ra.get(n)!=rb.get(n)],
            'image_differences':[n for n in sorted(set(ia)|set(ib)) if ia.get(n)!=ib.get(n)],
            'attribute_differences':attribute_diffs[:40],'text_differences':text_diffs[:20],
            'image_hashes':ia,'core_properties_timestamps_ignored':True,'version_string_ignored':False}

def main():
    root=Path(tempfile.mkdtemp(prefix='sp31doc-'));(h.QA/'word_location.json').write_text(json.dumps({'root':str(root)}),encoding='utf-8')
    baseline_dir=root/'old';baseline_dir.mkdir();old=baseline_dir/'SoftIP.exe'
    shutil.copy2(Path(r'C:\Users\ADMIN\Documents\SoftIP\SoftIP.exe'),old)
    source_hashes={name:sha(path) for name,path in CASES.items()}
    before,golden=generate(old,'2.1.30',root)
    (h.QA/'word_golden_input.json').write_text(json.dumps(golden,ensure_ascii=False,indent=2),encoding='utf-8')
    after,actual=generate(h.FINAL/'SoftIP/SoftIP.exe','2.1.31',root,golden)
    assert golden==actual and all(sha(CASES[name])==digest for name,digest in source_hashes.items())
    # .doc report outputs remain .doc. Create separate read-only analysis copies
    # with Word COM, never replace an app-generated original file.
    docs=[p for paths in [*before.values(),*after.values()] for p in paths if Path(p).suffix.lower()=='.doc']
    manifest=root/'convert-doc.json';manifest.write_text(json.dumps(docs),encoding='utf-8')
    script=h.QA/'convert_doc_for_comparison.ps1'
    subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),'-Manifest',str(manifest)],check=True,timeout=180)
    results={}
    for module in CASES:
        old_files={Path(p).name:Path(p) for p in before[module]};new_files={Path(p).name:Path(p) for p in after[module]}
        assert set(old_files)==set(new_files)
        rows=[]
        for name,left in old_files.items():
            right=new_files[name];converted=left.suffix.lower()=='.doc'
            a=left.with_suffix('.analysis.docx') if converted else left;b=right.with_suffix('.analysis.docx') if converted else right
            value=compare(a,b);value.update(name=name,legacy_doc_analysis_conversion=converted,baseline=str(left),final=str(right))
            rows.append(value)
        results[module]={'case':CASES[module].name,'pdf_sha256':source_hashes[module],'same_form_input':True,
            'files':rows,'strict_equal':all(x['strict_requested_parts_equal'] for x in rows)}
        print(module,'strict_equal',results[module]['strict_equal'],flush=True)
    evidence={'root':str(root),'results':results,'original_source_pdfs_unchanged':True,'same_form_data':True}
    (h.QA/'word_comparison.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    target=h.FINAL/'Evidence/Word';target.mkdir(parents=True,exist_ok=True)
    for version in ('2.1.30','2.1.31'):shutil.copytree(root/('v'+version),target/('v'+version))
    shutil.copy2(h.QA/'word_comparison.json',h.FINAL/'Evidence/word_comparison.json')

if __name__=='__main__':main()
