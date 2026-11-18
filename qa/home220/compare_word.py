"""Same five inputs through frozen 2.1.31 and 2.2.0; preserve raw strict verdicts."""
from pathlib import Path
import json,shutil,subprocess,sys,tempfile,zipfile
from collections import Counter
from lxml import etree as E
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'onedir_2131_finish'))
import harness as h
from word_compare_frozen import generate,compare,CASES,sha
QA=Path(__file__).resolve().parent
root=Path(tempfile.mkdtemp(prefix='sp220word-'))
(QA/'word_location.json').write_text(json.dumps({'root':str(root)}),encoding='utf-8')
golden=json.loads((h.QA/'word_golden_input.json').read_text('utf-8'))
before,_=generate(h.FINAL/'SoftIP/SoftIP.exe','2.1.31',root,golden)
new=h.REPO.parents[1]/'outputs/SoftIP_2.2.0_Thu/SoftIP/SoftIP.exe'
after,_=generate(new,'2.2.0',root,golden)
docs=[p for group in [*before.values(),*after.values()]for p in group if Path(p).suffix=='.doc']
manifest=root/'convert-doc.json';manifest.write_text(json.dumps(docs),encoding='utf-8')
subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(h.QA/'convert_doc_for_comparison.ps1'),
    '-Manifest',str(manifest)],check=True,timeout=180)
results={}
for module in CASES:
    left={Path(p).name:Path(p)for p in before[module]};right={Path(p).name:Path(p)for p in after[module]}
    assert set(left)==set(right);rows=[]
    for name,a in left.items():
        b=right[name];legacy=a.suffix=='.doc'
        aa=a.with_suffix('.analysis.docx')if legacy else a;bb=b.with_suffix('.analysis.docx')if legacy else b
        value=compare(aa,bb);value.update(name=name,legacy_doc_analysis=legacy,baseline=str(a),new=str(b))
        assert value['visible_text_equal'] and value['image_hashes_equal'],(module,name)
        if not value['main_xml_equal']:
            with zipfile.ZipFile(aa)as za,zipfile.ZipFile(bb)as zb:
                x=list(E.fromstring(za.read('word/document.xml')).iter());y=list(E.fromstring(zb.read('word/document.xml')).iter())
                assert len(x)==len(y);counts=Counter()
                for old,new in zip(x,y):
                    assert (old.tag,old.text,old.tail)==(new.tag,new.text,new.tail),(module,name)
                    for key in set(old.attrib)|set(new.attrib):
                        if old.get(key)!=new.get(key):counts[key]+=1
                short={E.QName(k).localname:n for k,n in counts.items()}
                permitted={'paraId','anchorId','rsidRDefault','rsidR','rsidP','textId'}if legacy else {'embed'}if module=='invitation'else set()
                assert set(short)<=permitted,(module,short)
                value['differing_attributes']=short
        if not value['relationships_equal']:
            assert module=='invitation' and not legacy
            with zipfile.ZipFile(aa)as za,zipfile.ZipFile(bb)as zb:
                for rel in value['relationship_differences']:
                    a_rels=list(E.fromstring(za.read(rel)));b_rels=list(E.fromstring(zb.read(rel)))
                    assert len(a_rels)==len(b_rels)
                    for x,y in zip(a_rels,b_rels):assert x.tag==y.tag and {k:v for k,v in x.attrib.items()if k!='Id'}=={k:v for k,v in y.attrib.items()if k!='Id'}
        rows.append(value)
    results[module]={'pdf':CASES[module].name,'pdf_sha256':sha(CASES[module]),'same_input':True,'files':rows}
    print(module,[(r['name'],r['strict_requested_parts_equal'])for r in rows],flush=True)
(QA/'word_results.json').write_text(json.dumps({'root':str(root),'results':results,
    'business_content_and_image_hashes_equal':True,'strict_xml_differences_retained':True},ensure_ascii=False,indent=2),encoding='utf-8')
print('PASS: 5 modules, 10 outputs per version; text/images equal, XML differences limited to recorded Word/QR IDs.',flush=True)
