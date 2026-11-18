"""Read-only verification of live installation/share, bundle invariants and old QA."""
from pathlib import Path
import hashlib,json,os,subprocess,types
from PyInstaller.archive.readers import CArchiveReader
import harness as h
from update_protocol import sha256_file,verify_manifest,verify_payload
from update_bundle import verify_tree

installed=Path(r'C:\Users\ADMIN\Documents\SoftIP\SoftIP.exe')
share=Path(r'C:\Users\ADMIN\Documents\SoftIP-Update')
old=CArchiveReader(str(installed));new=CArchiveReader(str(h.FINAL/'SoftIP/SoftIP.exe'))
oa=old.open_embedded_archive('PYZ.pyz');na=new.open_embedded_archive('PYZ.pyz')
def norm(code):
    if not isinstance(code,types.CodeType):return code
    return code.co_code,code.co_names,tuple(norm(x) for x in code.co_consts)
excluded={'app_version','update_client','update_protocol','update_install','update_trust'}
modules=[p.stem for p in (h.REPO/'app').glob('*.py') if p.stem in oa.toc and p.stem not in excluded]
changed=[m for m in modules if norm(oa.extract(m))!=norm(na.extract(m))]
resources=[];different=[]
for name in old.toc:
    posix=name.replace('\\','/')
    if posix.split('/')[0] not in ('ui','assets','templates','ocr_runtime','translation_runtime','desktop_runtime'):continue
    resources.append(posix);path=h.FINAL/'SoftIP/_internal'/posix
    if not path.is_file() or old.extract(name)!=path.read_bytes():different.append(posix)
trust_equal=norm(oa.extract('update_trust'))==norm(na.extract('update_trust'))
old_dirs=json.loads((h.REPO/'qa/onedir_2131/own_cleanup_plan.json').read_text('utf-8-sig'))
retained=[]
for record in old_dirs:
    folder=Path(record['Path']);files=[p for p in folder.rglob('*') if p.is_file()]
    retained.append({'path':str(folder),'exists':folder.is_dir(),'files_before':record['Files'],'files_now':len(files),
        'bytes_before':record['Bytes'],'bytes_now':sum(p.stat().st_size for p in files)})
signed=[]
for name in ('Update','Update/onedir'):
    folder=h.FINAL/name
    data=verify_manifest((folder/'version.json').read_bytes(),(folder/'version.json.sig').read_bytes(),'2.1.30')
    verify_payload(folder/data['filename'],data)
    signed.append({'channel':name,'version':data['version'],'database_contract':data['database_contract'],
                   'protocol':data['updater_protocol'],'sha256':data['sha256']})
verify_tree(h.FINAL/'SoftIP','2.1.31')
pycs=list((h.FINAL/'SoftIP').rglob('*.pyc'))
license=Path(os.environ['LOCALAPPDATA'])/'SoftIP/License/license_v1.json'
expected='d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2'
result={'unchanged_business_modules':len(modules),'changed_business_modules':changed,
    'unchanged_resources_checked':len(resources),'changed_resources':different,'trusted_key_module_unchanged':trust_equal,
    'installed_sha256':sha256_file(installed),'live_share_sha256':sha256_file(share/'SoftIP.exe'),
    'live_share_manifest_version':json.loads((share/'version.json').read_text('utf-8'))['version'],
    'live_share_manifest_sha256':sha256_file(share/'version.json'),'live_share_signature_sha256':sha256_file(share/'version.json.sig'),
    'real_license_sha256_now':sha256_file(license),
    'real_license_same_as_previous_audit':sha256_file(license)==json.loads((h.REPO/'qa/onedir_2131/final_audit.json').read_text())['real_license_sha256_now'],
    'old_test_directories':retained,'review_signatures_verified':signed,'inventory_verified':True,
    'pyc_files_kept':len(pycs),'pyc_bytes_kept':sum(p.stat().st_size for p in pycs),
    'branch':subprocess.check_output(['git','branch','--show-current'],cwd=h.REPO,text=True).strip(),
    'source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=h.REPO,text=True).strip(),
    'tools':{p.name:sha256_file(p) for p in (h.FINAL/'Tools').glob('*.exe')}}
assert not changed and not different and len(modules)==37 and len(resources)==332 and trust_equal
assert result['installed_sha256']==result['live_share_sha256']==expected and result['live_share_manifest_version']=='2.1.30'
assert all(x['exists'] and x['files_before']==x['files_now'] and x['bytes_before']==x['bytes_now'] for x in retained)
assert result['branch']=='feature/onedir-2131'
(h.QA/'final_audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='old_test_directories'},ensure_ascii=False,indent=2))
