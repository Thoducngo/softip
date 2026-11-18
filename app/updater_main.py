"""Independent updater entrypoint, retaining protocol-1 recovery support."""
import argparse, ctypes, json, logging, os
from pathlib import Path
from update_install import Installer, process_identity
from update_directory_install import DirectoryInstaller

def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--job');group.add_argument('--recover');group.add_argument('--recover-bundle');group.add_argument('--rollback-bundle')
    parser.add_argument('--original',action='store_true');parser.add_argument('--wait-pid',action='append',default=[])
    parser.add_argument('--result');parser.add_argument('--quiet',action='store_true')
    args=parser.parse_args()
    home=Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData/Local'))/'SoftIP'/'Updates'
    home.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(filename=home/'updater.log',level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    try:
        if args.job:
            path=Path(args.job)
            if path.stat().st_size>16384:raise ValueError('Thông tin cập nhật quá lớn.')
            job=json.loads(path.read_text('utf-8'))
            installer=DirectoryInstaller() if job.get('schema')==2 else Installer()
            result=installer.install(path)
        else:
            refs=[]
            for item in args.wait_pid:
                pid,created=item.split(':');reference=process_identity(int(pid))
                if reference['creation_time']==created:refs.append(reference)
            if args.recover:result=Installer().recover(Path(args.recover),refs)
            else:result=DirectoryInstaller().recover(Path(args.recover_bundle or args.rollback_bundle),refs,
                rollback=bool(args.rollback_bundle),original=args.original)
        if args.result:
            from update_protocol import safe_local_path
            with safe_local_path(args.result).open('x',encoding='utf-8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2)
    except Exception as exc:
        logging.exception('Updater failed')
        if args.result:
            from update_protocol import safe_local_path
            with safe_local_path(args.result).open('x',encoding='utf-8') as stream:json.dump({'ok':False,'error':str(exc)},stream,ensure_ascii=False,indent=2)
        if not args.quiet:ctypes.windll.user32.MessageBoxW(None,str(exc),'SoftIP · Cập nhật',0x10)
        raise SystemExit(1)

if __name__=='__main__':main()
