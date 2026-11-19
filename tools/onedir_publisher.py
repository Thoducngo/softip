"""Publish a signed SoftIP directory release to an existing local LAN share."""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import zipfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from transition_prepare import _guard
from update_bundle import INVENTORY, archive_members, verify_tree
from update_install import InstallError, executable_version
from update_protocol import (
    MAX_MANIFEST_BYTES, UpdateError, manifest_bytes, safe_local_path, sha256_file,
    verify_manifest, verify_payload, version_tuple,
)
from update_trust import DATABASE_CONTRACT

CHANNEL_FILES = ('SoftIP.zip', 'version.json.sig', 'version.json')


def _softip_home() -> Path:
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home() / 'AppData/Local'))) / 'SoftIP'


def _windows_unprotect(raw: bytes) -> bytes:
    """Read the current account's existing DPAPI credential, without a prompt."""
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]

    source_bytes = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(source_bytes, ctypes.c_void_p))
    decoded = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    unprotect = crypt.CryptUnprotectData
    unprotect.argtypes = [
        ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob),
    ]
    unprotect.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not unprotect(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(decoded)):
        raise UpdateError('KEY', 'Windows không mở được khóa ký bằng tài khoản này.')
    try:
        return ctypes.string_at(decoded.data, decoded.size)
    finally:
        ctypes.memset(decoded.data, 0, decoded.size)
        kernel.LocalFree(decoded.data)


def load_signer() -> Ed25519PrivateKey:
    directory = safe_local_path(_softip_home() / 'UpdateSigning')
    try:
        password = _windows_unprotect(safe_local_path(directory / 'password.dpapi').read_bytes())
        pem = safe_local_path(directory / 'softip-update-signing-key.pem').read_bytes()
        signer = serialization.load_pem_private_key(pem, password=password)
        if not isinstance(signer, Ed25519PrivateKey):
            raise ValueError('wrong signing key type')
        return signer
    except (OSError, ValueError, TypeError) as exc:
        raise UpdateError('KEY', 'Không mở được khóa ký. Anh chạy tool bằng tài khoản Windows đã thiết lập khóa.') from exc


def _read_signed(folder: Path) -> dict:
    with safe_local_path(folder / 'version.json').open('rb') as raw:
        manifest = raw.read(MAX_MANIFEST_BYTES + 1)
    with safe_local_path(folder / 'version.json.sig').open('rb') as signature:
        return verify_manifest(manifest, signature.read(129))


def _current(share: Path) -> dict:
    channel = safe_local_path(share / 'onedir')
    try:
        info = _read_signed(channel)
    except FileNotFoundError as exc:
        raise UpdateError('CHANNEL', 'Không tìm thấy kênh onedir. Anh chọn thư mục SoftIP-Update trên máy chủ.') from exc
    if info['updater_protocol'] != 2:
        raise UpdateError('CHANNEL', 'Thư mục onedir chưa có gói SoftIP dạng thư mục hợp lệ.')
    verify_payload(channel / info['filename'], info)
    return info


def current_versions(share: Path) -> tuple[str, str | None]:
    share = safe_local_path(share)
    current = _current(share)['version']
    try:
        bridge = _read_signed(share)
    except (OSError, UpdateError):
        return current, None
    return current, bridge['version'] if bridge['updater_protocol'] == 1 else None


def candidate_version(source: Path) -> str:
    source = safe_local_path(source)
    if not (source / 'SoftIP.exe').is_file() or not (source / '_internal').is_dir():
        raise UpdateError('SOURCE', 'Chọn thư mục chứa cả SoftIP.exe và _internal.')
    if not (source / INVENTORY).is_file():
        raise UpdateError('SOURCE', 'Bộ SoftIP thiếu danh mục tệp của bản build. Anh chọn bộ đã chuẩn bị để phát hành.')
    version = executable_version(safe_local_path(source / 'SoftIP.exe'))
    verify_tree(source, version)
    return version


def _package(source: Path, version: str, payload: Path) -> None:
    inventory = verify_tree(source, version)
    raw_index = safe_local_path(source / INVENTORY).read_bytes()
    if json.loads(raw_index) != inventory:
        raise UpdateError('BUNDLE', 'Danh mục tệp đã thay đổi trong lúc kiểm tra.')
    entries = dict(inventory['files'])
    entries[INVENTORY] = {'size': len(raw_index), 'sha256': hashlib.sha256(raw_index).hexdigest()}
    with zipfile.ZipFile(payload, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        for name in sorted(entries):
            if name == INVENTORY:
                archive.writestr(name, raw_index)
            else:
                archive.write(safe_local_path(source / name), name)
    with zipfile.ZipFile(payload) as archive:
        files = archive_members(archive)
        if {item.filename for item in files} != entries.keys():
            raise UpdateError('BUNDLE', 'Danh sách tệp trong ZIP không khớp bộ SoftIP đã chọn.')
        for item in files:
            expected = entries[item.filename]
            with archive.open(item) as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            if digest != expected['sha256'] or item.file_size != expected['size']:
                raise UpdateError('BUNDLE', 'Bộ SoftIP đã thay đổi trong lúc đóng gói. Anh kiểm tra lại bản build.')


def _atomic_copy(source: Path, target: Path) -> None:
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=target.name + '.', suffix='.tmp', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            with source.open('rb') as original:
                shutil.copyfileobj(original, stream, 1024 * 1024)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            os.replace(temporary, target)
        finally:
            stream.close()
            temporary.unlink(missing_ok=True)


def publish(
    source: Path, share: Path, notes: str, *,
    expected_current: str, expected_candidate: str, report=lambda message: None,
) -> tuple[str, Path]:
    source, share = safe_local_path(source), safe_local_path(share)
    if source == share or source in share.parents or share in source.parents:
        raise UpdateError('PATH', 'Thư mục bộ SoftIP và thư mục cập nhật phải nằm riêng.')
    version = executable_version(safe_local_path(source / 'SoftIP.exe'))
    if version != expected_candidate:
        raise UpdateError('VERSION', 'Bản đã chọn vừa thay đổi. Anh kiểm tra lại trước khi phát hành.')
    if version_tuple(version) <= version_tuple(expected_current):
        raise UpdateError('VERSION', 'Bản chọn phải mới hơn phiên bản đang phát hành.')
    signer = load_signer()
    with tempfile.TemporaryDirectory(prefix='softip-publish-') as directory:
        stage = Path(directory)
        payload = stage / CHANNEL_FILES[0]
        report('Đang kiểm tra và đóng gói bộ SoftIP…')
        _package(source, version, payload)
        manifest = manifest_bytes({
            'app_id': 'SoftIP', 'manifest_format': 1, 'updater_protocol': 2,
            'version': version, 'filename': payload.name, 'size': payload.stat().st_size,
            'sha256': sha256_file(payload), 'notes': notes or f'SoftIP {version}',
            'database_contract': DATABASE_CONTRACT,
            'released_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        })
        signature = base64.b64encode(signer.sign(manifest)) + b'\n'
        prepared = verify_manifest(manifest, signature, expected_current)
        verify_payload(payload, prepared)
        (stage / 'version.json').write_bytes(manifest)
        (stage / 'version.json.sig').write_bytes(signature)
        backup = _publish_verified(share, stage, expected_current, prepared, report)
    return version, backup


def _publish_verified(share, stage, expected_current, prepared, report):
    lock = safe_local_path(share / '.softip-publish.lock')
    try:
        lock.touch(exist_ok=False)
    except FileExistsError:
        pass
    try:
        with _guard(lock, application=True):
            previous = _current(share)
            if previous['version'] != expected_current:
                raise UpdateError('VERSION', 'Kênh cập nhật vừa thay đổi. Anh kiểm tra lại trước khi phát hành.')
            channel = share / 'onedir'
            report('Đang lưu bản dự phòng của kênh cập nhật…')
            vault = safe_local_path(_softip_home() / 'UpdateReleaseBackups')
            vault.mkdir(parents=True, exist_ok=True)
            backup = Path(tempfile.mkdtemp(prefix=f'Publish_{expected_current}_to_{prepared["version"]}_', dir=vault))
            for name in CHANNEL_FILES:
                shutil.copy2(safe_local_path(channel / name), backup / name)
            if _read_signed(backup) != previous:
                raise UpdateError('CHANNEL', 'Thông tin bản dự phòng không khớp kênh hiện tại.')
            verify_payload(backup / 'SoftIP.zip', previous)
            report('Đang đưa gói đã ký lên kênh cập nhật…')
            try:
                for name in CHANNEL_FILES:
                    _atomic_copy(stage / name, channel / name)
                if _current(share) != prepared:
                    raise UpdateError('CHANNEL', 'Gói đọc lại trên kênh cập nhật không khớp bản đã ký.')
            except Exception as error:
                try:
                    for name in CHANNEL_FILES:
                        _atomic_copy(backup / name, channel / name)
                    if _current(share) != previous:
                        raise UpdateError('CHANNEL', 'Kênh đọc lại không khớp bản dự phòng.')
                except Exception as rollback_error:
                    raise UpdateError('ROLLBACK', f'Cần khôi phục kênh từ bản dự phòng tại {backup}.') from rollback_error
                raise UpdateError('PUBLISH', 'Phát hành chưa hoàn tất. Đã xác minh kênh cũ sau khi khôi phục.') from error
    except InstallError as exc:
        raise UpdateError('BUSY', 'Kênh đang được công cụ khác sử dụng. Anh chờ rồi kiểm tra lại.') from exc
    return backup
