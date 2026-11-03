"""Small transactional EXE installer. Never opens application documents or databases.

The check/download UI lives in SoftIP. This module is imported by the independent
Updater as well as by tests. Every mutation is confined to the selected EXE and
three deterministic adjacent transaction files; the backup survives success.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time
from typing import Callable

from update_protocol import UpdateError, safe_local_path, verify_manifest, verify_payload, version_tuple


class InstallError(Exception):
    pass


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def transaction_paths(target: Path) -> dict[str, Path]:
    target = safe_local_path(target)
    tag = hashlib.sha256(os.path.normcase(str(target)).encode("utf-8")).hexdigest()[:16]
    prefix = target.parent / (".softip-update-" + tag)
    result = {name: safe_local_path(Path(str(prefix) + suffix)) for name, suffix in {
        "journal": ".json", "lock": ".lock", "new": ".new.exe",
        "backup": ".backup.exe", "temporary": ".tmp.exe",
    }.items()}
    for path in result.values():
        try:
            metadata = path.stat()
            if not path.is_file() or metadata.st_nlink != 1:
                raise InstallError("Tệp giao dịch cập nhật không hợp lệ hoặc là liên kết cứng. Anh giữ nguyên và kiểm tra thủ công.")
        except FileNotFoundError:
            pass
    return result


def journal_path(target: Path) -> Path:
    return transaction_paths(target)["journal"]


def recovery_needed(target: Path) -> bool:
    return journal_path(target).is_file()


def replace_executable(source: Path, target: Path, *, require_closed: bool = False) -> None:
    """Windows can retain a short image/scan lock after process exit or a copy.

    Retry an atomic rename briefly; never delete a target or bypass a live image.
    A lasting permission failure leaves the journal and backup for another try.
    """
    deadline = time.monotonic() + 15
    while True:
        try:
            if require_closed and target.exists():
                assert_target_not_running(target)
            os.replace(source, target)
            return
        except (OSError, InstallError) as exc:
            transient = isinstance(exc, InstallError) or getattr(exc, "winerror", 0) in (5, 32, 33) or getattr(exc, "errno", 0) in (13, 16)
            if not transient or time.monotonic() >= deadline:
                raise InstallError("Windows chưa cho phép thay tệp SoftIP. Anh đóng các phiên liên quan rồi mở lại để phục hồi; bản dự phòng và nhật ký vẫn được giữ.") from exc
            time.sleep(.15)


def atomic_json(path: Path, data: dict) -> None:
    temporary = safe_local_path(path.with_name(path.name + "." + secrets.token_hex(12) + ".writing"))
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class TargetLock:
    """OS-released lock: a terminated updater cannot leave a permanent busy flag."""
    def __init__(self, path: Path):
        self.path = safe_local_path(path)
        self.stream = None

    def __enter__(self):
        try:
            self.stream = self.path.open("a+b")
            if self.path.stat().st_size == 0:
                self.stream.write(b"\0")
                self.stream.flush()
            self.stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if self.stream:
                self.stream.close()
            self.stream = None
            raise InstallError("Một tiến trình khác đang cập nhật SoftIP. Anh chờ tiến trình đó hoàn tất.") from exc
        return self

    def __exit__(self, *_):
        if self.stream:
            try:
                self.stream.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
            finally:
                self.stream.close()


def _kernel():
    if os.name != "nt":
        raise InstallError("Chương trình cập nhật này chỉ chạy trên Windows.")
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    api.OpenProcess.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.CloseHandle.restype = wintypes.BOOL
    api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    api.WaitForSingleObject.restype = wintypes.DWORD
    api.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    api.GetProcessTimes.restype = wintypes.BOOL
    api.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    api.QueryFullProcessImageNameW.restype = wintypes.BOOL
    return api


def _creation(api, handle) -> str:
    created, exited, kernel, user = [wintypes.FILETIME() for _ in range(4)]
    if not api.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    return str((created.dwHighDateTime << 32) | created.dwLowDateTime)


def process_identity(pid: int) -> dict:
    api = _kernel()
    handle = api.OpenProcess(0x1000 | 0x00100000, False, int(pid))
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not api.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return {"pid": int(pid), "creation_time": _creation(api, handle), "image": buffer.value}
    finally:
        api.CloseHandle(handle)


def wait_processes(processes: list[dict], timeout: float = 60) -> None:
    """Retain identity-bound handles; PID reuse never waits on an unrelated app."""
    api = _kernel()
    handles = []
    try:
        for reference in processes:
            pid = int(reference["pid"])
            expected = str(reference["creation_time"])
            if pid <= 0 or not expected.isdecimal() or pid == os.getpid():
                raise InstallError("Thông tin tiến trình SoftIP không hợp lệ.")
            handle = api.OpenProcess(0x1000 | 0x00100000, False, pid)
            if not handle:
                if ctypes.get_last_error() == 87:  # ERROR_INVALID_PARAMETER: process already exited
                    continue
                raise InstallError("Không kiểm tra được tiến trình SoftIP. Bản hiện tại chưa bị thay đổi.")
            if _creation(api, handle) != expected:
                api.CloseHandle(handle)
                continue
            handles.append(handle)
        deadline = time.monotonic() + timeout
        for handle in handles:
            remaining = max(0, int((deadline - time.monotonic()) * 1000))
            result = api.WaitForSingleObject(handle, remaining)
            if result == 0x102:
                raise InstallError("SoftIP chưa đóng hoàn toàn. Anh đóng SoftIP rồi thử cập nhật lại; bản hiện tại chưa bị thay đổi.")
            if result != 0:
                raise InstallError("Không xác nhận được SoftIP đã đóng. Bản hiện tại chưa bị thay đổi.")
    finally:
        for handle in handles:
            api.CloseHandle(handle)


def assert_target_not_running(target: Path) -> None:
    """Opening for exclusive write fails while any process maps the EXE image."""
    if os.name != "nt":
        return
    api = _kernel()
    api.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    api.CreateFileW.restype = wintypes.HANDLE
    handle = api.CreateFileW(str(target), 0xC0000000, 0, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise InstallError("EXE SoftIP vẫn đang được sử dụng hoặc không có quyền ghi. Anh đóng các cửa sổ SoftIP rồi thử lại; tệp hiện tại chưa bị thay đổi.")
    api.CloseHandle(handle)


def executable_version(target: Path) -> str:
    version = ctypes.WinDLL("version", use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    version.GetFileVersionInfoW.restype = wintypes.BOOL
    version.VerQueryValueW.argtypes = [wintypes.LPCVOID, wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.UINT)]
    version.VerQueryValueW.restype = wintypes.BOOL
    ignored = wintypes.DWORD()
    size = version.GetFileVersionInfoSizeW(str(target), ctypes.byref(ignored))
    if not size:
        raise InstallError("Không đọc được phiên bản EXE hiện tại; dừng cập nhật để tránh hạ cấp.")
    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(str(target), 0, size, buffer):
        raise InstallError("Không đọc được thông tin phiên bản SoftIP.")
    pointer, length = wintypes.LPVOID(), wintypes.UINT()
    if not version.VerQueryValueW(buffer, "\\", ctypes.byref(pointer), ctypes.byref(length)) or length.value < 16:
        raise InstallError("Thông tin phiên bản EXE không hợp lệ.")
    values = ctypes.cast(pointer, ctypes.POINTER(wintypes.DWORD))
    if values[0] != 0xFEEF04BD:
        raise InstallError("Thông tin phiên bản EXE không hợp lệ.")
    high, low = values[2], values[3]
    if low & 0xFFFF:
        raise InstallError("Phiên bản EXE có mã build chưa được hỗ trợ. Anh kiểm tra thủ công trước khi phát hành.")
    return f"{high >> 16}.{high & 0xFFFF}.{low >> 16}"


class WindowsLaunch:
    """Start suspended, assign a kill-on-close job, then resume.

    A failed health check kills only this new application's process tree,
    including the PyInstaller bootloader and native window, before rollback.
    """
    def __init__(self, arguments: list[str], cwd: Path):
        api = _kernel()
        class STARTUPINFO(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                        ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD), ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
                        ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                        ("lpReserved2", ctypes.POINTER(ctypes.c_ubyte)), ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]
        class PROCESS_INFORMATION(ctypes.Structure):
            _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]
        class BASIC_LIMIT(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD),
                        ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]
        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount", "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]
        class EXTENDED_LIMIT(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
        self.api, self.limit_type = api, EXTENDED_LIMIT
        api.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
        api.SetInformationJobObject.restype = wintypes.BOOL
        api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        api.AssignProcessToJobObject.restype = wintypes.BOOL
        api.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID, wintypes.BOOL,
                                       wintypes.DWORD, wintypes.LPVOID, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFO), ctypes.POINTER(PROCESS_INFORMATION)]
        api.CreateProcessW.restype = wintypes.BOOL
        api.ResumeThread.argtypes = [wintypes.HANDLE]
        api.ResumeThread.restype = wintypes.DWORD
        api.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        api.TerminateProcess.restype = wintypes.BOOL
        self.job = api.CreateJobObjectW(None, None)
        self.process = None
        if not self.job:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = EXTENDED_LIMIT()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        if not api.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            api.CloseHandle(self.job)
            self.job = None
            raise ctypes.WinError(ctypes.get_last_error())
        startup, info = STARTUPINFO(), PROCESS_INFORMATION()
        startup.cb = ctypes.sizeof(startup)
        command = ctypes.create_unicode_buffer(subprocess.list2cmdline(arguments))
        environment_values = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
        environment = ctypes.create_unicode_buffer("\0".join(f"{key}={value}" for key, value in sorted(environment_values.items(), key=lambda pair: pair[0].upper())) + "\0\0")
        if not api.CreateProcessW(arguments[0], command, None, None, False, 0x00000404, environment, str(cwd), ctypes.byref(startup), ctypes.byref(info)):
            api.CloseHandle(self.job)
            self.job = None
            raise ctypes.WinError(ctypes.get_last_error())
        self.process, self.pid = info.hProcess, info.dwProcessId
        try:
            if not api.AssignProcessToJobObject(self.job, info.hProcess):
                raise ctypes.WinError(ctypes.get_last_error())
            if api.ResumeThread(info.hThread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            api.TerminateProcess(info.hProcess, 1)
            self.stop()
            raise
        finally:
            api.CloseHandle(info.hThread)

    def alive(self) -> bool:
        return bool(self.process and self.api.WaitForSingleObject(self.process, 0) == 0x102)

    def stop(self):
        if self.job:
            self.api.CloseHandle(self.job)
            self.job = None
        if self.process:
            self.api.WaitForSingleObject(self.process, 10000)
            self.api.CloseHandle(self.process)
            self.process = None

    def release(self):
        if self.job:
            limits = self.limit_type()
            if not self.api.SetInformationJobObject(self.job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.api.CloseHandle(self.job)
            self.job = None
        if self.process:
            self.api.CloseHandle(self.process)
            self.process = None


class Installer:
    def __init__(self, *, wait: Callable = wait_processes, launch: Callable = WindowsLaunch,
                 version: Callable = executable_version, disk_usage: Callable = shutil.disk_usage,
                 checkpoint: Callable | None = None, health_timeout: float = 75, logger=None):
        self.wait, self.launch, self.version = wait, launch, version
        self.disk_usage, self.checkpoint = disk_usage, checkpoint or (lambda *_: None)
        self.health_timeout = health_timeout
        self.log = logger or logging.getLogger("SoftIPUpdater")

    def _point(self, name: str):
        self.checkpoint(name)

    def _copy_verified(self, source: Path, target: Path, expected_hash: str) -> None:
        safe_local_path(target)
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            outgoing.flush()
            os.fsync(outgoing.fileno())
        if file_hash(target) != expected_hash:
            raise InstallError("Tệp bị thay đổi trong lúc sao chép. SoftIP chưa chấp nhận bản cập nhật này.")

    def _write(self, paths: dict, journal: dict, state: str) -> None:
        journal["state"] = state
        atomic_json(paths["journal"], journal)
        self.log.info("transaction %s target=%s", state, Path(journal["target"]).name)
        self._point(state)

    def _load_job(self, job_path: Path) -> tuple[dict, dict, Path, dict]:
        job_path = safe_local_path(job_path)
        if job_path.stat().st_size > 16384:
            raise InstallError("Thông tin cập nhật quá lớn hoặc không hợp lệ.")
        job = json.loads(job_path.read_text("utf-8"))
        if not isinstance(job, dict) or job.get("schema") != 1:
            raise InstallError("Thông tin cập nhật không hợp lệ.")
        target = safe_local_path(Path(job["target"]))
        if target.suffix.lower() != ".exe" or not target.name.lower().startswith("softip") or not target.is_file():
            raise InstallError("Không tìm thấy EXE SoftIP hiện tại.")
        for key, expected in (("staged_exe", "SoftIP.exe"), ("manifest", "version.json"), ("signature", "version.json.sig")):
            actual = safe_local_path(Path(job[key]))
            if actual.parent != job_path.parent or actual.name != expected or not actual.is_file():
                raise InstallError("Đường dẫn tệp cập nhật không hợp lệ.")
        if Path(job.get("health_dir", str(job_path.parent))) != job_path.parent:
            raise InstallError("Thư mục xác nhận khởi động không hợp lệ.")
        if job.get("ready_file") and Path(job["ready_file"]) != job_path.parent / "updater-ready.json":
            raise InstallError("Đường dẫn xác nhận Updater không hợp lệ.")
        current_version = self.version(target)
        if job.get("current_version") != current_version:
            raise InstallError("EXE hiện tại đã thay đổi phiên bản. Anh mở lại SoftIP để kiểm tra cập nhật.")
        manifest = verify_manifest(Path(job["manifest"]).read_bytes(), Path(job["signature"]).read_bytes(), current_version=current_version)
        if version_tuple(manifest["version"]) <= version_tuple(current_version):
            raise InstallError("Không cài phiên bản bằng hoặc thấp hơn bản hiện tại.")
        verify_payload(Path(job["staged_exe"]), manifest)
        if self.version(Path(job["staged_exe"])) != manifest["version"]:
            raise InstallError("Phiên bản ghi trong EXE mới không khớp thông tin đã ký. Anh kiểm tra lại bản phát hành.")
        processes = job.get("wait_pids")
        if not isinstance(processes, list) or not processes or len(processes) > 4:
            raise InstallError("Thiếu thông tin tiến trình SoftIP cần đóng.")
        args = job.get("restart_args", [])
        if not isinstance(args, list) or any(arg not in ("--no-browser", "--quiet") for arg in args) or len(args) > 2:
            raise InstallError("Tham số khởi động lại không hợp lệ.")
        return job, manifest, target, transaction_paths(target)

    def _health(self, child, path: Path, token: str, version: str, target: Path) -> None:
        deadline = time.monotonic() + self.health_timeout
        while time.monotonic() < deadline:
            if not child.alive():
                raise InstallError("Bản mới không khởi động được. Updater đang khôi phục bản cũ.")
            try:
                if path.stat().st_size > 8192:
                    raise InstallError("Thông tin xác nhận khởi động không hợp lệ.")
                health = json.loads(path.read_text("utf-8"))
                if health.get("token") != token or health.get("version") != version or not health.get("ready"):
                    raise InstallError("Bản mới không xác nhận đúng phiên bản và trạng thái sẵn sàng.")
                if os.name == "nt" and isinstance(child, WindowsLaunch):
                    reference = process_identity(int(health["pid"]))
                    if os.path.normcase(reference["image"]) != os.path.normcase(str(target)):
                        raise InstallError("Tiến trình xác nhận không phải EXE SoftIP vừa cài.")
                self._point("health_ready")
                return
            except FileNotFoundError:
                pass
            except (ValueError, KeyError, OSError) as exc:
                # Atomic app write normally makes this unnecessary, but tolerate
                # only a still-being-written JSON; malformed success never commits.
                self.log.debug("health not ready: %s", type(exc).__name__)
            time.sleep(0.1)
        raise InstallError("Bản mới không xác nhận sẵn sàng trong thời gian cho phép. Updater đang khôi phục bản cũ.")

    def install(self, job_path: Path) -> dict:
        job_path = safe_local_path(job_path)
        job, manifest, target, paths = self._load_job(job_path)
        with TargetLock(paths["lock"]):
            if paths["journal"].exists():
                raise InstallError("Có bản cập nhật trước chưa hoàn tất. Anh mở lại SoftIP để phục hồi trước khi thử lại.")
            if paths["new"].exists() or paths["temporary"].exists():
                raise InstallError("Có tệp giao dịch cũ chưa xác định được nguồn. Anh kiểm tra thư mục SoftIP trước khi cập nhật.")
            required = target.stat().st_size + int(manifest["size"]) * 2 + 32 * 1024 * 1024
            if self.disk_usage(target.parent).free < required:
                raise InstallError("Không đủ dung lượng để sao lưu và cập nhật SoftIP. Anh giải phóng dung lượng rồi thử lại.")
            # The write probe does not touch the current executable.
            probe = target.parent / (".softip-write-probe-" + secrets.token_hex(12) + ".tmp")
            try:
                with probe.open("xb") as stream:
                    stream.write(b"SoftIP write probe")
                    stream.flush()
                    os.fsync(stream.fileno())
            except OSError as exc:
                raise InstallError("Không có quyền ghi vào thư mục SoftIP. Anh chuyển cả SoftIP.exe và SoftIPUpdater.exe sang thư mục riêng trong tài khoản Windows rồi thử lại; không cần quyền quản trị.") from exc
            finally:
                probe.unlink(missing_ok=True)
            if job.get("ready_file"):
                atomic_json(job_path.parent / "updater-ready.json", {"ready": True, "pid": os.getpid(), "version": manifest["version"]})
            self._point("waiting_for_exit")
            self.wait(job["wait_pids"], 60)
            assert_target_not_running(target)
            # Recheck after the old app exits; another updater/user may have changed it.
            if self.version(target) != job["current_version"]:
                raise InstallError("EXE SoftIP đã thay đổi. Dừng cập nhật và giữ bản hiện tại.")
            old_hash = file_hash(target)
            verify_payload(Path(job["staged_exe"]), manifest)
            token = secrets.token_hex(32)
            health_path = job_path.parent / ("health-" + token + ".json")
            journal = {"schema": 1, "target": str(target), "job_path": str(job_path), "old_hash": old_hash,
                       "new_hash": manifest["sha256"], "new_version": manifest["version"], "state": "prepared"}
            child = None
            try:
                self._write(paths, journal, "prepared")
                self._copy_verified(Path(job["staged_exe"]), paths["new"], manifest["sha256"])
                self._point("new_staged")
                self._copy_verified(target, paths["temporary"], old_hash)
                replace_executable(paths["temporary"], paths["backup"])
                self._write(paths, journal, "backup_ready")
                # Never delete target. This one atomic replacement is attempted
                # only after every identity-bound old process handle signalled exit.
                replace_executable(paths["new"], target, require_closed=True)
                self._point("target_replaced")
                if file_hash(target) != manifest["sha256"]:
                    raise InstallError("EXE sau khi thay thế không khớp bản đã xác thực.")
                self._write(paths, journal, "installed")
                child = self.launch([str(target), *job.get("restart_args", []), "--update-health-file", str(health_path), "--update-health-token", token], target.parent)
                self._health(child, health_path, token, manifest["version"], target)
                self._write(paths, journal, "committed")
                child.release()
                child = None
                # Cleanup is not part of installation. After release, the healthy
                # new app is live and must never be rolled back for an unlink error.
                for cleanup_path in (paths["journal"], health_path):
                    try:
                        cleanup_path.unlink(missing_ok=True)
                    except OSError:
                        self.log.warning("post-commit cleanup deferred: %s", cleanup_path.name)
                self.log.info("update succeeded version=%s", manifest["version"])
                return {"ok": True, "version": manifest["version"], "backup": str(paths["backup"])}
            except Exception as exc:
                if child is not None:
                    child.stop()
                if journal.get("state") == "committed":
                    journal["state"] = "installed"
                    atomic_json(paths["journal"], journal)
                self.log.exception("update failed; restoring previous executable")
                restored = self._recover_locked(target, paths, restart=True, restart_args=job.get("restart_args", []))
                raise InstallError(str(exc) + (" Đã khôi phục bản cũ." if restored.get("restored") else " Bản hiện tại chưa bị thay đổi.")) from exc
            finally:
                # SystemExit/kill deliberately bypasses rollback and leaves journal.
                # A later --recover invocation handles that durable state.
                if child is not None:
                    child.stop()

    def _recover_locked(self, target: Path, paths: dict, *, restart: bool, restart_args=None) -> dict:
        if not paths["journal"].exists():
            if restart and target.is_file():
                child = self.launch([str(target), *(restart_args or [])], target.parent)
                child.release()
            return {"ok": True, "restored": False}
        if paths["journal"].stat().st_size > 16384:
            raise InstallError("Nhật ký phục hồi không hợp lệ. Anh giữ nguyên các tệp và kiểm tra thủ công.")
        journal = json.loads(paths["journal"].read_text("utf-8"))
        if journal.get("schema") != 1 or journal.get("target") != str(target):
            raise InstallError("Nhật ký phục hồi không khớp EXE SoftIP.")
        for key in ("old_hash", "new_hash"):
            if not isinstance(journal.get(key), str) or len(journal[key]) != 64 or any(c not in "0123456789abcdef" for c in journal[key]):
                raise InstallError("Nhật ký phục hồi thiếu mã kiểm tra tệp.")
        current_hash = file_hash(target) if target.is_file() else None
        if current_hash not in (None, journal["old_hash"], journal["new_hash"]):
            raise InstallError("EXE hiện tại đã được thay đổi ngoài Updater. Không tự ghi đè; anh kiểm tra thủ công.")
        if journal.get("state") == "committed" and current_hash == journal["new_hash"]:
            paths["new"].unlink(missing_ok=True)
            paths["temporary"].unlink(missing_ok=True)
            paths["journal"].unlink()
            if restart:
                child = self.launch([str(target), *(restart_args or [])], target.parent)
                child.release()
            return {"ok": True, "restored": False, "committed": True}
        restored = current_hash != journal["old_hash"]
        if restored:
            if not paths["backup"].is_file() or file_hash(paths["backup"]) != journal["old_hash"]:
                raise InstallError("Không có bản sao lưu hợp lệ để phục hồi. Anh giữ nguyên thư mục và dùng EXE cũ đã lưu riêng.")
            assert_target_not_running(target)
            paths["temporary"].unlink(missing_ok=True)
            self._copy_verified(paths["backup"], paths["temporary"], journal["old_hash"])
            replace_executable(paths["temporary"], target, require_closed=True)
            if file_hash(target) != journal["old_hash"]:
                raise InstallError("Chưa xác nhận được EXE cũ sau phục hồi. Anh không xóa bản sao lưu.")
        paths["new"].unlink(missing_ok=True)
        paths["temporary"].unlink(missing_ok=True)
        paths["journal"].unlink()
        self.log.info("recovery completed restored=%s", restored)
        if restart:
            child = self.launch([str(target), *(restart_args or [])], target.parent)
            child.release()
        return {"ok": True, "restored": restored, "backup": str(paths["backup"])}

    def recover(self, target: Path, wait_pids: list[dict], *, restart: bool = True) -> dict:
        target = safe_local_path(target)
        if target.suffix.lower() != ".exe" or not target.name.lower().startswith("softip"):
            raise InstallError("Đường dẫn phục hồi phải là EXE SoftIP.")
        paths = transaction_paths(target)
        with TargetLock(paths["lock"]):
            self.wait(wait_pids, 60)
            return self._recover_locked(target, paths, restart=restart)
