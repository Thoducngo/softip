from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import platform
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
import uuid
import traceback
from ctypes import wintypes
from pathlib import Path

from license_ca import contents as ca_contents
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding


# License protocol version and storage remain stable across SoftIP product updates.
APP_VERSION = "softip-license-v1"
MAX_OFFLINE_SECONDS = 24 * 60 * 60
ONLINE_RECHECK_SECONDS = 15 * 60
LICENSE_SERVER_URL = "https://softip-license.thod-ngo90.workers.dev"
LICENSE_PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAvJgAd1YC6C9FawRghChG
Tha7WErikKW5bhpbwQhVV1GB70qLGKzmipsO9I7dWJv1K2MkJ2dm6q/541FlSr+Q
3nUTQLGcHHyi9+h5DjzXlelaIF+2U4A5k6bWwY/uK+1sYRIlLGzR9C3WgYGk2q9D
KcabvplsH1f2om6QhWZRPGyfgwqZgYWpgBW3+cn3Bd/HQPMRzeGwzaNtjgkSqwhi
csia5BxwgYnE0Face/vUeJz+la21LLV36JzzxMbpJ1KnbAxhwxCCxZ4LNadgRc6x
pYzulTjHZcVwVj09gyLvBrkaVx0qV6Ac9yXw7RCvwGOnJ5dlnGzk2ZVeDLryEclf
mwEzxakeURqp0PeSuG4npbjuQjqnBmGk0b/cdV64t+Jj6Iz9pqTBQTssusBYLfDn
lymK6gzzLLCE2gMG3ASH9dzQk/jx3u5ee/xB9u9mUr08d5TDCRXbPIkm4KGc5uik
cgaTsKv4jK5YmxtC02nqIVEDkxwuo2xJg9CTkcA8J3LJAgMBAAE=
-----END PUBLIC KEY-----
"""
APP_NAMESPACE = "SoftIP-License-thod-ngo90-v1"


class LicenseError(Exception):
    def __init__(self, message: str, code: str = "license_error"):
        super().__init__(message)
        self.code = code


def _https_context() -> ssl.SSLContext:
    """Load public CA roots from memory, independent of temporary file paths."""
    # Construct a verified context directly. create_default_context also opens
    # environment-selected files (including SSLKEYLOGFILE), which may not exist
    # on another PC. The mandatory public roots are part of our program code.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.load_verify_locations(cadata=ca_contents())
    # Keep Windows / administrator-provided trust where it is available.
    # Failure to open optional default paths cannot remove the public roots.
    try:
        context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    except OSError:
        pass
    return context


def _record_network_error(exc: Exception):
    """Local diagnostic only: no request payload, key or response body."""
    try:
        reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        def safe(value):
            import re
            return re.sub(r"HAVIP-[A-Z0-9-]+", "[redacted]", str(value))[:2500]
        report = {"app_version": "2.1.9", "recorded_at_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(), "frozen": bool(getattr(__import__("sys"), "frozen", False)),
                  "type": type(exc).__name__, "message": safe(exc),
                  "reason_type": type(reason).__name__, "reason": safe(reason),
                  "errno": getattr(reason, "errno", None), "winerror": getattr(reason, "winerror", None),
                  "traceback": safe("".join(traceback.format_exception(type(exc), exc, exc.__traceback__))),
                  "no_key_or_request_body_logged": True}
        path = _state_dir() / "last_connection_error.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf8")
    except Exception:
        pass


def _network_failure(exc: Exception) -> LicenseError:
    _record_network_error(exc)
    reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
    if isinstance(reason, ssl.SSLCertVerificationError):
        message = "Không xác minh được chứng chỉ HTTPS của máy chủ giấy phép. Anh kiểm tra ngày giờ Windows và kết nối mạng. (LIC-TLS)"
    elif isinstance(reason, socket.gaierror):
        message = "Không tìm thấy địa chỉ máy chủ giấy phép. Anh kiểm tra Internet hoặc DNS trên máy này. (LIC-DNS)"
    elif isinstance(reason, (TimeoutError, socket.timeout)):
        message = "Kết nối máy chủ giấy phép quá thời gian chờ. Anh kiểm tra Internet rồi thử lại. (LIC-TIMEOUT)"
    elif isinstance(exc, urllib.error.HTTPError):
        message = f"Máy chủ hoặc cổng mạng đang chặn/gián đoạn kết nối giấy phép. Anh thử lại sau. (LIC-HTTP-{exc.code})"
    elif isinstance(exc, (ValueError, UnicodeError)):
        message = "Kết nối giấy phép nhận được dữ liệu không hợp lệ. Anh kiểm tra mạng hoặc proxy trên máy này. (LIC-RESPONSE)"
    else:
        message = "Không kết nối được máy chủ giấy phép. Anh kiểm tra Internet, proxy hoặc phần mềm bảo mật trên máy này. (LIC-NET)"
    return LicenseError(message, "network_unavailable")


def _state_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    return base / "SoftIP" / "License"


def _state_path() -> Path:
    return _state_dir() / "license_v1.json"


def _base64url_decode(value: str) -> bytes:
    raw = value.encode("ascii")
    return base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4))


def _read_machine_seed() -> str:
    if os.name == "nt":
        try:
            import winreg

            access = winreg.KEY_READ
            if hasattr(winreg, "KEY_WOW64_64KEY"):
                access |= winreg.KEY_WOW64_64KEY
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
                0,
                access,
            ) as key:
                value, _ = winreg.QueryValueEx(key, "MachineGuid")
                if value:
                    return str(value)
        except OSError:
            pass
    path = _state_dir() / "device_seed.txt"
    try:
        seed = path.read_text(encoding="ascii").strip()
        if seed:
            return seed
    except OSError:
        pass
    seed = str(uuid.uuid4())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(seed, encoding="ascii")
    return seed


def device_id() -> str:
    material = f"{APP_NAMESPACE}|{_read_machine_seed()}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _dpapi_protect(value: str) -> str:
    raw = value.encode("utf-8")
    if os.name != "nt":
        return "plain:" + base64.b64encode(raw).decode("ascii")
    buffer = ctypes.create_string_buffer(raw)
    source = _DataBlob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    target = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptProtectData(
        ctypes.byref(source),
        "SoftIP License",
        None,
        None,
        None,
        0x01,
        ctypes.byref(target),
    ):
        raise OSError("Không thể bảo vệ mã giấy phép trên Windows.")
    try:
        protected = ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)
    return "dpapi:" + base64.b64encode(protected).decode("ascii")


def _dpapi_unprotect(value: str) -> str:
    if value.startswith("plain:") and os.name != "nt":
        return base64.b64decode(value[6:]).decode("utf-8")
    if not value.startswith("dpapi:") or os.name != "nt":
        raise OSError("Dữ liệu mã giấy phép không hợp lệ.")
    protected = base64.b64decode(value[6:])
    buffer = ctypes.create_string_buffer(protected)
    source = _DataBlob(len(protected), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    target = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        0x01,
        ctypes.byref(target),
    ):
        raise OSError("Không thể đọc mã giấy phép đã lưu trên máy này.")
    try:
        raw = ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)
    return raw.decode("utf-8")


class LicenseManager:
    def __init__(
        self,
        server_url: str | None = None,
        public_key_pem: bytes | None = None,
        state_path: Path | None = None,
        app_version: str = APP_VERSION,
        timeout: float = 12.0,
        device_identifier: str | None = None,
    ):
        self.server_url = (server_url or os.environ.get("SOFTIP_LICENSE_SERVER_URL") or LICENSE_SERVER_URL).rstrip("/")
        self.public_key_pem = public_key_pem or LICENSE_PUBLIC_KEY_PEM
        self.path = state_path or _state_path()
        self.app_version = app_version
        self.timeout = timeout
        self.device_identifier = device_identifier or device_id()
        self.device_name = platform.node()[:120]
        self._lock = threading.RLock()

    @property
    def admin_url(self) -> str:
        return self.server_url + "/admin"

    def _load_state(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return {}
            for key in ("last_online_check", "last_check_attempt", "max_seen_at"):
                if key in data:
                    data[key] = int(data[key])
            return data
        except (OSError, ValueError, TypeError, OverflowError):
            return {}

    def _save_state(self, data: dict):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    def _saved_key(self, state: dict) -> str:
        protected = str(state.get("protected_license_key") or "")
        if not protected:
            return ""
        try:
            return _dpapi_unprotect(protected)
        except (OSError, ValueError, UnicodeError):
            return ""

    def _verify_lease(self, lease: dict, current_time: int | None = None) -> dict:
        try:
            payload_bytes = _base64url_decode(str(lease["payload"]))
            signature = _base64url_decode(str(lease["signature"]))
            public_key = serialization.load_pem_public_key(self.public_key_pem)
            public_key.verify(signature, payload_bytes, padding.PKCS1v15(), hashes.SHA256())
            payload = json.loads(payload_bytes.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Invalid signed license payload")
        except (KeyError, ValueError, TypeError, InvalidSignature, UnicodeError) as exc:
            raise LicenseError("Giấy phép lưu trên máy không có chữ ký hợp lệ.", "invalid_lease") from exc
        now = int(time.time()) if current_time is None else int(current_time)
        try:
            issued_at = int(payload["issued_at"])
            expires_at = int(payload["expires_at"])
        except (KeyError, TypeError, ValueError) as exc:
            raise LicenseError("Nội dung giấy phép không hợp lệ.", "invalid_lease") from exc
        if payload.get("v") != 1 or payload.get("device_id") != self.device_identifier:
            raise LicenseError("Giấy phép không dành cho máy này.", "device_mismatch")
        if payload.get("app_version") != self.app_version:
            raise LicenseError("Giấy phép tạm không khớp phiên bản app.", "version_mismatch")
        if expires_at - issued_at > MAX_OFFLINE_SECONDS or expires_at <= issued_at:
            raise LicenseError("Thời hạn ngoại tuyến của giấy phép không hợp lệ.", "invalid_lease")
        if issued_at > now + 5 * 60:
            raise LicenseError("Đồng hồ máy tính không khớp với máy chủ giấy phép.", "clock_error")
        if expires_at <= now:
            raise LicenseError("Giấy phép ngoại tuyến đã hết hạn; cần kết nối Internet để kiểm tra lại.", "offline_expired")
        return payload

    def _status_from_lease(self, lease: dict, source: str, current_time: int | None = None) -> dict:
        payload = self._verify_lease(lease, current_time=current_time)
        return {
            "valid": True,
            "state": "valid",
            "source": source,
            "message": "Giấy phép đang hoạt động." if source == "online" else "Đang dùng giấy phép ngoại tuyến (tối đa 24 giờ).",
            "expires_at": int(payload["expires_at"]),
            "key_last4": str(payload.get("license_key_last4") or ""),
            "label": str(payload.get("label") or ""),
            "admin_url": self.admin_url,
        }

    def _online_validate(self, license_key: str) -> dict:
        if "REPLACE_AFTER_CLOUDFLARE_DEPLOY" in self.server_url:
            raise LicenseError("Máy chủ giấy phép chưa được cấu hình.", "network_unavailable")
        payload = json.dumps(
            {
                "license_key": license_key,
                "device_id": self.device_identifier,
                "device_name": self.device_name,
                "app_version": self.app_version,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self.server_url + "/v1/validate",
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": f"SoftIP/{self.app_version}"},
            method="POST",
        )
        for attempt in range(2):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout, context=_https_context()) as response:
                    data = json.loads(response.read().decode("utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("Unexpected license response type")
                break
            except urllib.error.HTTPError as exc:
                # A gateway/server outage is not a revocation of a signed lease.
                if exc.code in (408, 429) or exc.code >= 500:
                    failure = _network_failure(exc)
                else:
                    try:
                        rejection = json.loads(exc.read().decode("utf-8"))
                        if not isinstance(rejection, dict) or not rejection.get("code"):
                            raise ValueError("Unrecognized server response")
                    except (ValueError, UnicodeError):
                        failure = _network_failure(exc)
                    else:
                        exc.close()
                        raise LicenseError(str(rejection.get("error") or "Máy chủ từ chối giấy phép."), str(rejection["code"])) from exc
                exc.close()
                if attempt == 1:
                    raise failure from exc
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                if attempt == 1:
                    raise _network_failure(exc) from exc
        if not data.get("ok") or not isinstance(data.get("lease"), dict):
            raise LicenseError(str(data.get("error") or "Phản hồi giấy phép không hợp lệ."), str(data.get("code") or "invalid_response"))
        self._verify_lease(data["lease"])
        return data["lease"]

    def activate(self, license_key: str) -> dict:
        key = str(license_key or "").strip().upper()
        if not key:
            raise LicenseError("Anh nhập mã giấy phép trước nhé.", "missing_license")
        with self._lock:
            lease = self._online_validate(key)
            state = {
                "protected_license_key": _dpapi_protect(key),
                "lease": lease,
                "last_online_check": int(time.time()),
                "last_check_attempt": int(time.time()),
                "max_seen_at": int(time.time()),
            }
            self._save_state(state)
            return self._status_from_lease(lease, "online")

    def status(self, refresh: bool = False) -> dict:
        with self._lock:
            state = self._load_state()
            key = self._saved_key(state)
            lease = state.get("lease") if isinstance(state.get("lease"), dict) else None
            if not key:
                return {
                    "valid": False,
                    "state": "unlicensed",
                    "source": "none",
                    "message": "Chưa kích hoạt giấy phép cho máy này.",
                    "admin_url": self.admin_url,
                }
            now = int(time.time())
            if now + 300 < int(state.get("max_seen_at") or 0):
                return {"valid": False, "state": "clock_error", "source": "offline",
                        "message": "Đồng hồ Windows đã lùi so với lần dùng trước. Anh chỉnh lại ngày giờ rồi kiểm tra lại.",
                        "admin_url": self.admin_url}
            state["max_seen_at"] = max(now, int(state.get("max_seen_at") or 0))
            self._save_state(state)
            network_message = ""
            should_refresh = refresh or now - int(state.get("last_check_attempt") or 0) >= ONLINE_RECHECK_SECONDS
            if should_refresh:
                state["last_check_attempt"] = now
                self._save_state(state)
                try:
                    lease = self._online_validate(key)
                    state["lease"] = lease
                    state["last_online_check"] = now
                    self._save_state(state)
                    return self._status_from_lease(lease, "online")
                except LicenseError as exc:
                    if exc.code != "network_unavailable":
                        state.pop("lease", None)
                        self._save_state(state)
                        return {
                            "valid": False,
                            "state": exc.code,
                            "source": "online",
                            "message": str(exc),
                            "admin_url": self.admin_url,
                        }
                    network_message = str(exc)
            if lease:
                try:
                    return self._status_from_lease(lease, "offline")
                except LicenseError as exc:
                    return {
                        "valid": False,
                        "state": exc.code,
                        "source": "offline",
                        "message": " ".join(x for x in (str(exc), network_message) if x),
                        "admin_url": self.admin_url,
                    }
            return {
                "valid": False,
                "state": "network_required",
                "source": "none",
                "message": network_message or "Cần kết nối Internet để kiểm tra giấy phép lần đầu.",
                "admin_url": self.admin_url,
            }

    def require_valid(self, refresh: bool = False) -> dict:
        status = self.status(refresh=refresh)
        if not status.get("valid"):
            raise LicenseError(str(status.get("message") or "Giấy phép không hợp lệ."), str(status.get("state") or "license_error"))
        return status
