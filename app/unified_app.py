from __future__ import annotations

import argparse
import json
import sys
import threading
import traceback
import urllib.parse
import urllib.request
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import filing_app
import granting_app
import publication_app
import design_app
import design_filing_app
import invitation_app
from branding import decorate_page
from focus_preview import FocusPreviewMixin, PreviewStore
from desktop_window import DesktopWindow
from title_suggestion import TitleSuggestionMixin, TitleSuggester
from ui_preferences import UIPreferences
from app_version import APP_VERSION
from license_client import LicenseError, LicenseManager
from license_gate import LicenseGateMixin
from update_client import (UpdateManager, UpdateActivity, UpdateRequestMixin,
                           recover_before_startup, write_startup_health)
from update_protocol import UpdateError


APP_TITLE = "SoftIP"
VERSION = APP_VERSION



DASHBOARD_HTML = decorate_page(
    (Path(__file__).resolve().parent / 'ui' / 'focus-dashboard.html').read_text(encoding='utf-8'),
    dashboard=True,
)


def _module_html(html: str) -> str:
    """Hide each legacy exit button because the unified toolbar owns shutdown."""
    return decorate_page(html).replace("</style>", "#shutdown{display:none!important}</style>", 1)


publication_app.HTML = _module_html(publication_app.HTML)
filing_app.HTML = _module_html(filing_app.HTML)
granting_app.HTML = _module_html(granting_app.HTML)


class FilingHandler(LicenseGateMixin, TitleSuggestionMixin, FocusPreviewMixin, filing_app.RequestHandler):
    pass


class PublicationHandler(LicenseGateMixin, TitleSuggestionMixin, FocusPreviewMixin, publication_app.RequestHandler):
    pass


class GrantingHandler(LicenseGateMixin, TitleSuggestionMixin, FocusPreviewMixin, granting_app.Handler):
    pass


class DesignGrantingHandler(LicenseGateMixin, TitleSuggestionMixin, design_app.Handler):
    pass


class UnifiedServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        if sys.stderr is None:
            return
        try:
            traceback.print_exc(file=sys.stderr)
        except Exception:
            pass


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "SoftIP/" + APP_VERSION


    def log_message(self, format, *args):
        if getattr(self.server, "quiet", False) or sys.stderr is None:
            return
        try:
            super().log_message(format, *args)
        except (OSError, ValueError):
            # A detached desktop process can retain an unusable stderr handle.
            # Request logging must never prevent the HTTP response.
            pass

    def _send(self, payload: bytes, content_type: str, status=HTTPStatus.OK):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, data, status=HTTPStatus.OK):
        self._send(
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 64 * 1024:
                raise ValueError
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as exc:
            raise ValueError("Yêu cầu không hợp lệ.") from exc

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            html = DASHBOARD_HTML.replace(
                "__FILING_URL__", self.server.filing_url  # type: ignore[attr-defined]
            ).replace(
                "__PUBLICATION_URL__", self.server.publication_url  # type: ignore[attr-defined]
            ).replace(
                "__GRANTING_URL__", self.server.granting_url  # type: ignore[attr-defined]
            ).replace(
                "__DESIGN_GRANTING_URL__", self.server.design_granting_url  # type: ignore[attr-defined]
            ).replace(
                "__DESIGN_FILING_URL__", self.server.design_filing_url  # type: ignore[attr-defined]
            ).replace("__INVITATION_URL__", self.server.invitation_url)
            html = html.replace("__SOFTIP_THEME__", self.server.ui_preferences.get_theme())
            html = html.replace("__UPDATE_TOKEN__", self.server.updates.token)
            self._send(html.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/update/status":
            self._json(self.server.updates.snapshot())
            return
        if parsed.path in ("/update-ui.js", "/update-ui.css"):
            name = parsed.path[1:]
            self._send((Path(__file__).resolve().parent / "ui" / name).read_bytes(),
                       "text/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8")
            return
        if parsed.path == "/api/license-status":
            self._json(self.server.license.status(refresh=urllib.parse.parse_qs(parsed.query).get("refresh") == ["1"]))
            return
        if parsed.path == "/api/ui-preferences":
            self._json({"theme": self.server.ui_preferences.get_theme()})
            return
        if parsed.path == "/desktop-controls.js":
            self._send((Path(__file__).resolve().parent / "ui" / "desktop-controls.js").read_bytes(), "text/javascript; charset=utf-8")
            return
        self._json({"error": "Không tìm thấy địa chỉ này."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        try:
            body = self._read_json()
            if self.path.startswith("/api/update/"):
                import secrets
                host = self.headers.get("Host", "")
                origin = self.headers.get("Origin")
                allowed = (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                if (host not in allowed or (origin and origin != "http://" + host)
                    or self.headers.get_content_type() != "application/json"
                    or not secrets.compare_digest(self.headers.get("X-SoftIP-Update-Token", ""), self.server.updates.token)):
                    raise ValueError("Yêu cầu cập nhật phải được gửi từ cửa sổ SoftIP.")
                action = self.path.rsplit("/", 1)[-1]
                if action == "check":
                    self._json(self.server.updates.check())
                elif action == "connect":
                    self._json(self.server.updates.connect())
                elif action == "configure":
                    self._json(self.server.updates.configure(body))
                elif action == "install":
                    self._json(self.server.updates.install())
                else:
                    self._json({"error": "Không tìm thấy thao tác cập nhật."}, HTTPStatus.NOT_FOUND)
                return
            if self.path == "/api/license-activate":
                host = self.headers.get("Host", "")
                origin = self.headers.get("Origin")
                allowed_hosts = (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                if host not in allowed_hosts or (origin and origin != "http://" + host):
                    raise ValueError("Yêu cầu phải được gửi từ cửa sổ SoftIP.")
                self._json(self.server.license.activate(str(body.get("license_key") or "")))
                return
            if self.path == "/api/ui-preferences":
                host = self.headers.get("Host", "")
                origin = self.headers.get("Origin")
                allowed_hosts = (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
                if host not in allowed_hosts or (origin and origin != "http://" + host):
                    raise ValueError("Yêu cầu phải được gửi từ cửa sổ SoftIP.")
                self._json(self.server.ui_preferences.set_theme(body.get("theme")))
                return
            if self.path == "/api/window":
                origin = self.headers.get("Origin")
                if origin and origin != f"http://127.0.0.1:{self.server.server_address[1]}":
                    raise ValueError("Nguồn yêu cầu cửa sổ không hợp lệ.")
                self._json(self.server.desktop_window.command(body.get("token"), body.get("action")))
                return
            if self.path == "/api/shutdown":
                self._json({"ok": True})
                threading.Thread(target=self.server.shutdown_all, daemon=True).start()  # type: ignore[attr-defined]
                return
            self._json({"error": "Không tìm thấy địa chỉ này."}, HTTPStatus.NOT_FOUND)
        except UpdateError as exc:
            self._json({"error": str(exc), "code": exc.code}, HTTPStatus.BAD_REQUEST)
        except LicenseError as exc:
            self._json({"error": str(exc), "code": exc.code}, HTTPStatus.FORBIDDEN)
        except ValueError as exc:
            self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._json({"error": f"Lỗi không mong muốn: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)


class RunningApp:
    def __init__(self, port: int = 0, quiet: bool = False):

        self.license = LicenseManager()
        self.filing_state = filing_app.AppState()
        self.filing_server = filing_app.SafeThreadingHTTPServer(
            ("127.0.0.1", 0), FilingHandler
        )
        self.filing_server.state = self.filing_state
        self.filing_server.quiet = quiet

        self.publication_state = publication_app.AppState()
        self.publication_server = publication_app.SafeThreadingHTTPServer(
            ("127.0.0.1", 0), PublicationHandler
        )
        self.publication_server.state = self.publication_state
        self.publication_server.quiet = quiet

        self.granting_server = UnifiedServer(
            ("127.0.0.1", 0), GrantingHandler
        )
        self.granting_server.quiet = quiet

        self.design_granting_server = UnifiedServer(
            ("127.0.0.1", 0), DesignGrantingHandler
        )
        self.design_granting_server.quiet = quiet

        self.design_filing_server = design_filing_app.create_server()
        self.design_filing_server.quiet = quiet

        self.invitation_server = invitation_app.create_server()
        self.invitation_server.quiet = quiet

        for module_server in (self.filing_server, self.publication_server, self.granting_server,
                              self.design_granting_server, self.design_filing_server, self.invitation_server):
            module_server.license = self.license
        for module_server in (self.design_filing_server, self.invitation_server):
            module_server.RequestHandlerClass = type("Licensed" + module_server.RequestHandlerClass.__name__,
                                                    (LicenseGateMixin, module_server.RequestHandlerClass), {})
        title_suggester = TitleSuggester()
        for module_server in (self.filing_server, self.publication_server,
                              self.granting_server, self.design_granting_server, self.design_filing_server, self.invitation_server):
            module_server.title_suggester = title_suggester

        for module_server in (self.filing_server, self.publication_server, self.granting_server):
            module_server.focus_preview = PreviewStore()

        self.server = UnifiedServer(("127.0.0.1", port), DashboardHandler)
        self.server.quiet = quiet
        self.server.license = self.license
        self.server.ui_preferences = UIPreferences()
        self.server.filing_url = f"http://127.0.0.1:{self.filing_server.server_address[1]}/"
        self.server.publication_url = f"http://127.0.0.1:{self.publication_server.server_address[1]}/"
        self.server.granting_url = f"http://127.0.0.1:{self.granting_server.server_address[1]}/"
        self.server.design_granting_url = f"http://127.0.0.1:{self.design_granting_server.server_address[1]}/"
        self.server.design_filing_url = f"http://127.0.0.1:{self.design_filing_server.server_address[1]}/"
        self.server.invitation_url = f"http://127.0.0.1:{self.invitation_server.server_address[1]}/"
        self.server.shutdown_all = self.shutdown
        self.desktop_window = DesktopWindow(self.shutdown)
        self.server.desktop_window = self.desktop_window
        self.update_activity = UpdateActivity()
        for module_server in (self.filing_server, self.publication_server, self.granting_server,
                              self.design_granting_server, self.design_filing_server, self.invitation_server):
            module_server.update_activity = self.update_activity
            module_server.RequestHandlerClass = type(
                "UpdateSafe" + module_server.RequestHandlerClass.__name__,
                (UpdateRequestMixin, module_server.RequestHandlerClass), {})
        self.server.updates = UpdateManager(self.shutdown, self.update_activity)
        self.update_health = None

        self._threads = [
            threading.Thread(target=self.filing_server.serve_forever, daemon=True),
            threading.Thread(target=self.publication_server.serve_forever, daemon=True),
            threading.Thread(target=self.granting_server.serve_forever, daemon=True),
            threading.Thread(target=self.design_granting_server.serve_forever, daemon=True),
            threading.Thread(target=self.design_filing_server.serve_forever, daemon=True),
            threading.Thread(target=self.invitation_server.serve_forever, daemon=True),
        ]
        self._closed = False

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}/"

    def start_modules(self):
        for thread in self._threads:
            thread.start()

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self.desktop_window.close()
        for server in (self.filing_server, self.publication_server, self.granting_server, self.design_granting_server, self.design_filing_server, self.invitation_server):
            try:
                server.shutdown()
            except Exception:
                pass
        try:
            self.server.shutdown()
        except Exception:
            pass

    def close(self):
        for server in (
            self.filing_server,
            self.publication_server,
            self.granting_server,
            self.design_granting_server,
            self.design_filing_server,
            self.invitation_server,
            self.server,
        ):
            try:
                server.server_close()
            except Exception:
                pass
        self.filing_state.cleanup()
        self.publication_state.cleanup()
        self.design_filing_server.state.cleanup()
        self.invitation_server.state.cleanup()

    def serve(self, no_browser: bool = False):
        self.start_modules()
        threading.Timer(1.5, self.server.updates.auto_check).start()
        if self.update_health:
            module_urls = [self.server.filing_url, self.server.publication_url, self.server.granting_url,
                           self.server.design_granting_url, self.server.design_filing_url, self.server.invitation_url]
            threading.Thread(target=write_startup_health,
                             args=(*self.update_health, self.url, module_urls), daemon=True).start()
        if sys.stdout is not None:
            print(self.url, flush=True)
        if not no_browser:
            def open_window():
                if not self.desktop_window.launch(self.url):
                    webbrowser.open(self.url, new=1)
            threading.Timer(0.7, open_window).start()
        try:
            self.server.serve_forever(poll_interval=0.25)
        finally:
            self.shutdown()
            self.close()


def run_smoke_test(result_path: str):
    app = RunningApp(quiet=True)
    app.start_modules()
    thread = threading.Thread(target=app.server.serve_forever, daemon=True)
    thread.start()
    result: dict[str, object] = {}
    failure: Exception | None = None
    try:
        with urllib.request.urlopen(app.url, timeout=10) as response:
            html = response.read()
            result["dashboard_status"] = response.status
            result["has_unified_title"] = b"<title>SoftIP</title>" in html
            result["softip_brand_icon"] = b'class="softip-brand-icon"' in html and b'alt="SoftIP"' in html
            result["glass_desk_default"] = b'glass-workflow' in html and b'glass-desk' in html
            result["design_credit"] = b"design by Thod.Ngo" in html
            result["has_filing_card"] = b'data-stage="filing"' in html
            result["has_publication_card"] = b"Publication" in html
            result["has_granting_card"] = b"Granting" in html
        with urllib.request.urlopen(app.server.filing_url, timeout=10) as response:
            filing_html = response.read()
            result["filing_status"] = response.status
            result["filing_v23"] = b"Version 2.3" in filing_html
            result["filing_new_recipients"] = all(
                name in filing_html
                for name in (
                    b"SIMAT IP FIRM",
                    b"PANASONIC APPLIANCES VIETNAM CO., LTD.",
                    b"BE-IP CONSULTANCY LTD.",
                )
            )
        with urllib.request.urlopen(app.server.publication_url, timeout=10) as response:
            publication_html = response.read()
            result["publication_status"] = response.status
            result["publication_ui"] = b"SoftIP - Publication" in publication_html
            result["publication_new_recipients"] = all(
                name in publication_html
                for name in (
                    b"SIMAT IP FIRM",
                    b"PANASONIC APPLIANCES VIETNAM CO., LTD.",
                    b"BE-IP CONSULTANCY LTD.",
                )
            )
        with urllib.request.urlopen(app.server.granting_url, timeout=10) as response:
            granting_html = response.read()
            result["granting_status"] = response.status
            result["granting_ui"] = b"SoftIP - Granting" in granting_html
            result["granting_utility_option"] = b"utility_solution" in granting_html
        with urllib.request.urlopen(app.server.design_granting_url, timeout=10) as response:
            design_html = response.read()
            result["design_granting_status"] = response.status
            result["design_granting_ui"] = b'/app.js' in design_html and b'drawingsList' in design_html
        with urllib.request.urlopen(app.server.design_filing_url, timeout=10) as response:
            design_filing_html = response.read()
            result["design_filing_status"] = response.status
            result["design_filing_ui"] = b'/design-filing.js' in design_filing_html and b'recipient_profile' in design_filing_html
        required = (
            result["has_unified_title"],
            result["softip_brand_icon"],
            result["glass_desk_default"],
            result["design_credit"],
            result["has_filing_card"],
            result["has_publication_card"],
            result["has_granting_card"],
            result["filing_v23"],
            result["filing_new_recipients"],
            result["publication_ui"],
            result["publication_new_recipients"],
            result["granting_ui"],
            result["granting_utility_option"],
            result["design_granting_ui"],
            result["design_filing_ui"],
        )
        if not all(required):
            raise RuntimeError("Giao diện tích hợp không đầy đủ.")
    except Exception as exc:
        failure = exc
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        app.shutdown()
        app.close()
    path = Path(result_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if failure:
        raise failure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--smoke-test-result")
    parser.add_argument("--update-health-file")
    parser.add_argument("--update-health-token")
    args = parser.parse_args()
    if args.smoke_test_result:
        run_smoke_test(args.smoke_test_result)
        return
    if not args.update_health_file and recover_before_startup():
        return
    app = RunningApp(port=args.port, quiet=args.quiet)
    if args.update_health_file and args.update_health_token:
        app.update_health = (args.update_health_file, args.update_health_token)
    app.serve(no_browser=args.no_browser)


if __name__ == "__main__":
    main()
