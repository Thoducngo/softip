import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "app"))

from tools import repair_client_update as repair
from update_protocol import UpdateError


class ClientUpdateRepairTests(unittest.TestCase):
    def test_wrong_paths_are_rejected_before_opening_network(self):
        for path in (r"C:\SoftIP-Update", r"\\?\C:\share", r"\\server\share\other", "https://server/share"):
            with self.subTest(path=path), patch.object(repair, "_inspect_release") as inspect:
                with self.assertRaises(UpdateError):
                    repair.prepare_connection(path, 101, lambda message: None)
                inspect.assert_not_called()

    def test_existing_access_does_not_prompt_for_credentials(self):
        with patch.object(repair, "_inspect_release", return_value="2.1.28") as inspect, \
             patch.object(repair, "_connect_windows_share") as connect:
            self.assertEqual(
                repair.prepare_connection(repair.DEFAULT_SHARE + "\\", 101, lambda message: None),
                (repair.DEFAULT_SHARE, "2.1.28"),
            )
            inspect.assert_called_once_with(Path(repair.DEFAULT_SHARE))
            connect.assert_not_called()

    def test_access_denied_uses_windows_login_and_verifies_again(self):
        with patch.object(repair, "_inspect_release", side_effect=[PermissionError(13, "denied"), "2.1.28"]) as inspect, \
             patch.object(repair, "_connect_windows_share") as connect:
            repair.prepare_connection(repair.DEFAULT_SHARE, 101, lambda message: None)
            connect.assert_called_once_with(repair.DEFAULT_SHARE, owner=101)
            self.assertEqual(inspect.call_count, 2)

    def test_rejected_signature_does_not_prompt_or_allow_configuration(self):
        with patch.object(repair, "_inspect_release", side_effect=UpdateError("SIGNATURE", "invalid")), \
             patch.object(repair, "_connect_windows_share") as connect:
            with self.assertRaisesRegex(UpdateError, "invalid"):
                repair.prepare_connection(repair.DEFAULT_SHARE, 101, lambda message: None)
            connect.assert_not_called()

    def test_rejects_wrong_executable_hash(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            payload = root / "SoftIP.exe"
            payload.write_bytes(b"wrong binary")
            manifest = {"filename": payload.name, "size": payload.stat().st_size, "sha256": "0"*64, "version": "2.1.28"}
            with patch.object(repair, "_read_share_file", return_value=b"test"), \
                 patch.object(repair, "verify_manifest", return_value=manifest):
                with self.assertRaises(UpdateError) as error:
                    repair._inspect_release(root)
                self.assertEqual(error.exception.code, "HASH")


if __name__ == "__main__":
    unittest.main()
