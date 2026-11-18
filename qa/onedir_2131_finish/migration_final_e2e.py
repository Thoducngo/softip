"""Real legacy client/updater, seeded collisions, preparation, conversion, rollback."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,tempfile,time
import harness as h
from update_install import transaction_paths
from update_directory_install import area_for

sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def snapshot(root):
    return {p.relative_to(root).as_posix():sha(p) for p in root.rglob('*') if p.is_file()
        and not (p.parent==root and p.name.casefold()=='softip.exe') and '_internal' not in p.relative_to(root).parts}

def main():
    root=Path(tempfile.mkdtemp(prefix='sp31f-'));install=root/'SoftIP'
    (h.QA/'migration_location.json').write_text(json.dumps({'root':str(root)}),encoding='utf-8')
    shutil.copytree(Path(r'C:\Users\ADMIN\Documents\SoftIP'),install)
    target=install/'SoftIP.exe';paths=transaction_paths(target)
    seed_backup=b'SEED: pre-existing unrelated backup; preserve exactly; SoftIP 2.1.31\x00\xff'
    seed_lock=b'SEED: pre-existing unrelated lock; preserve exactly\x00'
    assert not paths['backup'].exists() and not paths['lock'].exists()
    paths['backup'].write_bytes(seed_backup);paths['lock'].write_bytes(seed_lock)
    before=snapshot(install);seed_names=[paths[k].name for k in ('backup','lock')]
    expected={name:digest for name,digest in before.items() if name not in seed_names}
    report={'root':str(root),'before_files':len(before),'seed_hashes':{name:before[name] for name in seed_names}}
    (h.QA/'migration_before.json').write_text(json.dumps(before,indent=2),encoding='utf-8')
    env=h.bench.profile(root/'profile')
    prep=h.FINAL/'Tools/Prepare-OnedirTransition.exe';manifest=h.FINAL/'Update/version.json'
    command=[str(prep),'--target',str(target),'--manifest',str(manifest)]
    try:
        subprocess.Popen([str(target),'--quiet'],cwd=install,env=env)
        identity,ready=h.wait_app(target,'2.1.30',gui=True)
        busy=subprocess.run(command+['--result',str(root/'busy-refusal.json')],env=env,timeout=45)
        report['running_app_refused']=busy.returncode!=0
        assert report['running_app_refused'] and snapshot(install)==before
        h.stop(target)
        prepared=subprocess.run(command+['--result',str(root/'prepared.json')],env=env,timeout=45)
        assert prepared.returncode==0
        receipt=json.loads((root/'prepared.json').read_text('utf-8'))
        for entry in receipt['prior_files']:assert sha(Path(entry['archived']))==report['seed_hashes'][Path(entry['source']).name]
        assert snapshot(install)==expected
        report['prepared']=receipt
        print('Preparation PASS: both seeded files archived; real open app was refused.',flush=True)
        subprocess.Popen([str(target),'--quiet'],cwd=install,env=env)
        identity,ready=h.wait_app(target,'2.1.30',gui=True);port=ready['shell_port']
        h.update_api(port,'configure',{'share_path':str(h.FINAL/'Update'),'auto_check':True});h.update_api(port,'check')
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            state=h.req(f'http://127.0.0.1:{port}/api/update/status')
            if state['state']=='available':break
            if state['state']=='error':raise RuntimeError(state)
            time.sleep(.1)
        assert state['new_version']=='2.1.31';h.update_api(port,'install')
        area=area_for(target);deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            done=json.loads(Path(receipt['archive']).joinpath('owner.json').read_text('utf-8'))
            receipt_file=Path(done['receipt'])
            completed=json.loads(receipt_file.read_text('utf-8'))
            if completed['state']=='completed' and (area/'last.json').is_file():break
            time.sleep(.25)
        else:raise TimeoutError('Migration/cleanup did not complete')
        identity,ready=h.wait_app(target,'2.1.31',gui=True)
        assert ready['license_valid'] and snapshot(install)==expected
        assert not paths['backup'].exists() and not paths['lock'].exists()
        for entry in completed['prior_files']:assert sha(Path(entry['archived']))==report['seed_hashes'][Path(entry['source']).name]
        report['migration']={'ready':ready,'unmanaged_files':len(snapshot(install)),
            'existing_files_unchanged':snapshot(install)==expected,'new_legacy_files_absent':True,
            'seed_hashes_after':{Path(e['source']).name:sha(Path(e['archived'])) for e in completed['prior_files']},
            'protocol1_backup_sha256':sha(Path(completed['protocol1_backup'])),'receipt':completed}
        print('Migration PASS: only EXE/_internal in install; no leftover legacy backup/lock.',flush=True)
        h.stop(target)
        rollback=subprocess.run([str(h.FINAL/'Tools/SoftIPUpdater.exe'),'--rollback-bundle',str(target),'--original',
            '--quiet','--result',str(root/'rollback.json')],env=env,timeout=90)
        assert rollback.returncode==0
        identity,ready=h.wait_app(target,'2.1.30',gui=True)
        assert sha(target)=='d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2'
        assert not (install/'_internal').exists() and snapshot(install)==expected and ready['license_valid']
        report['rollback']={'sha256':sha(target),'license_valid':True,'internal_exists':False,
            'existing_files_unchanged':True,'unmanaged_files':len(snapshot(install)),
            'seed_hashes_after':{Path(e['source']).name:sha(Path(e['archived'])) for e in completed['prior_files']}}
        print('Rollback PASS: exact 2.1.30 and both archived seed hashes retained.',flush=True)
    finally:
        h.stop(target)
        (h.QA/'migration_final_result.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
