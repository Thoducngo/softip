"""Local-only destructive fault simulations on disposable copies, never live files."""
from pathlib import Path
import base64,hashlib,json,os,shutil,subprocess,sys,tempfile,time,zipfile
import harness as h
from update_install import process_identity,executable_version
from update_directory_install import area_for
from update_protocol import manifest_bytes,sha256_file
from update_bundle import INVENTORY,owned_files
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat

def dead_process():
    child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(.5)'],creationflags=0x08000000)
    ref=process_identity(child.pid);child.wait(timeout=5);return ref

def job(folder,target,current):
    data=dict(schema=2,target=str(target),current_version=current,staged_exe=str(folder/'SoftIP.zip'),
        manifest=str(folder/'version.json'),signature=str(folder/'version.json.sig'),
        ready_file=str(folder/'updater-ready.json'),health_dir=str(folder),
        wait_pids=[dead_process()],restart_args=['--quiet'])
    path=folder/'job.json';path.write_text(json.dumps(data),encoding='utf-8');return path

def long_path():
    root=Path(tempfile.mkdtemp(prefix='sp31long-'))
    install=root/('install-'+('x'*140));install.mkdir();target=install/'SoftIP.exe'
    shutil.copy2(Path(r'C:\Users\ADMIN\Documents\SoftIP\SoftIP.exe'),target)
    assert len(str(target))<260
    digest=sha256_file(target);folder=root/'job';folder.mkdir()
    for name in ('SoftIP.zip','version.json','version.json.sig'):shutil.copy2(h.FINAL/'Update/onedir'/name,folder/name)
    with zipfile.ZipFile(folder/'SoftIP.zip') as z:
        longest=max(len(str(install/i.filename)) for i in z.infolist())
    assert longest>=260
    path=job(folder,target,'2.1.30');env=h.bench.profile(root/'profile');result=root/'result.json'
    value=subprocess.run([str(h.FINAL/'Tools/SoftIPUpdater.exe'),'--job',str(path),'--quiet','--result',str(result)],
                         env=env,timeout=120)
    actual=json.loads(result.read_text('utf-8'))
    assert value.returncode!=0 and 'quá dài' in actual['error']
    assert sha256_file(target)==digest and not (install/'_internal').exists()
    report={'root':str(root),'updater_sha256':sha256_file(h.FINAL/'Tools/SoftIPUpdater.exe'),
        'exe_path_length':len(str(target)),'longest_member_destination_length':longest,
        'exit':value.returncode,'result':actual,'original_exe_unchanged':True,'internal_created':False}
    (h.QA/'long_path_final.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Frozen long-path refusal PASS',len(str(target)),longest,flush=True)

def gap_recovery():
    root=Path(tempfile.mkdtemp(prefix='sp31gap-'));target=root/'SoftIP/SoftIP.exe'
    shutil.copytree(h.FINAL/'SoftIP',target.parent)
    user=target.parent/'UserDocuments/keep.txt';user.parent.mkdir();user.write_bytes(b'USER FILE: preserve across power-interruption simulation\x00')
    env=h.bench.profile(root/'profile');before={n:sha256_file(p) for n,p in owned_files(target.parent).items()}
    userhash=sha256_file(user)
    # A future PE version is needed to enter the onedir->onedir rename window.
    # Only this copied EXE is patched. It is never run or signed with the real key.
    from PyInstaller.utils.win32 import versioninfo
    copied=root/'synthetic-2.1.32.exe';shutil.copy2(target,copied)
    version=versioninfo.read_version_info_from_executable(str(copied))
    info=versioninfo.load_version_info_from_text_file
    text=str(version).replace('(2, 1, 31, 0)','(2, 1, 32, 0)').replace('2.1.31','2.1.32')
    versionfile=root/'synthetic-version.txt';versionfile.write_text(text,encoding='utf-8')
    versioninfo.write_version_info_to_executable(str(copied),info(str(versionfile)))
    assert executable_version(copied)=='2.1.32'
    folder=root/'job';folder.mkdir();payload=folder/'SoftIP.zip'
    index=json.loads((target.parent/INVENTORY).read_text('utf-8'));index['version']='2.1.32'
    index['files']['SoftIP.exe']={'sha256':sha256_file(copied),'size':copied.stat().st_size}
    with zipfile.ZipFile(h.FINAL/'Update/onedir/SoftIP.zip') as source,zipfile.ZipFile(payload,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as output:
        for entry in source.infolist():
            raw=copied.read_bytes() if entry.filename=='SoftIP.exe' else (
                (json.dumps(index,sort_keys=True,indent=2)+'\n').encode() if entry.filename==INVENTORY else source.read(entry))
            output.writestr(entry.filename,raw)
    # Ephemeral fault-test trust only; neither production key nor trust is changed.
    key=Ed25519PrivateKey.generate()
    public=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
    data=json.loads((h.FINAL/'Update/onedir/version.json').read_text('utf-8'))
    data.update(version='2.1.32',size=payload.stat().st_size,sha256=sha256_file(payload),notes='SYNTHETIC FAULT TEST ONLY; NEVER RUN OR PUBLISH')
    raw=manifest_bytes(data);(folder/'version.json').write_bytes(raw)
    (folder/'version.json.sig').write_bytes(base64.b64encode(key.sign(raw)))
    path=job(folder,target,'2.1.31');marker=root/'exact-rename-gap.txt'
    worker_source='''
import sys,time
from pathlib import Path
from update_directory_install import DirectoryInstaller
def checkpoint(state):
    if state=='old_internal_moved':
        Path(sys.argv[3]).write_text('old renamed, new absent')
        while True:time.sleep(1)
DirectoryInstaller(public_key_b64=sys.argv[2],checkpoint=checkpoint).install(Path(sys.argv[1]))
'''
    log=(root/'worker.log').open('w',encoding='utf-8')
    worker=subprocess.Popen([sys.executable,'-c',worker_source,str(path),public,str(marker)],env=env,stdout=log,stderr=log)
    report={'root':str(root),'test_trust':'ephemeral; production trust and keys unchanged','real_os_process_kill':True,
        'recovery_tool_sha256':sha256_file(h.FINAL/'Tools/Prepare-OnedirTransition.exe'),
        'recovery_mode':'manual external frozen Prepare-OnedirTransition.exe --recover',
        'automatic_recovery_claimed':False,'physical_power_loss_tested':False}
    try:
        deadline=time.monotonic()+180
        while not marker.exists() and worker.poll() is None and time.monotonic()<deadline:time.sleep(.1)
        assert marker.exists(),(worker.poll(),(root/'worker.log').read_text('utf-8'))
        assert not (target.parent/'_internal').exists()
        area=area_for(target);journal=json.loads((area/'journal.json').read_text('utf-8'))
        assert journal['state']=='moving_old_internal'
        assert sha256_file(target)==before['SoftIP.exe'] and sha256_file(user)==userhash
        report['at_interruption']={'journal_state':journal['state'],'live_internal_absent':True,
            'old_internal_in_backup':(area/journal['run']/'backup/_internal').is_dir(),
            'old_exe_unchanged':True,'user_file_unchanged':True}
        worker.kill();worker.wait(timeout=10);log.close()
        result=root/'manual-recovery-result.json'
        recovered=subprocess.run([str(h.FINAL/'Tools/Prepare-OnedirTransition.exe'),'--recover',
            '--target',str(target).upper(),'--result',str(result)],env=env,timeout=90)
        actual=json.loads(result.read_text('utf-8'));assert recovered.returncode==0 and actual['restored']
        after={n:sha256_file(p) for n,p in owned_files(target.parent).items()}
        assert before==after and sha256_file(user)==userhash and not (area/'journal.json').exists()
        identity,ready=h.wait_app(target,'2.1.31',gui=True);assert ready['license_valid']
        report['recovered']={'result':actual,'managed_files':len(before),'all_managed_hashes_equal':True,
            'user_file_sha256_before':userhash,'user_file_sha256_after':sha256_file(user),
            'journal_absent':True,'ready':ready}
        print('Exact rename-gap kill + external frozen manual recovery PASS',len(before),'files',flush=True)
    finally:
        if worker.poll() is None:worker.kill();worker.wait(timeout=10)
        if not log.closed:log.close()
        h.stop(target)
        (h.QA/'gap_recovery_final.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    long_path()
    gap_recovery()
