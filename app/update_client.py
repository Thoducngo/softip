"""Optional, signed LAN updates. No network I/O runs on the GUI/request thread."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading
import time
import uuid

from app_version import APP_VERSION
from update_protocol import (
    MAX_MANIFEST_BYTES, UpdateError, safe_local_path, sha256_file,
    verify_manifest, verify_payload, version_tuple,
)


def _read_share_file(path: Path, limit: int) -> bytes:
    try:
        with path.open("rb") as stream:
            return stream.read(limit)
    except OSError as exc:
        if os.name == "nt" and getattr(exc, "winerror", None) is None:
            # Python's file open can collapse SMB authentication errors to errno.
            # Windows stat can preserve the original error code.
            path.stat()
        raise


def _connect_windows_share(share: str) -> None:
    import ctypes
    from ctypes import wintypes

    class NetworkResource(ctypes.Structure):
        _fields_ = [
            ("scope", wintypes.DWORD), ("type", wintypes.DWORD),
            ("display", wintypes.DWORD), ("usage", wintypes.DWORD),
            ("local", wintypes.LPWSTR), ("remote", wintypes.LPWSTR),
            ("comment", wintypes.LPWSTR), ("provider", wintypes.LPWSTR),
        ]

    resource = NetworkResource(0, 1, 0, 0, None, share, None, None)
    connect = ctypes.WinDLL("mpr").WNetUseConnectionW
    connect.argtypes = [
        wintypes.HWND, ctypes.POINTER(NetworkResource), wintypes.LPCWSTR,
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
    ]
    connect.restype = wintypes.DWORD
    # CONNECT_INTERACTIVE | CONNECT_PROMPT. Windows owns the credential dialog.
    code = connect(None, ctypes.byref(resource), None, None, 0x8 | 0x10, None, None, None)
    if code:
        raise ctypes.WinError(code)


def update_home() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "SoftIP" / "Updates"


def atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # The signed nonce can make the destination name long. A short independent
    # sibling avoids Windows MAX_PATH failures while retaining atomic replacement.
    temporary = path.with_name(".softip-json-" + uuid.uuid4().hex[:16] + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class UpdateActivity:
    """Prevent shutdown while a module is parsing or writing an output file."""

    def __init__(self):
        self.lock = threading.Lock()
        self.active = 0
        self.paused = False

    @contextlib.contextmanager
    def request(self):
        with self.lock:
            if self.paused:
                raise UpdateError("BUSY", "SoftIP đang chuẩn bị cập nhật. Anh đợi cập nhật xong rồi thao tác tiếp.")
            self.active += 1
        try:
            yield
        finally:
            with self.lock:
                self.active -= 1

    def pause(self):
        with self.lock:
            if self.active:
                raise UpdateError("BUSY", "Một module đang xử lý tài liệu. Anh đợi thao tác đó hoàn tất rồi cập nhật.")
            self.paused = True

    def resume(self):
        with self.lock:
            self.paused = False


class UpdateRequestMixin:
    def do_POST(self):
        try:
            with self.server.update_activity.request():
                return super().do_POST()
        except UpdateError as exc:
            raw = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
            self.send_response(503)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)


class UpdateManager:
    CHECK_TIMEOUT = 8.0
    DOWNLOAD_STALL_TIMEOUT = 45.0

    def __init__(self, shutdown, activity=None, home=None, target=None):
        self.home = safe_local_path(home or update_home())
        self.config_path = self.home.parent / "update-settings.json"
        self.shutdown = shutdown
        self.activity = activity or UpdateActivity()
        self.target = Path(target or sys.executable).absolute()
        frozen = bool(getattr(sys, 'frozen', False))
        self.bundle_layout = frozen and (self.target.parent / '_internal').is_dir()
        self.bootstrap = (frozen and APP_VERSION == '2.1.31' and not self.bundle_layout
                          and Path(getattr(sys, '_MEIPASS', '')).name.startswith('_MEI'))
        self.payload_share = None
        self.token = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.thread = None
        self.serial = 0
        self.config = {"share_path": "", "auto_check": True}
        try:
            saved = json.loads(self.config_path.read_text("utf-8"))
            self.config["share_path"] = self._valid_share(saved.get("share_path", ""))
            self.config["auto_check"] = saved.get("auto_check", True) is True
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.manifest = None
        self.raw = b""
        self.signature = b""
        self.last_progress = time.monotonic()
        self.info = {"state": "idle", "message": "Chưa kiểm tra cập nhật.", "progress": 0, "code": ""}

    @staticmethod
    def _valid_share(value):
        if not isinstance(value, str) or len(value) > 1024 or any(ord(c) < 32 for c in value):
            raise UpdateError("PATH", "Anh nhập đường dẫn thư mục chia sẻ hợp lệ.")
        value = value.strip()
        if not value:
            return ""
        # SMB shares and full local paths only. No URL, credentials, shell or manifest path.
        if value.startswith(("\\\\?\\", "\\\\.\\")) or "://" in value or ".." in Path(value).parts or not Path(value).is_absolute():
            raise UpdateError("PATH", "Dùng đường dẫn thư mục đầy đủ, ví dụ \\\\MAY-ANH\\SoftIP-Update.")
        return str(Path(value))

    def _set(self, **fields):
        with self.lock:
            self.info.update(fields)

    def _network_share(self):
        if os.name == "nt":
            drive = Path(self.config["share_path"]).drive
            if drive.startswith("\\\\"):
                return drive
        return ""

    def snapshot(self):
        with self.lock:
            result = {**self.info, **self.config, "current_version": APP_VERSION,
                      "can_install": bool(getattr(sys, "frozen", False)) and os.name == "nt",
                      "can_connect": bool(self._network_share())}
            if self.manifest:
                result.update(new_version=self.manifest["version"], notes=self.manifest["notes"])
            return result

    def configure(self, body):
        value = self._valid_share(body.get("share_path", ""))
        if type(body.get("auto_check", True)) is not bool:
            raise UpdateError("CONFIG", "Thiết lập kiểm tra tự động không hợp lệ.")
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise UpdateError("BUSY", "Một lần kiểm tra hoặc cập nhật đang chạy. Anh đợi thao tác hoàn tất.")
            config = {"share_path": value, "auto_check": body.get("auto_check", True)}
            atomic_json(safe_local_path(self.config_path), config)
            self.config = config
            self.manifest = None
            self.info = {"state": "idle", "message": "Đã lưu thư mục cập nhật.", "progress": 0, "code": ""}
        return self.snapshot()

    def auto_check(self):
        if self.config["auto_check"] and self.config["share_path"]:
            if self.bootstrap:
                # Finish the legacy transaction (including health) before handoff.
                from update_install import journal_path
                deadline = time.monotonic() + 90
                while journal_path(self.target).exists():
                    if time.monotonic() >= deadline:
                        return
                    time.sleep(.2)
                self.check()
                worker = self.thread
                worker.join(self.CHECK_TIMEOUT + 1)
                with self.lock:
                    migrate = (self.info['state'] == 'available' and self.manifest
                               and self.manifest.get('updater_protocol') == 2
                               and self.manifest['version'] == APP_VERSION)
                if migrate:
                    try:
                        self.install()
                    except UpdateError:
                        # A user task may already have started; retain normal UI retry.
                        pass
                return
            self.check()

    def _start(self, function):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise UpdateError("BUSY", "Một lần kiểm tra hoặc cập nhật đang chạy. Anh đợi thao tác hoàn tất.")
            self.serial += 1
            serial = self.serial
            self.thread = threading.Thread(target=function, args=(serial,), daemon=True)
            self.thread.start()
        return self.snapshot()

    def _still(self, serial):
        with self.lock:
            return serial == self.serial

    def _error(self, exc, serial):
        with self.lock:
            if serial != self.serial:
                return
            windows_error = getattr(exc, "winerror", None)
            if isinstance(exc, UpdateError):
                message, code = str(exc), exc.code
            elif windows_error == 1219:
                message, code = "Windows đang kết nối máy chủ bằng tài khoản khác. Anh đăng xuất Windows rồi thử kết nối bằng tài khoản được cấp quyền đọc.", "SHARE_CONFLICT"
            elif windows_error == 1223:
                message, code = "Đã hủy đăng nhập thư mục mạng. Anh có thể kết nối lại khi cần.", "SHARE_CANCELLED"
            elif windows_error in (86, 1244, 1326, 1327, 1330, 1331, 1385, 1907, 1909):
                message, code = "Windows chưa xác thực được tài khoản đọc thư mục cập nhật. Anh bấm Kết nối thư mục mạng để đăng nhập lại.", "SHARE_AUTH"
            elif isinstance(exc, PermissionError) and self._network_share():
                message, code = "Windows từ chối truy cập. Anh kết nối lại bằng tài khoản đã được cấp quyền đọc thư mục cập nhật.", "SHARE_ACCESS"
            elif windows_error == 2:
                message, code = "Không tìm thấy tệp cập nhật. Anh kiểm tra đúng thư mục đã có bộ cập nhật trên máy chủ rồi thử lại.", "SHARE_FILES"
            else:
                message, code = "Không truy cập được thư mục cập nhật. Anh kiểm tra kết nối mạng, máy chủ và đường dẫn rồi thử lại.", "NETWORK"
            self.manifest, self.raw, self.signature = None, b"", b""
            self.info.update(state="error", message=message, code=code, windows_error=windows_error)

    def check(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise UpdateError("BUSY", "Một lần kiểm tra hoặc cập nhật đang chạy. Anh đợi thao tác hoàn tất.")
            if not self.config["share_path"]:
                self._set(state="unconfigured", message="Anh thiết lập thư mục cập nhật trong mạng LAN trước.", code="CONFIG")
                return self.snapshot()
            self.manifest, self.raw, self.signature = None, b"", b""
            self._set(state="checking", message="Đang kiểm tra bản cập nhật…", progress=0, code="", windows_error=None)
            return self._start(self._check_worker)

    def connect(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                raise UpdateError("BUSY", "Windows đang xử lý kết nối trước. Anh đợi một lát rồi thử lại.")
            if not self._network_share():
                raise UpdateError("PATH", "Anh lưu đường dẫn thư mục mạng trước khi kết nối.")
            self.manifest, self.raw, self.signature = None, b"", b""
            self._set(state="connecting", message="Đang kết nối. Anh đăng nhập nếu Windows hiện cửa sổ xác thực.",
                      progress=0, code="", windows_error=None)
            return self._start(self._connect_worker)

    def _connect_worker(self, serial):
        try:
            _connect_windows_share(self._network_share())
        except OSError as exc:
            self._error(exc, serial)
            return
        self._set(state="checking", message="Đã kết nối. Đang xác minh bản cập nhật…")
        self._check_worker(serial)

    def _check_worker(self, serial):
        timer = threading.Timer(self.CHECK_TIMEOUT, self._check_timeout, args=(serial,))
        timer.daemon = True
        timer.start()
        try:
            share = Path(self.config["share_path"])
            if self.bundle_layout or self.bootstrap:
                share = share / 'onedir'
            raw = _read_share_file(share / "version.json", MAX_MANIFEST_BYTES + 1)
            signature = _read_share_file(share / "version.json.sig", 129)
            manifest = verify_manifest(raw, signature, APP_VERSION)
            with self.lock:
                if serial != self.serial:
                    return
                self.manifest, self.raw, self.signature = manifest, raw, signature
                self.payload_share = share
                from update_bundle import install_allowed
                newer = install_allowed(APP_VERSION, manifest['version'], manifest.get('updater_protocol', 1),
                                        has_internal=self.bundle_layout)
                self.info.update(state="available" if newer else "current", code="", progress=0,
                                 message="Có bản cập nhật mới." if newer else "Anh đang dùng phiên bản mới nhất trong thư mục cập nhật.")
        except Exception as exc:
            self._error(exc, serial)
        finally:
            timer.cancel()

    def _check_timeout(self, serial):
        with self.lock:
            if serial != self.serial or self.info["state"] != "checking":
                return
            # A blocked Windows SMB call may finish later. Its result is discarded.
            # At most one such daemon thread is retained; normal app work never waits.
            self.serial += 1
            self.info.update(state="error", code="NETWORK", message="Thư mục cập nhật chưa phản hồi. SoftIP hiện tại vẫn hoạt động bình thường.")

    def install(self):
        if not getattr(sys, "frozen", False) or os.name != "nt":
            raise UpdateError("SOURCE", "Anh mở bản SoftIP.exe để thực hiện cập nhật.")
        with self.lock:
            if self.info["state"] != "available" or not self.manifest:
                raise UpdateError("STATE", "Anh kiểm tra phiên bản mới trước khi cập nhật.")
            from update_bundle import install_allowed
            if not install_allowed(APP_VERSION, self.manifest['version'], self.manifest['updater_protocol'],
                                   has_internal=self.bundle_layout):
                raise UpdateError("DOWNGRADE", "Chỉ cài bản mới hơn phiên bản đang chạy.")
            if self.thread and self.thread.is_alive():
                raise UpdateError("BUSY", "Đang xử lý bản cập nhật. Anh đợi thao tác hoàn tất.")
            self.activity.pause()
            self.info.update(state="downloading", message="Đang tải và xác thực bản cập nhật…", progress=0, code="")
            try:
                return self._start(self._install_worker)
            except Exception as exc:
                self._error(exc, self.serial)
                self.activity.resume()
                raise

    def _download_watchdog(self, serial):
        with self.lock:
            if serial != self.serial or self.info["state"] not in ("downloading", "verifying"):
                return
            if time.monotonic() - self.last_progress > self.DOWNLOAD_STALL_TIMEOUT:
                self.serial += 1
                self.info.update(state="error", code="NETWORK", message="Quá trình tải không còn phản hồi. SoftIP chưa được thay đổi; anh có thể tiếp tục làm việc.")
                self.activity.resume()
                return
        timer = threading.Timer(2, self._download_watchdog, args=(serial,))
        timer.daemon = True
        timer.start()

    def _runtime_updater(self):
        source = Path(__file__).resolve().parent / "update_runtime" / "SoftIPUpdater.exe"
        if not source.is_file():
            raise UpdateError("UPDATER", "Bản SoftIP này thiếu Updater. Anh dùng lại bộ phát hành đầy đủ.")
        digest = sha256_file(source)
        destination = safe_local_path(self.home / "runtime" / digest / "SoftIPUpdater.exe")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.is_file() or sha256_file(destination) != digest:
            temporary = destination.with_suffix(".tmp")
            shutil.copyfile(source, temporary)
            if sha256_file(temporary) != digest:
                raise UpdateError("UPDATER", "Không sao chép được Updater an toàn.")
            os.replace(temporary, destination)
        return destination

    def _install_worker(self, serial):
        handed_off = False
        folder = None
        self.last_progress = time.monotonic()
        timer = threading.Timer(2, self._download_watchdog, args=(serial,))
        timer.daemon = True
        timer.start()
        try:
            from update_install import process_identity
            target = safe_local_path(self.target)
            if not target.is_file():
                raise UpdateError("TARGET", "Không tìm thấy tệp SoftIP đang chạy.")
            # Permission and target-volume space checks happen before a 200+ MB copy.
            marker = target.parent / (".softip-write-test-" + uuid.uuid4().hex)
            try:
                with marker.open("xb") as stream:
                    stream.write(b"SoftIP")
            except OSError as exc:
                raise UpdateError("PERMISSION", "Thư mục SoftIP không cho phép ghi. Anh chuyển cả tệp SoftIP.exe sang một thư mục của mình, ví dụ Documents\\SoftIP, rồi mở lại; không cần quyền Administrator.") from exc
            finally:
                marker.unlink(missing_ok=True)
            manifest = verify_manifest(self.raw, self.signature, APP_VERSION)
            need = manifest["size"] * 2 + target.stat().st_size + 16 * 1024 * 1024
            self.home.mkdir(parents=True, exist_ok=True)
            if min(shutil.disk_usage(target.parent).free, shutil.disk_usage(self.home).free) < need:
                raise UpdateError("SPACE", "Ổ đĩa chưa đủ chỗ để tải, lưu bản dự phòng và cập nhật SoftIP.")
            folder = safe_local_path(self.home / "jobs" / uuid.uuid4().hex)
            folder.mkdir(parents=True)
            (folder / "version.json").write_bytes(self.raw)
            (folder / "version.json.sig").write_bytes(self.signature)
            staged = folder / manifest['filename']
            count = 0
            with ((self.payload_share or Path(self.config['share_path'])) / manifest['filename']).open("rb") as source, staged.open("xb") as output:
                while True:
                    if not self._still(serial):
                        raise UpdateError("CANCELLED", "Đã dừng bản tải chưa hoàn tất.")
                    block = source.read(1024 * 1024)
                    if not block:
                        break
                    count += len(block)
                    if count > manifest["size"]:
                        raise UpdateError("SIZE", "Dung lượng tệp cập nhật không khớp.")
                    output.write(block)
                    self.last_progress = time.monotonic()
                    self._set(progress=min(95, int(count * 95 / manifest["size"])))
                output.flush()
                os.fsync(output.fileno())
            if not self._still(serial):
                raise UpdateError("CANCELLED", "Đã dừng bản tải chưa hoàn tất.")
            self._set(state="verifying", message="Đang kiểm tra chữ ký và tệp đã tải…", progress=96)
            verify_payload(staged, manifest)
            refs = [process_identity(os.getpid())]
            # PyInstaller onefile parent holds the original executable open too.
            parent = process_identity(os.getppid())
            if parent and Path(parent.get("image", "")).resolve() == target.resolve():
                refs.append(parent)
            updater = self._runtime_updater()
            ready = folder / "updater-ready.json"
            job = {"schema": manifest['updater_protocol'], "target": str(target), "staged_exe": str(staged),
                   "manifest": str(folder / "version.json"), "signature": str(folder / "version.json.sig"),
                   "current_version": APP_VERSION, "wait_pids": refs,
                   "health_dir": str(folder), "ready_file": str(ready),
                   "restart_args": [], "show_messages": True}
            atomic_json(folder / "job.json", job)
            with self.lock:
                if serial != self.serial:
                    raise UpdateError("CANCELLED", "Đã dừng cập nhật trước khi đóng SoftIP.")
                # The watchdog cannot resume module requests between this check
                # and the handoff state. It only cancels download/verification.
                self.info.update(state="handoff", message="Đang mở Updater…", progress=99)
            process = subprocess.Popen([str(updater), "--job", str(folder / "job.json")],
                                       cwd=str(updater.parent), creationflags=0x08000000,
                                       env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise UpdateError("UPDATER", "Updater chưa sẵn sàng; SoftIP vẫn đang mở. Anh xem nhật ký cập nhật để biết chi tiết.")
                if ready.is_file():
                    value = json.loads(ready.read_text("utf-8"))
                    if value.get("ready") is True:
                        break
                time.sleep(.15)
            else:
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               creationflags=0x08000000, capture_output=True)
                raise UpdateError("UPDATER", "Updater chưa phản hồi; SoftIP chưa được thay đổi.")
            with self.lock:
                if serial != self.serial:
                    raise UpdateError("CANCELLED", "Đã dừng cập nhật trước khi đóng SoftIP.")
                handed_off = True
                self.info.update(state="installing", message="Đã xác thực. SoftIP đang đóng để cài bản mới và sẽ tự mở lại…", progress=100)
            threading.Timer(.7, self.shutdown).start()
        except Exception as exc:
            self._error(exc, serial)
        finally:
            if not handed_off:
                self.activity.resume()
                # Retain failed job/log for diagnosis. No source/user file is removed.


def write_startup_health(path: str, token: str, url: str, module_urls: list[str]):
    """Acknowledge readiness after the dashboard AND all six services answer."""
    import re
    import urllib.request
    if not re.fullmatch(r"[0-9a-f]{32,128}", token or ""):
        return
    destination = safe_local_path(path)
    # A startup argument must never overwrite an arbitrary document/config file.
    jobs = safe_local_path(update_home() / "jobs")
    if (jobs not in destination.parents or destination.name != "health-" + token + ".json"
            or destination.exists()):
        return
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            for address in [url, *module_urls]:
                with opener.open(address, timeout=2) as response:
                    if response.status != 200:
                        raise OSError("not ready")
                    response.read(16)
            atomic_json(destination, {"ready": True, "token": token, "version": APP_VERSION,
                                      "pid": os.getpid(), "url": url})
            return
        except OSError:
            time.sleep(.25)


def recover_before_startup() -> bool:
    """Resume a journaled interrupted update before starting normal services."""
    if not getattr(sys, "frozen", False) or os.name != "nt":
        return False
    from update_install import recovery_needed, process_identity
    from update_directory_install import bundle_recovery_needed
    target = Path(sys.executable).absolute()
    bundle_recovery = bundle_recovery_needed(target)
    if not bundle_recovery and not recovery_needed(target):
        return False
    manager = UpdateManager(lambda: None)
    updater = manager._runtime_updater()
    command = [str(updater), '--recover-bundle' if bundle_recovery else '--recover', str(target)]
    for pid in [os.getpid(), os.getppid()]:
        identity = process_identity(pid)
        if identity and Path(identity.get("image", "")).resolve() == target.resolve():
            command.extend(["--wait-pid", str(identity["pid"]) + ":" + str(identity["creation_time"])])
    subprocess.Popen(command, cwd=str(updater.parent), creationflags=0x08000000,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    return True
