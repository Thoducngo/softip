"""Small signed release format shared by SoftIP, its updater and publisher."""
from __future__ import annotations

import base64
import binascii
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from update_trust import DATABASE_CONTRACT, PUBLIC_KEY_B64, UPDATE_PROTOCOL

MAX_MANIFEST_BYTES = 64 * 1024
MAX_PAYLOAD_BYTES = 1024 * 1024 * 1024
MANIFEST_KEYS = frozenset({
    "app_id", "manifest_format", "updater_protocol", "version", "filename",
    "size", "sha256", "notes", "database_contract", "released_at",
})


class UpdateError(ValueError):
    """A user-readable failure with a stable diagnostic code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def version_tuple(value: str) -> tuple[int, int, int]:
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})\.(?:0|[1-9][0-9]{0,5})", value
    ):
        raise UpdateError("VERSION", "Số phiên bản phải có dạng 2.1.10.")
    return tuple(int(part) for part in value.split("."))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise UpdateError("MANIFEST", "Thông tin bản cập nhật có trường trùng lặp.")
        result[key] = value
    return result


def verify_manifest(
    raw: bytes, signature: bytes, current_version: str | None = None,
    expected_database_contract: str = DATABASE_CONTRACT,
    public_key_b64: str | None = None,
) -> dict:
    """Authenticate exact bytes first, then validate every field before use.

    Equal versions are permitted for a no-update result. Installation must require
    a strictly newer version after reading the installed EXE's own version.
    """
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= MAX_MANIFEST_BYTES:
        raise UpdateError("MANIFEST", "Tệp thông tin bản cập nhật bị thiếu hoặc quá lớn.")
    if not isinstance(signature, bytes) or len(signature) > 128:
        raise UpdateError("SIGNATURE", "Chữ ký bản cập nhật không hợp lệ.")
    try:
        key_bytes = base64.b64decode(
            PUBLIC_KEY_B64 if public_key_b64 is None else public_key_b64, validate=True
        )
        if len(key_bytes) != 32:
            raise ValueError("key length")
        sig_bytes = base64.b64decode(signature.strip(), validate=True)
        if len(sig_bytes) != 64:
            raise ValueError("signature length")
        Ed25519PublicKey.from_public_bytes(key_bytes).verify(sig_bytes, raw)
    except (ValueError, TypeError, binascii.Error, InvalidSignature) as exc:
        raise UpdateError("SIGNATURE", "Không xác thực được chữ ký bản cập nhật. SoftIP sẽ không chạy tệp này.") from exc
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except UpdateError:
        raise
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise UpdateError("MANIFEST", "Tệp thông tin bản cập nhật không đọc được.") from exc
    if not isinstance(data, dict) or data.keys() != MANIFEST_KEYS:
        raise UpdateError("MANIFEST", "Thông tin bản cập nhật thiếu trường hoặc có trường không được hỗ trợ.")
    if data["app_id"] != "SoftIP":
        raise UpdateError("MANIFEST", "Bản cập nhật không dành cho SoftIP hoặc tên tệp không hợp lệ.")
    if type(data['manifest_format']) is not int or data['manifest_format'] != 1:
        raise UpdateError('PROTOCOL', 'Bản cập nhật dùng định dạng chưa được hỗ trợ.')
    protocol = data['updater_protocol']
    if type(protocol) is not int or protocol not in (1, 2):
        raise UpdateError("PROTOCOL", "Anh cần cập nhật Updater trước khi dùng bản phát hành này.")
    if data['filename'] != {1: 'SoftIP.exe', 2: 'SoftIP.zip'}[protocol]:
        raise UpdateError('MANIFEST', 'Tên tệp không khớp định dạng cập nhật đã ký.')
    target_version = version_tuple(data["version"])
    if current_version is not None and target_version < version_tuple(current_version):
        raise UpdateError("DOWNGRADE", "SoftIP không cho phép tự động hạ cấp phiên bản.")
    if type(data["size"]) is not int or not 64 <= data["size"] <= MAX_PAYLOAD_BYTES:
        raise UpdateError("MANIFEST", "Dung lượng tệp cập nhật không hợp lệ.")
    if not isinstance(data["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", data["sha256"]):
        raise UpdateError("MANIFEST", "Mã kiểm tra SHA-256 không hợp lệ.")
    if not isinstance(data["notes"], str) or len(data["notes"]) > 16000 or "\x00" in data["notes"]:
        raise UpdateError("MANIFEST", "Nội dung cập nhật không hợp lệ hoặc quá dài.")
    try:
        data["notes"].encode("utf-8")
    except UnicodeError as exc:
        raise UpdateError("MANIFEST", "Nội dung cập nhật có ký tự không hợp lệ.") from exc
    if not isinstance(data["database_contract"], str) or data["database_contract"] != expected_database_contract:
        raise UpdateError("DATABASE", "Chưa xác nhận bản cập nhật tương thích với dữ liệu của app. Anh cần kiểm tra thủ công trước khi phát hành.")
    try:
        if not isinstance(data["released_at"], str) or len(data["released_at"]) > 40:
            raise ValueError
        released = datetime.fromisoformat(data["released_at"].replace("Z", "+00:00"))
        if released.tzinfo is None:
            raise ValueError
    except ValueError as exc:
        raise UpdateError("MANIFEST", "Thời điểm phát hành bản cập nhật không hợp lệ.") from exc
    return data


def safe_local_path(path: Path | str, allow_unc: bool = False) -> Path:
    """Refuse indirect/local-redirection paths for files that will be installed."""
    value = Path(path)
    if not value.is_absolute() or ".." in value.parts:
        raise UpdateError("PATH", "Đường dẫn cập nhật phải là đường dẫn đầy đủ trên máy.")
    if not allow_unc and str(value).startswith(("\\\\", "//")):
        raise UpdateError("PATH", "Tệp cài cập nhật phải được tải về ổ đĩa trên máy trước.")
    if not allow_unc and os.name == "nt":
        import ctypes
        get_drive_type = ctypes.WinDLL("kernel32", use_last_error=True).GetDriveTypeW
        get_drive_type.argtypes = [ctypes.c_wchar_p]
        get_drive_type.restype = ctypes.c_uint
        if get_drive_type(value.anchor) == 4:  # DRIVE_REMOTE, including a mapped SMB drive
            raise UpdateError("PATH", "Anh đặt SoftIP và tệp cài cập nhật trên ổ đĩa của máy, không chạy từ ổ mạng.")
    for item in (value, *value.parents):
        try:
            metadata = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & 0x400:
            raise UpdateError("PATH", "Không dùng liên kết hoặc thư mục chuyển hướng để cài cập nhật.")
    return value


def sha256_file(path: Path | str) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def check_pe(path: Path | str) -> None:
    try:
        with Path(path).open("rb") as stream:
            header = stream.read(64)
            if len(header) != 64 or header[:2] != b"MZ":
                raise ValueError
            offset = int.from_bytes(header[60:64], "little")
            if not 64 <= offset <= 1024 * 1024:
                raise ValueError
            stream.seek(offset)
            if stream.read(4) != b"PE\0\0":
                raise ValueError
    except (OSError, ValueError) as exc:
        raise UpdateError("PAYLOAD", "Tệp cập nhật không phải chương trình Windows hợp lệ.") from exc


def verify_payload(path: Path | str, manifest: dict) -> None:
    value = safe_local_path(path)
    try:
        if not value.is_file() or value.stat().st_size != manifest["size"]:
            raise UpdateError("SIZE", "Dung lượng tệp cập nhật không khớp. Anh kiểm tra lại bản phát hành.")
        if sha256_file(value) != manifest["sha256"]:
            raise UpdateError("HASH", "Tệp cập nhật bị thay đổi hoặc tải chưa đủ (SHA-256 không khớp).")
        if manifest['updater_protocol'] == 1:
            check_pe(value)
        else:
            import zipfile
            if not zipfile.is_zipfile(value):
                raise UpdateError('PAYLOAD', 'Gói cập nhật thư mục không phải tệp ZIP hợp lệ.')
    except UpdateError:
        raise
    except OSError as exc:
        raise UpdateError("PAYLOAD", "Không đọc được tệp cập nhật đã tải về máy.") from exc


def manifest_bytes(data: dict) -> bytes:
    """Only the publisher uses this deterministic serialization before signing."""
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
