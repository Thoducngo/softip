"""Protocol-2 two-object transaction. No replacement of the installation folder."""
from __future__ import annotations
import hashlib, json, os, secrets, shutil, time, zipfile
from pathlib import Path
from update_bundle import extract_verified, install_allowed, owned_files, verify_tree
from update_install import (Installer, InstallError, TargetLock, WindowsLaunch, atomic_json,
    assert_target_not_running, executable_version, replace_executable, transaction_paths, wait_processes)
from update_protocol import safe_local_path, sha256_file, verify_manifest, verify_payload

ORIGINAL_2130_HASH='d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2'

def area_for(target: Path) -> Path:
    target=safe_local_path(target)
    if target.name.lower()!='softip.exe':raise InstallError('Bộ cài thư mục yêu cầu tên SoftIP.exe.')
    tag=hashlib.sha256(os.path.normcase(str(target)).encode('utf-8')).hexdigest()[:16]
    return safe_local_path(target.parent.parent/('.softip-update2-'+tag))

def bundle_recovery_needed(target: Path) -> bool:
    return (area_for(target)/'journal.json').is_file()

def _snapshot(root: Path) -> dict:
    return {name:sha256_file(path) for name,path in owned_files(root).items()}

def _move(source: Path, destination: Path):
    safe_local_path(source);safe_local_path(destination)
    deadline=time.monotonic()+15
    while True:
        try:os.replace(source,destination);return
        except OSError:
            if time.monotonic()>=deadline:raise
            time.sleep(.15)

class DirectoryInstaller(Installer):
    def __init__(self, *, public_key_b64=None, check_exe=True, **kwargs):
        super().__init__(**kwargs)
        self.public_key_b64=public_key_b64;self.check_exe=check_exe

    def _area(self, target: Path) -> Path:
        area=area_for(target);marker=area/'owner.json'
        if area.exists():
            owner=json.loads(marker.read_text('utf-8')) if marker.is_file() else {}
            if (set(owner)!={'app_id','target'} or owner['app_id']!='SoftIP'
                    or os.path.normcase(owner['target'])!=os.path.normcase(str(target))):
                raise InstallError('Thư mục giao dịch không có thông tin sở hữu hợp lệ.')
        else:
            area.mkdir(exist_ok=False)
            atomic_json(marker,{'app_id':'SoftIP','target':str(target)})
        return area

    def _record(self, area: Path, journal: dict, state: str):
        journal['state']=state;atomic_json(area/'journal.json',journal);self._point(state)

    def _read_journal(self, target: Path, area: Path, name='journal.json') -> dict:
        path=safe_local_path(area/name)
        if path.stat().st_size>8*1024**2:raise InstallError('Nhật ký cập nhật quá lớn.')
        data=json.loads(path.read_text('utf-8'))
        if os.path.normcase(data.get('target',''))!=os.path.normcase(str(target)) or data.get('schema')!=2:
            raise InstallError('Nhật ký không khớp bộ cài SoftIP.')
        for key in ('old','new'):
            if not isinstance(data.get(key),dict):raise InstallError('Nhật ký thiếu danh mục bộ cài.')
            for name,digest in data[key].items():
                from update_bundle import _name
                _name(name)
                if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
                    raise InstallError('Nhật ký có mã kiểm tra không hợp lệ.')
        return data

    def install(self, job_path: Path) -> dict:
        job_path=safe_local_path(job_path)
        if job_path.stat().st_size>16384:raise InstallError('Thông tin cập nhật quá lớn.')
        job=json.loads(job_path.read_text('utf-8'))
        if job.get('schema')!=2:raise InstallError('Thông tin cập nhật thư mục không hợp lệ.')
        target=safe_local_path(job['target']);current=self.version(target)
        if job.get('current_version')!=current:raise InstallError('Phiên bản hiện tại đã thay đổi.')
        for key,name in [('staged_exe','SoftIP.zip'),('manifest','version.json'),('signature','version.json.sig')]:
            path=safe_local_path(job[key])
            if path!=job_path.parent/name or not path.is_file():raise InstallError('Đường dẫn gói cập nhật không hợp lệ.')
        if job.get('ready_file')!=str(job_path.parent/'updater-ready.json') or job.get('health_dir')!=str(job_path.parent):
            raise InstallError('Đường dẫn phản hồi cập nhật không hợp lệ.')
        refs=job.get('wait_pids');args=job.get('restart_args',[])
        if not isinstance(refs,list) or not 1<=len(refs)<=4:raise InstallError('Thiếu tiến trình cần đóng.')
        if not isinstance(args,list) or len(args)>2 or any(a not in ('--quiet','--no-browser') for a in args):
            raise InstallError('Tham số khởi động không hợp lệ.')
        manifest=verify_manifest(Path(job['manifest']).read_bytes(),Path(job['signature']).read_bytes(),current,
            public_key_b64=self.public_key_b64)
        has_internal=(target.parent/'_internal').exists()
        if manifest['updater_protocol']!=2 or not install_allowed(current,manifest['version'],2,has_internal=has_internal):
            raise InstallError('Không cho phép hạ cấp hoặc cài lại cùng phiên bản ngoài bước chuyển đổi 2.1.31.')
        if current=='2.1.31' and not has_internal:
            from transition_prepare import require_preparation
            require_preparation(target,bridge_sha256=sha256_file(target))
        verify_payload(Path(job['staged_exe']),manifest)
        if has_internal:verify_tree(target.parent,current,check_exe=self.check_exe,installed=True)
        area=self._area(target)
        with TargetLock(area/'lock'):
            if (area/'journal.json').exists():raise InstallError('Có cập nhật dở dang; cần phục hồi trước.')
            # Own versioned working directory, never a user-chosen recursive target.
            run=area/secrets.token_hex(12);run.mkdir()
            with zipfile.ZipFile(job['staged_exe']) as z:expanded=sum(i.file_size for i in z.infolist())
            old_size=sum(p.stat().st_size for p in owned_files(target.parent).values())
            if self.disk_usage(area).free<expanded+old_size+64*1024**2:
                raise InstallError('Không đủ dung lượng để giải nén và giữ bản dự phòng.')
            stage=run/'stage'
            if os.name=='nt':
                with zipfile.ZipFile(job['staged_exe']) as z:
                    if any(max(len(str(stage/i.filename)),len(str(target.parent/i.filename)))>=260 for i in z.infolist()):
                        raise InstallError('Đường dẫn bộ cài quá dài cho Windows trên máy này. Bản đang chạy chưa bị thay đổi; anh dùng thư mục ngắn như Documents\\SoftIP.')
            extract_verified(Path(job['staged_exe']),manifest,stage,check_exe=self.check_exe)
            if self.version(stage/'SoftIP.exe')!=manifest['version']:raise InstallError('Phiên bản EXE không khớp gói đã ký.')
            backup=run/'backup';backup.mkdir()
            atomic_json(job_path.parent/'updater-ready.json',{'ready':True,'pid':os.getpid(),'version':manifest['version']})
            self.wait(refs,60);assert_target_not_running(target)
            if self.version(target)!=current:raise InstallError('Bộ cài đã thay đổi trong lúc chờ đóng app.')
            if has_internal:verify_tree(target.parent,current,check_exe=self.check_exe,installed=True)
            journal={'schema':2,'target':str(target),'run':run.name,'state':'prepared',
                'old':_snapshot(target.parent),'new':_snapshot(stage),'old_version':current,
                'new_version':manifest['version'],'restart_args':args}
            # Capture the known original release without changing the legacy backup.
            legacy=transaction_paths(target)['backup']
            transition = current=='2.1.31' and not has_internal
            if transition:
                from transition_prepare import require_preparation
                preparation=require_preparation(target,bridge_sha256=journal['old']['SoftIP.exe'])
                if not legacy.is_file() or sha256_file(legacy)!=preparation['original_sha256']:
                    raise InstallError('Backup protocol 1 không khớp biên bản chuẩn bị. Không chuyển sang one-dir.')
                if preparation['original_sha256']!=ORIGINAL_2130_HASH:
                    raise InstallError('Bản gốc 2.1.30 khác bản đã kiểm chứng; giữ nguyên để kiểm tra.')
                shutil.copy2(legacy,run/'original-2.1.30.exe');journal['original_2130']=True
            child=None;committed=False
            try:
                self._record(area,journal,'prepared')
                self._copy_verified(target,backup/'SoftIP.exe',journal['old']['SoftIP.exe'])
                self._record(area,journal,'moving_old_internal')
                if has_internal:_move(target.parent/'_internal',backup/'_internal')
                self._point('old_internal_moved')
                self._record(area,journal,'placing_internal')
                _move(stage/'_internal',target.parent/'_internal')
                self._record(area,journal,'placing_exe')
                replace_executable(stage/'SoftIP.exe',target,require_closed=True)
                if _snapshot(target.parent)!=journal['new']:raise InstallError('Bộ cài sau thay thế không khớp gói đã ký.')
                self._record(area,journal,'installed')
                token=secrets.token_hex(32);health=job_path.parent/('health-'+token+'.json')
                child=self.launch([str(target),*args,'--update-health-file',str(health),'--update-health-token',token],target.parent)
                self._health(child,health,token,manifest['version'],target)
                self._record(area,journal,'committed')
                child.release();child=None;committed=True
                atomic_json(area/'last.json',journal)
                (area/'journal.json').unlink()
                health.unlink(missing_ok=True)
                if transition:
                    from transition_prepare import finish_transition
                    finish_transition(target)
                return {'ok':True,'version':manifest['version'],'backup':str(backup),'area':str(area)}
            except Exception as exc:
                if committed:raise InstallError('Đã cài và mở thành công; nhật ký cần được kiểm tra, không hạ cấp bản đang chạy.') from exc
                if child is not None:child.stop();child=None
                self._restore(target,area,journal)
                restored=self.launch([str(target),*args],target.parent);restored.release()
                raise InstallError(str(exc)+' Đã khôi phục nguyên bộ cài trước cập nhật.') from exc
            finally:
                if child is not None:child.stop()

    def _restore(self, target: Path, area: Path, journal: dict, *, original=False):
        run=safe_local_path(area/journal['run'])
        if run.parent!=area or not run.name.isalnum():raise InstallError('Thư mục giao dịch không hợp lệ.')
        backup=run/'backup';old=journal['old'];new=journal['new'];current=_snapshot(target.parent)
        old_internal={n:h for n,h in old.items() if n.startswith('_internal/')}
        new_internal={n:h for n,h in new.items() if n.startswith('_internal/')}
        live_internal={n:h for n,h in current.items() if n.startswith('_internal/')}
        assert_target_not_running(target)
        if live_internal!=old_internal:
            if live_internal and live_internal!=new_internal:
                raise InstallError('Thư viện đã bị thay đổi ngoài Updater; giữ backup để kiểm tra.')
            saved={n:h for n,h in _snapshot(backup).items() if n.startswith('_internal/')}
            if old_internal and saved!=old_internal:raise InstallError('Backup thư viện không còn nguyên vẹn.')
            if (target.parent/'_internal').exists():
                discard=run/('rejected-'+secrets.token_hex(8));discard.mkdir()
                _move(target.parent/'_internal',discard/'_internal')
            if old_internal:_move(backup/'_internal',target.parent/'_internal')
        expected=old['SoftIP.exe'];source=backup/'SoftIP.exe'
        if original and journal.get('original_2130'):
            source=run/'original-2.1.30.exe';expected=ORIGINAL_2130_HASH
        if current.get('SoftIP.exe')!=expected:
            if current.get('SoftIP.exe') not in (None,old['SoftIP.exe'],new['SoftIP.exe']):
                raise InstallError('EXE bị thay đổi ngoài Updater; không tự ghi đè.')
            if not source.is_file() or sha256_file(source)!=expected:raise InstallError('Backup EXE không hợp lệ.')
            temporary=run/('restore-'+secrets.token_hex(8)+'.exe')
            self._copy_verified(source,temporary,expected);replace_executable(temporary,target,require_closed=True)
        wanted={'SoftIP.exe':expected} if original and journal.get('original_2130') else old
        if _snapshot(target.parent)!=wanted:raise InstallError('Chưa xác nhận được bộ cài sau phục hồi.')
        (area/'journal.json').unlink(missing_ok=True)
        atomic_json(area/'recovered.json',{'restored':True,'version':self.version(target),'target':str(target)})

    def recover(self, target: Path, wait_pids: list[dict], *, restart=True, rollback=False, original=False) -> dict:
        target=safe_local_path(target);area=self._area(target)
        with TargetLock(area/'lock'):
            self.wait(wait_pids,60)
            journal=self._read_journal(target,area,'last.json' if rollback else 'journal.json')
            if not rollback and journal.get('state')=='committed' and _snapshot(target.parent)==journal['new']:
                atomic_json(area/'last.json',journal);(area/'journal.json').unlink()
                if restart:
                    child=self.launch([str(target),*journal.get('restart_args',[])],target.parent);child.release()
                return {'ok':True,'committed':True,'restored':False}
            self._restore(target,area,journal,original=original)
            if restart:
                child=self.launch([str(target),*journal.get('restart_args',[])],target.parent);child.release()
            return {'ok':True,'restored':True,'version':self.version(target)}
