from pathlib import Path
import base64, hashlib, io, json, sys, tempfile, unittest, zipfile
sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import update_protocol as protocol

class BundleProtocolTests(unittest.TestCase):
    def test_signed_protocol_two_zip_is_supported_without_weakening_protocol_one(self):
        key=Ed25519PrivateKey.generate()
        public=base64.b64encode(key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()
        manifest=dict(app_id='SoftIP',manifest_format=1,updater_protocol=2,version='2.1.31',
            filename='SoftIP.zip',size=100,sha256='a'*64,notes='',
            database_contract='softip-file-documents-v1',released_at='2026-11-18T00:00:00Z')
        raw=protocol.manifest_bytes(manifest)
        self.assertEqual(protocol.verify_manifest(raw,base64.b64encode(key.sign(raw)),public_key_b64=public),manifest)
        manifest['filename']='SoftIP.exe'
        raw=protocol.manifest_bytes(manifest)
        with self.assertRaises(protocol.UpdateError):
            protocol.verify_manifest(raw,base64.b64encode(key.sign(raw)),public_key_b64=public)

    def test_equal_version_is_only_allowed_for_the_one_time_onefile_transition(self):
        from update_bundle import install_allowed
        self.assertTrue(install_allowed('2.1.31','2.1.31',2,has_internal=False))
        self.assertFalse(install_allowed('2.1.31','2.1.31',2,has_internal=True))
        self.assertFalse(install_allowed('2.1.32','2.1.32',2,has_internal=False))
        self.assertFalse(install_allowed('2.1.31','2.1.30',2,has_internal=False))

    def test_zip_rejects_traversal_aliases_links_and_unrelated_user_files(self):
        from update_bundle import archive_members
        for names in [('SoftIP.exe','../bad'),('SoftIP.exe','_internal/../../bad'),
                      ('SoftIP.exe','Invitation/user.docx'),('SoftIP.exe','_internal/A','_internal/a'),
                      ('SoftIP.exe','_internal/CON.txt'),('SoftIP.exe','_internal/a:stream'),
                      ('SoftIP.exe','_internal/a.'),('SoftIP.exe','_internal/a\\b')]:
            data=io.BytesIO()
            with zipfile.ZipFile(data,'w') as z:
                for name in names:z.writestr(name,b'file')
            data.seek(0)
            with zipfile.ZipFile(data) as z, self.assertRaises(protocol.UpdateError):archive_members(z)

    def test_inventory_rejects_missing_changed_and_unlisted_files(self):
        from update_bundle import write_inventory, verify_tree
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'_internal').mkdir();(root/'SoftIP.exe').write_bytes(b'exe')
            (root/'_internal'/'library.dll').write_bytes(b'library')
            write_inventory(root,'2.1.31');verify_tree(root,'2.1.31',check_exe=False)
            (root/'_internal'/'library.dll').write_bytes(b'changed')
            with self.assertRaises(protocol.UpdateError):verify_tree(root,'2.1.31',check_exe=False)

if __name__=='__main__':unittest.main()
