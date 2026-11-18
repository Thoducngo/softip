"""Reuse preserved 2.1.30 outputs and input record against rebuilt final EXE."""
from pathlib import Path
import json,shutil,subprocess,sys
import harness as h
from word_compare_frozen import generate,compare,CASES,sha

oldroot=Path(json.loads((h.QA/'word_location.json').read_text())['root'])
root=oldroot/'final-build'
golden=json.loads((h.QA/'word_golden_input.json').read_text('utf-8'))
source_hashes={m:sha(p) for m,p in CASES.items()}
if '--compare-existing' in sys.argv:
    after={m:[str(p) for p in (root/'v2.1.31'/m).rglob('*') if p.suffix in ('.doc','.docx') and '.analysis.' not in p.name] for m in CASES}
    assert all(len(files)==2 for files in after.values())
else:
    assert not root.exists(), 'Create a new comparison folder rather than overwrite evidence'
    root.mkdir()
    after,actual=generate(h.FINAL/'SoftIP/SoftIP.exe','2.1.31',root,golden)
    assert actual==golden
docs=[p for files in after.values() for p in files if Path(p).suffix.lower()=='.doc']
manifest=root/'convert-doc.json';manifest.write_text(json.dumps(docs),encoding='utf-8')
subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',
    str(h.QA/'convert_doc_for_comparison.ps1'),'-Manifest',str(manifest)],check=True,timeout=180)
results={}
for module,source in CASES.items():
    old={p.name:p for p in (oldroot/'v2.1.30'/module).rglob('*') if p.suffix in ('.doc','.docx') and '.analysis.' not in p.name}
    new={Path(p).name:Path(p) for p in after[module]}
    assert set(old)==set(new)
    rows=[]
    for name,left in old.items():
        right=new[name];converted=left.suffix=='.doc'
        value=compare(left.with_suffix('.analysis.docx') if converted else left,
                      right.with_suffix('.analysis.docx') if converted else right)
        value.update(name=name,legacy_doc_analysis_conversion=converted,baseline=str(left),final=str(right),
                     baseline_sha256=sha(left),final_sha256=sha(right))
        rows.append(value)
    results[module]={'case':source.name,'pdf_sha256':source_hashes[module],'same_form_input':True,'files':rows,
                     'strict_equal':all(x['strict_requested_parts_equal'] for x in rows)}
    print(module, [{k:r[k] for k in ('name','main_xml_equal','relationships_equal','image_hashes_equal','visible_text_equal')} for r in rows],flush=True)
assert all(sha(CASES[m])==digest for m,digest in source_hashes.items())
evidence={'root':str(root),'baseline_root':str(oldroot),'final_exe_sha256':sha(h.FINAL/'SoftIP/SoftIP.exe'),
          'results':results,'original_source_pdfs_unchanged':True,'same_form_data':True}
(h.QA/'word_comparison_final.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
target=h.FINAL/'Evidence/Word';target.mkdir(parents=True,exist_ok=True)
shutil.copytree(oldroot/'v2.1.30',target/'v2.1.30')
shutil.copytree(root/'v2.1.31',target/'v2.1.31')
shutil.copy2(h.QA/'word_comparison_final.json',h.FINAL/'Evidence/word_comparison_final.json')
