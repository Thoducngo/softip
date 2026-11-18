from pathlib import Path
import base64, hashlib, json, shutil, subprocess, sys, tempfile, time, unittest, zipfile
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from update_bundle import write_inventory
from update_directory_install import DirectoryInstaller,area_for
from update_install import InstallError
from update_protocol import manifest_bytes

class Child:
    def alive(self):return True
    def release(self):pass
    def stop(self):pass

class DirectoryInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.install=self.root/'SoftIP';self.install.mkdir()
        self.target=self.install/'SoftIP.exe';self.target.write_bytes(b'2.1.30')
        for name in ['Invitation/result.docx','Granting Kieu dang/a.doc','backups/bak',
                     'Shortcut_Backups/shortcut','SoftIPUpdater.exe','HUONG_DAN_MAY_CON.txt','.softip-update-existing.lock']:
            path=self.install/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'user-'+name.encode())
        self.protected={str(p.relative_to(self.install)):p.read_bytes() for p in self.install.rglob('*') if p.is_file() and p!=self.target}
        package=self.root/'package';(package/'_internal').mkdir(parents=True)
        (package/'SoftIP.exe').write_bytes(b'2.1.31');(package/'_internal'/'runtime.dll').write_bytes(b'new-library')
        write_inventory(package,'2.1.31')
        self.jobdir=self.root/'job';self.jobdir.mkdir();payload=self.jobdir/'SoftIP.zip'
        with zipfile.ZipFile(payload,'w') as z:
            for p in package.rglob('*'):
                if p.is_file():z.write(p,p.relative_to(package).as_posix())
        key=Ed25519PrivateKey.generate();self.public=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
        data=dict(app_id='SoftIP',manifest_format=1,updater_protocol=2,version='2.1.31',filename='SoftIP.zip',
            size=payload.stat().st_size,sha256=hashlib.sha256(payload.read_bytes()).hexdigest(),notes='',
            database_contract='softip-file-documents-v1',released_at='2026-11-18T00:00:00Z')
        raw=manifest_bytes(data);(self.jobdir/'version.json').write_bytes(raw)
        (self.jobdir/'version.json.sig').write_bytes(base64.b64encode(key.sign(raw)))
        self.job=self.jobdir/'job.json'
        self.job.write_text(json.dumps(dict(schema=2,target=str(self.target),current_version='2.1.30',
            staged_exe=str(payload),manifest=str(self.jobdir/'version.json'),signature=str(self.jobdir/'version.json.sig'),
            ready_file=str(self.jobdir/'updater-ready.json'),health_dir=str(self.jobdir),wait_pids=[{}],restart_args=[])))

    def installer(self,checkpoint=None,healthy=True):
        def launch(args,cwd):
            if '--update-health-file' in args and healthy:
                index=args.index('--update-health-file');token=args[args.index('--update-health-token')+1]
                Path(args[index+1]).write_text(json.dumps(dict(ready=True,version='2.1.31',token=token)))
            return Child()
        return DirectoryInstaller(public_key_b64=self.public,check_exe=False,wait=lambda *_:None,
            version=lambda p:p.read_text(),launch=launch,checkpoint=checkpoint,health_timeout=.12)

    def unchanged(self):
        actual={str(p.relative_to(self.install)):p.read_bytes() for p in self.install.rglob('*')
            if p.is_file() and p!=self.target and '_internal' not in p.relative_to(self.install).parts}
        self.assertEqual(actual,self.protected)

    def test_install_and_explicit_rollback_preserve_every_unmanaged_file(self):
        installer=self.installer();installer.install(self.job)
        self.assertEqual(self.target.read_bytes(),b'2.1.31');self.assertTrue((self.install/'_internal/runtime.dll').is_file());self.unchanged()
        installer.recover(self.target,[],restart=False,rollback=True)
        self.assertEqual(self.target.read_bytes(),b'2.1.30');self.assertFalse((self.install/'_internal').exists());self.unchanged()

    def test_rollback_accepts_windows_path_case_variations(self):
        import os
        installer=self.installer();installer.install(self.job)
        variant=Path(str(self.target).upper()) if os.name=='nt' else self.target
        installer.recover(variant,[],restart=False,rollback=True)
        self.assertEqual(self.target.read_bytes(),b'2.1.30');self.unchanged()

    def test_every_mutation_checkpoint_rolls_back_both_objects(self):
        for state in ['prepared','moving_old_internal','placing_internal','placing_exe','installed','health_ready','committed']:
            with self.subTest(state=state):
                def fail(s):
                    if s==state:raise OSError('injected '+state)
                with self.assertRaises(InstallError):self.installer(fail).install(self.job)
                self.assertEqual(self.target.read_bytes(),b'2.1.30');self.assertFalse((self.install/'_internal').exists());self.unchanged()

    def test_failed_health_check_restores_onefile(self):
        with self.assertRaises(InstallError):self.installer(healthy=False).install(self.job)
        self.assertEqual(self.target.read_bytes(),b'2.1.30');self.assertFalse((self.install/'_internal').exists());self.unchanged()

    def test_interrupted_journal_can_be_recovered_without_other_files(self):
        def crash(state):
            if state=='installed':raise SystemExit(75)
        with self.assertRaises(SystemExit):self.installer(crash).install(self.job)
        self.assertTrue((area_for(self.target)/'journal.json').is_file())
        self.installer().recover(self.target,[],restart=False)
        self.assertEqual(self.target.read_bytes(),b'2.1.30');self.assertFalse((self.install/'_internal').exists());self.unchanged()

    def test_corrupt_payload_does_not_change_installation(self):
        with (self.jobdir/'SoftIP.zip').open('ab') as f:f.write(b'tamper')
        with self.assertRaises(Exception):self.installer().install(self.job)
        self.assertEqual(self.target.read_bytes(),b'2.1.30');self.unchanged()

    def test_old_internal_is_restored_byte_for_byte_on_failure(self):
        old=self.root/'old';(old/'_internal').mkdir(parents=True)
        (old/'SoftIP.exe').write_bytes(b'2.1.30');(old/'_internal'/'old.dll').write_bytes(b'old-library')
        write_inventory(old,'2.1.30');shutil.copytree(old/'_internal',self.install/'_internal')
        before={p.relative_to(old).as_posix():p.read_bytes() for p in old.rglob('*') if p.is_file()}
        for state in ['moving_old_internal','placing_internal','placing_exe','installed','health_ready']:
            def fail(s):
                if s==state:raise OSError(state)
            with self.subTest(state=state),self.assertRaises(InstallError):self.installer(fail).install(self.job)
            actual={n:(self.install/n).read_bytes() for n in before}
            self.assertEqual(actual,before);self.unchanged()

    def test_real_process_termination_then_recovery(self):
        marker=self.root/'killed-after-install'
        source="""
import sys,time
from pathlib import Path
from update_directory_install import DirectoryInstaller
def checkpoint(state):
    if state=='installed':
        Path(sys.argv[3]).write_text('ready')
        while True:time.sleep(1)
DirectoryInstaller(public_key_b64=sys.argv[2],check_exe=False,wait=lambda *_:None,
    version=lambda p:p.read_text(),checkpoint=checkpoint).install(Path(sys.argv[1]))
"""
        child=subprocess.Popen([sys.executable,'-c',source,str(self.job),self.public,str(marker)])
        try:
            deadline=time.monotonic()+15
            while not marker.exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(.02)
            self.assertTrue(marker.exists())
            child.kill();child.wait(timeout=10)
            self.installer().recover(self.target,[],restart=False)
            self.assertEqual(self.target.read_bytes(),b'2.1.30');self.assertFalse((self.install/'_internal').exists());self.unchanged()
        finally:
            if child.poll() is None:child.kill();child.wait()

    def test_real_termination_in_the_gap_between_internal_renames(self):
        old=self.root/'old';(old/'_internal').mkdir(parents=True)
        (old/'SoftIP.exe').write_bytes(b'2.1.30');(old/'_internal'/'old.dll').write_bytes(b'old-library')
        write_inventory(old,'2.1.30');shutil.copytree(old/'_internal',self.install/'_internal')
        marker=self.root/'in-rename-gap'
        source="""
import sys,time
from pathlib import Path
from update_directory_install import DirectoryInstaller
def checkpoint(state):
    if state=='old_internal_moved':
        Path(sys.argv[3]).write_text('old renamed; new absent')
        while True:time.sleep(1)
DirectoryInstaller(public_key_b64=sys.argv[2],check_exe=False,wait=lambda *_:None,
    version=lambda p:p.read_text(),checkpoint=checkpoint).install(Path(sys.argv[1]))
"""
        child=subprocess.Popen([sys.executable,'-c',source,str(self.job),self.public,str(marker)])
        try:
            deadline=time.monotonic()+15
            while not marker.exists() and child.poll() is None and time.monotonic()<deadline:time.sleep(.02)
            self.assertTrue(marker.exists());self.assertFalse((self.install/'_internal').exists())
            child.kill();child.wait(timeout=10)
            result=self.installer().recover(self.target,[],restart=False)
            self.assertTrue(result['restored']);self.assertEqual((self.install/'_internal/old.dll').read_bytes(),b'old-library')
            self.assertEqual(self.target.read_bytes(),b'2.1.30');self.unchanged()
        finally:
            if child.poll() is None:child.kill();child.wait()

if __name__=='__main__':unittest.main()
