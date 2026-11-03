"""Run document API regression with an isolated profile and a test license fixture."""
import os
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="Regular expression for retrying selected existing cases.")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="softip-qa-profile-") as profile, patch.dict(
        os.environ, {"APPDATA": profile, "LOCALAPPDATA": profile}
    ):
        import unified_app
        from test_full_app import run as full
        from test_annex_62175 import run as annex

        license_fixture = Mock()
        license_fixture.status.return_value = {"valid": True, "state": "qa_fixture"}
        with patch.object(unified_app, "LicenseManager", return_value=license_fixture):
            app = unified_app.RunningApp(port=0, quiet=True)
        thread = Thread(target=app.serve, kwargs={"no_browser": True}, daemon=True)
        thread.start()
        try:
            port = app.server.server_port
            result = full(port, "phase1_source_regression", only=args.only)
            if result["failed"]:
                return 1
            annex(port, "phase1_source_annex")
            return 0
        finally:
            app.shutdown()
            thread.join(timeout=15)


if __name__ == "__main__":
    raise SystemExit(main())
