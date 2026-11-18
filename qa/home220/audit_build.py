"""Verify that only version, branding and dashboard resources changed in the build."""
from pathlib import Path
import json,types,marshal,zipfile,subprocess
from PyInstaller.archive.readers import CArchiveReader
from update_protocol import sha256_file
from update_install import executable_version
from update_bundle import write_inventory,verify_tree

ROOT=Path(__file__).resolve().parents[2];QA=Path(__file__).resolve().parent
OLD=ROOT.parents[1]/'outputs/SoftIP_2.1.31_Final_Cho_duyet/SoftIP'
NEW=ROOT.parents[1]/'outputs/SoftIP_2.2.0_Thu/SoftIP'
def norm(code):
    return (code.co_code,code.co_names,tuple(norm(x) for x in code.co_consts))if isinstance(code,types.CodeType)else code
old=CArchiveReader(str(OLD/'SoftIP.exe')).open_embedded_archive('PYZ.pyz')
new=CArchiveReader(str(NEW/'SoftIP.exe')).open_embedded_archive('PYZ.pyz')
modules=[p.stem for p in (ROOT/'app').glob('*.py')if p.stem in old.toc]
changed=[m for m in modules if norm(old.extract(m))!=norm(new.extract(m))]
assert set(changed)=={'app_version','branding'},changed
differences=[]
for path in OLD.rglob('*'):
    if not path.is_file():continue
    name=path.relative_to(OLD).as_posix()
    if name in ('SoftIP.exe','_internal/softip-bundle.json'):continue
    target=NEW/name
    assert target.is_file(),name
    if sha256_file(path)!=sha256_file(target):differences.append(name)
allowed={'_internal/ui/focus-dashboard.html','_internal/base_library.zip'}
assert set(differences)<=allowed,differences
if '_internal/base_library.zip' in differences:
    with zipfile.ZipFile(OLD/'_internal/base_library.zip')as a,zipfile.ZipFile(NEW/'_internal/base_library.zip')as b:
        assert set(a.namelist())==set(b.namelist())
        assert all(norm(marshal.loads(a.read(n)[16:]))==norm(marshal.loads(b.read(n)[16:]))for n in a.namelist())
old_names={p.relative_to(OLD).as_posix()for p in OLD.rglob('*')if p.is_file()}
new_names={p.relative_to(NEW).as_posix()for p in NEW.rglob('*')if p.is_file()}
assert new_names-old_names=={'_internal/ui/home-launcher.css'},new_names-old_names
assert executable_version(NEW/'SoftIP.exe')=='2.2.0'
write_inventory(NEW,'2.2.0');verify_tree(NEW,'2.2.0')
before=json.loads((QA/'before.json').read_text())
assert sha256_file(Path(r'C:\Users\ADMIN\Documents\SoftIP\SoftIP.exe'))==before['installed_sha256']
assert sha256_file(Path(r'C:\Users\ADMIN\Documents\SoftIP-Update\SoftIP.exe'))==before['share_bridge_sha256']
assert sha256_file(Path(r'C:\Users\ADMIN\Documents\SoftIP-Update\version.json'))==before['share_manifest_sha256']
files=[p for p in NEW.rglob('*')if p.is_file()]
result={'version':'2.2.0','source_commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
    'python_modules_checked':len(modules),'changed_python_modules':changed,
    'changed_existing_resources':differences,'new_resources':sorted(new_names-old_names),
    'base_library_semantics_unchanged':True,'business_logic_unchanged':True,'templates_ocr_translation_assets_unchanged':True,
    'updater_and_license_unchanged':True,'installed_2131_and_live_share_unchanged':True,
    'file_count':len(files),'bytes':sum(p.stat().st_size for p in files),'exe_sha256':sha256_file(NEW/'SoftIP.exe')}
(QA/'build_audit.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
