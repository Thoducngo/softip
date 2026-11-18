"""Describe every XML difference without discounting any in the strict verdict."""
from pathlib import Path
from collections import Counter
import json,zipfile
from lxml import etree as E
import harness as h

data=json.loads((h.QA/'word_comparison_final.json').read_text('utf-8'));out={}
for module,case in data['results'].items():
    for row in case['files']:
        if row['main_xml_equal']:continue
        a,b=Path(row['baseline']),Path(row['final'])
        if row['legacy_doc_analysis_conversion']:a=a.with_suffix('.analysis.docx');b=b.with_suffix('.analysis.docx')
        with zipfile.ZipFile(a) as left,zipfile.ZipFile(b) as right:
            aa=list(E.fromstring(left.read('word/document.xml')).iter());bb=list(E.fromstring(right.read('word/document.xml')).iter())
            assert len(aa)==len(bb)
            attributes=Counter();examples={}
            for x,y in zip(aa,bb):
                assert (x.tag,x.text,x.tail)==(y.tag,y.text,y.tail)
                for key in set(x.attrib)|set(y.attrib):
                    if x.get(key)!=y.get(key):
                        attributes[key]+=1;examples.setdefault(key,[x.get(key),y.get(key)])
            detail={'different_attributes':dict(attributes),'first_examples':examples,'element_tags_and_text_and_tails_equal':True,
                'strict_verdict_still_equal':False,'no_extra_normalization_applied':True}
            if module=='invitation':
                x=E.fromstring(left.read('word/_rels/document.xml.rels'));y=E.fromstring(right.read('word/_rels/document.xml.rels'))
                assert len(x)==len(y)
                relation=[]
                for old,new in zip(x,y):
                    assert old.tag==new.tag and old.text==new.text
                    differences=[k for k in set(old.attrib)|set(new.attrib) if old.get(k)!=new.get(k)]
                    assert not differences or differences==['Id']
                    if differences:relation.append({'old_id':old.get('Id'),'new_id':new.get('Id'),
                        'target_unchanged':old.get('Target')==new.get('Target'),'target':old.get('Target')})
                detail['relationship_differences']=relation
            out[module]=detail
(h.QA/'word_difference_details.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))
