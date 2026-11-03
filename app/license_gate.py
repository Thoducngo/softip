from http import HTTPStatus
import json
import urllib.parse

class LicenseGateMixin:
    def _license_allowed(self):
        status = self.server.license.status(refresh=False)
        if status.get("valid"):
            return True
        body = json.dumps({"error": status.get("message") or "Chưa kích hoạt SoftIP.",
                           "code": status.get("state") or "unlicensed"}, ensure_ascii=False).encode("utf8")
        self.send_response(HTTPStatus.FORBIDDEN)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
        return False

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if (path.startswith("/api/") and path != "/api/config" or path == "/download") and not self._license_allowed():
            return
        super().do_GET()

    def do_POST(self):
        if urllib.parse.urlsplit(self.path).path != "/api/shutdown" and not self._license_allowed():
            return
        super().do_POST()
