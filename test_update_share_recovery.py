from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
import update_client as client


class ShareRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.manager = client.UpdateManager(lambda: None, home=Path(self.folder.name) / 'Updates')
        self.path = r'\\server\SoftIP-Update\releases'
        self.manager.configure({'share_path': self.path})

    def test_authentication_error_remains_actionable_if_open_loses_the_windows_code(self):
        with patch.object(Path, 'open', side_effect=PermissionError(13, 'denied')), \
                patch.object(Path, 'stat', side_effect=OSError(13, 'denied', None, 1326)):
            self.manager.check()
            self.manager.thread.join(2)
        state = self.manager.snapshot()
        self.assertEqual((state['state'], state['code'], state['windows_error']), ('error', 'SHARE_AUTH', 1326))
        self.assertFalse(self.manager.activity.paused)
        self.assertIsNone(self.manager.manifest)

    def test_windows_login_is_followed_by_signed_manifest_check_of_the_same_folder(self):
        manifest = {'version': '9.0.0', 'notes': 'QA'}
        with patch.object(client, '_connect_windows_share') as connect, \
                patch.object(client, '_read_share_file', side_effect=[b'manifest', b'signature']) as read, \
                patch.object(client, 'verify_manifest', return_value=manifest) as verify:
            self.manager.connect()
            self.manager.thread.join(2)
        connect.assert_called_once_with(r'\\server\SoftIP-Update')
        self.assertEqual(read.call_args_list[0].args[0], Path(self.path) / 'version.json')
        verify.assert_called_once_with(b'manifest', b'signature', client.APP_VERSION)
        self.assertEqual(self.manager.snapshot()['state'], 'available')

    def test_cancelled_windows_login_does_not_check_or_change_settings(self):
        with patch.object(client, '_connect_windows_share', side_effect=OSError(0, 'cancelled', None, 1223)), \
                patch.object(client, 'verify_manifest') as verify:
            self.manager.connect()
            self.manager.thread.join(2)
        verify.assert_not_called()
        self.assertEqual(self.manager.snapshot()['code'], 'SHARE_CANCELLED')
        self.assertEqual(self.manager.snapshot()['share_path'], self.path)
        self.assertFalse(self.manager.activity.paused)


if __name__ == '__main__':
    unittest.main()
