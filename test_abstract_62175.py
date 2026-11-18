from fixture_support import FIXTURES as FIXTURE_ROOT, fixture_json
from pathlib import Path
import argparse,json,re,hashlib,zipfile
from lxml import etree as E
import test_full_app as full
ROOT=Path(__file__).resolve().parent;FIXTURES=FIXTURE_ROOT/'softip_v2_1_9_reference_layout_20261029';NS=full.NS
def run(port,label):
    out=ROOT/'qa'/label;out.mkdir(exist_ok=True)
    html=full.req(f'http://127.0.0.1:{port}/').decode()
    base=re.search(r"granting:\{title:'[^']*',url:'(http://127\.0\.0\.1:\d+)/'",html)[1]
    entries=fixture_json(FIXTURE_ROOT/'softip_publication_granting_exe_20261023/inputs.json')
    sources=[FIXTURES/'source/Patent No. 62175.pdf']+[Path(next(e['local'] for e in entries if e['case']==case))for case in ['real-patent-58774','real-utility-4933']]
    results=[];files=[]
    for source in sources:
        parsed=full.parse(base,source,True);data=parsed['data'];number=data['patent_no']
        if number=='62175':data['title_en']=(FIXTURES/'qa/user-title.txt').read_text('utf8')
        for typed in ([False,True] if number=='62175' else [False]):
            data['abstract_text']='The present invention relates to a mounting structure (100) for mounting a motor (200) in an air purifier.' if typed else ''
            result=full.req(base+'/api/generate',{**data,'upload_id':parsed['upload_id'],'output_dir':str(out/'generated')})
            for item in result['files']:
                p=Path(result['output_dir'])/item['name'];raw=full.req(base+'/download?id='+item['id']);assert raw==p.read_bytes()
                if '[EN]' not in p.name:continue
                with zipfile.ZipFile(p) as archive:
                    root=E.fromstring(archive.read('word/document.xml'));body=root.find('w:body',NS)
                    texts=root.xpath('//w:t/text()',namespaces=NS);assert texts.count('Abstract')==1
                    assert any('(21)' in ''.join(c.xpath('.//w:t/text()',namespaces=NS)) for c in body),'Real INID 21 lost'
                    first=next(c for c in body if ''.join(c.xpath('.//w:t/text()',namespaces=NS)).strip()=='Abstract')
                    assert first.xpath('./w:pPr/w:jc/@w:val',namespaces=NS)==['center']
                    assert first.xpath('./w:r/w:rPr/w:b',namespaces=NS)
                    if typed:
                        text=''.join(texts);assert '(21)  '+data['application_no'] not in text
                        assert '(57)' not in text
                files.append({'file':str(p),'number':number,'typed':typed,'expected_pages':3})
                results.append({'number':number,'typed':typed,'status':'PASS'})
    (out/'documents.json').write_text(json.dumps(files,ensure_ascii=False,indent=2),'utf8')
    (out/'results.json').write_text(json.dumps(results,indent=2),'utf8')
    print(json.dumps({'passed':len(results),'total':len(results),'files':len(files)}))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',required=True,type=int);parser.add_argument('--label',required=True);a=parser.parse_args();run(a.port,a.label)
