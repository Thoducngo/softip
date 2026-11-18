"""Pre-existing legacy transaction files must survive the one-dir transition."""
import base64, hashlib, json, os, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'app'))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from update_install import transaction_paths, TargetLock
from update_protocol import manifest_bytes, sha256_file, UpdateError

class TransitionPreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.install=self.root/'app';self.install.mkdir()
        self.target=self.install/'SoftIP.exe';self.target.write_bytes(b'original application')
        self.paths=transaction_paths(self.target)
        self.paths['backup'].write_bytes(b'PREEXISTING BACKUP - NEVER OVERWRITE')
        self.paths['lock'].write_bytes(b'PREEXISTING LOCK - NEVER OVERWRITE')
        (self.install/'Invitation').mkdir();(self.install/'Invitation/user.docx').write_bytes(b'user work')
        self.before={p.name:p.read_bytes() for p in (self.paths['backup'],self.paths['lock'])}
        key=Ed25519PrivateKey.generate();self.public=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
        self.release=self.root/'release';self.release.mkdir();self.manifest=self.release/'version.json'
        payload=self.release/'SoftIP.exe'
        header=bytearray(128);header[:2]=b'MZ';header[60:64]=(64).to_bytes(4,'little');header[64:68]=b'PE\0\0';payload.write_bytes(header)
        data=dict(app_id='SoftIP',manifest_format=1,updater_protocol=1,version='2.1.31',filename='SoftIP.exe',
            size=len(header),sha256=sha256_file(payload),notes='',database_contract='softip-file-documents-v1',released_at='2026-11-18T00:00:00Z')
        raw=manifest_bytes(data);self.manifest.write_bytes(raw)
        self.manifest.with_name('version.json.sig').write_bytes(base64.b64encode(key.sign(raw)))
        self.home=self.root/'profile/SoftIP'

    def prepare(self,**kwargs):
        from transition_prepare import prepare_transition
        return prepare_transition(self.target,self.manifest,home=self.home,public_key_b64=self.public,
            version=lambda _: '2.1.30',check_processes=lambda _:None,**kwargs)

    def test_prepare_moves_collisions_without_deleting_or_overwriting(self):
        receipt=self.prepare()
        self.assertEqual(receipt['state'],'prepared')
        for entry in receipt['prior_files']:
            self.assertEqual(Path(entry['archived']).read_bytes(),self.before[Path(entry['source']).name])
            self.assertFalse(Path(entry['source']).exists())
        self.assertEqual((self.install/'Invitation/user.docx').read_bytes(),b'user work')
        self.assertEqual(self.target.read_bytes(),b'original application')
        self.assertEqual(self.prepare()['archive'],receipt['archive'])

    def test_invalid_signature_leaves_both_collisions_in_place(self):
        self.manifest.with_name('version.json.sig').write_bytes(b'bad')
        with self.assertRaises(UpdateError):self.prepare()
        for p in (self.paths['backup'],self.paths['lock']):self.assertEqual(p.read_bytes(),self.before[p.name])

    def test_busy_lock_refuses_to_move_existing_files(self):
        with TargetLock(self.paths['lock']):
            with self.assertRaises(Exception):self.prepare()
        for p in (self.paths['backup'],self.paths['lock']):self.assertEqual(p.read_bytes(),self.before[p.name])

    def test_journal_is_not_treated_as_a_collision_to_move(self):
        self.paths['journal'].write_text('{}')
        with self.assertRaises(Exception):self.prepare()
        self.assertTrue(self.paths['journal'].exists())
        for p in (self.paths['backup'],self.paths['lock']):self.assertEqual(p.read_bytes(),self.before[p.name])

    def test_success_cleanup_archives_created_backup_and_removes_only_new_lock(self):
        from transition_prepare import finish_transition
        receipt=self.prepare();self.paths['backup'].write_bytes(self.target.read_bytes());self.paths['lock'].write_bytes(b'\0')
        result=finish_transition(self.target,home=self.home)
        self.assertEqual(result['state'],'completed')
        self.assertFalse(self.paths['backup'].exists());self.assertFalse(self.paths['lock'].exists())
        self.assertEqual(Path(result['protocol1_backup']).read_bytes(),b'original application')
        for entry in receipt['prior_files']:self.assertEqual(Path(entry['archived']).read_bytes(),self.before[Path(entry['source']).name])
        self.assertEqual(finish_transition(self.target,home=self.home)['state'],'completed')

    def test_cleanup_refuses_to_remove_an_unexpected_new_lock(self):
        from transition_prepare import finish_transition
        self.prepare();self.paths['backup'].write_bytes(self.target.read_bytes());self.paths['lock'].write_bytes(b'USER FILE')
        with self.assertRaises(Exception):finish_transition(self.target,home=self.home)
        self.assertEqual(self.paths['lock'].read_bytes(),b'USER FILE')

    def test_windows_path_case_does_not_invalidate_preparation(self):
        from transition_prepare import require_preparation
        self.prepare()
        variant=Path(str(self.target).upper()) if os.name=='nt' else self.target
        self.assertEqual(require_preparation(variant,home=self.home)['state'],'prepared')

    def test_cli_result_never_overwrites_an_existing_user_file(self):
        from unittest.mock import patch
        import prepare_onedir_main
        output=self.install/'Invitation/user.docx';original=output.read_bytes()
        args=['Prepare-OnedirTransition','--target',str(self.target),'--manifest',str(self.manifest),'--result',str(output)]
        with patch.object(sys,'argv',args),patch.object(prepare_onedir_main,'prepare_transition',return_value={'archive':str(self.root),'state':'prepared'}) as prepare:
            with self.assertRaises(SystemExit):prepare_onedir_main.main()
        self.assertEqual(output.read_bytes(),original);prepare.assert_not_called()

    def test_cli_refuses_an_incomplete_protocol2_transaction_before_archiving(self):
        from unittest.mock import patch
        import prepare_onedir_main
        from update_directory_install import area_for
        area=area_for(self.target);area.mkdir();(area/'journal.json').write_text('{}')
        args=['Prepare-OnedirTransition','--target',str(self.target),'--manifest',str(self.manifest)]
        with patch.object(sys,'argv',args),patch.object(prepare_onedir_main,'prepare_transition') as prepare:
            with self.assertRaises(SystemExit):prepare_onedir_main.main()
        prepare.assert_not_called()
        for path in (self.paths['backup'],self.paths['lock']):self.assertEqual(path.read_bytes(),self.before[path.name])

if __name__=='__main__':unittest.main()
