"""Independent admin preparation/recovery tool; no application imports."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
from transition_prepare import prepare_transition, assert_idle
from update_protocol import safe_local_path

def write_result(path, result):
    # Diagnostic output is create-only, just like the preparation archives.
    with path.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)

def choose(title, filter_text):
    class OpenFileName(ctypes.Structure):
        _fields_=[('lStructSize',wintypes.DWORD),('hwndOwner',wintypes.HWND),('hInstance',wintypes.HINSTANCE),
            ('lpstrFilter',wintypes.LPCWSTR),('lpstrCustomFilter',wintypes.LPWSTR),('nMaxCustFilter',wintypes.DWORD),
            ('nFilterIndex',wintypes.DWORD),('lpstrFile',wintypes.LPWSTR),('nMaxFile',wintypes.DWORD),
            ('lpstrFileTitle',wintypes.LPWSTR),('nMaxFileTitle',wintypes.DWORD),('lpstrInitialDir',wintypes.LPCWSTR),
            ('lpstrTitle',wintypes.LPCWSTR),('Flags',wintypes.DWORD),('nFileOffset',wintypes.WORD),
            ('nFileExtension',wintypes.WORD),('lpstrDefExt',wintypes.LPCWSTR),('lCustData',wintypes.LPARAM),
            ('lpfnHook',ctypes.c_void_p),('lpTemplateName',wintypes.LPCWSTR),('pvReserved',ctypes.c_void_p),
            ('dwReserved',wintypes.DWORD),('FlagsEx',wintypes.DWORD)]
    buffer=ctypes.create_unicode_buffer(32768);dialog=OpenFileName()
    dialog.lStructSize=ctypes.sizeof(dialog);dialog.lpstrFile=ctypes.cast(buffer,wintypes.LPWSTR)
    dialog.nMaxFile=len(buffer);dialog.lpstrFilter=filter_text;dialog.lpstrTitle=title
    dialog.Flags=0x1000|0x800|0x8  # file/path must exist; do not change current directory
    get=ctypes.WinDLL('comdlg32').GetOpenFileNameW
    get.argtypes=[ctypes.POINTER(OpenFileName)];get.restype=wintypes.BOOL
    return Path(buffer.value) if get(ctypes.byref(dialog)) else None

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--target');parser.add_argument('--manifest');parser.add_argument('--result')
    parser.add_argument('--recover',action='store_true')
    args=parser.parse_args();interactive=not args.target
    result_path=None
    try:
        if args.result:
            candidate=safe_local_path(args.result)
            if candidate.exists():raise FileExistsError('Tệp kết quả đã tồn tại; hãy chọn tên tệp mới.')
            result_path=candidate
        target=Path(args.target) if args.target else choose('Chọn SoftIP.exe trên máy này','SoftIP.exe\0SoftIP.exe\0\0')
        if target is None:return
        if args.recover:
            from update_directory_install import DirectoryInstaller
            assert_idle(target);result=DirectoryInstaller().recover(target,[],restart=True)
            message='Đã phục hồi bộ cài từ journal và mở lại SoftIP.'
        else:
            manifest=Path(args.manifest) if args.manifest else choose('Chọn version.json của bộ chuyển đổi 2.1.31','version.json\0version.json\0\0')
            if manifest is None:return
            from update_directory_install import bundle_recovery_needed
            if bundle_recovery_needed(target):
                raise RuntimeError('Có giao dịch protocol 2 chưa hoàn tất. Anh phục hồi journal trước khi chuẩn bị chuyển đổi.')
            result=prepare_transition(target,manifest)
            message='Đã chuẩn bị xong. Anh mở lại SoftIP 2.1.30 rồi bấm cập nhật.\nKho lưu trữ: '+result['archive']
        if result_path:write_result(result_path,result)
        if interactive:ctypes.windll.user32.MessageBoxW(None,message,'Prepare-OnedirTransition',0x40)
    except Exception as exc:
        if result_path:
            try:write_result(result_path,{'ok':False,'error':str(exc)})
            except OSError:pass  # Never replace another file, including a raced creation.
        if interactive:ctypes.windll.user32.MessageBoxW(None,str(exc),'Prepare-OnedirTransition',0x10)
        raise SystemExit(1)

if __name__=='__main__':main()
