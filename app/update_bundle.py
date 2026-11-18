"""Authenticated onedir package boundary; no application document handling."""
from __future__ import annotations
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile
from update_protocol import UpdateError, check_pe, safe_local_path, sha256_file, verify_payload, version_tuple

INVENTORY = '_internal/softip-bundle.json'
MAX_EXPANDED = 4 * 1024**3
MAX_FILES = 20000

def install_allowed(current: str, new: str, protocol: int, *, has_internal: bool) -> bool:
    if version_tuple(new) > version_tuple(current):
        return protocol == 2 or not has_internal
    return current == new == '2.1.31' and protocol == 2 and not has_internal

def _name(value: str) -> str:
    parts=PurePosixPath(value).parts
    if not value or '\\' in value or value.startswith('/') or not parts:
        raise UpdateError('ARCHIVE', 'Đường dẫn trong gói cập nhật không hợp lệ.')
    if value != '/'.join(parts) or any(p in ('.','..') or p.endswith((' ','.')) or
        re.search(r'[<>:"|?*\x00-\x1f]',p) or
        re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',p,re.I) for p in parts):
        raise UpdateError('ARCHIVE', 'Gói cập nhật có tên tệp không an toàn trên Windows.')
    if value != 'SoftIP.exe' and (len(parts)<2 or parts[0]!='_internal'):
        raise UpdateError('ARCHIVE', 'Gói chỉ được chứa SoftIP.exe và thư mục _internal.')
    if len(value)>220:
        raise UpdateError('ARCHIVE', 'Đường dẫn trong gói cập nhật quá dài.')
    return value

def archive_members(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    result=[]; names=set(); total=0
    for item in archive.infolist():
        if item.is_dir():
            # Empty directories are not needed by the PyInstaller distribution.
            directory=item.filename.rstrip('/')
            if directory!='_internal':_name(directory)
            continue
        name=_name(item.filename);folded=name.casefold()
        mode=item.external_attr>>16
        if folded in names or stat.S_ISLNK(mode) or (mode & 0o170000) not in (0,stat.S_IFREG) or item.flag_bits & 1:
            raise UpdateError('ARCHIVE', 'Gói có tệp trùng, liên kết hoặc tệp mã hóa không được hỗ trợ.')
        names.add(folded);total+=item.file_size;result.append(item)
        if total>MAX_EXPANDED or item.file_size>1024**3 or len(result)>MAX_FILES:
            raise UpdateError('ARCHIVE', 'Gói giải nén vượt giới hạn an toàn.')
    if 'softip.exe' not in names or INVENTORY.casefold() not in names:
        raise UpdateError('ARCHIVE', 'Gói thiếu SoftIP.exe hoặc danh mục thư viện.')
    # Refuse file/directory aliases such as _internal/A and _internal/A/b.
    for name in names:
        if any(str(p) in names for p in PurePosixPath(name).parents if str(p)!='.'):
            raise UpdateError('ARCHIVE', 'Gói có đường dẫn tệp và thư mục xung đột.')
    return result

def tree_files(root: Path) -> dict[str, Path]:
    safe_local_path(root)
    result={}
    for item in root.rglob('*'):
        safe_local_path(item)
        if item.is_file():
            if item.stat().st_nlink!=1:
                raise UpdateError('PATH','Không chấp nhận liên kết cứng trong bộ cài.')
            result[item.relative_to(root).as_posix()]=item
        elif not item.is_dir():
            raise UpdateError('PATH','Bộ cài có loại tệp không được hỗ trợ.')
    return result

def write_inventory(root: Path, version: str) -> dict:
    files=tree_files(root)
    for name in files:_name(name)
    data={'app_id':'SoftIP','format':1,'version':version,'files':{
        name:{'size':path.stat().st_size,'sha256':sha256_file(path)}
        for name,path in sorted(files.items()) if name!=INVENTORY}}
    (root/INVENTORY).write_text(json.dumps(data,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    return data

def owned_files(root: Path) -> dict[str, Path]:
    """Never enumerate work products that share the installation directory."""
    exe=safe_local_path(root/'SoftIP.exe')
    result={'SoftIP.exe':exe} if exe.is_file() else {}
    internal=safe_local_path(root/'_internal')
    if internal.exists():
        if not internal.is_dir():raise UpdateError('PATH','_internal không phải thư mục.')
        result.update({'_internal/'+n:p for n,p in tree_files(internal).items()})
    return result

def verify_tree(root: Path, version: str, *, check_exe: bool=True, installed: bool=False) -> dict:
    files=owned_files(root) if installed else tree_files(root)
    try:
        index=files[INVENTORY]
        if index.stat().st_size>8*1024**2:raise ValueError('inventory too large')
        data=json.loads(index.read_text('utf-8'))
        expected=data['files']
        if data['app_id']!='SoftIP' or data['format']!=1 or data['version']!=version or not isinstance(expected,dict):
            raise ValueError('inventory')
        if set(files)!=(set(expected)|{INVENTORY}) or not 1<len(expected)<=MAX_FILES:
            raise ValueError('missing or extra files')
        for name,entry in expected.items():
            _name(name)
            if files[name].stat().st_size!=entry['size'] or sha256_file(files[name])!=entry['sha256']:
                raise ValueError('file mismatch')
        if check_exe:
            from update_install import executable_version
            check_pe(root/'SoftIP.exe')
            if executable_version(root/'SoftIP.exe')!=version:raise ValueError('PE version')
            for required in ('_internal/base_library.zip','_internal/python312.dll',
                '_internal/desktop_runtime/SoftIPWindow.exe','_internal/update_runtime/SoftIPUpdater.exe'):
                if required not in expected:raise ValueError('runtime missing')
    except (OSError,ValueError,KeyError,TypeError,RecursionError) as exc:
        raise UpdateError('BUNDLE','Bộ cài thiếu tệp, bị thay đổi hoặc không khớp phiên bản đã ký.') from exc
    return data

def extract_verified(payload: Path, manifest: dict, destination: Path, *, check_exe: bool=True) -> dict:
    verify_payload(payload,manifest)
    safe_local_path(destination)
    if destination.exists():raise UpdateError('PATH','Thư mục staging phải là thư mục mới.')
    with zipfile.ZipFile(payload) as archive:
        members=archive_members(archive)
        destination.mkdir(parents=True,exist_ok=False)
        for item in members:
            path=safe_local_path(destination/item.filename)
            path.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(item) as source, path.open('xb') as output:
                import shutil
                shutil.copyfileobj(source,output,1024*1024)
                output.flush();os.fsync(output.fileno())
    return verify_tree(destination,manifest['version'],check_exe=check_exe)
