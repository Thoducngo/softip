"""Collect final review evidence only; refuses any other destination."""
from pathlib import Path
import json,re,shutil,statistics,subprocess
import harness as h
from update_protocol import sha256_file

assert h.FINAL.name=='SoftIP_2.1.31_Final_Cho_duyet'
package=json.loads((h.FINAL/'package.json').read_text('utf-8'))
assert package['status']=='REVIEW ONLY - NOT PUBLISHED'
evidence=h.FINAL/'Evidence';evidence.mkdir(exist_ok=True)
log=(h.QA/'regression_final.log').read_text('utf-8')
assert re.search(r'Ran 124 tests in 117\.045s',log) and log.rstrip().endswith('OK')
assert not re.search(r'\.\.\. skipped|^FAILED',log,re.M)
migration=json.loads((h.QA/'migration_final_result.json').read_text('utf-8'))
assert migration['rollback']['existing_files_unchanged']
gap=json.loads((h.QA/'gap_recovery_final.json').read_text('utf-8'))
assert gap['recovered']['all_managed_hashes_equal']
assert gap['recovery_tool_sha256']==sha256_file(h.FINAL/'Tools/Prepare-OnedirTransition.exe')
start=json.loads((h.QA/'final_startup.json').read_text('utf-8'))
median=statistics.median(r['seconds'] for r in start if r['label'].startswith('cold_'))
assert median<=3.5 and all(not r['new_mei'] for r in start)
audit=json.loads((h.QA/'final_audit.json').read_text('utf-8'))
assert all(sha256_file(h.FINAL/'Tools'/n)==digest for n,digest in audit['tools'].items())
names=['regression_final.log','prep_final_tests.log','migration_final_e2e.log','migration_before.json',
       'migration_final_result.json','word_comparison_final.json','word_difference_details.json','word_golden_input.json',
       'word_comparison_final.log','long_path_final.json','gap_recovery_final.json','final_failure_tests.log',
       'final_startup.json','final_startup.log','final_audit.json','audit_final.log',
       'final_build_casefix.log','prep_final_build.log','final_refresh.log']
for name in names:shutil.copy2(h.QA/name,evidence/name)
for name in ('README.md','PROVENANCE.json','EXPECTED_PROVENANCE.json'):
    target=evidence/'Fixtures';target.mkdir(exist_ok=True)
    shutil.copy2(h.REPO/'tests/fixtures'/name,target/name)
receipt=migration['migration']['receipt'];archive=Path(receipt['archive'])
target=evidence/'TransitionArchive';target.mkdir(exist_ok=True)
shutil.copy2(archive/'transition.log.jsonl',target/'transition.log.jsonl')
shutil.copy2(archive/'owner.json',target/'owner.json')
for entry in receipt['prior_files']:
    source=Path(entry['archived']);assert sha256_file(source)==entry['sha256']
    dest=target/'before';dest.mkdir(exist_ok=True);shutil.copy2(source,dest/source.name)
# Keep the full archived real EXE at its original test vault; do not duplicate
# another 267 MB into evidence. Its path and hash are in the receipt below.
(target/'completed_receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(h.REPO/'docs/onedir-2131-final-review.md',h.FINAL/'BAO_CAO_KIEM_CHUNG_CUOI.md')
shutil.copy2(h.REPO/'docs/onedir-2131-admin.md',h.FINAL/'HUONG_DAN_ADMIN.md')
changes=subprocess.check_output(['git','diff','--name-status','26dfa17','HEAD'],cwd=h.REPO,text=True,encoding='utf-8')
(evidence/'source_changes.tsv').write_text(changes,encoding='utf-8')
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=h.REPO,text=True).strip()
package.update(source_commit=revision,build_commits={'app_bridge_updater':'109d5cc','prepare_tool':'23fd725'},
    pyc_files_kept=audit['pyc_files_kept'],pyc_bytes_kept=audit['pyc_bytes_kept'],tools=audit['tools'],
    unittest={'run':124,'passed':124,'errors':0,'failures':0,'skipped':0,'seconds':117.045},
    startup_median_seconds=median,application_sha256=sha256_file(h.FINAL/'SoftIP/SoftIP.exe'),
    word_comparison='8 of 9 native DOCX strict requested parts equal; QR relationship ID differs in 1; legacy DOC analysed separately',
    gap_recovery='Manual external frozen tool tested; automatic/physical power-loss recovery not claimed')
(h.FINAL/'package.json').write_text(json.dumps(package,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
# Hash app, both tools, signed review channels and evidence. Never touch live paths.
rows=[]
for path in sorted(h.FINAL.rglob('*')):
    if path.is_file() and path.name!='SHA256SUMS.txt':rows.append(sha256_file(path)+'  '+path.relative_to(h.FINAL).as_posix())
(h.FINAL/'SHA256SUMS.txt').write_text('\n'.join(rows)+'\n',encoding='utf-8')
print(json.dumps({'destination':str(h.FINAL),'manifest_files_hashed':len(rows),
    'source_commit':revision,'startup_median':median,'unittest_count':124},ensure_ascii=False,indent=2))
