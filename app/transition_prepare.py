"""Preserve legacy updater collisions before the approved one-dir migration.

The legacy suffix is derived from the target path, NOT the release manifest.
The signed manifest authenticates the intended bridge and binds the receipt.
Preparation never deletes files. Completion may remove only the new one-byte
legacy lock, under a Windows handle that excludes a concurrently writing owner.
"""
from __future__ import annotations
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys

from update_install import InstallError, TargetLock, executable_version, process_identity, transaction_paths
from update_protocol import UpdateError, safe_local_path, sha256_file, verify_manifest, verify_payload

def transition_home():
    return Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData/Local'))/'SoftIP'

def receipt_path(target, home=None):
    paths=transaction_paths(Path(target))
    # Reuse the exact filename produced by the installed protocol-1 algorithm.
    return safe_local_path(Path(home or transition_home())/'Updates'/(paths['lock'].stem+'-transition.json'))

def _write(path, value):
    path=safe_local_path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_name('.transition-'+secrets.token_hex(8)+'.writing')
    with temporary.open('x',encoding='utf-8') as stream:
        json.dump(value,stream,ensure_ascii=False,indent=2);stream.flush();os.fsync(stream.fileno())
    os.replace(temporary,path)  # No unlink, including on preparation errors.

def _log(archive, action, **data):
    with (archive/'transition.log.jsonl').open('a',encoding='utf-8') as stream:
        stream.write(json.dumps({'utc':datetime.now(timezone.utc).isoformat(),'action':action,**data},ensure_ascii=False)+'\n')
        stream.flush();os.fsync(stream.fileno())

@contextmanager
def _guard(path, *, application=False):
    """Hold an existing file without modifying it; deny all concurrent writers."""
    path=safe_local_path(path)
    if os.name=='nt':
        import msvcrt
        api=ctypes.WinDLL('kernel32',use_last_error=True)
        api.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
        api.CreateFileW.restype=wintypes.HANDLE
        # The EXE is held for write (without writing), so a loader cannot map it.
        # Collision files allow read/delete sharing, allowing a same-volume move.
        access=0xC0000000 if application else 0x80000000|0x10000
        share=0 if application else 1|4
        handle=api.CreateFileW(str(path),access,share,None,3,0x80,None)
        if handle==ctypes.c_void_p(-1).value:
            raise InstallError('SoftIP hoặc file giao dịch đang được sử dụng. Anh đóng app và updater rồi chạy công cụ chuẩn bị lại.')
        try:fd=msvcrt.open_osfhandle(handle,os.O_RDONLY)
        except BaseException:
            api.CloseHandle.argtypes=[wintypes.HANDLE];api.CloseHandle(handle);raise
        stream=os.fdopen(fd,'rb')
    else:
        import fcntl
        stream=path.open('rb');fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    try:yield stream
    finally:stream.close()

def _stream_hash(stream):
    stream.seek(0);digest=hashlib.sha256()
    for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    stream.seek(0);return digest.hexdigest()

def assert_idle(target):
    """Inspect process names first; never read/log process command-line secrets."""
    if os.name!='nt':return
    class Entry(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('usage',wintypes.DWORD),('pid',wintypes.DWORD),
            ('heap',ctypes.c_size_t),('module',wintypes.DWORD),('threads',wintypes.DWORD),
            ('parent',wintypes.DWORD),('priority',wintypes.LONG),('flags',wintypes.DWORD),('name',wintypes.WCHAR*260)]
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.CreateToolhelp32Snapshot.argtypes=[wintypes.DWORD,wintypes.DWORD];api.CreateToolhelp32Snapshot.restype=wintypes.HANDLE
    api.Process32FirstW.argtypes=[wintypes.HANDLE,ctypes.POINTER(Entry)]
    api.Process32NextW.argtypes=[wintypes.HANDLE,ctypes.POINTER(Entry)]
    api.CloseHandle.argtypes=[wintypes.HANDLE]
    handle=api.CreateToolhelp32Snapshot(2,0)
    if handle==ctypes.c_void_p(-1).value:raise InstallError('Không kiểm tra được tiến trình Windows.')
    try:
        entry=Entry();entry.size=ctypes.sizeof(entry);present=api.Process32FirstW(handle,ctypes.byref(entry))
        while present:
            name=entry.name.casefold()
            if name=='softipupdater.exe':raise InstallError('Một updater đang chạy. Anh đợi hoặc đóng giao dịch đó trước.')
            if name==target.name.casefold():
                identity=process_identity(entry.pid)
                if os.path.normcase(identity['image'])==os.path.normcase(str(target)):
                    raise InstallError('Anh đóng SoftIP trước khi chạy công cụ chuẩn bị, rồi mở lại để cập nhật.')
            present=api.Process32NextW(handle,ctypes.byref(entry))
    finally:api.CloseHandle(handle)

def _no_journal(paths):
    if any(paths[key].exists() for key in ('journal','new','temporary')):
        raise InstallError('Có giao dịch protocol 1 chưa hoàn tất. Không di chuyển file; cần phục hồi giao dịch trước.')

def _read_receipt(target,home=None):
    path=receipt_path(target,home)
    if not path.is_file() or path.stat().st_size>65536:
        raise InstallError('Chưa chuẩn bị chuyển đổi. Admin chạy Prepare-OnedirTransition trước khi cập nhật.')
    data=json.loads(path.read_text('utf-8'))
    if data.get('schema')!=1 or os.path.normcase(data.get('target',''))!=os.path.normcase(str(target)) or data.get('release_version')!='2.1.31':
        raise InstallError('Biên bản chuẩn bị không khớp app này.')
    archive=safe_local_path(data['archive']);base=safe_local_path(Path(home or transition_home())/'UpdateReleaseBackups')
    if archive.parent!=base or not archive.name.startswith('OnedirTransition_2.1.31_'):
        raise InstallError('Kho lưu trữ chuyển đổi không hợp lệ.')
    owner=json.loads((archive/'owner.json').read_text('utf-8'))
    if (set(owner)!={'target','receipt'} or os.path.normcase(owner['target'])!=os.path.normcase(str(target))
            or os.path.normcase(owner['receipt'])!=os.path.normcase(str(path))):
        raise InstallError('Kho lưu trữ không khớp biên bản chuẩn bị.')
    return data

def require_preparation(target, *, home=None, bridge_sha256=None):
    data=_read_receipt(target,home)
    if data['state'] not in ('prepared','completed') or (bridge_sha256 and data['bridge_sha256']!=bridge_sha256):
        raise InstallError('Cần chuẩn bị lại bằng đúng manifest của bản chuyển đổi đã chọn.')
    for entry in data['prior_files']:
        path=safe_local_path(entry['archived'])
        if path.parent!=Path(data['archive'])/'before' or not path.is_file() or sha256_file(path)!=entry['sha256']:
            raise InstallError('File đã lưu trước chuyển đổi không còn nguyên vẹn. Giữ nguyên app và kho lưu trữ để kiểm tra.')
    return data

def _move_preserved(source,destination,digest):
    source=safe_local_path(source);destination=safe_local_path(destination)
    if destination.exists():raise InstallError('Đích lưu trữ đã tồn tại; không ghi đè.')
    destination.parent.mkdir(parents=True,exist_ok=True)
    if os.name=='nt':
        move=ctypes.WinDLL('kernel32',use_last_error=True).MoveFileExW
        move.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.DWORD];move.restype=wintypes.BOOL
        if not move(str(source),str(destination),2|8):raise ctypes.WinError(ctypes.get_last_error())
    else:os.rename(source,destination)
    # Called after releasing the collision guard, so re-open verification is legal.

def prepare_transition(target, manifest_path, *, home=None, public_key_b64=None,
                       version=executable_version, check_processes=assert_idle):
    target=safe_local_path(Path(target).absolute());manifest_path=Path(manifest_path)
    raw=manifest_path.read_bytes();signature=manifest_path.with_name('version.json.sig').read_bytes()
    manifest=verify_manifest(raw,signature,'2.1.30',public_key_b64=public_key_b64)
    if manifest['version']!='2.1.31' or manifest['updater_protocol']!=1:
        raise InstallError('Chọn manifest protocol 1 của bản chuyển đổi 2.1.31.')
    verify_payload(manifest_path.parent/manifest['filename'],manifest)
    if target.name.casefold()!='softip.exe' or version(target)!='2.1.30':
        raise InstallError('Công cụ này chuẩn bị cho SoftIP.exe 2.1.30; chưa thay app hoặc dữ liệu.')
    check_processes(target);paths=transaction_paths(target);_no_journal(paths)
    path=receipt_path(target,home);path.parent.mkdir(parents=True,exist_ok=True)
    with TargetLock(path.with_suffix('.guard')):
        if path.exists():
            existing=_read_receipt(target,home)
            if existing['bridge_sha256']!=manifest['sha256']:
                raise InstallError('Đã có chuẩn bị cho gói khác; không ghi đè biên bản cũ.')
            if existing['state']=='prepared':
                if any(paths[k].exists() for k in ('backup','lock')):
                    raise InstallError('File giao dịch xuất hiện sau chuẩn bị. Không tự dời một giao dịch mới.')
                return require_preparation(target,home=home)
            if existing['state']!='preparing':raise InstallError('Chuyển đổi đã hoàn tất hoặc trạng thái cần kiểm tra.')
            data=existing;archive=Path(data['archive'])
        else:
            archive=safe_local_path(Path(home or transition_home())/'UpdateReleaseBackups'/
                ('OnedirTransition_2.1.31_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+secrets.token_hex(4)))
            archive.mkdir(parents=True,exist_ok=False)
            _write(archive/'owner.json',{'target':str(target),'receipt':str(path)})
            data={'schema':1,'target':str(target),'release_version':'2.1.31','bridge_sha256':manifest['sha256'],
                  'manifest_sha256':hashlib.sha256(raw).hexdigest(),'archive':str(archive),
                  'original_sha256':'','prior_files':[],'state':'preparing',
                  'legacy_paths':{name:str(paths[name]) for name in ('backup','lock')}}
        with _guard(target,application=True) as app_guard, ExitStack() as guards:
            original=_stream_hash(app_guard)
            if data['original_sha256'] and data['original_sha256']!=original:raise InstallError('EXE thay đổi trong lúc chuẩn bị.')
            data['original_sha256']=original
            _no_journal(paths)
            held={}
            if not data['prior_files']:
                for key in ('backup','lock'):
                    p=paths[key]
                    if p.exists():
                        stream=guards.enter_context(_guard(p));held[str(p)]=stream
                        data['prior_files'].append({'source':str(p),'archived':str(archive/'before'/p.name),
                            'sha256':_stream_hash(stream),'size':p.stat().st_size})
                    else:_log(archive,'không trùng tên',path=str(p))
                _write(path,data)
            for entry in data['prior_files']:
                source=Path(entry['source']);dest=Path(entry['archived'])
                if dest.exists():
                    if source.exists() or sha256_file(dest)!=entry['sha256']:raise InstallError('Không xác định được file đã dời; không ghi đè.')
                    continue
                stream=held.get(str(source)) or guards.enter_context(_guard(source))
                if _stream_hash(stream)!=entry['sha256']:raise InstallError('File trùng tên đã thay đổi; dừng chuẩn bị.')
                _move_preserved(source,dest,entry['sha256']);stream.close()
                if sha256_file(dest)!=entry['sha256']:raise InstallError('Chưa xác nhận được hash sau khi dời file.')
                _log(archive,'preserved_existing',source=str(source),archived=str(dest),sha256=entry['sha256'])
            data['state']='prepared';_write(path,data);_log(archive,'prepared',target=str(target),manifest_sha256=data['manifest_sha256'])
            return data

def finish_transition(target, *, home=None):
    target=safe_local_path(Path(target).absolute());path=receipt_path(target,home)
    with TargetLock(path.with_suffix('.guard')):
        data=require_preparation(target,home=home)
        if data['state']=='completed':return data
        paths=transaction_paths(target);_no_journal(paths);archive=Path(data['archive'])
        destination=archive/'protocol1-created'/paths['backup'].name
        with ExitStack() as guards:
            backup=guards.enter_context(_guard(paths['backup'])) if paths['backup'].exists() else None
            lock=guards.enter_context(_guard(paths['lock'])) if paths['lock'].exists() else None
            if backup and _stream_hash(backup)!=data['original_sha256']:
                raise InstallError('Backup mới không khớp EXE trước cập nhật; không tự di chuyển.')
            if lock and (lock.read()!=b'\0'):
                raise InstallError('File lock khác file updater vừa tạo; không xóa.')
            if backup:
                _move_preserved(paths['backup'],destination,data['original_sha256']);backup.close()
                _log(archive,'archived_protocol1_backup',source=str(paths['backup']),archived=str(destination),sha256=data['original_sha256'])
            if not destination.is_file() or sha256_file(destination)!=data['original_sha256']:
                raise InstallError('Chưa xác nhận backup protocol 1 trong kho lưu trữ.')
            if lock:
                # The guard owns DELETE access, shares no writes, and excludes
                # any legacy TargetLock writer. No existing/prepared user lock
                # can reach here: it was archived separately before updating.
                paths['lock'].unlink();lock.close()
                _log(archive,'removed_new_protocol1_lock',path=str(paths['lock']))
        data.update(state='completed',protocol1_backup=str(destination));_write(path,data)
        _log(archive,'completed',target=str(target));return data
